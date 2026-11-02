"""Prompts IA — textes donnés au fournisseur d'IA, réglables (ADM-04)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Request

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.prompt_ia import PromptIAIn, PromptIAOut
from app.services import prompts_ia

router = APIRouter(prefix="/prompts-ia", tags=["prompts-ia"])

CleChemin = Annotated[str, Path(max_length=80, description="Clé du prompt.")]


@router.get("", summary="Liste les prompts IA et leur texte en vigueur (ADM-04)")
def lister_prompts(db: SessionDb, principal: Gestion) -> list[PromptIAOut]:
    return [PromptIAOut.model_validate(etat) for etat in prompts_ia.lister(db)]


@router.put("/{cle}", summary="Remplace le texte d'un prompt IA (ADM-04)")
def definir_prompt(
    db: SessionDb, principal: Gestion, request: Request, cle: CleChemin, donnees: PromptIAIn
) -> PromptIAOut:
    """Vaut pour la prochaine analyse lancée. Clé inconnue : 404 ; texte vide ou trop long :
    422. Un texte identique au défaut supprime le réglage. Journalisé (NFR-04)."""
    etat = prompts_ia.definir(
        db, cle=cle, texte=donnees.texte, principal=principal, request=request
    )
    return PromptIAOut.model_validate(etat)


@router.delete("/{cle}", summary="Rétablit le texte par défaut d'un prompt IA (ADM-04)")
def reinitialiser_prompt(
    db: SessionDb, principal: Gestion, request: Request, cle: CleChemin
) -> PromptIAOut:
    """Supprime le réglage : le texte par défaut du code s'applique de nouveau, y compris
    s'il évolue. Clé inconnue : 404. Journalisé (NFR-04) s'il y avait un réglage."""
    return PromptIAOut.model_validate(
        prompts_ia.reinitialiser(db, cle=cle, principal=principal, request=request)
    )
