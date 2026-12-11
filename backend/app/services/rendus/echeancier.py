"""Échéancier : lignes, recettes, échelle, colonnes, barres, jalons, pagination (GEN-13).

Branché par l'exécuteur Slides (`executeur_slides`).

L'échéancier est un tableau natif : une ligne par phase, suivie de sa recette ; des colonnes
d'unités de temps comptées depuis la signature ; des cellules colorées aux couleurs que le
template donne aux phases, aux recettes et aux options ; les jalons « livrable envoyé » et
« livrable validé » reproduits depuis la légende du template.

**Recettes et jalons se déduisent ici, par règle** (cahier §15.18) : jamais saisis, jamais
écrits dans le JSON. Une phase à laquelle au moins un livrable est rattaché porte le jalon
« envoyé » à sa fin, est suivie d'une recette, et le jalon « validé » marque la fin de la
recette. Une phase sans livrable n'a ni recette ni jalon. La recette dure
`duree_recette_finale` semaines après la phase qui livre le **livrable final** — la dernière
phase non optionnelle, `phase_finale` —, `duree_recette_intermediaire` après toute autre : deux
réglages (ADM-04) que l'appelant passe toujours, ce module pur n'en connaît pas le défaut.

**Sans recettes** (`avec_recettes` faux, choix de la fenêtre de génération) : aucune ligne de
recette, aucun jalon « validé » — il tomberait hors de l'échelle —, le jalon « envoyé » reste ;
la durée de l'étude s'arrête à la fin de la dernière phase non optionnelle.

**Semaines.** Une phase des semaines 2 à 4 occupe l'intervalle [1, 4) en semaines écoulées
depuis le début de la semaine 1, qui commence le lundi suivant la signature (§5.4.2,
`schemas/etude_json/v7.dates_des_semaines`, seule source de cette origine).

**Échelle.** La plus fine de `ECHELLES` dont le nombre de colonnes reste sous la borne : la
semaine, puis des groupes de 2, 3 et 4 semaines, puis le mois. Le mois vaut
`SEMAINES_PAR_MOIS` (52/12 ≈ 4,33 semaines) : ses colonnes sont d'égale largeur et ne suivent
pas le calendrier, ce qu'un échéancier de quelques mois ne rend pas visible ; leur date de
début est arrondie au jour. Une étude courte voit sa grille complétée de colonnes vides
jusqu'au nombre minimal, pour que les cellules ne s'étirent pas sur toute la zone.

**Durées.** `duree_affichee` couvre tout ce qui est dessiné, options comprises ; `duree_etude`
est la durée de l'étude, recettes incluses (si l'échéancier en dessine) mais phases
optionnelles exclues, une option n'entrant dans aucun total (§15.17).

**Pagination.** Les lignes se **tassent** avant de paginer : quand elles ne tiennent pas dans la
zone à la hauteur de la ligne modèle, elles partagent la zone également, sans passer sous
`ZoneEcheancier.hauteur_ligne_minimale` (une ligne de texte à la taille des libellés, marges de
la cellule comprises, relevée par l'exécuteur au libellé le plus haut). Au-delà, l'échéancier
continue sur des diapositives de suite, lignes réparties également, une phase restant avec sa
recette quand la place le permet. Toutes les lignes d'une diapositive ont la même hauteur : les
jalons se placent sur elle.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from typing import Final, Protocol

from app.schemas.etude_json.v7 import dates_des_semaines
from app.services.rendus.commun import TOLERANCE, GeometrieImpossibleError, pages_necessaires


class _PhaseNumerotee(Protocol):
    """Ce que `phase_finale` lit d'une phase : celle du JSON d'étude ou celle de l'échéancier."""

    @property
    def numero(self) -> int: ...

    @property
    def optionnelle(self) -> bool: ...


