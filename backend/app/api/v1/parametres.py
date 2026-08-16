"""Paramètres applicatifs — ADM-04."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy.orm import Session

from app.auth.deps import Principal, require_permission
from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ
from app.core.db import get_db
from app.schemas.parametre import ParametreMajIn, ParametreOut
from app.services import parametres

router = APIRouter(prefix="/parametres", tags=["parametres"])

Lecture = Annotated[Principal, Depends(require_permission(PERMISSION_READ))]
Gestion = Annotated[Principal, Depends(require_permission(PERMISSION_MANAGE))]
Db = Annotated[Session, Depends(get_db)]


@router.get("", summary="Liste les paramètres applicatifs")
async def lister_parametres(db: Db, principal: Lecture) -> list[ParametreOut]:
    return [ParametreOut.model_validate(ligne) for ligne in parametres.lister(db)]


@router.put("/{cle}", summary="Crée ou met à jour un paramètre (ADM-04)")
async def definir_parametre(
    db: Db,
    principal: Gestion,
    request: Request,
    cle: Annotated[str, Path(max_length=80, description="Clé du paramètre.")],
    donnees: ParametreMajIn,
) -> ParametreOut:
    """`PUT` idempotent : la clé vient du chemin, la valeur du corps. Le changement est
    journalisé avec l'ancienne et la nouvelle valeur (NFR-04)."""
    parametre = parametres.definir(
        db, cle=cle, valeur=donnees.valeur, principal=principal, request=request
    )
    return ParametreOut.model_validate(parametre)
