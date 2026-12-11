"""Tableau à lignes répétées : répartition des lignes, lignes tassées ou étirées (GEN-10).

Volet Docs branché par `executeur_docs`, volet Slides par `executeur_slides`.

Le template porte un tableau : un en-tête, une **ligne modèle** reproduite pour chaque élément,
et d'éventuelles **lignes fixes** (totaux). Ce module ne voit que des hauteurs, en points.

- **Slides** : le tableau occupe une zone. Chaque ligne a sa hauteur **au modèle** — celle de
  la ligne modèle ou de la ligne fixe, ou plus si son texte passe sur plusieurs lignes — et sa
  hauteur **minimale** : son texte à la taille de la cellule, marges de la cellule comprises
  (`hauteur_texte_cellule`). Quand les lignes ne tiennent pas dans la zone à leur hauteur au
  modèle, elles se **tassent** avant que la diapositive ne se duplique : lignes d'éléments et
  lignes fixes sont réduites d'un même facteur, chacune sans passer sous son minimum ; l'en-tête
  garde sa hauteur. Au-delà, la diapositive est dupliquée en diapositive de suite, avec
  l'en-tête repris ; les lignes fixes ne figurent que sur la dernière. Le nombre de diapositives
  est le plus petit qui tienne aux hauteurs minimales, et les éléments s'y répartissent **de
  façon équilibrée**, comme les cartes (GEN-11), plutôt qu'en remplissant la première : une
  diapositive de suite à une seule ligne serait plus distendue que les autres. Sur une
  diapositive où les lignes tiennent à leur hauteur au modèle, elles s'étirent pour remplir la
  zone, sans dépasser `ETIREMENT_MAXIMAL` fois la hauteur de la ligne modèle.
- **Docs** : rien à paginer — le tableau s'étend sur les pages qu'il faut et son en-tête se
  répète (propriété du tableau dans le template) : le plan se réduit au nombre de lignes.

Une ligne dont le texte ne tient pas seul dans la zone, même tassé, n'est jamais coupée : elle
occupe seule sa diapositive, que le plan marque `deborde`.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Final

from app.services.rendus.commun import TOLERANCE, GeometrieImpossibleError
from app.services.rendus.diapositive import INTERLIGNE, lignes_estimees

#: Une ligne s'étire au plus jusqu'à ce multiple de la hauteur de la ligne modèle : au-delà, un
#: tableau de deux lignes dans une zone prévue pour quinze paraîtrait distendu.
ETIREMENT_MAXIMAL: Final = 2.0

#: Marges internes d'une cellule de tableau Slides, en points. L'API ne les expose pas : la
#: verticale est mesurée (une ligne de texte à 10 pt rendue à 16,6 pt de haut, sa hauteur minimale
#: posée à 1 pt) ; l'horizontale, 0,1 pouce, reste une hypothèse (INTEGRATIONS.md §7).
MARGE_VERTICALE_CELLULE_PT: Final = 2.4
MARGE_HORIZONTALE_CELLULE_PT: Final = 7.2


def hauteur_lignes_cellule(lignes: int, taille: float) -> float:
    """Hauteur d'une ligne de tableau qui porte `lignes` lignes de texte à la taille `taille`,
    marges de la cellule comprises."""
    return lignes * taille * INTERLIGNE + 2 * MARGE_VERTICALE_CELLULE_PT


def hauteur_texte_cellule(texte: str, largeur: float, taille: float) -> float:
    """Hauteur minimale d'une ligne de tableau pour `texte` dans une cellule de `largeur` points
    (marges comprises), à la taille `taille` : ses lignes estimées comme en GEN-12
    (`diapositive.lignes_estimees`), une au moins, et les marges de la cellule. C'est la borne
    sous laquelle une ligne ne se tasse pas : une ligne de texte vide en garde une."""
    utile = max(largeur - 2 * MARGE_HORIZONTALE_CELLULE_PT, taille)
    return hauteur_lignes_cellule(max(1, lignes_estimees(texte, utile, taille)), taille)


@dataclass(frozen=True)
class ZoneTableau:
    """Géométrie du tableau lue dans le template, en points."""

    #: Hauteur de la zone que le tableau ne doit pas dépasser (Slides).
    hauteur_zone: float
    hauteur_entete: float
    #: Hauteur d'une ligne d'élément au modèle : celle de la ligne modèle.
    hauteur_ligne_modele: float
    #: Hauteur de chaque ligne fixe (totaux), dans l'ordre du template ; jamais étirée.
    hauteurs_lignes_fixes: tuple[float, ...] = ()
    #: Hauteur minimale de chaque ligne fixe, tassée ; vide : les lignes fixes ne se tassent pas.
    minimums_lignes_fixes: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if self.hauteur_ligne_modele <= 0:
            raise GeometrieImpossibleError("La ligne modèle du tableau n'a pas de hauteur.")
        if self.hauteur_entete < 0 or any(h < 0 for h in self.hauteurs_lignes_fixes):
            raise GeometrieImpossibleError("Une hauteur de ligne du tableau est négative.")
        if self.minimums_lignes_fixes and len(self.minimums_lignes_fixes) != len(
            self.hauteurs_lignes_fixes
        ):
            raise ValueError("Une hauteur minimale par ligne fixe.")

    @property
    def minimums_fixes(self) -> tuple[float, ...]:
        """Minimum de chaque ligne fixe : jamais plus que sa hauteur au modèle."""
        if not self.minimums_lignes_fixes:
            return self.hauteurs_lignes_fixes
        return tuple(
            min(m, h)
            for m, h in zip(self.minimums_lignes_fixes, self.hauteurs_lignes_fixes, strict=True)
        )


@dataclass(frozen=True)
class DiapositiveTableau:
    """Une diapositive du tableau : la première, ou une diapositive de suite."""

    #: Rang, dans la liste, du premier élément de la diapositive (0 pour la première).
    premier_element: int
    nombre_elements: int
    #: Hauteur de chaque ligne d'élément : étirée dans la limite de `ETIREMENT_MAXIMAL`, ou
    #: tassée sans passer sous son minimum.
    hauteurs_lignes: tuple[float, ...]
    #: Vrai sur la dernière diapositive seulement : elle porte les lignes fixes.
    avec_lignes_fixes: bool
    #: Hauteur de chaque ligne fixe, tassée ou non ; vide hors de la dernière diapositive.
    hauteurs_lignes_fixes: tuple[float, ...]
    #: Hauteur du tableau rendu, en-tête et lignes fixes comprises : pas plus que la zone, sauf
    #: `deborde`.
    hauteur_occupee: float
    #: Les lignes ont été réduites sous leur hauteur au modèle pour tenir dans la zone.
    tassee: bool = False
    #: Une ligne seule ne tient pas dans la zone, même tassée : écrite entière, et signalée.
    deborde: bool = False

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
    #: Lignes d'élément d'une ligne de texte que tient une diapositive sans les lignes fixes,
    #: tassées.
    capacite: int
    #: Lignes d'élément que tient la dernière, qui porte aussi les lignes fixes, tassées.
    capacite_derniere: int


@dataclass(frozen=True)
class PlanTableauDocs:
    """Docs pagine seul : une ligne par élément, l'en-tête répété en haut de chaque page."""

    nombre_lignes: int
    entete_repete: bool = True


