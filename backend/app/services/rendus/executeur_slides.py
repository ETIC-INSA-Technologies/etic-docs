"""Exécuteur des rendus d'un Google Slides : du plan aux requêtes `batchUpdate` (GEN-10 à
GEN-15).

Reçoit l'analyse des marqueurs de la **copie** (`marqueurs.analyser_presentation`), les éléments
des listes (`FournisseurElements`), les valeurs résolues des balises ordinaires et ce que
l'échéancier lit hors des listes (`ParametresEcheancier`), et rend les requêtes qui composent la
présentation — envoyées en **un seul** `batchUpdate`, donc appliquées atomiquement par Google
(`DocsSlidesClient.appliquer`). Le remplacement des balises ordinaires vient **ensuite**, par le
`replaceAllText` de toujours.

**Un seul lot, grâce aux identifiants imposés.** Une diapositive ou une forme dupliquée naît
dans le lot même : `duplicateObject.objectIds` impose son identifiant et celui des objets que la
suite du lot vise (tableau, cadres, cartes, jalons), si bien qu'aucune réponse n'est attendue
entre deux requêtes. `duplicateObject` place la copie **juste après** l'original : les copies
sont donc créées de la dernière à la première, et l'ordre des diapositives suit celui de la
liste.

**Ce qui se fait sur le modèle avant de le dupliquer**, et que ses copies héritent : retirer les
directives des notes du présentateur, supprimer la forme « zone » et les groupes dont la
condition est fausse, régler les colonnes de temps et l'en-tête d'un échéancier. Ainsi aucune
requête ne vise la page de notes d'une copie, dont l'identifiant ne se laisse pas imposer avec
certitude.

**Tableau à lignes répétées** (GEN-10). La hauteur minimale de chaque ligne s'estime sur son
texte final (balises d'élément et ordinaires remplacées), à la taille et à la largeur de chaque
cellule (`tableau.hauteur_texte_cellule`). `tableau.planifier_tableau_slides` tasse les lignes
avant de paginer, répartit les lignes entre la diapositive et ses diapositives de suite, de façon
équilibrée (§15.20), et étire leur hauteur dans la limite de `ETIREMENT_MAXIMAL`. Sur chaque
diapositive : les lignes fixes sont supprimées sauf sur la dernière, les lignes d'éléments
insérées sous la ligne modèle (20 au plus par requête), remplies cellule par cellule — une ligne
insérée naît vide —, puis la ligne modèle est supprimée et la hauteur des lignes posée
(`updateTableRowProperties`), lignes fixes comprises quand elles sont tassées. Une ligne trop
haute pour la zone, même seule, n'est pas coupée : un `Avertissement` nomme sa diapositive.

**Grille de cartes** (GEN-11). `grille.planifier_grille` retient la plus petite variante qui
contient la liste — les autres sont supprimées — et la pagine, à cartes égales, sur des copies
de la variante. Sur chaque page : les balises d'une carte sont remplacées **en place**, balise par
balise (le texte inséré à l'intérieur de la balise en prend le style), les cartes en trop
supprimées. La carte d'un élément optionnel est remplacée par une copie de la carte « option »,
déplacée à sa place ; la carte « option » elle-même disparaît.

**Diapositive répétée** (GEN-12). Une copie par élément ; ses balises d'élément sont remplies
par un `replaceAllText` **limité à sa page** — un remplacement global écrirait le premier
élément dans toutes les copies. La taille du texte de chaque cadre est choisie par
`diapositive.planifier_diapositives` sur le texte **final** (balises d'élément et ordinaires
remplacées), et posée par `updateTextStyle` quand elle doit baisser. Un texte qui déborde encore
à la taille minimale n'est pas coupé : la génération aboutit, et un `Avertissement` nomme la
diapositive à reprendre.

**Échéancier** (GEN-13). `echeancier.planifier_echeancier` déduit recettes et jalons des
rattachements des livrables, choisit l'échelle, tasse et pagine les lignes. Sur le modèle :
colonnes de temps insérées ou supprimées, largeur égale qui remplit la zone, unités (et dates)
écrites dans l'en-tête. Sur chaque page : une ligne par phase ou recette, son libellé, ses
cellules colorées de la couleur que la légende donne à son style (une recette suit le style de
sa phase : option pour une option), la hauteur des lignes quand elles sont tassées, et les
jalons — copies des formes de la légende, déplacées sur la fin de leur semaine et au milieu de
leur ligne, à sa hauteur tassée, puis passées au premier plan. Sans recettes, la forme
« milestone validated » de la légende, qui ne marque plus rien, est retirée de chaque page.

**Diapositive et groupe conditionnels** (GEN-14). Fausse, la condition supprime la diapositive
ou le groupe. Une liste qu'une diapositive conditionnelle porte en rendu (répétée, tableau,
grille, échéancier) est facultative : vide, elle retire la diapositive. Toute autre liste vide
refuse la génération (`ElementManquantError`, GEN-04).

**Ligne conditionnelle** (GEN-14), sur le modèle avant toute copie, de la dernière ligne à la
première : retirée, `deleteTableRow` ; gardée, sa marque `{{#if …}}` est retirée du texte de sa
première cellule (`deleteText`). Un tableau à lignes répétées ou d'échéancier n'en porte pas.

**Conditions par élément** (GEN-14, §15.28). Sur une diapositive répétée, un groupe, une ligne
ou un bloc du texte d'une forme dont la condition interroge l'élément est décidé copie par copie
(`DecisionBlocs.retires`) : après la duplication, chaque copie perd ses groupes et lignes
retirés, puis les blocs de son texte (`deleteText` aux indices du modèle, de la fin vers le
début), avant le remplissage de ses balises. Les lignes conditionnelles d'une diapositive
répétée se règlent toutes ainsi, copie par copie, pour que leurs rangs restent ceux du modèle.
Les blocs d'une cellule de ligne modèle se décident ligne par ligne, comme en Docs.

**Pagination et sommaire** (GEN-15), en dernier : la composition a fixé l'ordre des
diapositives. `{{#continued}}` devient « (k/n) » sur les n diapositives nées d'un même modèle,
rien sur une diapositive seule ; `{{#page X}}`, `{{#pages}}` et `{{#appendix_pages}}` reçoivent les
numéros de `sommaire.calculer_sommaire`, une copie gardant la section de son modèle.
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Final

from app.core.constants import ORIGINE_DONNEE_PHASAGE
from app.integrations.docs_slides import DocsSlidesClient, occurrences_remplacees
from app.integrations.docs_slides_requetes import (
    MAX_LIGNES_PAR_INSERTION,
    Requete,
    changer_taille_texte,
    colorer_cellules,
    dupliquer_objet,
    inserer_colonnes_tableau,
    inserer_lignes_tableau,
    inserer_texte,
    mettre_au_premier_plan,
    regler_hauteur_min_lignes,
    regler_largeur_colonnes,
    remplacer_tout_texte,
    supprimer_colonne_tableau,
    supprimer_ligne_tableau,
    supprimer_objet,
    supprimer_texte,
    transformer_element,
)
from app.integrations.docs_slides_structure import EMU_PAR_PT, Transformation
from app.integrations.drive import MIME_PRESENTATION
from app.services.rendus.commun import TOLERANCE, en_emu, longueur_utf16
from app.services.rendus.conditions import DecisionBlocs, decider_analyse
from app.services.rendus.diapositive import (
    PAS_DE_TAILLE,
    TAILLE_MINIMALE_LISIBLE,
    CadreTexte,
    planifier_diapositives,
)
from app.services.rendus.echeancier import (
    NatureJalon,
    NatureLigne,
    PageEcheancier,
    PhaseEcheancier,
    ZoneEcheancier,
    planifier_echeancier,
)
from app.services.rendus.elements import ElementManquantError, FournisseurElements
from app.services.rendus.executeur_docs import cellules_de_l_element, texte_cellule
from app.services.rendus.grille import DiapositiveGrille, PlanGrille, Variante, planifier_grille
from app.services.rendus.marqueurs import (
    LARGEUR_MINIMALE_COLONNE_PT,
    AnalysePresentation,
    CadreRepete,
    CarteGrille,
    EcheancierSlides,
    LigneSlides,
    RepetitionDiapositive,
    TableauSlidesRepete,
    TexteRepete,
    VarianteGrille,
)
from app.services.rendus.sommaire import PageComposee, calculer_sommaire
from app.services.rendus.tableau import (
    DiapositiveTableau,
    ZoneTableau,
    hauteur_texte_cellule,
    planifier_tableau_slides,
)
from app.services.rendus.texte_conditionnel import (
    couper,
    couper_fragments,
    intervalles_api,
    intervalles_retires,
)
from app.services.resolution_balises import MOTIF_BALISE, DonneeManquante

#: `Avertissement.code` d'un texte qui ne tient pas dans son cadre, même à la taille minimale.
CODE_TEXTE_DEBORDE: Final = "texte_deborde"
#: … d'un élément optionnel d'une grille sans carte « option » : il garde le style des autres.
CODE_OPTION_SANS_STYLE: Final = "option_sans_style"
#: … d'un `{{#page X}}` dont la section a été retirée du document (GEN-14) : laissé vide.
CODE_SECTION_RETIREE: Final = "section_retiree"

#: Libellé d'une ligne de recette de l'échéancier, dans sa première colonne (GEN-13).
LIBELLE_RECETTE: Final = "Recette"

#: Comment nommer un élément dans un avertissement : « phase 3 ».
_ELEMENT: Final[Mapping[str, str]] = {
    "phases": "phase",
    "livrables": "livrable",
    "elements_client": "élément à fournir",
    "intervenants": "intervenant",
}


@dataclass(frozen=True, slots=True)
class Avertissement:
    """Ce que la génération signale sans refuser : le document est produit, mais une partie est
    à reprendre à la main (GEN-11, GEN-12, GEN-15)."""

    code: str
    message: str


@dataclass(frozen=True, slots=True)
class ParametresEcheancier:
    """Ce que l'échéancier lit hors des listes : les durées de recette réglées (ADM-04), d'un
    livrable intermédiaire et du livrable final, et la date de signature, origine des semaines
    (MET-06) — `None` tant qu'elle est inconnue —, et le choix de dessiner ou non les lignes de
    recette (`echeancier.planifier_echeancier`)."""

    duree_recette_intermediaire: int
    duree_recette_finale: int
    date_signature: date | None = None
    avec_recettes: bool = True


class BalisesElementNonRemplaceesError(LookupError):
    """Des balises d'élément d'une diapositive répétée que `replaceAllText` n'a trouvées nulle
    part sur une copie : coupées par un changement de mise en forme, elles resteraient en clair.
    Levée après le lot : l'appelant refuse, et la copie part à la corbeille (NFR-06)."""

    def __init__(self, formes: tuple[str, ...]) -> None:
        super().__init__(", ".join(formes))
        self.formes = formes


