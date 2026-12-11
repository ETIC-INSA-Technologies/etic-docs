"""Diapositive répétée : une diapositive par élément, taille du texte choisie (GEN-12).

Branché par l'exécuteur Slides (`executeur_slides`).

Une diapositive modèle est reproduite pour chaque élément, dans l'ordre de la liste. Son texte
doit tenir dans son cadre : l'ajustement automatique de Slides n'est pas garanti quand l'API
écrit le texte, donc la taille se choisit ici, dans une plage bornée — la taille du modèle au
plus, `TAILLE_MINIMALE_LISIBLE` au moins. Un texte qui déborde encore au minimum n'est **jamais
coupé** : le plan le signale, et la génération nomme la diapositive à reprendre.

**Estimation, pas mesure.** Les API Google ne disent pas la place qu'occupe un texte affiché
(cahier §14.13). Le nombre de lignes s'estime donc par une approximation documentée : un
caractère occupe en moyenne `LARGEUR_MOYENNE_CARACTERE` em (0,5 em, ordre de grandeur des
polices sans empattement en français courant), une ligne `INTERLIGNE` em (1,2 em, interligne
simple de Slides), et les mots passent à la ligne entiers, un mot plus long qu'une ligne étant
coupé. Les dimensions données sont celles de la surface de texte, marges internes du cadre déjà
retirées par l'appelant.

**Une ligne tient toujours.** Un texte qui tient sur une seule ligne à la taille du modèle garde
cette taille et n'est pas signalé, même si le cadre est moins haut qu'une ligne estimée : le
template, qui l'affiche ainsi, montre qu'elle y tient (pastille basse, texte centré).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from app.services.rendus.commun import TOLERANCE, GeometrieImpossibleError

#: Plus petite taille de texte admise, en points : en dessous, une diapositive projetée ou
#: imprimée ne se lit plus.
TAILLE_MINIMALE_LISIBLE: Final = 10.0

#: Pas de réduction de la taille, en points.
PAS_DE_TAILLE: Final = 0.5

#: Largeur moyenne d'un caractère, en em (fraction de la taille du texte). Approximation.
LARGEUR_MOYENNE_CARACTERE: Final = 0.5

#: Hauteur d'une ligne, en em. Approximation de l'interligne simple.
INTERLIGNE: Final = 1.2


@dataclass(frozen=True)
class CadreTexte:
    """Surface de texte d'un cadre du modèle, en points, et taille du texte du modèle."""

    largeur: float
    hauteur: float
    taille_modele: float

    def __post_init__(self) -> None:
        if self.largeur <= 0 or self.hauteur <= 0 or self.taille_modele <= 0:
            raise GeometrieImpossibleError("Un cadre de texte du modèle n'a pas de surface.")


@dataclass(frozen=True)
class ChoixTaille:
    """Taille retenue pour un texte, lignes estimées à cette taille, débordement."""

    taille: float
    lignes: int
    #: Le texte ne tient pas même à la taille minimale : il est écrit entier, et signalé.
    deborde: bool


@dataclass(frozen=True)
class TexteCadre:
    cadre: str
    choix: ChoixTaille


@dataclass(frozen=True)
class DiapositiveRepetee:
    #: Rang de l'élément dans la liste ; la diapositive suit l'ordre de la liste.
    element: int
    textes: tuple[TexteCadre, ...]

    @property
    def a_reprendre(self) -> bool:
        return any(t.choix.deborde for t in self.textes)


@dataclass(frozen=True)
class PlanDiapositives:
    diapositives: tuple[DiapositiveRepetee, ...]

    @property
    def a_reprendre(self) -> tuple[int, ...]:
        """Rangs des éléments dont la diapositive déborde : la génération les nomme."""
        return tuple(d.element for d in self.diapositives if d.a_reprendre)


def _lignes_paragraphe(paragraphe: str, par_ligne: int) -> int:
    lignes, courant = 1, 0
    for mot in paragraphe.split():
        longueur = len(mot)
        besoin = longueur if courant == 0 else courant + 1 + longueur
        if besoin <= par_ligne:
            courant = besoin
            continue
        if courant:
            lignes += 1
        coupures = (longueur - 1) // par_ligne
        lignes += coupures
        courant = longueur - coupures * par_ligne
    return lignes


def lignes_estimees(texte: str, largeur: float, taille: float) -> int:
    """Lignes qu'occupe `texte` dans une largeur donnée, à une taille donnée (estimation)."""
    par_ligne = max(1, math.floor(largeur / (taille * LARGEUR_MOYENNE_CARACTERE) + TOLERANCE))
    return sum(_lignes_paragraphe(p, par_ligne) for p in texte.split("\n"))


def _tailles(cadre: CadreTexte) -> list[float]:
    plafond = cadre.taille_modele
    plancher = min(TAILLE_MINIMALE_LISIBLE, plafond)
    pas = math.floor((plafond - plancher) / PAS_DE_TAILLE + TOLERANCE)
    tailles = [plafond - rang * PAS_DE_TAILLE for rang in range(pas + 1)]
    if tailles[-1] - plancher > TOLERANCE:
        tailles.append(plancher)
    return tailles


def choisir_taille(texte: str, cadre: CadreTexte) -> ChoixTaille:
    """Plus grande taille de la plage à laquelle `texte` tient dans `cadre` (GEN-12).

    Jamais plus que la taille du modèle ; à défaut de tenir, la taille minimale et `deborde`.
    Un texte d'une seule ligne à la taille du modèle n'est ni réduit ni signalé, quelle que soit
    la hauteur du cadre : le template montre déjà qu'une ligne y tient (une pastille basse aux
    marges internes plus hautes que l'interligne estimé).
    """
    if lignes_estimees(texte, cadre.largeur, cadre.taille_modele) == 1:
        return ChoixTaille(taille=cadre.taille_modele, lignes=1, deborde=False)
    lignes = 0
    taille = cadre.taille_modele
    for taille in _tailles(cadre):
        lignes = lignes_estimees(texte, cadre.largeur, taille)
        if lignes * taille * INTERLIGNE <= cadre.hauteur + TOLERANCE:
            return ChoixTaille(taille=taille, lignes=lignes, deborde=False)
    return ChoixTaille(taille=taille, lignes=lignes, deborde=True)


def planifier_diapositives(
    cadres: Mapping[str, CadreTexte], elements: Sequence[Mapping[str, str]]
) -> PlanDiapositives:
    """Une diapositive par élément ; pour chacune, la taille de chaque texte écrit.

    `elements[i]` associe le nom d'un cadre du modèle au texte résolu de l'élément i ; un cadre
    sans texte garde la taille du modèle et n'apparaît pas dans le plan.
    """
    diapositives: list[DiapositiveRepetee] = []
    for rang, textes in enumerate(elements):
        inconnus = sorted(set(textes) - set(cadres))
        if inconnus:
            raise ValueError(f"Cadre absent du modèle : {', '.join(inconnus)}.")
        diapositives.append(
            DiapositiveRepetee(
                element=rang,
                textes=tuple(
                    TexteCadre(cadre=nom, choix=choisir_taille(texte, cadres[nom]))
                    for nom, texte in textes.items()
                ),
            )
        )
    return PlanDiapositives(diapositives=tuple(diapositives))