def phase_finale(phases: Sequence[_PhaseNumerotee]) -> int | None:
    """Numéro de la phase qui livre le **livrable final** : la dernière phase non optionnelle,
    dans l'ordre de la liste (décision du 2026-10-20) ; `None` sans phase non optionnelle.

    Seule définition du livrable final : l'échéancier en tire la durée de chaque recette, la
    résolution des balises celle de `livrable.duree_recette`.
    """
    return next((phase.numero for phase in reversed(phases) if not phase.optionnelle), None)


#: Semaines dans un mois de l'échelle mensuelle : 52 / 12 ≈ 4,33.
SEMAINES_PAR_MOIS: Final = 52 / 12

#: Plage lisible du nombre de colonnes de temps.
COLONNES_MINIMUM: Final = 6
COLONNES_MAXIMUM: Final = 20


class NatureEchelle(StrEnum):
    SEMAINE = "semaine"
    GROUPE = "groupe"
    MOIS = "mois"


@dataclass(frozen=True)
class Echelle:
    nature: NatureEchelle
    #: Durée d'une colonne, en semaines.
    semaines: float


#: Échelles par finesse décroissante : la première qui tient est retenue.
ECHELLES: Final = (
    Echelle(NatureEchelle.SEMAINE, 1),
    Echelle(NatureEchelle.GROUPE, 2),
    Echelle(NatureEchelle.GROUPE, 3),
    Echelle(NatureEchelle.GROUPE, 4),
    Echelle(NatureEchelle.MOIS, SEMAINES_PAR_MOIS),
)


class NatureLigne(StrEnum):
    PHASE = "phase"
    RECETTE = "recette"


class StyleBarre(StrEnum):
    """Couleur que le template donne à la barre : phase, recette ou option."""

    PHASE = "phase"
    RECETTE = "recette"
    #: Phase optionnelle, et la recette qui la suit : hors de la prestation de base.
    OPTION = "option"


class NatureJalon(StrEnum):
    ENVOYE = "envoye"
    VALIDE = "valide"


@dataclass(frozen=True)
class PhaseEcheancier:
    numero: int
    semaine_debut: int
    #: Dernière semaine de la phase, incluse.
    semaine_fin: int
    optionnelle: bool = False

    def __post_init__(self) -> None:
        if self.semaine_debut < 1 or self.semaine_fin < self.semaine_debut:
            raise ValueError(
                f"Semaines de la phase {self.numero} incohérentes : "
                f"{self.semaine_debut} à {self.semaine_fin}."
            )


@dataclass(frozen=True)
class ZoneEcheancier:
    """Zone que le template donne à l'échéancier : largeur des colonnes de temps, en points."""

    largeur: float
    largeur_minimale_colonne: float
    #: Lignes de phase ou de recette que tient une diapositive à la hauteur de la ligne modèle.
    capacite_lignes: int
    #: Hauteur que la zone laisse aux lignes de phase et de recette, hauteur de la ligne modèle
    #: et hauteur minimale d'une ligne tassée (une ligne de texte à la taille des libellés,
    #: marges de la cellule comprises), en points ; sans elles, les lignes ne se tassent pas.
    hauteur_lignes: float | None = None
    hauteur_ligne_modele: float | None = None
    hauteur_ligne_minimale: float | None = None

    def __post_init__(self) -> None:
        if self.largeur <= 0 or self.largeur_minimale_colonne <= 0:
            raise GeometrieImpossibleError("La zone de l'échéancier n'a pas de largeur.")
        if self.capacite_lignes < 1:
            raise GeometrieImpossibleError("La zone de l'échéancier ne tient aucune ligne.")

    @property
    def tassable(self) -> bool:
        return (
            self.hauteur_lignes is not None
            and self.hauteur_ligne_modele is not None
            and self.hauteur_ligne_minimale is not None
            and 0 < self.hauteur_ligne_minimale < self.hauteur_ligne_modele
        )

    @property
    def capacite_tassee(self) -> int:
        """Lignes que tient une diapositive, tassées jusqu'à leur hauteur minimale."""
        if not self.tassable:
            return self.capacite_lignes
        assert self.hauteur_lignes is not None
        assert self.hauteur_ligne_minimale is not None
        tassees = math.floor(self.hauteur_lignes / self.hauteur_ligne_minimale + TOLERANCE)
        return max(self.capacite_lignes, tassees)

    def hauteur_ligne(self, nombre: int) -> float | None:
        """Hauteur des `nombre` lignes d'une diapositive : celle de la ligne modèle si elles y
        tiennent, sinon la zone partagée également ; `None` sans tassement à faire."""
        if not self.tassable or nombre == 0:
            return None
        assert self.hauteur_lignes is not None
        assert self.hauteur_ligne_modele is not None
        if nombre * self.hauteur_ligne_modele <= self.hauteur_lignes + TOLERANCE:
            return None
        return self.hauteur_lignes / nombre

    @property
    def colonnes_admises(self) -> int:
        """Colonnes au plus : la borne haute, et ce que la largeur permet."""
        par_largeur = math.floor(self.largeur / self.largeur_minimale_colonne + TOLERANCE)
        return min(COLONNES_MAXIMUM, par_largeur)


