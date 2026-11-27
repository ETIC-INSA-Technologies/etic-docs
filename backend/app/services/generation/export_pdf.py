"""Export PDF d'un document généré (GEN-05)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import update
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import ORIGINE_DOCUMENT_GENERE
from app.core.db import conflit_si_doublon
from app.core.errors import AppError, conflict
from app.integrations.docs_slides import DocsSlidesClient, client_docs_slides_partage
from app.integrations.drive import DriveClient, FichierDrive, client_drive_partage
from app.models import Document
from app.services import audit, documents
from app.services.generation.ecriture import mettre_a_la_corbeille
from app.services.resolution_balises import MOTIF_BALISE

#: `details.raison` d'un export PDF refusé sur un document qu'ETIC Docs n'a pas produit (GEN-05).
RAISON_EXPORT_IMPOSSIBLE: Final[str] = "export_impossible"

#: `details.raison` d'un export PDF dont le document a disparu du Drive partagé (NFR-06).
RAISON_DOCUMENT_ABSENT_DU_DRIVE: Final[str] = "document_absent_du_drive"

#: `details.raison` d'un export PDF dont le document a changé pendant l'export (GEN-05) : son
#: fichier régénéré, ou un autre PDF rattaché par un export concurrent. Le PDF produit part à la
#: corbeille ; relancer l'export suffit.
RAISON_PDF_CONCURRENT: Final[str] = "pdf_concurrent"

#: `details.raison` d'un export PDF refusé parce que le document porte encore des balises en
#: clair — une génération forcée qu'on n'a pas complétée (GEN-21). L'envoi en signature, qui
#: exporte d'abord, est refusé de même.
RAISON_BALISES_NON_REMPLACEES: Final[str] = "balises_non_remplacees"


def balises_restantes(texte: str) -> list[str]:
    """Balises restées en clair dans le texte d'un document, les directives (`{{#signature …}}`,
    `{{/if}}`) exceptées. Une valeur imprimée qui contient `{{` n'en est pas une : la génération
    a neutralisé ses accolades."""
    return sorted(
        {
            trouve.group(0)
            for trouve in MOTIF_BALISE.finditer(texte)
            if not trouve.group(1).startswith(("#", "/"))
        }
    )


def refus_document_absent_du_drive(
    document_id: int, drive_file_id: str, *, consigne: str
) -> AppError:
    """`409 document_absent_du_drive` : la référence en base ne désigne plus rien sur le Drive
    partagé, ce qui se corrige sur le Drive, pas en réessayant ; `consigne` dit quoi faire."""
    return conflict(
        "Le fichier de ce document n'est plus dans le Drive partagé : il a été supprimé, mis à "
        f"la corbeille ou déplacé. {consigne}",
        raison=RAISON_DOCUMENT_ABSENT_DU_DRIVE,
        document_id=document_id,
        drive_file_id=drive_file_id,
    )


@dataclass(frozen=True, slots=True)
class PdfExporte:
    """Un export réussi : le document, son PDF rattaché, et les octets de ce PDF."""

    document: Document
    contenu: bytes


def nom_fichier_pdf(nom_fichier: str) -> str:
    """Nom du PDF exporté : celui du document, suivi de `.pdf` (GEN-05).

    Le PDF se pose **à côté** du document, dans le même dossier : deux fichiers de même nom
    seraient indiscernables dans le Drive, et Drive les tolère tous les deux.
    """
    return f"{nom_fichier}.pdf"


async def exporter_pdf(
    db: Session,
    *,
    document_id: int,
    principal: Principal,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> PdfExporte:
    """Exporte un document généré en PDF, **à côté de lui**, et le rattache à lui (GEN-05) ; rend
    le document et les octets du PDF (l'envoi en signature y cherche ses emplacements).

    « À la demande » : rien n'est exporté à la génération, et un document peut être exporté
    plusieurs fois — après une correction manuelle du Google Docs, par exemple.

    **Un second export ne laisse pas deux PDF.** Drive tolère les homonymes : sans cette
    précaution, le dossier de l'étude accumulerait des `… .pdf` indiscernables, dont un seul
    serait référencé. Le nouveau est produit, la colonne le désigne, le `commit` passe, **puis**
    l'ancien part à la corbeille — même ordre que le remplacement d'un brouillon, et pour la
    même raison.

    Refus : `404` document introuvable ; `409 export_impossible` sur un document **importé** —
    un `.docx` ou un PDF déposé par un membre n'est pas un document natif Google, et l'API
    Drive répondrait `403 fileNotExportable` ; `409 document_absent_du_drive` si le fichier a
    disparu du Drive partagé depuis son référencement ; `409 balises_non_remplacees` si son texte
    porte encore une balise en clair (GEN-21), contrôlé avant tout export ; `409 pdf_concurrent`
    si le document a
    changé pendant l'export (régénéré, ou exporté en même temps), le PDF produit à la
    corbeille ; `502` si le Drive est indisponible (NFR-06).

    Pas de resynchronisation (MET-10) : un export ne lit ni n'écrit le JSON d'étude, il rend
    une autre forme d'un fichier déjà produit.
    """
    document = await run_in_threadpool(_document_exportable, db, document_id)
    # L'état lu avant l'export, que le rattachement exige inchangé (`_referencer_pdf`).
    drive_file_id, ancien_pdf = document.drive_file_id, document.pdf_drive_file_id
    client = drive or client_drive_partage()
    await _refuser_si_balises(
        client,
        docs_slides or client_docs_slides_partage(),
        document_id=document_id,
        drive_file_id=drive_file_id,
    )

    try:
        fichier, contenu = await client.exporter_pdf(
            file_id=drive_file_id, nom=nom_fichier_pdf(document.nom_fichier)
        )
    except ValueError as exc:
        # Le fichier a été supprimé du Drive depuis son référencement, mis à sa corbeille ou
        # sorti du Drive partagé. Ce n'est pas une panne du Drive, qui répond très bien : c'est
        # la référence en base qui ne désigne plus rien, et cela se corrige sur le Drive, pas en
        # réessayant.
        raise refus_document_absent_du_drive(
            document_id, drive_file_id, consigne="Restaurez-le, régénérez-le, ou réimportez-le."
        ) from exc
    # Lu **avant** le `try`, pour la même raison qu'en génération : `rollback()` expire les
    # instances, et relire `document.etude_id` dans la compensation lèverait avant la mise à la
    # corbeille si la connexion est tombée — laissant le PDF orphelin sur le Drive.
    etude_id = document.etude_id
    try:
        await run_in_threadpool(
            _referencer_pdf,
            db,
            document=document,
            fichier=fichier,
            exporte_depuis=drive_file_id,
            ancien_pdf=ancien_pdf,
            principal=principal,
            request=request,
        )
        await run_in_threadpool(db.commit)
    except BaseException:
        await run_in_threadpool(db.rollback)
        await mettre_a_la_corbeille(
            client,
            file_id=fichier.id,
            etude_id=etude_id,
            raison="export interrompu : PDF produit et non référencé",
        )
        raise

    if ancien_pdf and ancien_pdf != fichier.id:
        await mettre_a_la_corbeille(
            client, file_id=ancien_pdf, etude_id=etude_id, raison="PDF remplacé"
        )
    return PdfExporte(document, contenu)


async def _refuser_si_balises(
    drive: DriveClient, docs_slides: DocsSlidesClient, *, document_id: int, drive_file_id: str
) -> None:
    """`409 balises_non_remplacees` si le document porte encore une balise en clair (GEN-21) :
    lu dans le document Google lui-même, avant l'export, pour que rien ne soit déposé."""
    fichier = await drive.fichier(drive_file_id)
    if fichier is None:
        raise refus_document_absent_du_drive(
            document_id, drive_file_id, consigne="Restaurez-le, régénérez-le, ou réimportez-le."
        )
    texte = await docs_slides.texte(file_id=drive_file_id, mime_type=str(fichier.mime_type))
    restantes = balises_restantes(texte)
    if restantes:
        raise conflict(
            "Ce document porte encore des informations non remplies "
            f"({', '.join(restantes)}) : complétez-les dans le document, ou régénérez-le, "
            "avant de l'exporter en PDF ou de l'envoyer en signature.",
            raison=RAISON_BALISES_NON_REMPLACEES,
            document_id=document_id,
            balises=restantes,
        )


def _document_exportable(db: Session, document_id: int) -> Document:
    """Document existant et **généré** : les deux conditions de l'export (GEN-05)."""
    document = documents.obtenir(db, document_id)
    if document.origine != ORIGINE_DOCUMENT_GENERE:
        raise conflict(
            "Ce document n'a pas été généré par ETIC Docs : seuls les documents générés "
            "s'exportent en PDF.",
            raison=RAISON_EXPORT_IMPOSSIBLE,
            document_id=document_id,
            origine=document.origine,
        )
    return document


def _referencer_pdf(
    db: Session,
    *,
    document: Document,
    fichier: FichierDrive,
    exporte_depuis: str,
    ancien_pdf: str | None,
    principal: Principal,
    request: Any,
) -> None:
    """Rattache le PDF au document (GEN-05) et journalise l'export (NFR-04).

    **Seulement si la ligne est celle du début de l'export** : même fichier exporté
    (`exporte_depuis`), même PDF à remplacer (`ancien_pdf`). L'export prend plusieurs secondes,
    pendant lesquelles une régénération peut remplacer le fichier — le PDF produit serait celui
    de l'ancien — ou un second export rattacher le sien — l'un des deux resterait orphelin dans
    le dossier. Même technique que `ecriture._verrouiller_brouillon` : un `UPDATE` conditionnel
    sur l'état lu, qui pose aussi le verrou de ligne jusqu'au `commit`. Le refus (`409
    pdf_concurrent`) est levé après l'export, donc compensé : l'appelant met le PDF produit à
    la corbeille (NFR-06).
    """
    with conflit_si_doublon(
        "Ce fichier Drive est déjà le PDF d'un autre document.", pdf_drive_file_id=fichier.id
    ):
        resultat = db.execute(
            update(Document)
            .where(
                Document.id == document.id,
                Document.drive_file_id == exporte_depuis,
                # `== None` est compilé en `IS NULL` : un premier export se retrouve.
                Document.pdf_drive_file_id == ancien_pdf,
            )
            .values(pdf_drive_file_id=fichier.id)
            .execution_options(synchronize_session=False)
        )
    if resultat.rowcount != 1:  # type: ignore[attr-defined]
        raise conflict(
            "Ce document a changé pendant l'export (régénéré, ou exporté en même temps) : "
            "rouvrez-le, puis relancez l'export.",
            raison=RAISON_PDF_CONCURRENT,
            document_id=document.id,
        )
    db.refresh(document)

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_EXPORT_PDF,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document.id),
        details={
            "etude_id": document.etude_id,
            "nom_fichier": document.nom_fichier,
            "drive_file_id": document.drive_file_id,
            "pdf_drive_file_id": fichier.id,
            "pdf_remplace": ancien_pdf,
        },
        request=request,
    )
