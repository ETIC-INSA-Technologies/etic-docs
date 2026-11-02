"""Analyse du phasage technique — dépôt, états, cohérence, application (cahier §5.6).

Ce module tient la **machine à états** de PHA-03 et les cinq actions qui la font avancer :
déposer un PDF (PHA-01), le faire analyser en arrière-plan (PHA-02), le compléter depuis la
transaction et l'y confronter (PHA-04), sortir de l'attente — revérifier, répartir les JEH,
compléter (PHA-05) — et appliquer ce qui a été validé (PHA-06).

**Le PDF n'est pas un document d'étude** (§15.11) : les intervenants l'écrivent et le donnent
à ETIC Docs, qui ne le génère jamais. Il est déposé dans le dossier Drive de l'étude (INT-03),
sans ligne `documents` ; l'analyse en garde l'identifiant Drive et le nom (INT-04).

**Ce qu'il ne fait pas lui-même.** Il n'appelle aucun fournisseur d'IA directement — il passe
par l'abstraction `integrations/ia` (INT-08) ; il n'écrit pas le JSON d'étude — il passe par
`services/etudes_json`, chemin d'écriture unique (DATA-01) ; et il ne réinvente aucune
comparaison avec la transaction — celles de `services/coherence_json` servent aussi bien avant
l'application qu'après (MET-17).

**Le traitement est asynchrone, mais il ne quitte pas le processus** (PHA-03) : une
`BackgroundTask` de FastAPI, lancée après que la réponse est partie, ouvre sa propre session
et écrit l'état dans `analyses_phasage`. Ni worker, ni file, ni tâche planifiée : le Lot 2 s'en
tient au processus, et la carte ne fait jamais qu'interroger une ligne de base — elle n'attend
jamais le fournisseur (NFR-10).

**Un redémarrage ne laisse rien en suspens** (PHA-03, NFR-06). Une analyse `en_cours` désigne
une tâche qui vivait dans un processus qui n'existe plus : au démarrage, elle passe à
`echouee`, relançable. C'est le seul état qui ne survit pas à un redémarrage, et c'est
précisément celui qui n'a plus personne pour l'achever.

**Une seule analyse par étude, quel que soit son état** (§15.40), et c'est la base qui tranche :
`etude_id` est unique dans `analyses_phasage`. Un second dépôt sur une analyse ouverte est
refusé, sauf reprise de zéro (PHA-05). Tout dépôt accepté **remplace** l'analyse précédente :
elle est supprimée dans la transaction qui crée la nouvelle, et son PDF part à la corbeille du
Drive une fois cette transaction validée. Aucun historique n'est gardé, ni en base ni sur le
Drive ; le journal d'audit, lui, garde la trace du dépôt remplacé.

**Traçabilité** (PHA-07) : dépôt, appel à l'IA, contexte complémentaire, revérification et
application laissent chacun une entrée d'audit ; le socle IA consigne déjà modèle et
consommation dans les logs applicatifs, et les cumuls sont repris sur la ligne d'analyse.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import PurePosixPath
from time import perf_counter
from typing import Any, Final

from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import chronometrage, libelles
from app.core.constants import (
    ECART_REPARTITION_A_SAISIR,
    ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE,
    ETAT_ANALYSE_ABANDONNEE,
    ETAT_ANALYSE_APPLIQUEE,
    ETAT_ANALYSE_ECHOUEE,
    ETAT_ANALYSE_EN_ATTENTE,
    ETAT_ANALYSE_EN_COURS,
    ETAT_ANALYSE_INCOMPLETE,
    ETAT_ANALYSE_PRETE,
    ETATS_ANALYSE_OUVERTS,
    TYPES_AVEC_PHASAGE,
)
from app.core.db import SessionLocal, conflit_si_doublon
from app.core.errors import (
    RAISON_CORRECTION_INCOHERENTE,
    AppError,
    champ_refuse,
    conflict,
    invalid_request,
    not_found,
)
from app.core.horloge import en_utc, maintenant
from app.integrations.base import IntegrationError
from app.integrations.drive import DriveClient, client_drive_partage
from app.integrations.hubspot import ContactAssocie, HubSpotClient
from app.integrations.ia.base import (
    ECHEANCE_ANALYSE_SECONDES,
    TAILLE_MAX_CONTEXTE,
    TAILLE_MAX_PDF_OCTETS,
    Consignes,
    DemandeAnalyse,
    DocumentAAnalyser,
    FournisseurIA,
    ReponseRejeteeError,
    ResultatAnalyse,
)
from app.models import AnalysePhasage, Etude
from app.schemas.corrections import CorrectionsIn, PhaseCorrigeeIn
from app.schemas.etude_json import IntervenantPhase
from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import (
    audit,
    coherence_json,
    documents,
    etudes,
    etudes_json,
    montants_hubspot,
    parametres,
    phasage_resultat,
    prompts_ia,
    synchronisation_action,
)

logger = logging.getLogger(__name__)


def attend_un_phasage(etude: Etude) -> bool:
    """Vrai si l'étude peut recevoir un phasage technique — une CC n'en a pas (§5.6).

    Seule règle : elle ouvre l'onglet Phasage de la carte, l'annonce à l'admin et refuse un
    dépôt.
    """
    return etude.type_contrat in TYPES_AVEC_PHASAGE


#: Extension et type MIME du seul format accepté (PHA-01). Le contrôle du **contenu** reste
#: celui de l'import (`documents.type_mime_controle`) : un HTML renommé `.pdf` est refusé là.
EXTENSION_PDF: Final[str] = ".pdf"

MESSAGE_SANS_ANALYSE: Final[str] = "Cette étude n'a aucune analyse de phasage en cours."
MESSAGE_ANALYSE_OUVERTE: Final[str] = (
    "Une analyse de phasage est déjà en cours pour cette étude. Terminez-la, abandonnez-la, "
    "ou reprenez de zéro en déposant un nouveau fichier."
)
MESSAGE_FORMAT: Final[str] = "Le phasage technique doit être un fichier PDF."
MESSAGE_TAILLE: Final[str] = (
    "Ce fichier dépasse la taille maximale analysable "
    f"({TAILLE_MAX_PDF_OCTETS // (1024 * 1024)} Mo)."
)
MESSAGE_TYPE_CONTRAT: Final[str] = (
    "Une convention cadre n'a pas de phasage technique : ses bons de commande en ont un."
)
MESSAGE_PAS_APPLICABLE: Final[str] = (
    "Cette analyse n'est pas prête : corrigez ce qui est signalé, puis revérifiez."
)
MESSAGE_ANALYSE_EN_COURS: Final[str] = (
    "L'analyse est en cours : attendez son résultat avant d'agir dessus."
)
MESSAGE_SANS_RESULTAT: Final[str] = (
    "Cette analyse n'a pas de résultat à reprendre : déposez de nouveau le phasage."
)
MESSAGE_DOCUMENT_PERDU: Final[str] = (
    "Le fichier de cette analyse n'est plus accessible : déposez-le de nouveau."
)

#: Messages rendus à l'utilisateur pour les défaillances du fournisseur d'IA (NFR-06). La
#: ligne d'analyse les porte telles quelles : l'écran affiche l'état, pas un code. Les codes
#: sont ceux du contrat de `integrations/ia` ; tout autre code prend le message générique.
MESSAGES_ECHEC_IA: Final[Mapping[str, str]] = {
    "timeout": "L'analyse a dépassé le temps imparti. Relancez-la.",
    "network_error": "Le service d'analyse est injoignable. Relancez l'analyse plus tard.",
    "cle_api_invalide": (
        "La clé API du service d'analyse est refusée : un administrateur doit la vérifier "
        "dans les paramètres."
    ),
    "modele_inconnu": (
        "Le modèle d'analyse configuré n'existe pas : un administrateur doit le corriger "
        "dans les paramètres."
    ),
    "document_trop_volumineux": MESSAGE_TAILLE,
    "reponse_tronquee": (
        "Le document est trop long pour être analysé en une fois. Réduisez-le, ou déposez "
        "le phasage seul."
    ),
    "refus_fournisseur": (
        "Le service d'analyse a refusé de traiter ce document. Vérifiez qu'il s'agit bien "
        "d'un phasage technique."
    ),
    "http_400": (
        "Le service d'analyse ne parvient pas à lire ce PDF : il est peut-être protégé, "
        "endommagé ou trop long. Déposez une version lisible du phasage."
    ),
    "reponse_invalide": (
        "Le résultat de l'analyse est inexploitable. Relancez-la ; si cela se reproduit, "
        "signalez-le à un administrateur."
    ),
}
MESSAGE_ECHEC_IA_GENERIQUE: Final[str] = (
    "L'analyse n'a pas abouti. Relancez-la ; si cela se reproduit, signalez-le à un administrateur."
)
MESSAGE_INTERROMPUE: Final[str] = "L'analyse a été interrompue. Relancez-la."
MESSAGE_CRM_INDISPONIBLE: Final[str] = (
    "Le résultat n'a pas pu être confronté à HubSpot, momentanément indisponible. "
    "Revérifiez dans un moment : rien n'est perdu."
)


# --- Fournisseur d'IA -------------------------------------------------------------------


def fournisseur_ia(db: Session) -> FournisseurIA:
    """Le fournisseur d'IA câblé, construit depuis les paramètres (ADM-04, INT-09).

    Point d'entrée **unique** : c'est lui que la suite de tests remplace par le double
    (`FournisseurIAFactice`), et c'est lui qui garantit qu'aucun appel réseau ne part d'un
    test. L'import du module Anthropic est fait ici, et non en tête de fichier : tout chemin
    qui touche au phasage sans analyser tirerait sinon le SDK.

    `cle_api_ia` refuse avec un message explicite quand la clé n'est pas enregistrée — c'est
    **avant** tout dépôt sur le Drive que cet appel a lieu, pour ne pas laisser un fichier
    derrière une analyse qui ne pourra jamais commencer (NFR-06).
    """
    from app.integrations.ia.claude import FournisseurIAClaude

    return FournisseurIAClaude(
        cle_api=parametres.cle_api_ia(db),
        modele=parametres.modele_ia(db),
        effort=parametres.effort_ia(db),
    )


# --- Lecture ----------------------------------------------------------------------------


def ouverte(db: Session, etude_id: int, *, verrou: bool = False) -> AnalysePhasage | None:
    """L'analyse **ouverte** d'une étude, ou `None` — au plus une, tenue par la base.

    `verrou` : la ligne est verrouillée (`FOR UPDATE`) et relue en base jusqu'à la fin de la
    transaction — pour l'action qui va la clore, et ne doit pas croiser une autre transition.
    """
    requete = select(AnalysePhasage).where(
        AnalysePhasage.etude_id == etude_id,
        AnalysePhasage.etat.in_(ETATS_ANALYSE_OUVERTS),
    )
    if verrou:
        requete = requete.with_for_update().execution_options(populate_existing=True)
    return db.execute(requete).scalar_one_or_none()


def _verrouiller(db: Session, analyse_id: int) -> AnalysePhasage | None:
    """La ligne d'analyse **relue en base** et verrouillée jusqu'à la fin de la transaction.

    Toute transition d'état passe par là : l'objet de la carte d'identité de la session peut
    être périmé (`expire_on_commit=False`), et une autre requête a pu clore l'analyse entre
    deux lectures — un abandon pendant l'appel au fournisseur, une seconde confirmation.
    L'appelant compare l'état relu à celui qu'il attend, et n'écrit rien s'il a changé.
    """
    return db.get(AnalysePhasage, analyse_id, with_for_update=True, populate_existing=True)


def de_l_etude(db: Session, etude_id: int) -> AnalysePhasage | None:
    """L'analyse de l'étude, ouverte ou close, ou `None` — au plus une (§15.40).

    C'est ce que l'écran affiche : une étude dont l'analyse a été appliquée n'a plus d'analyse
    ouverte, mais doit pouvoir dire « appliquée le … » plutôt que « aucune analyse ».
    """
    return db.execute(
        select(AnalysePhasage).where(AnalysePhasage.etude_id == etude_id)
    ).scalar_one_or_none()


def pdf_de_l_etude(db: Session, etude_id: int) -> str | None:
    """Identifiant Drive du PDF de phasage de l'étude, ou `None` — sans charger l'analyse."""
    return db.execute(
        select(AnalysePhasage.drive_file_id).where(AnalysePhasage.etude_id == etude_id)
    ).scalar_one_or_none()


def obtenir_ouverte(db: Session, etude_id: int, *, verrou: bool = False) -> AnalysePhasage:
    """L'analyse ouverte d'une étude, ou `404` — l'action demandée n'a pas d'objet."""
    ligne = ouverte(db, etude_id, verrou=verrou)
    if ligne is None:
        raise not_found(MESSAGE_SANS_ANALYSE, etude_id=etude_id)
    return ligne


