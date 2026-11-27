"""Blocs conditionnels : catalogue des conditions et décision (GEN-14).

Branché par les exécuteurs Docs et Slides (`executeur_docs`, `executeur_slides`) ; les
conditions s'écrivent dans le template selon `marqueurs.lire_condition`.

Une diapositive, un paragraphe, une ligne de tableau ou un groupe de formes du template peut
être gardé ou supprimé selon une **condition**. Les conditions se choisissent dans `CATALOGUE`,
fixé par le code comme les sources de balises : un template ne peut pas en inventer.

Les conditions s'évaluent sur des valeurs **déjà résolues** (`ValeursResolues`) : le nombre
d'éléments de chaque liste, et la valeur imprimée de chaque donnée (libellé d'une option de
liste, GEN-02 ; « Oui / Non » d'un cas binaire, « Particulier / Entreprise » du type de client).
Une donnée absente ne rend pas la condition fausse : c'est une donnée manquante, qui refuse la
génération (GEN-04) — `DonneeConditionManquanteError`.

**Sauf dans un bloc déjà retiré** (GEN-14, §15.24). Un bloc dont un bloc englobant
(`BlocConditionnel.parents`) est retiré part avec lui, **sans que sa condition soit lue** : la
forme juridique d'un client particulier, sous le bloc réservé aux entreprises, n'est pas
demandée. Hors d'un bloc retiré, une donnée manquante refuse toujours.

Une liste qu'un bloc conditionnel **encadre** est facultative : vide, elle retire son bloc au
lieu de refuser la génération. Toute autre liste vide refuse toujours.

Toutes ces valeurs sont connues **avant la copie** : la décision ne dépend d'aucune géométrie.
La préparation la prend donc dès l'aperçu, pour ne pas exiger les balises que seuls des blocs
retirés portent (`cles_retirees`) — le SIRET d'un client particulier, dans une ligne réservée
aux entreprises. L'aperçu et les deux exécuteurs la construisent par la même fonction,
`decider_analyse`.

**Conditions par élément** (§15.28). Dans le modèle d'un rendu — une diapositive répétée, la
ligne modèle d'un tableau —, une condition peut interroger **l'élément** que le modèle
reproduit : `phase.livrables count 1` (le nombre de livrables de la phase),
`phase.estimation is OFFERT`. Le bloc qui la porte (`BlocConditionnel.element`) est décidé
pour chaque élément de sa liste, sur les valeurs que sert le `FournisseurElements` : la phrase
de recette d'une diapositive de phase n'apparaît que sur les phases qui livrent. Une balise que
porte un tel bloc n'est pas exigée quand il est retiré **de chaque** copie (`retires_partout`).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from app.services.rendus.elements import ElementManquantError, FournisseurElements


class NatureCondition(StrEnum):
    LISTE_VIDE = "liste_vide"
    LISTE_NON_VIDE = "liste_non_vide"
    NOMBRE_EGAL = "nombre_egal"
    NOMBRE_AU_MOINS = "nombre_au_moins"
    VALEUR_EGALE = "valeur_egale"


class Operande(StrEnum):
    """Ce que désigne la `cible` d'une condition."""

    LISTE = "liste"
    DONNEE = "donnee"


@dataclass(frozen=True)
class DescriptionCondition:
    libelle: str
    operande: Operande
    #: Type de la valeur de comparaison : aucune, un nombre d'éléments, un texte.
    valeur: type | None


#: Le catalogue fixé par le code. Les libellés sont ceux que l'admin affichera.
CATALOGUE: Mapping[NatureCondition, DescriptionCondition] = {
    NatureCondition.LISTE_VIDE: DescriptionCondition("La liste est vide", Operande.LISTE, None),
    NatureCondition.LISTE_NON_VIDE: DescriptionCondition(
        "La liste n'est pas vide", Operande.LISTE, None
    ),
    NatureCondition.NOMBRE_EGAL: DescriptionCondition(
        "La liste compte exactement", Operande.LISTE, int
    ),
    NatureCondition.NOMBRE_AU_MOINS: DescriptionCondition(
        "La liste compte au moins", Operande.LISTE, int
    ),
    NatureCondition.VALEUR_EGALE: DescriptionCondition("La donnée vaut", Operande.DONNEE, str),
}


class DonneeConditionManquanteError(LookupError):
    """La donnée ou la liste qu'une condition interroge n'a pas de valeur : refus (GEN-04)."""

    def __init__(self, cible: str) -> None:
        super().__init__(cible)
        self.cible = cible