@dataclass(frozen=True, slots=True)
class CompositionSlides:
    """Les requêtes du lot, et ce que la génération en retient."""

    requetes: tuple[Requete, ...] = ()
    avertissements: tuple[Avertissement, ...] = ()
    #: Rang, dans `requetes`, des `replaceAllText` de balises d'élément qui doivent trouver au
    #: moins une occurrence → texte cherché.
    attendues: Mapping[int, str] = field(default_factory=dict)
    #: Une diapositive, un groupe ou une carte a été retiré : des balises ordinaires sont
    #: parties avec.
    retraits: bool = False
    #: Identifiants des diapositives du document composé, dans l'ordre.
    diapositives: tuple[str, ...] = ()


class _Identifiants:
    """Identifiants imposés aux copies : uniques dans la présentation, acceptés par Slides."""

    def __init__(self, existants: frozenset[str]) -> None:
        self._pris = set(existants)
        self._compteur = itertools.count(1)

    def nouveau(self) -> str:
        while True:
            candidat = f"etic_{next(self._compteur)}"
            if candidat not in self._pris:
                self._pris.add(candidat)
                return candidat


class _Memoire:
    """Le fournisseur, chaque texte demandé une fois : le remplissage et l'estimation de la
    taille lisent les mêmes champs."""

    def __init__(self, fournisseur: FournisseurElements) -> None:
        self._fournisseur = fournisseur
        self._textes: dict[tuple[str, int, str], str] = {}

    def nombre(self, liste: str) -> int:
        return self._fournisseur.nombre(liste)

    def texte(self, liste: str, index: int, champ: str) -> str:
        cle = (liste, index, champ)
        if cle not in self._textes:
            self._textes[cle] = self._fournisseur.texte(liste, index, champ)
        return self._textes[cle]

    def nombre_champ(self, liste: str, index: int, champ: str) -> int:
        return self._fournisseur.nombre_champ(liste, index, champ)

    def liste_vide(self, liste: str) -> None:
        self._fournisseur.liste_vide(liste)

    @property
    def tolerant(self) -> bool:
        return self._fournisseur.tolerant

    def optionnel(self, liste: str, index: int) -> bool:
        return self._fournisseur.optionnel(liste, index)


def _arrondi(taille: float) -> float:
    """Taille ramenée au pas inférieur (`PAS_DE_TAILLE`)."""
    return math.floor(taille / PAS_DE_TAILLE + TOLERANCE) * PAS_DE_TAILLE


