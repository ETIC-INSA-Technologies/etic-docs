"""Socle de la suite de tests — `ARCHITECTURE.md` §11.

L'environnement (SQLite mémoire, `AUTH_MODE=mock`, hôtes externes en `.test`) est posé par
`tests/__init__.py`, **avant** tout import de `app.*` — voir la docstring de ce fichier.

Ce module fournit :

- l'application FastAPI construite **une fois par session** — compiler les schémas Pydantic
  de chaque route coûte plusieurs secondes, et rien dans l'app n'est mutable entre deux
  tests ;
- l'isolation entre tests : tables vidées et **états globaux purgés** (cache de settings,
  cache d'introspection SSO, cache des dirigeants, client Drive partagé, fournisseur de
  signature factice) ;
- des **fabriques** (`make_etude`, `make_document`, `make_type_document`, `make_liaison`) :
  un test lisible ne construit pas ses lignes à la main ;
- les identités (`principal_read`, `principal_write`, `principal_manage`) et leurs en-têtes, plus
  `entetes_carte` qui signe une requête de la carte HubSpot et `droits_carte` qui déclare la
  réponse de `/authz/permissions` — la source des droits d'une requête de carte (AUTH-06) ;
- `respx_router`, filet garantissant qu'**aucun test ne sort sur le réseau**.
"""

from __future__ import annotations

import itertools
import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
import respx
from fastapi import FastAPI
from sqlalchemy import delete
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.auth.deps import Principal, entetes_mock
from app.auth.etic_members import vider_cache_droits, vider_cache_introspection
from app.auth.hubspot_signature import EN_TETE_HORODATAGE, EN_TETE_SIGNATURE_V3
from app.core.config import get_settings
from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE
from app.core.db import SessionLocal, engine
from app.core.logging import set_correlation_id
from app.integrations.annuaire import vider_cache_officiers
from app.integrations.drive import DriveClient, reinitialiser_client_drive
from app.integrations.signature.factice import FournisseurSignatureFactice
from app.main import create_app
from app.models import Base, Document, Etude, LiaisonCompte, TypeDocument
from tests import BASE_TEST, HOTE_ETIC_MEMBERS, HOTE_HUBSPOT, SECRET_HUBSPOT
from tests.aides import chemin_avec_params, signer_v3
from tests.faux_drive import FauxServiceDrive

# --------------------------------------------------------------------------------------
# États globaux (`ARCHITECTURE.md` §11)
# --------------------------------------------------------------------------------------

#: Instance unique du fournisseur de signature factice (INT-06). Le `Protocol` n'impose pas
#: de constructeur : un singleton purgé entre deux tests reproduit la façon dont un vrai
#: fournisseur serait câblé, tout en restant réinitialisable.
FOURNISSEUR_SIGNATURE = FournisseurSignatureFactice()


def _purger_etats_globaux() -> None:
    """Remet à zéro tout ce qui survit à une requête.

    Sans cette purge, un test qui modifie l'environnement laisserait un `Settings` périmé
    dans le cache `lru_cache`, et un test d'annuaire laisserait ses dirigeants en cache pour
    le suivant — deux sources d'échecs qui ne dépendent que de l'ordre de collecte.
    """
    get_settings.cache_clear()
    vider_cache_introspection()
    vider_cache_droits()
    vider_cache_officiers()
    reinitialiser_client_drive()
    FOURNISSEUR_SIGNATURE.reinitialiser()
    set_correlation_id(None)


