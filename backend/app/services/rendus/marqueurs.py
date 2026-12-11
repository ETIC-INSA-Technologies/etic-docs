"""Marqueurs du template : repérer les rendus et contrôler le template (GEN-09 à GEN-15).

Le guide à l'usage de qui prépare un template est `docs/templates/GUIDE_MARQUEURS.md` ; ce module
en est la lecture par le code. Il part de la structure lue (`DocsSlidesClient.lire_structure`) et
rend une description typée, **sans appel ni état** :

- **Docs** (`analyser_document`) — les **tableaux à lignes répétées**, reconnus à leur **ligne
  modèle** (la ligne qui porte des balises d'élément, `{{livrable.nom}}`), et les **blocs
  conditionnels**, encadrés de `{{#if <condition>}}` et `{{/if}}`, chacun seul dans son
  paragraphe du corps, ou tous deux dans le texte d'un même paragraphe (`ParagrapheABlocs`,
  autour de quelques mots ou d'une phrase) ;
- **Slides** (`analyser_presentation`) — les **directives** écrites dans les notes du présentateur
  (`{{#repeat phases}}`, `{{#if …}}`, `{{#section Budget}}`…) ou dans le titre du texte
  alternatif d'un groupe (`{{#if …}}`), les lignes modèles des tableaux et leur zone, les
  cartes des grilles, l'échéancier et sa légende, et les balises de pagination du texte
  (`{{#pages}}`). Lue pour le contrôle du template et pour l'exécuteur Slides
  (`executeur_slides`) ;
- dans les deux, les **blocs du texte d'un modèle** — `{{#if …}}…{{/if}}` dans une cellule de
  la ligne modèle d'un tableau, ou dans une forme d'une diapositive répétée — et les
  **conditions par élément**, qui interrogent l'élément du modèle (`phase.livrables count 1`)
  et se décident pour chacun (`_Lecture.lire_si`, `_Lecture.lire_blocs`, §15.28).

Les **directives de signature** (`{{#signature president}}`, `{{#signature recipient}}`) se
posent en texte blanc là où la signature électronique doit s'apposer. Ni rendu ni balise du
référentiel : reconnues, et **laissées en place** dans la copie, où elles servent d'ancre dans le
PDF exporté (`services/signature/emplacements.py`). Le reste de l'analyse ne les voit pas
(`_MOTIF_MARQUEUR`) ; `_Lecture.relever_signatures` n'en fait que les constats (signataire
inconnu, lieu interdit), et le seul relevé des signataires présents est `roles_signature`.

Chaque analyse porte ses **constats** : ce qui manque ou est mal formé (bloc non fermé, condition
ou liste inconnue, ligne modèle ambiguë, zone absente…). Un template qui en porte est refusé à la
génération, avant toute copie ; un template **sans aucun marqueur** n'a ni rendu ni constat, et
suit le chemin de toujours.

**Balise d'élément ou balise ordinaire ?** `{{phase.titre}}` est une balise d'élément **dans une
ligne modèle** (et, en Slides, sur une diapositive répétée ou une carte) ; ailleurs, c'est une
balise ordinaire du référentiel, que la résolution traite comme les autres. C'est pourquoi les
clés à retirer du relevé ordinaire (`AnalyseDocs.cles_composition`) ne comptent que celles qui
n'apparaissent **que** dans des lignes modèles.

**Élément désigné.** Un document dont la cible est un intervenant (RM) ou un livrable (PVFR)
désigne **un** élément de cette liste, et `{{intervenant.nom}}` ou `{{livrable.nom}}` y nomme
toujours celui-là : ces balises y sont ordinaires partout, tableaux compris, et ne font jamais
d'une ligne une ligne modèle (`LISTE_DESIGNEE_PAR_CIBLE`). Les analyses prennent donc la
`cible` du type ; la génération et le contrôle du template passent la même.

**Une seule grammaire.** Les balises d'élément — `LISTES_PAR_ELEMENT`,
`analyser_balise_element`, `champs_element`, `liste_nommee` — sont celles de la résolution
(`services/resolution_balises.py`), importées et non recopiées : ce module dépend déjà d'elle
pour `MOTIF_BALISE`, et la résolution ne dépend pas de lui (elle n'importe que
`rendus/elements.py`, sans dépendance) — pas de cycle. Injecter la grammaire n'aurait servi
qu'à un découplage que rien ne demande.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Final

from app.core.natures import CIBLE_ETUDE, CIBLE_INTERVENANT, CIBLE_LIVRABLE
from app.integrations.docs_slides_structure import (
    EMU_PAR_PT,
    CelluleSlides,
    Couleur,
    Diapositive,
    ElementDocs,
    ElementPage,
    LigneTableauDocs,
    LigneTableauSlides,
    SorteElement,
    SorteElementDocs,
    StructureDocument,
    StructurePresentation,
    TableauDocs,
    TableauSlides,
    TexteSlides,
)
from app.services import resolution_balises
from app.services.rendus.commun import (
    TOLERANCE,
    GeometrieImpossibleError,
    en_points,
    longueur_utf16,
)
from app.services.rendus.conditions import (
    BlocConditionnel,
    Condition,
    NatureCondition,
    Operande,
)
from app.services.rendus.echeancier import (
    COLONNES_MINIMUM,
    NatureJalon,
    StyleBarre,
    ZoneEcheancier,
)
from app.services.rendus.tableau import (
    ZoneTableau,
    hauteur_lignes_cellule,
    planifier_tableau_slides,
)
from app.services.rendus.texte_conditionnel import BlocTexte, indice_api
from app.services.resolution_balises import (
    LISTES_PAR_ELEMENT,
    analyser_balise_element,
    champs_element,
    champs_liste_element,
    liste_nommee,
)

# --------------------------------------------------------------------------------------
# Listes et balises d'élément
# --------------------------------------------------------------------------------------

#: Listes que les rendus et les conditions connaissent.
LISTES: Final[frozenset[str]] = frozenset(LISTES_PAR_ELEMENT.values())

#: Listes propres à un élément, qu'une condition par élément interroge : `phase.livrables`.
LISTES_D_ELEMENT: Final[frozenset[str]] = frozenset(
    f"{element}.{champ}"
    for element, liste in LISTES_PAR_ELEMENT.items()
    for champ in champs_liste_element(liste)
)

#: Cible d'un type → liste dont le document désigne **un** élément : ses balises d'élément y
#: nomment cet élément-là, jamais l'élément courant d'un rendu.
LISTE_DESIGNEE_PAR_CIBLE: Final[Mapping[str, str]] = {
    CIBLE_INTERVENANT: "intervenants",
    CIBLE_LIVRABLE: "livrables",
}


def _liste_de(cle: str, designee: str | None) -> str | None:
    """Liste que nomme une clé de la forme d'une balise d'élément, **champ inconnu compris** ;
    `None` pour toute autre clé, et pour celles de l'élément que le document désigne."""
    liste = liste_nommee(cle)
    return None if liste == designee else liste


def _element(cle: str, designee: str | None) -> tuple[str, str] | None:
    """`analyser_balise_element`, sauf pour l'élément que le document désigne."""
    analyse = analyser_balise_element(cle)
    return None if analyse is None or analyse[0] == designee else analyse


def est_directive(cle: str) -> bool:
    """`#if …`, `/if`, `#repeat …` : une directive, jamais une balise du référentiel."""
    return cle.startswith(("#", "/"))


def porte_des_marqueurs(cles: Iterable[str], *, cible: str = CIBLE_ETUDE) -> bool:
    """Le texte relevé d'un template annonce-t-il des rendus ? Si non, rien à analyser : le
    template suit le chemin de la génération par remplacement seul.

    Une clé de la forme d'une balise d'élément suffit, champ inconnu compris (le contrôle le
    nommera) ; celles de l'élément que le document désigne (`cible`) ne comptent pas.
    """
    designee = LISTE_DESIGNEE_PAR_CIBLE.get(cible)
    return any(est_directive(cle) or _liste_de(cle, designee) for cle in cles)


# --------------------------------------------------------------------------------------
# Constats
# --------------------------------------------------------------------------------------


class CodeConstat(StrEnum):
    BLOC_NON_FERME = "bloc_non_ferme"
    FERMETURE_SANS_OUVERTURE = "fermeture_sans_ouverture"
    DIRECTIVE_MAL_PLACEE = "directive_mal_placee"
    DIRECTIVE_INCONNUE = "directive_inconnue"
    CONDITION_INCONNUE = "condition_inconnue"
    LISTE_INCONNUE = "liste_inconnue"
    CHAMP_INCONNU = "champ_inconnu"
    LIGNE_MODELE_MULTIPLE = "ligne_modele_multiple"
    LIGNE_MODELE_LISTES_MELEES = "ligne_modele_listes_melees"
    LIGNE_MODELE_IRREGULIERE = "ligne_modele_irreguliere"
    LIGNE_MODELE_ABSENTE = "ligne_modele_absente"
    ZONE_ABSENTE = "zone_absente"
    ZONE_TROP_PETITE = "zone_trop_petite"
    LEGENDE_ABSENTE = "legende_absente"
    CARTE_ABSENTE = "carte_absente"
    #: Deux variantes d'une grille de même capacité, ou une carte « option » en double.
    VARIANTES_AMBIGUES = "variantes_ambigues"
    #: `{{#page X}}` sans diapositive qui ouvre la section « X ».
    SECTION_INCONNUE = "section_inconnue"


@dataclass(frozen=True, slots=True)
class Constat:
    """Ce qui manque ou est mal formé dans un template, dit pour qui le prépare. Le code est
    celui d'une analyse (`CodeConstat`), ou d'un constat de signature (`CodeConstatSignature`,
    défini plus bas)."""

    code: CodeConstat | CodeConstatSignature
    message: str


# --------------------------------------------------------------------------------------
# Directives et conditions
# --------------------------------------------------------------------------------------

#: Directives de diapositive (notes du présentateur), avec leur paramètre éventuel.
DIRECTIVES_SLIDES: Final[frozenset[str]] = frozenset(
    {"repeat", "grid", "timeline", "if", "section", "appendix"}
)

#: Balises calculées après la composition (GEN-13, GEN-15), écrites dans le texte d'une
#: diapositive : `{{#page Budget}}`, `{{#pages}}`, `{{#appendix_pages}}`, `{{#continued}}`
#: (« (1/2) »).
BALISES_PAGINATION: Final[frozenset[str]] = frozenset(
    {"page", "pages", "appendix_pages", "continued"}
)

#: Ancienne syntaxe française des directives → son mot-clé anglais (décision du 2026-10-20,
#: cahier §15.30). Jamais interprétée : elle ne sert qu'au constat qui donne la forme attendue.
ANCIENNES_DIRECTIVES: Final[Mapping[str, str]] = {
    "si": "if",
    "/si": "/if",
    "repeter": "repeat",
    "grille": "grid",
    "echeancier": "timeline",
    "annexe": "appendix",
    "pages_annexe": "appendix_pages",
    "suite": "continued",
}

#: Ancienne syntaxe française des conditions → ses mots anglais, la plus longue d'abord
#: (« compte au moins » avant « compte »). Comme `ANCIENNES_DIRECTIVES` : constat seulement.
ANCIENS_MOTS_CONDITION: Final[Mapping[str, str]] = {
    "compte au moins": "count at least",
    "compte": "count",
    "non vide": "not empty",
    "vide": "empty",
    "vaut": "is",
}

_MOTIF_GUILLEMETS: Final[re.Pattern[str]] = re.compile(r'\A(?:«\s*(.*?)\s*»|"(.*)")\Z')


def _sans_accents(texte: str) -> str:
    """Minuscules sans accents : « Jalon validé » → « jalon valide »."""
    decompose = unicodedata.normalize("NFKD", texte.strip().lower())
    return "".join(c for c in decompose if not unicodedata.combining(c))


class ConditionInvalideError(ValueError):
    """Le texte d'un `{{#if …}}` ne se lit pas dans le catalogue des conditions.

    `code` : `LISTE_INCONNUE` pour une liste que les rendus ne connaissent pas,
    `CONDITION_INCONNUE` pour toute autre forme, ancienne syntaxe française comprise."""

    def __init__(self, message: str, code: CodeConstat = CodeConstat.CONDITION_INCONNUE) -> None:
        super().__init__(message)
        self.code = code


def _condition_en_anglais(texte: str) -> tuple[str, str, str] | None:
    """La condition écrite dans l'ancienne syntaxe française (`livrables non vide`) : le mot
    français, son mot anglais et la condition récrite (`livrables not empty`) ; `None` sinon.
    Seul le mot qui suit la cible compte : la valeur d'un `is` peut porter n'importe quel mot."""
    mots = texte.split()
    if len(mots) < 2:
        return None
    for ancien, nouveau in ANCIENS_MOTS_CONDITION.items():
        taille = len(ancien.split())
        if " ".join(_sans_accents(mot) for mot in mots[1 : 1 + taille]) != ancien:
            continue
        morceaux = texte.split(None, 1 + taille)
        suite = morceaux[1 + taille] if len(morceaux) > 1 + taille else ""
        return ancien, nouveau, " ".join(filter(None, (mots[0], nouveau, suite)))
    return None


def lire_condition(texte: str) -> Condition:
    """`livrables empty`, `livrables not empty`, `phases count 1`, `phases count at least 2`,
    `type_client is Particulier` → `Condition` du catalogue (`rendus/conditions.py`).

    Une condition de liste peut aussi interroger la liste propre à un élément
    (`phase.livrables count 1`, `LISTES_D_ELEMENT`) : elle ne vaut que dans un modèle de sa
    liste, ce que l'analyse vérifie (`_Lecture.lire_si`).

    La valeur de `is` est le reste du texte ; des guillemets (`"…"` ou `« … »`) la délimitent
    quand elle porte des espaces de tête ou de fin. `ConditionInvalideError` sinon, avec la forme
    attendue — c'est ce que le contrôle du template montre. Les mots de l'ancienne syntaxe
    française (`vaut`, `vide`, `compte`…) n'y sont jamais lus : leur erreur donne la forme
    anglaise.
    """
    mots = texte.split()
    if len(mots) < 2:
        raise ConditionInvalideError(f"Condition incomplète : « {texte} ».")
    cible, reste = mots[0], mots[1:]
    if reste[0] == "is":
        valeur = texte.split(None, 2)[2] if len(mots) > 2 else ""
        guillemets = _MOTIF_GUILLEMETS.match(valeur.strip())
        if guillemets is not None:
            valeur = guillemets.group(1) if guillemets.group(1) is not None else guillemets.group(2)
        if not valeur:
            raise ConditionInvalideError(f"Valeur attendue après « is » : « {texte} ».")
        return Condition(NatureCondition.VALEUR_EGALE, cible, valeur)
    ancienne = _condition_en_anglais(texte)
    if ancienne is not None:
        ancien, nouveau, recrite = ancienne
        raise ConditionInvalideError(
            f"Condition « {texte} » : « {ancien} » n'existe plus, écrivez « {nouveau} » "
            f"(« {recrite} »)."
        )
    if cible not in LISTES | LISTES_D_ELEMENT:
        raise ConditionInvalideError(
            f"Liste inconnue « {cible} » dans la condition « {texte} » : "
            f"{', '.join(sorted(LISTES))}, ou dans le modèle d'un élément "
            f"{', '.join(sorted(LISTES_D_ELEMENT))}.",
            CodeConstat.LISTE_INCONNUE,
        )
    match reste:
        case ["empty"]:
            return Condition(NatureCondition.LISTE_VIDE, cible)
        case ["not", "empty"]:
            return Condition(NatureCondition.LISTE_NON_VIDE, cible)
        case ["count", nombre] if nombre.isdigit():
            return Condition(NatureCondition.NOMBRE_EGAL, cible, int(nombre))
        case ["count", "at", "least", nombre] if nombre.isdigit():
            return Condition(NatureCondition.NOMBRE_AU_MOINS, cible, int(nombre))
    raise ConditionInvalideError(
        f"Condition inconnue « {texte} » : « empty », « not empty », « count N », "
        "« count at least N » ou « <balise> is <texte> »."
    )


@dataclass(frozen=True, slots=True)
class Directive:
    nom: str
    parametre: str = ""

    @property
    def cle(self) -> str:
        """La clé de la directive, espaces normalisés : `#if livrables empty`, `/if`."""
        nom = self.nom if self.nom.startswith("/") else f"#{self.nom}"
        return " ".join(filter(None, (nom, self.parametre)))


