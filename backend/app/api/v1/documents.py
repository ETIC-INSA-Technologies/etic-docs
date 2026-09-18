"""Explorateur de documents, import et statuts (ADM-01, ADM-02, DATA-03)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Path, Query, Request, UploadFile, status

from app.auth.deps import Principal, require_permission
from app.core.constants import PERMISSION_MANAGE
from app.core.db import SessionDb
from app.models import Document
from app.schemas.common import Paginated, SensTri
from app.schemas.document import (
    DocumentGestionOut,
    DocumentOut,
    DocumentStatutIn,
    StatutDocument,
    TriDocuments,
)
from app.services import documents, statuts_document

router = APIRouter(prefix="/documents", tags=["documents"])

Gestion = Annotated[Principal, Depends(require_permission(PERMISSION_MANAGE))]


def _document_out(document: Document) -> DocumentGestionOut:
    """Ajoute le lien Drive, le code du type et le numéro d'étude (HUB-01, ADM-01), ainsi que
    les transitions admissibles depuis le statut courant (DATA-03)."""
    type_document = getattr(document, "type_document", None)
    etude = getattr(document, "etude", None)
    return DocumentGestionOut(
        **DocumentOut.model_validate(document).model_dump()
        | {
            "lien_drive": documents.lien_drive(document.drive_file_id),
            "type_code": type_document.code if type_document is not None else None,
            "etude_numero": etude.numero if etude is not None else None,
            "transitions_possibles": list(statuts_document.transitions_possibles(document.statut)),
        }
    )


@router.get("", summary="Explorateur de documents (ADM-01)")
async def lister_documents(
    db: SessionDb,
    principal: Gestion,
    etude_id: Annotated[
        int | None, Query(alias="etude", ge=1, description="Filtre par étude (clé technique).")
    ] = None,
    etude_numero: Annotated[
        str | None,
        Query(
            alias="etude_numero",
            pattern=r"^[0-9]{4}(?:[1-9][0-9]*)?$",
            description="Filtre par identifiant d'étude (§5.1.1), ex. `3732` ou `41171`.",
        ),
    ] = None,
    type_code: Annotated[
        str | None,
        Query(alias="type", max_length=20, description="Filtre par code de type (`CE`, `FA`…)."),
    ] = None,
    statut: Annotated[StatutDocument | None, Query(description="Filtre par statut.")] = None,
    recherche: Annotated[
        str | None, Query(max_length=255, description="Saisie libre sur le nom de fichier.")
    ] = None,
    tri: Annotated[TriDocuments, Query(description="Colonne de tri.")] = "created_at",
    sens: Annotated[SensTri, Query(description="Sens du tri.")] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Paginated[DocumentGestionOut]:
    """Les trois filtres sont **combinables** (critère d'acceptation ADM-01)."""
    lignes, total = documents.lister(
        db,
        etude_id=etude_id,
        etude_numero=etude_numero,
        type_code=type_code,
        statut=statut,
        recherche=recherche,
        tri=tri,
        sens=sens,
        limit=limit,
        offset=offset,
    )
    return Paginated[DocumentGestionOut](
        items=[_document_out(ligne) for ligne in lignes],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Importe un document et le rattache à une étude (ADM-02, multipart)",
)
async def importer_document(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    fichier: Annotated[UploadFile, File(description="Fichier à déposer sur le Drive.")],
    etude_id: Annotated[int, Form(ge=1)],
    type_document_id: Annotated[int, Form(ge=1)],
    statut: Annotated[
        StatutDocument | None,
        Form(description="Statut à l'import ; à défaut, celui des paramètres applicatifs."),
    ] = None,
) -> DocumentGestionOut:
    """Dépose le fichier dans `Etudes/<identifiant> - <type>` (INT-03, cahier §5.1.1) — `0421 - CE`,
    `41171 - BC1` — et le référence (INT-04).

    `fichier.file` est passé tel quel : le téléversement est **en flux**, le contenu ne
    devient jamais un `bytes` en mémoire et n'atteint jamais PostgreSQL.
    """
    document = await documents.importer(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        nom_fichier=fichier.filename,
        flux=fichier.file,
        statut=statut,
        principal=principal,
        request=request,
    )
    return _document_out(document)


@router.patch("/{document_id}/statut", summary="Change le statut d'un document (DATA-03)")
async def changer_statut(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    document_id: Annotated[int, Path(ge=1)],
    donnees: DocumentStatutIn,
) -> DocumentGestionOut:
    """Transitions contrôlées par la machine à états ; refus → `invalid_status_transition`."""
    document = documents.changer_statut(
        db,
        document_id=document_id,
        statut=donnees.statut,
        principal=principal,
        request=request,
    )
    return _document_out(document)
