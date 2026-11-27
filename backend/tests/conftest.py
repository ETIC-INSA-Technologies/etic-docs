"""Socle de la suite de tests — `ARCHITECTURE.md` §11.

L'environnement (SQLite mémoire, `AUTH_MODE=mock`, hôtes externes en `.test`) est posé par
`tests/__init__.py`, **avant** tout import de `app.*` — voir la docstring de ce fichier.

Ce module fournit :

- l'application FastAPI construite **une fois par session** — compiler les schémas Pydantic
  de chaque route coûte plusieurs secondes, et rien dans l'app n'est mutable entre deux
  tests ; de même le `TestClient` et son `lifespan`, la fixture `client` le remettant à neuf
  pour chaque test ;
- l'isolation entre tests : tables vidées et **états globaux purgés** (cache de settings,
  cache d'introspection SSO, cache des dirigeants, client Drive partagé, correspondance
  HubSpot en vigueur, fournisseur de signature factice) ;
- des **fabriques** (`make_etude`, `make_document`, `make_type_document`, `make_liaison`,
  `liaison_carte`) : un test lisible ne construit pas ses lignes à la main ;
- les identités (`principal_read`, `principal_write`, `principal_manage`) et leurs en-têtes, plus
  `entetes_carte` qui signe une requête de la carte HubSpot, `requete_carte` qui l'envoie
  (routes `CHEMIN_CARTE_*`) et `droits_carte` qui déclare la réponse de `/authz/permissions` —
  la source des droits d'une requête de carte (AUTH-06) ;
- les routes d'ETIC Members à simuler (`route_token`, `route_introspect`, annuaire, droits) ;
- `respx_router`, filet garantissant qu'**aucun test ne sort sur le réseau**.
"""

from __future__ import annotations

import itertools
import json
import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
import respx
from etic_auth import AuthEtic
from etic_auth.members import CHEMIN_INTROSPECT, CHEMIN_ME, CHEMIN_REVOKE, CHEMIN_TOKEN
from fastapi import FastAPI
from sqlalchemy import Table, delete, insert, select
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.testclient import TestClient

from app.auth.deps import Principal, entetes_mock, get_principal, principal_mock
from app.auth.hubspot_signature import EN_TETE_HORODATAGE, EN_TETE_SIGNATURE_V3
from app.auth.reponses_carte import vider_reponses_retenues
from app.core.config import check_startup_configuration, get_settings
from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE
from app.core.db import SessionLocal, engine
from app.core.limitation_debit import reinitialiser_limitation_debit
from app.core.logging import set_correlation_id
from app.core.natures import NATURES
from app.integrations.annuaire import vider_cache_officiers
from app.integrations.base import fermer_clients_partages
from app.integrations.docs_slides import DocsSlidesClient, reinitialiser_client_docs_slides
from app.integrations.drive import DriveClient, reinitialiser_client_drive
from app.integrations.hubspot import (
    CorrespondanceHubSpot,
    installer_correspondance,
    vider_cache_definitions,
    vider_cache_proprietaires,
)
from app.integrations.ia.factice import FournisseurIAFactice
from app.integrations.signature import FACTICE_PARTAGE
from app.integrations.signature.factice import FournisseurSignatureFactice
from app.integrations.signature.liveconsent import vider_cache_jeton_liveconsent
from app.main import create_app
from app.models import Base, Document, Etude, EvenementAudit, LiaisonCompte, TypeDocument
from app.services import analyse_phasage, parametres, statuts_document
from app.services.noms_membres import vider_cache_noms
from app.services.types_document import vider_cache_templates
from seeds.seed import semer_types_reference
from tests import BASE_TEST, HOTE_ETIC_MEMBERS, HOTE_HUBSPOT, PORTAIL_HUBSPOT, SECRET_HUBSPOT
from tests.aides import chemin_avec_params, erreur_members, signer_v3
from tests.faux_drive import FauxServiceDocsSlides, FauxServiceDrive
from tests.phasage_exemples import installateur_hubspot

# --------------------------------------------------------------------------------------
# États globaux (`ARCHITECTURE.md` §11)
# --------------------------------------------------------------------------------------

#: Instance unique du fournisseur de signature factice (INT-06) : celle que sert la fabrique
#: `fournisseur_signature()` en dev, purgée entre deux tests.
FOURNISSEUR_SIGNATURE: FournisseurSignatureFactice = FACTICE_PARTAGE

#: Authentifications des applications construites par la suite (`application`) : leurs caches
#: d'introspection et de droits sont purgés entre deux tests.
AUTHENTIFICATIONS: list[AuthEtic] = []


def _purger_etats_globaux() -> None:
    """Remet à zéro tout ce qui survit à une requête.

    Sans cette purge, un test qui modifie l'environnement laisserait un `Settings` périmé
    dans le cache `lru_cache`, et un test d'annuaire laisserait ses dirigeants en cache pour
    le suivant — deux sources d'échecs qui ne dépendent que de l'ordre de collecte.
    """
    get_settings.cache_clear()
    for auth in AUTHENTIFICATIONS:
        auth.client.vider_caches()
    vider_cache_officiers()
    vider_reponses_retenues()
    vider_cache_noms()
    vider_cache_definitions()
    vider_cache_proprietaires()
    vider_cache_templates()
    reinitialiser_limitation_debit()
    reinitialiser_client_drive()
    reinitialiser_client_docs_slides()
    installer_correspondance(CorrespondanceHubSpot())
    FOURNISSEUR_SIGNATURE.reinitialiser()
    vider_cache_jeton_liveconsent()
    set_correlation_id(None)