def lire_directive(cle: str) -> Directive | None:
    """`#if livrables empty` → `Directive("if", "livrables empty")` ; `/if` → `Directive("/if")`.
    `None` si la clé n'est pas une directive."""
    if not est_directive(cle):
        return None
    if cle.startswith("/"):
        return Directive(cle)
    nom, _, parametre = cle[1:].partition(" ")
    return Directive(nom, parametre.strip())


def message_ancienne_syntaxe(cle: str) -> str | None:
    """Le constat d'une directive écrite dans l'ancienne syntaxe française (`#si …`, `/si`,
    `#repeter …`, `#suite`…), avec la forme anglaise à écrire, condition récrite comprise ;
    `None` pour toute autre clé. La forme française n'est jamais interprétée."""
    directive = lire_directive(cle)
    if directive is None:
        return None
    nouveau = ANCIENNES_DIRECTIVES.get(_sans_accents(directive.nom))
    if nouveau is None:
        return None
    parametre = directive.parametre
    if nouveau == "if" and (condition := _condition_en_anglais(parametre)) is not None:
        parametre = condition[2]
    ancien = Directive(directive.nom).cle
    attendue = Directive(nouveau, parametre).cle
    return (
        f"« {{{{{cle}}}}} » est de l'ancienne syntaxe : « {ancien} » n'existe plus, écrivez "
        f"« {{{{{attendue}}}}} »."
    )


# --------------------------------------------------------------------------------------
# Directives de signature
# --------------------------------------------------------------------------------------

#: Nom des directives qui marquent l'emplacement d'une signature électronique.
DIRECTIVE_SIGNATURE: Final = "signature"

#: Signataires qu'une directive de signature désigne, dans l'ordre de la signature : le
#: président d'ETIC, puis la contrepartie (client ou intervenant). Syntaxe anglaise seule
#: (cahier §15.30).
ROLES_SIGNATURE: Final[tuple[str, ...]] = ("president", "recipient")

_OUVRANTE: Final[str] = r"\{\{"
assert resolution_balises.MOTIF_BALISE.pattern.startswith(_OUVRANTE)

#: `resolution_balises.MOTIF_BALISE`, sauf les directives de signature : le motif de tout le
#: relevé des marqueurs, pour que ni les rendus, ni les blocs, ni les balises ordinaires ne les
#: voient. Elles restent dans le texte, comme du texte (`_Lecture.relever_signatures`). Le
#: refus d'anticipation, inséré après l'ouvrante, écarte exactement les clés d'`est_signature` :
#: `#signature`, suivi d'un blanc ou de la fin de la balise.
#:
#: Un motif, et non une directive de plus dans la grammaire (`DIRECTIVES_SLIDES`,
#: `BALISES_PAGINATION`) : la directive de signature n'est ni un rendu ni une balise, et vaut
#: partout — Docs, Slides, texte, notes, cellules, lignes modèles. Déclarée connue, chacun des
#: relevés qui parcourent les marqueurs devrait l'écarter à son tour ; masquée ici, aucun ne la
#: voit. Le motif est dérivé de `MOTIF_BALISE` : les deux ne peuvent pas diverger.
_MOTIF_MARQUEUR: Final[re.Pattern[str]] = re.compile(
    _OUVRANTE
    + rf"(?![^\S\n]*#{re.escape(DIRECTIVE_SIGNATURE)}(?:[^\S\n]|\}}))"
    + resolution_balises.MOTIF_BALISE.pattern[len(_OUVRANTE) :]
)


def forme_directive(role: str) -> str:
    """`{{#signature president}}` : la directive d'un signataire, telle qu'on l'écrit."""
    return f"{{{{#{DIRECTIVE_SIGNATURE} {role}}}}}"


def est_signature(cle: str) -> bool:
    """`#signature president` : une directive de signature, argument connu ou non."""
    directive = lire_directive(cle)
    return directive is not None and directive.nom == DIRECTIVE_SIGNATURE


def roles_signature(cles: Iterable[str]) -> frozenset[str]:
    """Signataires (`ROLES_SIGNATURE`) dont les clés relevées d'un template portent la directive
    — `resolution_balises.formes_du_texte(texte)`, avant tout filtrage : un template sans autre
    marqueur n'est pas analysé, et ses directives de signature s'y lisent quand même. Le seul
    relevé des signataires ; l'analyse, elle, ne fait que constater une directive mal placée ou
    au signataire inconnu (`_Lecture.relever_signatures`)."""
    return frozenset(
        directive.parametre
        for cle in cles
        if (directive := lire_directive(cle)) is not None
        and directive.nom == DIRECTIVE_SIGNATURE
        and directive.parametre in ROLES_SIGNATURE
    )


class CodeConstatSignature(StrEnum):
    """Codes des constats de signature (`constats_signature`) : hors de `CodeConstat`, car ils ne
    sortent jamais d'une analyse et ne refusent pas la génération."""

    #: Template d'un type signable sans l'une des directives de signature.
    SIGNATURE_ABSENTE = "signature_absente"


def constats_signature(roles: Iterable[str], *, signable: bool) -> tuple[Constat, ...]:
    """Les directives de signature qui manquent au template d'un type signable : un constat
    `SIGNATURE_ABSENTE` par signataire, **qui ne refuse pas la génération** — l'envoi en
    signature, lui, refusera un PDF sans emplacement. Rien pour un type non signable.

    `roles` : `roles_signature` des clés du template."""
    if not signable:
        return ()
    presents = frozenset(roles)
    return tuple(
        Constat(
            CodeConstatSignature.SIGNATURE_ABSENTE,
            f"Le template ne porte pas « {forme_directive(role)} » : ce type "
            "s'envoie en signature électronique, et la signature s'appose à l'endroit de cette "
            "directive, écrite une fois, en texte blanc. La génération n'est pas refusée, "
            "l'envoi en signature le sera.",
        )
        for role in ROLES_SIGNATURE
        if role not in presents
    )


def _signatures_du_texte(texte: str) -> list[str]:
    """Les clés des directives de signature d'un texte, dans l'ordre."""
    return [
        trouve.group(1)
        for trouve in resolution_balises.MOTIF_BALISE.finditer(texte)
        if est_signature(trouve.group(1))
    ]


def _cles(texte: str) -> list[str]:
    """Les clés d'un texte, directives de signature exceptées (`_MOTIF_MARQUEUR`)."""
    return [trouve.group(1) for trouve in _MOTIF_MARQUEUR.finditer(texte)]


def _element_de(condition: Condition, designee: str | None) -> str | None:
    """La liste dont la condition interroge un élément (`phases` pour `phase.livrables vide`
    ou `phase.estimation is OFFERT`), sinon `None` — une liste entière, une balise ordinaire,
    ou l'élément que le document désigne."""
    if condition.cible in LISTES:
        return None
    analyse = _element(condition.cible, designee)
    return None if analyse is None else analyse[0]


# --------------------------------------------------------------------------------------
# Docs
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ParagrapheMarque:
    """Paragraphe du corps qui ne porte qu'une balise de bloc : `[debut, fin[`, retour à la
    ligne compris.

    `protege` : Docs refuse de supprimer son retour à la ligne — il précède un tableau, un
    sommaire ou un saut de section, ou il clôt le corps. Seul son texte part alors, et un
    paragraphe vide reste (`INTEGRATIONS.md` §3.1, pièges de `deleteContentRange`).
    """

    debut: int
    fin: int
    protege: bool


@dataclass(frozen=True, slots=True)
class TableauRepete:
    """Tableau Docs à lignes répétées (GEN-10) : sa ligne modèle, reproduite pour chaque
    élément de `liste`, et l'en-tête qui la précède, épinglé en haut de chaque page."""

    onglet: str
    #: Indice du début du tableau : c'est ainsi que les requêtes Docs le désignent.
    debut: int
    fin: int
    liste: str
    #: Rang de la ligne modèle ; les lignes qui la précèdent forment l'en-tête.
    ligne_modele: int
    #: Fin de la ligne modèle — début de la première ligne insérée sous elle.
    fin_ligne_modele: int
    #: Texte de chaque cellule de la ligne modèle, sans le retour à la ligne final : balises
    #: d'élément et balises ordinaires mêlées, telles que le template les écrit.
    cellules: tuple[str, ...]
    #: Blocs `{{#if …}}…{{/if}}` de chaque cellule de la ligne modèle, décidés pour chaque
    #: élément (`texte_conditionnel`).
    blocs: tuple[tuple[BlocTexte, ...], ...] = ()


@dataclass(frozen=True, slots=True)
class BlocDocs:
    """Bloc conditionnel du corps (GEN-14), de son `{{#if}}` à son `{{/if}}`."""

    nom: str
    onglet: str
    condition: Condition
    ouverture: ParagrapheMarque
    fermeture: ParagrapheMarque
    #: Listes des tableaux que le bloc encadre directement — hors blocs imbriqués : vides, elles
    #: retirent ce bloc au lieu de refuser la génération.
    listes_encadrees: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class ParagrapheABlocs:
    """Paragraphe du corps qui porte des blocs `{{#if …}}…{{/if}}` dans son texte (GEN-14) :
    gardé, un bloc perd ses marques ; retiré, il part entier. Un paragraphe qu'ils vident part
    comme un paragraphe de balise : avec son retour à la ligne, sauf s'il est protégé
    (`ParagrapheMarque.protege`) — un paragraphe vide reste alors."""

    onglet: str
    paragraphe: ParagrapheMarque
    #: Texte du paragraphe sans son retour à la ligne final ; les blocs y sont repérés en
    #: caractères (`texte_conditionnel`).
    texte: str
    blocs: tuple[BlocTexte, ...]


@dataclass(frozen=True, slots=True)
class LigneDocs:
    """Ligne conditionnelle d'un tableau du corps (GEN-14) : `{{#if …}}` en tête de sa première
    cellule. Gardée, elle perd sa balise `[debut, fin[` ; retirée, elle part entière."""

    nom: str
    onglet: str
    #: Début du tableau : c'est ainsi que les requêtes Docs le désignent.
    tableau: int
    ligne: int
    condition: Condition
    debut: int
    fin: int
    #: Une ligne du corps n'est dans aucun modèle : jamais décidée par élément.
    element: None = None


def _conditions_lues(
    blocs: Iterable[BlocDocs | ConditionDiapositive],
    autres: Iterable[LigneDocs | GroupeConditionnel | LigneSlides | BlocTexte],
    parents: Mapping[str, frozenset[str]],
) -> list[BlocConditionnel]:
    """Ce que `conditions.decider` reçoit : les blocs, avec les listes qu'ils encadrent, puis les
    autres unités conditionnelles, qui n'en encadrent aucune — décidées pour chaque élément
    quand leur condition interroge celui de leur modèle (`element`). Chacune avec les unités
    qui la contiennent (`parents`) : retirée avec elles, sans être évaluée."""
    return [
        BlocConditionnel(
            b.nom, b.condition, b.listes_encadrees, parents=parents.get(b.nom, frozenset())
        )
        for b in blocs
    ] + [
        BlocConditionnel(
            a.nom, a.condition, element=a.element, parents=parents.get(a.nom, frozenset())
        )
        for a in autres
    ]


def _listes_conditionnees(conditionnels: Iterable[BlocConditionnel]) -> set[str]:
    """Listes entières qu'une condition compte ; la liste d'un élément (`phase.livrables`) se
    compte élément par élément, sur le fournisseur."""
    return {
        b.condition.cible
        for b in conditionnels
        if b.condition.operande is Operande.LISTE and b.condition.cible in LISTES
    }


@dataclass(frozen=True, slots=True)
class AnalyseDocs:
    tableaux: tuple[TableauRepete, ...] = ()
    blocs: tuple[BlocDocs, ...] = ()
    constats: tuple[Constat, ...] = ()
    #: Clés à retirer du relevé des balises ordinaires : directives, et balises d'élément qui
    #: ne figurent **que** dans des lignes modèles.
    cles_composition: frozenset[str] = frozenset()
    #: Balises ordinaires que les conditions `is` interrogent, dans l'ordre du texte.
    cles_conditions: tuple[str, ...] = ()
    lignes: tuple[LigneDocs, ...] = ()
    #: Balises ordinaires posées dans un bloc ou une ligne conditionnels — données des
    #: conditions `is` comprises : pour chaque occurrence, les unités qui la contiennent
    #: (`conditions.cles_retirees`).
    portees: Mapping[str, tuple[frozenset[str], ...]] = field(default_factory=dict)
    #: Unité conditionnelle → les unités qui la contiennent, à tous les niveaux.
    parents: Mapping[str, frozenset[str]] = field(default_factory=dict)
    paragraphes: tuple[ParagrapheABlocs, ...] = ()

    @property
    def porte_des_rendus(self) -> bool:
        return bool(self.tableaux or self.blocs or self.lignes or self.paragraphes)

    def conditionnels(self) -> list[BlocConditionnel]:
        """Blocs, lignes conditionnels, blocs des lignes modèles puis blocs des paragraphes,
        tels que `conditions.decider` les reçoit."""
        blocs_texte = [b for t in self.tableaux for cellule in t.blocs for b in cellule]
        blocs_texte += [b for p in self.paragraphes for b in p.blocs]
        return _conditions_lues(self.blocs, (*self.lignes, *blocs_texte), self.parents)

    @property
    def listes(self) -> frozenset[str]:
        """Listes dont la composition demande le nombre d'éléments."""
        conditionnees = _listes_conditionnees(self.conditionnels())
        return frozenset({t.liste for t in self.tableaux} | conditionnees)


