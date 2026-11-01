"""Suppression d'un document non signé (cahier DATA-04, §9.2 ; décision §15.38).

Ce qui disparaît : la **référence** du document — et ses dossiers de signature passés, en cascade
— ; son fichier et son PDF partent à la **corbeille** du Drive, récupérables 30 jours (une
corbeille et non une suppression définitive, pour la raison de GEN-06). Ce qui reste : le journal
d'audit, qui consigne la suppression, et le JSON d'étude, que le document n'écrit pas ; le
signalement d'un livrable orphelin (MET-20) se lève avec le document qui le portait.

Les refus, tous **avant** le Drive (`documents.refus_suppression`) :

- un document **signé** ne se supprime pas (`409`) : son statut est la preuve de l'état
  contractuel (INT-06) ; il se corrige par un avenant. C'est aussi ce qui protège les avenants :
  seul un document signé en reçoit (`avenants.verifier_parent`), et `document_parent_id` reste
  valide ;
- un document **en cours de signature électronique** non plus (`409 signature_en_cours`) :
  l'envoi s'annule d'abord, et le document redevient un brouillon ;
- un document dont un **numéro est en jeu** (`documents.numero_en_jeu` : avenant ou RM envoyé,
  avenant qui n'est pas le dernier de son type) : la carte ne le supprime pas
  (`409 numero_en_circulation`), l'admin seulement après confirmation
  (`422 confirmation_requise`, §15.38).

Ordre (NFR-06), celui de la suppression d'une étude : refus, puis corbeille Drive (le PDF, puis
le fichier), puis base. Une panne Drive répond `502` sans rien supprimer en base. La base ne
supprime que le document vérifié (`DELETE` conditionnel) : signé, envoyé en signature,
régénéré ou réexporté pendant l'appel Drive, il reste — `409 document_modifie` —, et ce qui a
été jeté reste récupérable 30 jours.
"""

from __future__ import annotations

import logging
from typing import Any, Final, NamedTuple

import sqlalchemy as sa
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.errors import conflict
from app.integrations.drive import DriveClient, client_drive_partage
from app.models import Document, DossierSignature
from app.models.dossier_signature import STATUT_DOSSIER_OUVERT
from app.services import audit, documents, etudes_json

logger = logging.getLogger(__name__)

#: Le document a changé entre la vérification et la suppression : rien n'est supprimé.
RAISON_DOCUMENT_MODIFIE: Final[str] = "document_modifie"


async def supprimer(
    db: Session,
    *,
    document_id: int,
    principal: Principal,
    request: Any,
    admin: bool = False,
    confirmation: bool = False,
    drive: DriveClient | None = None,
) -> None:
    """Supprime le document non signé, met son fichier et son PDF à la corbeille, journalise.

    `admin` : la demande vient de l'admin, où un document dont un numéro est en jeu se supprime
    après `confirmation` (`documents.numero_en_jeu`) ; la carte ne le supprime jamais."""
    document, numero = await run_in_threadpool(
        _verifier, db, document_id, admin=admin, confirmation=confirmation
    )
    client = drive or client_drive_partage()
    lu = _Lu(document.statut, document.drive_file_id, document.pdf_drive_file_id)
    # Le PDF d'abord, puis le fichier : une panne au premier geste ne touche rien, au second ne
    # laisse à la corbeille qu'un PDF, que le document reproduit à la demande (GEN-05).
    absents = 0
    jetes: list[str] = []
    try:
        for file_id in (lu.pdf_drive_file_id, lu.drive_file_id):
            if file_id is None:
                continue
            if await client.supprimer(file_id):
                jetes.append(file_id)
            else:
                absents += 1
    except Exception:
        # Le journal d'audit ne retient qu'une suppression qui a eu lieu : ce qui est déjà jeté
        # d'une suppression qui échoue se retrouve ici (NFR-08), récupérable 30 jours.
        if jetes:
            _signaler_corbeille_sans_suppression(document_id, jetes, "panne Drive")
        raise
    try:
        await run_in_threadpool(
            _supprimer,
            db,
            document_id,
            lu=lu,
            numero_en_jeu=numero is not None,
            fichiers_absents=absents,
            principal=principal,
            request=request,
        )
    except Exception:
        if jetes:
            _signaler_corbeille_sans_suppression(document_id, jetes, "suppression refusée")
        raise


