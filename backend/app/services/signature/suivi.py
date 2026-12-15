"""Retour de statut d'un envoi en signature (SIG-05 à SIG-07) : rappel, balayage, clôture.

**Un seul chemin, `appliquer_statut`**, pour le rappel du prestataire comme pour le balayage de
secours. Il **relit toujours le statut chez le prestataire** : un rappel n'est qu'un signal —
son adresse est secrète, mais rien ne l'authentifie davantage, et un rappel forgé ou rejoué ne
fait que provoquer une relecture (SIG-05).

- dossier encore ouvert : le suivi par signataire est mis à jour ;
- **signé** : le PDF signé et le certificat de preuve sont déposés sur le Drive à côté du
  document (`<nom> - signé.pdf`, `<nom> - certificat.pdf`), puis le document passe à `signe`
  avec la date réelle de la dernière signature (SIG-06) ;
- **refusé, expiré, annulé** : le document revient en `brouillon`, le motif est enregistré et
  journalisé (SIG-07).

Une issue validée, sauf l'annulation, est notifiée dans le canal Slack de l'étude, au mieux
(`notifications_slack.signaler`, INT-12) ; un envoi interrompu retrouvé l'est comme un envoi.

La clôture est une mise à jour **conditionnelle** du dossier (`statut = 'envoye'`) : le rappel et
le balayage peuvent la tenter ensemble, un seul l'applique ; l'autre ne fait rien, et met à la
corbeille les fichiers qu'il aurait déposés. Les transitions du document sont celles de la voie
de la signature (`statuts_document.appliquer`, `VOIE_SIGNATURE`).

**Le balayage** (`boucle_balayage`, lancé par `main.py::lifespan`) repasse sur les dossiers
ouverts toutes les `SIGNATURE_BALAYAGE_MINUTES` : il rattrape un rappel perdu, que le prestataire
abandonne après quelques tentatives. Le service tourne en un seul processus (Dockerfile) : une
seule boucle.

**Envoi interrompu** (`reprendre_envoi`) : un dossier ouvert resté sans identifiant externe
au-delà de `DELAI_REPRISE_ENVOI` (arrêt pendant l'envoi, prestataire injoignable, compensation en
échec) est recherché chez le prestataire par sa référence. Trouvé : il est rattaché, le document
passe à `envoye`, puis il est suivi comme les autres. Absent : il est clos `annule`
(`MOTIF_ENVOI_INTERROMPU`), le document reste au brouillon. Le balayage le fait, et
l'annulation d'un tel dossier aussi (`envoi.annuler`).

**Rôles du suivi** : seuls les `ROLES_SIGNATAIRE` sont persistés. Un signataire que le
prestataire rend sans rôle connu est journalisé et n'est pas persisté (`suivi_json`) : son rang
dans la réponse ne dit pas qui il est. L'ordre du suivi est ensuite celui de SIG-02 — le président
d'abord —, pas le rang de la réponse : un prestataire peut rendre ses destinataires dans un autre
ordre que celui de la création.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Final

from sqlalchemy import select, update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.asynchrone import ensemble
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.horloge import en_utc, maintenant
from app.integrations import signature as integration_signature
from app.integrations.base import IntegrationError
from app.integrations.drive import MIME_PDF, DriveClient, client_drive_partage
from app.integrations.signature.base import (
    ROLE_PRESIDENT,
    ROLES_SIGNATAIRE,
    FournisseurSignature,
    StatutSignataire,
    StatutSignature,
    SuiviSignataire,
)
from app.integrations.signature.base import (
    DossierSignature as EtatSignature,
)
from app.models import Document, DossierSignature, Etude
from app.models.dossier_signature import DELAI_REPRISE_ENVOI, STATUT_DOSSIER_OUVERT
from app.services import audit, notifications_slack, parametres, statuts_document
from app.services.generation.ecriture import mettre_a_la_corbeille

logger = logging.getLogger(__name__)

#: Chemin de l'adresse de rappel donnée au prestataire, jeton exclu (`api/v1/signature.py`).
CHEMIN_RETOUR: Final[str] = "/api/v1/signature/retour"

#: Motifs de fin, rédigés pour l'utilisateur (SIG-07).
MOTIF_EXPIRE: Final[str] = "La demande de signature a expiré avant d'être signée par tous."
MOTIF_ANNULE_PRESTATAIRE: Final[str] = "La demande a été annulée chez le prestataire de signature."
MOTIF_ANNULE_ETIC: Final[str] = "Envoi annulé depuis ETIC Docs."
MOTIF_ENVOI_INTERROMPU: Final[str] = (
    "Envoi interrompu : la demande n'est jamais parvenue au prestataire de signature. "
    "Renvoyez le document."
)
MOTIF_FOURNISSEUR_CHANGE: Final[str] = (
    "Envoi clos sans appel au prestataire : le prestataire de signature configuré a changé "
    "depuis l'envoi. La demande reste à vérifier chez l'ancien prestataire."
)


def empreinte(jeton: str) -> str:
    """SHA-256 (hex) du jeton de rappel : seule forme stockée (`DATABASE.md` §4.20)."""
    return hashlib.sha256(jeton.encode("utf-8")).hexdigest()


def url_retour(jeton: str) -> str:
    """Adresse de rappel d'un dossier : l'API est servie sous le domaine de l'admin
    (`EXPLOITATION.md` §1, routage `/api`)."""
    return f"{get_settings().ADMIN_BASE_URL}{CHEMIN_RETOUR}/{jeton}"


def suivi_json(signataires: Sequence[SuiviSignataire]) -> list[dict[str, Any]]:
    """Le suivi persisté : ordre, rôle, statut, date — **aucune coordonnée** (MET-18). Un
    signataire sans rôle connu n'y est pas écrit : jamais un rôle inventé ni déduit en base."""
    return [
        {
            "ordre": suivi.ordre,
            "role": suivi.role,
            "statut": suivi.statut.value,
            "horodatage": None
            if suivi.horodatage is None
            else en_utc(suivi.horodatage).isoformat(),
        }
        for suivi in sorted(signataires, key=lambda s: s.ordre)
        if suivi.role in ROLES_SIGNATAIRE
    ]