@dataclass(frozen=True)
class Colonne:
    rang: int
    #: Bornes de la colonne en semaines écoulées depuis le début de la semaine 1.
    debut: float
    fin: float
    #: « S3 » à la semaine, « S3–S4 » par groupe, « M2 » au mois.
    libelle: str
    #: Date du début de la colonne, quand la signature est connue (MET-06).
    date_debut: date | None


@dataclass(frozen=True)
class Jalon:
    nature: NatureJalon
    #: Fin de la semaine où tombe le jalon (semaines écoulées depuis le début de la semaine 1).
    semaine: int
    colonne: int
    #: Position dans la colonne, de 0 (bord gauche) exclu à 1 (bord droit) inclus.
    position: float


@dataclass(frozen=True)
class Ligne:
    nature: NatureLigne
    numero_phase: int
    semaine_debut: int
    semaine_fin: int
    style: StyleBarre
    #: Colonnes couvertes par la barre, bornes incluses.
    colonne_debut: int
    colonne_fin: int
    #: « envoyé » au bout d'une phase qui livre, « validé » au bout de sa recette.
    jalon: Jalon | None


@dataclass(frozen=True)
class PageEcheancier:
    numero: int
    total: int
    lignes: tuple[Ligne, ...]
    #: Hauteur des lignes tassées pour tenir dans la zone, en points ; `None` : celle de la
    #: ligne modèle.
    hauteur_ligne: float | None = None

    @property
    def mention(self) -> str:
        """« (1/2) » à ajouter au titre quand l'échéancier tient sur plusieurs diapositives."""
        return f"({self.numero}/{self.total})" if self.total > 1 else ""


@dataclass(frozen=True)
class PlanEcheancier:
    echelle: Echelle
    colonnes: tuple[Colonne, ...]
    lignes: tuple[Ligne, ...]
    pages: tuple[PageEcheancier, ...]
    #: Semaines dessinées, options et recettes comprises.
    duree_affichee: int
    #: Durée de l'étude en semaines, recettes incluses, phases optionnelles exclues (§15.17).
    duree_etude: int


def _colonne_de(instant: float, echelle: Echelle) -> int:
    """Colonne où se trouve la fin d'une durée écoulée `instant` (> 0)."""
    return max(0, math.ceil(instant / echelle.semaines - TOLERANCE) - 1)


def _choisir_echelle(duree: int, zone: ZoneEcheancier) -> tuple[Echelle, int]:
    admises = zone.colonnes_admises
    if admises < COLONNES_MINIMUM:
        raise GeometrieImpossibleError(
            "La zone de l'échéancier est trop étroite pour le nombre minimal de colonnes."
        )
    for echelle in ECHELLES:
        nombre = max(COLONNES_MINIMUM, math.ceil(duree / echelle.semaines - TOLERANCE))
        if nombre <= admises:
            return echelle, nombre
    raise GeometrieImpossibleError(
        f"Une étude de {duree} semaines ne tient pas dans la zone de l'échéancier, même au mois."
    )


