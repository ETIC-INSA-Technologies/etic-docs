"""Aides partagées de la suite de tests — fonctions pures, sans état.

Tout ce qui a besoin d'une fixture (session, client, fabriques) vit dans `conftest.py` ;
ce module ne contient que des outils réutilisables par plusieurs fichiers de test.
"""

from __future__ import annotations

import ast
import base64
import fnmatch
import functools
import hashlib
import hmac
import importlib.util
import json
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from itertools import count
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import urlencode

import httpx
from etic_auth.erreurs import CODE_INTERDIT, CODE_NON_AUTHENTIFIE
from fastapi.dependencies.models import Dependant
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

import app as paquet_application
from app.core.db import engine
from app.models import (
    AnalysePhasage,
    Balise,
    Base,
    Document,
    DossierSignature,
    Etude,
    EtudeJson,
    EvenementAudit,
)
from app.schemas.etude_json import SCHEMA_VERSION_COURANTE
from app.services import etudes_json

#: Racine du code applicatif — cible des vérifications « par recherche dans le code ».
RACINE_APP: Path = Path(paquet_application.__file__).resolve().parent


def charger_module(chemin: Path) -> ModuleType:
    """Charge un module Python par son chemin — migration Alembic ou script de la CI, dont le
    nom n'est pas importable."""
    specification = importlib.util.spec_from_file_location(chemin.stem, chemin)
    assert specification is not None
    assert specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


# --- Signature v3 HubSpot (AUTH-03) -----------------------------------------------------


#: Encodages que HubSpot décode dans l'URI avant de signer (documentation éditeur
#: « Validating requests », v3), recopiés de la documentation et non du backend.
_DECODES_PAR_HUBSPOT: tuple[tuple[str, str], ...] = (
    ("%3A", ":"),
    ("%2F", "/"),
    ("%3F", "?"),
    ("%40", "@"),
    ("%21", "!"),
    ("%24", "$"),
    ("%27", "'"),
    ("%28", "("),
    ("%29", ")"),
    ("%2A", "*"),
    ("%2C", ","),
    ("%3B", ";"),
)


def uri_comme_hubspot(uri: str) -> str:
    """URI telle que HubSpot la signe : les douze encodages de la documentation décodés,
    en majuscules comme en minuscules. Aucun remplacement ne produit de `%` : l'ordre des
    remplacements est donc sans effet."""
    for encode, caractere in _DECODES_PAR_HUBSPOT:
        uri = uri.replace(encode, caractere).replace(encode.lower(), caractere)
    return uri


def signer_v3(*, methode: str, uri: str, corps: bytes, horodatage: str, secret: str) -> str:
    """`base64(HMAC-SHA256(secret, methode + uri + corps + horodatage))`, **comme HubSpot** :
    `uri` est l'URI émise, décodée ici (`uri_comme_hubspot`) avant d'être signée.

    Réimplémenté ici à partir du **contrat** (`ARCHITECTURE.md` §5.2) plutôt qu'importé de
    `app.auth.hubspot_signature` : un test qui signerait avec le code qu'il vérifie
    passerait encore si les deux dérivaient ensemble. Le décodage en fait partie — l'omettre
    des deux côtés rendait la suite aveugle à l'erreur qui faisait refuser toute la carte.
    """
    base = methode.upper().encode() + uri_comme_hubspot(uri).encode() + corps + horodatage.encode()
    return base64.b64encode(hmac.new(secret.encode(), base, hashlib.sha256).digest()).decode()


def chemin_avec_params(chemin: str, **params: str | None) -> str:
    """Chemin + query string, encodés **une seule fois**.

    La signature v3 porte sur l'URI telle qu'elle part sur le réseau (au décodage de HubSpot
    près, appliqué par `signer_v3`) : construire l'URL et la chaîne signée depuis la même
    fonction est ce qui garantit qu'elles ne divergent pas.
    """
    query = urlencode({cle: valeur for cle, valeur in params.items() if valeur is not None})
    return f"{chemin}?{query}" if query else chemin


def corps_carte(reponse: Any) -> Any:
    """Corps JSON d'une réponse de `/api/v1/carte/*`, sans le relevé que le chronométrage y
    ajoute (`core/chronometrage.py`) : les durées varient d'un appel à l'autre."""
    corps = reponse.json()
    if isinstance(corps, dict):
        corps.pop("chronometrage", None)
    return corps