def _vider_tables() -> None:
    """Vide toutes les tables dans l'ordre inverse des dépendances (FK actives sur SQLite)."""
    with engine.begin() as connexion:
        for table in reversed(Base.metadata.sorted_tables):
            if table.name == "etudes":
                # Clé étrangère réflexive `ON DELETE RESTRICT` (un BC référence sa CC) : SQLite
                # la vérifie ligne à ligne, les bons de commande partent donc en premier.
                connexion.execute(delete(table).where(table.c.convention_cadre_id.is_not(None)))
            if table.name == "documents":
                # Même raison : un avenant référence son document d'origine (§15.14).
                connexion.execute(delete(table).where(table.c.document_parent_id.is_not(None)))
            connexion.execute(delete(table))


@pytest.fixture(scope="session", autouse=True)
def _schema() -> Iterator[None]:
    """Crée le schéma une fois par session (`create_all`, pas Alembic : SQLite)."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _isolation(_schema: None) -> Iterator[None]:
    """Base vierge et états globaux propres pour chaque test.

    Les tables ne sont vidées qu'**après** : `_schema` les crée vides, et ce démontage
    s'exécute même quand le test échoue — un second vidage en entrée ne trouverait rien.
    Les états globaux, eux, sont purgés des deux côtés : c'est gratuit, et rien ne garantit
    qu'aucun import ou fixture de session ne les ait remplis avant le premier test.
    """
    _purger_etats_globaux()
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


async def _principal_admin_de_test(request: Request) -> Principal:
    """Principal d'une route de l'admin dans la suite : celui des en-têtes `X-Mock-*` de la
    requête (`entetes_manage`…), sinon celui de la vraie session (`get_principal`).

    L'admin n'a aucun mode « mock » hors des tests : `etic_auth` n'en offre pas, et cette
    dérogation n'existe que par `dependency_overrides`, posée ici. Elle laisse aux tests de la
    session (`sso`) le vrai chemin, et aux autres une identité par requête.
    """
    return principal_mock(request, origine="admin") or await get_principal(request)


@pytest.fixture(scope="session")
def application() -> FastAPI:
    """Application construite **une fois par session** (`ARCHITECTURE.md` §11)."""
    app = create_app()
    AUTHENTIFICATIONS.append(app.state.auth)
    app.dependency_overrides[get_principal] = _principal_admin_de_test
    return app


@pytest.fixture(scope="session")
def _client_session(application: FastAPI) -> Iterator[TestClient]:
    """Client ouvert **une fois par session** : le `lifespan` ne tourne qu'une fois.

    Ouvrir un `TestClient` démarre un thread (portail anyio) et le `lifespan` complet, soit
    3 ms environ ; à 1 300 tests, c'était le premier coût de la suite. Les tests du démarrage
    appellent eux-mêmes ce que le `lifespan` enchaîne, ou ouvrent leur propre `TestClient`.
    """
    with TestClient(application) as testeur:
        yield testeur


@pytest.fixture
def client(_client_session: TestClient) -> Iterator[TestClient]:
    """Client HTTP de la session, remis à neuf pour le test.

    `check_startup_configuration` (NFR-02) est rejoué ici : chaque test vérifie au passage que
    la configuration de la suite — environnement modifié par le test compris — est valide,
    comme le faisait le `lifespan` d'un client par test. Les cookies (session de l'admin,
    liaison de la carte) ne passent pas d'un test à l'autre, et les pools HTTP sortants
    (`fermer_clients_partages`, celui d'`etic_auth`) sont fermés à la fin du test, comme à
    l'arrêt de l'application.
    """
    check_startup_configuration(get_settings())
    yield _client_session
    _client_session.cookies.clear()
    _client_session.portal.call(fermer_clients_partages)
    _client_session.portal.call(_client_session.app.state.auth.fermer)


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


#: Un membre de l'annuaire par son identifiant (`DIRECTORY_API.md` §3.3) : le nom de l'auteur
#: d'un document (`services/noms_membres.py`).
MOTIF_MEMBRE_ANNUAIRE = r"^/api/ext/v1/directory/members/(?P<membre_id>[^/]+)$"


@pytest.fixture(autouse=True)
def noms_annuaire(respx_router: respx.MockRouter) -> dict[str, str | int | dict[str, Any]]:
    """`GET /directory/members/{id}`, déclaré pour **chaque** test : toute liste de documents
    nomme ses auteurs. Le test renseigne le dictionnaire — `membre_id` → `display_name`, le
    corps entier (`{"has_photo": True}`), ou un statut HTTP à répondre ; un membre absent répond
    `404`, comme un membre inconnu."""
    noms: dict[str, str | int | dict[str, Any]] = {}

    def _repondre(request: httpx.Request, membre_id: str) -> httpx.Response:
        nom = noms.get(membre_id, 404)
        if isinstance(nom, int):
            return erreur_members(nom)
        if isinstance(nom, dict):
            return httpx.Response(200, json=nom)
        return httpx.Response(200, json={"display_name": nom})

    respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path__regex=MOTIF_MEMBRE_ANNUAIRE
    ).mock(side_effect=_repondre)
    return noms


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

    L'horodatage par défaut est **strictement croissant** d'un appel à l'autre : deux requêtes
    identiques signées dans la même milliseconde porteraient la même signature, et l'anti-rejeu
    des actions de la carte (NFR-09) refuserait la seconde. Un test qui veut *vraiment* rejouer
    une requête réutilise le même dictionnaire d'en-têtes, ce qui le dit explicitement.
    """
    dernier_ms = 0

    def _entetes_carte(
        chemin: str,
        *,
        methode: str = "GET",
        corps: bytes = b"",
        secret: str = SECRET_HUBSPOT,
        horodatage_ms: int | None = None,
        signature: str | None = None,
    ) -> dict[str, str]:
        nonlocal dernier_ms
        if horodatage_ms is None:
            horodatage_ms = dernier_ms = max(int(time.time() * 1000), dernier_ms + 1)
        horodatage = str(horodatage_ms)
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


#: Routes de la carte HubSpot — une seule définition pour toute la suite.
CHEMIN_CARTE_CONTEXTE = "/api/v1/carte/contexte"
CHEMIN_CARTE_RESUME = "/api/v1/carte/resume"
CHEMIN_CARTE_CONTENU = "/api/v1/carte/contenu"
CHEMIN_CARTE_RESYNC = "/api/v1/carte/resynchroniser"
CHEMIN_CARTE_CORRIGER = "/api/v1/carte/corriger"
CHEMIN_CARTE_ETUDES = "/api/v1/carte/etudes"

#: `userId` que HubSpot ajoute par défaut aux requêtes de carte de la suite ; les tests le lient
#: au membre `M-1` (`make_liaison(hubspot_user_id="HS-1", membre_id="M-1")`).
USER_ID_CARTE = "HS-1"


@pytest.fixture
def requete_carte(
    client: TestClient, entetes_carte: Callable[..., dict[str, str]]
) -> Callable[..., httpx.Response]:
    """Envoie une requête de la carte telle que HubSpot la relaie : signée, `userId` en query.

    - `params` complètent la query string (`hubspot_deal_id`, `userEmail`…) ;
      `user_id=None` retire `userId`, pour une requête signée **sans identité** ;
    - `portal_id` est le `portalId` que HubSpot ajoute toujours — celui d'ETIC par défaut ;
      `None` le retire ;
    - `corps` (dictionnaire sérialisé en JSON, ou octets bruts) fait un `POST` par défaut ; les
      octets signés sont exactement ceux envoyés ;
    - `entetes_droits` : en-têtes du mode `mock` (`entetes_read`…) qui fixent les droits du compte
      lié sans passer par `/authz/permissions` ; sans eux, ce sont les droits déclarés par
      `droits_carte` qui s'appliquent.

    Un test qui éprouve la signature elle-même (URI ou corps modifiés après signature) garde un
    appel explicite à `entetes_carte` : cette aide, elle, signe toujours ce qu'elle envoie.
    """

    def _requete(
        chemin_base: str,
        *,
        corps: dict[str, Any] | bytes | None = None,
        methode: str | None = None,
        entetes_droits: dict[str, str] | None = None,
        user_id: str | None = USER_ID_CARTE,
        portal_id: str | None = PORTAIL_HUBSPOT,
        **params: str | None,
    ) -> httpx.Response:
        chemin = chemin_avec_params(chemin_base, **params, userId=user_id, portalId=portal_id)
        contenu = json.dumps(corps).encode() if isinstance(corps, dict) else corps
        methode = methode or ("GET" if contenu is None else "POST")
        entetes = {
            **entetes_carte(chemin, methode=methode, corps=contenu or b""),
            **(entetes_droits or {}),
        }
        if contenu is not None:
            entetes["Content-Type"] = "application/json"
        return client.request(methode, chemin, content=contenu, headers=entetes)

    return _requete


#: Route HubSpot lue par `/carte/contexte` pour détecter un renommage de transaction (MET-15).
#: Le chemin seul : celui des associations de la transaction le prolonge, et ne doit pas s'y
#: confondre.
MOTIF_TRANSACTION_HUBSPOT = r"^/crm/objects/2026-09/deals/[^/]+$"


@pytest.fixture
def entreprises_associees_hubspot() -> dict[str, str]:
    """Entreprise associée aux transactions, partagée par `entreprise_hubspot`, qui la déclare,
    et `transaction_hubspot`, qui la rapporte avec la transaction (`associations=companies`)."""
    return {}


@pytest.fixture
def transaction_hubspot(
    respx_router: respx.MockRouter, entreprises_associees_hubspot: dict[str, str]
) -> Callable[..., respx.Route]:
    """Déclare `GET /crm/objects/2026-09/deals/{id}` — relu par la carte, la création et la synchro.

    Sans `dealname` explicite, la réponse **dérive le nom du numéro contenu dans l'identifiant
    de transaction** (`DEAL-0421` → « 0421 - … ») avec le type `CE` : le cas nominal est donc
    « transaction cohérente avec l'étude `0421` de type CE », et un test qui veut un écart passe
    le nom ou le type qu'il veut. `transactions` permet de décrire plusieurs transactions
    distinctes dans un même test (`{deal_id: (dealname, type_contrat)}`). Mocké au niveau HTTP,
    comme le reste : c'est le vrai client HubSpot qui est exercé. `proprietes` complète ou
    remplace les autres propriétés rendues (montants, dates).

    L'entreprise déclarée par `entreprise_hubspot` est rapportée comme HubSpot le fait quand la
    lecture demande `associations=companies` : deux fois, une par type d'association
    (principale, sans libellé) ; sans entreprise, la clé `associations` est omise.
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
            method="GET", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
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
            corps: dict[str, Any] = {"id": deal_id, "properties": rendues}
            entreprise_id = entreprises_associees_hubspot.get("id")
            if entreprise_id is not None and "companies" in requete.url.params.get(
                "associations", ""
            ):
                corps["associations"] = {
                    "companies": {
                        "results": [
                            {"id": entreprise_id, "type": "deal_to_company"},
                            {"id": entreprise_id, "type": "deal_to_company_unlabeled"},
                        ]
                    }
                }
            return httpx.Response(200, json=corps)

        return route.mock(side_effect=_repondre)

    return _installer


@pytest.fixture
def transaction_hubspot_modifiable(
    respx_router: respx.MockRouter, transaction_hubspot: Callable[..., respx.Route]
) -> Callable[[dict[str, str]], list[dict[str, str]]]:
    """Une transaction dont les montants s'écrivent (§15.39) : chaque `PATCH` met à jour les
    propriétés que rendent les lectures suivantes. Rend la liste des écritures reçues, une
    entrée par `PATCH` — les propriétés sous leur nom du portail, telles qu'envoyées."""

    def _installer(proprietes: dict[str, str]) -> list[dict[str, str]]:
        etat = dict(proprietes)
        ecritures: list[dict[str, str]] = []
        transaction_hubspot(proprietes=etat)

        def _ecrire(requete: httpx.Request) -> httpx.Response:
            ecrites = json.loads(requete.content)["properties"]
            ecritures.append(ecrites)
            etat.update(ecrites)
            deal_id = requete.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"id": deal_id, "properties": ecrites})

        respx_router.route(
            method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
        ).mock(side_effect=_ecrire)
        return ecritures

    return _installer