def normaliser(etat: EtatSignature) -> EtatSignature:
    """L'état, signataires dans l'ordre de SIG-02. Un rôle absent ou inconnu est journalisé et
    rangé en dernier : le signataire compte encore pour la date de signature et le motif d'un
    refus, mais n'est pas persisté (`suivi_json`). Son rang dans la réponse ne le rattache pas au
    rôle envoyé : le prestataire ne le garantit pas (`INTEGRATIONS.md` §7)."""
    for signataire in etat.signataires:
        if signataire.role not in ROLES_SIGNATAIRE:
            logger.warning(
                "signataire sans rôle connu : écarté du suivi",
                extra={"ordre": signataire.ordre, "fournisseur": etat.fournisseur},
            )
    # SIG-02 : le président signe d'abord, quel que soit le rang que le prestataire lui donne.
    ranges = sorted(
        etat.signataires,
        key=lambda s: (s.role != ROLE_PRESIDENT, s.role not in ROLES_SIGNATAIRE),
    )
    return replace(
        etat,
        signataires=tuple(
            replace(signataire, ordre=rang) for rang, signataire in enumerate(ranges, start=1)
        ),
    )


def motif_fin(etat: EtatSignature) -> str | None:
    """Motif d'un dossier clos sans signature, rédigé pour l'utilisateur ; `None` sinon."""
    if etat.statut is StatutSignature.REFUSE:
        refusant = next((s for s in etat.signataires if s.statut is StatutSignataire.REFUSE), None)
        if refusant is None or refusant.role is None:
            return "La demande de signature a été refusée par un signataire."
        role = libelles.libelle(libelles.ROLES_SIGNATAIRE, refusant.role)
        return f"La demande de signature a été refusée ({role})."
    if etat.statut is StatutSignature.EXPIRE:
        return MOTIF_EXPIRE
    if etat.statut is StatutSignature.ANNULE:
        return MOTIF_ANNULE_PRESTATAIRE
    return None


def horodatage_signature(etat: EtatSignature) -> datetime | None:
    """Instant de la **dernière** signature (SIG-06) : la plus tardive des signatures datées, à
    défaut la date du statut du dossier."""
    dates = [
        s.horodatage
        for s in etat.signataires
        if s.statut is StatutSignataire.SIGNE and s.horodatage is not None
    ]
    return max(dates, key=en_utc) if dates else etat.horodatage