def _vider_tables() -> None:
    """Vide toutes les tables dans l'ordre inverse des dépendances (FK actives sur SQLite)."""
    with engine.begin() as connexion:
        for table in reversed(Base.metadata.sorted_tables):
            if table.name == "etudes":
                # Clé étrangère réflexive `ON DELETE RESTRICT` (un BC référence sa CC) : SQLite
                # la vérifie ligne à ligne, les bons de commande partent donc en premier.
                connexion.execute(delete(table).where(table.c.convention_cadre_id.is_not(None)))
            connexion.execute(delete(table))


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    """Crée le schéma une fois par session (`create_all`, pas Alembic : SQLite)."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _isolation(_schema: None) -> Iterator[None]:
    """Base vierge et états globaux propres, avant **et** après chaque test."""
    _purger_etats_globaux()
    _vider_tables()
    yield
    _purger_etats_globaux()
    _vider_tables()


# --------------------------------------------------------------------------------------
# Application et client HTTP
# --------------------------------------------------------------------------------------


@pytest.fixture
def fournisseur_signature() -> FournisseurSignatureFactice:
    """Fournisseur de signature factice (INT-06), garanti vide en début de test."""
    return FOURNISSEUR_SIGNATURE


@pytest.fixture(scope="session")
def application() -> FastAPI:
    """Application construite **une fois par session** (`ARCHITECTURE.md` §11)."""
    return create_app()


@pytest.fixture
def client(application: FastAPI) -> Iterator[TestClient]:
    """Client HTTP avec `lifespan` actif.

    Le `with` déclenche le cycle de vie, donc `check_startup_configuration` (NFR-02) : chaque
    test vérifie au passage que la configuration de la suite est une configuration valide.
    """
    with TestClient(application) as testeur:
        yield testeur


@pytest.fixture
def db() -> Iterator[Session]:
    """Session de lecture/écriture pour les tests et les fabriques.

    Elle partage la connexion `StaticPool` de l'application (SQLite `:memory:`), donc ce que
    la requête HTTP valide est immédiatement visible ici — à condition d'expirer la carte
    d'identité des objets déjà chargés (`aides.evenements_audit` s'en charge).
    """
    session = SessionLocal()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture(autouse=True)
def respx_router() -> Iterator[respx.MockRouter]:
    """Interception de **tout** trafic HTTPX sortant — actif sur **chaque** test.

    `autouse` et `assert_all_mocked=True` (défaut) : un appel externe non déclaré fait
    échouer le test au lieu de partir sur le réseau. C'est ce qui garantit qu'aucun test ne
    sort sur Internet (`ARCHITECTURE.md` §11), y compris par un chemin de code inattendu ou
    introduit plus tard. Les requêtes de `TestClient` passent par un transport ASGI et ne
    sont pas concernées.

    `assert_all_called=False` : un test peut légitimement déclarer une route défensive qu'il
    n'emprunte pas.
    """
    with respx.mock(assert_all_called=False) as routeur:
        yield routeur


# --------------------------------------------------------------------------------------
# Identités (AUTH-01, AUTH-02)
# --------------------------------------------------------------------------------------


@pytest.fixture
def principal_read() -> Principal:
    """Membre ne détenant que `eticdocs.read` — l'admin et toute écriture lui sont refusées."""
    return Principal(
        membre_id="membre-lecteur",
        email=None,
        permissions=frozenset({PERMISSION_READ}),
        is_superadmin=False,
        origine="admin",
    )


@pytest.fixture
def principal_write() -> Principal:
    """Membre détenant `eticdocs.write` **et** `eticdocs.read` — écrit depuis la carte, mais
    l'admin lui est refusée (AUTH-08)."""
    return Principal(
        membre_id="membre-utilisateur",
        email=None,
        permissions=frozenset({PERMISSION_READ, PERMISSION_WRITE}),
        is_superadmin=False,
        origine="admin",
    )


@pytest.fixture
def principal_manage() -> Principal:
    """Membre détenant `eticdocs.manage` **et** `eticdocs.read`."""
    return Principal(
        membre_id="membre-gestionnaire",
        email=None,
        permissions=frozenset({PERMISSION_READ, PERMISSION_MANAGE}),
        is_superadmin=False,
        origine="admin",
        nom_affichage="Camille Gestion",
    )


@pytest.fixture
def entetes() -> Callable[[Principal], dict[str, str]]:
    """Traduit un `Principal` en en-têtes du mode `mock` : une seule source de vérité."""

    def _entetes(principal: Principal) -> dict[str, str]:
        return entetes_mock(
            membre_id=principal.membre_id,
            email=principal.email,
            permissions=tuple(sorted(principal.permissions)),
            is_superadmin=principal.is_superadmin,
            nom_affichage=principal.nom_affichage,
        )

    return _entetes


@pytest.fixture
def entetes_read(
    entetes: Callable[[Principal], dict[str, str]], principal_read: Principal
) -> dict[str, str]:
    return entetes(principal_read)


@pytest.fixture
def entetes_write(
    entetes: Callable[[Principal], dict[str, str]], principal_write: Principal
) -> dict[str, str]:
    return entetes(principal_write)


