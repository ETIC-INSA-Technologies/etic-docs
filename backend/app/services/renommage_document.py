"""Renommage d'un document depuis l'admin : son fichier Drive, son PDF exporté, sa référence.

Le nom d'un document est celui de son fichier sur le Drive, recopié dans `documents.nom_fichier`
à l'import ou à la génération. Un fichier renommé à la main sur le Drive ne change donc pas le
nom affiché par ETIC Docs : le renommage passe par l'admin, qui renomme le fichier **puis**
écrit le nom en base.

Ordre (NFR-06) : le fichier d'abord, lu puis renommé — une panne Drive répond `502` sans rien
écrire —, puis le PDF exporté (GEN-05), au mieux : un échec est journalisé et laisse au PDF son
ancien nom, que le prochain export remplace. La base n'écrit le nom que si le document désigne
encore le fichier renommé, sous le nom lu au départ (`UPDATE` conditionnel) : régénéré ou
renommé par ailleurs pendant l'appel Drive, il est refusé (`409 document_modifie`).

Le statut n'y change rien : un document signé se renomme aussi, son contenu restant intact.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.errors import AppError, champ_refuse, conflict
from app.integrations.base import IntegrationError
from app.integrations.drive import DriveClient, client_drive_partage
from app.models import Document
from app.services import audit, documents, nommage
from app.services.generation.export_pdf import nom_fichier_pdf, refus_document_absent_du_drive
from app.services.suppression_document import RAISON_DOCUMENT_MODIFIE

logger = logging.getLogger(__name__)


async def renommer(
    db: Session,
    *,
    document_id: int,
    nom: str,
    principal: Principal,
    request: Any,
) -> Document:
    """Renomme le document et son fichier Drive ; journalisé `document.renommage`.

    Refus : `404` document introuvable ; `422` sur `nom` s'il ne reste rien du nom saisi ;
    `409` (`details.raison`) si le fichier n'est plus dans le Drive partagé — supprimé, à la
    corbeille ou déplacé, constaté **avant** de le renommer (`document_absent_du_drive`) — ou
    si le document a été régénéré ou renommé pendant l'appel Drive (`document_modifie`) ; `502`
    si le Drive est indisponible. Un nom déjà porté par le document **et** par son fichier ne
    fait rien ; porté par le document seul, il est reporté sur le fichier renommé à la main.
    """
    document = await run_in_threadpool(documents.obtenir, db, document_id)
    nouveau = nommage.nom_fichier_renomme(nom, extension=documents.extension_conservee(document))
    if nouveau is None:
        raise champ_refuse("nom", "Saisissez un nom.", type_="nom_vide")

    ancien, drive_file_id = document.nom_fichier, document.drive_file_id
    pdf_drive_file_id = document.pdf_drive_file_id
    client = client_drive_partage()
    # Lu avant d'écrire, comme l'export PDF : un refus ne renomme rien, pas même à la corbeille.
    source = await client.fichier(drive_file_id)
    if source is None or source.corbeille or not source.parents:
        raise _refus_absent(document_id, drive_file_id)
    if nouveau == ancien and source.nom == nouveau:
        return document
    if await client.renommer(drive_file_id, nouveau) is None:
        raise _refus_absent(document_id, drive_file_id)
    pdf_renomme = pdf_drive_file_id is not None and await _renommer_pdf(
        client, pdf_drive_file_id, nouveau, document_id=document_id
    )
    return await run_in_threadpool(
        _ecrire,
        db,
        document,
        ancien=ancien,
        nouveau=nouveau,
        drive_file_id=drive_file_id,
        pdf_renomme=pdf_renomme,
        principal=principal,
        request=request,
    )


def _refus_absent(document_id: int, drive_file_id: str) -> AppError:
    return refus_document_absent_du_drive(
        document_id, drive_file_id, consigne="Restaurez-le, puis relancez le renommage."
    )


async def _renommer_pdf(
    client: DriveClient, pdf_drive_file_id: str, nom: str, *, document_id: int
) -> bool:
    """Renomme le PDF exporté comme le document (`nom_fichier_pdf`) ; `False` s'il n'a pas pu
    l'être, sans faire échouer le renommage du document."""
    try:
        pdf = await client.renommer(pdf_drive_file_id, nom_fichier_pdf(nom))
        return pdf is not None and not pdf.corbeille
    except IntegrationError as exc:
        logger.warning(
            "PDF exporté non renommé : il garde son ancien nom jusqu'au prochain export",
            extra={
                "document_id": document_id,
                "pdf_drive_file_id": pdf_drive_file_id,
                "code": exc.code,
            },
        )
        return False


def _ecrire(
    db: Session,
    document: Document,
    *,
    ancien: str,
    nouveau: str,
    drive_file_id: str,
    pdf_renomme: bool,
    principal: Principal,
    request: Any,
) -> Document:
    # Seulement sur l'état lu avant l'appel Drive : même fichier (pas de régénération), même nom
    # (pas d'autre renommage concurrent, dont le nom resterait sur le Drive et pas en base).
    resultat = db.execute(
        update(Document)
        .where(
            Document.id == document.id,
            Document.drive_file_id == drive_file_id,
            Document.nom_fichier == ancien,
        )
        .values(nom_fichier=nouveau)
        .execution_options(synchronize_session=False)
    )
    if resultat.rowcount != 1:  # type: ignore[attr-defined]
        raise conflict(
            "Ce document vient d'être régénéré ou renommé par ailleurs : rechargez, puis "
            "renommez-le si besoin.",
            raison=RAISON_DOCUMENT_MODIFIE,
            document_id=document.id,
        )
    db.refresh(document)
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_RENOMMAGE,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document.id),
        details={
            "etude_id": document.etude_id,
            "nom_avant": ancien,
            "nom_apres": nouveau,
            "drive_file_id": drive_file_id,
            "pdf_renomme": pdf_renomme,
        },
        request=request,
    )
    return document