def echeance(db: Session, etat: EtatSignature, *, depuis: datetime) -> datetime:
    """Échéance d'une demande envoyée ou relancée à l'instant `depuis` (INT-12) : celle que
    donne le prestataire, sinon `depuis` plus la validité réglée (`signature.validite_jours`)."""
    if etat.expire_le is not None:
        return en_utc(etat.expire_le)
    return en_utc(depuis) + timedelta(days=parametres.validite_signature_jours(db))


# --- Lecture -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DossierOuvert:
    """Ce qu'il faut d'un dossier ouvert pour relire son statut et déposer le signé."""

    id: int
    document_id: int
    etude_id: int
    fournisseur: str
    dossier_externe_id: str
    nom_fichier: str
    drive_file_id: str
    numero_etude: str
    type_contrat: str
    #: Le suivi enregistré (`suivi_json`) : un suivi relu identique n'est pas réécrit.
    suivi: list[dict[str, Any]]


def lire_dossier_ouvert(db: Session, dossier_id: int) -> DossierOuvert | None:
    """Le dossier s'il est ouvert et connu du prestataire ; `None` sinon — clos entre-temps, ou
    encore en cours de création (pas d'identifiant externe).

    Dossier, document et étude en **une** requête ; puis la transaction est rendue (`rollback`,
    rien n'a été écrit) : l'appelant enchaîne sur le prestataire et le Drive, de longues
    secondes pendant lesquelles elle ne doit pas rester ouverte."""
    ligne = db.execute(
        select(
            DossierSignature.id,
            DossierSignature.fournisseur,
            DossierSignature.dossier_externe_id,
            DossierSignature.suivi,
            Document.id.label("document_id"),
            Document.etude_id,
            Document.nom_fichier,
            Document.drive_file_id,
            Etude.numero,
            Etude.type_contrat,
        )
        .join(Document, Document.id == DossierSignature.document_id)
        .join(Etude, Etude.id == Document.etude_id)
        .where(
            DossierSignature.id == dossier_id,
            DossierSignature.statut == STATUT_DOSSIER_OUVERT,
            DossierSignature.dossier_externe_id.is_not(None),
        )
    ).first()
    db.rollback()
    if ligne is None or not ligne.dossier_externe_id:
        return None
    return DossierOuvert(
        id=ligne.id,
        document_id=ligne.document_id,
        etude_id=ligne.etude_id,
        fournisseur=ligne.fournisseur,
        dossier_externe_id=ligne.dossier_externe_id,
        nom_fichier=ligne.nom_fichier,
        drive_file_id=ligne.drive_file_id,
        numero_etude=ligne.numero,
        type_contrat=ligne.type_contrat,
        suivi=list(ligne.suivi or []),
    )


def _dossiers_a_balayer(db: Session, fournisseur: str) -> list[int]:
    return list(
        db.scalars(
            select(DossierSignature.id)
            .where(
                DossierSignature.statut == STATUT_DOSSIER_OUVERT,
                DossierSignature.fournisseur == fournisseur,
                DossierSignature.dossier_externe_id.is_not(None),
            )
            .order_by(DossierSignature.id)
        )
    )


def _dossier_par_empreinte(db: Session, valeur: str) -> int | None:
    return db.scalar(
        select(DossierSignature.id).where(DossierSignature.jeton_retour_empreinte == valeur)
    )


def jeton_connu(db: Session, jeton: str) -> bool:
    """Le jeton de rappel désigne-t-il un dossier ? Le limiteur de la route en dépend : seul un
    jeton connu compte au plafond global (`core/limitation_debit.py`)."""
    return _dossier_par_empreinte(db, empreinte(jeton)) is not None


# --- Le chemin unique ----------------------------------------------------------------------