@pytest.fixture
def entetes_manage(
    entetes: Callable[[Principal], dict[str, str]], principal_manage: Principal
) -> dict[str, str]:
    return entetes(principal_manage)


# --------------------------------------------------------------------------------------
# Carte HubSpot (AUTH-03)
# --------------------------------------------------------------------------------------


@pytest.fixture
def entetes_carte() -> Callable[..., dict[str, str]]:
    """Signe une requête de la carte comme HubSpot le ferait (signature v3).

    `chemin` doit être **exactement** la chaîne passée au client : la signature porte sur
    l'URI émise, query string comprise (`aides.chemin_avec_params` sert à construire les
    deux depuis la même source).
    """

    def _entetes_carte(
        chemin: str,
        *,
        methode: str = "GET",
        corps: bytes = b"",
        secret: str = SECRET_HUBSPOT,
        horodatage_ms: int | None = None,
        signature: str | None = None,
    ) -> dict[str, str]:
        horodatage = str(int(time.time() * 1000) if horodatage_ms is None else horodatage_ms)
        if signature is None:
            signature = signer_v3(
                methode=methode,
                uri=f"{BASE_TEST}{chemin}",
                corps=corps,
                horodatage=horodatage,
                secret=secret,
            )
        return {EN_TETE_SIGNATURE_V3: signature, EN_TETE_HORODATAGE: horodatage}

    return _entetes_carte


#: Route HubSpot lue par `/carte/contexte` pour détecter un renommage de transaction (MET-15).
CHEMIN_TRANSACTION_HUBSPOT = "/crm/v3/objects/deals/"