def _minimum_ligne(
    cellules: Iterable[tuple[str, float | None, float]], hauteur_modele: float
) -> float:
    """Hauteur minimale d'une ligne de tableau : celle de sa cellule la plus haute, chaque
    texte estimé à la taille de sa cellule (`hauteur_texte_cellule`). Une cellule écrite dont
    la taille est héritée du thème ne s'estime pas : la ligne garde au moins `hauteur_modele`."""
    besoins = [0.0]
    for texte, taille, largeur in cellules:
        if taille:
            besoins.append(hauteur_texte_cellule(texte, largeur, taille))
        elif texte.strip():
            besoins.append(hauteur_modele)
    return max(besoins) or hauteur_modele


def _deplacement(x_emu: float, y_emu: float) -> Transformation:
    """Translation pure : composée (`RELATIVE`) avec celle d'un élément, elle le décale."""
    return Transformation(translation_x_emu=x_emu, translation_y_emu=y_emu)


class _Composition:
    """Le lot en construction, et l'ordre des diapositives qu'il produit — interne."""

    def __init__(
        self,
        analyse: AnalysePresentation,
        fournisseur: _Memoire,
        donnees: Mapping[str, str | None],
        nombres: Mapping[str, int],
        decision: DecisionBlocs,
    ) -> None:
        self.analyse = analyse
        self.fournisseur = fournisseur
        self.donnees = donnees
        self.nombres = nombres
        self.decision = decision
        self.requetes: list[Requete] = []
        self.attendues: dict[int, str] = {}
        #: Diapositives du document composé, dans l'ordre : de quoi numéroter un avertissement.
        self.ordre: list[str] = list(analyse.diapositives)
        #: Copie → diapositive du template dont elle est née (GEN-15 : section, « (k/n) »).
        self.origines: dict[str, str] = {}
        self.debordements: list[tuple[str, str, int]] = []
        #: Diapositives d'un tableau à lignes répétées dont la ligne seule dépasse la zone.
        self.lignes_debordantes: list[tuple[str, str, int]] = []
        self.autres: list[Avertissement] = []
        self.retraits = False
        self.identifiants = _Identifiants(analyse.identifiants)

    def ajouter(self, requete: Requete) -> int:
        self.requetes.append(requete)
        return len(self.requetes) - 1

    def dupliquer(
        self, modele: str, objets: Iterable[str], nombre: int
    ) -> list[tuple[str, dict[str, str]]]:
        """`nombre` pages de la diapositive `modele` : elle-même, puis ses copies, dans l'ordre.

        Chaque copie a ses identifiants imposés, la diapositive et chacun des `objets`. Rend,
        pour chaque page, son identifiant et la correspondance `{objet du modèle: objet de la
        page}` — l'identité pour le modèle."""
        objets = tuple(objets)
        copies = [
            (self.identifiants.nouveau(), {objet: self.identifiants.nouveau() for objet in objets})
            for _ in range(nombre - 1)
        ]
        for page, imposes in reversed(copies):
            self.ajouter(dupliquer_objet(modele, {modele: page, **imposes}))
            self.origines[page] = modele
        rang = self.ordre.index(modele) + 1
        self.ordre[rang:rang] = [page for page, _ in copies]
        return [(modele, {objet: objet for objet in objets}), *copies]

    def remplir_en_place(
        self, objet: str, debut: int, fin: int, liste: str, index: int, champ: str
    ) -> None:
        """Remplace la balise `[debut, fin[` d'une forme par la valeur du champ. Le texte est
        inséré **à l'intérieur** de la balise, après sa première accolade, puis la balise est
        retirée de part et d'autre : la valeur prend son style, que Slides donne au texte inséré
        d'après le fragment où il tombe ou celui qui le précède."""
        valeur = self.fournisseur.texte(liste, index, champ)
        if not valeur:
            self.ajouter(supprimer_texte(objet, debut=debut, fin=fin))
            return
        longueur = longueur_utf16(valeur)
        self.ajouter(inserer_texte(objet, valeur, rang=debut + 1))
        self.ajouter(supprimer_texte(objet, debut=debut + 1 + longueur, fin=fin + longueur))
        self.ajouter(supprimer_texte(objet, debut=debut, fin=debut + 1))

    # ------------------------------------------------------------------ tableau (GEN-10)

    def tableau(self, tableau: TableauSlidesRepete) -> None:
        nombre = self.nombres[tableau.liste]
        if nombre == 0:
            self.fournisseur.liste_vide(tableau.liste)
            return
        zone, minimums = self._hauteurs_tableau(tableau, nombre)
        plan = planifier_tableau_slides(zone, nombre, minimums)
        self.ajouter(supprimer_objet(tableau.zone_objet))
        pages = self.dupliquer(tableau.diapositive, [tableau.tableau], len(plan.diapositives))
        for (page, objets), diapositive in zip(pages, plan.diapositives, strict=True):
            self._remplir_tableau(tableau, objets[tableau.tableau], diapositive)
            if diapositive.deborde:
                self.lignes_debordantes.append((page, tableau.liste, diapositive.premier_element))
        noms = {bloc.nom for cellule in tableau.blocs for bloc in cellule}
        if any(noms & self.decision.retires(tableau.liste, index) for index in range(nombre)):
            self.retraits = True

    def _resoudre(self, texte: str) -> str:
        """Les balises ordinaires d'un texte remplacées par leur valeur, que le
        `replaceAllText` final écrira : c'est ce texte dont la place s'estime."""

        def valeur(trouve: re.Match[str]) -> str:
            remplacee = self.donnees.get(trouve.group(1))
            return trouve.group(0) if remplacee is None else remplacee

        return MOTIF_BALISE.sub(valeur, texte)

    def _hauteurs_tableau(
        self, tableau: TableauSlidesRepete, nombre: int
    ) -> tuple[ZoneTableau, tuple[float, ...] | None]:
        """La zone avec le minimum de chaque ligne fixe, et le minimum de la ligne de chaque
        élément, estimés sur leur texte final (GEN-10). Sans largeur des colonnes, rien ne
        s'estime : les lignes gardent la hauteur du modèle."""
        zone = tableau.zone
        if not tableau.largeurs:
            return zone, None
        modele = zone.hauteur_ligne_modele
        minimums_fixes = tuple(
            min(
                hauteur,
                _minimum_ligne(
                    ((self._resoudre(c.texte), c.taille, c.largeur) for c in cellules), hauteur
                ),
            )
            for cellules, hauteur in zip(
                tableau.cellules_fixes, zone.hauteurs_lignes_fixes, strict=True
            )
        )
        minimums = []
        for index in range(nombre):
            cellules = cellules_de_l_element(
                tableau.cellules, tableau.blocs, self.decision.retires(tableau.liste, index)
            )
            textes = (
                self._resoudre(texte_cellule(texte, tableau.liste, index, self.fournisseur))
                for texte in cellules
            )
            minimums.append(
                _minimum_ligne(zip(textes, tableau.tailles, tableau.largeurs, strict=True), modele)
            )
        return replace(zone, minimums_lignes_fixes=minimums_fixes), tuple(minimums)

    def _inserer_lignes(self, objet: str, modele: int, nombre: int) -> None:
        """`nombre` lignes sous la ligne modèle, par paquets de `MAX_LIGNES_PAR_INSERTION`."""
        while nombre:
            paquet = min(nombre, MAX_LIGNES_PAR_INSERTION)
            self.ajouter(inserer_lignes_tableau(objet, modele, nombre=paquet))
            nombre -= paquet

    def _ecrire_cellule(
        self, objet: str, cellule: tuple[int, int], texte: str, taille: float | None
    ) -> None:
        if not texte:
            return
        self.ajouter(inserer_texte(objet, texte, cellule=cellule))
        if taille:
            self.ajouter(changer_taille_texte(objet, taille, cellule=cellule))

    def _remplir_tableau(
        self, tableau: TableauSlidesRepete, objet: str, diapositive: DiapositiveTableau
    ) -> None:
        modele = tableau.ligne_modele
        if not diapositive.avec_lignes_fixes:
            for rang in reversed(tableau.lignes_fixes):
                self.ajouter(supprimer_ligne_tableau(objet, rang))
        self._inserer_lignes(objet, modele, diapositive.nombre_elements)
        for decalage, index in enumerate(diapositive.elements):
            cellules = cellules_de_l_element(
                tableau.cellules, tableau.blocs, self.decision.retires(tableau.liste, index)
            )
            for colonne, (texte_modele, taille) in enumerate(
                zip(cellules, tableau.tailles, strict=True)
            ):
                texte = texte_cellule(texte_modele, tableau.liste, index, self.fournisseur)
                self._ecrire_cellule(objet, (modele + 1 + decalage, colonne), texte, taille)
        self.ajouter(supprimer_ligne_tableau(objet, modele))
        # Les lignes d'éléments prennent la hauteur du plan ; les lignes fixes ne changent que
        # tassées. Une requête par hauteur.
        hauteurs: dict[int, list[int]] = {}
        for decalage, hauteur in enumerate(diapositive.hauteurs_lignes):
            hauteurs.setdefault(en_emu(hauteur), []).append(modele + decalage)
        if diapositive.avec_lignes_fixes:
            fin = modele + diapositive.nombre_elements
            for decalage, (hauteur, au_modele) in enumerate(
                zip(
                    diapositive.hauteurs_lignes_fixes,
                    tableau.zone.hauteurs_lignes_fixes,
                    strict=True,
                )
            ):
                if hauteur < au_modele - TOLERANCE:
                    hauteurs.setdefault(en_emu(hauteur), []).append(fin + decalage)
        for hauteur_emu, lignes in hauteurs.items():
            self.ajouter(regler_hauteur_min_lignes(objet, hauteur_emu, lignes=lignes))

    # ------------------------------------------------------------------ grille (GEN-11)

    def grille(
        self, liste: str, variante: VarianteGrille, plan: PlanGrille, groupes_retires: set[str]
    ) -> None:
        vivants = [
            objet
            for objet, groupes in variante.objets
            if objet not in groupes_retires and not groupes & groupes_retires
        ]
        pages = self.dupliquer(variante.diapositive, vivants, len(plan.diapositives))
        for page, (_, correspondance) in zip(plan.diapositives, pages, strict=True):
            self._remplir_grille(liste, variante, page, correspondance, groupes_retires)
        self.retraits = True

    def _remplir_grille(
        self,
        liste: str,
        variante: VarianteGrille,
        page: DiapositiveGrille,
        objets: Mapping[str, str],
        groupes_retires: set[str],
    ) -> None:
        option = variante.option
        for position, carte_plan in enumerate(page.cartes):
            carte = variante.cartes[position]
            if not carte_plan.option:
                self._remplir_carte(carte, objets, liste, carte_plan.element, groupes_retires)
                continue
            if option is None:
                self.autres.append(
                    Avertissement(
                        code=CODE_OPTION_SANS_STYLE,
                        message=(
                            f"La grille n'a pas de carte « option » : la "
                            f"{_ELEMENT.get(liste, liste)} {carte_plan.element + 1}, "
                            "optionnelle, y a le style des autres cartes."
                        ),
                    )
                )
                self._remplir_carte(carte, objets, liste, carte_plan.element, groupes_retires)
                continue
            copie = {
                objets[objet]: self.identifiants.nouveau()
                for objet in option.objets
                if objet in objets
            }
            self.ajouter(dupliquer_objet(objets[option.groupe], copie))
            self.ajouter(
                transformer_element(
                    copie[objets[option.groupe]],
                    _deplacement(carte.x_emu - option.x_emu, carte.y_emu - option.y_emu),
                    relative=True,
                )
            )
            self.ajouter(supprimer_objet(objets[carte.groupe]))
            self._remplir_carte(
                option,
                {objet: copie[objets[objet]] for objet in option.objets if objet in objets},
                liste,
                carte_plan.element,
                groupes_retires,
            )
        for position in page.cartes_supprimees:
            self.ajouter(supprimer_objet(objets[variante.cartes[position].groupe]))
        if option is not None:
            self.ajouter(supprimer_objet(objets[option.groupe]))

    def _remplir_carte(
        self,
        carte: CarteGrille,
        objets: Mapping[str, str],
        liste: str,
        index: int,
        groupes_retires: set[str],
    ) -> None:
        """Les balises d'une carte, de la dernière à la première de chaque forme : un
        remplacement ne décale que ce qui le suit."""
        for texte in carte.textes:
            if texte.groupes & groupes_retires:
                continue
            for occurrence in reversed(texte.occurrences):
                self.remplir_en_place(
                    objets[texte.object_id],
                    occurrence.debut,
                    occurrence.fin,
                    liste,
                    index,
                    occurrence.champ,
                )

    # ------------------------------------------------------------------ répétée (GEN-12)

    def repetition(self, repetition: RepetitionDiapositive, groupes_retires: set[str]) -> None:
        """Une copie par élément ; sur chacune, dans cet ordre : groupes et lignes retirés pour
        son élément, blocs du texte coupés (`deleteText`, indices du modèle, de la fin vers le
        début), balises d'élément remplies, taille du texte. `groupes_retires` : les groupes
        retirés du modèle avant sa duplication, par une condition sur tout le document."""
        liste = repetition.liste
        nombre = self.nombres[liste]
        if nombre == 0:
            self.fournisseur.liste_vide(liste)
            return
        diapositive = repetition.diapositive
        groupes = [
            g
            for g in self.analyse.groupes
            if g.diapositive == diapositive
            and g.element is not None
            and not g.parents & groupes_retires
        ]
        lignes = [
            ligne
            for ligne in self.analyse.lignes
            if ligne.diapositive == diapositive and not ligne.groupes & groupes_retires
        ]
        cadres = [c for c in repetition.cadres if not c.groupes & groupes_retires]
        textes = [t for t in repetition.textes if not t.groupes & groupes_retires]
        objets = dict.fromkeys(
            [
                *(c.object_id for c in cadres),
                *(t.object_id for t in textes),
                *(g.groupe for g in groupes),
                *(ligne.tableau for ligne in lignes),
            ]
        )
        pages = self.dupliquer(diapositive, objets, nombre)
        absents_par_page: list[frozenset[str]] = []
        for index, (page, imposes) in enumerate(pages):
            retires = self.decision.retires(liste, index)
            absents = frozenset(groupes_retires) | {g.groupe for g in groupes if g.nom in retires}
            for groupe in groupes:
                if groupe.groupe in absents and not groupe.parents & absents:
                    self.ajouter(supprimer_objet(imposes[groupe.groupe]))
                    self.retraits = True
            self._lignes_de_la_copie(lignes, imposes, retires, absents)
            for texte in textes:
                if not texte.groupes & absents:
                    self._couper_blocs(texte, imposes[texte.object_id], retires)
            unites = absents | retires
            for balise in repetition.balises:
                if all(groupes_balise & unites for groupes_balise in balise.groupes):
                    # Toutes ses occurrences sont parties : ni lue, ni exigée (GEN-04).
                    continue
                valeur = self.fournisseur.texte(liste, index, balise.champ)
                rang = self.ajouter(remplacer_tout_texte(balise.forme, valeur, pages=[page]))
                self.attendues[rang] = balise.forme
            absents_par_page.append(unites)
        self._ajuster_tailles(liste, cadres, textes, pages, absents_par_page)

    def _lignes_de_la_copie(
        self,
        lignes: list[LigneSlides],
        imposes: Mapping[str, str],
        retires: frozenset[str],
        absents: frozenset[str],
    ) -> None:
        """Les lignes conditionnelles d'une copie, de la dernière à la première de chaque
        tableau : retirées, ou gardées sans leur marque."""
        for ligne in sorted(lignes, key=lambda ligne: (ligne.tableau, -ligne.ligne)):
            if ligne.groupes & absents:
                continue
            tableau = imposes[ligne.tableau]
            if ligne.nom in retires:
                self.ajouter(supprimer_ligne_tableau(tableau, ligne.ligne))
                self.retraits = True
            else:
                self.ajouter(
                    supprimer_texte(
                        tableau, cellule=(ligne.ligne, 0), debut=ligne.debut, fin=ligne.fin
                    )
                )

    def _couper_blocs(self, texte: TexteRepete, objet: str, retires: frozenset[str]) -> None:
        """Les blocs du texte d'une forme, pour l'élément de la copie : retirés entiers, ou
        gardés sans leurs marques — de la fin vers le début, avant toute autre écriture."""
        intervalles = intervalles_retires(texte.texte.texte, texte.blocs, retires)
        for debut, fin in reversed(intervalles_api(texte.texte, intervalles)):
            self.ajouter(supprimer_texte(objet, debut=debut, fin=fin))
        if any(bloc.nom in retires for bloc in texte.blocs):
            self.retraits = True

    def _texte_final(
        self, modele: str, liste: str, index: int, intervalles: tuple[tuple[int, int], ...]
    ) -> str:
        """Le texte d'un cadre tel que le lecteur le verra : blocs retirés coupés, balises
        d'élément et ordinaires remplacées — c'est lui dont la place s'estime."""
        texte = texte_cellule(couper(modele, intervalles), liste, index, self.fournisseur)
        return self._resoudre(texte).removesuffix("\n")

    def _ajuster_tailles(
        self,
        liste: str,
        cadres: list[CadreRepete],
        textes: list[TexteRepete],
        pages: list[tuple[str, dict[str, str]]],
        absents_par_page: list[frozenset[str]],
    ) -> None:
        mesurables = {c.object_id: c for c in cadres if c.taille_modele}
        if not mesurables:
            return
        blocs = {t.object_id: t.blocs for t in textes}
        coupes = [
            {
                objet: intervalles_retires(c.texte.texte, blocs.get(objet, ()), absents)
                for objet, c in mesurables.items()
            }
            for absents in absents_par_page
        ]
        plan = planifier_diapositives(
            {
                objet: CadreTexte(c.largeur_pt, c.hauteur_pt, c.taille_modele or 0.0)
                for objet, c in mesurables.items()
            },
            [
                {
                    objet: self._texte_final(c.texte.texte, liste, index, coupes[index][objet])
                    for objet, c in mesurables.items()
                    # Un cadre retiré de la copie avec son groupe n'est pas ajusté.
                    if not c.groupes & absents_par_page[index]
                }
                for index in range(len(pages))
            ],
        )
        for diapositive in plan.diapositives:
            page, imposes = pages[diapositive.element]
            for texte in diapositive.textes:
                cadre = mesurables[texte.cadre]
                self._poser_taille(
                    cadre,
                    imposes[cadre.object_id],
                    texte.choix.taille,
                    liste,
                    diapositive.element,
                    coupes[diapositive.element][cadre.object_id],
                )
            if diapositive.a_reprendre:
                self.debordements.append((page, liste, diapositive.element))

    def _poser_taille(
        self,
        cadre: CadreRepete,
        objet: str,
        taille: float,
        liste: str,
        index: int,
        intervalles: tuple[tuple[int, int], ...] = (),
    ) -> None:
        """La taille choisie sur le texte de la copie : d'une requête si le cadre n'a qu'une
        taille ; sinon fragment par fragment, au prorata, pour garder la hiérarchie du modèle
        (un titre reste plus grand que son texte). `intervalles` : les blocs du texte retirés de
        la copie, déjà coupés de la forme."""
        modele = cadre.taille_modele or taille
        if taille >= modele - TOLERANCE:
            return
        tailles = {f.taille_police_pt for f in cadre.texte.fragments if f.taille_police_pt}
        if len(tailles) == 1:
            self.ajouter(changer_taille_texte(objet, taille))
            return
        rapport = taille / modele
        decalage = 0
        coupes = couper_fragments([f.contenu for f in cadre.texte.fragments], intervalles)
        for fragment, coupe in zip(cadre.texte.fragments, coupes, strict=True):
            contenu = texte_cellule(coupe, liste, index, self.fournisseur)
            debut = fragment.debut + decalage
            longueur = longueur_utf16(contenu)
            decalage += longueur - longueur_utf16(fragment.contenu)
            if not fragment.taille_police_pt or not contenu:
                continue
            nouvelle = max(
                min(TAILLE_MINIMALE_LISIBLE, fragment.taille_police_pt),
                _arrondi(fragment.taille_police_pt * rapport),
            )
            self.ajouter(changer_taille_texte(objet, nouvelle, debut=debut, fin=debut + longueur))

    # ------------------------------------------------------------------ échéancier (GEN-13)

    def echeancier(self, echeancier: EcheancierSlides, parametres: ParametresEcheancier) -> None:
        nombre = self.nombres["phases"]
        if nombre == 0:
            self.fournisseur.liste_vide("phases")
            return
        try:
            phases = [
                PhaseEcheancier(
                    numero=int(self.fournisseur.texte("phases", index, "numero")),
                    semaine_debut=int(self.fournisseur.texte("phases", index, "semaine_debut")),
                    semaine_fin=int(self.fournisseur.texte("phases", index, "semaine_fin")),
                    optionnelle=self.fournisseur.optionnel("phases", index),
                )
                for index in range(nombre)
            ]
            rangs = {phase.numero: index for index, phase in enumerate(phases)}
            rattachements = [
                self._phase_du_livrable(index, rangs) for index in range(self.nombres["livrables"])
            ]
        except ValueError:
            # Seul le fournisseur tolérant rend une balise à la place d'un nombre — déjà relevée :
            # l'échéancier ne se dessine pas, sa diapositive reste celle du template.
            if not self.fournisseur.tolerant:
                raise
            return
        plan = planifier_echeancier(
            phases,
            rattachements,
            self._zone_echeancier(echeancier, nombre),
            duree_recette_intermediaire=parametres.duree_recette_intermediaire,
            duree_recette_finale=parametres.duree_recette_finale,
            date_signature=parametres.date_signature,
            avec_recettes=parametres.avec_recettes,
        )
        tableau = echeancier.tableau
        premiere = echeancier.colonnes_libelle
        # Le plan garantit au moins 32 pt par colonne ; l'arrondi en EMU ne doit pas passer
        # sous le minimum de Slides quand la zone en tient juste un multiple.
        largeur = max(
            math.floor(echeancier.zone.largeur / len(plan.colonnes) * EMU_PAR_PT),
            en_emu(LARGEUR_MINIMALE_COLONNE_PT),
        )
        self.ajouter(supprimer_objet(echeancier.zone_objet))
        self._colonnes_de_temps(echeancier, len(plan.colonnes), largeur)
        entete = echeancier.ligne_modele - 1
        for colonne in plan.colonnes:
            cellule = (entete, premiere + colonne.rang)
            if cellule[1] in echeancier.entetes_ecrites:
                self.ajouter(supprimer_texte(tableau, cellule=cellule))
            date_debut = "" if colonne.date_debut is None else f"\n{colonne.date_debut:%d/%m}"
            self._ecrire_cellule(
                tableau, cellule, colonne.libelle + date_debut, echeancier.taille_entete
            )
        legendes = [jalon.object_id for jalon in echeancier.jalons.values()]
        pages = self.dupliquer(echeancier.diapositive, (tableau, *legendes), len(plan.pages))
        valide = echeancier.jalons.get(NatureJalon.VALIDE)
        for page, (_, objets) in zip(plan.pages, pages, strict=True):
            self._lignes_echeancier(echeancier, page, objets, rangs, largeur)
            if not parametres.avec_recettes and valide is not None:
                self.ajouter(supprimer_objet(objets[valide.object_id]))

    def _zone_echeancier(self, echeancier: EcheancierSlides, nombre: int) -> ZoneEcheancier:
        """La zone de l'échéancier, la hauteur minimale d'une ligne tassée relevée à celle du
        libellé de phase le plus haut, estimé sur son texte final : un libellé qui passe à la
        ligne ne se tasse pas sur une seule (GEN-13)."""
        zone = echeancier.zone
        if zone.hauteur_ligne_minimale is None or zone.hauteur_ligne_modele is None:
            return zone
        if len(echeancier.largeurs_libelle) != len(echeancier.cellules):
            return zone
        plus_haute = max(
            _minimum_ligne(
                zip(
                    (
                        self._resoudre(texte_cellule(texte, "phases", index, self.fournisseur))
                        for texte in echeancier.cellules
                    ),
                    echeancier.tailles,
                    echeancier.largeurs_libelle,
                    strict=True,
                ),
                zone.hauteur_ligne_modele,
            )
            for index in range(nombre)
        )
        return replace(zone, hauteur_ligne_minimale=max(zone.hauteur_ligne_minimale, plus_haute))

    def _phase_du_livrable(self, index: int, rangs: Mapping[int, int]) -> int:
        """Numéro de la phase qui produit le livrable (GEN-16). Un livrable sans phase, ou
        rattaché à une phase que l'étude n'a pas, refuse toute génération (§15.23)."""
        # Garde-fou, jamais atteint : MET-10 refuse avant la copie, l'incohérence de phasage
        # (`coherence_json.controles_rattachement_en_echec`) ; sans phase, l'échéancier a déjà
        # refusé (`manquante("phases")`).
        numero = int(self.fournisseur.texte("livrables", index, "phase"))
        if numero not in rangs:
            raise ElementManquantError(
                DonneeManquante(
                    cle="livrable.phase",
                    source=f"livrables[{index + 1}].phase",
                    libelle=f"Livrable - phase n° {index + 1}",
                    origine=ORIGINE_DONNEE_PHASAGE,
                    message=(
                        f"Le livrable n° {index + 1} est rattaché à la phase {numero}, que "
                        "l'étude n'a pas : rattachez-le à l'une de ses phases."
                    ),
                )
            )
        return numero

    def _colonnes_de_temps(self, echeancier: EcheancierSlides, nombre: int, largeur: int) -> None:
        """Autant de colonnes de temps que l'échelle en demande, de même largeur. Les colonnes
        ajoutées prennent le style de la dernière ; les colonnes en trop partent par la fin."""
        tableau = echeancier.tableau
        derniere = echeancier.nb_colonnes - 1
        ajoutees = nombre - (echeancier.nb_colonnes - echeancier.colonnes_libelle)
        while ajoutees > 0:
            paquet = min(ajoutees, MAX_LIGNES_PAR_INSERTION)
            self.ajouter(inserer_colonnes_tableau(tableau, derniere, nombre=paquet))
            ajoutees -= paquet
        for colonne in range(derniere, echeancier.colonnes_libelle + nombre - 1, -1):
            self.ajouter(supprimer_colonne_tableau(tableau, colonne))
        premiere = echeancier.colonnes_libelle
        self.ajouter(
            regler_largeur_colonnes(tableau, largeur, colonnes=range(premiere, premiere + nombre))
        )

    def _lignes_echeancier(
        self,
        echeancier: EcheancierSlides,
        page: PageEcheancier,
        objets: Mapping[str, str],
        rangs: Mapping[int, int],
        largeur: int,
    ) -> None:
        tableau = objets[echeancier.tableau]
        modele = echeancier.ligne_modele
        self._inserer_lignes(tableau, modele, len(page.lignes))
        for decalage, ligne in enumerate(page.lignes):
            rang = modele + 1 + decalage
            if ligne.nature is NatureLigne.PHASE:
                index = rangs[ligne.numero_phase]
                for colonne, (texte_modele, taille) in enumerate(
                    zip(echeancier.cellules, echeancier.tailles, strict=True)
                ):
                    texte = texte_cellule(texte_modele, "phases", index, self.fournisseur)
                    self._ecrire_cellule(tableau, (rang, colonne), texte, taille)
            else:
                self._ecrire_cellule(tableau, (rang, 0), LIBELLE_RECETTE, echeancier.tailles[0])
            self.ajouter(
                colorer_cellules(
                    tableau,
                    echeancier.couleurs[ligne.style],
                    ligne=rang,
                    colonne=echeancier.colonnes_libelle + ligne.colonne_debut,
                    nb_colonnes=ligne.colonne_fin - ligne.colonne_debut + 1,
                )
            )
        self.ajouter(supprimer_ligne_tableau(tableau, modele))
        # Lignes tassées pour tenir dans la zone : toutes à la même hauteur, sur laquelle les
        # jalons se placent.
        hauteur_ligne = echeancier.hauteur_ligne_emu
        if page.hauteur_ligne is not None:
            hauteur_ligne = en_emu(page.hauteur_ligne)
            lignes = range(modele, modele + len(page.lignes))
            self.ajouter(regler_hauteur_min_lignes(tableau, hauteur_ligne, lignes=lignes))
        jalons: list[str] = []
        for decalage, ligne in enumerate(page.lignes):
            if ligne.jalon is None:
                continue
            legende = echeancier.jalons[ligne.jalon.nature]
            source = objets[legende.object_id]
            copie = self.identifiants.nouveau()
            self.ajouter(dupliquer_objet(source, {source: copie}))
            x = echeancier.x_temps_emu + (ligne.jalon.colonne + ligne.jalon.position) * largeur
            y = echeancier.y_lignes_emu + (decalage + 0.5) * hauteur_ligne
            self.ajouter(
                transformer_element(
                    copie,
                    _deplacement(x - legende.centre_x_emu, y - legende.centre_y_emu),
                    relative=True,
                )
            )
            jalons.append(copie)
        if jalons:
            self.ajouter(mettre_au_premier_plan(jalons))

    # ------------------------------------------------------------------ pagination (GEN-15)

    def paginer(self, analyse: AnalysePresentation) -> None:
        """Les balises de pagination, sur l'ordre final des diapositives."""
        origine = [self.origines.get(page, page) for page in self.ordre]
        suites = dict.fromkeys(
            (b.diapositive, b.forme) for b in analyse.paginations if b.nom == "continued"
        )
        for diapositive, forme in suites:
            pages = [page for page, o in zip(self.ordre, origine, strict=True) if o == diapositive]
            for numero, page in enumerate(pages, start=1):
                mention = f"({numero}/{len(pages)})" if len(pages) > 1 else ""
                self.ajouter(remplacer_tout_texte(forme, mention, pages=[page]))

        sections: dict[str, str] = {}
        annexes: set[str] = set()
        for directive in analyse.directives:
            if directive.objet is not None:
                continue
            if directive.directive.nom == "section":
                sections.setdefault(directive.diapositive, directive.directive.parametre)
            elif directive.directive.nom == "appendix":
                annexes.add(directive.diapositive)
        sommaire = calculer_sommaire(
            [PageComposee(section=sections.get(o), annexe=o in annexes) for o in origine]
        )
        valeurs: dict[str, str] = {}
        for balise in analyse.paginations:
            if balise.nom == "pages":
                valeurs[balise.forme] = str(sommaire.total_pages)
            elif balise.nom == "appendix_pages":
                valeurs[balise.forme] = str(sommaire.pages_annexe)
            elif balise.nom == "page" and balise.forme not in valeurs:
                numero = sommaire.numero(balise.parametre)
                valeurs[balise.forme] = "" if numero is None else str(numero)
                if numero is None:
                    self.autres.append(
                        Avertissement(
                            code=CODE_SECTION_RETIREE,
                            message=(
                                f"Le sommaire renvoie à la section « {balise.parametre} », "
                                "retirée du document : son numéro est laissé vide, reprenez "
                                "le sommaire à la main."
                            ),
                        )
                    )
        for forme, valeur in valeurs.items():
            self.ajouter(remplacer_tout_texte(forme, valeur))

    def avertissements(self) -> tuple[Avertissement, ...]:
        debordements = [
            Avertissement(
                code=CODE_TEXTE_DEBORDE,
                message=(
                    f"Diapositive {self.ordre.index(page) + 1} "
                    f"({_ELEMENT.get(liste, liste)} {index + 1}) : le texte ne tient pas dans "
                    f"son cadre, même à {TAILLE_MINIMALE_LISIBLE:g} pt. Il n'est pas coupé : "
                    "reprenez cette diapositive à la main."
                ),
            )
            for page, liste, index in self.debordements
        ]
        lignes = [
            Avertissement(
                code=CODE_TEXTE_DEBORDE,
                message=(
                    f"Diapositive {self.ordre.index(page) + 1} "
                    f"({_ELEMENT.get(liste, liste)} {index + 1}) : la ligne du tableau ne tient "
                    "pas dans sa zone, même seule. Elle n'est pas coupée : reprenez cette "
                    "diapositive à la main."
                ),
            )
            for page, liste, index in self.lignes_debordantes
        ]
        return tuple(debordements + lignes + self.autres)