@dataclass
class _Lecture:
    """État de l'analyse d'un document — interne."""

    #: Liste dont le document désigne un élément (`LISTE_DESIGNEE_PAR_CIBLE`), ou `None`.
    designee: str | None = None
    constats: list[Constat] = field(default_factory=list)
    hors_modele: set[str] = field(default_factory=set)
    dans_modele: set[str] = field(default_factory=set)
    directives: set[str] = field(default_factory=set)
    cles_conditions: dict[str, None] = field(default_factory=dict)
    #: Clé ordinaire → unités conditionnelles qui contiennent chacune de ses occurrences.
    occurrences: dict[str, list[frozenset[str]]] = field(default_factory=dict)
    #: Unités conditionnelles (blocs, lignes) nommées jusqu'ici : leur nom est leur rang.
    unites: int = 0
    #: Unité conditionnelle → les unités qui la contiennent (`enregistrer_unite`).
    parents: dict[str, frozenset[str]] = field(default_factory=dict)

    def constater(self, code: CodeConstat, message: str) -> None:
        constat = Constat(code, message)
        if constat not in self.constats:
            self.constats.append(constat)

    def ordinaire(self, cle: str, dans: frozenset[str] = frozenset()) -> None:
        """Une occurrence de balise ordinaire, dans les unités conditionnelles `dans`."""
        self.hors_modele.add(cle)
        self.occurrences.setdefault(cle, []).append(dans)

    def nommer(self, sorte: str) -> str:
        self.unites += 1
        return f"{sorte} {self.unites}"

    def enregistrer_unite(
        self, nom: str, condition: Condition, element: str | None, parents: frozenset[str]
    ) -> None:
        """Une unité conditionnelle lue, et les unités qui la contiennent. La donnée de sa
        condition `is`, si elle porte sur tout le document, est relevée comme une occurrence de
        balise posée dans ces unités : retirées, elles l'emportent, et la donnée n'est pas
        exigée (GEN-14) ; hors de toute unité, elle l'est toujours."""
        self.parents[nom] = parents
        if condition.nature is NatureCondition.VALEUR_EGALE and element is None:
            self.occurrences.setdefault(condition.cible, []).append(parents)

    def condition(self, parametre: str, lieu: str = "") -> Condition | None:
        """La condition d'un `{{#if …}}`, ou `None` si elle ne se lit pas : constat, son message
        précédé de `lieu`. La liste qu'elle interroge reste à lire (`lire_si`)."""
        try:
            return lire_condition(parametre)
        except ConditionInvalideError as erreur:
            self.constater(erreur.code, f"{lieu}{erreur}")
            return None

    def lire_si(
        self, condition: Condition, modele: str | None = None, lieu: str = ""
    ) -> str | None:
        """Une condition lue dans un lieu qui reproduit le modèle de la liste `modele` (`None` :
        hors de tout modèle). Rend la liste dont elle interroge l'élément courant — elle sera
        décidée pour chacun —, ou `None` pour une condition sur tout le document, dont la
        balise d'une condition `is` est à résoudre.

        Hors du modèle de sa liste, `phase.estimation is …` reste une balise ordinaire, comme
        toute balise d'élément ; une condition sur la liste d'un élément (`phase.livrables
        vide`) n'y a pas de sens : constat."""
        element = _element_de(condition, self.designee)
        if element is not None and element == modele:
            return element
        if element is not None and condition.operande is Operande.LISTE:
            self.constater(
                CodeConstat.DIRECTIVE_MAL_PLACEE,
                f"{lieu}la condition sur « {condition.cible} » interroge un élément des "
                f"{element} : elle ne se pose que dans leur modèle - une forme ou un groupe "
                f"d'une diapositive répétée sur les {element}, ou la ligne modèle de leur "
                "tableau.",
            )
            return None
        if condition.nature is NatureCondition.VALEUR_EGALE:
            self.cles_conditions.setdefault(condition.cible)
        return None

    def lire_blocs(
        self, texte: str, modele: str | None, lieu: str
    ) -> tuple[list[BlocTexte], list[tuple[re.Match[str], frozenset[str]]]]:
        """Les blocs `{{#if …}}…{{/if}}` du texte d'un modèle (`texte_conditionnel`), et les
        autres balises du texte, chacune avec les blocs qui la contiennent. Un bloc non fermé, ou
        une fermeture sans ouverture, est un constat ; un bloc à la condition illisible n'est
        pas rendu (le constat refuse le template)."""
        blocs: list[BlocTexte] = []
        autres: list[tuple[re.Match[str], frozenset[str]]] = []
        pile: list[tuple[str, Condition | None, str | None, tuple[int, int]]] = []
        for trouve in _MOTIF_MARQUEUR.finditer(texte):
            directive = lire_directive(trouve.group(1))
            if self.ancienne_syntaxe(trouve.group(1), lieu):
                continue
            if directive is None or directive.nom not in ("if", "/if"):
                autres.append((trouve, frozenset(ouvert[0] for ouvert in pile)))
                continue
            self.directives.add(trouve.group(1))
            if directive.nom == "if":
                condition = self.condition(directive.parametre, lieu)
                element = None if condition is None else self.lire_si(condition, modele, lieu)
                pile.append((self.nommer("bloc"), condition, element, trouve.span()))
                continue
            if not pile:
                self.constater(
                    CodeConstat.FERMETURE_SANS_OUVERTURE,
                    f"{lieu}une balise « {{{{/if}}}} » ne ferme aucun bloc : retirez-la, ou "
                    "ajoutez le « {{#if …}} » qui l'ouvre.",
                )
                continue
            nom, condition, element, ouverture = pile.pop()
            if condition is not None:
                blocs.append(
                    BlocTexte(
                        nom=nom,
                        condition=condition,
                        element=element,
                        ouverture=ouverture,
                        fermeture=trouve.span(),
                        parents=frozenset(ouvert[0] for ouvert in pile),
                    )
                )
        if pile:
            self.constater(
                CodeConstat.BLOC_NON_FERME,
                f"{lieu}un bloc « {{{{#if …}}}} » n'est pas fermé dans son texte : ajoutez "
                "« {{/if}} » à la fin du bloc, dans le même paragraphe, la même cellule ou la "
                "même forme.",
            )
        return blocs, autres

    def ancienne_syntaxe(self, cle: str, lieu: str = "") -> bool:
        """Une directive de l'ancienne syntaxe française (`message_ancienne_syntaxe`) : constat
        qui donne la forme anglaise, et la clé reste une directive, retirée du relevé ordinaire.
        Vrai si c'en est une — l'appelant ne la lit pas plus loin."""
        message = message_ancienne_syntaxe(cle)
        if message is None:
            return False
        self.directives.add(cle)
        self.constater(CodeConstat.DIRECTIVE_INCONNUE, f"{lieu}{message}")
        return True

    def relever_signatures(self, texte: str, lieu: str, mal_placee: str | None = None) -> None:
        """Les directives de signature d'un texte : retirées du relevé ordinaire. Un argument
        inconnu est un constat ; `mal_placee`, la raison pour laquelle ce lieu ne peut pas en
        porter (absent du PDF, ou répété), aussi. Les signataires présents se lisent par
        `roles_signature`."""
        for cle in _signatures_du_texte(texte):
            self.directives.add(cle)
            directive = lire_directive(cle)
            assert directive is not None
            if directive.parametre not in ROLES_SIGNATURE:
                attendues = " ou ".join(f"« {forme_directive(role)} »" for role in ROLES_SIGNATURE)
                self.constater(
                    CodeConstat.DIRECTIVE_INCONNUE,
                    f"{lieu} : « {{{{{cle}}}}} » ne désigne aucun signataire : écrivez "
                    f"{attendues}.",
                )
            elif mal_placee is not None:
                self.constater(
                    CodeConstat.DIRECTIVE_MAL_PLACEE,
                    f"{lieu} : « {{{{{cle}}}}} » est {mal_placee} : une directive de signature "
                    "s'écrit une fois, dans le texte du document, là où la signature s'appose.",
                )

    def portees(self) -> dict[str, tuple[frozenset[str], ...]]:
        """Les occurrences des seules balises posées dans une unité conditionnelle au moins."""
        return {cle: tuple(dans) for cle, dans in self.occurrences.items() if any(dans)}


def _texte_paragraphe(element: ElementDocs) -> str:
    return element.texte[:-1] if element.texte.endswith("\n") else element.texte


def _paragraphes(elements: Iterable[ElementDocs]) -> Iterator[ElementDocs]:
    """Paragraphes d'une suite d'éléments, cellules de tableau comprises (récursif)."""
    for element in elements:
        if element.sorte is SorteElementDocs.PARAGRAPHE:
            yield element
        elif element.tableau is not None:
            for ligne in element.tableau.lignes:
                for cellule in ligne.cellules:
                    yield from _paragraphes(cellule.contenu)


def _directive_mal_placee(lecture: _Lecture, cle: str, lieu: str) -> None:
    """Une balise de bloc hors d'un paragraphe du corps (`lieu` : « dans un tableau »…)."""
    if lecture.ancienne_syntaxe(cle):
        return
    lecture.directives.add(cle)
    lecture.constater(
        CodeConstat.DIRECTIVE_MAL_PLACEE,
        f"La balise « {{{{{cle}}}}} » est {lieu} : une balise de bloc s'écrit seule dans son "
        "paragraphe, dans le corps du document, hors des tableaux.",
    )


def _relever_hors_corps(
    lecture: _Lecture,
    elements: Iterable[ElementDocs],
    lieu: str,
    dans: frozenset[str] = frozenset(),
) -> None:
    """Balises d'un lieu où aucun rendu ne se compose (en-tête, pied, tableau imbriqué) : une
    directive y est mal placée, une balise d'élément y est ordinaire. `dans` : les unités
    conditionnelles qui contiennent ce lieu (un tableau imbriqué dans un bloc)."""
    for paragraphe in _paragraphes(elements):
        for cle in _cles(paragraphe.texte):
            if est_directive(cle):
                _directive_mal_placee(lecture, cle, lieu)
            else:
                lecture.ordinaire(cle, dans)


def _si_en_tete(texte: str) -> tuple[re.Match[str], Directive] | None:
    """La balise `{{#if …}}` qui ouvre un texte, espaces de tête permis : la marque d'une ligne
    conditionnelle, en tête de sa première cellule (GEN-14)."""
    trouve = _MOTIF_MARQUEUR.search(texte)
    if trouve is None or texte[: trouve.start()].strip():
        return None
    directive = lire_directive(trouve.group(1))
    if directive is None or directive.nom != "if":
        return None
    return trouve, directive


def _ferme_un_bloc(texte: str) -> bool:
    """Le texte porte un `{{/if}}` : son `{{#if …}}` de tête ouvre un bloc du texte d'un modèle,
    pas une ligne conditionnelle."""
    return any(cle == "/if" for cle in _cles(texte))


@dataclass(frozen=True, slots=True)
class _MarqueLigne:
    """La marque `{{#if …}}` d'une ligne conditionnelle : sa clé, ses bornes en indices UTF-16
    de son texte, sa condition (`None` si elle ne se lit pas : constat) et la liste dont elle
    interroge l'élément."""

    cle: str
    debut: int
    fin: int
    condition: Condition | None
    element: str | None


def _marque_de_ligne(
    lecture: _Lecture,
    texte: str,
    lieu: str,
    modele: str | None = None,
    *,
    cellule: str | None = None,
) -> _MarqueLigne | None:
    """La marque d'une ligne conditionnelle en tête de `texte` (GEN-14), Docs et Slides, si la
    première cellule (`cellule`, par défaut `texte`) ne ferme pas de bloc : son `{{#if …}}`
    ouvre alors un bloc du texte d'un modèle. `modele` : sur une diapositive répétée sur cette
    liste, la condition peut interroger l'élément de la copie."""
    if _ferme_un_bloc(texte if cellule is None else cellule):
        return None
    lue = _si_en_tete(texte)
    if lue is None:
        return None
    trouve, directive = lue
    lecture.directives.add(trouve.group(1))
    condition = lecture.condition(directive.parametre, lieu)
    element = None if condition is None else lecture.lire_si(condition, modele, lieu)
    debut = longueur_utf16(texte[: trouve.start()])
    return _MarqueLigne(
        cle=trouve.group(1),
        debut=debut,
        fin=debut + longueur_utf16(trouve.group(0)),
        condition=condition,
        element=element,
    )


def _constater_lignes_conditionnelles(
    lecture: _Lecture, nombre: int, nb_lignes: int, repete: bool, lieu: str
) -> None:
    """Une ligne conditionnelle ne se pose pas dans un tableau à lignes répétées, dont la
    composition déplace les lignes, et un tableau garde au moins une ligne sans condition."""
    if not nombre:
        return
    if repete:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{lieu}une ligne conditionnelle ne se pose pas dans un tableau à lignes répétées : "
            "encadrez plutôt le tableau d'un bloc conditionnel.",
        )
    elif nombre == nb_lignes:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{lieu}toutes les lignes d'un tableau sont conditionnelles : un tableau garde au "
            "moins une ligne ; encadrez plutôt le tableau d'un bloc conditionnel.",
        )


def _listes_de_ligne(lecture: _Lecture, cles: Iterable[str], exclue: str | None = None) -> set[str]:
    """Listes que nomment les balises d'élément d'une ligne de tableau, champ inconnu compris :
    ni les directives, ni l'élément que le document désigne, ni la liste `exclue`."""
    return {
        liste
        for cle in cles
        if not est_directive(cle)
        and (liste := _liste_de(cle, lecture.designee)) is not None
        and liste != exclue
    }


def _ligne_irreguliere(tableau: TableauDocs | TableauSlides, rang: int) -> bool:
    """La ligne `rang` ne se reproduit pas : une cellule fusionnée — il en manque, ou elle
    s'étend sur plusieurs lignes ou colonnes —, ou un tableau imbriqué (Docs)."""
    if isinstance(tableau, TableauSlides):
        cellules_slides = tableau.lignes[rang].cellules
        return len(cellules_slides) != tableau.nb_colonnes or any(
            c.fusion_lignes > 1 or c.fusion_colonnes > 1 for c in cellules_slides
        )
    cellules_docs = tableau.lignes[rang].cellules
    return len(cellules_docs) != tableau.nb_colonnes or any(
        contenu.sorte is not SorteElementDocs.PARAGRAPHE
        for cellule in cellules_docs
        for contenu in cellule.contenu
    )


def _constater_listes_melees(lecture: _Lecture, listes: set[str], lieu: str = "") -> None:
    """Une ligne modèle ne reproduit qu'une liste ; `lieu` : la diapositive, en Slides."""
    if len(listes) > 1:
        sujet = f"{lieu} : une ligne modèle" if lieu else "Une ligne modèle"
        lecture.constater(
            CodeConstat.LIGNE_MODELE_LISTES_MELEES,
            f"{sujet} mêle des éléments de plusieurs listes ({', '.join(sorted(listes))}) : une "
            "ligne ne reproduit qu'une liste.",
        )


def _ligne_modele_retenue(
    lecture: _Lecture, candidates: Sequence[tuple[int, str]], lieu: str = ""
) -> tuple[int, str]:
    """La première des lignes qui portent des balises d'élément, rang et liste : un tableau n'a
    qu'une ligne modèle. `lieu` : la diapositive, en Slides."""
    if len(candidates) > 1:
        sujet = f"{lieu} : un tableau" if lieu else "Un tableau"
        lecture.constater(
            CodeConstat.LIGNE_MODELE_MULTIPLE,
            f"{sujet} porte plusieurs lignes de balises d'élément : un tableau n'a qu'une ligne "
            "modèle.",
        )
    return candidates[0]


def _constater_ligne_modele(
    lecture: _Lecture, tableau: TableauDocs | TableauSlides, rang: int, liste: str, lieu: str = ""
) -> None:
    """Une ligne modèle qui ne se reproduit pas (`_ligne_irreguliere`), puis les champs inconnus
    de ses cellules (`_constater_champs`). `lieu` : la diapositive, en Slides."""
    if isinstance(tableau, TableauSlides):
        cause = "des cellules fusionnées"
        textes = [cellule.texte.texte for cellule in tableau.lignes[rang].cellules]
    else:
        cause = "des cellules fusionnées ou un tableau imbriqué"
        textes = [cellule.texte for cellule in tableau.lignes[rang].cellules]
    if _ligne_irreguliere(tableau, rang):
        sujet = f"{lieu} : la ligne modèle" if lieu else "La ligne modèle"
        lecture.constater(
            CodeConstat.LIGNE_MODELE_IRREGULIERE,
            f"{sujet} des {liste} a {cause} : elle ne peut pas être reproduite.",
        )
    for texte in textes:
        _constater_champs(lecture, texte)


def _ligne_conditionnelle_docs(
    lecture: _Lecture, ligne: LigneTableauDocs, rang: int, debut_tableau: int, onglet: str
) -> tuple[LigneDocs | None, str | None]:
    """La ligne est conditionnelle si sa première cellule s'ouvre sur `{{#if …}}` (GEN-14).

    Rend la ligne, si sa condition se lit, et la clé de sa marque, à ne pas relever comme une
    directive mal placée."""
    if not ligne.cellules or not ligne.cellules[0].contenu:
        return None, None
    paragraphe = ligne.cellules[0].contenu[0]
    if paragraphe.sorte is not SorteElementDocs.PARAGRAPHE:
        return None, None
    marque = _marque_de_ligne(
        lecture, paragraphe.texte, "Une ligne de tableau : ", cellule=ligne.cellules[0].texte
    )
    if marque is None:
        return None, None
    if marque.condition is None:
        return None, marque.cle
    conditionnelle = LigneDocs(
        nom=lecture.nommer("ligne"),
        onglet=onglet,
        tableau=debut_tableau,
        ligne=rang,
        condition=marque.condition,
        debut=paragraphe.debut + marque.debut,
        fin=paragraphe.debut + marque.fin,
    )
    return conditionnelle, marque.cle