@pytest.fixture
def transaction_hubspot(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Déclare `GET /crm/v3/objects/deals/{id}` — relu par la carte, la création et la synchro.

    Sans `dealname` explicite, la réponse **dérive le nom du numéro contenu dans l'identifiant
    de transaction** (`DEAL-0421` → « 0421 - … ») avec le type `CE` : le cas nominal est donc
    « transaction cohérente avec l'étude `0421` de type CE », et un test qui veut un écart passe
    le nom ou le type qu'il veut. `transactions` permet de décrire plusieurs transactions
    distinctes dans un même test (`{deal_id: (dealname, type_contrat)}`). Mocké au niveau HTTP,
    comme le reste : c'est le vrai client HubSpot qui est exercé. `proprietes` complète ou
    remplace les autres propriétés rendues (montants, dates).
    """

    def _installer(
        dealname: str | None = None,
        *,
        type_contrat: str | None = "CE",
        statut_http: int | None = None,
        transactions: dict[str, tuple[str, str | None]] | None = None,
        proprietes: dict[str, str] | None = None,
    ) -> respx.Route:
        route = respx_router.route(
            method="GET", host=HOTE_HUBSPOT, path__startswith=CHEMIN_TRANSACTION_HUBSPOT
        )
        if statut_http is not None:
            return route.mock(return_value=httpx.Response(statut_http))

        def _repondre(requete: httpx.Request) -> httpx.Response:
            deal_id = requete.url.path.rsplit("/", 1)[-1]
            if transactions is not None and deal_id in transactions:
                nom, type_deal = transactions[deal_id]
            elif transactions is not None and dealname is None:
                return httpx.Response(404, json={"status": "error", "message": "not found"})
            else:
                chiffres = "".join(c for c in deal_id if c.isdigit())[-4:]
                nom = dealname if dealname is not None else f"{chiffres or '0000'} - Transaction"
                type_deal = type_contrat
            rendues = {"dealname": nom, "type_de_contrat": type_deal, "amount": "1600"}
            rendues.update(proprietes or {})
            return httpx.Response(200, json={"id": deal_id, "properties": rendues})

        return route.mock(side_effect=_repondre)

    return _installer


#: Recherche de transactions — sert à retrouver la convention cadre d'un bon de commande.
CHEMIN_RECHERCHE_TRANSACTIONS = "/crm/v3/objects/deals/search"


@pytest.fixture
def recherche_hubspot(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Déclare `POST /crm/v3/objects/deals/search` avec les transactions rendues.

    `resultats` est une suite de `(deal_id, dealname, type_contrat)`. Le filtrage réel de HubSpot
    n'est pas simulé : le service doit filtrer lui-même sur la forme exacte du nom, et ces tests
    le vérifient en lui rendant volontairement des résultats en trop.
    """

    def _installer(
        resultats: tuple[tuple[str, str, str], ...] = (), *, statut_http: int | None = None
    ) -> respx.Route:
        route = respx_router.route(
            method="POST", host=HOTE_HUBSPOT, path=CHEMIN_RECHERCHE_TRANSACTIONS
        )
        if statut_http is not None:
            return route.mock(return_value=httpx.Response(statut_http))
        return route.mock(
            return_value=httpx.Response(
                200,
                json={
                    "total": len(resultats),
                    "results": [
                        {
                            "id": deal_id,
                            "properties": {"dealname": nom, "type_de_contrat": type_deal},
                        }
                        for deal_id, nom, type_deal in resultats
                    ],
                },
            )
        )

    return _installer


#: Associations sortantes d'une transaction (API v4, libellés inclus) et lecture groupée des
#: contacts : les deux appels de `contacts_associes`, exercés par MET-09 et GEN-01.
MOTIF_ASSOCIATIONS_CONTACTS = r"/crm/v4/objects/deals/[^/]+/associations/contacts"
MOTIF_ASSOCIATIONS_ENTREPRISES = r"/crm/v4/objects/deals/[^/]+/associations/companies"
CHEMIN_BATCH_CONTACTS = "/crm/v3/objects/contacts/batch/read"
CHEMIN_ENTREPRISE_HUBSPOT = "/crm/v3/objects/companies/"


@pytest.fixture
def contacts_hubspot(respx_router: respx.MockRouter) -> Callable[..., None]:
    """Déclare les associations de contacts d'une transaction et leur lecture groupée.

    `contacts` est une suite de `(contact_id, libellés bruts, propriétés)`. Les libellés sont
    les **noms internes** HubSpot (`signataire`, `signataire_decideur`, …) : les traduire est
    le travail de `services/roles_hubspot.py`, et les tests doivent exercer cette traduction,
    pas la court-circuiter.
    """

    def _installer(
        contacts: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (),
        *,
        statut_http: int | None = None,
    ) -> None:
        associations = respx_router.route(
            method="GET", host=HOTE_HUBSPOT, path__regex=MOTIF_ASSOCIATIONS_CONTACTS
        )
        if statut_http is not None:
            associations.mock(return_value=httpx.Response(statut_http))
            return
        associations.mock(
            return_value=httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "toObjectId": identifiant,
                            "associationTypes": [{"label": libelle} for libelle in libelles],
                        }
                        for identifiant, libelles, _ in contacts
                    ]
                },
            )
        )
        respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_BATCH_CONTACTS).mock(
            return_value=httpx.Response(
                200,
                json={
                    "results": [
                        {"id": identifiant, "properties": proprietes}
                        for identifiant, _, proprietes in contacts
                    ]
                },
            )
        )

    return _installer


@pytest.fixture
def entreprise_hubspot(respx_router: respx.MockRouter) -> Callable[..., None]:
    """Déclare l'entreprise associée à une transaction (GEN-01). Aucune par défaut (HUB-06)."""

    def _installer(
        entreprise_id: str | None = None, *, proprietes: dict[str, Any] | None = None
    ) -> None:
        resultats = [] if entreprise_id is None else [{"toObjectId": entreprise_id}]
        respx_router.route(
            method="GET", host=HOTE_HUBSPOT, path__regex=MOTIF_ASSOCIATIONS_ENTREPRISES
        ).mock(return_value=httpx.Response(200, json={"results": resultats}))
        if entreprise_id is not None:
            respx_router.route(
                method="GET", host=HOTE_HUBSPOT, path__startswith=CHEMIN_ENTREPRISE_HUBSPOT
            ).mock(
                return_value=httpx.Response(
                    200, json={"id": entreprise_id, "properties": proprietes or {}}
                )
            )

    return _installer


#: Dirigeants de l'annuaire ETIC Members (AUTH-07), lus par le contexte d'étude (GEN-01).
CHEMIN_OFFICIERS = "/api/ext/v1/directory/officers"