@dataclass(frozen=True)
class Condition:
    nature: NatureCondition
    #: Clé de la liste (`phases`, `livrables`…) ou de la donnée interrogée ; pour une condition
    #: par élément, la balise d'élément (`phase.livrables`, `phase.estimation`).
    cible: str
    valeur: int | str | None = None

    def __post_init__(self) -> None:
        attendu = CATALOGUE[self.nature].valeur
        if attendu is None:
            if self.valeur is not None:
                raise ValueError(f"La condition « {self.nature} » ne prend pas de valeur.")
        elif not isinstance(self.valeur, attendu) or isinstance(self.valeur, bool):
            raise ValueError(f"La condition « {self.nature} » attend une valeur de comparaison.")
        elif isinstance(self.valeur, int) and self.valeur < 0:
            raise ValueError("Un nombre d'éléments ne peut pas être négatif.")

    @property
    def operande(self) -> Operande:
        return CATALOGUE[self.nature].operande

    @property
    def champ(self) -> str:
        """Le champ qu'une condition par élément interroge : `livrables` pour
        `phase.livrables`."""
        return self.cible.partition(".")[2]


@dataclass(frozen=True)
class ValeursResolues:
    #: Nombre d'éléments de chaque liste résolue.
    listes: Mapping[str, int] = field(default_factory=dict)
    #: Valeur imprimée de chaque donnée ; `None` ou vide : donnée absente.
    donnees: Mapping[str, str | None] = field(default_factory=dict)


@dataclass(frozen=True)
class BlocConditionnel:
    """Un bloc du template, sa condition, et les listes dont il encadre le rendu."""

    nom: str
    condition: Condition
    listes_encadrees: frozenset[str] = frozenset()
    #: Liste dont la condition interroge l'élément courant : le bloc est décidé pour chacun de
    #: ses éléments. `None` : une décision pour tout le document.
    element: str | None = None
    #: Unités conditionnelles qui le contiennent, à tous les niveaux : retiré avec l'une d'elles,
    #: sans que sa condition soit lue.
    parents: frozenset[str] = frozenset()


@dataclass(frozen=True)
class DecisionBlocs:
    #: Blocs à supprimer de tout le document, par nom ; les autres sont gardés. Un bloc par
    #: élément n'y figure pas : il est décidé dans `par_element`.
    supprimes: tuple[str, ...]
    #: Liste → pour chacun de ses éléments, dans l'ordre, les blocs par élément retirés de sa
    #: ligne ou de sa copie.
    par_element: Mapping[str, tuple[frozenset[str], ...]] = field(default_factory=dict)
    #: Données ou listes des conditions qui ne se sont pas décidées, en mode tolérant : leur
    #: bloc est gardé. Vide en mode strict, qui lève sur la première.
    indecidables: tuple[str, ...] = ()

    def retires(self, liste: str, index: int) -> frozenset[str]:
        """Blocs retirés de la ligne ou de la copie de l'élément `index` de `liste` : ceux de
        tout le document, et ceux qui le sont pour cet élément."""
        par_element = self.par_element.get(liste, ())
        propres = par_element[index] if index < len(par_element) else frozenset()
        return frozenset(self.supprimes) | propres

    def retires_partout(self) -> frozenset[str]:
        """Blocs absents du document produit : retirés de tout le document, ou retirés de
        chaque élément de leur liste. Ce qu'ils portent n'est pas exigé (`cles_retirees`)."""
        partout = set(self.supprimes)
        for decisions in self.par_element.values():
            if decisions:
                partout |= frozenset.intersection(*decisions)
        return frozenset(partout)


def _nombre(valeurs: ValeursResolues, liste: str) -> int:
    """Éléments d'une liste résolue ; une liste que l'appelant n'a pas résolue est un manque."""
    if liste not in valeurs.listes:
        raise DonneeConditionManquanteError(liste)
    return valeurs.listes[liste]


def evaluer(condition: Condition, valeurs: ValeursResolues) -> bool:
    """Valeur de vérité d'une condition sur des valeurs résolues."""
    if condition.operande is Operande.LISTE:
        nombre = _nombre(valeurs, condition.cible)
        match condition.nature:
            case NatureCondition.LISTE_VIDE:
                return nombre == 0
            case NatureCondition.LISTE_NON_VIDE:
                return nombre > 0
            case NatureCondition.NOMBRE_EGAL:
                return nombre == condition.valeur
            case NatureCondition.NOMBRE_AU_MOINS:
                return isinstance(condition.valeur, int) and nombre >= condition.valeur
            case _:
                raise ValueError(f"Condition de liste non évaluée : « {condition.nature} ».")
    donnee = valeurs.donnees.get(condition.cible)
    if donnee is None or not donnee.strip():
        raise DonneeConditionManquanteError(condition.cible)
    return donnee == condition.valeur


