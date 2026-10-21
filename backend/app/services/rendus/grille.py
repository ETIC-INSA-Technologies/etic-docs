"""Grille de cartes paginée : variante retenue, cartes supprimées, pagination (GEN-11).

Branché par l'exécuteur Slides (`executeur_slides`).

Le template fournit plusieurs **variantes** d'une même diapositive, chacune avec sa capacité de
cartes (4 sur une ligne, 10 sur deux). La plus petite variante qui contient toute la liste est
retenue ; ses cartes en trop sont supprimées, les autres variantes aussi. Au-delà de la plus
grande capacité, les cartes se répartissent de façon **équilibrée** sur autant de diapositives
qu'il faut (14 cartes, au plus 10 par diapositive → deux diapositives de 7), toutes sur la
plus petite variante qui contient la plus remplie d'entre elles.

Chaque carte garde le rang de son élément dans la liste, dont l'ordre est celui de l'appelant,
et porte la marque « option » d'une phase optionnelle : le style lui-même est dans le template
(GEN-16).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.services.rendus.commun import (
    GeometrieImpossibleError,
    pages_necessaires,
    repartir_equilibre,
)


@dataclass(frozen=True)
class Variante:
    """Une variante de la diapositive, désignée comme le template la nomme (opaque ici)."""

    nom: str
    capacite: int


@dataclass(frozen=True)
class Carte:
    #: Rang de l'élément dans la liste.
    element: int
    #: L'élément est optionnel : la carte prend le style « option » du template.
    option: bool


@dataclass(frozen=True)
class DiapositiveGrille:
    variante: str
    cartes: tuple[Carte, ...]
    #: Positions, dans la variante, des cartes à supprimer : les dernières, de
    #: `len(cartes)` à la capacité de la variante.
    cartes_supprimees: tuple[int, ...]


@dataclass(frozen=True)
class PlanGrille:
    diapositives: tuple[DiapositiveGrille, ...]
    #: Variantes du template qu'aucune diapositive ne retient : à supprimer.
    variantes_supprimees: tuple[str, ...]


def _verifier(variantes: Sequence[Variante]) -> list[Variante]:
    if not variantes:
        raise GeometrieImpossibleError("La grille de cartes n'a aucune variante.")
    if any(v.capacite < 1 for v in variantes):
        raise GeometrieImpossibleError("Une variante de la grille ne porte aucune carte.")
    if len({v.nom for v in variantes}) != len(variantes):
        raise GeometrieImpossibleError("Deux variantes de la grille portent le même nom.")
    if len({v.capacite for v in variantes}) != len(variantes):
        raise GeometrieImpossibleError("Deux variantes de la grille ont la même capacité.")
    return sorted(variantes, key=lambda v: v.capacite)


def planifier_grille(variantes: Sequence[Variante], options: Sequence[bool]) -> PlanGrille:
    """Plan de la grille pour une liste dont `options[i]` dit si l'élément i est optionnel.

    Une liste vide ne retient aucune variante : toutes sont supprimées. Refuser la liste vide
    (GEN-04) ou retirer son bloc (GEN-14) se décide en amont.
    """
    triees = _verifier(variantes)
    nombre = len(options)
    if nombre == 0:
        return PlanGrille(diapositives=(), variantes_supprimees=tuple(v.nom for v in variantes))

    effectifs = repartir_equilibre(nombre, pages_necessaires(nombre, triees[-1].capacite))
    # Une seule variante pour toutes les diapositives, celle de la plus remplie : une suite de
    # 6 puis 5 cartes ne change pas de mise en page d'une diapositive à l'autre.
    variante = next(v for v in triees if v.capacite >= effectifs[0])
    diapositives: list[DiapositiveGrille] = []
    premier = 0
    for effectif in effectifs:
        cartes = tuple(
            Carte(element=rang, option=options[rang]) for rang in range(premier, premier + effectif)
        )
        diapositives.append(
            DiapositiveGrille(
                variante=variante.nom,
                cartes=cartes,
                cartes_supprimees=tuple(range(effectif, variante.capacite)),
            )
        )
        premier += effectif
    return PlanGrille(
        diapositives=tuple(diapositives),
        variantes_supprimees=tuple(v.nom for v in variantes if v.nom != variante.nom),
    )