@pytest.fixture
def officiers_annuaire(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Déclare `GET /directory/officers` — les trois sièges d'AUTH-07."""

    def _installer(
        president: dict[str, Any] | None = None,
        secretaire: dict[str, Any] | None = None,
        tresorier: dict[str, Any] | None = None,
        *,
        statut_http: int | None = None,
    ) -> respx.Route:
        route = respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_OFFICIERS)
        if statut_http is not None:
            return route.mock(return_value=httpx.Response(statut_http))
        return route.mock(
            return_value=httpx.Response(
                200,
                json={
                    "president": president,
                    "secretary_general": secretaire,
                    "treasurer": tresorier,
                    "mandate_year": "2026",
                },
            )
        )

    return _installer


@pytest.fixture
def sources_externes(
    transaction_hubspot: Callable[..., respx.Route],
    contacts_hubspot: Callable[..., None],
    entreprise_hubspot: Callable[..., None],
    officiers_annuaire: Callable[..., respx.Route],
) -> Callable[..., None]:
    """Déclare d'un coup les sources externes d'une synchronisation ou d'un contexte.

    Raccourci des tests qui ne portent **pas** sur ces sources (droits, signature, gardes) :
    ils ont besoin que HubSpot et l'annuaire répondent, pas de choisir ce qu'ils répondent.
    """

    def _installer(dealname: str | None = None, *, type_contrat: str | None = "CE") -> None:
        transaction_hubspot(dealname, type_contrat=type_contrat)
        contacts_hubspot()
        entreprise_hubspot()
        officiers_annuaire()

    return _installer


#: Route de l'annuaire ETIC Members qui sert le rapprochement AUTH-04.
CHEMIN_MEMBRES = "/api/ext/v1/directory/members"


def _page_membres(items: list[dict[str, Any]]) -> httpx.Response:
    return httpx.Response(200, json={"items": items, "total": len(items), "limit": 10, "offset": 0})


@pytest.fixture
def annuaire_route(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Route `GET /directory/members`, pilotée par les paramètres reçus (AUTH-04).

    Deux réponses distinctes selon le filtre employé : `hubspot_id` (sans scope contact) ou
    `search` sur l'e-mail. C'est ce qui permet de vérifier que le rapprochement tente bien le
    moins intrusif des deux en premier (NFR-03, NFR-05).
    """

    def _installer(
        *,
        par_hubspot_id: list[dict[str, Any]] | None = None,
        par_email: list[dict[str, Any]] | None = None,
        statut: int | None = None,
    ) -> respx.Route:
        def _repondre(requete: httpx.Request) -> httpx.Response:
            if statut is not None:
                return httpx.Response(statut)
            if requete.url.params.get("hubspot_id"):
                return _page_membres(par_hubspot_id or [])
            if requete.url.params.get("search"):
                return _page_membres(par_email or [])
            return _page_membres([])

        return respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_MEMBRES).mock(
            side_effect=_repondre
        )

    return _installer


#: Route d'ETIC Members qui rend les droits d'un membre à une application (AUTH-06).
CHEMIN_AUTHZ = "/api/ext/v1/authz/permissions"


@pytest.fixture
def droits_carte(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Déclare `GET /authz/permissions` — la source des droits d'une requête de carte.

    Mocké **au niveau HTTP** et non en remplaçant `resoudre_droits_carte` : c'est ce qui fait
    que les tests de la carte couvrent réellement le client, son cache et la traduction des
    erreurs, et qu'ils survivent à un refactoring interne.

    Une requête de carte ne porte aucun jeton : les tests qui veulent seulement *une* carte
    autorisée passent plutôt par les en-têtes du mode `mock` (`entetes_read`), qui
    court-circuitent cette résolution. Cette fixture sert aux tests d'AUTH-06 eux-mêmes.
    """

    def _installer(
        membre_id: str = "M-1",
        *,
        permissions: tuple[str, ...] = (),
        is_superadmin: bool = False,
        status: str = "active",
        statut_http: int | None = None,
    ) -> respx.Route:
        route = respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_AUTHZ)
        if statut_http is not None:
            return route.mock(return_value=httpx.Response(statut_http))
        return route.mock(
            return_value=httpx.Response(
                200,
                json={
                    "member_id": membre_id,
                    "status": status,
                    "permissions": list(permissions),
                    "is_superadmin": is_superadmin,
                },
            )
        )

    return _installer


@pytest.fixture
def chemin_carte() -> Callable[..., str]:
    """Construit un chemin de la carte avec sa query string encodée une seule fois."""
    return chemin_avec_params