#: Recherche de transactions — sert à retrouver la convention cadre d'un bon de commande.
CHEMIN_RECHERCHE_TRANSACTIONS = "/crm/objects/2026-09/deals/search"


@pytest.fixture
def recherche_hubspot(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Déclare `POST /crm/objects/2026-09/deals/search` avec les transactions rendues.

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


#: Lignes d'une transaction (§15.41) : associations, lecture groupée, création, modification et
#: suppression par lot.
MOTIF_ASSOCIATIONS_LIGNES = r"/crm/objects/2026-09/deals/(?P<deal>[^/]+)/associations/line_items"
CHEMIN_LIGNES = "/crm/objects/2026-09/line_items"


def _montant_ligne(proprietes: dict[str, Any]) -> str:
    """Le montant que HubSpot calcule : quantité × prix, remise en pourcentage déduite."""

    def nombre(nom: str) -> float:
        valeur = proprietes.get(nom)
        return float(valeur) if valeur not in (None, "") else 0.0

    montant = nombre("quantity") * nombre("price") * (1 - nombre("hs_discount_percentage") / 100)
    return f"{montant:.2f}"


@pytest.fixture(autouse=True)
def lignes_hubspot(respx_router: respx.MockRouter) -> dict[str, dict[str, dict[str, Any]]]:
    """Lignes de transaction simulées (§15.41), actives sur **chaque** test : transaction →
    ligne → propriétés (en texte, comme HubSpot les sert). Vides par défaut ; un test en pose
    en remplissant le dictionnaire rendu, et y lit ce qu'ETIC Docs a écrit.

    Une ligne créée reçoit un identifiant `L<n>` et sa date de création ; son montant (`amount`)
    est recalculé à chaque écriture, comme HubSpot le fait."""
    lignes: dict[str, dict[str, dict[str, Any]]] = {}
    compteur = itertools.count(1)

    def associations(_requete: httpx.Request, deal: str) -> httpx.Response:
        resultats = [{"toObjectId": identifiant} for identifiant in lignes.get(deal, {})]
        return httpx.Response(200, json={"results": resultats})

    def par_id() -> dict[str, dict[str, Any]]:
        return {i: p for lignes_deal in lignes.values() for i, p in lignes_deal.items()}

    def lire(requete: httpx.Request) -> httpx.Response:
        connues = par_id()
        resultats = [
            {"id": entree["id"], "properties": dict(connues[entree["id"]])}
            for entree in json.loads(requete.content)["inputs"]
            if entree["id"] in connues
        ]
        return httpx.Response(200, json={"results": resultats})

    def creer(requete: httpx.Request) -> httpx.Response:
        corps = json.loads(requete.content)
        deal = corps["associations"][0]["to"]["id"]
        identifiant = f"L{next(compteur)}"
        proprietes = {**corps["properties"], "createdate": "2099-01-01T00:00:00.000Z"}
        proprietes["amount"] = _montant_ligne(proprietes)
        lignes.setdefault(deal, {})[identifiant] = proprietes
        return httpx.Response(201, json={"id": identifiant, "properties": proprietes})

    def modifier(requete: httpx.Request) -> httpx.Response:
        connues = par_id()
        for entree in json.loads(requete.content)["inputs"]:
            proprietes = connues[entree["id"]]
            proprietes.update(entree["properties"])
            proprietes["amount"] = _montant_ligne(proprietes)
        return httpx.Response(200, json={"results": []})

    def archiver(requete: httpx.Request) -> httpx.Response:
        for entree in json.loads(requete.content)["inputs"]:
            for lignes_deal in lignes.values():
                lignes_deal.pop(entree["id"], None)
        return httpx.Response(204)

    respx_router.route(method="GET", host=HOTE_HUBSPOT, path__regex=MOTIF_ASSOCIATIONS_LIGNES).mock(
        side_effect=associations
    )
    respx_router.route(method="POST", host=HOTE_HUBSPOT, path=f"{CHEMIN_LIGNES}/batch/read").mock(
        side_effect=lire
    )
    respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_LIGNES).mock(side_effect=creer)
    respx_router.route(method="POST", host=HOTE_HUBSPOT, path=f"{CHEMIN_LIGNES}/batch/update").mock(
        side_effect=modifier
    )
    respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path=f"{CHEMIN_LIGNES}/batch/archive"
    ).mock(side_effect=archiver)
    return lignes