#: États qui suivent `en_cours` quand l'analyse a rendu un résultat : seuls ceux-là datent sa
#: fin (`_poser`). Un échec peut être constaté au redémarrage, longtemps après
#: (`echouer_si_interrompue`), et un abandon interrompt l'analyse : leur « durée » ne mesurerait
#: que l'attente.
_ETATS_A_RESULTAT: Final = frozenset(
    {ETAT_ANALYSE_INCOMPLETE, ETAT_ANALYSE_EN_ATTENTE, ETAT_ANALYSE_PRETE}
)


def duree_analyse_s(ligne: AnalysePhasage) -> float | None:
    """Durée de la dernière analyse, en secondes au dixième, si elle a rendu un résultat (NFR-10).

    Du début du dépôt ou de « compléter » (`analyse_lancee_le`) à l'état qui a suivi `en_cours`
    (`analyse_terminee_le`, posé par `_poser` sur un résultat seulement, nul pendant l'analyse).
    Une revérification, une répartition ou l'application ne la changent pas : elles n'analysent
    rien.
    """
    if ligne.analyse_lancee_le is None or ligne.analyse_terminee_le is None:
        return None
    ecart = en_utc(ligne.analyse_terminee_le) - en_utc(ligne.analyse_lancee_le)
    return round(ecart.total_seconds(), 1)


def resultat_valide(ligne: AnalysePhasage) -> ExtractionPhasage | None:
    """Résultat conservé, relu avec son schéma (PHA-02), ou `None` s'il n'y en a pas.

    Un résultat en base non conforme est traité comme absent et journalisé : l'analyse reste
    reprenable par un nouveau dépôt, là où une exception rendrait l'étude inutilisable.
    """
    if ligne.resultat is None:
        return None
    try:
        return ExtractionPhasage.model_validate(ligne.resultat)
    except ValueError:
        logger.error(
            "résultat d'analyse de phasage illisible en base",
            extra={"analyse_id": ligne.id, "etude_id": ligne.etude_id},
        )
        return None


# --- Aperçu (PHA-06) ---------------------------------------------------------------------


def apercu(db: Session, ligne: AnalysePhasage) -> Any | None:
    """Aperçu d'une analyse `prete` — ou `None` si son résultat ne s'applique pas (PHA-06).

    C'est le JSON d'étude tel qu'il serait persisté, champs calculés compris (MET-06) : l'écran
    y lit la synthèse, les phases avec leurs semaines, leur prix et leurs intervenants, les
    livrables, les éléments client et les totaux. Ce n'est pas une seconde représentation du
    résultat — c'est le payload lui-même, passé par la même préparation que l'écriture.

    Construit **sans appeler HubSpot** : le complément a été conservé au dernier contrôle
    (PHA-04), et le refaire à chaque consultation ferait payer une lecture du CRM à l'ouverture
    d'un écran (NFR-10) et rendrait l'aperçu illisible dès que le CRM tousse (NFR-06). Il peut
    donc dater d'un contrôle ; c'est sans conséquence, puisque l'application relit HubSpot et
    recomplète avant d'écrire.
    """
    extraction = resultat_valide(ligne)
    if extraction is None or phasage_resultat.manques(extraction):
        return None
    complement = complement_conserve(ligne)
    if complement is None or complement.repartition is None:
        return None

    blocs = phasage_resultat.blocs_phasage(extraction, complement)
    _, _, ecriture = etudes_json.projeter_phasage(
        db, etude_id=ligne.etude_id, blocs=blocs, phasage=_bloc_phasage(ligne)
    )
    return ecriture.modele


def complement_conserve(ligne: AnalysePhasage) -> phasage_resultat.Complement | None:
    """Complément rangé au dernier contrôle, relu — ou `None` s'il n'y en a pas."""
    return phasage_resultat.Complement.depuis_persiste(ligne.complement)


#: États où le complément conservé décrit le résultat courant — il vient du contrôle de ce
#: résultat : le prix du JEH par défaut qu'il porte est servi avec l'analyse (PHA-04), et une
#: analyse appliquée en garde la trace.
ETATS_COMPLEMENT_COURANT: Final[tuple[str, ...]] = (
    ETAT_ANALYSE_EN_ATTENTE,
    ETAT_ANALYSE_PRETE,
    ETAT_ANALYSE_APPLIQUEE,
)


def repartition_saisie(ligne: AnalysePhasage) -> phasage_resultat.Repartition | None:
    """Répartition saisie par l'utilisateur (PHA-05), relue — ou `None`."""
    if ligne.repartition is None:
        return None
    return phasage_resultat.lire_repartition(ligne.repartition)


#: États où la saisie de la répartition se propose : ouverts, hors traitement en vol.
ETATS_REPARTITION_PROPOSEE: Final[tuple[str, ...]] = (
    ETAT_ANALYSE_INCOMPLETE,
    ETAT_ANALYSE_EN_ATTENTE,
    ETAT_ANALYSE_PRETE,
)


def repartition_proposee(
    ligne: AnalysePhasage,
    extraction: ExtractionPhasage | None,
    complement: phasage_resultat.Complement | None,
) -> tuple[list[str], phasage_resultat.Repartition] | None:
    """De quoi saisir la répartition des JEH (PHA-05) : les intervenants du dernier contrôle, et
    pour chaque phase une valeur par intervenant, dans leur ordre — la saisie précédente, à
    défaut la répartition établie, sinon 0. Un contact qui n'est plus intervenant n'y figure pas.

    `complement` : le complément conservé (`complement_conserve`), relu par l'appelant.
    `None` hors des états où la saisie a un sens, ou quand la transaction n'a pas plusieurs
    intervenants : un seul réalise tous les JEH, sans saisie. Lu sans HubSpot (NFR-10).
    """
    if ligne.etat not in ETATS_REPARTITION_PROPOSEE or extraction is None:
        return None
    if complement is None or len(complement.intervenants) < 2:
        return None
    connue = repartition_saisie(ligne) or complement.repartition or []
    lignes: phasage_resultat.Repartition = []
    for rang in range(len(extraction.phases)):
        jeh = {e.hubspot_contact_id: e.nb_jeh for e in (connue[rang] if rang < len(connue) else [])}
        lignes.append(
            [
                IntervenantPhase(hubspot_contact_id=contact_id, nb_jeh=jeh.get(contact_id, 0))
                for contact_id in complement.intervenants
            ]
        )
    return list(complement.intervenants), lignes


def _bloc_phasage(ligne: AnalysePhasage) -> dict[str, Any]:
    """Bloc Phasage du JSON d'étude (§5.4.1) : analyse appliquée, date, fichier source.

    `applique_le` reste **nul tant que l'analyse ne l'est pas** : l'aperçu projette le même
    bloc que l'écriture, et y afficher une date d'application qui n'a pas eu lieu ferait
    exactement ce que PHA-06 écarte — laisser croire que quelque chose est écrit. C'est
    l'application qui pose la date, juste avant d'appeler ce constructeur.
    """
    return {
        "analyse_id": str(ligne.id),
        "applique_le": ligne.applique_le.isoformat() if ligne.applique_le else None,
        "fichier": ligne.nom_fichier,
    }


# --- Dépôt (PHA-01) ----------------------------------------------------------------------


def verifier_fichier(nom_fichier: str | None, contenu: bytes) -> None:
    """Refuse un fichier qui n'est pas un PDF, ou trop volumineux (PHA-01) — avant tout dépôt.

    Deux refus explicites et distincts : l'utilisateur doit savoir s'il s'est trompé de
    fichier ou s'il doit l'alléger. Le contrôle du **contenu** (signature `%PDF-`) est celui
    de l'import, appliqué juste après : un HTML renommé `.pdf` n'ira pas plus loin.
    """
    extension = PurePosixPath(str(nom_fichier or "")).suffix.lower()
    if extension != EXTENSION_PDF:
        raise invalid_request(MESSAGE_FORMAT, raison="format_non_accepte", extension=extension)
    if len(contenu) > TAILLE_MAX_PDF_OCTETS:
        raise invalid_request(
            MESSAGE_TAILLE,
            raison="fichier_trop_volumineux",
            taille_max_octets=TAILLE_MAX_PDF_OCTETS,
        )


def nom_fichier_phasage(etude: Etude) -> str:
    """Nom standardisé du PDF sur le Drive : `<numéro> - Phasage - <titre>.pdf` (§15.40).

    Le nom déposé par l'utilisateur est écarté : seul ce nom désigne le phasage de l'étude
    dans son dossier. Le titre est celui de la transaction, relu à la resynchronisation qui
    précède le dépôt ; une barre oblique y devient un tiret, pour que `nom_fichier_sur` n'en
    garde pas que la fin, et il est borné pour que la borne du nom n'emporte pas l'extension.
    Sans titre : `<numéro> - Phasage.pdf`.
    """
    titre = (etude.titre or "").replace("/", "-").replace("\\", "-")[:200].strip()
    base = f"{etude.numero} - Phasage" + (f" - {titre}" if titre else "")
    return documents.nom_fichier_sur(base + EXTENSION_PDF)


def _verifier_etude(db: Session, etude_id: int) -> Etude:
    """Étude éligible à une analyse de phasage — une CC n'en a pas (§5.6)."""
    etude = etudes.obtenir(db, etude_id)
    if not attend_un_phasage(etude):
        raise conflict(
            MESSAGE_TYPE_CONTRAT,
            raison="type_contrat_sans_phasage",
            numero=etude.numero,
        )
    return etude