async def appliquer_statut(
    db: Session,
    dossier_id: int,
    *,
    fournisseur: FournisseurSignature | None = None,
    drive: DriveClient | None = None,
) -> StatutSignature | None:
    """Relit le dossier chez le prestataire et en applique l'issue (voir l'en-tête du module).

    Rend le statut relu, ou `None` si le dossier n'était plus à suivre (clos, d'un autre
    fournisseur, ou clos par une autre requête pendant la relecture). Lève les erreurs du
    prestataire et du Drive (`IntegrationError`) : le dossier reste ouvert, et le balayage
    suivant recommencera.
    """
    ouvert = await run_in_threadpool(lire_dossier_ouvert, db, dossier_id)
    if ouvert is None:
        return None
    fournisseur = fournisseur or integration_signature.fournisseur_signature()
    if fournisseur.nom != ouvert.fournisseur:
        logger.warning(
            "dossier de signature d'un autre fournisseur : non suivi",
            extra={"dossier_id": dossier_id, "fournisseur": ouvert.fournisseur},
        )
        return None
    etat = normaliser(await fournisseur.statut(ouvert.dossier_externe_id))
    if not etat.statut.est_terminal:
        await run_in_threadpool(_mettre_a_jour_suivi, db, ouvert, etat)
        return etat.statut

    fichiers: dict[str, str] = {}
    client = drive or client_drive_partage()
    if etat.statut is StatutSignature.SIGNE:
        fichiers = await _deposer_signes(fournisseur, client, ouvert)
    try:
        clos = await run_in_threadpool(clore, db, dossier_id, etat, fichiers=fichiers)
    except BaseException:
        await run_in_threadpool(db.rollback)
        await _jeter(client, fichiers, ouvert.etude_id)
        raise
    if not clos:
        await _jeter(client, fichiers, ouvert.etude_id)
        return None
    notifications_slack.signaler(dossier_id, etat.statut)
    return etat.statut


def _mettre_a_jour_suivi(db: Session, ouvert: DossierOuvert, etat: EtatSignature) -> None:
    """Le suivi relu, s'il a changé depuis le dernier enregistré : pas d'écriture à vide."""
    nouveau = suivi_json(etat.signataires)
    if not nouveau or nouveau == ouvert.suivi:
        return
    db.execute(
        update(DossierSignature)
        .where(DossierSignature.id == ouvert.id, DossierSignature.statut == STATUT_DOSSIER_OUVERT)
        .values(suivi=nouveau)
        .execution_options(synchronize_session=False)
    )
    db.commit()


async def _deposer_signes(
    fournisseur: FournisseurSignature, drive: DriveClient, ouvert: DossierOuvert
) -> dict[str, str]:
    """Dépose le PDF signé et, si le prestataire le fournit, le certificat de preuve à côté du
    document (SIG-06). Le certificat est un complément : son échec est journalisé, il ne retient
    pas le document à `envoye`.

    Le dossier Drive et les deux téléchargements sont lus ensemble, puis les deux fichiers
    téléversés ensemble. Un échec du signé laisse le dossier ouvert (le balayage reprendra) ;
    un certificat déjà déposé part alors à la corbeille."""

    async def dossier_drive() -> str:
        fichier = await drive.fichier(ouvert.drive_file_id)
        if fichier is not None and fichier.parents:
            return fichier.parents[0]
        # Le document a quitté le Drive depuis son envoi : le signé va dans le dossier d'étude.
        return await drive.dossier_etude(ouvert.numero_etude, ouvert.type_contrat)

    async def signe() -> io.BytesIO:
        flux = io.BytesIO()
        await fournisseur.telecharger_signe(ouvert.dossier_externe_id, flux)
        flux.seek(0)
        return flux

    async def certificat() -> io.BytesIO | None:
        telecharger_certificat = getattr(fournisseur, "telecharger_certificat", None)
        if not callable(telecharger_certificat):
            return None
        try:
            flux = io.BytesIO()
            await telecharger_certificat(ouvert.dossier_externe_id, flux)
        except Exception as erreur:  # complément : aucun échec ne retient le signé
            _certificat_non_depose(ouvert, erreur)
            return None
        flux.seek(0)
        return flux

    async def deposer_certificat(dossier: str, flux: io.BytesIO | None) -> str | None:
        if flux is None:
            return None
        depose = await drive.televerser(
            dossier_id=dossier,
            nom=f"{ouvert.nom_fichier} - certificat.pdf",
            flux=flux,
            mime_type=MIME_PDF,
        )
        return depose.id

    dossier, flux_signe, flux_certificat = await ensemble(dossier_drive(), signe(), certificat())
    depot_signe, depot_certificat = await asyncio.gather(
        drive.televerser(
            dossier_id=dossier,
            nom=f"{ouvert.nom_fichier} - signé.pdf",
            flux=flux_signe,
            mime_type=MIME_PDF,
        ),
        deposer_certificat(dossier, flux_certificat),
        return_exceptions=True,
    )
    # Chaque issue, explicitement : une exception n'est jamais écrite en colonne.
    certificat_id: str | None = None
    if isinstance(depot_certificat, Exception):
        _certificat_non_depose(ouvert, depot_certificat)
    elif isinstance(depot_certificat, BaseException):
        raise depot_certificat  # annulation, arrêt : rien à tolérer
    else:
        certificat_id = depot_certificat
    if isinstance(depot_signe, BaseException):
        if certificat_id is not None:
            await _jeter(drive, {"certificat_drive_file_id": certificat_id}, ouvert.etude_id)
        raise depot_signe
    fichiers = {"pdf_signe_drive_file_id": depot_signe.id}
    if certificat_id is not None:
        fichiers["certificat_drive_file_id"] = certificat_id
    return fichiers


