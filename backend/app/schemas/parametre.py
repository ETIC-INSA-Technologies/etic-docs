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


class ParametreCreationIn(BaseModel):
    """Création **stricte** d'un paramètre (ADM-04) : `409` si la clé existe déjà.

    La clé suit la même règle que dans le chemin de `PUT` (minuscules, chiffres et « _ »,
    segments séparés par des points) ; une clé mal formée est refusée en `400`.
    """

    model_config = ConfigDict(extra="forbid")

    cle: str = Field(min_length=1, max_length=80, description="Clé du paramètre.")
    valeur: Any = Field(default=None)