# --- Lecture de l'audit (NFR-04) --------------------------------------------------------


def _lectures(routeur: Any, chemin: str) -> int:
    return sum(
        1
        for appel in routeur.calls
        if appel.request.method == "GET" and appel.request.url.path == chemin
    )


def lectures_transaction(routeur: Any, hubspot_deal_id: str) -> int:
    """Lectures `GET /crm/objects/2026-09/deals/{id}` reçues par le HubSpot simulé — ce chemin
    exactement : il est aussi le début de celui des associations de la transaction."""
    return _lectures(routeur, f"/crm/objects/2026-09/deals/{hubspot_deal_id}")


def lectures_associations_contacts(routeur: Any, hubspot_deal_id: str) -> int:
    """Lectures des associations de contacts d'une transaction reçues par le HubSpot simulé."""
    return _lectures(routeur, f"/crm/objects/2026-09/deals/{hubspot_deal_id}/associations/contacts")


def appels(routeur: Any, methode: str, prefixe: str) -> int:
    """Appels `methode` reçus par le service simulé sur un chemin qui commence par `prefixe`."""
    return sum(
        1
        for appel in routeur.calls
        if appel.request.method == methode and appel.request.url.path.startswith(prefixe)
    )


# --- Référentiel des balises (§15.15) ---------------------------------------------------


def rattacher_balise(
    db: Session, type_document: Any, cle: str, source: str, format_: str = "texte"
) -> Balise:
    """Rattache au type la balise `cle` du référentiel, créée au besoin.

    Une clé est unique dans tout le référentiel : deux types qui emploient `{{numero}}` partagent
    la même balise. La redemander avec une autre source ou un autre format est une erreur du test,
    pas une seconde définition.
    """
    balise = db.scalar(select(Balise).where(Balise.cle == cle))
    if balise is None:
        balise = Balise(cle=cle, titre=cle, source=source, format=format_)
        db.add(balise)
    assert (balise.source, balise.format) == (source, format_), f"« {cle} » déjà définie"
    if balise not in type_document.balises:
        type_document.balises.append(balise)
    db.commit()
    return balise


def evenements_audit(db: Session, *, action: str | None = None) -> Sequence[EvenementAudit]:
    """Journal d'audit courant, du plus ancien au plus récent.

    `expire_all()` d'abord : la session du test et celle de la requête partagent la même
    connexion SQLite, mais pas la même carte d'identité d'objets.
    """
    db.expire_all()
    requete = select(EvenementAudit).order_by(EvenementAudit.id)
    if action is not None:
        requete = requete.where(EvenementAudit.action == action)
    return db.execute(requete).scalars().all()


def compter(db: Session, modele: type) -> int:
    """Nombre de lignes d'un modèle, relu comme `evenements_audit` (`expire_all()` d'abord)."""
    db.expire_all()
    return db.scalar(select(func.count()).select_from(modele)) or 0


# --- Minimisation des données (NFR-05) --------------------------------------------------


def base_contient(motif: str) -> bool:
    """Vrai si `motif` apparaît **où que ce soit** dans la base.

    Balaye toutes les tables et toutes les colonnes : c'est ce qui permet d'affirmer qu'un
    e-mail de rapprochement n'est persisté nulle part (NFR-05), et pas seulement qu'il est
    absent de la colonne qu'on avait en tête.
    """
    with engine.connect() as connexion:
        for table in Base.metadata.sorted_tables:
            for ligne in connexion.execute(select(table)):
                if motif in json.dumps(list(ligne), default=str, ensure_ascii=False):
                    return True
    return False


# --- Vérification « par recherche dans le code » (MET-03) -------------------------------
# Plusieurs fichiers de test balayent tout `app/` : sources et arbres sont mis en cache pour la
# session (le code ne change pas pendant qu'elle tourne), chaque module n'est lu et analysé
# qu'une fois. Les arbres sont **partagés** : un test les parcourt, il ne les modifie jamais.


@functools.cache
def source(chemin: Path) -> str:
    """Texte d'un module, lu une seule fois par session."""
    return chemin.read_text(encoding="utf-8")


@functools.cache
def arbre_ast(chemin: Path) -> ast.Module:
    """Arbre syntaxique d'un module, analysé une seule fois par session — en lecture seule."""
    return ast.parse(source(chemin), filename=str(chemin))