#: Associations sortantes d'une transaction (libellés inclus) et lecture groupée des
#: contacts : les deux appels de `contacts_associes`. GEN-01 fait les deux ; la
#: resynchronisation (MET-09), qui ne lit que les libellés, se contente du premier.
MOTIF_ASSOCIATIONS_CONTACTS = r"/crm/objects/2026-09/deals/[^/]+/associations/contacts"
MOTIF_ASSOCIATIONS_ENTREPRISES = r"/crm/objects/2026-09/deals/[^/]+/associations/companies"
CHEMIN_BATCH_CONTACTS = "/crm/objects/2026-09/contacts/batch/read"
CHEMIN_ENTREPRISE_HUBSPOT = "/crm/objects/2026-09/companies/"


@pytest.fixture
def contacts_hubspot(respx_router: respx.MockRouter) -> Callable[..., respx.Route | None]:
    """Déclare les associations de contacts d'une transaction et leur lecture groupée.

    `contacts` est une suite de `(contact_id, libellés bruts, propriétés)`. Les libellés sont
    les **libellés affichés** que l'API sert (« Client.e », « Signataire », …), jamais les
    noms internes : les traduire est le travail de `services/roles_hubspot.py`, et les tests
    doivent exercer cette traduction, pas la court-circuiter. Rend la route de la lecture
    groupée, pour vérifier qui l'emprunte.
    """

    def _installer(
        contacts: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (),
        *,
        statut_http: int | None = None,
    ) -> respx.Route | None:
        associations = respx_router.route(
            method="GET", host=HOTE_HUBSPOT, path__regex=MOTIF_ASSOCIATIONS_CONTACTS
        )
        if statut_http is not None:
            associations.mock(return_value=httpx.Response(statut_http))
            return None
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
        return respx_router.route(
            method="POST", host=HOTE_HUBSPOT, path=CHEMIN_BATCH_CONTACTS
        ).mock(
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
def entreprise_hubspot(
    respx_router: respx.MockRouter, entreprises_associees_hubspot: dict[str, str]
) -> Callable[..., None]:
    """Déclare l'entreprise associée à une transaction (GEN-01). Aucune par défaut (HUB-06).

    Servie par les deux chemins du client : l'association, et la lecture de la transaction
    qui la rapporte (`transaction_hubspot`)."""

    def _installer(
        entreprise_id: str | None = None, *, proprietes: dict[str, Any] | None = None
    ) -> None:
        entreprises_associees_hubspot.pop("id", None)
        if entreprise_id is not None:
            entreprises_associees_hubspot["id"] = entreprise_id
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


@pytest.fixture
def definitions_hubspot(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Déclare les propriétés du portail pour un objet (`GET /crm/properties/2026-09/{objet}`).

    Chaque définition est un dictionnaire comme HubSpot en sert (`name`, `label`, `type`,
    `options`, `hidden`…) ; `name` suffit, le reste est complété au plus simple. Lues par la
    configuration d'une balise (`services/balises.py`) et par la génération, qui imprime le
    libellé d'une option (§15.15).
    """

    def _installer(
        objet: str, *definitions: dict[str, Any], statut_http: int | None = None
    ) -> respx.Route:
        route = respx_router.route(
            method="GET", host=HOTE_HUBSPOT, path=f"/crm/properties/2026-09/{objet}"
        )
        if statut_http is not None:
            return route.mock(return_value=httpx.Response(statut_http, json={"message": "x"}))
        resultats = [
            {"label": d["name"], "type": "string", "groupName": "", "options": [], **d}
            for d in definitions
        ]
        return route.mock(return_value=httpx.Response(200, json={"results": resultats}))

    return _installer


@pytest.fixture
def lecture_groupee_hubspot(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Déclare `POST /crm/objects/2026-09/{objet}/batch/read` : propriétés par identifiant.

    C'est la lecture des propriétés du portail que les balises désignent (§15.15). Les contacts
    ont déjà la leur (`contacts_hubspot`) : cette fixture sert la transaction et l'entreprise.
    Comme HubSpot, seules les propriétés demandées sont rendues.
    """

    def _installer(objet: str, valeurs: dict[str, dict[str, Any]]) -> respx.Route:
        def _repondre(requete: httpx.Request) -> httpx.Response:
            corps = json.loads(requete.content)
            demandees = set(corps["properties"])
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": entree["id"],
                            "properties": {
                                nom: valeur
                                for nom, valeur in valeurs.get(entree["id"], {}).items()
                                if nom in demandees
                            },
                        }
                        for entree in corps["inputs"]
                        if entree["id"] in valeurs
                    ]
                },
            )

        return respx_router.route(
            method="POST", host=HOTE_HUBSPOT, path=f"/crm/objects/2026-09/{objet}/batch/read"
        ).mock(side_effect=_repondre)

    return _installer


