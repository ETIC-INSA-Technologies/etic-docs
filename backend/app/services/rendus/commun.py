"""Unités, erreur de géométrie et répartition équilibrée, partagées par les rendus (§5.7).

Branché par l'exécuteur Slides (`executeur_slides`), par l'analyse des marqueurs et par les
planificateurs.
"""

from __future__ import annotations

import math
from typing import Final

from app.integrations.docs_slides_structure import EMU_PAR_PT

#: Tolérance des comparaisons de longueurs, de tailles et de durées : une zone de 100 pt
#: contient exactement cinq lignes de 20 pt, quoi que fassent les arrondis binaires.
TOLERANCE: Final = 1e-6


def en_emu(points: float) -> int:
    """Longueur en points → EMU entiers, l'unité que Slides rend dans `presentations.get`."""
    return round(points * EMU_PAR_PT)


def en_points(emu: float) -> float:
    """Longueur en EMU → points."""
    return emu / EMU_PAR_PT


def longueur_utf16(texte: str) -> int:
    """Longueur en unités UTF-16 — l'unité des indices de texte des API Docs et Slides."""
    return len(texte.encode("utf-16-le")) // 2


class GeometrieImpossibleError(ValueError):
    """Le template ne laisse pas la place d'un seul élément : zone trop petite, capacité nulle.

    C'est un défaut du template, que sa vérification à l'association au type doit nommer
    (GEN-09) ; un planificateur ne le contourne pas en débordant.
    """


def repartir_equilibre(nombre: int, parts: int) -> tuple[int, ...]:
    """`nombre` éléments sur `parts` pages, les plus remplies d'abord, à un élément près.

    14 sur 2 → (7, 7) ; 15 sur 2 → (8, 7). Aucune page vide tant que `nombre >= parts`.
    """
    if parts < 1:
        raise ValueError("Le nombre de pages doit être positif.")
    if nombre < 0:
        raise ValueError("Le nombre d'éléments ne peut pas être négatif.")
    quotient, reste = divmod(nombre, parts)
    return tuple(quotient + 1 if rang < reste else quotient for rang in range(parts))


def pages_necessaires(nombre: int, capacite: int) -> int:
    """Nombre minimal de pages de `capacite` éléments pour en placer `nombre` (au moins une)."""
    if capacite < 1:
        raise GeometrieImpossibleError("La capacité d'une page doit être d'au moins un élément.")
    return max(1, math.ceil(nombre / capacite))