def _certificat_non_depose(ouvert: DossierOuvert, erreur: Exception) -> None:
    logger.warning(
        "certificat de signature non déposé",
        extra={
            "dossier_id": ouvert.id,
            "service": getattr(erreur, "service", None),
            "code": getattr(erreur, "code", type(erreur).__name__),
        },
    )


async def _jeter(drive: DriveClient, fichiers: Mapping[str, str], etude_id: int) -> None:
    for file_id in fichiers.values():
        await mettre_a_la_corbeille(
            drive, file_id=file_id, etude_id=etude_id, raison="signé déjà enregistré par ailleurs"
        )


def clore(
    db: Session,
    dossier_id: int,
    etat: EtatSignature,
    *,
    fichiers: Mapping[str, str] | None = None,
    motif: str | None = None,
    principal: Principal | None = None,
    request: Any = None,
) -> bool:
    """Clôt le dossier sur l'issue `etat`, fait suivre le document et journalise, puis valide.

    Rend `False` sans rien écrire si le dossier n'était plus ouvert (clos par une autre requête).
    `principal` : l'annulation d'un membre (`document.signature_annulation`) ; sans lui,
    l'issue constatée chez le prestataire est journalisée par l'acteur système.
    """
    statut = etat.statut
    motif = motif if motif is not None else motif_fin(etat)
    valeurs: dict[str, Any] = {
        "statut": statut.value,
        "termine_le": maintenant(),
        "motif_fin": motif,
        **(fichiers or {}),
    }
    if persiste := suivi_json(etat.signataires):
        valeurs["suivi"] = persiste
    resultat = db.execute(
        update(DossierSignature)
        .where(DossierSignature.id == dossier_id, DossierSignature.statut == STATUT_DOSSIER_OUVERT)
        .values(**valeurs)
        .execution_options(synchronize_session=False)
    )
    if resultat.rowcount != 1:  # type: ignore[attr-defined]
        db.rollback()
        return False

    dossier = db.get(DossierSignature, dossier_id)
    assert dossier is not None  # la mise à jour vient de le trouver
    db.refresh(dossier)
    document = dossier.document
    db.refresh(document)
    depuis = document.statut
    vers = (
        statuts_document.STATUT_SIGNE
        if statut is StatutSignature.SIGNE
        else statuts_document.STATUT_BROUILLON
    )
    voie = statuts_document.VOIE_SIGNATURE
    if depuis == vers:
        pass  # envoi interrompu ou clos sans appel : le document n'avait pas quitté le brouillon
    elif statuts_document.transition_autorisee(depuis=depuis, vers=vers, voie=voie):
        statuts_document.appliquer(
            db,
            document_id=document.id,
            depuis=depuis,
            vers=vers,
            voie=voie,
            horodatage=horodatage_signature(etat),
        )
        db.refresh(document)
    else:
        logger.warning(
            "issue de signature sans transition du document",
            extra={"dossier_id": dossier_id, "statut_document": depuis, "statut": statut.value},
        )

    details = {
        "etude_id": document.etude_id,
        "dossier_id": dossier_id,
        "fournisseur": dossier.fournisseur,
        "statut": statut.value,
        "statut_document": document.statut,
        "signe_le": document.signe_le,
        "motif_fin": motif,
        **(fichiers or {}),
    }
    if principal is not None:
        audit.enregistrer_membre(
            db,
            principal,
            action=audit.ACTION_DOCUMENT_SIGNATURE_ANNULATION,
            cible_type=audit.CIBLE_DOCUMENT,
            cible_id=str(document.id),
            details=details,
            request=request,
        )
    else:
        audit.enregistrer_systeme(
            db,
            action=(
                audit.ACTION_DOCUMENT_SIGNATURE_SIGNE
                if statut is StatutSignature.SIGNE
                else audit.ACTION_DOCUMENT_SIGNATURE_ECHEC
            ),
            cible_type=audit.CIBLE_DOCUMENT,
            cible_id=str(document.id),
            details=details,
        )
    db.commit()
    logger.info(
        "dossier de signature clos",
        extra={"dossier_id": dossier_id, "document_id": document.id, "statut": statut.value},
    )
    return True