def valeurs_element(
    condition: Condition, liste: str, index: int, elements: FournisseurElements
) -> ValeursResolues:
    """Ce qu'une condition par élément interroge, pour l'élément `index` de `liste` : le nombre
    d'éléments d'un champ liste (`phase.livrables`), ou la valeur imprimée d'un champ. Un champ
    requis sans valeur lève `ElementManquantError`, qui nomme l'élément à compléter."""
    if condition.operande is Operande.LISTE:
        nombre = elements.nombre_champ(liste, index, condition.champ)
        return ValeursResolues(listes={condition.cible: nombre})
    return ValeursResolues(donnees={condition.cible: elements.texte(liste, index, condition.champ)})


class _Decision:
    """La décision en construction — interne à `decider`."""

    def __init__(self, blocs: Sequence[BlocConditionnel], tolerer_indecidables: bool) -> None:
        self.tolerer = tolerer_indecidables
        self.supprimes: set[str] = set()
        self.par_element: dict[str, list[set[str]]] = {}
        self.listes = {bloc.nom: bloc.element for bloc in blocs if bloc.element is not None}
        self.indecidables: dict[str, None] = {}

    def retire_partout(self, nom: str) -> bool:
        """Le bloc `nom`, déjà décidé, est-il absent du document produit ?"""
        if nom in self.supprimes:
            return True
        liste = self.listes.get(nom)
        decisions = self.par_element.get(liste, []) if liste is not None else []
        return bool(decisions) and all(nom in retires for retires in decisions)

    def vraie(self, condition: Condition, valeurs: ValeursResolues) -> bool:
        """La condition, ou vraie si elle ne se décide pas et que la décision le tolère : on ne
        retire rien sur une décision incertaine."""
        try:
            return evaluer(condition, valeurs)
        except DonneeConditionManquanteError as erreur:
            self._indecidable(erreur)
            return True

    def nombre(self, valeurs: ValeursResolues, liste: str) -> int | None:
        try:
            return _nombre(valeurs, liste)
        except DonneeConditionManquanteError as erreur:
            self._indecidable(erreur)
            return None

    def _indecidable(self, erreur: DonneeConditionManquanteError) -> None:
        """Relève la donnée d'une condition qui ne se décide pas, ou relève l'erreur en strict."""
        if not self.tolerer:
            raise erreur
        self.indecidables[erreur.cible] = None


def decider(
    blocs: Sequence[BlocConditionnel],
    valeurs: ValeursResolues,
    elements: FournisseurElements | None = None,
    *,
    tolerer_indecidables: bool = False,
) -> DecisionBlocs:
    """Blocs supprimés : un bloc est gardé si sa condition est vraie et qu'aucune des listes
    qu'il encadre n'est vide — une liste facultative vide retire son bloc.

    Les blocs englobants sont décidés d'abord. Un bloc dont un englobant (`parents`) est retiré
    part avec lui **sans que sa condition soit lue** : ce qu'il interroge n'est pas exigé
    (GEN-14, §15.24). Hors d'un bloc retiré, la condition est toujours évaluée, même quand une
    liste vide retire déjà le bloc : une donnée manquante y refuse (GEN-04).

    Un bloc par élément (`BlocConditionnel.element`) est évalué pour chaque élément de sa liste,
    dont `valeurs` donne le nombre, sur ce que sert `elements` (`valeurs_element`) ; `elements`
    est requis dès qu'il y en a un. Pour un élément, il part sans évaluation si un englobant est
    retiré de tout le document ou de cet élément. Un bloc de tout le document posé dans un bloc
    par élément n'est retiré d'office que si ce dernier l'est de chaque élément.

    `tolerer_indecidables` (l'aperçu, `decider_analyse`) : une condition qui ne se décide pas
    garde son bloc au lieu de lever, et la décision des autres blocs est prise quand même. La
    composition, elle, ne tolère rien : elle refuse sur la donnée manquante.
    """
    decision = _Decision(blocs, tolerer_indecidables)
    # Un englobant a strictement moins d'englobants que les blocs qu'il contient.
    for bloc in sorted(blocs, key=lambda b: len(b.parents)):
        ancetre_retire = any(decision.retire_partout(parent) for parent in bloc.parents)
        if bloc.element is not None:
            if elements is None:
                raise ValueError("Un bloc par élément se décide sur les éléments de sa liste.")
            nombre = decision.nombre(valeurs, bloc.element)
            if nombre is None:
                continue
            decisions = decision.par_element.setdefault(
                bloc.element, [set() for _ in range(nombre)]
            )
            for index, retires in enumerate(decisions):
                if ancetre_retire or bloc.parents & retires:
                    retires.add(bloc.nom)
                    continue
                try:
                    propres = valeurs_element(bloc.condition, bloc.element, index, elements)
                except ElementManquantError:
                    if not tolerer_indecidables:
                        raise
                    continue
                if not decision.vraie(bloc.condition, propres):
                    retires.add(bloc.nom)
            continue
        if ancetre_retire:
            decision.supprimes.add(bloc.nom)
            continue
        vraie = decision.vraie(bloc.condition, valeurs)
        vide = any(decision.nombre(valeurs, cle) == 0 for cle in bloc.listes_encadrees)
        if not vraie or vide:
            decision.supprimes.add(bloc.nom)
    return DecisionBlocs(
        supprimes=tuple(bloc.nom for bloc in blocs if bloc.nom in decision.supprimes),
        par_element={
            liste: tuple(frozenset(retires) for retires in decisions)
            for liste, decisions in decision.par_element.items()
        },
        indecidables=tuple(decision.indecidables),
    )