def _ligne_modele(
    lecture: _Lecture,
    tableau: TableauDocs,
    element: ElementDocs,
    onglet: str,
    dans: frozenset[str] = frozenset(),
) -> tuple[TableauRepete | None, list[LigneDocs]]:
    """La ligne modèle d'un tableau du corps, s'il en a une et qu'elle est bien formée, et ses
    lignes conditionnelles (GEN-14). `dans` : les blocs conditionnels qui contiennent le tableau.

    Un seul parcours du tableau : chaque balise y est ensuite rangée, dans la ligne modèle ou
    ordinaire ; celles d'un tableau imbriqué sont ordinaires (`_relever_hors_corps`). Les
    cellules de la ligne modèle peuvent porter des blocs `{{#if …}}…{{/if}}`, décidés pour
    chaque élément ; ailleurs dans le tableau, une balise de bloc est mal placée."""
    cles_des_lignes: list[tuple[list[str], frozenset[str]]] = []
    modeles: list[tuple[int, str]] = []
    conditionnelles: list[LigneDocs] = []
    for rang, ligne in enumerate(tableau.lignes):
        conditionnelle, marque = _ligne_conditionnelle_docs(
            lecture, ligne, rang, element.debut, onglet
        )
        portee = dans
        if conditionnelle is not None:
            conditionnelles.append(conditionnelle)
            lecture.enregistrer_unite(conditionnelle.nom, conditionnelle.condition, None, dans)
            portee = dans | {conditionnelle.nom}
        cles: list[str] = []
        for cellule in ligne.cellules:
            for contenu in cellule.contenu:
                if contenu.sorte is SorteElementDocs.TABLEAU:
                    _relever_hors_corps(lecture, (contenu,), "dans un tableau imbriqué", portee)
            for paragraphe in cellule.contenu:
                if paragraphe.sorte is not SorteElementDocs.PARAGRAPHE:
                    continue
                for cle in _cles(paragraphe.texte):
                    if marque is not None and cle == marque:
                        marque = None
                        continue
                    cles.append(cle)
        listes = _listes_de_ligne(lecture, cles)
        if listes:
            _constater_listes_melees(lecture, listes)
            modeles.append((rang, min(listes)))
        cles_des_lignes.append((cles, portee))

    modele = modeles[0][0] if modeles else None
    blocs: tuple[tuple[BlocTexte, ...], ...] = ()
    for rang, (cles, portee) in enumerate(cles_des_lignes):
        if rang == modele:
            blocs = _relever_ligne_modele(lecture, tableau.lignes[rang], modeles[0][1], portee)
            continue
        for cle in cles:
            if est_directive(cle):
                _directive_mal_placee(lecture, cle, "dans un tableau")
            else:
                lecture.ordinaire(cle, portee)
    _constater_lignes_conditionnelles(
        lecture, len(conditionnelles), len(tableau.lignes), bool(modeles), "Un tableau : "
    )
    if not modeles:
        return None, conditionnelles
    rang, liste = _ligne_modele_retenue(lecture, modeles)
    _constater_ligne_modele(lecture, tableau, rang, liste)
    ligne = tableau.lignes[rang]
    repete = TableauRepete(
        onglet=onglet,
        debut=element.debut,
        fin=element.fin,
        liste=liste,
        ligne_modele=rang,
        fin_ligne_modele=ligne.fin,
        cellules=tuple(cellule.texte.removesuffix("\n") for cellule in ligne.cellules),
        blocs=blocs,
    )
    return repete, conditionnelles


def _relever_ligne_modele(
    lecture: _Lecture, ligne: LigneTableauDocs, liste: str, portee: frozenset[str]
) -> tuple[tuple[BlocTexte, ...], ...]:
    """Les balises de la ligne modèle d'un tableau Docs, cellule par cellule, et les blocs de
    chaque cellule (`_Lecture.lire_blocs`) : une balise d'élément y est celle de l'élément de la
    ligne, une balise ordinaire est relevée avec les blocs qui la contiennent."""
    blocs: list[tuple[BlocTexte, ...]] = []
    for cellule in ligne.cellules:
        lus, autres = lecture.lire_blocs(
            cellule.texte.removesuffix("\n"), liste, "Une ligne modèle : "
        )
        for bloc in lus:
            lecture.enregistrer_unite(bloc.nom, bloc.condition, bloc.element, portee | bloc.parents)
        blocs.append(tuple(lus))
        for trouve, unites in autres:
            cle = trouve.group(1)
            if est_directive(cle):
                _directive_mal_placee(lecture, cle, "dans un tableau")
            elif _liste_de(cle, lecture.designee) is not None:
                lecture.dans_modele.add(cle)
            else:
                lecture.ordinaire(cle, portee | unites)
    return tuple(blocs)


def _protege(corps: Sequence[ElementDocs], rang: int) -> bool:
    if rang == len(corps) - 1:
        return True
    return corps[rang + 1].sorte in (
        SorteElementDocs.TABLEAU,
        SorteElementDocs.SOMMAIRE,
        SorteElementDocs.SAUT_DE_SECTION,
    )


@dataclass
class _Ouvert:
    #: Nommé à l'ouverture : les balises qu'il contient le citent avant qu'il ne se ferme.
    nom: str
    condition: Condition | None
    paragraphe: ParagrapheMarque
    listes: set[str] = field(default_factory=set)


def _dans_la_pile(pile: Sequence[_Ouvert]) -> frozenset[str]:
    return frozenset(ouvert.nom for ouvert in pile)


def analyser_document(structure: StructureDocument, *, cible: str = CIBLE_ETUDE) -> AnalyseDocs:
    """Rendus et constats d'un Google Docs (GEN-09, GEN-10, GEN-14).

    Parcourt le corps de chaque onglet au premier niveau : un paragraphe qui ne porte qu'une
    balise de bloc ouvre ou ferme un bloc, un paragraphe dont le texte porte des blocs entiers
    est un paragraphe à blocs, un tableau dont une ligne porte des balises d'élément
    est un tableau à lignes répétées. En-têtes, pieds de page et tableaux imbriqués ne portent
    aucun rendu : une directive y est un constat, une balise d'élément y est ordinaire.

    Dans une ligne de tableau, toute clé `<élément>.<champ>` d'un élément connu compte, champ
    inconnu compris — c'est ainsi qu'un champ mal écrit devient un constat plutôt qu'une clé
    ordinaire. `cible` : celle du type ; l'élément qu'elle désigne n'a que des balises
    ordinaires (`LISTE_DESIGNEE_PAR_CIBLE`). Le template et sa copie s'analysent avec la même.

    Une ligne d'un tableau du corps dont la première cellule s'ouvre sur `{{#if …}}` est une
    **ligne conditionnelle** (GEN-14). Chaque balise ordinaire posée dans un bloc ou une ligne
    conditionnels est relevée avec les unités qui la contiennent (`AnalyseDocs.portees`).
    """
    lecture = _Lecture(designee=LISTE_DESIGNEE_PAR_CIBLE.get(cible))
    tableaux: list[TableauRepete] = []
    blocs: list[BlocDocs] = []
    lignes: list[LigneDocs] = []
    paragraphes: list[ParagrapheABlocs] = []
    for onglet in structure.onglets:
        for segment in (*onglet.entetes.values(), *onglet.pieds.values()):
            _relever_hors_corps(lecture, segment, "dans un en-tête ou un pied de page")
            for paragraphe in _paragraphes(segment):
                lecture.relever_signatures(
                    paragraphe.texte,
                    "En-tête ou pied de page",
                    "répétée sur chaque page par l'en-tête ou le pied de page",
                )
        for paragraphe in _paragraphes(onglet.corps):
            lecture.relever_signatures(paragraphe.texte, "Corps du document")
        pile: list[_Ouvert] = []
        for rang, element in enumerate(onglet.corps):
            if element.tableau is not None:
                repete, conditionnelles = _ligne_modele(
                    lecture, element.tableau, element, onglet.onglet_id, _dans_la_pile(pile)
                )
                lignes.extend(conditionnelles)
                if repete is not None:
                    tableaux.append(repete)
                    if pile:
                        pile[-1].listes.add(repete.liste)
                continue
            if element.sorte is not SorteElementDocs.PARAGRAPHE:
                continue
            paragraphe = _lire_paragraphe(
                lecture, onglet.corps, rang, pile, blocs, onglet.onglet_id
            )
            if paragraphe is not None:
                paragraphes.append(paragraphe)
        if pile:
            lecture.constater(
                CodeConstat.BLOC_NON_FERME,
                "Un bloc « {{#if …}} » n'est jamais fermé : ajoutez « {{/if}} », seul dans son "
                "paragraphe, à la fin du bloc.",
            )
    composition = (lecture.dans_modele - lecture.hors_modele) | lecture.directives
    return AnalyseDocs(
        tableaux=tuple(tableaux),
        blocs=tuple(blocs),
        constats=tuple(lecture.constats),
        cles_composition=frozenset(composition),
        cles_conditions=tuple(lecture.cles_conditions),
        lignes=tuple(lignes),
        portees=lecture.portees(),
        parents=dict(lecture.parents),
        paragraphes=tuple(paragraphes),
    )


def _lire_paragraphe(
    lecture: _Lecture,
    corps: Sequence[ElementDocs],
    rang: int,
    pile: list[_Ouvert],
    blocs: list[BlocDocs],
    onglet: str,
) -> ParagrapheABlocs | None:
    """Un paragraphe du corps : balise de bloc seule, texte à blocs `{{#if …}}…{{/if}}`
    (rendu s'il en porte), ou texte à balises ordinaires."""
    element = corps[rang]
    texte = _texte_paragraphe(element)
    cles = _cles(element.texte)
    directives = [cle for cle in cles if est_directive(cle)]
    dans = _dans_la_pile(pile)
    lecture.directives.update(directives)
    # Chaque balise de l'ancienne syntaxe a son constat ; aucune n'est lue plus loin.
    anciennes = [cle for cle in directives if lecture.ancienne_syntaxe(cle)]
    marque = ParagrapheMarque(element.debut, element.fin, _protege(corps, rang))
    if directives and not anciennes and _MOTIF_MARQUEUR.fullmatch(texte.strip()) is None:
        return _paragraphe_a_blocs(lecture, marque, texte, directives, dans, onglet)
    for cle in cles:
        if not est_directive(cle):
            lecture.ordinaire(cle, dans)
    if not directives or anciennes:
        return None
    directive = lire_directive(directives[0])
    assert directive is not None
    if directive.nom == "if":
        # Le constat d'une condition illisible ne nomme pas de lieu, celui de `lire_si` si.
        condition = lecture.condition(directive.parametre)
        nom = lecture.nommer("bloc")
        if condition is not None:
            lecture.lire_si(condition, lieu="Un bloc : ")
            lecture.enregistrer_unite(nom, condition, None, _dans_la_pile(pile))
        pile.append(_Ouvert(nom, condition, marque))
        return None
    if directive.nom == "/if":
        if not pile:
            lecture.constater(
                CodeConstat.FERMETURE_SANS_OUVERTURE,
                "Une balise « {{/if}} » ne ferme aucun bloc : retirez-la, ou ajoutez le "
                "« {{#if …}} » qui l'ouvre.",
            )
            return None
        ouvert = pile.pop()
        if ouvert.condition is not None:
            blocs.append(
                BlocDocs(
                    nom=ouvert.nom,
                    onglet=onglet,
                    condition=ouvert.condition,
                    ouverture=ouvert.paragraphe,
                    fermeture=marque,
                    listes_encadrees=frozenset(ouvert.listes),
                )
            )
        return None
    _directive_inconnue_docs(lecture, directives[0])
    return None


def _equilibree(directives: Sequence[str]) -> bool:
    """Chaque `{{/if}}` ferme un `{{#if …}}` qui le précède, et chaque `{{#if …}}` est fermé."""
    profondeur = 0
    for cle in directives:
        directive = lire_directive(cle)
        if directive is not None and directive.nom in ("if", "/if"):
            profondeur += 1 if directive.nom == "if" else -1
            if profondeur < 0:
                return False
    return profondeur == 0


def _paragraphe_a_blocs(
    lecture: _Lecture,
    paragraphe: ParagrapheMarque,
    texte: str,
    directives: Sequence[str],
    dans: frozenset[str],
    onglet: str,
) -> ParagrapheABlocs | None:
    """Un paragraphe du corps dont les balises de bloc partagent le texte : ses blocs
    `{{#if …}}…{{/if}}`, ouverts et fermés dans le paragraphe (`_Lecture.lire_blocs`), et ses
    balises ordinaires, relevées avec les blocs qui les contiennent et ceux du corps (`dans`).

    Une balise qui ne s'y apparie pas est le plus souvent celle d'un bloc de paragraphes collée
    à du texte : le constat dit les deux écritures, et le paragraphe n'est pas lu plus loin."""
    if not _equilibree(directives):
        for cle in _cles(texte):
            if not est_directive(cle):
                lecture.ordinaire(cle, dans)
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"Un paragraphe : « {texte.strip()[:60]} » porte une balise de bloc qui ne s'y "
            "apparie pas. Un bloc de plusieurs paragraphes s'écrit avec « {{#if …}} » et "
            "« {{/if}} » chacun seul dans son paragraphe ; un bloc dans une phrase, avec ses "
            "deux balises dans le même paragraphe.",
        )
        return None
    lus, autres = lecture.lire_blocs(texte, None, "Un paragraphe : ")
    for bloc in lus:
        lecture.enregistrer_unite(bloc.nom, bloc.condition, None, dans | bloc.parents)
    for trouve, unites in autres:
        cle = trouve.group(1)
        if est_directive(cle):
            _directive_inconnue_docs(lecture, cle)
        else:
            lecture.ordinaire(cle, dans | unites)
    if not lus:
        return None
    return ParagrapheABlocs(onglet, paragraphe, texte, tuple(lus))


def _directive_inconnue_docs(lecture: _Lecture, cle: str) -> None:
    lecture.constater(
        CodeConstat.DIRECTIVE_INCONNUE,
        f"La balise « {{{{{cle}}}}} » n'est pas une balise de bloc d'un Google Docs : "
        "« {{#if <condition>}} » et « {{/if}} » seulement.",
    )


# --------------------------------------------------------------------------------------
# Slides
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DirectiveDiapositive:
    """Directive des notes d'une diapositive, ou du titre d'un groupe (`objet`)."""

    diapositive: str
    directive: Directive
    objet: str | None = None


#: Directives qui composent une diapositive entière : une seule par diapositive.
_DIRECTIVES_DE_RENDU: Final[frozenset[str]] = frozenset({"repeat", "grid", "timeline"})

#: Largeur minimale d'une colonne de temps de l'échéancier, en points : Slides refuserait une
#: colonne plus étroite (32 pt, à confirmer : `INTEGRATIONS.md` §7).
LARGEUR_MINIMALE_COLONNE_PT: Final = 32.0

#: Marge interne d'une zone de texte Slides, en points, de chaque côté : 0,1 pouce, le défaut
#: de Slides. L'API ne la rend pas : approximation, comme l'estimation des lignes
#: (`rendus/diapositive.py`).
MARGE_INTERNE_PT: Final = 7.2


@dataclass(frozen=True, slots=True)
class CadreRepete:
    """Forme d'une diapositive répétée qui porte des balises d'élément : la taille de son texte
    est choisie pour chaque copie (GEN-12)."""

    object_id: str
    texte: TexteSlides
    #: Surface de texte, en points, marges internes retirées.
    largeur_pt: float
    hauteur_pt: float
    #: Groupes conditionnels qui le contiennent : retiré avec l'un d'eux, il n'est plus ajusté.
    groupes: frozenset[str] = frozenset()

    @property
    def taille_modele(self) -> float | None:
        """Plus grande taille de police posée sur le texte ; `None` si toutes sont héritées du
        thème, que la lecture ne rend pas — le cadre n'est alors ni ajusté ni signalé."""
        tailles = [f.taille_police_pt for f in self.texte.fragments if f.taille_police_pt]
        return max(tailles, default=None)


@dataclass(frozen=True, slots=True)
class BaliseRepetee:
    """Balise d'élément d'une diapositive répétée, sous sa forme littérale dans le template."""

    forme: str
    champ: str
    #: Pour chaque occurrence, les groupes conditionnels qui la contiennent : la balise n'est
    #: attendue sur une copie que si une occurrence au moins échappe aux groupes retirés.
    groupes: tuple[frozenset[str], ...] = (frozenset(),)


@dataclass(frozen=True, slots=True)
class TexteRepete:
    """Forme d'une diapositive répétée dont le texte porte des blocs `{{#if …}}…{{/if}}`
    (GEN-14), décidés pour chaque copie (`texte_conditionnel`)."""

    object_id: str
    texte: TexteSlides
    blocs: tuple[BlocTexte, ...]
    #: Groupes conditionnels qui la contiennent : retirée avec l'un d'eux.
    groupes: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class RepetitionDiapositive:
    """Diapositive `{{#repeat <liste>}}` (GEN-12) : reproduite une fois par élément."""

    diapositive: str
    liste: str
    balises: tuple[BaliseRepetee, ...] = ()
    cadres: tuple[CadreRepete, ...] = ()
    textes: tuple[TexteRepete, ...] = ()


@dataclass(frozen=True, slots=True)
class TableauSlidesRepete:
    """Tableau Slides à lignes répétées (GEN-10), et la géométrie de sa zone."""

    diapositive: str
    tableau: str
    liste: str
    #: Rang de la ligne modèle ; celles d'avant forment l'en-tête, celles d'après les lignes
    #: fixes.
    ligne_modele: int
    nb_lignes: int
    #: Texte de chaque cellule de la ligne modèle, sans le retour à la ligne final.
    cellules: tuple[str, ...]
    #: Taille de police de chaque cellule modèle (la première posée), `None` si héritée.
    tailles: tuple[float | None, ...]
    zone: ZoneTableau
    #: La forme « zone », retirée du document composé.
    zone_objet: str
    #: Blocs `{{#if …}}…{{/if}}` de chaque cellule de la ligne modèle, comme en Docs.
    blocs: tuple[tuple[BlocTexte, ...], ...] = ()
    #: Largeur de chaque cellule de la ligne modèle, en points ; vide si le template ne la
    #: donne pas : la hauteur des lignes ne s'estime alors pas.
    largeurs: tuple[float, ...] = ()
    #: Cellules de chaque ligne fixe, dont le texte borne le tassement de la ligne.
    cellules_fixes: tuple[tuple[CelluleMesuree, ...], ...] = ()

    @property
    def lignes_fixes(self) -> range:
        return range(self.ligne_modele + 1, self.nb_lignes)