def clore_sans_appel(
    db: Session,
    dossier_id: int,
    *,
    fournisseur: str,
    motif: str,
    principal: Principal | None = None,
    request: Any = None,
) -> bool:
    """Clôt le dossier `annule` sur un constat d'ETIC Docs, sans état relu chez le prestataire
    (envoi interrompu, prestataire changé) : document au brouillon, motif, audit."""
    etat = EtatSignature(fournisseur=fournisseur, dossier_id="", statut=StatutSignature.ANNULE)
    return clore(db, dossier_id, etat, motif=motif, principal=principal, request=request)


# --- Envoi interrompu ----------------------------------------------------------------------


def rattacher(db: Session, dossier_id: int, etat: EtatSignature) -> bool:
    """Rattache au dossier interrompu la demande retrouvée chez le prestataire : identifiant
    externe et suivi, document `brouillon → envoye`, audit système, `commit`. `False` si le
    dossier n'est plus ouvert sans identifiant (rattaché ou clos par ailleurs)."""
    resultat = db.execute(
        update(DossierSignature)
        .where(
            DossierSignature.id == dossier_id,
            DossierSignature.statut == STATUT_DOSSIER_OUVERT,
            DossierSignature.dossier_externe_id.is_(None),
        )
        .values(dossier_externe_id=etat.dossier_id, suivi=suivi_json(etat.signataires))
        .execution_options(synchronize_session=False)
    )
    if resultat.rowcount != 1:  # type: ignore[attr-defined]
        db.rollback()
        return False
    dossier = db.get(DossierSignature, dossier_id)
    assert dossier is not None  # la mise à jour vient de le trouver
    db.refresh(dossier)
    # La demande est partie à l'envoi du dossier, pas à l'instant où on la retrouve.
    dossier.expire_le = echeance(db, etat, depuis=dossier.envoye_le)
    document = dossier.document
    passe = statuts_document.appliquer(
        db,
        document_id=document.id,
        depuis=statuts_document.STATUT_BROUILLON,
        vers=statuts_document.STATUT_ENVOYE,
        voie=statuts_document.VOIE_SIGNATURE,
    )
    if not passe:
        logger.warning("envoi repris sans transition du document", extra={"dossier_id": dossier_id})
    db.refresh(document)
    audit.enregistrer_systeme(
        db,
        action=audit.ACTION_DOCUMENT_SIGNATURE_ENVOI,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document.id),
        details={
            "etude_id": document.etude_id,
            "dossier_id": dossier_id,
            "fournisseur": etat.fournisseur,
            "dossier_externe_id": etat.dossier_id,
            "repris": True,
            "statut_document": document.statut,
        },
    )
    db.commit()
    logger.info(
        "envoi en signature interrompu : demande retrouvée", extra={"dossier_id": dossier_id}
    )
    return True


