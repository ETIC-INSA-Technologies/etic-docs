"""Tableau à lignes répétées : répartition des lignes et hauteur étirée (GEN-10).

Volet Docs branché par `executeur_docs`, volet Slides par `executeur_slides`.

Le template porte un tableau : un en-tête, une **ligne modèle** reproduite pour chaque élément,
et d'éventuelles **lignes fixes** (totaux). Ce module ne voit que des hauteurs, en points.

- **Slides** : le tableau occupe une zone. Au-delà de sa capacité, la diapositive est dupliquée
  en diapositive de suite, avec l'en-tête repris ; les lignes fixes ne figurent que sur la
  dernière, qui a donc une capacité moindre. Les éléments se répartissent **de façon
  équilibrée** entre les diapositives, comme les cartes (GEN-11), plutôt qu'en remplissant la
  première : une diapositive de suite à une seule ligne serait plus distendue que les autres.
  Sur chaque diapositive, la hauteur des lignes s'étire pour remplir la zone, sans dépasser
  `ETIREMENT_MAXIMAL` fois la hauteur modèle.
- **Docs** : rien à paginer — le tableau s'étend sur les pages qu'il faut et son en-tête se
  répète (propriété du tableau dans le template) : le plan se réduit au nombre de lignes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.services.rendus.commun import (
    TOLERANCE,
    GeometrieImpossibleError,
    pages_necessaires,
    repartir_equilibre,
)

#: Une ligne s'étire au plus jusqu'à ce multiple de la hauteur de la ligne modèle : au-delà, un
#: tableau de deux lignes dans une zone prévue pour quinze paraîtrait distendu.
ETIREMENT_MAXIMAL: Final = 2.0


@dataclass(frozen=True)
class ZoneTableau:
    """Géométrie du tableau lue dans le template, en points."""

    #: Hauteur de la zone que le tableau ne doit pas dépasser (Slides).
    hauteur_zone: float
    hauteur_entete: float
    #: Hauteur minimale d'une ligne d'élément : celle de la ligne modèle.
    hauteur_ligne_modele: float
    #: Hauteur de chaque ligne fixe (totaux), dans l'ordre du template ; jamais étirée.
    hauteurs_lignes_fixes: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if self.hauteur_ligne_modele <= 0:
            raise GeometrieImpossibleError("La ligne modèle du tableau n'a pas de hauteur.")
        if self.hauteur_entete < 0 or any(h < 0 for h in self.hauteurs_lignes_fixes):
            raise GeometrieImpossibleError("Une hauteur de ligne du tableau est négative.")

    @property
    def hauteur_lignes_fixes(self) -> float:
        return sum(self.hauteurs_lignes_fixes)


@dataclass(frozen=True)
class DiapositiveTableau:
    """Une diapositive du tableau : la première, ou une diapositive de suite."""

    #: Rang, dans la liste, du premier élément de la diapositive (0 pour la première).
    premier_element: int
    nombre_elements: int
    #: Hauteur de chaque ligne d'élément, étirée dans la limite de `ETIREMENT_MAXIMAL`.
    hauteur_ligne: float
    #: Vrai sur la dernière diapositive seulement : elle porte les lignes fixes.
    avec_lignes_fixes: bool
    #: Hauteur du tableau rendu, en-tête et lignes fixes comprises : jamais plus que la zone.
    hauteur_occupee: float

    @property
    def elements(self) -> range:
        return range(self.premier_element, self.premier_element + self.nombre_elements)

    @property
    def suite(self) -> bool:
        """Diapositive de suite : dupliquée du modèle, en-tête repris."""
        return self.premier_element > 0


@dataclass(frozen=True)
class PlanTableauSlides:
    diapositives: tuple[DiapositiveTableau, ...]
    #: Lignes d'élément que tient une diapositive sans les lignes fixes.
    capacite: int
    #: Lignes d'élément que tient la dernière, qui porte aussi les lignes fixes.
    capacite_derniere: int


@dataclass(frozen=True)
class PlanTableauDocs:
    """Docs pagine seul : une ligne par élément, l'en-tête répété en haut de chaque page."""

    nombre_lignes: int
    entete_repete: bool = True


def _capacite(hauteur_disponible: float, hauteur_ligne: float) -> int:
    return max(0, int(hauteur_disponible / hauteur_ligne + TOLERANCE))


def planifier_tableau_slides(zone: ZoneTableau, nombre_elements: int) -> PlanTableauSlides:
    """Répartit `nombre_elements` lignes sur une ou plusieurs diapositives (GEN-10).

    Une liste vide donne une seule diapositive, en-tête et lignes fixes seuls : refuser la liste
    vide (GEN-04) ou retirer son bloc (GEN-14) se décide en amont.
    """
    if nombre_elements < 0:
        raise ValueError("Le nombre d'éléments ne peut pas être négatif.")
    disponible = zone.hauteur_zone - zone.hauteur_entete
    capacite = _capacite(disponible, zone.hauteur_ligne_modele)
    disponible_derniere = disponible - zone.hauteur_lignes_fixes
    capacite_derniere = _capacite(disponible_derniere, zone.hauteur_ligne_modele)
    if capacite_derniere < 1:
        raise GeometrieImpossibleError(
            "La zone du tableau ne contient pas l'en-tête, les lignes fixes et une ligne."
        )

    if nombre_elements <= capacite_derniere:
        effectifs: tuple[int, ...] = (nombre_elements,)
    else:
        suites = pages_necessaires(nombre_elements - capacite_derniere, capacite)
        pages = suites + 1
        derniere = min(capacite_derniere, nombre_elements // pages)
        effectifs = (*repartir_equilibre(nombre_elements - derniere, suites), derniere)

    diapositives: list[DiapositiveTableau] = []
    premier = 0
    for rang, effectif in enumerate(effectifs):
        derniere_page = rang == len(effectifs) - 1
        place = disponible_derniere if derniere_page else disponible
        hauteur = zone.hauteur_ligne_modele
        if effectif:
            hauteur = min(place / effectif, ETIREMENT_MAXIMAL * zone.hauteur_ligne_modele)
        fixes = zone.hauteur_lignes_fixes if derniere_page else 0.0
        diapositives.append(
            DiapositiveTableau(
                premier_element=premier,
                nombre_elements=effectif,
                hauteur_ligne=hauteur,
                avec_lignes_fixes=derniere_page,
                hauteur_occupee=zone.hauteur_entete + effectif * hauteur + fixes,
            )
        )
        premier += effectif
    return PlanTableauSlides(
        diapositives=tuple(diapositives),
        capacite=capacite,
        capacite_derniere=capacite_derniere,
    )


def planifier_tableau_docs(nombre_elements: int) -> PlanTableauDocs:
    """Plan Docs : une ligne par élément, rien à paginer (GEN-10)."""
    if nombre_elements < 0:
        raise ValueError("Le nombre d'éléments ne peut pas être négatif.")
    return PlanTableauDocs(nombre_lignes=nombre_elements)