@dataclass(frozen=True, slots=True)
class CelluleMesuree:
    """Cellule d'une ligne fixe d'un tableau à lignes répétées : texte du template (balises
    ordinaires comprises), taille de police (`None` si héritée) et largeur, en points."""

    texte: str
    taille: float | None
    largeur: float


@dataclass(frozen=True, slots=True)
class ConditionDiapositive:
    """`{{#if …}}` dans les notes : la diapositive est gardée ou supprimée (GEN-14)."""

    nom: str
    diapositive: str
    condition: Condition
    #: Listes des rendus de la diapositive (répétée, tableau) : vides, elles la retirent.
    listes_encadrees: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class GroupeConditionnel:
    """`{{#if …}}` dans le titre du texte alternatif d'un groupe de formes (GEN-14)."""

    nom: str
    diapositive: str
    groupe: str
    condition: Condition
    #: Groupes conditionnels qui le contiennent : retiré avec l'un d'eux.
    parents: frozenset[str] = frozenset()
    #: Sur une diapositive répétée, la liste dont la condition interroge l'élément : le groupe
    #: est décidé, et retiré, copie par copie.
    element: str | None = None


@dataclass(frozen=True, slots=True)
class LigneSlides:
    """Ligne conditionnelle d'un tableau (GEN-14) : `{{#if …}}` en tête de sa première cellule.
    Gardée, elle perd sa balise `[debut, fin[` (UTF-16, dans le texte de la cellule) ;
    retirée, elle part entière."""

    nom: str
    diapositive: str
    tableau: str
    ligne: int
    condition: Condition
    debut: int
    fin: int
    #: Comme `GroupeConditionnel.element` : la ligne est décidée copie par copie.
    element: str | None = None
    #: Groupes conditionnels qui contiennent son tableau : retirée avec l'un d'eux.
    groupes: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class DirectiveNotes:
    """Une directive dans la forme des notes, `[debut, fin[` en unités UTF-16 — sa ligne entière,
    retour à la ligne compris, quand elle l'occupe seule. La génération la retire."""

    diapositive: str
    notes: str
    debut: int
    fin: int


@dataclass(frozen=True, slots=True)
class OccurrenceElement:
    """Une balise d'élément dans le texte d'une forme, `[debut, fin[` en indices de l'API."""

    debut: int
    fin: int
    champ: str


@dataclass(frozen=True, slots=True)
class TexteCarte:
    """Forme d'une carte qui porte des balises d'élément, remplies en place (GEN-11)."""

    object_id: str
    #: Dans l'ordre du texte.
    occurrences: tuple[OccurrenceElement, ...]
    #: Groupes conditionnels qui la contiennent : retirée avec l'un d'eux, elle n'est pas remplie.
    groupes: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class CarteGrille:
    """Une carte : un groupe de formes, et ce que la composition y vise."""

    groupe: str
    #: Translation du groupe, en EMU : une carte « option » se déplace d'une carte à l'autre.
    x_emu: float
    y_emu: float
    textes: tuple[TexteCarte, ...]
    #: Le groupe et tout ce qu'il contient : identifiants à imposer à sa copie.
    objets: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class VarianteGrille:
    """Une diapositive `{{#grid <liste>}}` : une variante de la grille (GEN-11)."""

    diapositive: str
    #: Dans le sens de lecture : rangées de haut en bas, chacune de gauche à droite.
    cartes: tuple[CarteGrille, ...]
    #: Carte au texte alternatif « option » : le style des éléments optionnels.
    option: CarteGrille | None
    #: Éléments de la diapositive, à tous les niveaux, et les groupes conditionnels qui
    #: contiennent chacun : identifiants imposés à chaque copie, hors groupes retirés.
    objets: tuple[tuple[str, frozenset[str]], ...]


@dataclass(frozen=True, slots=True)
class GrilleCartes:
    """Les variantes d'une grille, dans l'ordre de la présentation : une grille par liste."""

    liste: str
    variantes: tuple[VarianteGrille, ...]


@dataclass(frozen=True, slots=True)
class JalonLegende:
    """Forme de la légende reproduite sur chaque jalon (GEN-13) : son centre, en EMU."""

    object_id: str
    centre_x_emu: float
    centre_y_emu: float


@dataclass(frozen=True, slots=True)
class EcheancierSlides:
    """Diapositive `{{#timeline}}` (GEN-13) : son tableau, sa zone et sa légende."""

    diapositive: str
    tableau: str
    #: Rang de la ligne modèle ; la ligne qui la précède reçoit les unités de temps.
    ligne_modele: int
    #: Colonnes de libellé : celles, en tête de ligne, dont la cellule modèle porte du texte.
    #: Les suivantes sont les colonnes de temps.
    colonnes_libelle: int
    nb_colonnes: int
    #: Texte et taille de police de chaque cellule de libellé de la ligne modèle.
    cellules: tuple[str, ...]
    tailles: tuple[float | None, ...]
    #: Colonnes de temps dont la cellule d'en-tête porte un texte, à vider avant d'écrire.
    entetes_ecrites: tuple[int, ...]
    taille_entete: float | None
    zone: ZoneEcheancier
    #: La forme « zone », retirée du document composé.
    zone_objet: str
    #: Abscisse du début des colonnes de temps, ordonnée du haut de la première ligne
    #: d'éléments, hauteur d'une ligne d'éléments : en EMU.
    x_temps_emu: float
    y_lignes_emu: float
    hauteur_ligne_emu: float
    #: Couleur de chaque style de barre (`StyleBarre` : phase, recette, option).
    couleurs: Mapping[str, Couleur]
    #: Forme de la légende de chaque jalon (`NatureJalon` : envoye, valide).
    jalons: Mapping[str, JalonLegende]
    #: Largeur de chaque colonne de libellé, en points : un libellé qui passe à la ligne relève
    #: la hauteur sous laquelle les lignes ne se tassent pas.
    largeurs_libelle: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class BalisePagination:
    """`{{#page Budget}}`, `{{#pages}}`, `{{#appendix_pages}}` ou `{{#continued}}` dans le texte
    d'une diapositive (GEN-13, GEN-15), sous sa forme littérale."""

    diapositive: str
    forme: str
    nom: str
    parametre: str = ""


@dataclass(frozen=True, slots=True)
class AnalysePresentation:
    directives: tuple[DirectiveDiapositive, ...] = ()
    constats: tuple[Constat, ...] = ()
    #: Identifiants des diapositives, dans l'ordre de la présentation.
    diapositives: tuple[str, ...] = ()
    #: Identifiants de tous les objets lus (diapositives, éléments, notes) : un identifiant
    #: imposé à une copie doit en différer.
    identifiants: frozenset[str] = frozenset()
    tableaux: tuple[TableauSlidesRepete, ...] = ()
    repetitions: tuple[RepetitionDiapositive, ...] = ()
    conditions: tuple[ConditionDiapositive, ...] = ()
    groupes: tuple[GroupeConditionnel, ...] = ()
    notes: tuple[DirectiveNotes, ...] = ()
    grilles: tuple[GrilleCartes, ...] = ()
    echeanciers: tuple[EcheancierSlides, ...] = ()
    paginations: tuple[BalisePagination, ...] = ()
    #: Comme `AnalyseDocs.cles_composition` : directives, et balises d'élément qui ne figurent
    #: que sur des diapositives répétées, dans des cartes ou dans des lignes modèles.
    cles_composition: frozenset[str] = frozenset()
    #: Balises ordinaires que les conditions `is` interrogent, dans l'ordre de lecture.
    cles_conditions: tuple[str, ...] = ()
    lignes: tuple[LigneSlides, ...] = ()
    #: Comme `AnalyseDocs.portees` : les diapositives, groupes et lignes conditionnels qui
    #: contiennent chaque occurrence d'une balise ordinaire posée dans l'un d'eux.
    portees: Mapping[str, tuple[frozenset[str], ...]] = field(default_factory=dict)
    #: Comme `AnalyseDocs.parents`.
    parents: Mapping[str, frozenset[str]] = field(default_factory=dict)

    @property
    def porte_des_rendus(self) -> bool:
        return bool(
            self.tableaux
            or self.repetitions
            or self.conditions
            or self.groupes
            or self.grilles
            or self.echeanciers
            or self.paginations
            or self.notes
            or self.lignes
        )

    def conditionnels(self) -> list[BlocConditionnel]:
        """Diapositives, groupes, lignes conditionnels, puis blocs du texte des diapositives
        répétées et des lignes modèles, tels que `conditions.decider` les reçoit."""
        blocs_texte = [b for r in self.repetitions for t in r.textes for b in t.blocs] + [
            b for t in self.tableaux for cellule in t.blocs for b in cellule
        ]
        return _conditions_lues(
            self.conditions, (*self.groupes, *self.lignes, *blocs_texte), self.parents
        )

    @property
    def porte_un_echeancier(self) -> bool:
        """Un échéancier se compose : il lit la durée de la recette et la date de signature, et
        place une recette après chaque phase qui livre — le rattachement des livrables (GEN-13,
        GEN-16)."""
        return bool(self.echeanciers)

    @property
    def listes(self) -> frozenset[str]:
        """Listes dont la composition demande le nombre d'éléments."""
        conditionnees = _listes_conditionnees(self.conditionnels())
        rendues = (
            {t.liste for t in self.tableaux}
            | {r.liste for r in self.repetitions}
            | {g.liste for g in self.grilles}
        )
        if self.echeanciers:
            rendues |= {"phases", "livrables"}
        return frozenset(rendues | conditionnees)


#: Texte alternatif (titre) des formes que le template nomme pour un rendu Slides.
TITRE_ZONE: Final = "zone"
TITRE_OPTION: Final = "option"
#: Formes des jalons de la légende de l'échéancier → la nature du jalon qu'elles dessinent.
TITRES_LEGENDE: Final[Mapping[str, NatureJalon]] = {
    "milestone sent": NatureJalon.ENVOYE,
    "milestone validated": NatureJalon.VALIDE,
}
#: Formes de la légende de l'échéancier dont le remplissage colore les barres → leur style.
TITRES_COULEURS: Final[Mapping[str, StyleBarre]] = {
    "phase": StyleBarre.PHASE,
    "acceptance": StyleBarre.RECETTE,
    "option": StyleBarre.OPTION,
}
#: Anciens titres français de la légende → le titre anglais, comme `ANCIENNES_DIRECTIVES` :
#: jamais lus, ils ne servent qu'au constat qui donne le titre attendu.
ANCIENS_TITRES: Final[Mapping[str, str]] = {
    "recette": "acceptance",
    "jalon envoye": "milestone sent",
    "jalon valide": "milestone validated",
}


def _titre(element: ElementPage) -> str:
    """Titre du texte alternatif, comparé sans casse ni accents : « Milestone Sent » vaut
    « milestone sent »."""
    return _sans_accents(element.titre)


def _listes_d_element(element: ElementPage, designee: str | None) -> set[str]:
    """Listes des balises d'élément que porte un élément (forme, tableau, groupe)."""
    textes: list[str] = []
    if element.texte is not None:
        textes.append(element.texte.texte)
    if element.tableau is not None:
        textes.extend(c.texte.texte for ligne in element.tableau.lignes for c in ligne.cellules)
    listes: set[str] = set()
    for texte in textes:
        for cle in _cles(texte):
            analyse = _element(cle, designee)
            if analyse is not None:
                listes.add(analyse[0])
    for enfant in element.enfants:
        listes |= _listes_d_element(enfant, designee)
    return listes


@dataclass
class _LecturePresentation:
    """Ce que l'analyse d'une présentation accumule, diapositive après diapositive — interne."""

    directives: list[DirectiveDiapositive] = field(default_factory=list)
    diapositives: list[str] = field(default_factory=list)
    identifiants: set[str] = field(default_factory=set)
    tableaux: list[TableauSlidesRepete] = field(default_factory=list)
    repetitions: list[RepetitionDiapositive] = field(default_factory=list)
    conditions: list[ConditionDiapositive] = field(default_factory=list)
    groupes: list[GroupeConditionnel] = field(default_factory=list)
    notes: list[DirectiveNotes] = field(default_factory=list)
    grilles: dict[str, list[VarianteGrille]] = field(default_factory=dict)
    echeanciers: list[EcheancierSlides] = field(default_factory=list)
    paginations: list[BalisePagination] = field(default_factory=list)
    lignes: list[LigneSlides] = field(default_factory=list)


def analyser_presentation(
    structure: StructurePresentation, *, cible: str = CIBLE_ETUDE
) -> AnalysePresentation:
    """Rendus et constats d'un Google Slides (GEN-09 à GEN-15).

    Lit les directives des notes du présentateur et celles du titre d'un groupe (`{{#if …}}`),
    vérifie leur nom, leur liste et leur condition, et ce que chacune attend sur sa diapositive :
    des cartes pour une grille, un tableau modèle, une zone et la légende pour l'échéancier, une
    zone assez grande pour un tableau à ligne modèle, une section ouverte pour `{{#page …}}`.
    Rend aussi ce que l'exécuteur Slides compose : tableaux à lignes répétées, diapositives
    répétées, grilles de cartes, échéanciers, diapositives et groupes conditionnels, balises de
    pagination, directives à retirer des notes. `cible` : comme pour `analyser_document`.

    Comme en Docs, une ligne de tableau dont la première cellule s'ouvre sur `{{#if …}}` est
    conditionnelle (GEN-14), et les balises ordinaires sont relevées avec les diapositives,
    groupes et lignes conditionnels qui les contiennent (`AnalysePresentation.portees`).
    """
    lecture = _Lecture(designee=LISTE_DESIGNEE_PAR_CIBLE.get(cible))
    resultat = _LecturePresentation()
    for diapositive in structure.diapositives:
        _lire_diapositive(lecture, resultat, diapositive)
    _verifier_grilles(lecture, resultat.grilles)
    _verifier_renvois(lecture, resultat)
    return AnalysePresentation(
        directives=tuple(resultat.directives),
        constats=tuple(lecture.constats),
        diapositives=tuple(resultat.diapositives),
        identifiants=frozenset(resultat.identifiants),
        tableaux=tuple(resultat.tableaux),
        repetitions=tuple(resultat.repetitions),
        conditions=tuple(resultat.conditions),
        groupes=tuple(resultat.groupes),
        notes=tuple(resultat.notes),
        grilles=tuple(
            GrilleCartes(liste, tuple(variantes)) for liste, variantes in resultat.grilles.items()
        ),
        echeanciers=tuple(resultat.echeanciers),
        paginations=tuple(resultat.paginations),
        cles_composition=frozenset(
            (lecture.dans_modele - lecture.hors_modele) | lecture.directives
        ),
        cles_conditions=tuple(lecture.cles_conditions),
        lignes=tuple(resultat.lignes),
        portees=lecture.portees(),
        parents=dict(lecture.parents),
    )