def _plans_grilles(
    analyse: AnalysePresentation,
    memoire: _Memoire,
    nombres: Mapping[str, int],
    retirees: set[str],
) -> tuple[dict[str, tuple[str, VarianteGrille, PlanGrille]], set[str]]:
    """Pour chaque grille, la variante retenue (par sa diapositive) et son plan ; et les
    variantes à supprimer. Une variante retirée par sa condition (GEN-14) n'est pas candidate.
    Fournisseur `tolerant` : la grille d'une liste vide garde ses variantes telles quelles."""
    plans: dict[str, tuple[str, VarianteGrille, PlanGrille]] = {}
    supprimees: set[str] = set()
    for grille in analyse.grilles:
        variantes = {v.diapositive: v for v in grille.variantes if v.diapositive not in retirees}
        if not variantes:
            continue
        nombre = nombres[grille.liste]
        if nombre == 0:
            memoire.liste_vide(grille.liste)
            continue
        plan = planifier_grille(
            [Variante(nom, len(v.cartes)) for nom, v in variantes.items()],
            [memoire.optionnel(grille.liste, index) for index in range(nombre)],
        )
        choisie = plan.diapositives[0].variante
        plans[choisie] = (grille.liste, variantes[choisie], plan)
        supprimees.update(plan.variantes_supprimees)
    return plans, supprimees