#: Dirigeants de l'annuaire ETIC Members (AUTH-07), lus par le contexte d'étude (GEN-01).
CHEMIN_OFFICIERS = "/api/ext/v1/directory/officers"


@pytest.fixture
def officiers_annuaire(respx_router: respx.MockRouter) -> Callable[..., respx.Route]:
    """Déclare `GET /directory/officers` — les sièges d'AUTH-07.

    Honore `seats=` comme l'annuaire (`DIRECTORY_API.md` §3.1) : sans lui, les trois sièges ;
    avec lui, les seuls sièges demandés, les autres **absents** de la réponse.
    """

    def _installer(
        president: dict[str, Any] | None = None,
        secretaire: dict[str, Any] | None = None,
        tresorier: dict[str, Any] | None = None,
        *,
        statut_http: int | None = None,
    ) -> respx.Route:
        route = respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_OFFICIERS)
        if statut_http is not None:
            return route.mock(return_value=erreur_members(statut_http))
        sieges = {"president": president, "secretary_general": secretaire, "treasurer": tresorier}

        def _repondre(request: httpx.Request) -> httpx.Response:
            demandes = {s for s in request.url.params.get("seats", "").split(",") if s}
            servis = {s: m for s, m in sieges.items() if not demandes or s in demandes}
            return httpx.Response(200, json={**servis, "mandate_year": "2026"})

        return route.mock(side_effect=_repondre)

    return _installer