def _libelle(rang: int, echelle: Echelle) -> str:
    if echelle.nature is NatureEchelle.MOIS:
        return f"M{rang + 1}"
    taille = int(echelle.semaines)
    premiere = rang * taille + 1
    if taille == 1:
        return f"S{premiere}"
    return f"S{premiere}–S{premiere + taille - 1}"


def _colonnes(echelle: Echelle, nombre: int, date_signature: date | None) -> tuple[Colonne, ...]:
    lundi_semaine_1 = dates_des_semaines(date_signature, 1, 1)[0]
    colonnes = []
    for rang in range(nombre):
        debut = rang * echelle.semaines
        colonnes.append(
            Colonne(
                rang=rang,
                debut=debut,
                fin=debut + echelle.semaines,
                libelle=_libelle(rang, echelle),
                date_debut=(
                    lundi_semaine_1 + timedelta(days=round(debut * 7))
                    if lundi_semaine_1 is not None
                    else None
                ),
            )
        )
    return tuple(colonnes)


def _jalon(nature: NatureJalon, semaine: int, echelle: Echelle) -> Jalon:
    colonne = _colonne_de(semaine, echelle)
    position = (semaine - colonne * echelle.semaines) / echelle.semaines
    return Jalon(nature=nature, semaine=semaine, colonne=colonne, position=position)


def _ligne(
    nature: NatureLigne,
    phase: PhaseEcheancier,
    debut: int,
    fin: int,
    echelle: Echelle,
    jalon: NatureJalon | None,
) -> Ligne:
    if phase.optionnelle:
        style = StyleBarre.OPTION
    else:
        style = StyleBarre.PHASE if nature is NatureLigne.PHASE else StyleBarre.RECETTE
    return Ligne(
        nature=nature,
        numero_phase=phase.numero,
        semaine_debut=debut,
        semaine_fin=fin,
        style=style,
        colonne_debut=math.floor((debut - 1) / echelle.semaines + TOLERANCE),
        colonne_fin=_colonne_de(fin, echelle),
        jalon=_jalon(jalon, fin, echelle) if jalon is not None else None,
    )


def _paginer(unites: list[int], capacite: int) -> list[int]:
    """Lignes par page, équilibrées, sans séparer une phase de sa recette si la place le permet.

    `unites` donne la taille de chaque bloc insécable (1 : phase seule, 2 : phase et recette).
    """
    if any(taille > capacite for taille in unites):
        unites = [1] * sum(unites)
    total = sum(unites)
    if total == 0:
        return [0]
    pages_visees = pages_necessaires(total, capacite)
    while True:
        cible = math.ceil(total / pages_visees)
        pages: list[int] = []
        courant = 0
        for taille in unites:
            if courant and (courant >= cible or courant + taille > capacite):
                pages.append(courant)
                courant = 0
            courant += taille
        pages.append(courant)
        if len(pages) <= pages_visees:
            return pages
        pages_visees += 1


