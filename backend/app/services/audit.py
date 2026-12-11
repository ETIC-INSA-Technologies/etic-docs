"""Journal d'audit des actions sensibles — NFR-04 (`ARCHITECTURE.md` §10, `DATABASE.md` §4.7).

Trois invariants portés ici :

1. **Append-only.** Ce module n'expose aucune fonction de modification ni de suppression, et
   l'API n'expose aucun endpoint d'écriture sur le journal. La garantie est doublée au
   niveau des droits PostgreSQL (`eticdocs_app` : `INSERT`/`SELECT` seulement,
   `DATABASE.md` §9) — l'absence d'endpoint est une politique, les droits sont une barrière.

2. **`flush` sans `commit`.** L'entrée rejoint la transaction de l'appelant, ouverte par
   `core/db.py::get_db` et validée avant l'envoi de la réponse. Une mutation annulée (exception,
   rollback) annule donc aussi son entrée d'audit : un journal qui affirmerait un import
   qui n'a pas eu lieu serait pire que pas de journal du tout. Corollaire : le `flush`
   remonte immédiatement une violation de contrainte, à l'endroit du code qui l'a causée.

3. **Rien de secret n'entre dans `details`.** `rediger()` masque récursivement les clés
   sensibles avant écriture. C'est un filet de sécurité, pas une dispense : on ne passe pas
   un jeton à `enregistrer()` en comptant dessus.

Séquence obligatoire de toute mutation sensible (`ARCHITECTURE.md` §2.1) :
**(1) contrôle de permission → (2) travail en transaction → (3) `audit.enregistrer`.**
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final

from sqlalchemy import Select, select
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core.constants import ACTEUR_TYPES
from app.core.errors import invalid_request
from app.core.logging import cle_sensible, get_correlation_id
from app.models import EvenementAudit
from app.services.tri import ordonner, paginer

#: Clés de tri acceptées par `lister()` — miroir de `schemas.audit.TriAudit`.
TRIS: Final[dict[str, tuple[Any, ...]]] = {
    "horodatage": (EvenementAudit.horodatage,),
    "acteur_id": (EvenementAudit.acteur_id,),
    "action": (EvenementAudit.action,),
    "cible_type": (EvenementAudit.cible_type, EvenementAudit.cible_id),
    "cible_id": (EvenementAudit.cible_id,),
}

if TYPE_CHECKING:
    # Import différé volontaire : `auth/liaison.py` journalise le liage de compte et importe
    # donc ce module, tandis que `auth/deps.py` importe `auth/liaison.py`. Importer
    # `Principal` au runtime fermerait le cycle
    # `auth.deps -> auth.liaison -> services.audit -> auth.deps`.
    # `Principal` n'est utilisé ici que comme **annotation**, et `from __future__ import
    # annotations` en tête de module fait que ces annotations ne sont jamais évaluées à
    # l'exécution — aucune fonction de ce module n'est un handler FastAPI.
    from app.auth.deps import Principal

# --- Vocabulaire d'actions stable (`DATABASE.md` §4.7) ---------------------------------
# Ces chaînes sont un contrat : elles sont écrites en base, relues par l'écran d'audit et
# filtrables par l'API. On n'en renomme aucune sans migration de données.

ACTION_DOCUMENT_IMPORT: Final[str] = "document.import"
ACTION_DOCUMENT_STATUT: Final[str] = "document.statut"
#: Génération d'un document (GEN-03) — `details.choix` nomme la régénération quand il y en a
#: une : `remplacement` d'un brouillon, `nouveau` document après confirmation (GEN-06, NFR-04).
ACTION_DOCUMENT_GENERATION: Final[str] = "document.generation"
ACTION_DOCUMENT_EXPORT_PDF: Final[str] = "document.export_pdf"
#: Document de livrable rattaché à un autre livrable de son étude (MET-20).
ACTION_DOCUMENT_LIVRABLE: Final[str] = "document.livrable"
#: Document renommé depuis l'admin, son fichier Drive avec lui
#: (`services/renommage_document.py`).
ACTION_DOCUMENT_RENOMMAGE: Final[str] = "document.renommage"
#: Suppression d'un document non signé, son fichier mis à la corbeille du Drive
#: (`services/suppression_document.py`).
ACTION_DOCUMENT_SUPPRESSION: Final[str] = "document.suppression"
#: Confirmation des taux de rétribution des intervenants (GEN-08).
ACTION_RETRIBUTION_CONFIRMATION: Final[str] = "retribution.confirmation"
#: Frais de gestion et éco-participation fixés depuis la carte, écrits dans HubSpot (§15.39).
ACTION_FRAIS_FIXATION: Final[str] = "frais.fixation"
#: Prix, JEH et montant d'ETIC Docs reportés dans la transaction HubSpot (§15.39).
ACTION_TRANSACTION_ALIGNEMENT_MONTANTS: Final[str] = "transaction.alignement_montants"
#: Type de contrat de l'étude écrit dans la transaction HubSpot, qui se trompait (§5.1.1).
ACTION_TRANSACTION_ECRITURE_TYPE: Final[str] = "transaction.ecriture_type"
#: Dates et garantie du JSON d'étude écrites dans la transaction HubSpot (§5.1.1).
ACTION_TRANSACTION_ECRITURE_DATES: Final[str] = "transaction.ecriture_dates"
#: Acompte enregistré dans la fenêtre de génération d'une PC, CE ou BC (GEN-18).
ACTION_ACOMPTE_CONFIRMATION: Final[str] = "acompte.confirmation"
#: Type de client enregistré dans la fenêtre de génération (GEN-14).
ACTION_TYPE_CLIENT_CONFIRMATION: Final[str] = "type_client.confirmation"
#: Lignes de recette de l'échéancier choisies dans la fenêtre de génération (GEN-13).
ACTION_RECETTES_CONFIRMATION: Final[str] = "recettes.confirmation"
#: Description et objectifs d'une convention cadre enregistrés à sa génération (GEN-20).
ACTION_SYNTHESE_CC_CONFIRMATION: Final[str] = "synthese_cc.confirmation"
ACTION_JSON_EDITION: Final[str] = "json.edition"
ACTION_JSON_RESYNCHRONISATION: Final[str] = "json.resynchronisation"
#: Phases ou livrables corrigés dans la fenêtre de génération (GEN-17).
ACTION_JSON_CORRECTION: Final[str] = "json.correction"
#: Lignes et montants des phases corrigées écrits dans HubSpot (GEN-17, §15.41).
ACTION_CORRECTION_HUBSPOT: Final[str] = "json.correction_hubspot"
ACTION_TYPE_MODIFICATION: Final[str] = "type.modification"
#: Suppression d'un type de document que plus aucun document n'utilise (ADM-03).
ACTION_TYPE_SUPPRESSION: Final[str] = "type.suppression"
#: Référentiel des balises, partagé par les types de documents (ADM-03, §15.15). Le rattachement
#: d'une balise à un type est une `type.modification` (`details.operation = "balises"`). L'import
#: des balises de référence écrit les mêmes, par l'acteur système (`details.origine = "import"`).
ACTION_BALISE_CREATION: Final[str] = "balise.creation"
ACTION_BALISE_MODIFICATION: Final[str] = "balise.modification"
ACTION_BALISE_SUPPRESSION: Final[str] = "balise.suppression"
ACTION_COMPTE_LIAGE: Final[str] = "compte.liage"
#: Création d'une étude (cahier §5.1.1), y compris la CC créée automatiquement avec un BC.
ACTION_ETUDE_CREATION: Final[str] = "etude.creation"
#: Identité d'une étude (identifiant, type de contrat, convention cadre) alignée sur sa
#: transaction HubSpot, et étude rattachée à une autre transaction (cahier §5.1.1).
ACTION_ETUDE_ALIGNEMENT_HUBSPOT: Final[str] = "etude.alignement_hubspot"
ACTION_ETUDE_RATTACHEMENT: Final[str] = "etude.rattachement"
#: Suppression d'une étude d'ETIC Docs (`services/suppression_etude.py`).
ACTION_ETUDE_SUPPRESSION: Final[str] = "etude.suppression"
#: Détection et levée d'une incohérence étude ↔ transaction (cahier §5.1.1).
ACTION_INCOHERENCE_DETECTION: Final[str] = "incoherence.detection"
ACTION_INCOHERENCE_LEVEE: Final[str] = "incoherence.levee"

#: Cycle de vie d'une analyse de phasage technique (PHA-07) : dépôt du PDF, appel au
#: fournisseur d'IA, contexte complémentaire rédigé par l'utilisateur, revérification sans
#: appel, répartition des JEH saisie, application confirmée et abandon. Chacune est une action
#: qui a **eu lieu** — un dépôt refusé reste un log applicatif, comme partout ailleurs.
ACTION_PHASAGE_DEPOT: Final[str] = "phasage.depot"
ACTION_PHASAGE_ANALYSE: Final[str] = "phasage.analyse"
ACTION_PHASAGE_CONTEXTE: Final[str] = "phasage.contexte"
ACTION_PHASAGE_REVERIFICATION: Final[str] = "phasage.reverification"
ACTION_PHASAGE_REPARTITION: Final[str] = "phasage.repartition"
#: Phases ou livrables d'une analyse prête corrigés dans son aperçu (PHA-06, GEN-17).
ACTION_PHASAGE_CORRECTION: Final[str] = "phasage.correction"
ACTION_PHASAGE_APPLICATION: Final[str] = "phasage.application"
#: Montants écrits dans HubSpot après l'application d'un phasage (§15.39).
ACTION_PHASAGE_MONTANTS: Final[str] = "phasage.montants"
ACTION_PHASAGE_ABANDON: Final[str] = "phasage.abandon"

#: Extension du vocabulaire (`DATABASE.md` §4.7 se termine par « … » : la liste est ouverte).
#: NFR-04 n'exige pas d'auditer les paramètres, mais un paramètre applicatif modifié change
#: le comportement du système : ne pas savoir qui l'a changé serait un angle mort.
ACTION_PARAMETRE_MODIFICATION: Final[str] = "parametre.modification"

#: Signature électronique d'un document (Lot 3, SIG-10) : envoi, annulation et relance par un
#: membre ; issue constatée chez le prestataire, par l'acteur système (rappel ou balayage) —
#: signé, ou refusé, expiré, annulé (`details.statut`, `details.motif_fin`).
ACTION_DOCUMENT_SIGNATURE_ENVOI: Final[str] = "document.signature_envoi"
ACTION_DOCUMENT_SIGNATURE_ANNULATION: Final[str] = "document.signature_annulation"
ACTION_DOCUMENT_SIGNATURE_RELANCE: Final[str] = "document.signature_relance"
ACTION_DOCUMENT_SIGNATURE_SIGNE: Final[str] = "document.signature_signe"
ACTION_DOCUMENT_SIGNATURE_ECHEC: Final[str] = "document.signature_echec"

#: Canal Slack des intervenants créé ou repris depuis la carte (HUB-14) : `details.cree`, le
#: nombre d'invités et d'introuvables — ni e-mail ni identifiant Slack de personne (MET-18).
ACTION_SLACK_CANAL_INTERVENANTS: Final[str] = "slack.canal_intervenants"

ACTIONS_CONNUES: Final[tuple[str, ...]] = (
    ACTION_DOCUMENT_IMPORT,
    ACTION_DOCUMENT_STATUT,
    ACTION_DOCUMENT_GENERATION,
    ACTION_DOCUMENT_EXPORT_PDF,
    ACTION_DOCUMENT_LIVRABLE,
    ACTION_DOCUMENT_RENOMMAGE,
    ACTION_DOCUMENT_SUPPRESSION,
    ACTION_RETRIBUTION_CONFIRMATION,
    ACTION_FRAIS_FIXATION,
    ACTION_ACOMPTE_CONFIRMATION,
    ACTION_TYPE_CLIENT_CONFIRMATION,
    ACTION_RECETTES_CONFIRMATION,
    ACTION_SYNTHESE_CC_CONFIRMATION,
    ACTION_JSON_EDITION,
    ACTION_JSON_RESYNCHRONISATION,
    ACTION_JSON_CORRECTION,
    ACTION_CORRECTION_HUBSPOT,
    ACTION_TYPE_MODIFICATION,
    ACTION_TYPE_SUPPRESSION,
    ACTION_BALISE_CREATION,
    ACTION_BALISE_MODIFICATION,
    ACTION_BALISE_SUPPRESSION,
    ACTION_COMPTE_LIAGE,
    ACTION_PARAMETRE_MODIFICATION,
    ACTION_ETUDE_CREATION,
    ACTION_ETUDE_ALIGNEMENT_HUBSPOT,
    ACTION_TRANSACTION_ALIGNEMENT_MONTANTS,
    ACTION_TRANSACTION_ECRITURE_TYPE,
    ACTION_TRANSACTION_ECRITURE_DATES,
    ACTION_ETUDE_RATTACHEMENT,
    ACTION_ETUDE_SUPPRESSION,
    ACTION_INCOHERENCE_DETECTION,
    ACTION_INCOHERENCE_LEVEE,
    ACTION_PHASAGE_DEPOT,
    ACTION_PHASAGE_ANALYSE,
    ACTION_PHASAGE_CONTEXTE,
    ACTION_PHASAGE_REVERIFICATION,
    ACTION_PHASAGE_REPARTITION,
    ACTION_PHASAGE_CORRECTION,
    ACTION_PHASAGE_APPLICATION,
    ACTION_PHASAGE_MONTANTS,
    ACTION_PHASAGE_ABANDON,
    ACTION_DOCUMENT_SIGNATURE_ENVOI,
    ACTION_DOCUMENT_SIGNATURE_ANNULATION,
    ACTION_DOCUMENT_SIGNATURE_RELANCE,
    ACTION_DOCUMENT_SIGNATURE_SIGNE,
    ACTION_DOCUMENT_SIGNATURE_ECHEC,
    ACTION_SLACK_CANAL_INTERVENANTS,
)

#: Types de cible usuels (`DATABASE.md` §4.7). Liste ouverte, non contraignante.
CIBLE_ETUDE: Final[str] = "etude"
CIBLE_DOCUMENT: Final[str] = "document"
CIBLE_TYPE_DOCUMENT: Final[str] = "type_document"
CIBLE_BALISE: Final[str] = "balise"
CIBLE_LIAISON_COMPTE: Final[str] = "liaison_compte"
CIBLE_PARAMETRE: Final[str] = "parametre"
CIBLE_INCOHERENCE: Final[str] = "incoherence"
#: Analyse de phasage technique (§5.6) — cible des actions `phasage.*`.
CIBLE_ANALYSE_PHASAGE: Final[str] = "analyse_phasage"

ACTEUR_MEMBRE: Final[str] = "membre"
ACTEUR_SYSTEME: Final[str] = "systeme"

#: `domaine.action`, minuscules : forme du vocabulaire de `DATABASE.md` §4.7. Contrôlée pour
#: qu'une coquille (« Document.Import ») ne crée pas une action fantôme invisible des filtres.
_MOTIF_ACTION: Final[re.Pattern[str]] = re.compile(r"\A[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*\Z")


# --- Rédaction des valeurs sensibles ----------------------------------------------------

#: Les clés masquées sont celles de `core/logging.py::CLES_SENSIBLES` — une seule liste pour
#: les journaux et pour l'audit.
VALEUR_REDIGEE: Final[str] = "[REDIGE]"

#: Bornes de `details` : le journal doit rester lisible et la table légère. Une valeur
#: tronquée est signalée par le suffixe « … » plutôt que silencieusement coupée.
_PROFONDEUR_MAX: Final[int] = 6
_LONGUEUR_MAX_TEXTE: Final[int] = 2000
_ELEMENTS_MAX_LISTE: Final[int] = 100


def rediger(valeur: Any, *, _profondeur: int = 0) -> Any:
    """Copie `valeur` en masquant les secrets et en bornant sa taille.

    Le masquage porte sur le **nom des clés** : une valeur secrète rangée sous une clé
    anodine passe au travers, d'où la règle « on ne passe pas de secret à `enregistrer` ».
    """
    if _profondeur >= _PROFONDEUR_MAX:
        return "[TRONQUE]"

    if isinstance(valeur, dict):
        return {
            str(cle): (
                VALEUR_REDIGEE
                if cle_sensible(str(cle))
                else rediger(sous_valeur, _profondeur=_profondeur + 1)
            )
            for cle, sous_valeur in valeur.items()
        }

    if isinstance(valeur, (list, tuple, set)):
        elements = list(valeur)[:_ELEMENTS_MAX_LISTE]
        rendu = [rediger(element, _profondeur=_profondeur + 1) for element in elements]
        if len(valeur) > _ELEMENTS_MAX_LISTE:
            rendu.append(f"[+{len(valeur) - _ELEMENTS_MAX_LISTE} éléments]")
        return rendu

    if isinstance(valeur, str) and len(valeur) > _LONGUEUR_MAX_TEXTE:
        return valeur[:_LONGUEUR_MAX_TEXTE] + "…"

    if isinstance(valeur, (bool, int, float)) or valeur is None:
        return valeur

    if isinstance(valeur, (datetime,)):
        return valeur.isoformat()

    if isinstance(valeur, str):
        return valeur

    # Type inattendu (modèle SQLAlchemy, Decimal, UUID…) : `str()` plutôt qu'un échec —
    # une entrée d'audit ne doit jamais faire tomber la mutation qu'elle documente.
    return rediger(str(valeur), _profondeur=_profondeur + 1)


def _correlation_id(request: Request | None) -> str | None:
    """Identifiant de corrélation de la requête courante (NFR-08).

    Le `ContextVar` de `core/logging.py` est la source normale ; `request.state` sert de
    source explicite lorsque l'appel a lieu hors du contexte posé par le middleware
    (tâche de fond réhydratant une requête, test).
    """
    if request is not None:
        depuis_state = getattr(request.state, "correlation_id", None)
        if depuis_state:
            return str(depuis_state)
    return get_correlation_id()


# --- Écriture ---------------------------------------------------------------------------


def enregistrer(
    db: Session,
    *,
    acteur_type: str,
    acteur_id: str | None,
    action: str,
    cible_type: str,
    cible_id: str,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    """Écrit une entrée d'audit dans la transaction en cours (NFR-04).

    `flush` **sans** `commit` : l'entrée vit et meurt avec la transaction de l'appelant.
    Ne retourne rien — une entrée d'audit n'est pas une ressource métier manipulable.
    """
    if acteur_type not in ACTEUR_TYPES:
        raise invalid_request(
            f"Type d'acteur d'audit invalide : « {acteur_type} ».",
            acteur_type=acteur_type,
            acteur_types_attendus=list(ACTEUR_TYPES),
        )
    if not _MOTIF_ACTION.match(action or ""):
        raise invalid_request(
            f"Action d'audit invalide : « {action} » - forme attendue « domaine.action ».",
            action=action,
            actions_connues=list(ACTIONS_CONNUES),
        )
    if not cible_type or not cible_id:
        raise invalid_request(
            "Une entrée d'audit doit désigner sa cible (type et identifiant).",
            cible_type=cible_type,
            cible_id=cible_id,
        )

    evenement = EvenementAudit(
        horodatage=datetime.now(UTC),
        acteur_type=acteur_type,
        # L'acteur système n'a pas d'identifiant : `NULL`, pas une chaîne vide.
        acteur_id=str(acteur_id) if acteur_id else None,
        action=action,
        cible_type=str(cible_type),
        cible_id=str(cible_id),
        details=rediger(details) if details else None,
        correlation_id=_correlation_id(request),
    )
    db.add(evenement)
    db.flush()


def enregistrer_membre(
    db: Session,
    principal: Principal,
    *,
    action: str,
    cible_type: str,
    cible_id: str,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    """Variante ergonomique pour une action déclenchée par un membre identifié.

    Le `membre_id` d'ETIC Members est le seul identifiant d'acteur conservé (NFR-05) :
    ni nom, ni email — l'identité se résout à la demande auprès d'ETIC Members.
    """
    enregistrer(
        db,
        acteur_type=ACTEUR_MEMBRE,
        acteur_id=principal.membre_id,
        action=action,
        cible_type=cible_type,
        cible_id=cible_id,
        details=details,
        request=request,
    )


def enregistrer_systeme(
    db: Session,
    *,
    action: str,
    cible_type: str,
    cible_id: str,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    """Action non imputable à un membre (tâche planifiée, réaction à un webhook)."""
    enregistrer(
        db,
        acteur_type=ACTEUR_SYSTEME,
        acteur_id=None,
        action=action,
        cible_type=cible_type,
        cible_id=cible_id,
        details=details,
        request=request,
    )


# --- Lecture (NFR-04 : consultable par un `manage`, jamais modifiable) ------------------


def _filtrer(
    requete: Select[Any],
    *,
    action: str | None,
    cible_type: str | None,
    cible_id: str | None,
    acteur_type: str | None,
    acteur_id: str | None,
    correlation_id: str | None,
) -> Select[Any]:
    if acteur_type:
        requete = requete.where(EvenementAudit.acteur_type == acteur_type)
    if action:
        requete = requete.where(EvenementAudit.action == action)
    if cible_type:
        requete = requete.where(EvenementAudit.cible_type == cible_type)
    if cible_id:
        requete = requete.where(EvenementAudit.cible_id == cible_id)
    if acteur_id:
        requete = requete.where(EvenementAudit.acteur_id == acteur_id)
    if correlation_id:
        requete = requete.where(EvenementAudit.correlation_id == correlation_id)
    return requete


def lister(
    db: Session,
    *,
    action: str | None = None,
    cible_type: str | None = None,
    cible_id: str | None = None,
    acteur_type: str | None = None,
    acteur_id: str | None = None,
    correlation_id: str | None = None,
    tri: str = "horodatage",
    sens: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[EvenementAudit], int]:
    """Journal filtré, du plus récent au plus ancien par défaut, et total avant pagination.

    Les filtres `cible_type`/`cible_id` s'appuient sur `ix_evenements_audit_cible`,
    `correlation_id` sur `ix_evenements_audit_correlation_id` (`DATABASE.md` §5) : suivre
    une requête de bout en bout (NFR-08) est un simple filtre.
    """
    requete = _filtrer(
        select(EvenementAudit),
        action=action,
        cible_type=cible_type,
        cible_id=cible_id,
        acteur_type=acteur_type,
        acteur_id=acteur_id,
        correlation_id=correlation_id,
    )
    # `id` en départage : deux entrées peuvent partager l'horodatage à la microseconde
    # près dans une même transaction, et une pagination instable ferait sauter des lignes.
    return paginer(
        db,
        requete,
        ordre=ordonner(TRIS, tri=tri, sens=sens, departage=EvenementAudit.id),
        limit=limit,
        offset=offset,
    )


def acteurs(db: Session) -> tuple[list[str], bool]:
    """Auteurs présents au journal : l'identifiant de chaque membre qui y a au moins une
    entrée, et si l'acteur système en a une — les choix du filtre par auteur."""
    lignes = db.execute(
        select(EvenementAudit.acteur_type, EvenementAudit.acteur_id).distinct()
    ).all()
    membres = sorted({acteur_id for acteur_type, acteur_id in lignes if acteur_id})
    systeme = any(acteur_type == ACTEUR_SYSTEME for acteur_type, _ in lignes)
    return membres, systeme