def requetes_slides(
    analyse: AnalysePresentation,
    fournisseur: FournisseurElements,
    donnees: Mapping[str, str | None],
    parametres: ParametresEcheancier,
) -> CompositionSlides:
    """Le lot qui compose un Google Slides, diapositive après diapositive, puis sa pagination
    (GEN-10 à GEN-15).

    Fournisseur `tolerant` : comme pour l'exécuteur Docs (génération forcée) — une condition
    indécidable garde son bloc, le modèle d'une liste vide ou illisible reste tel quel, et un
    échéancier dont une semaine manque ne se dessine pas.

    `donnees` : valeurs imprimées des balises ordinaires (la résolution), que les conditions
    `is` interrogent et que l'estimation de la place d'un texte remplace. `parametres` : ce que
    l'échéancier lit hors des listes, les réglages compris. Lève `ElementManquantError` (liste
    obligatoire vide, élément sans valeur requise, livrable sans phase d'un échéancier) et
    `DonneeConditionManquanteError` (condition sur une donnée absente), comme l'exécuteur Docs.

    `ValueError` sur une analyse qui porte des constats : un template mal formé est refusé
    avant la copie, il n'arrive jamais ici.
    """
    memoire = _Memoire(fournisseur)
    nombres, decision = decider_analyse(
        analyse, memoire, donnees, tolerer_indecidables=memoire.tolerant
    )
    supprimes = set(decision.supprimes)
    diapositives_retirees = {c.diapositive for c in analyse.conditions if c.nom in supprimes}
    groupes_retires = {g.groupe for g in analyse.groupes if g.nom in supprimes}
    lignes_retirees = {ligne.nom for ligne in analyse.lignes if ligne.nom in supprimes}
    grilles, variantes_retirees = _plans_grilles(analyse, memoire, nombres, diapositives_retirees)
    repetees = {r.diapositive for r in analyse.repetitions}

    composition = _Composition(analyse, memoire, donnees, nombres, decision)
    for diapositive in analyse.diapositives:
        if diapositive in diapositives_retirees or diapositive in variantes_retirees:
            composition.ajouter(supprimer_objet(diapositive))
            composition.ordre.remove(diapositive)
            continue
        for note in reversed([n for n in analyse.notes if n.diapositive == diapositive]):
            composition.ajouter(supprimer_texte(note.notes, debut=note.debut, fin=note.fin))
        retires = dict.fromkeys(
            g.groupe
            for g in analyse.groupes
            if g.diapositive == diapositive
            and g.groupe in groupes_retires
            and not g.parents & groupes_retires
        )
        for groupe in retires:
            composition.ajouter(supprimer_objet(groupe))
        # Lignes conditionnelles, sur le modèle avant toute copie, de la dernière à la première ;
        # celles d'une diapositive répétée, copie par copie (`_Composition.repetition`). Celles
        # d'un tableau parti avec son groupe ne se touchent plus.
        for ligne in sorted(
            (
                ligne
                for ligne in analyse.lignes
                if ligne.diapositive == diapositive
                and diapositive not in repetees
                and not ligne.groupes & groupes_retires
            ),
            key=lambda ligne: (ligne.tableau, -ligne.ligne),
        ):
            if ligne.nom in lignes_retirees:
                composition.ajouter(supprimer_ligne_tableau(ligne.tableau, ligne.ligne))
            else:
                composition.ajouter(
                    supprimer_texte(
                        ligne.tableau, cellule=(ligne.ligne, 0), debut=ligne.debut, fin=ligne.fin
                    )
                )
        tableau = next((t for t in analyse.tableaux if t.diapositive == diapositive), None)
        repetition = next((r for r in analyse.repetitions if r.diapositive == diapositive), None)
        echeancier = next((e for e in analyse.echeanciers if e.diapositive == diapositive), None)
        if tableau is not None:
            composition.tableau(tableau)
        elif repetition is not None:
            composition.repetition(repetition, groupes_retires)
        elif diapositive in grilles:
            composition.grille(*grilles[diapositive], groupes_retires)
        elif echeancier is not None:
            composition.echeancier(echeancier, parametres)
    composition.paginer(analyse)
    return CompositionSlides(
        requetes=tuple(composition.requetes),
        avertissements=composition.avertissements(),
        attendues=composition.attendues,
        retraits=bool(
            diapositives_retirees
            or groupes_retires
            or variantes_retirees
            or lignes_retirees
            or composition.retraits
        ),
        diapositives=tuple(composition.ordre),
    )