class AnalyseConditionnelle(Protocol):
    """Ce que `decider_analyse` lit d'une analyse de template, Docs ou Slides
    (`marqueurs.AnalyseDocs`, `marqueurs.AnalysePresentation`)."""

    @property
    def constats(self) -> Sequence[object]: ...

    @property
    def listes(self) -> frozenset[str]: ...

    @property
    def cles_conditions(self) -> Sequence[str]: ...

    def conditionnels(self) -> list[BlocConditionnel]: ...


def decider_analyse(
    analyse: AnalyseConditionnelle,
    elements: FournisseurElements,
    donnees: Mapping[str, str | None],
    *,
    tolerer_indecidables: bool = False,
) -> tuple[dict[str, int], DecisionBlocs]:
    """Le nombre d'éléments de chaque liste que l'analyse compte, et la décision de ses blocs
    conditionnels — **la** construction de la décision, partagée par l'aperçu
    (`generation.preparation.sans_les_balises_retirees`) et les deux exécuteurs : l'aperçu ne
    peut pas décider autrement que la composition.

    `donnees` : valeurs imprimées des balises ordinaires (la résolution), que les conditions
    `is` interrogent. Lève `ElementManquantError` pour une liste illisible ; en mode strict,
    `DonneeConditionManquanteError` ou `ElementManquantError` pour une condition indécidable.

    `ValueError` sur une analyse qui porte des constats : un template mal formé est refusé
    avant la copie, il n'arrive jamais ici.
    """
    if analyse.constats:
        raise ValueError("Le template porte des marqueurs mal formés : rien n'est composé.")
    nombres = {liste: elements.nombre(liste) for liste in sorted(analyse.listes)}
    valeurs = ValeursResolues(
        listes=nombres, donnees={cle: donnees.get(cle) for cle in analyse.cles_conditions}
    )
    decision = decider(
        analyse.conditionnels(), valeurs, elements, tolerer_indecidables=tolerer_indecidables
    )
    return nombres, decision


#: Pour une balise ordinaire, les blocs conditionnels qui contiennent chacune de ses
#: occurrences — tous les blocs englobants, vide hors de tout bloc (`marqueurs`, `portees`).
Portees = Mapping[str, Collection[frozenset[str]]]


def cles_retirees(portees: Portees, supprimes: Iterable[str]) -> frozenset[str]:
    """Balises dont **chaque** occurrence part avec un bloc supprimé : le document ne les
    imprimera pas, la génération ne les exige pas (GEN-04, GEN-14). Une occurrence dans un bloc
    imbriqué nomme aussi les blocs qui le contiennent : retiré avec eux, il l'emporte."""
    retires = frozenset(supprimes)
    return frozenset(
        cle
        for cle, occurrences in portees.items()
        if occurrences and all(occurrence & retires for occurrence in occurrences)
    )
