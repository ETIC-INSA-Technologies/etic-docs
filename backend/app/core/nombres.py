"""Le prédicat « un nombre » d'une valeur venue d'un JSON, d'un payload ou d'un formulaire.

`bool` est une sous-classe d'`int` en Python : `True` passerait pour `1` partout où un nombre
est attendu. Ce module dit une fois qu'un booléen n'est pas un nombre.
"""

from __future__ import annotations

import math
from typing import Any, TypeGuard


def est_un_nombre(valeur: Any, *, fini: bool = False) -> TypeGuard[int | float]:
    """`int` ou `float`, jamais `bool` ; `fini` : refuse aussi `nan` et les infinis."""
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return False
    return not fini or math.isfinite(valeur)


def est_un_entier(valeur: Any) -> TypeGuard[int]:
    """`int`, jamais `bool` : `True` n'est pas un nombre de JEH ni un identifiant."""
    return isinstance(valeur, int) and not isinstance(valeur, bool)


def lire_nombre(brut: Any) -> float | None:
    """Un nombre servi en texte (`"13790"`, `" 9170.0 "`) ou en nombre — ainsi HubSpot sert ses
    propriétés numériques ; `None` s'il est vide, illisible, non fini ou booléen."""
    if brut is None or isinstance(brut, bool):
        return None
    try:
        nombre = float(brut)
    except (TypeError, ValueError):
        return None
    return nombre if math.isfinite(nombre) else None


def ecrire_nombre(valeur: float) -> str:
    """Un nombre écrit dans une propriété HubSpot : `12` → `"12"`, `12.5` → `"12.5"` — un entier
    sans décimale, sinon l'écriture la plus courte (un montant arrive déjà au centime)."""
    return str(int(valeur)) if float(valeur).is_integer() else str(float(valeur))