def planifier_echeancier(
    phases: Sequence[PhaseEcheancier],
    rattachements: Sequence[int],
    zone: ZoneEcheancier,
    *,
    duree_recette_intermediaire: int,
    duree_recette_finale: int,
    date_signature: date | None = None,
    avec_recettes: bool = True,
) -> PlanEcheancier:
    """Plan de l'échéancier (GEN-13).

    `rattachements` donne, pour chaque livrable, le numéro de la phase qui le produit (GEN-16).
    Les lignes suivent l'ordre de `phases`. La recette de la phase finale (`phase_finale`) dure
    `duree_recette_finale` semaines, celle d'une autre phase `duree_recette_intermediaire`.
    `avec_recettes` faux : ni ligne de recette ni jalon « validé » (voir l'en-tête).
    """
    if min(duree_recette_intermediaire, duree_recette_finale) < 1:
        raise ValueError("La durée de la recette doit être d'au moins une semaine.")
    numeros = [p.numero for p in phases]
    if len(set(numeros)) != len(numeros):
        raise ValueError("Deux phases de l'échéancier portent le même numéro.")
    inconnues = sorted(set(rattachements) - set(numeros))
    if inconnues:
        raise ValueError(
            "Livrable rattaché à une phase absente : " + ", ".join(map(str, inconnues)) + "."
        )
    livrent = set(rattachements)
    recettes = (
        _recettes(phases, rattachements, duree_recette_intermediaire, duree_recette_finale)
        if avec_recettes
        else {}
    )
    duree_affichee = _fin_max(phases, recettes)
    echelle, nombre = _choisir_echelle(duree_affichee, zone)

    lignes: list[Ligne] = []
    unites: list[int] = []
    for phase in phases:
        livre = phase.numero in livrent
        lignes.append(
            _ligne(
                NatureLigne.PHASE,
                phase,
                phase.semaine_debut,
                phase.semaine_fin,
                echelle,
                NatureJalon.ENVOYE if livre else None,
            )
        )
        recette = recettes.get(phase.numero)
        if recette is not None:
            lignes.append(
                _ligne(
                    NatureLigne.RECETTE,
                    phase,
                    phase.semaine_fin + 1,
                    phase.semaine_fin + recette,
                    echelle,
                    NatureJalon.VALIDE,
                )
            )
        unites.append(1 if recette is None else 2)

    effectifs = _paginer(unites, zone.capacite_tassee)
    pages = []
    premier = 0
    for numero, effectif in enumerate(effectifs, start=1):
        pages.append(
            PageEcheancier(
                numero=numero,
                total=len(effectifs),
                lignes=tuple(lignes[premier : premier + effectif]),
                hauteur_ligne=zone.hauteur_ligne(effectif),
            )
        )
        premier += effectif

    return PlanEcheancier(
        echelle=echelle,
        colonnes=_colonnes(echelle, nombre, date_signature),
        lignes=tuple(lignes),
        pages=tuple(pages),
        duree_affichee=duree_affichee,
        duree_etude=duree_etude(
            phases,
            rattachements,
            duree_recette_intermediaire=duree_recette_intermediaire,
            duree_recette_finale=duree_recette_finale,
            avec_recettes=avec_recettes,
        ),
    )


def _recettes(
    phases: Sequence[PhaseEcheancier],
    rattachements: Iterable[int],
    duree_recette_intermediaire: int,
    duree_recette_finale: int,
) -> dict[int, int]:
    """Durée de la recette de chaque phase qui livre, par numéro de phase : la durée finale
    après `phase_finale`, la durée intermédiaire après toute autre ; une phase sans livrable n'en
    a pas."""
    livrent = set(rattachements)
    finale = phase_finale(phases)
    return {
        p.numero: duree_recette_finale if p.numero == finale else duree_recette_intermediaire
        for p in phases
        if p.numero in livrent
    }


def _fin_max(phases: Iterable[PhaseEcheancier], recettes: Mapping[int, int]) -> int:
    """Dernière semaine des phases, recette comprise ; `0` sans phase."""
    return max((p.semaine_fin + recettes.get(p.numero, 0) for p in phases), default=0)


def duree_etude(
    phases: Sequence[PhaseEcheancier],
    rattachements: Iterable[int],
    *,
    duree_recette_intermediaire: int,
    duree_recette_finale: int,
    avec_recettes: bool = True,
) -> int:
    """Durée de l'étude en semaines, celle de l'échéancier (`PlanEcheancier.duree_etude`) :
    recettes incluses, phases optionnelles exclues (§15.17, §15.20) ; `0` sans phase non
    optionnelle. Seul calcul de cette durée : la balise `etude.duree_semaines` le partage.
    `avec_recettes` faux : la fin de la dernière phase non optionnelle.

    Un rattachement à une phase absente est ignoré : c'est l'échéancier qui le refuse.
    """
    recettes = (
        _recettes(phases, rattachements, duree_recette_intermediaire, duree_recette_finale)
        if avec_recettes
        else {}
    )
    return _fin_max((p for p in phases if not p.optionnelle), recettes)