@pytest.fixture
def sources_externes(
    transaction_hubspot: Callable[..., respx.Route],
    contacts_hubspot: Callable[..., respx.Route | None],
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
                return erreur_members(statut)
            if requete.url.params.get("hubspot_id"):
                return _page_membres(par_hubspot_id or [])
            if requete.url.params.get("search"):
                return _page_membres(par_email or [])
            return _page_membres([])

        return respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_MEMBRES).mock(
            side_effect=_repondre
        )

    return _installer


@pytest.fixture
def route_token(respx_router: respx.MockRouter) -> respx.Route:
    """`POST /sso/token` d'ETIC Members — l'échange du code au retour du SSO, à simuler."""
    return respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_TOKEN)


@pytest.fixture
def route_introspect(respx_router: respx.MockRouter) -> respx.Route:
    """`POST /sso/introspect` d'ETIC Members — la validation du jeton d'une session, à simuler."""
    return respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_INTROSPECT)


#: Jetons que rend le SSO simulé (`sso`), pour les retrouver dans les appels amont.
JETON_ACCES = "jeton-acces-du-membre"
JETON_RAFRAICHISSEMENT = "jeton-rafraichissement-du-membre"


def reponse_jeton(
    membre_id: str,
    *,
    acces: str = JETON_ACCES,
    rafraichissement: str = JETON_RAFRAICHISSEMENT,
    expires_in: int = 3600,
    email: str = "membre@etic-insa.com",
    nom: str = "Camille Membre",
) -> dict[str, Any]:
    """Corps de `POST /sso/token` (`AUTHENTICATION.md` §3.3, §5)."""
    return {
        "access_token": acces,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "refresh_token": rafraichissement,
        "refresh_expires_in": 2_592_000,
        "member": {"id": membre_id, "email": email, "display_name": nom},
    }


def reponse_introspection(
    membre_id: str,
    *,
    permissions: tuple[str, ...] = (),
    statut: str = "active",
    email: str | None = "membre@etic-insa.com",
    nom: str | None = "Camille Membre",
    is_superadmin: bool = False,
) -> dict[str, Any]:
    """Corps de `POST /sso/introspect` pour un jeton actif (`AUTHENTICATION.md` §3.4)."""
    return {
        "active": True,
        "member_id": membre_id,
        "email": email,
        "display_name": nom,
        "status": statut,
        "permissions": list(permissions),
        "is_superadmin": is_superadmin,
        "app_code": "eticdocs",
    }


class SSOSimule:
    """ETIC Members simulé pour la connexion de l'admin (`etic_auth`) : routes amont et flux.

    `connecter` déroule ce que fait un navigateur — `/auth/login`, puis le retour au
    `/auth/callback` avec le `state` reçu — contre les réponses déclarées par `membre`. Le
    cookie de session reste dans le client de test.
    """

    def __init__(self, routeur: respx.MockRouter, token: respx.Route, introspect: respx.Route):
        self.token = token
        self.introspect = introspect
        #: `GET /me` au nom du membre : préférences d'interface, lues par `/auth/me`.
        self.profil = routeur.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_ME).mock(
            return_value=httpx.Response(200, json={"preferences": {"theme": "system"}})
        )
        self.revoke = routeur.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_REVOKE).mock(
            return_value=httpx.Response(200)
        )

    def membre(
        self,
        membre_id: str = "M-1",
        *,
        permissions: tuple[str, ...] = (),
        statut: str = "active",
        email: str = "membre@etic-insa.com",
        nom: str = "Camille Membre",
        is_superadmin: bool = False,
        expires_in: int = 3600,
    ) -> None:
        """Déclare le membre que le SSO connecte : échange de code et introspection."""
        self.token.mock(
            return_value=httpx.Response(
                200, json=reponse_jeton(membre_id, expires_in=expires_in, email=email, nom=nom)
            )
        )
        self.introspect.mock(
            return_value=httpx.Response(
                200,
                json=reponse_introspection(
                    membre_id,
                    permissions=permissions,
                    statut=statut,
                    email=email,
                    nom=nom,
                    is_superadmin=is_superadmin,
                ),
            )
        )

    @staticmethod
    def retour(client: TestClient, depart: httpx.Response) -> httpx.Response:
        """Retour d'ETIC Members au callback, avec le `state` de `depart` (302 du login)."""
        assert depart.status_code == 302, depart.text
        state = httpx.URL(depart.headers["location"]).params["state"]
        return client.get(
            "/api/v1/auth/callback",
            params={"code": "code-sso", "state": state},
            follow_redirects=False,
        )

    def connecter(self, client: TestClient, membre_id: str = "M-1", **membre: Any) -> None:
        """Ouvre une session de l'admin pour `membre_id` (options : celles de `membre`)."""
        self.membre(membre_id, **membre)
        retour = self.retour(client, client.get("/api/v1/auth/login", follow_redirects=False))
        assert retour.status_code == 302, retour.text
        assert "erreur=" not in retour.headers["location"], retour.headers["location"]