def _lire_diapositive(
    lecture: _Lecture, resultat: _LecturePresentation, diapositive: Diapositive
) -> None:
    lieu = f"Diapositive {diapositive.rang + 1}"
    elements = list(diapositive.elements_a_plat())
    resultat.diapositives.append(diapositive.object_id)
    resultat.identifiants.add(diapositive.object_id)
    resultat.identifiants.update(e.object_id for e in elements)
    if diapositive.notes_object_id:
        resultat.identifiants.add(diapositive.notes_object_id)

    lues = [
        DirectiveDiapositive(diapositive.object_id, directive)
        for cle in _cles(diapositive.notes)
        if (directive := lire_directive(cle)) is not None
    ]
    lues += [
        DirectiveDiapositive(diapositive.object_id, directive, e.object_id)
        for e in elements
        if e.sorte is SorteElement.GROUPE
        for cle in _cles(e.titre)
        if (directive := lire_directive(cle)) is not None
    ]
    conditions = [_verifier_directive_slides(lecture, lue, lieu, elements) for lue in lues]
    resultat.directives.extend(lues)
    resultat.notes.extend(_directives_notes(diapositive))

    noms = {lue.directive.nom for lue in lues if lue.objet is None}
    if len(noms & _DIRECTIVES_DE_RENDU) > 1:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{lieu} : une diapositive ne porte qu'un rendu - « {{{{#repeat}}}} », "
            "« {{#grid}} » ou « {{#timeline}} ».",
        )
    repetee = _liste_repetee(lecture, lues, lieu, "repeat")
    grille = _liste_repetee(lecture, lues, lieu, "grid")
    _relever_signatures_slides(lecture, diapositive, elements, lieu, repetee)
    elements_conditions = _lire_conditions_slides(lecture, lues, conditions, repetee, lieu)
    conditionnels = {
        e.object_id
        for e in elements
        if e.sorte is SorteElement.GROUPE and any(est_directive(cle) for cle in _cles(e.titre))
    }
    ancetres = _ancetres_conditionnels(diapositive.elements, conditionnels)
    # Un tableau d'échéancier ou une carte de grille porte des balises d'élément sans être un
    # tableau à lignes répétées : leur rendu est un autre.
    modeles: dict[str, int] = {}
    cartes: frozenset[str] = frozenset()
    listes = {repetee} if repetee else set()
    if "timeline" in noms:
        echeancier = _echeancier(lecture, diapositive, elements, lieu)
        if echeancier is not None:
            modeles[echeancier[0]] = echeancier[1]
            if echeancier[2] is not None:
                resultat.echeanciers.append(echeancier[2])
        listes.add("phases")
    elif grille is not None:
        variante = _variante(lecture, diapositive, grille, ancetres, lieu)
        resultat.grilles.setdefault(grille, []).append(variante)
        cartes = frozenset(
            carte.groupe
            for carte in (*variante.cartes, *([variante.option] if variante.option else []))
        )
        listes.add(grille)
    else:
        for element in elements:
            if element.tableau is None:
                continue
            repete = _tableau_repete(lecture, diapositive, element, repetee, elements, lieu)
            if repete is None:
                continue
            modeles[element.object_id] = repete[0]
            if repete[1] is not None:
                resultat.tableaux.append(repete[1])
        if len(modeles) > 1:
            lecture.constater(
                CodeConstat.LIGNE_MODELE_MULTIPLE,
                f"{lieu} : une diapositive ne porte qu'un tableau à lignes répétées.",
            )

    if cartes & conditionnels:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{lieu} : une carte de la grille n'est pas un groupe conditionnel ; la condition se "
            "pose sur un groupe qu'elle contient.",
        )
    # Noms des unités conditionnelles, connus avant le relevé : ses balises les citent.
    noms_unites = {
        rang: f"diapositive {diapositive.object_id} #{rang}"
        if lue.objet is None
        else f"groupe {lue.objet} #{rang}"
        for rang, (lue, condition) in enumerate(zip(lues, conditions, strict=True))
        if condition is not None
    }
    unites_groupes: dict[str, frozenset[str]] = {}
    for rang, nom in noms_unites.items():
        objet = lues[rang].objet
        if objet is not None:
            unites_groupes[objet] = unites_groupes.get(objet, frozenset()) | {nom}
    lignes, marques = _lignes_conditionnelles_slides(
        lecture, diapositive, elements, modeles, lieu, repetee, ancetres
    )
    resultat.lignes.extend(lignes)
    tableaux = {
        rang: t
        for rang, t in enumerate(resultat.tableaux)
        if t.diapositive == diapositive.object_id
    }
    releve = _Releve(
        diapositive=diapositive.object_id,
        lieu=lieu,
        repetee=repetee,
        modeles=modeles,
        conditionnels=conditionnels,
        cartes=cartes,
        liste_cartes=grille,
        unites_diapositive=frozenset(
            nom for rang, nom in noms_unites.items() if lues[rang].objet is None
        ),
        unites_groupes=unites_groupes,
        marques_lignes=marques,
        listes_tableaux={t.tableau: t.liste for t in tableaux.values()},
    )
    for ligne in lignes:
        lecture.enregistrer_unite(
            ligne.nom, ligne.condition, ligne.element, releve.unites(ligne.groupes, None)
        )
    occurrences = _relever_slides(lecture, releve, diapositive.elements, resultat.paginations)
    for rang, repete in tableaux.items():
        resultat.tableaux[rang] = replace(
            repete,
            blocs=tuple(
                releve.blocs.get((repete.tableau, repete.ligne_modele, colonne), ())
                for colonne in range(len(repete.cellules))
            ),
        )
    if repetee is not None:
        par_objet = {e.object_id: e for e in elements}
        resultat.repetitions.append(
            RepetitionDiapositive(
                diapositive=diapositive.object_id,
                liste=repetee,
                balises=_balises_repetees(occurrences),
                cadres=_cadres_repetes(lecture, elements, repetee, ancetres),
                textes=tuple(
                    TexteRepete(
                        object_id=objet,
                        texte=texte,
                        blocs=blocs,
                        groupes=ancetres.get(objet, frozenset()),
                    )
                    for (objet, rang, _), blocs in releve.blocs.items()
                    if rang is None and blocs and (texte := par_objet[objet].texte) is not None
                ),
            )
        )
    listes |= {t.liste for t in resultat.tableaux if t.diapositive == diapositive.object_id}
    for rang, (lue, condition) in enumerate(zip(lues, conditions, strict=True)):
        if condition is None:
            continue
        if lue.objet is None:
            lecture.enregistrer_unite(noms_unites[rang], condition, None, frozenset())
            resultat.conditions.append(
                ConditionDiapositive(
                    nom=noms_unites[rang],
                    diapositive=diapositive.object_id,
                    condition=condition,
                    listes_encadrees=frozenset(listes),
                )
            )
        else:
            lecture.enregistrer_unite(
                noms_unites[rang],
                condition,
                elements_conditions.get(rang),
                releve.unites(ancetres.get(lue.objet, frozenset()), None),
            )
            resultat.groupes.append(
                GroupeConditionnel(
                    nom=noms_unites[rang],
                    diapositive=diapositive.object_id,
                    groupe=lue.objet,
                    condition=condition,
                    parents=ancetres.get(lue.objet, frozenset()),
                    element=elements_conditions.get(rang),
                )
            )


def _relever_signatures_slides(
    lecture: _Lecture,
    diapositive: Diapositive,
    elements: Sequence[ElementPage],
    lieu: str,
    repetee: str | None,
) -> None:
    """Les directives de signature d'une diapositive : dans le texte de ses formes et de ses
    tableaux ; une diapositive répétée les reproduirait, les notes et le texte alternatif
    n'arrivent pas au PDF."""
    repetition = None if repetee is None else f"sur une diapositive répétée sur les {repetee}"
    for element in elements:
        textes = [element.texte.texte] if element.texte is not None else []
        if element.tableau is not None:
            textes += [
                cellule.texte.texte
                for ligne in element.tableau.lignes
                for cellule in ligne.cellules
            ]
        for texte in textes:
            lecture.relever_signatures(texte, lieu, repetition)
        lecture.relever_signatures(
            element.titre, lieu, "dans le texte alternatif d'une forme, absent du PDF"
        )
    lecture.relever_signatures(
        diapositive.notes, lieu, "dans les notes du présentateur, absentes du PDF"
    )


def _lire_conditions_slides(
    lecture: _Lecture,
    lues: Sequence[DirectiveDiapositive],
    conditions: list[Condition | None],
    repetee: str | None,
    lieu: str,
) -> dict[int, str]:
    """Les conditions des notes et des titres de groupe d'une diapositive, une fois connue sa
    liste répétée : rang de chaque condition qui interroge l'élément de la copie → sa liste.

    Dans les notes, une telle condition retirerait une copie entière : elle n'y est pas admise
    (constat), et sa condition est oubliée ; sur un groupe, elle est décidée copie par copie."""
    elements: dict[int, str] = {}
    for rang, (lue, condition) in enumerate(zip(lues, conditions, strict=True)):
        if condition is None:
            continue
        if lue.objet is None and repetee and _element_de(condition, lecture.designee) == repetee:
            lecture.constater(
                CodeConstat.DIRECTIVE_MAL_PLACEE,
                f"{lieu} : la condition sur « {condition.cible} » interroge l'élément de chaque "
                "copie : posez-la sur un groupe de la diapositive (titre de son texte "
                "alternatif), ou en bloc « {{#if …}}…{{/if}} » dans le texte d'une forme.",
            )
            conditions[rang] = None
            continue
        element = lecture.lire_si(condition, repetee if lue.objet else None, f"{lieu} : ")
        if element is not None:
            elements[rang] = element
    return elements


def _liste_repetee(
    lecture: _Lecture, lues: Sequence[DirectiveDiapositive], lieu: str, nom: str
) -> str | None:
    """La liste d'un `{{#repeat …}}` (ou d'un `{{#grid …}}`, selon `nom`) des notes, s'il y
    en a un et qu'il est recevable."""
    repetees = [
        lue.directive.parametre
        for lue in lues
        if lue.objet is None and lue.directive.nom == nom and lue.directive.parametre in LISTES
    ]
    if not repetees:
        return None
    if len(repetees) > 1:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{lieu} : une diapositive ne se répète que sur une liste.",
        )
    if repetees[0] == lecture.designee:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{lieu} : ce document désigne un seul élément des {repetees[0]} ; cette liste ne "
            "s'y répète pas.",
        )
        return None
    return repetees[0]


def _texte_cellule_slides(cellule: CelluleSlides) -> str:
    return cellule.texte.texte.removesuffix("\n")


def _tableau_repete(
    lecture: _Lecture,
    diapositive: Diapositive,
    element: ElementPage,
    repetee: str | None,
    elements: Sequence[ElementPage],
    lieu: str,
) -> tuple[int, TableauSlidesRepete | None] | None:
    """La ligne modèle d'un tableau Slides et, s'il est bien formé, son rendu (GEN-10).

    Sur une diapositive répétée, les balises de sa liste sont celles de l'élément de la copie,
    jamais une ligne modèle ; une ligne qui porte celles d'une autre liste est un constat.
    """
    tableau = element.tableau
    assert tableau is not None
    candidates: list[tuple[int, str]] = []
    for rang, ligne in enumerate(tableau.lignes):
        listes = _listes_de_ligne(lecture, _cles_ligne_slides(ligne), exclue=repetee)
        if listes:
            _constater_listes_melees(lecture, listes, lieu)
            candidates.append((rang, min(listes)))
    if not candidates:
        return None
    rang, liste = _ligne_modele_retenue(lecture, candidates, lieu)
    if repetee is not None:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{lieu} : un tableau à lignes répétées ne peut pas figurer sur une diapositive "
            "répétée.",
        )
        return rang, None
    _constater_ligne_modele(lecture, tableau, rang, liste, lieu)
    ligne = tableau.lignes[rang]
    zone = _zone_tableau(lecture, element, tableau, rang, elements, lieu, liste)
    if zone is None:
        return rang, None
    return rang, TableauSlidesRepete(
        diapositive=diapositive.object_id,
        tableau=element.object_id,
        liste=liste,
        ligne_modele=rang,
        nb_lignes=len(tableau.lignes),
        cellules=tuple(_texte_cellule_slides(c) for c in ligne.cellules),
        tailles=tuple(_taille_cellule(c) for c in ligne.cellules),
        zone=zone[0],
        zone_objet=zone[1],
        largeurs=tuple(_largeur_cellule(tableau, c) for c in ligne.cellules)
        if len(tableau.largeurs_colonnes_emu) == tableau.nb_colonnes
        else (),
        cellules_fixes=tuple(
            tuple(
                CelluleMesuree(
                    _texte_cellule_slides(c), _taille_cellule(c), _largeur_cellule(tableau, c)
                )
                for c in fixe.cellules
            )
            for fixe in tableau.lignes[rang + 1 :]
        )
        if len(tableau.largeurs_colonnes_emu) == tableau.nb_colonnes
        else (),
    )


def _largeur_cellule(tableau: TableauSlides, cellule: CelluleSlides) -> float:
    """Largeur d'une cellule, fusion comprise, en points."""
    colonnes = tableau.largeurs_colonnes_emu[
        cellule.colonne : cellule.colonne + max(1, cellule.fusion_colonnes)
    ]
    return en_points(sum(colonnes))


def _cles_ligne_slides(ligne: LigneTableauSlides) -> list[str]:
    return [cle for cellule in ligne.cellules for cle in _cles(cellule.texte.texte)]


#: Tableau et rang d'une ligne conditionnelle → clé de sa marque et nom de la ligne (`None`
#: si sa condition ne se lit pas).
MarquesLignes = Mapping[tuple[str, int], tuple[str, str | None]]


def _lignes_conditionnelles_slides(
    lecture: _Lecture,
    diapositive: Diapositive,
    elements: Sequence[ElementPage],
    modeles: Mapping[str, int],
    lieu: str,
    repetee: str | None = None,
    ancetres: Mapping[str, frozenset[str]] | None = None,
) -> tuple[list[LigneSlides], dict[tuple[str, int], tuple[str, str | None]]]:
    """Les lignes des tableaux de la diapositive dont la première cellule s'ouvre sur
    `{{#if …}}` (GEN-14), et leurs marques, que le relevé ne prend pas pour des directives mal
    placées. Un tableau à lignes répétées ou d'échéancier (`modeles`) n'en porte pas. Sur une
    diapositive répétée sur `repetee`, une condition peut interroger l'élément de la copie."""
    lignes: list[LigneSlides] = []
    marques: dict[tuple[str, int], tuple[str, str | None]] = {}
    for element in elements:
        tableau = element.tableau
        if tableau is None:
            continue
        nombre = 0
        for rang, ligne in enumerate(tableau.lignes):
            premiere = next((c for c in ligne.cellules if c.colonne == 0), None)
            if premiere is None:
                continue
            marque = _marque_de_ligne(
                lecture, premiere.texte.texte, f"{lieu}, ligne de tableau : ", repetee
            )
            if marque is None:
                continue
            nombre += 1
            if marque.condition is None:
                marques[(element.object_id, rang)] = (marque.cle, None)
                continue
            conditionnelle = LigneSlides(
                nom=lecture.nommer("ligne"),
                diapositive=diapositive.object_id,
                tableau=element.object_id,
                ligne=rang,
                condition=marque.condition,
                debut=marque.debut,
                fin=marque.fin,
                element=marque.element,
                groupes=(ancetres or {}).get(element.object_id, frozenset()),
            )
            lignes.append(conditionnelle)
            marques[(element.object_id, rang)] = (marque.cle, conditionnelle.nom)
        _constater_lignes_conditionnelles(
            lecture, nombre, len(tableau.lignes), element.object_id in modeles, f"{lieu} : "
        )
    return lignes, marques


def _constater_champs(lecture: _Lecture, texte: str) -> None:
    """Une balise de la forme `<élément>.<champ>` dont le champ est inconnu de sa liste."""
    for cle in _cles(texte):
        nommee = _liste_de(cle, lecture.designee)
        if nommee is not None and analyser_balise_element(cle) is None:
            lecture.constater(
                CodeConstat.CHAMP_INCONNU,
                f"La balise « {{{{{cle}}}}} » nomme un champ inconnu des {nommee} : "
                f"{', '.join(sorted(champs_element(nommee)))}.",
            )


def _zone_tableau(
    lecture: _Lecture,
    element: ElementPage,
    tableau: TableauSlides,
    rang: int,
    elements: Sequence[ElementPage],
    lieu: str,
    liste: str,
) -> tuple[ZoneTableau, str] | None:
    """La géométrie que la zone laisse au tableau : du haut du tableau, qui garde sa place, au
    bas de la zone. `None`, et un constat, si la zone manque ou ne tient pas une ligne."""
    zone = _zone(lecture, elements, lieu)
    if zone is None:
        return None
    assert zone.taille is not None
    bas = (
        zone.transformation.translation_y_emu
        + zone.taille.hauteur_emu * zone.transformation.echelle_y
    )
    hauteur_zone = en_points(bas - element.transformation.translation_y_emu)
    hauteurs = [en_points(ligne.hauteur_emu) for ligne in tableau.lignes]
    try:
        geometrie = ZoneTableau(
            hauteur_zone=hauteur_zone,
            hauteur_entete=sum(hauteurs[:rang]),
            hauteur_ligne_modele=hauteurs[rang],
            hauteurs_lignes_fixes=tuple(hauteurs[rang + 1 :]),
        )
        planifier_tableau_slides(geometrie, 1)
    except GeometrieImpossibleError:
        lecture.constater(
            CodeConstat.ZONE_TROP_PETITE,
            f"{lieu} : la zone du tableau des {liste} ne contient pas son en-tête, ses lignes "
            "fixes et une ligne : agrandissez-la vers le bas.",
        )
        return None
    return geometrie, zone.object_id