def _capacite(hauteur_disponible: float, hauteur_ligne: float) -> int:
    return max(0, int(hauteur_disponible / hauteur_ligne + TOLERANCE))


def _plus_grand(somme: Callable[[float], float], bas: float, haut: float, cible: float) -> float:
    """Plus grande valeur de `[bas, haut]` où la fonction croissante `somme` ne dépasse pas
    `cible` ; `bas` si aucune (le plan le signale alors comme un débordement)."""
    if somme(haut) <= cible + TOLERANCE:
        return haut
    for _ in range(100):
        milieu = (bas + haut) / 2
        if somme(milieu) <= cible:
            bas = milieu
        else:
            haut = milieu
    return bas


class _Repartition:
    """Découpe de la liste en diapositives consécutives, aux hauteurs minimales — interne."""

    def __init__(self, minimums: Sequence[float], place: float, place_derniere: float) -> None:
        self.nombre = len(minimums)
        self.cumul = [0.0, *itertools.accumulate(minimums)]
        self.place = place
        self.place_derniere = place_derniere

    def tient(self, debut: int, fin: int) -> bool:
        """Les éléments `[debut, fin[` tiennent sur une diapositive, la dernière si `fin` clôt
        la liste. Un élément seul tient toujours : trop haut, il n'est pas coupé (`deborde`)."""
        place = self.place_derniere if fin == self.nombre else self.place
        return fin - debut == 1 or self.cumul[fin] - self.cumul[debut] <= place + TOLERANCE

    def decouper(self, pages: int, plancher: int, plafond: int) -> tuple[int, ...] | None:
        """Effectifs de `pages` diapositives, chacun de `plancher` à `plafond`, les premières
        les plus remplies ; `None` si aucune découpe ne tient."""

        @cache
        def possible(debut: int, reste: int) -> bool:
            if reste == 1:
                return plancher <= self.nombre - debut <= plafond and self.tient(debut, self.nombre)
            return any(
                possible(debut + effectif, reste - 1)
                for effectif in range(plancher, plafond + 1)
                if debut + effectif < self.nombre and self.tient(debut, debut + effectif)
            )

        if not possible(0, pages):
            return None
        effectifs: list[int] = []
        debut = 0
        for reste in range(pages, 1, -1):
            effectif = next(
                e
                for e in range(plafond, plancher - 1, -1)
                if debut + e < self.nombre
                and self.tient(debut, debut + e)
                and possible(debut + e, reste - 1)
            )
            effectifs.append(effectif)
            debut += effectif
        return (*effectifs, self.nombre - debut)


