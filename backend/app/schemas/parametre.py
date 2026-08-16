"""Contrat public des paramètres applicatifs (ADM-04)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ParametreOut(BaseModel):
    """Un paramètre persisté. `valeur` est un JSON libre (scalaire ou objet)."""

    model_config = ConfigDict(from_attributes=True)

    cle: str
    valeur: Any
    updated_at: datetime


class ParametreMajIn(BaseModel):
    """Écriture d'un paramètre (ADM-04) — la clé vient du chemin, jamais du corps.

    `valeur` est volontairement non typée : la page Paramètres est « extensible au fil du
    développement » (ADM-04), et figer un type par clé imposerait une migration du contrat
    à chaque nouveau paramètre. La validation métier d'une clé donnée appartient au service
    qui la consomme.
    """

    model_config = ConfigDict(extra="forbid")

    valeur: Any = Field(default=None)