@functools.cache
def noeuds_ast(chemin: Path) -> tuple[ast.AST, ...]:
    """Tous les nœuds de `arbre_ast(chemin)`, dans l'ordre d'`ast.walk`, parcourus une fois.

    Les balayages d'`app/` (MET-03, MET-13, stubs…) parcourent les mêmes arbres : chacun refaisait
    son `ast.walk`, le plus coûteux de leurs travaux une fois l'analyse en cache.
    """
    return tuple(ast.walk(arbre_ast(chemin)))


def _identifiants_docstrings(chemin: Path) -> set[int]:
    porteurs = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    identifiants: set[int] = set()
    for noeud in noeuds_ast(chemin):
        if not isinstance(noeud, porteurs):
            continue
        corps = noeud.body
        if (
            corps
            and isinstance(corps[0], ast.Expr)
            and isinstance(corps[0].value, ast.Constant)
            and isinstance(corps[0].value.value, str)
        ):
            identifiants.add(id(corps[0].value))
    return identifiants


def litteraux_operants(chemin: Path) -> list[str]:
    """Chaînes littérales **opérantes** d'un module Python : docstrings exclues.

    Une prose d'avertissement qui cite un nom interne HubSpot est utile ; une chaîne qui le
    *manipule* hors du module de mapping est un bug MET-03. L'analyse AST est ce qui permet
    de distinguer les deux, là où un `grep` confondrait tout.
    """
    docstrings = _identifiants_docstrings(chemin)
    return [
        noeud.value
        for noeud in noeuds_ast(chemin)
        if isinstance(noeud, ast.Constant)
        and isinstance(noeud.value, str)
        and id(noeud) not in docstrings
    ]


@functools.cache
def modules_applicatifs() -> tuple[Path, ...]:
    """Tous les modules Python de `app/`, triés — l'ordre rend les échecs reproductibles."""
    return tuple(sorted(RACINE_APP.rglob("*.py")))


#: Dossiers des tests du front et de la carte, et de leurs aides (`src/test/`, `test-utils/`).
DOSSIERS_DE_TEST = frozenset({"test", "test-utils"})


def sources_front(dossier: Path, motif: str, *, sans_tests: bool = False) -> list[Path]:
    """Fichiers de `dossier` (front ou carte) qui répondent à `motif`, triés.

    `node_modules` est élagué avant la descente : les dépendances de la carte sont installées
    **sous** `hubspot-card/src`, et un `rglob` y lisait des milliers de fichiers tiers.
    `sans_tests` écarte aussi les tests (`*.test.*`) et leurs aides : ce qu'un test lit ne dit
    rien de ce que lit le code livré.
    """
    exclus = {"node_modules"} | (DOSSIERS_DE_TEST if sans_tests else set())
    trouves = []
    for parent, sous_dossiers, fichiers in dossier.walk():
        sous_dossiers[:] = [nom for nom in sous_dossiers if nom not in exclus]
        trouves += [
            parent / nom
            for nom in fichiers
            if fnmatch.fnmatch(nom, motif) and not (sans_tests and ".test." in nom)
        ]
    return sorted(trouves)


# --- Coût en requêtes -------------------------------------------------------------------


@contextmanager
def requetes_sql() -> Iterator[list[str]]:
    """Requêtes SQL émises dans le bloc, dans l'ordre — pour chiffrer le coût d'un chemin.

    Écoute le moteur de l'application : la session du test et celles des requêtes HTTP
    passent toutes par lui. Un test compare des **décomptes** ou cherche un motif (`SELECT`
    après un `flush`), jamais un texte SQL complet, qui changerait avec SQLAlchemy.
    """
    requetes: list[str] = []

    def _noter(_connexion: Any, _curseur: Any, instruction: str, *_args: Any) -> None:
        requetes.append(instruction)

    event.listen(engine, "before_cursor_execute", _noter)
    try:
        yield requetes
    finally:
        event.remove(engine, "before_cursor_execute", _noter)


def lectures_etudes_json(requetes: list[str]) -> list[str]:
    """Lectures de la table `etudes_json` parmi les requêtes relevées par `requetes_sql`."""
    return [
        requete
        for requete in requetes
        if requete.lstrip().upper().startswith("SELECT") and "FROM etudes_json" in requete
    ]