def _effectifs(minimums: Sequence[float], place: float, place_derniere: float) -> tuple[int, ...]:
    """Éléments par diapositive : le moins de diapositives qui tiennent aux hauteurs minimales ;
    entre elles, l'effectif le plus grand le plus petit possible, puis l'effectif le plus petit
    le plus grand possible, puis les premières diapositives les plus remplies (§15.20)."""
    nombre = len(minimums)
    if nombre == 0:
        return (0,)
    repartition = _Repartition(minimums, place, place_derniere)
    for pages in range(1, nombre + 1):
        if repartition.decouper(pages, 1, nombre) is None:
            continue
        moyenne = nombre / pages
        for plafond in range(math.ceil(moyenne), nombre + 1):
            for plancher in range(math.floor(moyenne), 0, -1):
                effectifs = repartition.decouper(pages, plancher, plafond)
                if effectifs is not None:
                    return effectifs
    raise AssertionError("Une diapositive par élément tient toujours.")  # pragma: no cover


def _diapositive(
    zone: ZoneTableau,
    premier: int,
    minimums: Sequence[float],
    derniere: bool,
) -> DiapositiveTableau:
    """Hauteurs d'une diapositive : étirées si ses lignes tiennent au modèle, tassées sinon."""
    modele = zone.hauteur_ligne_modele
    au_modele = [max(modele, minimum) for minimum in minimums]
    fixes = zone.hauteurs_lignes_fixes if derniere else ()
    minimums_fixes = zone.minimums_fixes if derniere else ()
    disponible = zone.hauteur_zone - zone.hauteur_entete
    tassee = sum(au_modele) + sum(fixes) > disponible + TOLERANCE
    if tassee:
        lignes = (*au_modele, *fixes)
        planchers = (*minimums, *minimums_fixes)

        def hauteurs(facteur: float) -> list[float]:
            return [max(m, facteur * h) for h, m in zip(lignes, planchers, strict=True)]

        facteur = _plus_grand(lambda f: sum(hauteurs(f)), 0.0, 1.0, disponible)
        toutes = hauteurs(facteur)
        elements, hauteurs_fixes = toutes[: len(minimums)], toutes[len(minimums) :]
    else:
        place = disponible - sum(fixes)

        def etirees(niveau: float) -> list[float]:
            return [max(h, niveau) for h in au_modele]

        niveau = _plus_grand(lambda n: sum(etirees(n)), modele, ETIREMENT_MAXIMAL * modele, place)
        elements, hauteurs_fixes = etirees(niveau), list(fixes)
    occupee = zone.hauteur_entete + sum(elements) + sum(hauteurs_fixes)
    return DiapositiveTableau(
        premier_element=premier,
        nombre_elements=len(minimums),
        hauteurs_lignes=tuple(elements),
        avec_lignes_fixes=derniere,
        hauteurs_lignes_fixes=tuple(hauteurs_fixes),
        hauteur_occupee=occupee,
        tassee=tassee,
        deborde=occupee > zone.hauteur_zone + TOLERANCE,
    )


def planifier_tableau_slides(
    zone: ZoneTableau, nombre_elements: int, minimums: Sequence[float] | None = None
) -> PlanTableauSlides:
    """Répartit `nombre_elements` lignes sur une ou plusieurs diapositives (GEN-10).

    `minimums[i]` : hauteur minimale de la ligne de l'élément i (`hauteur_texte_cellule`, la
    plus grande de ses cellules) ; sans elle, une ligne d'élément ne se tasse pas et ne grandit
    pas. Une liste vide donne une seule diapositive, en-tête et lignes fixes seuls : refuser la
    liste vide (GEN-04) ou retirer son bloc (GEN-14) se décide en amont.
    """
    if nombre_elements < 0:
        raise ValueError("Le nombre d'éléments ne peut pas être négatif.")
    if minimums is None:
        minimums = (zone.hauteur_ligne_modele,) * nombre_elements
    if len(minimums) != nombre_elements:
        raise ValueError("Une hauteur minimale par élément.")
    minimums = tuple(minimums)
    # Capacités en lignes d'une ligne de texte : la plus basse que la liste demande.
    ligne_type = min((zone.hauteur_ligne_modele, *minimums))
    disponible = zone.hauteur_zone - zone.hauteur_entete
    disponible_derniere = disponible - sum(zone.minimums_fixes)
    capacite = _capacite(disponible, ligne_type)
    capacite_derniere = _capacite(disponible_derniere, ligne_type)
    if capacite_derniere < 1:
        raise GeometrieImpossibleError(
            "La zone du tableau ne contient pas l'en-tête, les lignes fixes et une ligne."
        )

    effectifs = _effectifs(minimums, disponible, disponible_derniere)
    diapositives: list[DiapositiveTableau] = []
    premier = 0
    for rang, effectif in enumerate(effectifs):
        diapositives.append(
            _diapositive(
                zone,
                premier,
                minimums[premier : premier + effectif],
                derniere=rang == len(effectifs) - 1,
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