async def reprendre_envoi(
    db: Session,
    dossier_id: int,
    *,
    fournisseur: FournisseurSignature,
    principal: Principal | None = None,
    request: Any = None,
    signaler_envoi: bool = True,
) -> EtatSignature | None:
    """Lève le doute sur un envoi interrompu (voir l'en-tête du module) : la demande retrouvée
    par la référence du dossier est rattachée et rendue — et l'envoi notifié (INT-12), sauf
    `signaler_envoi=False` (l'annulation qui suit aussitôt) ; absente, le dossier est clos
    (`MOTIF_ENVOI_INTERROMPU`, audit de `principal` ou du système) et `None` est rendu.

    Une recherche en échec lève (`IntegrationError`) : le dossier reste ouvert, sans identifiant,
    jusqu'au balayage suivant."""
    trouve = await fournisseur.retrouver(str(dossier_id))
    if trouve is None:
        await run_in_threadpool(
            lambda: clore_sans_appel(
                db,
                dossier_id,
                fournisseur=fournisseur.nom,
                motif=MOTIF_ENVOI_INTERROMPU,
                principal=principal,
                request=request,
            )
        )
        return None
    trouve = normaliser(trouve)
    if await run_in_threadpool(rattacher, db, dossier_id, trouve) and signaler_envoi:
        notifications_slack.signaler(dossier_id, StatutSignature.ENVOYE)
    return trouve


def marquer_rappels_expiration(db: Session, fournisseur: str) -> list[int]:
    """Dossiers ouverts dont l'échéance tombe dans les `signature.rappel_expiration_jours` à
    venir et qui n'ont pas eu leur rappel : chacun est marqué (`rappel_expiration_le`) **avant**
    d'être rendu, par une mise à jour conditionnelle — un seul rappel par échéance, même si deux
    balayages se croisent ; un rappel qui ne part pas est perdu, comme toute notification
    (§15.50). Sans app Slack, rien n'est marqué : le rappel partira quand elle sera configurée."""
    if not get_settings().slack_disponible:
        return []
    # Un rappel plus long que la validité tomberait dès l'envoi : il reste en deçà.
    jours = min(parametres.rappel_expiration_jours(db), parametres.validite_signature_jours(db) - 1)
    if jours < 1:
        return []
    instant = maintenant()
    limite = instant + timedelta(days=jours)
    candidats = list(
        db.scalars(
            select(DossierSignature.id).where(
                DossierSignature.statut == STATUT_DOSSIER_OUVERT,
                DossierSignature.fournisseur == fournisseur,
                DossierSignature.dossier_externe_id.is_not(None),
                DossierSignature.rappel_expiration_le.is_(None),
                DossierSignature.expire_le > instant,
                DossierSignature.expire_le <= limite,
            )
        )
    )
    marques: list[int] = []
    for dossier_id in candidats:
        resultat = db.execute(
            update(DossierSignature)
            .where(
                DossierSignature.id == dossier_id,
                DossierSignature.statut == STATUT_DOSSIER_OUVERT,
                DossierSignature.rappel_expiration_le.is_(None),
            )
            .values(rappel_expiration_le=instant)
            .execution_options(synchronize_session=False)
        )
        if resultat.rowcount == 1:  # type: ignore[attr-defined]
            marques.append(dossier_id)
    db.commit()
    return marques


def contexte_echec(exc: BaseException) -> dict[str, Any]:
    """Ce que le service a répondu (statut, code, motif), pour le journal : c'est ce qui dit
    pourquoi un dossier reste au balayage. Vide si l'échec ne vient pas d'un service."""
    return exc.contexte_journal if isinstance(exc, IntegrationError) else {}


def _envois_interrompus(db: Session, fournisseur: str) -> list[int]:
    return list(
        db.scalars(
            select(DossierSignature.id)
            .where(
                DossierSignature.statut == STATUT_DOSSIER_OUVERT,
                DossierSignature.fournisseur == fournisseur,
                DossierSignature.dossier_externe_id.is_(None),
                DossierSignature.envoye_le <= maintenant() - DELAI_REPRISE_ENVOI,
            )
            .order_by(DossierSignature.id)
        )
    )


# --- Rappel et balayage --------------------------------------------------------------------


async def traiter_rappel(jeton: str) -> None:
    """Rappel du prestataire (`GET /api/v1/signature/retour/{jeton}`), en tâche de fond : le
    dossier est retrouvé par l'empreinte du jeton, puis relu. Jamais levant — un jeton inconnu
    est ignoré, une panne laisse le dossier au balayage."""
    with SessionLocal() as db:
        dossier_id = await run_in_threadpool(_dossier_par_empreinte, db, empreinte(jeton))
        if dossier_id is None:
            logger.warning("rappel de signature ignoré : jeton inconnu")
            return
        try:
            await appliquer_statut(db, dossier_id)
        except integration_signature.SignatureDesactiveeError:
            logger.warning("rappel de signature ignoré : signature désactivée")
        except Exception:
            await run_in_threadpool(db.rollback)
            logger.exception(
                "rappel de signature non appliqué : le balayage reprendra",
                extra={"dossier_id": dossier_id},
            )


