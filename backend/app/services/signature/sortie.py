"""Bloc `signature` d'un document servi à l'admin et à la carte (SIG-09).

Lu en base seule, sans appel au prestataire : le suivi affiché est celui que le rappel ou le
balayage a enregistré (`suivi.appliquer_statut`). Une page de documents lit ses dossiers en une
requête (`derniers_dossiers`).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.constants import ORIGINE_DOCUMENT_GENERE
from app.core.natures import nature_signable
from app.integrations.drive import lien_fichier
from app.integrations.signature.base import ROLE_PRESIDENT
from app.models import Document, DossierSignature
from app.models.dossier_signature import STATUT_DOSSIER_OUVERT
from app.schemas.signature import (
    ActionSignature,
    ApercuSignatureOut,
    SignatairePrevuOut,
    SignatureDocumentOut,
    SuiviSignataireOut,
)
from app.services.statuts_document import STATUT_BROUILLON

logger = logging.getLogger(__name__)

ACTION_ENVOYER: ActionSignature = "envoyer"
ACTION_ANNULER: ActionSignature = "annuler"
ACTION_RELANCER: ActionSignature = "relancer"


def derniers_dossiers(db: Session, document_ids: Iterable[int]) -> dict[int, DossierSignature]:
    """Le dernier dossier de signature de chacun de ces documents, en **une** requête ; un
    document jamais envoyé est absent. « Dernier » : le plus grand identifiant, l'ordre des
    envois."""
    ids = set(document_ids)
    if not ids:
        return {}
    derniers = (
        select(func.max(DossierSignature.id))
        .where(DossierSignature.document_id.in_(ids))
        .group_by(DossierSignature.document_id)
        .scalar_subquery()
    )
    return {
        dossier.document_id: dossier
        for dossier in db.scalars(select(DossierSignature).where(DossierSignature.id.in_(derniers)))
    }


def envoyable(document: Document) -> bool:
    """Le document peut-il partir en signature, statut mis à part : nature signable (SIG-01),
    document généré par ETIC Docs — seul un document généré s'exporte en PDF (GEN-05)."""
    return document.origine == ORIGINE_DOCUMENT_GENERE and nature_signable(
        document.type_document.nature
    )


def signature_out(
    document: Document, dossier: DossierSignature | None
) -> SignatureDocumentOut | None:
    """Le bloc `signature` d'un document ; `None` s'il ne s'envoie pas en signature et n'a jamais
    été envoyé. Les actions ne dépendent que de l'état — statut, dossier ouvert, prestataire
    configuré —, dans cet ordre : `envoyer` ; `relancer`, `annuler`. Les droits sont ceux de
    l'écran (`eticdocs.write` sur la carte, `manage` pour l'admin), que les routes exigent."""
    signable = envoyable(document)
    if dossier is None and not signable:
        return None
    actions: list[ActionSignature] = []
    if get_settings().signature_disponible:
        if en_signature(dossier):
            if dossier is not None and dossier.dossier_externe_id:
                actions = [ACTION_RELANCER, ACTION_ANNULER]
            elif dossier is not None and dossier.envoi_interrompu:
                # Envoi interrompu : l'annulation lève le doute (`envoi.annuler`).
                actions = [ACTION_ANNULER]
        elif signable and document.statut == STATUT_BROUILLON:
            actions = [ACTION_ENVOYER]
    if dossier is None:
        return SignatureDocumentOut(actions=actions)
    return SignatureDocumentOut(
        statut=dossier.statut,  # type: ignore[arg-type]
        signataires=_suivi_out(dossier),
        motif_fin=dossier.motif_fin,
        lien_pdf_signe=(
            lien_fichier(dossier.pdf_signe_drive_file_id)
            if dossier.pdf_signe_drive_file_id
            else None
        ),
        actions=actions,
    )


def en_signature(dossier: DossierSignature | None) -> bool:
    """Vrai si ce dossier est ouvert : la voie manuelle du statut est fermée (SIG-10)."""
    return dossier is not None and dossier.statut == STATUT_DOSSIER_OUVERT


def apercu_signature_out(document_id: int, prevus: Iterable[Any]) -> ApercuSignatureOut:
    """L'aperçu d'un envoi (`envoi.apercu`) : les `SignatairePrevu`, dans l'ordre."""
    signataires = [
        SignatairePrevuOut(
            ordre=prevu.ordre,
            role=prevu.role,
            nom=prevu.nom_complet,
            email=prevu.email,
            refus=prevu.refus,
        )
        for prevu in prevus
    ]
    return ApercuSignatureOut(
        document_id=document_id,
        signataires=signataires,
        envoyable=all(signataire.refus is None for signataire in signataires),
    )


def _suivi_out(dossier: DossierSignature) -> list[SuiviSignataireOut]:
    """Le suivi enregistré, entrée par entrée : une entrée hors contrat (rôle ou statut inconnu)
    est écartée et journalisée — elle ne fait jamais tomber la liste des documents. Le président
    vient d'abord (SIG-02) : un dossier clos avant que `suivi.normaliser` ne rétablisse l'ordre
    garde en base le rang que le prestataire lui avait donné."""
    sortie: list[SuiviSignataireOut] = []
    for entree in dossier.suivi or []:
        try:
            sortie.append(SuiviSignataireOut.model_validate(entree))
        except ValidationError:
            logger.warning(
                "entrée de suivi de signature invalide : ignorée", extra={"dossier_id": dossier.id}
            )
    sortie.sort(key=lambda signataire: (signataire.role != ROLE_PRESIDENT, signataire.ordre))
    return [
        signataire.model_copy(update={"ordre": rang})
        for rang, signataire in enumerate(sortie, start=1)
    ]