def _signaler_corbeille_sans_suppression(document_id: int, jetes: list[str], cause: str) -> None:
    logger.warning(
        "fichiers mis à la corbeille d'un document resté référencé : à restaurer si besoin",
        extra={"document_id": document_id, "drive_file_ids": jetes, "cause": cause},
    )


class _Lu(NamedTuple):
    """L'état du document vérifié avant la corbeille : la suppression n'a lieu que sur lui."""

    statut: str
    drive_file_id: str
    pdf_drive_file_id: str | None


def _verifier(
    db: Session, document_id: int, *, admin: bool, confirmation: bool
) -> tuple[Document, str | None]:
    """Les refus (`documents.refus_suppression`, la règle qui sert aussi `supprimable`), puis la
    confirmation qu'un numéro en jeu demande à l'admin ; rend le document et ce numéro."""
    document = documents.obtenir(db, document_id)
    db.refresh(document)
    en_signature = documents.document_en_signature(db, Document.id == document_id) is not None
    envoye_en_signature = bool(
        db.scalar(sa.select(sa.exists().where(DossierSignature.document_id == document_id)))
    )
    numero = documents.numero_en_jeu(document, envoye_en_signature=envoye_en_signature)
    refus = documents.refus_suppression(
        document, en_signature=en_signature, numero=numero, admin=admin
    )
    if refus is not None:
        raise refus
    if numero is not None and not confirmation:
        raise documents.confirmation_manquante(document, numero)
    return document, numero


def _supprimer(
    db: Session,
    document_id: int,
    *,
    lu: _Lu,
    numero_en_jeu: bool,
    fichiers_absents: int,
    principal: Principal,
    request: Any,
) -> None:
    # Pas de second `_verifier` : ses refus, après la corbeille, diraient « confirmez » ou
    # « passez par l'admin » pour des fichiers déjà jetés. Le `DELETE` conditionnel tient lieu
    # de contrôle — un document qui a changé depuis est refusé comme tel.
    document = documents.obtenir(db, document_id)
    db.refresh(document)
    etude = document.etude
    livrable_id = document.livrable_id
    # `DELETE` conditionnel, comme le changement de statut : seulement si le document est encore
    # celui dont les fichiers sont partis à la corbeille, et qu'aucun envoi ne s'est ouvert
    # depuis `_verifier`. Sinon (signé, envoyé en signature, régénéré ou réexporté pendant
    # l'appel Drive), rien n'est supprimé : les fichiers jetés étaient déjà remplacés, ou
    # restent récupérables 30 jours. Les dossiers de signature clos suivent (`ON DELETE CASCADE`).
    supprime = db.execute(
        sa.delete(Document).where(
            Document.id == document_id,
            Document.statut == lu.statut,
            Document.drive_file_id == lu.drive_file_id,
            Document.pdf_drive_file_id.is_(None)
            if lu.pdf_drive_file_id is None
            else Document.pdf_drive_file_id == lu.pdf_drive_file_id,
            ~sa.exists().where(
                DossierSignature.document_id == Document.id,
                DossierSignature.statut == STATUT_DOSSIER_OUVERT,
            ),
        )
    )
    if supprime.rowcount != 1:  # type: ignore[attr-defined]
        db.rollback()
        raise conflict(
            "Ce document vient d'être modifié par ailleurs : rechargez, puis relancez la "
            "suppression si elle est toujours possible.",
            raison=RAISON_DOCUMENT_MODIFIE,
            document_id=document_id,
        )
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_SUPPRESSION,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document.id),
        details={
            "etude_id": etude.id,
            "etude_numero": etude.numero,
            "type": document.type_document.code,
            "nom_fichier": document.nom_fichier,
            "statut": document.statut,
            "origine": document.origine,
            "drive_file_id": document.drive_file_id,
            "pdf_drive_file_id": document.pdf_drive_file_id,
            # Fichiers que le Drive n'avait déjà plus : rien à mettre à la corbeille.
            "fichiers_absents": fichiers_absents,
            # Un numéro en jeu, supprimé depuis l'admin sur confirmation (§15.38).
            "numero_en_jeu": numero_en_jeu,
        },
        request=request,
    )
    # Ligne supprimée : rien ne doit plus la recharger.
    db.expunge(document)
    if livrable_id is not None:
        etudes_json.synchroniser_livrables(db, etude=etude, request=request)
    db.commit()