async def balayer(
    *, fournisseur: FournisseurSignature | None = None, drive: DriveClient | None = None
) -> int:
    """Reprend chaque envoi interrompu, puis relit chaque dossier ouvert du fournisseur câblé
    (SIG-05) ; rend le nombre de dossiers traités. L'échec d'un dossier n'arrête pas les
    suivants."""
    fournisseur = fournisseur or integration_signature.fournisseur_signature()
    with SessionLocal() as db:
        interrompus = await run_in_threadpool(_envois_interrompus, db, fournisseur.nom)
        for dossier_id in interrompus:
            try:
                await reprendre_envoi(db, dossier_id, fournisseur=fournisseur)
            except Exception as exc:
                await run_in_threadpool(db.rollback)
                logger.exception(
                    "balayage : envoi interrompu non repris",
                    extra={**contexte_echec(exc), "dossier_id": dossier_id},
                )
                _echec_du_balayage(dossier_id, exc)
            else:
                _echecs_consecutifs.pop(dossier_id, None)
        # Les dossiers rattachés à l'instant sont relus avec les autres.
        ids = await run_in_threadpool(_dossiers_a_balayer, db, fournisseur.nom)
        for dossier_id in ids:
            try:
                await appliquer_statut(db, dossier_id, fournisseur=fournisseur, drive=drive)
            except Exception as exc:
                await run_in_threadpool(db.rollback)
                logger.exception(
                    "balayage : dossier de signature non relu",
                    extra={**contexte_echec(exc), "dossier_id": dossier_id},
                )
                _echec_du_balayage(dossier_id, exc)
            else:
                _echecs_consecutifs.pop(dossier_id, None)
        # Puis le rappel des demandes encore ouvertes dont l'échéance approche (INT-12) ; son
        # échec n'efface pas le travail fait sur les dossiers.
        try:
            rappels = await run_in_threadpool(marquer_rappels_expiration, db, fournisseur.nom)
        except Exception:
            await run_in_threadpool(db.rollback)
            logger.exception("balayage : rappels d'expiration non marqués")
            rappels = []
        for dossier_id in rappels:
            notifications_slack.signaler_expiration_proche(dossier_id)
    # Un dossier qui n'est plus balayé (clos) n'a plus de compte d'échecs.
    for oublie in _echecs_consecutifs.keys() - set(interrompus) - set(ids):
        del _echecs_consecutifs[oublie]
    traites = len(set(interrompus) | set(ids))
    if traites:
        logger.info("balayage des dossiers de signature", extra={"dossiers": traites})
    return traites


#: Échecs consécutifs d'un dossier au balayage avant son alerte (INT-13) : une panne passagère
#: du prestataire ou du Drive se résout au passage suivant, sans rien à corriger.
ECHECS_AVANT_ALERTE: Final[int] = 3

#: Échecs consécutifs par dossier, en mémoire du processus ; un passage réussi efface le compte.
_echecs_consecutifs: dict[int, int] = {}


def _echec_du_balayage(dossier_id: int, erreur: BaseException) -> None:
    echecs = _echecs_consecutifs.get(dossier_id, 0) + 1
    _echecs_consecutifs[dossier_id] = echecs
    if echecs >= ECHECS_AVANT_ALERTE:
        notifications_slack.alerter_dossier_bloque(dossier_id, erreur)


async def boucle_balayage(periode_secondes: float) -> None:
    """Balaye toutes les `periode_secondes`, jusqu'à l'annulation de la tâche (arrêt)."""
    while True:
        await asyncio.sleep(periode_secondes)
        try:
            await balayer()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("balayage des dossiers de signature en échec")


def demarrer_balayage() -> asyncio.Task[None] | None:
    """Lance la boucle de balayage, ou rien : signature désactivée, ou période nulle (tests)."""
    settings = get_settings()
    if not settings.signature_disponible or settings.SIGNATURE_BALAYAGE_MINUTES <= 0:
        return None
    return asyncio.create_task(
        boucle_balayage(settings.SIGNATURE_BALAYAGE_MINUTES * 60.0), name="balayage-signature"
    )
