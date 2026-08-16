"""Référentiel des types de documents et de leurs balises — ADM-03.

**Groupe de routes stub** (`ARCHITECTURE.md` §7 : « `GET/POST/PATCH /api/v1/types-document…`
+ `…/balises` | **stub** ADM-03 »). Les chemins, gardes et schémas sont déclarés — ils
figurent donc dans l'OpenAPI dont le front dérive ses types — et chaque handler répond `501`
via `AppError("not_implemented")`. Aucun ne renvoie de donnée inventée (§1.1).

Le référentiel lui-même **existe** : les six types CE, CC, BC, FA, FI, FS sont créés par la
migration de données `0002` (MET-04, MET-05). C'est son administration qui n'est pas livrée.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.deps import Principal, require_permission
from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ
from app.core.db import get_db
from app.schemas.type_document import (
    BaliseOut,
    BalisesRemplacementIn,
    TypeDocumentCreationIn,
    TypeDocumentMajIn,
    TypeDocumentOut,
)
from app.services import types_document

router = APIRouter(prefix="/types-document", tags=["types-document"])

Lecture = Annotated[Principal, Depends(require_permission(PERMISSION_READ))]
Gestion = Annotated[Principal, Depends(require_permission(PERMISSION_MANAGE))]
Db = Annotated[Session, Depends(get_db)]
IdType = Annotated[int, Path(ge=1, description="Identifiant du type de document.")]


@router.get("", summary="Liste les types de documents (stub ADM-03)")
async def lister_types(
    db: Db,
    principal: Lecture,
    actifs_seulement: Annotated[bool, Query()] = False,
) -> list[TypeDocumentOut]:
    """TODO(Lot 1 — ADM-03) : CRUD du référentiel non livré par le socle ;
    voir CAHIER_DES_CHARGES.md §8.3."""
    lignes = types_document.lister(db, actifs_seulement=actifs_seulement)
    return [TypeDocumentOut.model_validate(ligne) for ligne in lignes]


@router.get("/{type_document_id}", summary="Détail d'un type de document (stub ADM-03)")
async def obtenir_type(db: Db, principal: Lecture, type_document_id: IdType) -> TypeDocumentOut:
    """TODO(Lot 1 — ADM-03) : voir CAHIER_DES_CHARGES.md §8.3."""
    return TypeDocumentOut.model_validate(types_document.obtenir(db, type_document_id))


@router.post(
    "", status_code=status.HTTP_201_CREATED, summary="Crée un type de document (stub ADM-03)"
)
async def creer_type(
    db: Db, principal: Gestion, request: Request, donnees: TypeDocumentCreationIn
) -> TypeDocumentOut:
    """TODO(Lot 1 — ADM-03) : voir CAHIER_DES_CHARGES.md §8.3."""
    ligne = types_document.creer(db, donnees=donnees, principal=principal, request=request)
    return TypeDocumentOut.model_validate(ligne)


@router.patch("/{type_document_id}", summary="Modifie un type de document (stub ADM-03)")
async def modifier_type(
    db: Db,
    principal: Gestion,
    request: Request,
    type_document_id: IdType,
    donnees: TypeDocumentMajIn,
) -> TypeDocumentOut:
    """TODO(Lot 1 — ADM-03) : la désactivation est logique (`actif=False`), jamais une
    suppression — voir CAHIER_DES_CHARGES.md §8.3 et DATABASE.md §4.3."""
    ligne = types_document.modifier(
        db,
        type_document_id=type_document_id,
        donnees=donnees,
        principal=principal,
        request=request,
    )
    return TypeDocumentOut.model_validate(ligne)


@router.get("/{type_document_id}/balises", summary="Balises d'un type (stub ADM-03)")
async def lister_balises(db: Db, principal: Lecture, type_document_id: IdType) -> list[BaliseOut]:
    """TODO(Lot 1 — ADM-03) : voir CAHIER_DES_CHARGES.md §8.3."""
    lignes = types_document.lister_balises(db, type_document_id=type_document_id)
    return [BaliseOut.model_validate(ligne) for ligne in lignes]


@router.put("/{type_document_id}/balises", summary="Remplace les balises d'un type (stub ADM-03)")
async def remplacer_balises(
    db: Db,
    principal: Gestion,
    request: Request,
    type_document_id: IdType,
    donnees: BalisesRemplacementIn,
) -> list[BaliseOut]:
    """TODO(Lot 1 — ADM-03) : le Lot 1 ne stocke que la **définition** des balises ; leur
    résolution vers le contexte GEN-01 relève du Lot 2 — voir CAHIER_DES_CHARGES.md §8.3."""
    lignes = types_document.remplacer_balises(
        db,
        type_document_id=type_document_id,
        balises=donnees.balises,
        principal=principal,
        request=request,
    )
    return [BaliseOut.model_validate(ligne) for ligne in lignes]