# --------------------------------------------------------------------------------------
# Google Drive (INT-03, INT-04)
# --------------------------------------------------------------------------------------


@pytest.fixture
def drive_simule(monkeypatch: pytest.MonkeyPatch) -> FauxServiceDrive:
    """Remplace le seul point qui parle à Google : l'objet `service` du client Drive.

    `googleapiclient` ne passe pas par `httpx` ; `respx` ne le voit donc pas. En simulant le
    service et non le client, tout le code de `DriveClient` reste exercé — y compris les
    paramètres `corpora`/`driveId`/`supportsAllDrives` qui confinent les recherches au Drive
    partagé (INT-05).
    """
    service = FauxServiceDrive()
    monkeypatch.setattr(DriveClient, "_service", lambda self: service)
    return service


# --------------------------------------------------------------------------------------
# Fabriques (`ARCHITECTURE.md` §11)
# --------------------------------------------------------------------------------------


@pytest.fixture
def make_etude(db: Session) -> Callable[..., Etude]:
    """Crée une étude, de type CE par défaut, au numéro unique et conforme (§5.1.1)."""
    compteur = itertools.count(1)

    def _make(
        *,
        numero: str | None = None,
        hubspot_deal_id: str | None = None,
        type_contrat: str = "CE",
        convention_cadre: Etude | None = None,
    ) -> Etude:
        rang = next(compteur)
        numero_effectif = numero if numero is not None else f"{400 + rang:04d}"
        etude = Etude(
            numero=numero_effectif,
            hubspot_deal_id=hubspot_deal_id or f"DEAL-{numero_effectif}",
            type_contrat=type_contrat,
            convention_cadre_id=None if convention_cadre is None else convention_cadre.id,
        )
        db.add(etude)
        db.commit()
        db.refresh(etude)
        return etude

    return _make


@pytest.fixture
def make_type_document(db: Session) -> Callable[..., TypeDocument]:
    """Crée un type de document du référentiel (MET-04, `DATABASE.md` §7)."""
    compteur = itertools.count(1)

    def _make(
        *,
        code: str | None = None,
        libelle: str | None = None,
        famille: str = "contractuel",
        role_destinataire: str = "signataire",
        actif: bool = True,
    ) -> TypeDocument:
        code_effectif = code if code is not None else f"T{next(compteur):02d}"
        type_document = TypeDocument(
            code=code_effectif,
            libelle=libelle or f"Type {code_effectif}",
            famille=famille,
            role_destinataire=role_destinataire,
            actif=actif,
        )
        db.add(type_document)
        db.commit()
        db.refresh(type_document)
        return type_document

    return _make


@pytest.fixture
def make_document(
    db: Session,
    make_etude: Callable[..., Etude],
    make_type_document: Callable[..., TypeDocument],
) -> Callable[..., Document]:
    """Crée un document. Étude et type par défaut sont créés une fois puis réutilisés."""
    compteur = itertools.count(1)
    defauts: dict[str, Any] = {}

    def _make(
        *,
        etude: Etude | None = None,
        type_document: TypeDocument | None = None,
        statut: str = "brouillon",
        nom_fichier: str | None = None,
        drive_file_id: str | None = None,
    ) -> Document:
        if etude is None:
            etude = defauts.setdefault("etude", make_etude())
        if type_document is None:
            type_document = defauts.setdefault("type_document", make_type_document())
        rang = next(compteur)
        document = Document(
            etude_id=etude.id,
            type_document_id=type_document.id,
            drive_file_id=drive_file_id or f"drive-file-{rang}",
            nom_fichier=nom_fichier or f"document-{rang}.pdf",
            statut=statut,
        )
        db.add(document)
        db.commit()
        db.refresh(document)
        return document

    return _make


@pytest.fixture
def make_liaison(db: Session) -> Callable[..., LiaisonCompte]:
    """Crée une liaison `hubspot_user_id ↔ membre` déjà établie (AUTH-05)."""

    def _make(
        *,
        hubspot_user_id: str = "HS-USER-1",
        membre_id: str = "membre-carte",
        methode: str = "sso",
    ) -> LiaisonCompte:
        liaison = LiaisonCompte(
            hubspot_user_id=hubspot_user_id, membre_id=membre_id, methode=methode
        )
        db.add(liaison)
        db.commit()
        db.refresh(liaison)
        return liaison

    return _make
