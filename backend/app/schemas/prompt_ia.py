"""Contrat public des prompts IA (ADM-04)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class PromptIAOut(BaseModel):
    """Un texte donné à l'IA : ce qu'il est, son texte par défaut, celui en vigueur.

    `modifie` : le texte en vigueur s'écarte du défaut (aux espaces de bord près). `groupe` nomme
    l'analyse qui l'emploie.
    """

    model_config = ConfigDict(from_attributes=True)

    cle: str
    groupe: str
    libelle: str
    description: str
    defaut: str
    valeur: str
    modifie: bool


#: Longueur maximale d'un texte : le prompt système par défaut en fait environ 4 000 caractères.
LONGUEUR_MAX_PROMPT = 50_000


class PromptIAIn(BaseModel):
    """Écriture d'un texte. Vide ou trop long : `422` sur `texte`."""

    model_config = ConfigDict(extra="forbid")

    texte: str = Field(
        min_length=1,
        max_length=LONGUEUR_MAX_PROMPT,
        description="Nouveau texte, à la place du défaut.",
    )