async def composer_slides(
    client: DocsSlidesClient,
    *,
    file_id: str,
    analyse: AnalysePresentation,
    fournisseur: FournisseurElements,
    donnees: Mapping[str, str | None],
    parametres: ParametresEcheancier,
) -> CompositionSlides:
    """Compose la copie d'un Google Slides en **un** `batchUpdate` (GEN-09, NFR-10).

    Toutes les valeurs sont lues **avant** l'envoi (`requetes_slides`) : un élément manquant
    refuse sans qu'aucune requête ne parte. Un lot refusé par Google ne laisse rien
    (atomicité) ; l'appelant met de toute façon la copie à la corbeille (NFR-06).

    `BalisesElementNonRemplaceesError` si une balise d'élément d'une copie n'a été trouvée
    nulle part — l'occurrence d'un `replaceAllText` limité à sa page le dit.
    """
    composition = requetes_slides(analyse, fournisseur, donnees, parametres)
    if not composition.requetes:
        return composition
    reponses = await client.appliquer(
        file_id=file_id, mime_type=MIME_PRESENTATION, requetes=composition.requetes
    )
    perdues = sorted(
        {
            forme
            for rang, forme in composition.attendues.items()
            if not occurrences_remplacees(reponses[rang])
        }
    )
    if perdues:
        raise BalisesElementNonRemplaceesError(tuple(perdues))
    return composition