def resynchronisation_de(db: Session, etude: Etude) -> etudes_json.Resynchronisation:
    """Resynchronisation telle que la génération la passe au contexte d'étude
    (`contexte_etude.agreger`) : la ligne `etudes_json` de l'étude et son modèle validé, comme
    les reconstruit `generation/fenetre.py`. Sans HubSpot : les tests du contexte simulent ses
    pannes. Une étude sans JSON en reçoit un réduit à son identité."""
    ligne = etudes_json.chercher(db, etude.id)
    if ligne is None:
        payload = etudes_json._appliquer_identite_serveur(
            {"schema_version": SCHEMA_VERSION_COURANTE}, etude
        )
        ligne = EtudeJson(
            etude_id=etude.id, payload=payload, schema_version=SCHEMA_VERSION_COURANTE
        )
        db.add(ligne)
        db.commit()
    return etudes_json.Resynchronisation(ligne=ligne, modele=etudes_json.modele_valide(ligne))


def analyse_de(db: Session, etude: Etude) -> AnalysePhasage:
    """L'analyse de phasage de l'étude, relue en base (la session a pu la voir avant)."""
    db.expire_all()
    return db.query(AnalysePhasage).filter(AnalysePhasage.etude_id == etude.id).one()


def json_etude_de(db: Session, etude: Etude) -> dict[str, Any]:
    """Le JSON d'étude tel qu'il est en base."""
    db.expire_all()
    return dict(db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one().payload)


def version_json_lue(client: Any, entetes: dict[str, str], etude_id: int) -> str | None:
    """`updated_at` servi par `GET /etudes/{id}/json`, `None` sans JSON : le verrou optimiste de
    l'édition, renvoyé tel quel comme le fait l'admin."""
    lu = client.get(f"/api/v1/etudes/{etude_id}/json", headers=entetes)
    return lu.json()["updated_at"] if lu.status_code == 200 else None


def fichiers_crees(drive_simule: Any) -> list[str]:
    """Noms des fichiers (pas des dossiers) créés dans le Drive simulé."""
    return [
        appel["body"]["name"]
        for appel in drive_simule.parametres("create")
        if not appel["body"].get("mimeType", "").endswith("folder")
    ]


def gardes_de(dependant: Dependant) -> set[str]:
    """Noms des dépendances d'une route, à toute profondeur."""
    noms: set[str] = set()
    for dependance in dependant.dependencies:
        noms.add(getattr(dependance.call, "__name__", ""))
        noms |= gardes_de(dependance)
    return noms


# --- Confort ----------------------------------------------------------------------------


def erreur(reponse: Any) -> dict[str, Any]:
    """Enveloppe d'erreur d'une réponse (`ARCHITECTURE.md` §3.3), avec un échec lisible."""
    charge = reponse.json()
    assert "error" in charge, f"réponse sans enveloppe d'erreur : {charge!r}"
    return charge["error"]


def erreur_members(statut: int) -> httpx.Response:
    """Erreur d'ETIC Members, toujours dans son enveloppe : un `4xx` nu vient d'un intermédiaire
    (routeur en redéploiement) et se rejoue comme une panne (`INTEGRATIONS.md` §0)."""
    code = {
        401: CODE_NON_AUTHENTIFIE,
        403: CODE_INTERDIT,
        404: "not_found",
        409: "conflict",
        422: "validation_error",
    }
    return httpx.Response(
        statut,
        json={"error": {"code": code.get(statut, f"http_{statut}"), "message": "Refus."}},
    )


_JETONS_RETOUR = count(1)
#: Instant d'envoi, et de fin d'un dossier clos, des dossiers de `dossier_signature`.
INSTANT_SIGNATURE = datetime(2026, 10, 29, 10, 0, tzinfo=UTC)


def dossier_signature(
    document: Document, *, statut: str = "envoye", **champs: Any
) -> DossierSignature:
    """Un dossier de signature du document, **non ajouté** à la session : ouvert par défaut, un
    dossier clos reçoit sa date de fin (`ck_dossiers_signature_termine_le`)."""
    valeurs: dict[str, Any] = {
        "document_id": document.id,
        "fournisseur": "factice",
        "dossier_externe_id": None,
        "statut": statut,
        "suivi": [{"ordre": 1, "role": "president", "statut": "envoye", "horodatage": None}],
        "jeton_retour_empreinte": f"empreinte-{next(_JETONS_RETOUR)}",
        "envoye_par": "membre-gestionnaire",
        "envoye_le": INSTANT_SIGNATURE,
        "termine_le": None if statut in {"envoye", "brouillon"} else INSTANT_SIGNATURE,
    }
    return DossierSignature(**(valeurs | champs))