@pytest.fixture
def sso(
    respx_router: respx.MockRouter, route_token: respx.Route, route_introspect: respx.Route
) -> SSOSimule:
    """ETIC Members simulé pour ouvrir une vraie session de l'admin (`SSOSimule`)."""
    return SSOSimule(respx_router, route_token, route_introspect)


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
            return route.mock(return_value=erreur_members(statut_http))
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
    monkeypatch.setattr(DriveClient, "_service", lambda self, delai=None: service)
    return service


@pytest.fixture
def client_drive(drive_simule: FauxServiceDrive) -> DriveClient:
    """Client visant un Drive partagé et une racine explicites — jamais « My Drive »."""
    return DriveClient(
        service_account_json='{"type": "service_account"}',
        shared_drive_id="DRIVE-ETIC",
        racine_id="RACINE",
    )


@pytest.fixture
def docs_slides_simule(
    monkeypatch: pytest.MonkeyPatch, drive_simule: FauxServiceDrive
) -> FauxServiceDocsSlides:
    """Remplace le seul point qui parle aux API Docs et Slides : leurs services (GEN-03).

    Construit **autour** du faux Drive : copier un template, remplir ses balises puis l'exporter
    voit bien le **même** document par trois API, comme en production. Les pannes programmées
    (`drive_simule.erreur`) et le journal des appels sont ceux du Drive — un seul compte de
    service, une seule simulation à régler.
    """
    service = FauxServiceDocsSlides(drive_simule)
    monkeypatch.setattr(DocsSlidesClient, "_service", lambda self, mime_type, delai=None: service)
    return service


# --------------------------------------------------------------------------------------
# Fabriques (`ARCHITECTURE.md` §11)
# --------------------------------------------------------------------------------------


@pytest.fixture
def ia_factice(
    monkeypatch: pytest.MonkeyPatch, db: Session, principal_manage: Principal
) -> FournisseurIAFactice:
    """Le double du fournisseur d'IA, câblé à la place du vrai (INT-08, §5.6).

    Deux effets, tous deux nécessaires à un dépôt de phasage :

    - `analyse_phasage.fournisseur_ia` rend ce double, et **aucun appel réseau ne part**
      (`respx_router` le vérifierait de toute façon) ;
    - la clé API est enregistrée : le dépôt la lit avant de toucher au Drive, et la refuserait
      sinon (INT-09).

    Rien n'est programmé par défaut : un test qui déclenche une analyse sans dire ce que l'IA
    rend obtient `reponse_non_programmee`, donc une analyse `echouee` — un double qui
    inventerait une extraction plausible serait le défaut que PHA-02 écarte.
    """
    fournisseur = FournisseurIAFactice()
    parametres.definir(
        db,
        cle=parametres.CLE_IA_CLE_API,
        valeur="sk-test-cle-api-factice-0421",
        principal=principal_manage,
    )
    db.commit()
    monkeypatch.setattr(analyse_phasage, "fournisseur_ia", lambda _db: fournisseur)
    return fournisseur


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
        titre: str | None = None,
    ) -> Etude:
        rang = next(compteur)
        numero_effectif = numero if numero is not None else f"{400 + rang:04d}"
        etude = Etude(
            numero=numero_effectif,
            hubspot_deal_id=hubspot_deal_id or f"DEAL-{numero_effectif}",
            type_contrat=type_contrat,
            titre=titre,
            convention_cadre_id=None if convention_cadre is None else convention_cadre.id,
        )
        db.add(etude)
        db.commit()
        db.refresh(etude)
        return etude

    return _make


# --- Étude et CRM communs : un module qui veut les siens redéclare la fixture du même nom ---


@pytest.fixture
def etude(make_etude: Callable[..., Etude]) -> Etude:
    """L'étude 0421, de la transaction `DEAL-0421` que sert `transaction_hubspot`. Une CE : les
    suites de phasage en dépendent, c'est le type de contrat qui a un phasage technique (§5.6)."""
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def hubspot(
    transaction_hubspot: Callable[..., Any],
    contacts_hubspot: Callable[..., Any],
    entreprise_hubspot: Callable[..., Any],
    officiers_annuaire: Callable[..., Any],
) -> Callable[..., None]:
    """Déclare la transaction et ses contacts associés (`installateur_hubspot`)."""
    return installateur_hubspot(
        transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
    )


@pytest.fixture
def make_type_document(db: Session) -> Callable[..., TypeDocument]:
    """Crée un **type libre** du référentiel (MET-04, `DATABASE.md` §7).

    Le code d'une nature (`CE`, `RM`…) est refusé, comme par l'API (`409 code_reserve`) : un
    type de référence vient du seed, par la fixture `type_reference`. Sans liens d'avenant ni
    `accepte_avenants` d'office : le test les pose s'il en parle.
    """
    compteur = itertools.count(1)

    def _make(
        *,
        code: str | None = None,
        libelle: str | None = None,
        famille: str = "contractuel",
        role_destinataire: str = "signataire",
        archive: bool = False,
        accepte_avenants: bool = False,
    ) -> TypeDocument:
        code_effectif = code if code is not None else f"T{next(compteur):02d}"
        assert code_effectif not in NATURES, (
            f"{code_effectif} est le code d'une nature : prendre `type_reference`"
        )
        type_document = TypeDocument(
            code=code_effectif,
            libelle=libelle or f"Type {code_effectif}",
            famille=famille,
            role_destinataire=role_destinataire,
            archive=archive,
            accepte_avenants=accepte_avenants,
        )
        db.add(type_document)
        db.commit()
        db.refresh(type_document)
        return type_document

    return _make


#: Colonnes que la base horodate elle-même : laissées hors de l'instantané, elles prennent
#: l'heure de chaque test, comme au semis.
_HORODATAGES = frozenset({"created_at", "updated_at"})