@dataclass(frozen=True, slots=True)
class _Releve:
    """Ce que le relevé d'une diapositive sait de ses rendus — interne."""

    diapositive: str
    lieu: str
    #: Liste de la diapositive répétée, ou `None`.
    repetee: str | None
    #: Tableau → rang de sa ligne modèle.
    modeles: Mapping[str, int]
    conditionnels: set[str]
    #: Groupes qui sont des cartes de la grille de `liste_cartes`, carte « option » comprise.
    cartes: frozenset[str] = frozenset()
    liste_cartes: str | None = None
    #: Conditions de la diapositive, et de chaque groupe conditionnel, par nom (`portees`).
    unites_diapositive: frozenset[str] = frozenset()
    unites_groupes: Mapping[str, frozenset[str]] = field(default_factory=dict)
    marques_lignes: MarquesLignes = field(default_factory=dict)
    #: Tableaux à lignes répétées de la diapositive → leur liste : les cellules de leur ligne
    #: modèle peuvent porter des blocs du texte.
    listes_tableaux: Mapping[str, str] = field(default_factory=dict)
    #: Rempli par le relevé : (objet, rang de ligne ou `None` pour une forme, colonne) → blocs
    #: `{{#if …}}…{{/if}}` de ce texte de modèle.
    blocs: dict[tuple[str, int | None, int], tuple[BlocTexte, ...]] = field(default_factory=dict)

    def modele_du_texte(self, element: ElementPage, rang: int | None) -> str | None:
        """La liste dont ce texte est un modèle, s'il peut porter des blocs du texte : une forme
        d'une diapositive répétée, une cellule de la ligne modèle d'un tableau."""
        if rang is None:
            return self.repetee if element.sorte is SorteElement.FORME else None
        liste = self.listes_tableaux.get(element.object_id)
        return liste if self.modeles.get(element.object_id) == rang else None

    def unites(self, groupes: frozenset[str], ligne: str | None) -> frozenset[str]:
        """Unités conditionnelles qui contiennent une balise de ces groupes et de cette ligne."""
        unites = set(self.unites_diapositive)
        for groupe in groupes:
            unites |= self.unites_groupes.get(groupe, frozenset())
        if ligne is not None:
            unites.add(ligne)
        return frozenset(unites)


def _relever_slides(
    lecture: _Lecture,
    releve: _Releve,
    elements: Sequence[ElementPage],
    paginations: list[BalisePagination],
) -> list[tuple[str, str, frozenset[str]]]:
    """Range chaque balise du texte d'une diapositive : directive (mal placée, ou de pagination,
    ajoutée à `paginations`), balise d'élément d'une diapositive répétée, d'une carte ou d'une
    ligne modèle, ou balise ordinaire. Rend les occurrences des balises de la liste répétée :
    forme littérale, champ, unités conditionnelles (groupes, ligne, blocs du texte) qui la
    contiennent. Les blocs du texte d'un modèle sont rangés dans `releve.blocs`."""
    occurrences: list[tuple[str, str, frozenset[str]]] = []

    def visiter(element: ElementPage, dans: frozenset[str], en_carte: bool) -> None:
        en_carte = en_carte or element.object_id in releve.cartes
        textes: list[tuple[str, int | None, int]] = []
        if element.texte is not None:
            textes.append((element.texte.texte, None, 0))
        if element.tableau is not None:
            textes.extend(
                (cellule.texte.texte, rang, cellule.colonne)
                for rang, ligne in enumerate(element.tableau.lignes)
                for cellule in ligne.cellules
            )
        for texte, rang, colonne in textes:
            marque = (
                releve.marques_lignes.get((element.object_id, rang)) if rang is not None else None
            )
            ligne = None if marque is None else marque[1]
            unites = releve.unites(dans, ligne)
            # Une balise d'élément d'une diapositive répétée part avec son groupe ou sa ligne.
            retraits = dans if ligne is None else dans | {ligne}
            modele = None if marque is not None else releve.modele_du_texte(element, rang)
            if modele is not None:
                blocs, trouvees = lecture.lire_blocs(texte, modele, f"{releve.lieu} : ")
                for bloc in blocs:
                    lecture.enregistrer_unite(
                        bloc.nom, bloc.condition, bloc.element, unites | bloc.parents
                    )
                releve.blocs[(element.object_id, rang, colonne)] = tuple(blocs)
            else:
                trouvees = [(trouve, frozenset()) for trouve in _MOTIF_MARQUEUR.finditer(texte)]
            if marque is not None and colonne == 0:
                # La marque d'une ligne conditionnelle, en tête de sa première cellule.
                trouvees = trouvees[1:]
            for trouve, dans_blocs in trouvees:
                cle = trouve.group(1)
                if est_directive(cle):
                    pagination = _directive_du_texte(lecture, releve, trouve.group(0), cle)
                    if pagination is not None:
                        paginations.append(pagination)
                    continue
                liste = _liste_de(cle, lecture.designee)
                if liste is not None and liste == releve.repetee:
                    lecture.dans_modele.add(cle)
                    analyse = analyser_balise_element(cle)
                    if analyse is None:
                        _constater_champs(lecture, trouve.group(0))
                    else:
                        occurrences.append((trouve.group(0), analyse[1], retraits | dans_blocs))
                elif liste is not None and en_carte and liste == releve.liste_cartes:
                    lecture.dans_modele.add(cle)
                    _constater_champs(lecture, trouve.group(0))
                elif (
                    liste is not None
                    and rang is not None
                    and releve.modeles.get(element.object_id) == rang
                ):
                    lecture.dans_modele.add(cle)
                else:
                    lecture.ordinaire(cle, unites | dans_blocs)
        interieur = dans | (
            {element.object_id} if element.object_id in releve.conditionnels else set()
        )
        for enfant in element.enfants:
            visiter(enfant, interieur, en_carte)

    for element in elements:
        visiter(element, frozenset(), False)
    return occurrences


def _directive_du_texte(
    lecture: _Lecture, releve: _Releve, forme: str, cle: str
) -> BalisePagination | None:
    """Une directive écrite dans le texte d'une diapositive : seules les balises de pagination
    y ont leur place (GEN-13, GEN-15), calculées après la composition."""
    lecture.directives.add(cle)
    if lecture.ancienne_syntaxe(cle, f"{releve.lieu} : "):
        return None
    directive = lire_directive(cle)
    assert directive is not None
    if directive.nom not in BALISES_PAGINATION:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{releve.lieu} : « {{{{{cle}}}}} » est écrite dans le texte de la diapositive ; une "
            "directive va dans les notes du présentateur, ou, pour un groupe conditionnel, "
            "dans le titre de son texte alternatif. Un bloc « {{#if …}}…{{/if}} » ne s'écrit "
            "dans un texte que sur une diapositive répétée, ou dans la ligne modèle d'un "
            "tableau.",
        )
        return None
    return BalisePagination(
        diapositive=releve.diapositive,
        forme=forme,
        nom=directive.nom,
        parametre=directive.parametre,
    )


def _balises_repetees(
    occurrences: Sequence[tuple[str, str, frozenset[str]]],
) -> tuple[BaliseRepetee, ...]:
    """Les occurrences regroupées par forme littérale, dans l'ordre de lecture."""
    par_forme: dict[str, tuple[str, list[frozenset[str]]]] = {}
    for forme, champ, groupes in occurrences:
        par_forme.setdefault(forme, (champ, []))[1].append(groupes)
    return tuple(
        BaliseRepetee(forme=forme, champ=champ, groupes=tuple(groupes))
        for forme, (champ, groupes) in par_forme.items()
    )


def _cadres_repetes(
    lecture: _Lecture,
    elements: Sequence[ElementPage],
    repetee: str,
    ancetres: Mapping[str, frozenset[str]],
) -> tuple[CadreRepete, ...]:
    """Formes de la diapositive répétée qui portent ses balises d'élément, et leur surface."""
    cadres: list[CadreRepete] = []
    for element in elements:
        if (
            element.sorte is not SorteElement.FORME
            or element.texte is None
            or element.taille is None
        ):
            continue
        if not any(
            _liste_de(cle, lecture.designee) == repetee for cle in _cles(element.texte.texte)
        ):
            continue
        transformation = element.transformation
        largeur = en_points(element.taille.largeur_emu * abs(transformation.echelle_x))
        hauteur = en_points(element.taille.hauteur_emu * abs(transformation.echelle_y))
        largeur -= 2 * MARGE_INTERNE_PT
        hauteur -= 2 * MARGE_INTERNE_PT
        if largeur > 0 and hauteur > 0:
            cadres.append(
                CadreRepete(
                    element.object_id,
                    element.texte,
                    largeur,
                    hauteur,
                    groupes=ancetres.get(element.object_id, frozenset()),
                )
            )
    return tuple(cadres)


def _ancetres_conditionnels(
    elements: Sequence[ElementPage], conditionnels: set[str]
) -> dict[str, frozenset[str]]:
    """Pour chaque élément, les groupes conditionnels qui le contiennent (lui-même exclu)."""
    ancetres: dict[str, frozenset[str]] = {}

    def visiter(element: ElementPage, dans: frozenset[str]) -> None:
        ancetres[element.object_id] = dans
        if element.object_id in conditionnels:
            dans = dans | {element.object_id}
        for enfant in element.enfants:
            visiter(enfant, dans)

    for element in elements:
        visiter(element, frozenset())
    return ancetres


def _directives_notes(diapositive: Diapositive) -> list[DirectiveNotes]:
    """Intervalles des directives des notes, à retirer à la génération (§3 du guide).

    Une directive seule sur sa ligne part avec un retour à la ligne : le sien, ou celui qui la
    précède si elle est la dernière ligne — le retour à la ligne final d'une forme ne se
    supprime pas. Les intervalles qui se touchent sont fusionnés.

    Lus dans `Diapositive.notes`, le texte de la page de notes : celui de sa seule forme à
    texte, celle des notes du présentateur (`notes_object_id`).
    """
    notes = diapositive.notes
    if not diapositive.notes_object_id:
        return []
    intervalles: list[tuple[int, int]] = []
    for trouve in _MOTIF_MARQUEUR.finditer(notes):
        if not est_directive(trouve.group(1)):
            continue
        debut, fin = trouve.span()
        debut_ligne = notes.rfind("\n", 0, debut) + 1
        fin_ligne = notes.find("\n", fin)
        fin_ligne = len(notes) if fin_ligne < 0 else fin_ligne
        if not notes[debut_ligne:debut].strip() and not notes[fin:fin_ligne].strip():
            if fin_ligne < len(notes) - 1:
                debut, fin = debut_ligne, fin_ligne + 1
            elif debut_ligne > 0:
                debut, fin = debut_ligne - 1, fin_ligne
            else:
                debut, fin = debut_ligne, fin_ligne
        if intervalles and debut <= intervalles[-1][1]:
            intervalles[-1] = (intervalles[-1][0], max(fin, intervalles[-1][1]))
        else:
            intervalles.append((debut, fin))
    return [
        DirectiveNotes(
            diapositive=diapositive.object_id,
            notes=diapositive.notes_object_id,
            debut=longueur_utf16(notes[:debut]),
            fin=longueur_utf16(notes[:fin]),
        )
        for debut, fin in intervalles
    ]


def _verifier_directive_slides(
    lecture: _Lecture, lue: DirectiveDiapositive, lieu: str, elements: Sequence[ElementPage]
) -> Condition | None:
    """Constate ce qu'une directive a de mal formé ; rend la condition d'un `{{#if …}}` bien
    formé, lue une seule fois, et `None` pour toute autre directive."""
    directive = lue.directive
    if directive.nom not in DIRECTIVES_SLIDES:
        if not lecture.ancienne_syntaxe(directive.cle, f"{lieu} : "):
            lecture.constater(
                CodeConstat.DIRECTIVE_INCONNUE,
                f"{lieu} : directive inconnue « {{{{#{directive.nom}}}}} » - "
                f"{', '.join(sorted(DIRECTIVES_SLIDES))}.",
            )
        return None
    if directive.nom == "if":
        return lecture.condition(directive.parametre, f"{lieu} : ")
    if lue.objet is not None:
        lecture.constater(
            CodeConstat.DIRECTIVE_MAL_PLACEE,
            f"{lieu} : seule une condition « {{{{#if …}}}} » s'écrit dans le titre d'un groupe ; "
            f"« {{{{#{directive.nom}}}}} » va dans les notes du présentateur.",
        )
        return None
    if directive.nom in ("repeat", "grid"):
        if directive.parametre not in LISTES:
            lecture.constater(
                CodeConstat.LISTE_INCONNUE,
                f"{lieu} : liste inconnue « {directive.parametre} » - {', '.join(sorted(LISTES))}.",
            )
            return None
        if directive.nom == "grid" and not any(
            e.sorte is SorteElement.GROUPE
            and _titre(e) != TITRE_OPTION
            and directive.parametre in _listes_d_element(e, lecture.designee)
            for e in elements
        ):
            lecture.constater(
                CodeConstat.CARTE_ABSENTE,
                f"{lieu} : la grille des {directive.parametre} n'a aucune carte - un groupe de "
                "formes qui porte des balises d'élément.",
            )
    elif directive.nom == "section" and not directive.parametre:
        lecture.constater(
            CodeConstat.DIRECTIVE_INCONNUE,
            f"{lieu} : « {{{{#section}}}} » attend le nom de la section.",
        )
    return None


# --- Grille de cartes (GEN-11) ---------------------------------------------------------


def _variante(
    lecture: _Lecture,
    diapositive: Diapositive,
    liste: str,
    ancetres: Mapping[str, frozenset[str]],
    lieu: str,
) -> VarianteGrille:
    """Une variante de la grille : ses cartes — les groupes les plus extérieurs qui portent des
    balises d'élément de `liste` — dans le sens de lecture, et sa carte « option »."""
    cartes: list[ElementPage] = []
    options: list[ElementPage] = []

    def visiter(element: ElementPage) -> None:
        if element.sorte is SorteElement.GROUPE:
            if _titre(element) == TITRE_OPTION:
                options.append(element)
                return
            if liste in _listes_d_element(element, lecture.designee):
                cartes.append(element)
                return
        for enfant in element.enfants:
            visiter(enfant)

    for element in diapositive.elements:
        visiter(element)
    if len(options) > 1:
        lecture.constater(
            CodeConstat.VARIANTES_AMBIGUES,
            f"{lieu} : la grille porte plusieurs cartes « option » ; une seule donne le style des "
            "éléments optionnels.",
        )
    return VarianteGrille(
        diapositive=diapositive.object_id,
        cartes=tuple(
            _carte(c, liste, lecture.designee, ancetres) for c in _sens_de_lecture(cartes)
        ),
        option=_carte(options[0], liste, lecture.designee, ancetres) if options else None,
        objets=tuple(
            (e.object_id, ancetres.get(e.object_id, frozenset()))
            for e in diapositive.elements_a_plat()
        ),
    )


def _sens_de_lecture(cartes: Sequence[ElementPage]) -> list[ElementPage]:
    """Rangées de haut en bas, chacune de gauche à droite. Deux cartes sont de la même rangée
    quand leurs hauts diffèrent de moins de la moitié de la plus petite carte (10 pt sans
    taille lue)."""
    hauteurs = [c.taille.hauteur_emu * abs(c.transformation.echelle_y) for c in cartes if c.taille]
    tolerance = min(hauteurs) / 2 if hauteurs else 10 * EMU_PAR_PT
    rangees: list[list[ElementPage]] = []
    for carte in sorted(cartes, key=lambda c: c.transformation.translation_y_emu):
        y = carte.transformation.translation_y_emu
        if rangees and y - rangees[-1][0].transformation.translation_y_emu <= tolerance:
            rangees[-1].append(carte)
        else:
            rangees.append([carte])
    return [
        carte
        for rangee in rangees
        for carte in sorted(rangee, key=lambda c: c.transformation.translation_x_emu)
    ]