def _ouvrir_analyse(
    db: Session,
    *,
    etude: Etude,
    drive_file_id: str,
    nom_fichier: str,
    membre_id: str,
    reprise: bool,
    contextes: list[dict[str, str]],
) -> tuple[AnalysePhasage, AnalysePhasage | None]:
    """Crée la ligne d'analyse en **supprimant la précédente** (§15.40) — et rend les deux.

    La précédente, quel que soit son état, est verrouillée puis supprimée dans la **même
    transaction** que la création : une étude n'a jamais deux analyses, ni zéro pendant un
    remplacement. Une précédente ouverte n'est remplacée que sur reprise de zéro (PHA-05) :
    `deposer` l'a contrôlé avant le Drive, et le revérifie ici sous verrou — elle a pu
    s'ouvrir entre-temps. L'unicité de `etude_id` tranche les dépôts concurrents — deux
    utilisateurs qui déposent en même temps, et le second reçoit `409`, sans que rien de son
    fichier n'ait été référencé.

    La ligne supprimée est rendue détachée : l'appelant met son PDF à la corbeille une fois la
    transaction validée (`generation.ecriture.mettre_a_la_corbeille`).
    """
    precedente = db.execute(
        select(AnalysePhasage)
        .where(AnalysePhasage.etude_id == etude.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one_or_none()
    try:
        if precedente is not None:
            if precedente.etat in ETATS_ANALYSE_OUVERTS and not reprise:
                raise conflict(
                    MESSAGE_ANALYSE_OUVERTE, raison="analyse_deja_ouverte", etat=precedente.etat
                )
            db.delete(precedente)
            db.flush()

        ligne = AnalysePhasage(
            etude_id=etude.id,
            drive_file_id=drive_file_id,
            etat=ETAT_ANALYSE_EN_COURS,
            ecarts=[],
            contextes=contextes,
            nom_fichier=nom_fichier,
            membre_id=membre_id,
        )
        db.add(ligne)
        with conflit_si_doublon(MESSAGE_ANALYSE_OUVERTE, raison="analyse_deja_ouverte"):
            db.flush()
    except AppError:
        # Le fichier est déjà sur le Drive, et rien ne le désigne plus. Course rarissime — une
        # analyse ouverte est contrôlée avant le dépôt — mais l'incident doit être retrouvable
        # (NFR-06), comme pour l'import.
        logger.error(
            "fichier de phasage déposé sur le Drive sans analyse",
            extra={"etude_id": etude.id, "drive_file_id": drive_file_id, "service": "drive"},
        )
        raise
    return ligne, precedente


async def deposer(
    db: Session,
    *,
    etude_id: int,
    nom_fichier: str | None,
    contenu: bytes,
    principal: Principal,
    reprise: bool = False,
    contexte: str | None = None,
    drive: DriveClient | None = None,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> DepotPhasage:
    """Dépose un phasage et ouvre l'analyse qu'il lance (PHA-01, PHA-03).

    Ordre des opérations, et ce qu'il garantit (NFR-06) :

    1. le contexte éventuel est admissible, l'étude est éligible, le fichier est un PDF de
       taille acceptable, et la **clé du fournisseur d'IA est lisible** — tout ce qui peut
       refuser le dépôt est vérifié avant que quoi que ce soit ne soit déposé ou écrit ;
    2. une analyse déjà ouverte refuse le dépôt (`409`), sauf reprise de zéro (PHA-05) ;
    3. **MET-10** : le JSON d'étude est resynchronisé, et le dépôt refusé si HubSpot est
       indisponible ou l'étude incohérente. Au titre d'une action de **phasage** : déposer un
       phasage, c'est reprendre le phasage, et un `phasage_incoherent` seul ne le refuse pas ;
    4. le PDF est déposé dans le dossier Drive de l'étude (INT-03) sous le nom standardisé de
       `nom_fichier_phasage`, titre relu à l'étape 3 — sans ligne `documents`, le phasage
       n'étant pas un document d'étude (§15.11) ;
    5. la ligne d'analyse naît `en_cours`, à la place de la précédente, supprimée (§15.40),
       avec l'identifiant Drive du fichier et, s'il y en a un, le contexte du dépôt, rangé
       comme ceux de « compléter ». Une fois la transaction validée, l'appelant lance la
       tâche de fond sur son identifiant, et met à la corbeille le PDF remplacé.

    `contexte` est facultatif (PHA-01, décision de Lino du 2026-10-28) : vide ou blanc, il
    est ignoré et le dépôt est celui d'avant ; au-delà de 4000 caractères, `422` sur le champ
    (`contexte_de_depot`). La première analyse le reçoit, sans résultat précédent à corriger.

    Le contenu est reçu **en mémoire** et non en flux, contrairement à l'import : sa taille est
    bornée par PHA-01, et le contrôler avant le dépôt suppose de l'avoir lu. Nom et signature
    du fichier déposé sont contrôlés comme à l'import (`documents.nom_fichier_sur`,
    `documents.type_mime_controle`) : un HTML renommé `.pdf` n'ira pas plus loin.

    Un dépôt réussi écrit `phasage.depot`, avec la durée de chacune de ces étapes (NFR-10). La
    durée affichée de l'analyse court depuis l'entrée ici (`analyse_lancee_le`).
    """
    lancee_le = maintenant()
    debut = perf_counter()
    etapes: dict[str, float] = {}
    with chronometrage.mesurer_dans(etapes, "verifications"):
        texte_contexte = contexte_de_depot(contexte)
        etude = await run_in_threadpool(_verifier_etude, db, etude_id)
        verifier_fichier(nom_fichier, contenu)
        nom_depose = documents.nom_fichier_sur(nom_fichier)
        flux = BytesIO(contenu)
        type_mime = documents.type_mime_controle(nom_depose, flux)

        # Avant le Drive : une clé absente ou illisible refuse le dépôt plutôt que de laisser
        # un fichier derrière une analyse qui échouerait aussitôt.
        await run_in_threadpool(parametres.cle_api_ia, db)

        await run_in_threadpool(echouer_si_interrompue, db, etude.id)
        ouverte_avant = await run_in_threadpool(ouverte, db, etude.id)
        if ouverte_avant is not None and not reprise:
            raise conflict(
                MESSAGE_ANALYSE_OUVERTE, raison="analyse_deja_ouverte", etat=ouverte_avant.etat
            )

    with chronometrage.mesurer_dans(etapes, "resynchronisation"):
        await synchronisation_action.resynchroniser_avant(
            db,
            etude_id=etude.id,
            action=synchronisation_action.ACTION_PHASAGE,
            principal=principal,
            hubspot=hubspot,
            request=request,
        )

    # Client **du processus**, comme l'import : son cache de dossiers et son verrou évitent que
    # deux dépôts simultanés créent deux dossiers d'étude homonymes.
    nom = nom_fichier_phasage(etude)
    with chronometrage.mesurer_dans(etapes, "drive"):
        fichier = await (drive or client_drive_partage()).televerser_dans_etude(
            etude.numero, etude.type_contrat, nom=nom, flux=flux, mime_type=type_mime
        )
    with chronometrage.mesurer_dans(etapes, "referencement"):
        depot = await run_in_threadpool(
            _referencer_depot,
            db,
            etude=etude,
            drive_file_id=fichier.id,
            nom_fichier=fichier.nom or nom,
            nom_depose=nom_depose,
            principal=principal,
            reprise=reprise,
            contexte=texte_contexte,
            request=request,
        )
    depot.analyse.analyse_lancee_le = lancee_le
    logger.info(
        "phasage.depot",
        extra={
            "analyse_id": depot.analyse.id,
            "etude_id": etude.id,
            "taille_octets": len(contenu),
            "longueur_contexte": len(texte_contexte or ""),
            "etapes_ms": etapes,
            "duree_ms": chronometrage.duree_ms(debut),
        },
    )
    return depot


@dataclass(frozen=True)
class DepotPhasage:
    """Ce que rend un dépôt : l'analyse ouverte, et le PDF de celle qu'elle remplace (§15.40)."""

    analyse: AnalysePhasage
    #: À mettre à la corbeille une fois la transaction validée ; `None` sans analyse remplacée.
    pdf_remplace: str | None


def _referencer_depot(
    db: Session,
    *,
    etude: Etude,
    drive_file_id: str,
    nom_fichier: str,
    nom_depose: str,
    principal: Principal,
    reprise: bool,
    contexte: str | None,
    request: Any,
) -> DepotPhasage:
    """Ouvre l'analyse et journalise le dépôt (PHA-07) — synchrone, dans la transaction.

    L'entrée `phasage.depot` dit le nom du fichier tel que déposé (`fichier_depose`), que le
    nom standardisé remplace partout ailleurs, et l'analyse remplacée (`remplace`), seule
    trace qui en reste (§15.40). Un contexte de dépôt laisse en outre sa propre entrée
    `phasage.contexte`, comme un « compléter » : l'audit d'une analyse dit de même tout
    contexte qu'elle a reçu.
    """
    ligne, precedente = _ouvrir_analyse(
        db,
        etude=etude,
        drive_file_id=drive_file_id,
        nom_fichier=nom_fichier,
        membre_id=principal.membre_id,
        reprise=reprise,
        contextes=[] if contexte is None else [_entree_contexte(contexte, principal)],
    )
    remplace = (
        None
        if precedente is None
        else {
            "analyse_id": precedente.id,
            "etat": precedente.etat,
            "drive_file_id": precedente.drive_file_id,
        }
    )
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_PHASAGE_DEPOT,
        cible_type=audit.CIBLE_ANALYSE_PHASAGE,
        cible_id=str(ligne.id),
        details={
            "etude_id": etude.id,
            "numero": etude.numero,
            "drive_file_id": drive_file_id,
            "fichier": nom_fichier,
            "fichier_depose": nom_depose,
            "reprise": reprise,
            "remplace": remplace,
        },
        request=request,
    )
    if contexte is not None:
        _journaliser_action(
            db,
            ligne,
            principal=principal,
            action=audit.ACTION_PHASAGE_CONTEXTE,
            # Comme pour « compléter » : la longueur, pas le texte (NFR-04, §11.3).
            details={"longueur_contexte": len(contexte), "au_depot": True},
            request=request,
        )
    return DepotPhasage(
        analyse=ligne, pdf_remplace=None if precedente is None else precedente.drive_file_id
    )


# --- Analyse en arrière-plan (PHA-02, PHA-03) --------------------------------------------
#
# **Aucune transaction n'est ouverte pendant un appel sortant** (Drive, IA, HubSpot) : chaque
# étape lit ou écrit dans une transaction courte, puis la rend. Un appel au fournisseur dure
# des minutes ; une transaction « idle » aussi longue immobiliserait une connexion du pool, et
# une coupure par le proxy Postgres ferait perdre au commit un résultat payé.
#
# **Toute transition est conditionnelle.** Pendant l'appel, l'analyse a pu être abandonnée, ou
# remplacée par une reprise de zéro : chaque écriture relit la ligne verrouillée
# (`_verrouiller`) et n'écrit rien si l'état n'est plus celui qu'elle attend. Une analyse close
# pendant l'appel le reste.


async def traiter(analyse_id: int, *, document: bytes | None = None) -> None:
    """Fait analyser le document et pose l'état qui en résulte — **tâche de fond** (PHA-03).

    Ne lève jamais — une tâche de fond qui échoue n'a personne à qui répondre, et son échec doit
    se lire dans l'état de l'analyse, pas dans une trace que nul ne relit (NFR-06).

    Les contextes de la ligne sont relus, **tous**, et joints à la demande — celui du dépôt
    (PHA-01) comme ceux de « compléter » (PHA-05). Quand un résultat est conservé, c'est une
    reprise : il est joint aussi, pour que le fournisseur le reprenne au lieu de repartir de
    zéro. Au premier appel, il n'y en a pas : le contexte du dépôt accompagne le document.

    `document` est le contenu que le dépôt vient de téléverser : il est analysé tel quel, sans
    le relire sur le Drive. Sans lui (« compléter »), le document est relu sur le Drive.

    Quelle que soit l'issue, `phasage.analyse.terminee` donne l'état où la tâche laisse
    l'analyse (nul si elle l'a trouvée close entre-temps et n'a rien posé), la durée de chaque
    étape et celle de la tâche (NFR-10). La durée totale, dépôt compris, est sur la ligne
    (`analyse_lancee_le`, `analyse_terminee_le`) : c'est elle que l'admin et la carte affichent.

    Le PDF transmis reste en mémoire jusqu'à la fin de la tâche, appel au fournisseur compris :
    20 Mio au plus (PHA-01) par analyse en cours, en échange d'un aller-retour Drive évité.
    """
    debut = perf_counter()
    etapes: dict[str, float] = {}
    try:
        etat = await _traiter(analyse_id, document, etapes)
    except Exception:  # filet de la tâche de fond : rien ne doit s'en échapper
        logger.exception("analyse de phasage interrompue", extra={"analyse_id": analyse_id})
        etat = await run_in_threadpool(
            _echouer, analyse_id, code="interne", message=MESSAGE_ECHEC_IA_GENERIQUE
        )
    logger.info(
        "phasage.analyse.terminee",
        extra={
            "analyse_id": analyse_id,
            "etat": etat,
            "etapes_ms": etapes,
            "duree_ms": chronometrage.duree_ms(debut),
        },
    )


@dataclass(frozen=True, slots=True)
class _Preparation:
    """Ce dont l'appel a besoin, en valeurs simples : aucune ligne ORM ne traverse l'appel."""

    fournisseur: FournisseurIA
    etude_id: int
    nom_fichier: str
    drive_file_id: str
    contextes: tuple[str, ...]
    resultat_precedent: ExtractionPhasage | None
    consignes: Consignes


async def _traiter(analyse_id: int, document: bytes | None, etapes: dict[str, float]) -> str | None:
    """Corps de la tâche : lire le document, appeler le fournisseur, poser l'état.

    Rend l'état où elle laisse l'analyse, ou `None` si elle l'a trouvée close et n'a rien posé.
    """
    try:
        with chronometrage.mesurer_dans(etapes, "preparation"):
            preparation = await run_in_threadpool(_preparer_appel, analyse_id)
    except AppError as exc:
        # Clé API ou modèle devenus illisibles depuis le dépôt : le message de `parametres`
        # dit déjà à qui s'adresser, il vaut mieux que le message générique du filet.
        return await run_in_threadpool(
            _echouer, analyse_id, code="parametres_ia_illisibles", message=exc.message
        )
    if preparation is None:
        return None
    contenu = document
    if contenu is None:
        try:
            with chronometrage.mesurer_dans(etapes, "drive"):
                contenu = await client_drive_partage().telecharger(preparation.drive_file_id)
        except IntegrationError as exc:
            return await run_in_threadpool(
                _echouer, analyse_id, code=exc.code, message=MESSAGE_DOCUMENT_PERDU
            )

    demande: DemandeAnalyse[ExtractionPhasage] = DemandeAnalyse(
        document=DocumentAAnalyser(nom=preparation.nom_fichier, contenu=contenu),
        schema=ExtractionPhasage,
        contextes=preparation.contextes,
        resultat_precedent=preparation.resultat_precedent if preparation.contextes else None,
        consignes=preparation.consignes,
    )
    logger.info(
        "appel au fournisseur d'IA pour un phasage",
        extra={
            "analyse_id": analyse_id,
            "etude_id": preparation.etude_id,
            "nb_contextes": len(preparation.contextes),
        },
    )
    try:
        with chronometrage.mesurer_dans(etapes, "ia"):
            resultat = await preparation.fournisseur.analyser(demande)
    except IntegrationError as exc:
        return await run_in_threadpool(
            _echouer,
            analyse_id,
            code=exc.code,
            message=MESSAGES_ECHEC_IA.get(exc.code, MESSAGE_ECHEC_IA_GENERIQUE),
            rejet=exc if isinstance(exc, ReponseRejeteeError) else None,
        )

    if not await run_in_threadpool(_consigner_resultat, analyse_id, resultat):
        return None
    with chronometrage.mesurer_dans(etapes, "evaluation"), SessionLocal() as db:
        evaluee = await evaluer(db, analyse_id=analyse_id, depuis=(ETAT_ANALYSE_EN_COURS,))
        return None if evaluee is None else evaluee.etat


def _preparer_appel(analyse_id: int) -> _Preparation | None:
    """Fournisseur, document, contextes et résultat conservé — ou `None` si rien à faire.

    Les chemins qui planifient la tâche (dépôt, « compléter ») ont posé `en_cours` : une
    analyse dans un autre état a été close entre-temps, et il n'y a plus rien à analyser.
    """
    with SessionLocal() as db:
        ligne = db.get(AnalysePhasage, analyse_id)
        if ligne is None or ligne.etat != ETAT_ANALYSE_EN_COURS:
            logger.warning(
                "analyse de phasage introuvable ou plus en cours au moment de la traiter",
                extra={"analyse_id": analyse_id},
            )
            return None
        return _Preparation(
            fournisseur=fournisseur_ia(db),
            etude_id=ligne.etude_id,
            nom_fichier=ligne.nom_fichier,
            drive_file_id=ligne.drive_file_id,
            contextes=tuple(
                str(contexte["texte"])
                for contexte in ligne.contextes or []
                if isinstance(contexte, dict) and contexte.get("texte")
            ),
            resultat_precedent=resultat_valide(ligne),
            consignes=prompts_ia.consignes(db, prompts_ia.ANALYSE_PHASAGE),
        )


def _consigner_resultat(analyse_id: int, resultat: ResultatAnalyse[ExtractionPhasage]) -> bool:
    """Range le résultat et compte l'appel (PHA-07) — sans décider de l'état.

    Rend `False` si l'analyse n'est plus `en_cours` (abandonnée ou remplacée pendant l'appel) :
    son résultat n'est alors **pas retenu**, comme l'écran l'a promis à qui l'a abandonnée.
    L'appel, lui, a été facturé : il est compté et journalisé, sauf si l'analyse a été
    supprimée par un nouveau dépôt (§15.40) — les logs du socle IA le consignent encore.
    """
    with SessionLocal.begin() as db:
        ligne = _verrouiller(db, analyse_id)
        if ligne is None:
            # Remplacée par un nouveau dépôt pendant l'appel (§15.40), ou l'étude supprimée :
            # rien où compter l'appel, dont les logs du socle IA gardent la consommation.
            return False
        retenu = ligne.etat == ETAT_ANALYSE_EN_COURS
        if retenu:
            ligne.resultat = resultat.resultat.model_dump(mode="json")
            ligne.modele = resultat.modele
        _compter_appel(
            db,
            ligne,
            modele=resultat.modele,
            consommation_entree=resultat.consommation_entree,
            consommation_sortie=resultat.consommation_sortie,
            details={"nb_manques": len(resultat.manques), "retenu": retenu},
        )
    return retenu


def _compter_appel(
    db: Session,
    ligne: AnalysePhasage,
    *,
    modele: str,
    consommation_entree: int,
    consommation_sortie: int,
    details: Mapping[str, Any],
) -> None:
    """Cumule un appel facturé sur la ligne et le journalise (PHA-07), réponse retenue ou non."""
    ligne.nb_appels_ia += 1
    ligne.consommation_entree += consommation_entree
    ligne.consommation_sortie += consommation_sortie
    audit.enregistrer_systeme(
        db,
        action=audit.ACTION_PHASAGE_ANALYSE,
        cible_type=audit.CIBLE_ANALYSE_PHASAGE,
        cible_id=str(ligne.id),
        details={"etude_id": ligne.etude_id, "modele": modele, **details},
    )


# --- Cohérence avec HubSpot (PHA-04) -----------------------------------------------------

#: États depuis lesquels une revérification demandée par un utilisateur évalue l'analyse
#: (PHA-05). `en_cours` n'en est pas : c'est la tâche de fond qui conclura.
ETATS_REVERIFIABLES: Final[tuple[str, ...]] = (
    ETAT_ANALYSE_INCOMPLETE,
    ETAT_ANALYSE_EN_ATTENTE,
    ETAT_ANALYSE_PRETE,
)


@dataclass(frozen=True, slots=True)
class _Prealable:
    """Ce que l'évaluation a lu avant d'interroger HubSpot, et l'état de la ligne à ce moment.

    `etat` et `nb_appels_ia` datent la lecture : la conclusion n'est écrite que si la ligne
    n'a pas bougé depuis — ni close, ni relancée par un « compléter » (`_inchangee`).
    """

    etude: Etude
    extraction: ExtractionPhasage
    etat: str
    nb_appels_ia: int


def _inchangee(ligne: AnalysePhasage | None, prealable: _Prealable) -> bool:
    return (
        ligne is not None
        and ligne.etat == prealable.etat
        and ligne.nb_appels_ia == prealable.nb_appels_ia
    )


async def evaluer(
    db: Session,
    *,
    analyse_id: int,
    depuis: tuple[str, ...],
    hubspot: HubSpotClient | None = None,
) -> AnalysePhasage | None:
    """Pose l'état d'une analyse à partir de son résultat conservé (PHA-03, PHA-04).

    Trois issues, dans cet ordre :

    - des **manques** — ceux du document (PHA-02) et ceux que l'application impose (MET-06) —
      et l'analyse est `incomplete` : rien n'est confronté à HubSpot, il n'y a pas encore de
      résultat complet à confronter ;
    - un résultat complet qui **s'écarte** de la transaction : `en_attente`, écarts nommés,
      résultat **conservé** (PHA-04) ;
    - un résultat complet et concordant : `prete`, l'aperçu est disponible (PHA-06).

    `depuis` : les états dans lesquels l'analyse doit se trouver pour être évaluée — `en_cours`
    pour la tâche de fond, `ETATS_REVERIFIABLES` pour une revérification. Hors de ces états,
    rien n'est écrit et la ligne est rendue telle qu'elle est en base.

    `hubspot` : le client de l'action (revérification) — la transaction et les associations
    que sa resynchronisation a lues n'y sont pas relues ; la tâche de fond n'en passe pas.

    **Aucun appel au fournisseur d'IA ici** : c'est ce qui fait de la revérification de PHA-05
    une opération gratuite et vérifiable dans les journaux.

    HubSpot indisponible : l'analyse reste `en_attente` avec l'indisponibilité pour motif —
    rien n'est appliqué, rien n'est perdu, et une revérification ultérieure conclura (NFR-06).
    """
    prealable = await run_in_threadpool(_prealable_evaluation, db, analyse_id, depuis)
    if prealable is None:
        return await run_in_threadpool(_relire, db, analyse_id)

    try:
        lecture = await _lire_transaction(prealable.etude, hubspot)
    except (IntegrationError, AppError) as exc:
        logger.warning(
            "cohérence d'une analyse de phasage non établie : HubSpot illisible",
            extra={"analyse_id": analyse_id, "code": getattr(exc, "code", "inconnu")},
        )
        return await run_in_threadpool(_hubspot_indisponible, db, analyse_id, prealable)

    return await run_in_threadpool(
        _conclure, db, analyse_id=analyse_id, prealable=prealable, lecture=lecture
    )


def _relire(db: Session, analyse_id: int) -> AnalysePhasage | None:
    """La ligne telle qu'elle est en base, et non telle que la session l'a chargée."""
    return db.get(AnalysePhasage, analyse_id, populate_existing=True)


def _prealable_evaluation(
    db: Session, analyse_id: int, depuis: tuple[str, ...]
) -> _Prealable | None:
    """Étude et résultat exploitable, ou `None` après avoir posé l'état qui s'impose.

    Se termine toujours par un commit : la lecture de HubSpot qui suit se fait sans
    transaction ouverte ni verrou tenu.
    """
    ligne = _verrouiller(db, analyse_id)
    prealable: _Prealable | None = None
    if ligne is not None and ligne.etat in depuis:
        extraction = resultat_valide(ligne)
        if extraction is None:
            _poser(
                ligne,
                etat=ETAT_ANALYSE_ECHOUEE,
                erreur={"code": "sans_resultat", "message": MESSAGE_SANS_RESULTAT},
            )
        elif phasage_resultat.manques(extraction):
            _poser(ligne, etat=ETAT_ANALYSE_INCOMPLETE)
        else:
            prealable = _Prealable(
                etude=db.get(Etude, ligne.etude_id),  # type: ignore[arg-type]
                extraction=extraction,
                etat=ligne.etat,
                nb_appels_ia=ligne.nb_appels_ia,
            )
    db.commit()
    return prealable


async def _lire_transaction(
    etude: Etude,
    hubspot: HubSpotClient | None,
) -> tuple[Mapping[str, Any], Sequence[ContactAssocie]]:
    """Transaction et contacts associés, **sans leurs propriétés** (PHA-04).

    Le complément ne lit des contacts que leurs identifiants et leurs libellés : les
    intervenants sont désignés par identifiant, jamais par nom (NFR-05, MET-18).

    Avec le client d'une action qui vient de se resynchroniser (MET-10), transaction et
    associations sont déjà en mémoire : rien n'est relu.
    """
    client = hubspot or HubSpotClient()
    # `return_exceptions` : si les deux lectures échouent, la seconde exception ne doit pas
    # rester en vol sans que personne la relise (« Task exception was never retrieved »). La
    # première est relevée telle quelle : l'appelant trie sur son type.
    objet, contacts = await asyncio.gather(
        etudes.lire_transaction(client, etude.hubspot_deal_id),
        client.contacts_associes(etude.hubspot_deal_id, proprietes=()),
        return_exceptions=True,
    )
    for resultat in (objet, contacts):
        if isinstance(resultat, BaseException):
            raise resultat
    return etudes.proprietes_transaction(objet), contacts  # type: ignore[arg-type]


def _hubspot_indisponible(
    db: Session, analyse_id: int, prealable: _Prealable
) -> AnalysePhasage | None:
    """`en_attente`, HubSpot pour motif — si la ligne n'a pas bougé pendant la lecture."""
    ligne = _verrouiller(db, analyse_id)
    if _inchangee(ligne, prealable):
        _poser(
            ligne,  # type: ignore[arg-type]
            etat=ETAT_ANALYSE_EN_ATTENTE,
            erreur={
                "code": ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE,
                "message": MESSAGE_CRM_INDISPONIBLE,
            },
        )
    db.commit()
    return ligne


def _conclure(
    db: Session,
    *,
    analyse_id: int,
    prealable: _Prealable,
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
) -> AnalysePhasage | None:
    """Confronte le résultat complet à la transaction et pose `en_attente` ou `prete`.

    Rien n'est écrit si la ligne a bougé pendant la lecture de HubSpot : une analyse abandonnée
    entre-temps n'est pas rouverte, une analyse relancée n'est pas conclue sur l'ancien résultat.
    """
    ligne = _verrouiller(db, analyse_id)
    if ligne is None or not _inchangee(ligne, prealable):
        db.commit()
        return ligne
    controle = controler(db, ligne, prealable.extraction, lecture)
    ligne.complement = controle.complement.persiste()
    _poser(
        ligne,
        etat=ETAT_ANALYSE_EN_ATTENTE if controle.ecarts else ETAT_ANALYSE_PRETE,
        ecarts=controle.ecarts,
    )
    db.commit()
    db.refresh(ligne)
    return ligne


@dataclass(frozen=True, slots=True)
class Controle:
    """Ce que le contrôle de cohérence d'un résultat complet établit (PHA-04).

    `ecarts` vide vaut « applicable » ; `complement` est conservé dans les deux cas, pour que
    l'aperçu, la saisie de la répartition et l'écran des écarts disent la même chose que le
    contrôle qui vient d'avoir lieu.
    """

    ecarts: list[dict[str, Any]]
    complement: phasage_resultat.Complement
    #: La transaction telle que l'application la laissera, montants écrits
    #: (`montants_hubspot.transaction_projetee`) ; `None` si le complément n'a pas abouti.
    transaction: Mapping[str, Any] | None = None


#: Réglages que lit le contrôle d'une analyse (ADM-04), en une fois : le prix du JEH par défaut,
#: et les pourcentages par défaut des frais que l'application écrira.
_CLES_PARAMETRES: Final[tuple[str, ...]] = (
    parametres.CLE_PRIX_JEH_DEFAUT,
    *montants_hubspot.CLES_POURCENTAGES_DEFAUTS.values(),
)


def controler(
    db: Session,
    ligne: AnalysePhasage,
    extraction: ExtractionPhasage,
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
    *,
    saisie: phasage_resultat.Repartition | None = None,
    lus: parametres.Lus = None,
    prix_jeh: float | None = None,
) -> Controle:
    """Complète un résultat **complet** depuis la transaction, puis l'y confronte (PHA-04).

    Deux familles, et une seule règle pour la seconde : le complément — prix du JEH par défaut,
    lu ici dans les paramètres (ADM-04), intervenants et répartition —, propre à l'analyse
    (`services/phasage_resultat.py`), puis les comparaisons de totaux de
    `services/coherence_json.py` — les mêmes, exactement, que celles qui ouvriront une
    incohérence `phasage_incoherent` si le JSON s'en écarte plus tard (MET-17). Elles sont
    appliquées au payload que l'application **produirait**, et à la transaction qu'elle
    **laissera** — ses montants écrits (§15.39) —, pas aux courants : c'est ce qui garantit
    qu'une analyse déclarée prête n'ouvre pas une incohérence en étant appliquée. Le prix et
    les JEH que porte la transaction ne retiennent donc pas l'analyse : l'application les
    remplace.

    Un complément incomplet arrête là : sans intervenants, il n'y a pas de payload à
    projeter, et les totaux seraient comparés sur des phases amputées.

    `saisie` : une répartition qui n'est pas encore rangée sur la ligne — celle d'une correction
    (`corriger`) — à la place de la saisie conservée. `lus` : les réglages `_CLES_PARAMETRES`
    déjà lus par l'appelant, sinon lus ici. `prix_jeh` : le prix du JEH par défaut à reprendre
    à la place du réglage courant — celui de l'aperçu confirmé, à l'application.
    """
    proprietes, contacts = lecture
    if lus is None:
        lus = parametres.valeurs(db, _CLES_PARAMETRES)
    if prix_jeh is None:
        prix_jeh = parametres.prix_jeh_defaut(db, lus=lus)
    complement, ecarts = phasage_resultat.completer(
        extraction, contacts, saisie or repartition_saisie(ligne), prix_jeh_defaut=prix_jeh
    )
    if ecarts:
        return Controle(ecarts=ecarts, complement=complement)

    blocs = phasage_resultat.blocs_phasage(extraction, complement)
    _, _, ecriture = etudes_json.projeter_phasage(
        db, etude_id=ligne.etude_id, blocs=blocs, phasage=_bloc_phasage(ligne)
    )
    regles = montants_hubspot.regles_etude(db, ecriture.modele, lus=lus)
    projetee = montants_hubspot.transaction_projetee(
        proprietes, montants_hubspot.montants_cibles(ecriture.modele, regles)
    )
    controles = coherence_json.controles_phasage_en_echec(ecriture.charge, projetee, contacts)
    return Controle(
        ecarts=[{"ecart": code, "valeurs": valeurs} for code, valeurs in controles.items()],
        complement=complement,
        transaction=projetee,
    )


# --- Écriture de l'état ------------------------------------------------------------------


def _poser(
    ligne: AnalysePhasage,
    *,
    etat: str,
    ecarts: Sequence[dict[str, Any]] = (),
    erreur: dict[str, Any] | None = None,
) -> AnalysePhasage:
    """Pose l'état d'une analyse, sans valider : l'appelant décide de la transaction.

    Écarts et erreur sont **remplacés** à chaque transition : ceux d'un contrôle précédent ne
    décrivent plus la ligne. Seul le contrôle qui conclut `en_attente` en passe ; une attente
    pour HubSpot indisponible n'en a pas — rien n'a été confronté.
    """
    if etat in (ETAT_ANALYSE_EN_COURS, ETAT_ANALYSE_ECHOUEE):
        # Une nouvelle analyse (« compléter »), ou un échec — même constaté après un résultat,
        # à une revérification : il n'y a plus de résultat dont dire la durée.
        ligne.analyse_terminee_le = None
    elif ligne.etat == ETAT_ANALYSE_EN_COURS and etat in _ETATS_A_RESULTAT:
        # Fin de l'analyse, dans la transaction qui pose son résultat : la carte, qui cesse
        # d'interroger à cet état, lit sa durée du même coup (NFR-10).
        ligne.analyse_terminee_le = maintenant()
    ligne.etat = etat
    ligne.ecarts = list(ecarts)
    ligne.erreur = erreur
    return ligne


def _echouer(
    analyse_id: int,
    *,
    code: str,
    message: str,
    rejet: ReponseRejeteeError | None = None,
) -> str | None:
    """Marque `echouee` une analyse encore `en_cours`, dans une session propre (PHA-03, NFR-06).

    Une analyse close pendant l'appel (abandon, reprise de zéro) le reste : son échec ne la
    rouvre pas plus que son succès. `rejet` — une réponse reçue, donc facturée, mais
    inexploitable — est compté et journalisé dans tous les cas (PHA-07).

    Rend l'état posé — `echouee` —, ou `None` si l'analyse était déjà close.
    """
    with SessionLocal.begin() as db:
        ligne = _verrouiller(db, analyse_id)
        if ligne is None:  # remplacée par un nouveau dépôt pendant l'appel (§15.40)
            return None
        if rejet is not None:
            _compter_appel(
                db,
                ligne,
                modele=rejet.modele,
                consommation_entree=rejet.consommation_entree,
                consommation_sortie=rejet.consommation_sortie,
                details={"code": rejet.code},
            )
        if ligne.etat != ETAT_ANALYSE_EN_COURS:
            return None
        logger.warning(
            "analyse de phasage échouée",
            extra={"analyse_id": analyse_id, "etude_id": ligne.etude_id, "code": code},
        )
        _poser(ligne, etat=ETAT_ANALYSE_ECHOUEE, erreur={"code": code, "message": message})
        return ETAT_ANALYSE_ECHOUEE


def echouer_les_analyses_interrompues() -> int:
    """Ferme au démarrage les analyses `en_cours` d'un processus qui n'existe plus (PHA-03).

    Une analyse `en_cours` est, par définition, une tâche de fond en vol : un redémarrage la
    perd, et la laisser telle quelle bloquerait l'étude pour toujours derrière une analyse que
    personne n'achèvera. Elle passe donc à `echouee`, **relançable** — l'utilisateur redépose
    ou reprend, et l'étude n'a plus d'analyse ouverte qui l'empêche.

    Appelé par le `lifespan` (`main.py`), une fois par démarrage. Rend le nombre de lignes
    fermées, pour la ligne de journal.

    **Suppose un seul processus** (la contrainte d'un seul worker uvicorn, `ARCHITECTURE.md`) :
    toute ligne `en_cours` est alors orpheline. Avec plusieurs workers, ou un déploiement qui
    démarre le nouveau conteneur avant d'arrêter l'ancien, elle ferait échouer les analyses en
    vol des autres processus — sans les rouvrir pour autant, les transitions de la tâche étant
    conditionnelles.
    """
    with SessionLocal.begin() as db:
        ferme = db.execute(
            update(AnalysePhasage)
            .where(AnalysePhasage.etat == ETAT_ANALYSE_EN_COURS)
            .values(
                etat=ETAT_ANALYSE_ECHOUEE,
                ecarts=[],
                erreur={"code": "interrompue", "message": MESSAGE_INTERROMPUE},
            )
            .execution_options(synchronize_session=False)
        ).rowcount
    return int(ferme or 0)


#: Ce qu'une tâche fait en dehors de l'appel au fournisseur : télécharger le PDF depuis le
#: Drive, lire HubSpot, écrire l'état. Chacun de ces appels est borné par les délais et rejeux
#: communs des intégrations ; la marge les couvre largement.
MARGE_HORS_APPEL_IA: Final[timedelta] = timedelta(minutes=10)

#: Durée au-delà de laquelle une analyse `en_cours` n'a plus de tâche pour l'achever : la plus
#: longue tâche possible, soit l'échéance de l'appel au fournisseur (rejeux compris,
#: `integrations/ia/base.py`) plus la marge. Dérivée, pour qu'allonger l'échéance ne fasse pas
#: fermer des analyses encore en vol.
DUREE_MAX_EN_COURS: Final[timedelta] = (
    timedelta(seconds=ECHEANCE_ANALYSE_SECONDES) + MARGE_HORS_APPEL_IA
)


def echouer_si_interrompue(db: Session, etude_id: int) -> None:
    """Ferme l'analyse `en_cours` d'une étude si sa tâche ne peut plus l'achever (PHA-03).

    Le démarrage ferme les analyses d'un processus disparu ; reste le cas où la tâche meurt
    sans redémarrage — son filet lui-même a échoué, base momentanément injoignable. Sans ceci,
    l'étude resterait bloquée jusqu'au prochain redémarrage. Une ligne `en_cours` que rien
    n'a touchée depuis `DUREE_MAX_EN_COURS` est donc tenue pour interrompue, à la lecture de
    l'état et au dépôt. Rejoint la transaction de l'appelant ; la tâche, si elle vivait
    encore, n'écrirait plus rien sur une ligne close.
    """
    ligne = ouverte(db, etude_id)
    if ligne is None or not _perimee(ligne):
        return
    ligne = _verrouiller(db, ligne.id)
    if ligne is None or not _perimee(ligne):
        return
    logger.warning(
        "analyse de phasage restée en cours sans tâche, fermée",
        extra={"analyse_id": ligne.id, "etude_id": etude_id},
    )
    _poser(
        ligne,
        etat=ETAT_ANALYSE_ECHOUEE,
        erreur={"code": "interrompue", "message": MESSAGE_INTERROMPUE},
    )
    db.flush()


def _perimee(ligne: AnalysePhasage) -> bool:
    return (
        ligne.etat == ETAT_ANALYSE_EN_COURS
        and datetime.now(UTC) - en_utc(ligne.updated_at) > DUREE_MAX_EN_COURS
    )


# --- Sortie de l'attente (PHA-05) --------------------------------------------------------


def _exiger_reprenable(ligne: AnalysePhasage) -> None:
    """Refuse d'agir sur une analyse dont le traitement est en vol.

    Les trois autres états ouverts — `incomplete`, `en_attente`, `prete` — se revérifient et se
    complètent tous : rien n'interdit de reconfirmer qu'une analyse prête tient encore. Les
    états terminaux, eux, n'arrivent pas jusqu'ici : `obtenir_ouverte` a déjà répondu `404`,
    et une analyse `echouee` se reprend par un nouveau dépôt, l'étude n'ayant plus d'analyse
    ouverte qui l'en empêche (PHA-03).
    """
    if ligne.etat == ETAT_ANALYSE_EN_COURS:
        raise conflict(MESSAGE_ANALYSE_EN_COURS, raison="analyse_en_cours", etat=ligne.etat)


def _reprenable_avec_resultat(
    db: Session, etude_id: int
) -> tuple[AnalysePhasage, ExtractionPhasage]:
    """L'analyse ouverte, reprenable, et son résultat — ce que « compléter » et « répartir »
    reprennent ; `409` si elle n'a pas de résultat à reprendre."""
    ligne = obtenir_ouverte(db, etude_id)
    _exiger_reprenable(ligne)
    extraction = resultat_valide(ligne)
    if extraction is None:
        raise conflict(MESSAGE_SANS_RESULTAT, raison="analyse_sans_resultat", etat=ligne.etat)
    return ligne, extraction


def _relire_reprenable(db: Session, analyse_id: int) -> AnalysePhasage:
    """La ligne relue verrouillée, encore ouverte et reprenable, avant d'y écrire une saisie :
    deux actions concurrentes ont pu passer le premier contrôle pendant la resynchronisation."""
    ligne = _verrouiller(db, analyse_id)
    if ligne is None or ligne.etat not in ETATS_ANALYSE_OUVERTS:
        raise not_found(MESSAGE_SANS_ANALYSE)
    _exiger_reprenable(ligne)
    return ligne


async def reverifier(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> AnalysePhasage:
    """Recontrôle la cohérence du résultat conservé, **sans appeler l'IA** (PHA-05).

    C'est l'issue de l'attente après une correction faite dans HubSpot : le travail déjà fait
    n'est pas refait, il est re-jugé. La resynchronisation préalable (MET-10) fait entrer dans
    le JSON les personnes que HubSpot vient d'associer, et l'analyse en tire les conséquences.

    Aucun chemin de cette fonction ne construit de `DemandeAnalyse` : c'est vérifiable dans les
    journaux, et la suite de tests le vérifie sur les appels reçus par le double.
    """
    ligne = await run_in_threadpool(obtenir_ouverte, db, etude_id)
    await run_in_threadpool(_exiger_reprenable, ligne)
    # Un client pour toute l'action : l'évaluation reprend la transaction et les associations
    # que la resynchronisation vient de lire — rien ne les a écrites depuis.
    client = hubspot or HubSpotClient()
    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_PHASAGE,
        principal=principal,
        hubspot=client,
        request=request,
    )
    await run_in_threadpool(
        _journaliser_action,
        db,
        ligne,
        principal=principal,
        action=audit.ACTION_PHASAGE_REVERIFICATION,
        details={},
        request=request,
    )
    evaluee = await evaluer(db, analyse_id=ligne.id, depuis=ETATS_REVERIFIABLES, hubspot=client)
    return evaluee or ligne


async def completer(
    db: Session,
    *,
    etude_id: int,
    contexte: str,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> AnalysePhasage:
    """Repart du résultat conservé, à la lumière d'un contexte complémentaire (PHA-05).

    Le contexte est validé **au bord** : vide ou de plus de 4000 caractères, la requête est
    refusée en `422` avant tout traitement. L'abstraction le borne aussi, mais elle le fait en
    `ValueError` — une erreur de programmation, pas une saisie d'utilisateur à rapporter.

    L'analyse repasse `en_cours` et la tâche de fond reprend, cette fois avec le résultat
    précédent et **tous** les contextes de la ligne joints à la demande : le fournisseur corrige
    au lieu de recommencer, sans perdre ce qu'un contexte antérieur avait apporté. La durée
    affichée de cette nouvelle analyse court depuis l'entrée ici (`analyse_lancee_le`).
    """
    lancee_le = maintenant()
    texte = verifier_contexte(contexte)
    ligne, _ = await run_in_threadpool(_reprenable_avec_resultat, db, etude_id)

    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_PHASAGE,
        principal=principal,
        hubspot=hubspot,
        request=request,
    )
    ligne = await run_in_threadpool(
        _consigner_contexte, db, ligne, texte=texte, principal=principal, request=request
    )
    ligne.analyse_lancee_le = lancee_le
    return ligne


async def repartir(
    db: Session,
    *,
    etude_id: int,
    repartition: phasage_resultat.Repartition,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> AnalysePhasage:
    """Range la répartition des JEH saisie, puis recontrôle **sans appeler l'IA** (PHA-05).

    La saisie est refusée en `422` au bord si une phase ne somme pas à ses JEH, ou cite deux
    fois un intervenant : le message nomme la phase. Qu'elle cite chaque intervenant de la
    transaction (0 JEH compris) et ne donne de JEH qu'à eux, c'est l'évaluation qui le juge, sur
    la transaction relue (`phasage_resultat.repartition_a_revoir`) — un contact
    désassocié ou un intervenant ajouté entre-temps remet l'analyse en attente d'une
    répartition.
    """
    ligne, extraction = await run_in_threadpool(_reprenable_avec_resultat, db, etude_id)
    erreurs = phasage_resultat.erreurs_repartition(extraction.phases, repartition)
    if erreurs:
        raise champ_refuse("phases", " ".join(erreurs), type_="value_error")

    client = hubspot or HubSpotClient()
    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_PHASAGE,
        principal=principal,
        hubspot=client,
        request=request,
    )
    await run_in_threadpool(
        _consigner_repartition,
        db,
        ligne,
        repartition=repartition,
        principal=principal,
        request=request,
    )
    evaluee = await evaluer(db, analyse_id=ligne.id, depuis=ETATS_REVERIFIABLES, hubspot=client)
    return evaluee or ligne


def _consigner_repartition(
    db: Session,
    ligne: AnalysePhasage,
    *,
    repartition: phasage_resultat.Repartition,
    principal: Principal,
    request: Any,
) -> None:
    """Range la saisie sur la ligne relue verrouillée, et journalise (PHA-05, PHA-07)."""
    ligne = _relire_reprenable(db, ligne.id)
    ligne.repartition = phasage_resultat.repartition_persistee(repartition)
    _journaliser_action(
        db,
        ligne,
        principal=principal,
        action=audit.ACTION_PHASAGE_REPARTITION,
        details={"nb_phases": len(repartition)},
        request=request,
    )
    db.commit()


# --- Correction de l'aperçu avant confirmation (PHA-06, GEN-17) --------------------------

MESSAGE_CORRECTION_INCOHERENTE: Final[str] = (
    "Cette correction rend l'analyse incohérente avec la transaction HubSpot ({ecarts}) : "
    "rien n'a été enregistré. Reprenez-la, ou corrigez la transaction."
)


async def corriger(
    db: Session,
    *,
    etude_id: int,
    corrections: CorrectionsIn,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> AnalysePhasage:
    """Corrige le résultat d'une analyse **prête** avant sa confirmation (PHA-06, GEN-17).

    **Le résultat conservé est corrigé**, plutôt que les corrections portées par la
    confirmation : l'aperçu recalculé est celui de la ligne, il survit à une relecture et la
    confirmation reste inchangée — elle applique ce que l'aperçu montre. Un « compléter »
    ultérieur repart de ce résultat corrigé : l'IA corrige au lieu de défaire. La correction
    est journalisée (`phasage.correction`, PHA-07).

    Avec plusieurs intervenants — ceux de la transaction **relue** après la resynchronisation,
    pas ceux du dernier contrôle —, les JEH de chaque phase se répartissent dans la même
    correction : la répartition saisie (PHA-05) est remplacée, et une phase qui ne tombe pas
    juste est refusée en `422`, comme une saisie de répartition, sans rien écrire ; une
    répartition juste qui ne cite pas chacun de ces intervenants (0 JEH compris), ou donne des
    JEH à un contact retiré, l'est ensuite en `409 correction_incoherente` — le contrôle d'une
    saisie de `repartir` (`_repartition_corrigee`).

    **PHA-04 rejoué avant d'écrire** : une correction que la transaction contredit — un total
    de JEH ou un prix qui ne lui correspond plus — est refusée en `409`
    (`correction_incoherente`, écarts nommés), sans rien enregistrer : l'analyse reste prête et
    l'aperçu inchangé. C'est le garde-fou de l'analyse, plus strict que la fenêtre de
    génération, qui enregistre la correction puis refuse la génération (GEN-17).
    """
    phases = None if corrections.phases is None else _phases_envoyees(corrections.phases)
    livrables = (
        None
        if corrections.livrables is None
        else [livrable.model_dump() for livrable in corrections.livrables]
    )
    elements_client = (
        None
        if corrections.elements_client is None
        else [element.model_dump() for element in corrections.elements_client]
    )
    ligne = await run_in_threadpool(obtenir_ouverte, db, etude_id)
    if ligne.etat != ETAT_ANALYSE_PRETE:
        raise conflict(MESSAGE_PAS_APPLICABLE, raison="analyse_non_prete", etat=ligne.etat)
    extraction = resultat_valide(ligne)
    if extraction is None:  # pragma: no cover - une analyse prête a un résultat lisible
        raise conflict(MESSAGE_PAS_APPLICABLE, raison="analyse_non_prete", etat=ligne.etat)
    modulables = _phases_modulables(corrections.phases)
    corrigee = phasage_resultat.extraction_corrigee(
        extraction,
        phases=phases,
        livrables=livrables,
        elements_client=elements_client,
        phases_modulables=modulables,
    )

    client = hubspot or HubSpotClient()
    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_PHASAGE,
        principal=principal,
        hubspot=client,
        request=request,
    )
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    lecture = await _lire_transaction(etude, client)
    # Les intervenants de la transaction **relue**, pas ceux du dernier contrôle : un intervenant
    # ajouté ou retiré dans HubSpot depuis l'analyse change ce que la correction doit porter.
    saisie = _repartition_corrigee(corrigee, phases, lecture[1])
    return await run_in_threadpool(
        _consigner_correction,
        db,
        analyse_id=ligne.id,
        corrigee=corrigee,
        saisie=saisie,
        phases_modulables=modulables,
        lecture=lecture,
        listes=[
            nom
            for nom, valeur in (
                ("phases", phases),
                ("livrables", livrables),
                ("elements_client", elements_client),
            )
            if valeur is not None
        ],
        principal=principal,
        request=request,
    )


MESSAGE_ORIGINES_PARTIELLES: Final[str] = (
    "Chaque phase dit de quelle phase elle vient, ou aucune : rouvrez l'éditeur."
)


def _phases_envoyees(phases: Sequence[PhaseCorrigeeIn]) -> list[dict[str, Any]]:
    """Les phases corrigées, avec `prix_jeh` seulement là où le client l'a écrit (PHA-04) : nul,
    c'est le prix par défaut ; omis — un client qui ne corrige pas le prix —, la phase garde
    celui du résultat (`phasage_resultat.extraction_corrigee`)."""
    return [
        phase.model_dump(
            exclude=None
            if phasage_resultat.CHAMP_PRIX_JEH in phase.model_fields_set
            else {phasage_resultat.CHAMP_PRIX_JEH}
        )
        for phase in phases
    ]


def _phases_modulables(phases: Sequence[PhaseCorrigeeIn] | None) -> bool:
    """Vrai si les phases envoyées s'ajoutent et se retirent (2026-10-27) : le client a écrit
    `origine` sur chacune — **même nulle** : une liste de phases toutes ajoutées n'a aucune
    origine à faire valoir —, ou n'en envoie aucune, ce qu'une correction à leur place ne fait
    jamais. Une origine écrite sur certaines phases seulement est refusée en `422` : la phase
    qui n'en dit rien serait prise pour une phase ajoutée, et perdrait son prix et ses dates."""
    if phases is None:
        return False
    ecrites = ["origine" in phase.model_fields_set for phase in phases]
    if any(ecrites) and not all(ecrites):
        raise champ_refuse("phases", MESSAGE_ORIGINES_PARTIELLES, type_="value_error")
    return all(ecrites)


def _repartition_corrigee(
    corrigee: ExtractionPhasage,
    phases: Sequence[Mapping[str, Any]] | None,
    contacts: Sequence[ContactAssocie],
) -> phasage_resultat.Repartition | None:
    """La répartition portée par les phases corrigées, quand la transaction relue (`contacts`)
    a plusieurs intervenants — sinon `None` : un seul intervenant réalise tous les JEH, sans
    saisie, et l'absence d'intervenant est un écart du contrôle (PHA-04).

    Le contrôle est celui d'une saisie de répartition relue par le contrôle — un seul verdict
    (`phasage_resultat.repartition_a_revoir`, partagé avec `completer` et la fenêtre de
    génération), lu une fois, dans son ordre : une phase qui ne tombe pas juste est refusée
    d'abord, en `422` sur `phases` — le champ fautif, nommé comme le refus de `repartir` ; puis
    la répartition doit **citer chaque intervenant** de la transaction relue, au moins une
    fois, **0 JEH compris** (décision du 2026-10-21), et ne donner de JEH qu'à eux — un
    intervenant omis ou un contact retiré qui réalise encore des JEH refusent la correction en
    `409 correction_incoherente` (`repartition_a_saisir`, `phasage_resultat.couverture_refusee`),
    le refus même que l'écart du contrôle aurait opposé. Avec un seul intervenant, il n'y a pas
    de saisie : seul un contact retiré qui réalise encore des JEH est refusé.

    La saisie rendue — rangée sur la ligne, relue par `completer` et `repartition_proposee` —
    ne garde que les intervenants de la transaction relue : un contact retiré, cité à 0, n'y
    survit pas, et s'il revient dans HubSpot la saisie l'omet au lieu de le reprendre à 0.
    """
    if phases is None:
        return None
    intervenants = set(coherence_json.identifiants_par_role(contacts)["intervenants"])
    if not intervenants:  # l'écart du contrôle le dit
        return None
    saisie = phasage_resultat.repartition_du_payload(phases)
    verdict = phasage_resultat.repartition_a_revoir(corrigee.phases, saisie, intervenants)
    unique = len(intervenants) < 2
    if verdict.erreurs and not unique:
        raise champ_refuse("phases", " ".join(verdict.erreurs), type_="value_error")
    if phasage_resultat.couverture_refusee(verdict, intervenants):
        raise _repartition_non_couvrante()
    if unique:
        return None
    return [[jeh for jeh in phase if jeh.hubspot_contact_id in intervenants] for phase in saisie]


def _repartition_non_couvrante() -> AppError:
    """Le refus d'une correction dont la répartition omet un intervenant de la transaction
    relue, ou donne des JEH à un contact retiré : celui qu'opposerait `_consigner_correction`
    à l'écart du contrôle."""
    return conflict(
        MESSAGE_CORRECTION_INCOHERENTE.format(
            ecarts=libelles.libelle(libelles.ECARTS_PHASAGE, ECART_REPARTITION_A_SAISIR)
        ),
        raison=RAISON_CORRECTION_INCOHERENTE,
        ecarts=[ECART_REPARTITION_A_SAISIR],
    )


def _consigner_correction(
    db: Session,
    *,
    analyse_id: int,
    corrigee: ExtractionPhasage,
    saisie: phasage_resultat.Repartition | None,
    phases_modulables: bool,
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
    listes: list[str],
    principal: Principal,
    request: Any,
) -> AnalysePhasage:
    """Contrôle la correction (PHA-04), puis la range sur la ligne relue verrouillée et
    journalise — ou refuse sans rien écrire."""
    ligne = _verrouiller(db, analyse_id)
    if ligne is None or ligne.etat != ETAT_ANALYSE_PRETE:
        raise conflict(
            MESSAGE_PAS_APPLICABLE,
            raison="analyse_non_prete",
            etat=None if ligne is None else ligne.etat,
        )
    controle = controler(db, ligne, corrigee, lecture, saisie=saisie)
    if controle.ecarts:
        codes = [ecart["ecart"] for ecart in controle.ecarts]
        cites = ", ".join(libelles.libelle(libelles.ECARTS_PHASAGE, code) for code in codes)
        raise conflict(
            MESSAGE_CORRECTION_INCOHERENTE.format(ecarts=cites),
            raison=RAISON_CORRECTION_INCOHERENTE,
            ecarts=codes,
        )
    ligne.resultat = corrigee.model_dump(mode="json")
    if saisie is not None:
        ligne.repartition = phasage_resultat.repartition_persistee(saisie)
    elif phases_modulables:
        # Une répartition rangée se lit phase par phase, à leur rang : des phases ajoutées,
        # retirées ou déplacées la décaleraient. Un seul intervenant n'en a pas besoin, et s'il
        # en revient un second, elle se ressaisit sur les phases actuelles.
        ligne.repartition = None
    ligne.complement = controle.complement.persiste()
    _journaliser_action(
        db,
        ligne,
        principal=principal,
        action=audit.ACTION_PHASAGE_CORRECTION,
        details={
            "listes": listes,
            "nb_phases": len(corrigee.phases),
            "nb_livrables": len(corrigee.livrables),
            "nb_elements_client": len(corrigee.elements_client),
        },
        request=request,
    )
    db.commit()
    db.refresh(ligne)
    return ligne


def verifier_contexte(contexte: str) -> str:
    """Contexte complémentaire admissible (PHA-05), ou `422` sur le champ — 4000 caractères.

    Les fins de ligne sont ramenées à LF avant de compter : un formulaire multipart (le dépôt)
    les envoie en CRLF, et chacune compterait double contre le compteur de la saisie."""
    texte = (contexte or "").replace("\r\n", "\n").strip()
    if not texte:
        raise champ_refuse(
            "contexte", "Écrivez ce qui manque avant de relancer l'analyse.", type_="value_error"
        )
    if len(texte) > TAILLE_MAX_CONTEXTE:
        raise champ_refuse(
            "contexte",
            f"Le contexte complémentaire ne peut pas dépasser {TAILLE_MAX_CONTEXTE} caractères.",
            type_="too_long",
            taille_max=TAILLE_MAX_CONTEXTE,
        )
    return texte


def contexte_de_depot(contexte: str | None) -> str | None:
    """Contexte facultatif d'un dépôt (PHA-01) : `None` s'il est absent, vide ou blanc.

    Présent, il passe par `verifier_contexte` — même borne, même refus `422` sur le champ
    `contexte` que pour « compléter ».
    """
    if contexte is None or not contexte.strip():
        return None
    return verifier_contexte(contexte)


def _entree_contexte(texte: str, principal: Principal) -> dict[str, str]:
    """Un contexte tel que la ligne d'analyse le range (`contextes`), au dépôt comme après."""
    return {
        "texte": texte,
        "membre_id": principal.membre_id,
        "ajoute_le": maintenant().isoformat(),
    }


def _consigner_contexte(
    db: Session, ligne: AnalysePhasage, *, texte: str, principal: Principal, request: Any
) -> AnalysePhasage:
    """Range le contexte, remet l'analyse `en_cours` et journalise (PHA-05, PHA-07).

    La ligne est relue verrouillée et l'état recontrôlé : deux « compléter » concurrents ont pu
    passer tous deux le premier contrôle, pendant la resynchronisation. Le second reçoit `409`
    — un seul appel au fournisseur — et le contexte du premier n'est pas écrasé.
    """
    ligne = _relire_reprenable(db, ligne.id)
    ligne.contextes = [*(ligne.contextes or []), _entree_contexte(texte, principal)]
    _poser(ligne, etat=ETAT_ANALYSE_EN_COURS)
    _journaliser_action(
        db,
        ligne,
        principal=principal,
        action=audit.ACTION_PHASAGE_CONTEXTE,
        # Le texte n'entre pas dans l'audit : il est déjà sur la ligne d'analyse, et le
        # journal d'audit est lisible par tout `manage` (NFR-04, §11.3).
        details={"longueur_contexte": len(texte)},
        request=request,
    )
    return ligne


async def abandonner(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    request: Any = None,
) -> AnalysePhasage:
    """Abandonne l'analyse ouverte : l'étude n'en a plus, rien n'est écrit au JSON (PHA-03).

    Le résultat reste en base et le PDF sur le Drive jusqu'au dépôt suivant, qui les remplace
    (§15.40). Aucune resynchronisation : abandonner ne lit ni n'écrit le JSON d'étude, MET-10
    ne s'y applique pas.
    """
    return await run_in_threadpool(
        _abandonner, db, etude_id=etude_id, principal=principal, request=request
    )


def _abandonner(
    db: Session, *, etude_id: int, principal: Principal, request: Any
) -> AnalysePhasage:
    ligne = obtenir_ouverte(db, etude_id, verrou=True)
    _poser(ligne, etat=ETAT_ANALYSE_ABANDONNEE)
    _journaliser_action(
        db,
        ligne,
        principal=principal,
        action=audit.ACTION_PHASAGE_ABANDON,
        details={"raison": "abandon"},
        request=request,
    )
    db.commit()
    db.refresh(ligne)
    return ligne


# --- Application (PHA-06) ----------------------------------------------------------------


async def appliquer(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Application:
    """Écrit les blocs de provenance phasage du JSON d'étude (PHA-06) — après confirmation.

    Séquence, et ce que chaque étape empêche :

    1. l'analyse est `prete` — sinon `409`, avec ce qu'il reste à corriger ;
    2. **MET-10** : le JSON est resynchronisé, et l'application refusée si HubSpot est
       indisponible ou l'étude incohérente. C'est ce qui empêche d'écrire des phases dans un
       JSON dont les montants sont périmés ;
    3. **PHA-04 rejoué** sur le résultat conservé : entre le moment où l'analyse est devenue
       prête et celui-ci, un intervenant a pu être désassocié dans HubSpot. Un écart renvoie
       l'analyse `en_attente` et refuse l'application (`409`) — rien n'est écrit ;
    4. l'écriture, par le chemin unique du JSON d'étude, et la clôture de l'analyse en
       `appliquee`. Les incohérences du JSON sont rétablies sur le payload écrit et la
       transaction projetée — montants écrits : un phasage incohérent que l'analyse corrige
       est levé, et aucun ne s'ouvre pour le prix ou les JEH qu'elle va écrire. Les documents
       déjà générés ne sont pas touchés : ils vivent sur le Drive et ne sont pas régénérés par
       une écriture du JSON ;
    5. **les montants dans HubSpot** (§15.39), une fois le phasage validé : le montant total
       sans frais et les JEH des phases facturées, les frais selon leur règle et le montant
       total (`_ecrire_montants`). Une panne à cette écriture ne défait pas le phasage : elle
       est rendue en avertissement, les incohérences sont rétablies sur la transaction lue, et
       le `phasage_incoherent` qui s'ouvre alors se répare par « aligner les montants ».

    Les réglages des paramètres (prix du JEH, pourcentages des frais) sont lus une fois.

    Rend l'analyse close, le modèle écrit et l'avertissement éventuel, pour que l'appelant
    serve le tout sans relire.
    """
    ligne = await run_in_threadpool(obtenir_ouverte, db, etude_id)
    if ligne.etat != ETAT_ANALYSE_PRETE:
        raise conflict(MESSAGE_PAS_APPLICABLE, raison="analyse_non_prete", etat=ligne.etat)

    client = hubspot or HubSpotClient()
    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_PHASAGE,
        principal=principal,
        hubspot=client,
        request=request,
    )

    # PHA-04 rejoué sur la transaction que la resynchronisation vient de lire, gardée par le
    # client — rien ne l'a écrite depuis —, et sur les contacts relus avec leurs noms.
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    lecture = await _lire_transaction(etude, client)
    lus = await run_in_threadpool(parametres.valeurs, db, _CLES_PARAMETRES)
    ligne, modele = await run_in_threadpool(
        _ecrire_application,
        db,
        analyse_id=ligne.id,
        lecture=lecture,
        lus=lus,
        principal=principal,
        request=request,
    )
    avertissement = await _ecrire_montants(
        db,
        client,
        ligne=ligne,
        modele=modele,
        lecture=lecture,
        lus=lus,
        principal=principal,
        request=request,
    )
    return Application(ligne=ligne, modele=modele, avertissement=avertissement)


@dataclass(frozen=True, slots=True)
class Application:
    """Issue d'une application (PHA-06) : l'analyse close, le modèle écrit, et l'avertissement
    d'une écriture des montants dans HubSpot qui n'a pas abouti — `None` sinon."""

    ligne: AnalysePhasage
    modele: Any
    avertissement: str | None = None


#: Avertissement d'une application dont les montants n'ont pas pu être écrits dans HubSpot.
AVERTISSEMENT_MONTANTS: Final[str] = (
    "Le phasage est appliqué, mais ses montants n'ont pas pu être écrits dans HubSpot. "
    "Utilisez « Écrire dans HubSpot » dans le bandeau des incohérences pour les y reporter."
)

#: Avertissement d'une application dont les montants sont écrits dans HubSpot, mais que la
#: resynchronisation qui suit n'a pas reportés dans ETIC Docs.
AVERTISSEMENT_MONTANTS_A_SYNCHRONISER: Final[str] = (
    "Le phasage est appliqué et ses montants sont écrits dans HubSpot ; ETIC Docs les affichera "
    "à la prochaine synchronisation."
)


async def _ecrire_montants(
    db: Session,
    client: HubSpotClient,
    *,
    ligne: AnalysePhasage,
    modele: Any,
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
    lus: parametres.Lus,
    principal: Principal,
    request: Any,
) -> str | None:
    """Écrit dans la transaction les montants du phasage appliqué (§15.39) ; rend
    l'avertissement d'une écriture qui n'a pas abouti, `None` sinon.

    Sans changement dans HubSpot, rien n'est resynchronisé : l'application vient d'écrire le
    JSON et ses incohérences. Le phasage est déjà validé : une panne ici ne le défait pas, et la
    session est remise au propre (`rollback`), pour que la fin de requête ne valide rien d'une
    écriture à demi faite. Deux pannes, deux suites :

    - **à l'écriture** (`montants_hubspot.envoyer`) : HubSpot n'a pas reçu les montants (des
      lignes écrites avant la panne sont journalisées, et reflétées par la synchronisation
      suivante). Les incohérences,
      établies sur la transaction projetée, sont rétablies sur `lecture`, la transaction lue
      avant l'application : le `phasage_incoherent` qui s'ouvre propose « aligner les
      montants ». Un échec de ce rétablissement est journalisé, sans défaire l'application ;
    - **à la resynchronisation qui suit** une écriture acceptée — et auditée, l'audit est déjà
      validé : HubSpot est juste, et les incohérences, établies sur la transaction projetée,
      aussi. Seul le bloc `transaction` du JSON a une synchronisation de retard ; la suivante
      le rattrape, et l'avertissement le dit.

    Une convention cadre n'a pas de montant (§5.1.1) — ni de phasage : elle n'arrive jamais ici.
    """
    try:
        regles = await run_in_threadpool(lambda: montants_hubspot.regles_etude(db, modele, lus=lus))
        ecrite = await montants_hubspot.envoyer(
            db,
            client,
            etude_id=ligne.etude_id,
            cible=montants_hubspot.cible(modele, regles),
            action=audit.ACTION_PHASAGE_MONTANTS,
            details={"analyse_id": ligne.id},
            principal=principal,
            request=request,
        )
    except (AppError, IntegrationError) as erreur:
        await run_in_threadpool(db.rollback)
        logger.warning(
            "montants du phasage non écrits dans HubSpot",
            extra={"etude_id": ligne.etude_id, "analyse_id": ligne.id, "erreur": repr(erreur)},
        )
        await run_in_threadpool(_coherence_sans_montants, db, ligne.etude_id, lecture, request)
        if isinstance(erreur, IntegrationError) and erreur.refus is not None:
            # Un refus rédigé (réglage à corriger) : « Écrire dans HubSpot » échouerait de même.
            return (
                "Le phasage est appliqué, mais ses montants n'ont pas été écrits. "
                f"{erreur.refus.message}"
            )
        return AVERTISSEMENT_MONTANTS
    if ecrite is None:
        return None
    try:
        await montants_hubspot.resynchroniser_apres(
            db,
            client,
            etude_id=ligne.etude_id,
            ecrite=ecrite,
            principal=principal,
            request=request,
        )
    except Exception as erreur:
        await run_in_threadpool(db.rollback)
        logger.warning(
            "montants du phasage écrits dans HubSpot, resynchronisation en échec",
            extra={"etude_id": ligne.etude_id, "analyse_id": ligne.id, "erreur": repr(erreur)},
        )
        return AVERTISSEMENT_MONTANTS_A_SYNCHRONISER
    return None


def _coherence_sans_montants(
    db: Session,
    etude_id: int,
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
    request: Any,
) -> None:
    """Rétablit les incohérences du JSON appliqué sur la transaction lue, et valide.

    Gardé : le phasage est déjà appliqué et validé, un échec ici ne doit pas le faire répondre
    en erreur. Il est journalisé, et les incohérences restent établies sur la transaction
    projetée jusqu'à la synchronisation suivante, qui les rétablit sur HubSpot."""
    try:
        etudes_json.synchroniser_coherence(
            db,
            etude=etudes.obtenir(db, etude_id),
            charge=etudes_json.obtenir(db, etude_id).payload,
            lecture=lecture,
            request=request,
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "incohérences non rétablies après l'échec de l'écriture des montants",
            extra={"etude_id": etude_id},
        )


def _ecrire_application(
    db: Session,
    *,
    analyse_id: int,
    lecture: tuple[Mapping[str, Any], Sequence[ContactAssocie]],
    lus: parametres.Lus,
    principal: Principal,
    request: Any,
) -> tuple[AnalysePhasage, Any]:
    """Contrôle une dernière fois, écrit, clôt et journalise — dans une seule transaction.

    Tout est dans la même transaction (NFR-06) : si l'écriture du JSON échoue, l'analyse n'est
    pas marquée appliquée, et réciproquement. Aucun demi-état ne survit.

    La ligne est relue verrouillée et doit être **encore** `prete` : `appliquer` l'a lue avant
    la resynchronisation et la lecture de HubSpot, et une seconde confirmation ou une reprise
    de zéro a pu passer entre-temps. Pas de double écriture, ni d'analyse abandonnée appliquée.

    Le payload écrit est ensuite confronté à la transaction comme une édition (MET-17) :
    l'application peut avoir lieu malgré un phasage incohérent ouvert (exception de MET-10),
    et c'est elle qui le corrige — l'incohérence est donc levée dans la même transaction.
    """
    ligne = _verrouiller(db, analyse_id)
    if ligne is None:  # pragma: no cover - supprimée entre-temps
        raise not_found(MESSAGE_SANS_ANALYSE)
    if ligne.etat != ETAT_ANALYSE_PRETE:
        raise conflict(MESSAGE_PAS_APPLICABLE, raison="analyse_non_prete", etat=ligne.etat)

    extraction = resultat_valide(ligne)
    if extraction is None or phasage_resultat.manques(extraction):
        _poser(ligne, etat=ETAT_ANALYSE_INCOMPLETE)
        db.commit()
        raise conflict(MESSAGE_PAS_APPLICABLE, raison="analyse_non_prete", etat=ligne.etat)

    # Le prix du JEH par défaut de l'aperçu confirmé, celui que garde le complément de la ligne
    # `prete` : un réglage changé depuis ne doit pas faire appliquer — et écrire dans HubSpot —
    # autre chose que ce qui a été montré. Le réglage courant ne sert qu'à défaut.
    conserve = complement_conserve(ligne)
    controle = controler(
        db,
        ligne,
        extraction,
        lecture,
        lus=lus,
        prix_jeh=None if conserve is None else conserve.prix_jeh,
    )
    ligne.complement = controle.complement.persiste()
    if controle.ecarts:
        _poser(ligne, etat=ETAT_ANALYSE_EN_ATTENTE, ecarts=controle.ecarts)
        db.commit()
        raise conflict(
            MESSAGE_PAS_APPLICABLE,
            raison="analyse_non_prete",
            etat=ligne.etat,
            ecarts=[ecart["ecart"] for ecart in controle.ecarts],
        )

    blocs = phasage_resultat.blocs_phasage(extraction, controle.complement)
    ligne.applique_le = datetime.now(UTC)
    # Le prix du JEH par défaut appliqué, et à quelles phases (PHA-04) : l'audit en garde trace.
    defaut = phasage_resultat.prix_par_defaut(extraction, controle.complement)
    ligne_json, modele = etudes_json.appliquer_phasage(
        db,
        etude_id=ligne.etude_id,
        blocs=blocs,
        phasage=_bloc_phasage(ligne),
        principal=principal,
        request=request,
        details={"prix_jeh_par_defaut": None if defaut is None else asdict(defaut)},
    )
    # Contre la transaction projetée, et le JSON tel que la resynchronisation qui suivra son
    # écriture le laissera — son bloc `transaction`, reflet de la projetée : les montants que
    # `_ecrire_montants` va écrire n'ouvrent pas d'incohérence.
    projetee = controle.transaction or lecture[0]
    etudes_json.synchroniser_coherence(
        db,
        etude=etudes.obtenir(db, ligne.etude_id),
        charge={
            **ligne_json.payload,
            "transaction": coherence_json.transaction_hubspot(projetee),
        },
        lecture=(projetee, lecture[1]),
        request=request,
    )
    _poser(ligne, etat=ETAT_ANALYSE_APPLIQUEE)
    db.commit()
    db.refresh(ligne)
    return ligne, modele


def _journaliser_action(
    db: Session,
    ligne: AnalysePhasage,
    *,
    principal: Principal,
    action: str,
    details: Mapping[str, Any],
    request: Any,
) -> None:
    """Entrée d'audit d'une action sur une analyse (PHA-07)."""
    audit.enregistrer_membre(
        db,
        principal,
        action=action,
        cible_type=audit.CIBLE_ANALYSE_PHASAGE,
        cible_id=str(ligne.id),
        details={"etude_id": ligne.etude_id, "etat": ligne.etat, **details},
        request=request,
    )