@pytest.fixture(scope="session")
def _instantane_types_reference(_schema: None) -> list[tuple[Table, list[dict[str, Any]]]]:
    """Les lignes que `semer_types_reference` écrit, relevées **une fois par session**.

    Le seed est joué dans une transaction annulée aussitôt : la base n'en garde rien. Ne reste
    que l'instantané, que `types_reference` réinsère en une instruction par table — re-semer
    les dix-sept types à chaque test (lectures, insertions une à une, journal) coûtait ~5 ms.
    Les tables relevées sont celles que le seed a remplies (sauf son journal), dans l'ordre
    des clés étrangères : une table que le seed se mettrait à écrire suit d'elle-même.
    """
    instantane = []
    with engine.connect() as connexion, connexion.begin() as transaction:
        semer_types_reference(connexion)
        for table in Base.metadata.sorted_tables:
            if table is EvenementAudit.__table__:
                continue
            colonnes = [colonne for colonne in table.c if colonne.name not in _HORODATAGES]
            lignes = [dict(ligne) for ligne in connexion.execute(select(*colonnes)).mappings()]
            if lignes:
                instantane.append((table, lignes))
        transaction.rollback()
    return instantane


@pytest.fixture
def types_reference(
    db: Session, _instantane_types_reference: list[tuple[Table, list[dict[str, Any]]]]
) -> dict[str, TypeDocument]:
    """Les dix-sept types de référence et leurs liens d'avenant de départ, tels que le démarrage
    les sème (`seeds/seed.py::semer_types_reference`), par code.

    Le schéma de test vient de `create_all`, vidé entre deux tests : sans cette fixture, la base
    d'un test n'a aucun type. Les lignes viennent de l'instantané du seed relevé une fois par
    session (`_instantane_types_reference`), identifiants compris. Validé aussitôt : la requête
    HTTP du test les voit.

    Le journal que le seed écrit (une entrée par type créé) n'est pas reproduit : le test part
    d'un journal vide, comme s'il commençait après le démarrage. `tests/test_seed.py` éprouve
    ces entrées, sans cette fixture.
    """
    for table, lignes in _instantane_types_reference:
        db.execute(insert(table), lignes)
    db.commit()
    return {
        type_document.code: type_document
        for type_document in db.query(TypeDocument).filter(TypeDocument.nature.is_not(None))
    }


@pytest.fixture
def type_reference(
    db: Session, types_reference: dict[str, TypeDocument]
) -> Callable[..., TypeDocument]:
    """Un type de référence semé (`types_reference`), modifié pour le test :
    `type_reference("CE", template_drive_file_id="T-CE", archive=True)`.

    **La** façon de fabriquer un type de référence : tel que le seed le crée — libellé, famille,
    rôle destinataire, `accepte_avenants` et liens d'avenant de départ de sa nature (CEAV et CERU
    → CE…) —, puis chaque modification posée par attribut, relations comprises
    (`types_avenant=[]` retire les liens semés). Les dix-sept sont semés dès que le test demande
    la fixture.
    """

    def _type(code: str, **modifications: Any) -> TypeDocument:
        type_document = types_reference[code]
        for champ, valeur in modifications.items():
            setattr(type_document, champ, valeur)
        db.commit()
        db.refresh(type_document)
        return type_document

    return _type


@pytest.fixture
def make_document(
    db: Session,
    make_etude: Callable[..., Etude],
    make_type_document: Callable[..., TypeDocument],
) -> Callable[..., Document]:
    """Crée un document. Étude et type par défaut sont créés une fois puis réutilisés.

    `hubspot_contact_id` pose l'intervenant désigné (MET-16) ; la fabrique ne vérifie pas la
    famille du type — c'est le rôle du service d'import, qu'un test de filtre n'a pas à
    traverser pour se donner un jeu de données.
    """
    compteur = itertools.count(1)
    defauts: dict[str, Any] = {}

    def _make(
        *,
        etude: Etude | None = None,
        type_document: TypeDocument | None = None,
        statut: str = "brouillon",
        nom_fichier: str | None = None,
        drive_file_id: str | None = None,
        hubspot_contact_id: str | None = None,
        cree_par: str | None = None,
    ) -> Document:
        # Pas de `setdefault(…, make_etude())` : l'argument serait évalué à chaque appel et
        # créerait une étude et un type orphelins par document.
        if etude is None:
            if "etude" not in defauts:
                defauts["etude"] = make_etude()
            etude = defauts["etude"]
        if type_document is None:
            if "type_document" not in defauts:
                defauts["type_document"] = make_type_document()
            type_document = defauts["type_document"]
        rang = next(compteur)
        document = Document(
            etude_id=etude.id,
            type_document_id=type_document.id,
            drive_file_id=drive_file_id or f"drive-file-{rang}",
            nom_fichier=nom_fichier or f"document-{rang}.pdf",
            statut=statut,
            signe_le=statuts_document.signe_le(statut),
            hubspot_contact_id=hubspot_contact_id,
            cree_par=cree_par,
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


@pytest.fixture
def liaison_carte(make_liaison: Callable[..., LiaisonCompte]) -> LiaisonCompte:
    """Compte HubSpot `USER_ID_CARTE` déjà lié au membre `M-1` — celui qu'emploie `requete_carte`.

    Pour les fichiers dont tous les tests ouvrent la carte d'un compte lié. Un test qui fait
    varier l'utilisateur ou vise un compte non lié appelle `make_liaison` lui-même.
    """
    return make_liaison(hubspot_user_id=USER_ID_CARTE, membre_id="M-1")