def _carte(
    element: ElementPage,
    liste: str,
    designee: str | None,
    ancetres: Mapping[str, frozenset[str]],
) -> CarteGrille:
    objets: list[str] = []
    textes: list[TexteCarte] = []

    def visiter(courant: ElementPage) -> None:
        objets.append(courant.object_id)
        if courant.sorte is SorteElement.FORME and courant.texte is not None:
            occurrences = _occurrences(courant.texte, liste, designee)
            if occurrences:
                groupes = ancetres.get(courant.object_id, frozenset())
                textes.append(TexteCarte(courant.object_id, occurrences, groupes))
        for enfant in courant.enfants:
            visiter(enfant)

    visiter(element)
    return CarteGrille(
        groupe=element.object_id,
        x_emu=element.transformation.translation_x_emu,
        y_emu=element.transformation.translation_y_emu,
        textes=tuple(textes),
        objets=tuple(objets),
    )


def _occurrences(
    texte: TexteSlides, liste: str, designee: str | None
) -> tuple[OccurrenceElement, ...]:
    """Balises d'élément de `liste` dans un texte, en indices de l'API : ceux de chaque
    fragment (`FragmentTexte.debut`), qui comptent aussi ce que la lecture omet (un numéro de
    diapositive automatique) — `texte_conditionnel.indice_api`."""
    contenu = texte.texte
    occurrences: list[OccurrenceElement] = []
    for trouve in resolution_balises.MOTIF_BALISE.finditer(contenu):
        analyse = _element(trouve.group(1), designee)
        if analyse is None or analyse[0] != liste:
            continue
        occurrences.append(
            OccurrenceElement(
                debut=indice_api(texte, longueur_utf16(contenu[: trouve.start()]), fin=False),
                fin=indice_api(texte, longueur_utf16(contenu[: trouve.end()]), fin=True),
                champ=analyse[1],
            )
        )
    return tuple(occurrences)


def _verifier_grilles(lecture: _Lecture, grilles: Mapping[str, Sequence[VarianteGrille]]) -> None:
    """Chaque variante d'une grille a sa capacité : sans cela, la plus petite qui contient la
    liste ne se choisit pas."""
    for liste, variantes in grilles.items():
        capacites = [len(v.cartes) for v in variantes if v.cartes]
        doubles = sorted({c for c in capacites if capacites.count(c) > 1})
        if doubles:
            lecture.constater(
                CodeConstat.VARIANTES_AMBIGUES,
                f"La grille des {liste} a plusieurs variantes de {doubles[0]} cartes : chaque "
                "variante a sa propre capacité.",
            )


# --- Échéancier (GEN-13) ------------------------------------------------------------------


def _echeancier(
    lecture: _Lecture, diapositive: Diapositive, elements: Sequence[ElementPage], lieu: str
) -> tuple[str, int, EcheancierSlides | None] | None:
    """Le tableau de l'échéancier, le rang de sa ligne modèle et, s'il est bien formé avec sa
    zone et sa légende, son rendu (GEN-13). `None` sans ligne modèle — constaté."""
    nombre_constats = len(lecture.constats)
    candidats: list[tuple[ElementPage, int, set[str]]] = []
    for element in elements:
        if element.tableau is None:
            continue
        for rang, ligne in enumerate(element.tableau.lignes):
            listes = _listes_de_ligne(lecture, _cles_ligne_slides(ligne))
            if listes:
                candidats.append((element, rang, listes))
    zone = _zone(lecture, elements, lieu)
    couleurs = _couleurs_legende(lecture, elements, lieu)
    jalons = _jalons_legende(lecture, diapositive, lieu)
    if not candidats:
        lecture.constater(
            CodeConstat.LIGNE_MODELE_ABSENTE,
            f"{lieu} : l'échéancier n'a pas de tableau dont une ligne modèle porte "
            "« {{phase.titre}} ».",
        )
        return None
    if len(candidats) > 1:
        lecture.constater(
            CodeConstat.LIGNE_MODELE_MULTIPLE,
            f"{lieu} : l'échéancier n'a qu'une ligne modèle.",
        )
    element, rang, listes = candidats[0]
    tableau = element.tableau
    assert tableau is not None
    libelles = _colonnes_libelle(lecture, tableau, rang, listes, lieu)
    if len(lecture.constats) > nombre_constats or zone is None or libelles is None:
        return element.object_id, rang, None
    geometrie = _geometrie_echeancier(lecture, element, tableau, rang, libelles, zone, lieu)
    if geometrie is None:
        return element.object_id, rang, None
    zone_temps, x_temps, y_lignes = geometrie
    ligne = tableau.lignes[rang]
    entete = tableau.lignes[rang - 1].cellules
    tailles_entete = [
        f.taille_police_pt
        for cellule in entete[libelles:]
        for f in cellule.texte.fragments
        if f.taille_police_pt
    ]
    return (
        element.object_id,
        rang,
        EcheancierSlides(
            diapositive=diapositive.object_id,
            tableau=element.object_id,
            ligne_modele=rang,
            colonnes_libelle=libelles,
            nb_colonnes=tableau.nb_colonnes,
            cellules=tuple(_texte_cellule_slides(c) for c in ligne.cellules[:libelles]),
            tailles=tuple(_taille_cellule(c) for c in ligne.cellules[:libelles]),
            entetes_ecrites=tuple(
                colonne
                for colonne in range(libelles, tableau.nb_colonnes)
                if _texte_cellule_slides(entete[colonne]).strip()
            ),
            taille_entete=tailles_entete[0] if tailles_entete else None,
            zone=zone_temps,
            zone_objet=zone.object_id,
            x_temps_emu=x_temps,
            y_lignes_emu=y_lignes,
            hauteur_ligne_emu=tableau.lignes[rang].hauteur_emu,
            couleurs=couleurs,
            jalons=jalons,
            largeurs_libelle=tuple(
                en_points(largeur) for largeur in tableau.largeurs_colonnes_emu[:libelles]
            ),
        ),
    )


def _taille_cellule(cellule: CelluleSlides) -> float | None:
    return next((f.taille_police_pt for f in cellule.texte.fragments if f.taille_police_pt), None)


def _zone(lecture: _Lecture, elements: Sequence[ElementPage], lieu: str) -> ElementPage | None:
    """La forme « zone » d'une diapositive, qui borne la place d'un tableau à ligne modèle ou
    d'un échéancier ; `None`, et un constat, sans elle. Appelée seulement quand un tel rendu
    est trouvé : une diapositive sans rendu n'a pas de zone à porter."""
    zone = next((e for e in elements if _titre(e) == TITRE_ZONE and e.taille is not None), None)
    if zone is None:
        lecture.constater(
            CodeConstat.ZONE_ABSENTE,
            f"{lieu} : le tableau n'a pas de zone - une forme au texte alternatif « zone » qui "
            "borne sa place.",
        )
    return zone


def _couleurs_legende(
    lecture: _Lecture, elements: Sequence[ElementPage], lieu: str
) -> dict[str, Couleur]:
    """Le remplissage des formes « phase », « acceptance » et « option » de la légende, par
    style de barre."""
    couleurs: dict[str, Couleur] = {}
    for titre, style in TITRES_COULEURS.items():
        forme = next((e for e in elements if _titre(e) == titre and e.fond is not None), None)
        if forme is not None and forme.fond is not None:
            couleurs[style] = forme.fond
    anciens = _anciens_titres(lecture, elements, lieu)
    manquantes = [
        titre
        for titre, style in TITRES_COULEURS.items()
        if style not in couleurs and titre not in anciens
    ]
    if manquantes:
        lecture.constater(
            CodeConstat.LEGENDE_ABSENTE,
            f"{lieu} : la légende de l'échéancier n'a pas de forme remplie d'une couleur pleine "
            f"au texte alternatif {' ni '.join(f'« {titre} »' for titre in manquantes)}.",
        )
    return couleurs


def _jalons_legende(
    lecture: _Lecture, diapositive: Diapositive, lieu: str
) -> dict[str, JalonLegende]:
    """Les formes « milestone sent » et « milestone validated », hors de tout groupe, par
    nature de jalon : leurs copies passent au premier plan, ce que Slides refuse à un élément
    groupé."""
    jalons: dict[str, JalonLegende] = {}
    for titre, nature in TITRES_LEGENDE.items():
        forme = next((e for e in diapositive.elements if _titre(e) == titre), None)
        if forme is None:
            continue
        transformation = forme.transformation
        largeur = hauteur = 0.0
        if forme.taille is not None:
            largeur = forme.taille.largeur_emu * transformation.echelle_x
            hauteur = forme.taille.hauteur_emu * transformation.echelle_y
        jalons[nature] = JalonLegende(
            object_id=forme.object_id,
            centre_x_emu=transformation.translation_x_emu + largeur / 2,
            centre_y_emu=transformation.translation_y_emu + hauteur / 2,
        )
    anciens = _anciens_titres(lecture, diapositive.elements, lieu)
    manquants = [
        titre
        for titre, nature in TITRES_LEGENDE.items()
        if nature not in jalons and titre not in anciens
    ]
    if manquants:
        lecture.constater(
            CodeConstat.LEGENDE_ABSENTE,
            f"{lieu} : la légende des jalons n'a pas "
            f"{' ni '.join(f'« {titre} »' for titre in manquants)}, posée hors de tout groupe.",
        )
    return jalons


def _anciens_titres(
    lecture: _Lecture, elements: Iterable[ElementPage], lieu: str
) -> frozenset[str]:
    """Les titres anglais de la légende que des formes portent encore sous leur ancien titre
    français (`ANCIENS_TITRES`) : un constat chacun, qui donne le titre attendu — et pas, en
    plus, celui d'une légende absente."""
    attendus: set[str] = set()
    for element in elements:
        nouveau = ANCIENS_TITRES.get(_titre(element))
        if nouveau is None:
            continue
        attendus.add(nouveau)
        lecture.constater(
            CodeConstat.LEGENDE_ABSENTE,
            f"{lieu} : le texte alternatif « {element.titre.strip()} » est de l'ancienne "
            f"syntaxe : écrivez « {nouveau} ».",
        )
    return frozenset(attendus)


def _colonnes_libelle(
    lecture: _Lecture, tableau: TableauSlides, rang: int, listes: set[str], lieu: str
) -> int | None:
    """Colonnes de libellé de l'échéancier : les cellules modèles qui portent du texte, en tête
    de ligne. `None`, et un constat, si la ligne modèle ne se reproduit pas."""
    ligne = tableau.lignes[rang]
    for cellule in ligne.cellules:
        _constater_champs(lecture, cellule.texte.texte)
    if listes != {"phases"}:
        lecture.constater(
            CodeConstat.LIGNE_MODELE_LISTES_MELEES,
            f"{lieu} : la ligne modèle de l'échéancier ne porte que des balises des phases.",
        )
        return None
    if _ligne_irreguliere(tableau, rang):
        lecture.constater(
            CodeConstat.LIGNE_MODELE_IRREGULIERE,
            f"{lieu} : la ligne modèle de l'échéancier a des cellules fusionnées.",
        )
        return None
    if rang == 0:
        lecture.constater(
            CodeConstat.LIGNE_MODELE_IRREGULIERE,
            f"{lieu} : l'échéancier n'a pas de ligne d'en-tête au-dessus de sa ligne modèle - "
            "les unités de temps s'y écrivent.",
        )
        return None
    libelles = 0
    while libelles < len(ligne.cellules) and _texte_cellule_slides(ligne.cellules[libelles]):
        libelles += 1
    if libelles >= tableau.nb_colonnes or len(tableau.largeurs_colonnes_emu) != tableau.nb_colonnes:
        lecture.constater(
            CodeConstat.LIGNE_MODELE_IRREGULIERE,
            f"{lieu} : l'échéancier n'a pas de colonne de temps - laissez vides, dans la ligne "
            "modèle, les cellules des colonnes de temps.",
        )
        return None
    return libelles


def _geometrie_echeancier(
    lecture: _Lecture,
    element: ElementPage,
    tableau: TableauSlides,
    rang: int,
    libelles: int,
    zone: ElementPage,
    lieu: str,
) -> tuple[ZoneEcheancier, float, float] | None:
    """La place que la zone laisse aux colonnes de temps et aux lignes, du coin du tableau, qui
    garde sa place, au coin opposé de la zone."""
    assert zone.taille is not None
    x_tableau = element.transformation.translation_x_emu
    y_tableau = element.transformation.translation_y_emu
    x_temps = x_tableau + sum(tableau.largeurs_colonnes_emu[:libelles])
    hauteurs = [ligne.hauteur_emu for ligne in tableau.lignes]
    y_lignes = y_tableau + sum(hauteurs[:rang])
    droite = zone.transformation.translation_x_emu + zone.taille.largeur_emu * abs(
        zone.transformation.echelle_x
    )
    bas = zone.transformation.translation_y_emu + zone.taille.hauteur_emu * abs(
        zone.transformation.echelle_y
    )
    disponible = bas - y_lignes - sum(hauteurs[rang + 1 :])
    capacite = math.floor(disponible / hauteurs[rang] + TOLERANCE) if hauteurs[rang] > 0 else 0
    # Une ligne tassée garde une ligne de texte à la plus grande taille des libellés ; une
    # taille héritée du thème ne se lit pas : les lignes ne se tassent pas.
    tailles = [_taille_cellule(c) for c in tableau.lignes[rang].cellules[:libelles]]
    minimale = (
        hauteur_lignes_cellule(1, max(t for t in tailles if t is not None))
        if tailles and None not in tailles
        else None
    )
    geometrie: ZoneEcheancier | None
    try:
        geometrie = ZoneEcheancier(
            largeur=en_points(droite - x_temps),
            largeur_minimale_colonne=LARGEUR_MINIMALE_COLONNE_PT,
            capacite_lignes=capacite,
            hauteur_lignes=en_points(disponible),
            hauteur_ligne_modele=en_points(hauteurs[rang]),
            hauteur_ligne_minimale=minimale,
        )
    except GeometrieImpossibleError:
        geometrie = None
    if geometrie is None or geometrie.colonnes_admises < COLONNES_MINIMUM:
        lecture.constater(
            CodeConstat.ZONE_TROP_PETITE,
            f"{lieu} : la zone de l'échéancier ne tient pas une ligne de phase sous l'en-tête, ni "
            f"{COLONNES_MINIMUM} colonnes de temps de "
            f"{LARGEUR_MINIMALE_COLONNE_PT:g} pt à droite des libellés : agrandissez-la.",
        )
        return None
    return geometrie, x_temps, y_lignes


# --- Sections et pagination (GEN-15) -----------------------------------------------------


def _verifier_renvois(lecture: _Lecture, resultat: _LecturePresentation) -> None:
    """Un `{{#page X}}` renvoie à une section qu'une diapositive ouvre (`{{#section X}}`)."""
    sections = {
        d.directive.parametre
        for d in resultat.directives
        if d.objet is None and d.directive.nom == "section"
    }
    for balise in resultat.paginations:
        if balise.nom != "page" or balise.parametre in sections:
            continue
        lieu = f"Diapositive {resultat.diapositives.index(balise.diapositive) + 1}"
        if not balise.parametre:
            lecture.constater(
                CodeConstat.DIRECTIVE_INCONNUE,
                f"{lieu} : « {{{{#page}}}} » attend le nom d'une section.",
            )
        else:
            lecture.constater(
                CodeConstat.SECTION_INCONNUE,
                f"{lieu} : « {balise.forme} » renvoie à la section « {balise.parametre} », "
                f"qu'aucune diapositive n'ouvre - « {{{{#section {balise.parametre}}}}} » dans "
                "ses notes.",
            )


# --------------------------------------------------------------------------------------
# Images à remplacer (GEN-19)
# --------------------------------------------------------------------------------------


def balises_des_images(structure: StructurePresentation) -> dict[str, tuple[str, ...]]:
    """Les balises posées dans le texte alternatif (titre ou description) des **images** d'une
    présentation : clé → identifiants des images qui la portent, dans l'ordre de lecture.

    C'est ainsi qu'un template désigne l'image à remplacer par la photo d'un membre
    (`{{contacts.chef_projet.photo}}`, guide des marqueurs §3.7) : le texte alternatif ne
    s'imprime pas, et l'image garde sa place, sa taille et son cadrage. Les directives n'y ont
    pas de sens et sont ignorées.
    """
    images: dict[str, list[str]] = {}
    for diapositive in structure.diapositives:
        for element in diapositive.elements_a_plat():
            if element.sorte is not SorteElement.IMAGE:
                continue
            for cle in _cles(f"{element.titre}\n{element.description}"):
                ids = images.setdefault(cle, [])
                if not est_directive(cle) and element.object_id not in ids:
                    ids.append(element.object_id)
    return {cle: tuple(ids) for cle, ids in images.items() if ids}
