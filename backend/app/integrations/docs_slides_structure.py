"""Lecture **structurée** d'un Google Slides ou d'un Google Docs — génération composée (§5.7).

`DocsSlidesClient.texte()` rend un texte aplati : assez pour relever des balises (GEN-04), pas pour
composer. Un rendu (GEN-10 à GEN-14) doit savoir **quel objet** dupliquer, **quelle ligne** d'un
tableau reproduire, à **quel indice** un tableau Docs commence et **quelle place** occupe une forme.
Ce module traduit la réponse de `presentations.get` / `documents.get` en un modèle typé et figé,
qui garde ces identifiants, indices et tailles.

Deux règles de lecture :

- **un masque `fields`** (`MASQUE_PRESENTATION`, `MASQUE_DOCUMENT`) ne demande que l'utile : ni
  masters, ni layouts, ni la plupart des styles. Les éléments imbriqués (groupes Slides, tableaux
  dans une cellule Docs, onglets enfants) sont décrits jusqu'à une profondeur fixe, puis demandés
  **entiers** : un masque ne sait pas être récursif, et un sous-arbre entier ne perd rien ;
- **ce que le masque ne demande pas n'est pas lu** : un élément d'une sorte non prévue (ligne,
  vidéo, graphique) est rendu en `SorteElement.AUTRE`, avec sa place et son identifiant, pour
  qu'un rendu puisse au moins le déplacer ou le supprimer.

Unités. Slides exprime ses longueurs en `EMU` ou en `PT` : tout est ramené en **EMU**
(`EMU_PAR_PT`), sauf la taille de police, qui reste en points comme dans l'interface. Docs n'a que
des points.

Rien n'est journalisé ici : un modèle porte le texte d'un document d'étude (NFR-05, MET-18).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final

from app.integrations.base import SERVICE_DRIVE, IntegrationError

#: 1 pt = 12 700 EMU (« English Metric Unit », 914 400 par pouce).
EMU_PAR_PT: Final[int] = 12_700

#: Profondeur décrite dans les masques avant de demander un sous-arbre entier.
_PROFONDEUR_GROUPES: Final[int] = 2
_PROFONDEUR_TABLEAUX_DOCS: Final[int] = 1
_PROFONDEUR_ONGLETS: Final[int] = 1


# --------------------------------------------------------------------------------------
# Masques `fields`
# --------------------------------------------------------------------------------------

_TEXTE_SLIDES = "text/textElements(startIndex,endIndex,textRun(content,style/fontSize))"


def _masque_element_slides(profondeur: int) -> str:
    """Champs d'un `PageElement` ; les enfants d'un groupe, `profondeur` niveaux durant."""
    groupe = (
        "elementGroup"
        if profondeur == 0
        else f"elementGroup/children({_masque_element_slides(profondeur - 1)})"
    )
    return ",".join(
        (
            "objectId,size,transform,title,description",
            f"shape(shapeType,{_TEXTE_SLIDES},shapeProperties/shapeBackgroundFill/solidFill)",
            "table(rows,columns,tableColumns/columnWidth,tableRows(rowHeight,"
            f"tableRowProperties/minRowHeight,tableCells(location,rowSpan,columnSpan,{_TEXTE_SLIDES},"
            "tableCellProperties/tableCellBackgroundFill/solidFill)))",
            "image/contentUrl",
            groupe,
        )
    )


#: Masque de `presentations.get` : taille des pages, diapositives, leurs éléments et leurs notes.
MASQUE_PRESENTATION: Final[str] = (
    "pageSize,slides(objectId,"
    f"pageElements({_masque_element_slides(_PROFONDEUR_GROUPES)}),"
    "slideProperties/notesPage(notesProperties/speakerNotesObjectId,"
    f"pageElements(objectId,shape/{_TEXTE_SLIDES})))"
)

_PARAGRAPHE_DOCS = "paragraph/elements(startIndex,endIndex,textRun/content)"


def _masque_contenu_docs(profondeur: int) -> str:
    """Champs d'un `StructuralElement` ; le contenu des cellules, `profondeur` niveaux durant."""
    cellules = "content" if profondeur == 0 else f"content({_masque_contenu_docs(profondeur - 1)})"
    return (
        f"startIndex,endIndex,sectionBreak,{_PARAGRAPHE_DOCS},"
        f"tableOfContents/content(startIndex,endIndex,{_PARAGRAPHE_DOCS}),"
        "table(rows,columns,tableRows(startIndex,endIndex,tableRowStyle(minRowHeight,tableHeader),"
        f"tableCells(startIndex,endIndex,{cellules})))"
    )


def _masque_onglet_docs(profondeur: int) -> str:
    enfants = (
        "childTabs" if profondeur == 0 else f"childTabs({_masque_onglet_docs(profondeur - 1)})"
    )
    return (
        "tabProperties(tabId,title),"
        f"documentTab(body/content({_masque_contenu_docs(_PROFONDEUR_TABLEAUX_DOCS)}),"
        f"headers,footers),{enfants}"
    )


#: Masque de `documents.get` (avec `includeTabsContent=True`) : onglets, corps, en-têtes, pieds.
MASQUE_DOCUMENT: Final[str] = f"tabs({_masque_onglet_docs(_PROFONDEUR_ONGLETS)})"


# --------------------------------------------------------------------------------------
# Modèle commun
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Couleur:
    """Couleur pleine d'un fond : RVB (0 à 1) **ou** couleur du thème (`ACCENT1`…).

    Un rendu la lit dans le template (légende d'un échéancier, style « option ») et la repose
    telle quelle : une couleur de thème suit le thème, une couleur RVB non.
    """

    rvb: tuple[float, float, float] | None = None
    theme: str | None = None


# --------------------------------------------------------------------------------------
# Slides
# --------------------------------------------------------------------------------------


class SorteElement(StrEnum):
    """Sorte d'un élément de page Slides — l'union `PageElement` de l'API, réduite à l'utile."""

    FORME = "forme"
    TABLEAU = "tableau"
    GROUPE = "groupe"
    IMAGE = "image"
    AUTRE = "autre"


@dataclass(frozen=True, slots=True)
class Taille:
    """Taille d'un élément **avant** transformation, en EMU."""

    largeur_emu: float
    hauteur_emu: float


@dataclass(frozen=True, slots=True)
class Transformation:
    """`AffineTransform` d'un élément, translation en EMU.

    La place réelle d'un élément est `taille × échelle`, décalée de la translation. Une échelle
    absente de la réponse vaut **1** ici (l'API la rend toujours en pratique) ; un cisaillement ou
    une translation absents valent 0, comme tout champ numérique omis par l'API.
    """

    echelle_x: float = 1.0
    echelle_y: float = 1.0
    cisaillement_x: float = 0.0
    cisaillement_y: float = 0.0
    translation_x_emu: float = 0.0
    translation_y_emu: float = 0.0


@dataclass(frozen=True, slots=True)
class FragmentTexte:
    """Un `textRun` : ses indices dans le texte de son objet, son contenu, sa taille de police."""

    debut: int
    fin: int
    contenu: str
    taille_police_pt: float | None = None


@dataclass(frozen=True, slots=True)
class TexteSlides:
    """Texte d'une forme ou d'une cellule — les fragments dans l'ordre, marqueurs omis."""

    fragments: tuple[FragmentTexte, ...] = ()

    @property
    def texte(self) -> str:
        """Fragments recollés, retours à la ligne compris — ce que l'utilisateur lit."""
        return "".join(fragment.contenu for fragment in self.fragments)


@dataclass(frozen=True, slots=True)
class CelluleSlides:
    ligne: int
    colonne: int
    fusion_lignes: int
    fusion_colonnes: int
    texte: TexteSlides
    fond: Couleur | None = None


@dataclass(frozen=True, slots=True)
class LigneTableauSlides:
    """Une ligne : hauteur **rendue** (`rowHeight`) et hauteur minimale posée, en EMU."""

    hauteur_emu: float
    hauteur_min_emu: float | None
    cellules: tuple[CelluleSlides, ...]


@dataclass(frozen=True, slots=True)
class TableauSlides:
    nb_lignes: int
    nb_colonnes: int
    lignes: tuple[LigneTableauSlides, ...]
    largeurs_colonnes_emu: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class ElementPage:
    """Un élément d'une diapositive. `titre` et `description` sont le texte alternatif, où un
    template peut nommer un objet sans que le nom se voie dans le document."""

    object_id: str
    sorte: SorteElement
    taille: Taille | None
    transformation: Transformation
    titre: str = ""
    description: str = ""
    texte: TexteSlides | None = None
    fond: Couleur | None = None
    tableau: TableauSlides | None = None
    enfants: tuple[ElementPage, ...] = ()


@dataclass(frozen=True, slots=True)
class Diapositive:
    """Une diapositive, à son `rang` (0 = première).

    `notes` : texte des notes du présentateur. **Lu ici, contrairement à `texte()`**, qui les
    ignore délibérément pour le relevé des balises : une note peut servir à un rendu (consigne de
    composition), elle n'est pas une donnée du document.
    """

    object_id: str
    rang: int
    elements: tuple[ElementPage, ...]
    notes: str = ""
    notes_object_id: str | None = None

    def elements_a_plat(self) -> Iterator[ElementPage]:
        """Tous les éléments, enfants des groupes compris, dans l'ordre de dessin."""
        yield from _a_plat(self.elements)


@dataclass(frozen=True, slots=True)
class StructurePresentation:
    largeur_page_emu: float
    hauteur_page_emu: float
    diapositives: tuple[Diapositive, ...]

    def diapositive(self, object_id: str) -> Diapositive | None:
        return next((d for d in self.diapositives if d.object_id == object_id), None)

    def element(self, object_id: str) -> ElementPage | None:
        """Élément de page de cet identifiant, où qu'il soit (groupes compris)."""
        for diapositive in self.diapositives:
            for element in diapositive.elements_a_plat():
                if element.object_id == object_id:
                    return element
        return None


def _a_plat(elements: Iterable[ElementPage]) -> Iterator[ElementPage]:
    for element in elements:
        yield element
        yield from _a_plat(element.enfants)


def lire_presentation(reponse: Mapping[str, Any]) -> StructurePresentation:
    """Réponse de `presentations.get` (masquée par `MASQUE_PRESENTATION`) → modèle typé."""
    taille = reponse.get("pageSize") or {}
    diapositives = tuple(
        _diapositive(rang, diapositive)
        for rang, diapositive in enumerate(
            d for d in reponse.get("slides") or [] if isinstance(d, Mapping)
        )
    )
    return StructurePresentation(
        largeur_page_emu=_emu(taille.get("width")),
        hauteur_page_emu=_emu(taille.get("height")),
        diapositives=diapositives,
    )


def _diapositive(rang: int, diapositive: Mapping[str, Any]) -> Diapositive:
    page_notes = (diapositive.get("slideProperties") or {}).get("notesPage") or {}
    notes = "".join(
        _texte_slides((element.get("shape") or {}).get("text") or {}).texte
        for element in page_notes.get("pageElements") or []
        if isinstance(element, Mapping)
    )
    return Diapositive(
        object_id=str(diapositive.get("objectId") or ""),
        rang=rang,
        elements=_elements(diapositive.get("pageElements") or []),
        notes=notes,
        notes_object_id=(page_notes.get("notesProperties") or {}).get("speakerNotesObjectId"),
    )


def _elements(elements: Iterable[Any]) -> tuple[ElementPage, ...]:
    return tuple(_element(e) for e in elements if isinstance(e, Mapping))


def _element(element: Mapping[str, Any]) -> ElementPage:
    taille = element.get("size")
    commun: dict[str, Any] = {
        "object_id": str(element.get("objectId") or ""),
        "taille": (
            Taille(_emu(taille.get("width")), _emu(taille.get("height")))
            if isinstance(taille, Mapping)
            else None
        ),
        "transformation": _transformation(element.get("transform")),
        "titre": str(element.get("title") or ""),
        "description": str(element.get("description") or ""),
    }
    forme = element.get("shape")
    if isinstance(forme, Mapping):
        fond = ((forme.get("shapeProperties") or {}).get("shapeBackgroundFill") or {}).get(
            "solidFill"
        )
        return ElementPage(
            sorte=SorteElement.FORME,
            texte=_texte_slides(forme.get("text") or {}),
            fond=_couleur(fond),
            **commun,
        )
    tableau = element.get("table")
    if isinstance(tableau, Mapping):
        return ElementPage(sorte=SorteElement.TABLEAU, tableau=_tableau_slides(tableau), **commun)
    groupe = element.get("elementGroup")
    if isinstance(groupe, Mapping):
        enfants = _elements(groupe.get("children") or [])
        return ElementPage(sorte=SorteElement.GROUPE, enfants=enfants, **commun)
    if isinstance(element.get("image"), Mapping):
        return ElementPage(sorte=SorteElement.IMAGE, **commun)
    return ElementPage(sorte=SorteElement.AUTRE, **commun)


def _tableau_slides(tableau: Mapping[str, Any]) -> TableauSlides:
    lignes: list[LigneTableauSlides] = []
    for rang, ligne in enumerate(tableau.get("tableRows") or []):
        ligne = ligne or {}
        minimum = (ligne.get("tableRowProperties") or {}).get("minRowHeight")
        cellules = tuple(
            _cellule_slides(rang, colonne, cellule or {})
            for colonne, cellule in enumerate(ligne.get("tableCells") or [])
        )
        lignes.append(
            LigneTableauSlides(
                hauteur_emu=_emu(ligne.get("rowHeight")),
                hauteur_min_emu=_emu(minimum) if isinstance(minimum, Mapping) else None,
                cellules=cellules,
            )
        )
    return TableauSlides(
        nb_lignes=int(tableau.get("rows") or len(lignes)),
        nb_colonnes=int(tableau.get("columns") or 0),
        lignes=tuple(lignes),
        largeurs_colonnes_emu=tuple(
            _emu((colonne or {}).get("columnWidth"))
            for colonne in tableau.get("tableColumns") or []
        ),
    )


def _cellule_slides(ligne: int, colonne: int, cellule: Mapping[str, Any]) -> CelluleSlides:
    """Une cellule. Sa `location` fait foi ; à défaut, sa place dans la liste rendue."""
    position = cellule.get("location") or {}
    fond = ((cellule.get("tableCellProperties") or {}).get("tableCellBackgroundFill") or {}).get(
        "solidFill"
    )
    return CelluleSlides(
        ligne=int(position.get("rowIndex", ligne)),
        colonne=int(position.get("columnIndex", colonne)),
        fusion_lignes=int(cellule.get("rowSpan") or 1),
        fusion_colonnes=int(cellule.get("columnSpan") or 1),
        texte=_texte_slides(cellule.get("text") or {}),
        fond=_couleur(fond),
    )


def _texte_slides(contenu: Mapping[str, Any]) -> TexteSlides:
    """Les `textRun` d'un `TextContent`. Marqueurs de paragraphe et `autoText` sont omis."""
    fragments: list[FragmentTexte] = []
    for element in contenu.get("textElements") or []:
        fragment = (element or {}).get("textRun")
        if not isinstance(fragment, Mapping):
            continue
        texte = str(fragment.get("content") or "")
        debut = int(element.get("startIndex") or 0)
        taille = (fragment.get("style") or {}).get("fontSize")
        fragments.append(
            FragmentTexte(
                debut=debut,
                fin=int(element.get("endIndex") or debut + len(texte)),
                contenu=texte,
                taille_police_pt=_pt(taille) if isinstance(taille, Mapping) else None,
            )
        )
    return TexteSlides(tuple(fragments))


def _transformation(transformation: Any) -> Transformation:
    if not isinstance(transformation, Mapping):
        return Transformation()
    facteur = _facteur_emu(transformation.get("unit"))
    return Transformation(
        echelle_x=float(transformation.get("scaleX", 1.0)),
        echelle_y=float(transformation.get("scaleY", 1.0)),
        cisaillement_x=float(transformation.get("shearX", 0.0)),
        cisaillement_y=float(transformation.get("shearY", 0.0)),
        translation_x_emu=float(transformation.get("translateX", 0.0)) * facteur,
        translation_y_emu=float(transformation.get("translateY", 0.0)) * facteur,
    )


def _couleur(remplissage: Any) -> Couleur | None:
    """`SolidFill` → `Couleur`, ou `None` si le fond n'est pas une couleur pleine lisible."""
    if not isinstance(remplissage, Mapping):
        return None
    couleur = remplissage.get("color") or {}
    rvb = couleur.get("rgbColor")
    if isinstance(rvb, Mapping):
        return Couleur(
            rvb=(
                float(rvb.get("red", 0.0)),
                float(rvb.get("green", 0.0)),
                float(rvb.get("blue", 0.0)),
            )
        )
    theme = couleur.get("themeColor")
    return Couleur(theme=str(theme)) if theme else None


def _facteur_emu(unite: Any) -> float:
    return float(EMU_PAR_PT) if unite == "PT" else 1.0


def _emu(dimension: Any) -> float:
    """`Dimension` Slides → EMU. Absente : 0, comme un champ numérique omis par l'API."""
    if not isinstance(dimension, Mapping):
        return 0.0
    return float(dimension.get("magnitude") or 0.0) * _facteur_emu(dimension.get("unit"))


def _pt(dimension: Mapping[str, Any]) -> float:
    """`Dimension` → points (taille de police Slides, longueurs Docs)."""
    magnitude = float(dimension.get("magnitude") or 0.0)
    return magnitude / EMU_PAR_PT if dimension.get("unit") == "EMU" else magnitude


# --------------------------------------------------------------------------------------
# Docs
# --------------------------------------------------------------------------------------


class SorteElementDocs(StrEnum):
    """Sorte d'un `StructuralElement` Docs."""

    PARAGRAPHE = "paragraphe"
    TABLEAU = "tableau"
    SAUT_DE_SECTION = "saut_de_section"
    SOMMAIRE = "sommaire"
    AUTRE = "autre"


@dataclass(frozen=True, slots=True)
class ElementDocs:
    """Un élément structurel : `[debut, fin[` en unités UTF-16, comme l'API.

    `texte` : les `textRun` d'un paragraphe recollés, **retour à la ligne final compris**, et
    chaque élément sans texte (image en ligne, saut de page…) compté pour ses indices en
    `OBJET_EN_LIGNE` — c'est ce qui fait tomber les indices juste. Vide pour un tableau, un saut
    de section, un sommaire.
    """

    debut: int
    fin: int
    sorte: SorteElementDocs
    texte: str = ""
    tableau: TableauDocs | None = None


@dataclass(frozen=True, slots=True)
class CelluleDocs:
    debut: int
    fin: int
    contenu: tuple[ElementDocs, ...]

    @property
    def texte(self) -> str:
        return "".join(element.texte for element in self.contenu)


@dataclass(frozen=True, slots=True)
class LigneTableauDocs:
    """Une ligne. `entete` : ligne d'en-tête du tableau (`tableHeader`), répétée sur chaque page
    quand elle est épinglée (`pinTableHeaderRows`, GEN-10)."""

    debut: int
    fin: int
    cellules: tuple[CelluleDocs, ...]
    entete: bool = False
    hauteur_min_pt: float | None = None


@dataclass(frozen=True, slots=True)
class TableauDocs:
    nb_lignes: int
    nb_colonnes: int
    lignes: tuple[LigneTableauDocs, ...]


@dataclass(frozen=True, slots=True)
class OngletDocs:
    """Un onglet (enfants mis à plat, dans l'ordre de `texte()`). `entetes` et `pieds` vont de
    l'identifiant du segment — le `segmentId` des requêtes — à son contenu."""

    onglet_id: str
    titre: str
    corps: tuple[ElementDocs, ...]
    entetes: Mapping[str, tuple[ElementDocs, ...]] = field(default_factory=dict)
    pieds: Mapping[str, tuple[ElementDocs, ...]] = field(default_factory=dict)

    def tableaux(self) -> Iterator[ElementDocs]:
        """Tableaux du corps, au premier niveau, dans l'ordre du document."""
        return (e for e in self.corps if e.sorte is SorteElementDocs.TABLEAU)


@dataclass(frozen=True, slots=True)
class StructureDocument:
    onglets: tuple[OngletDocs, ...]


def iterer_onglets(tabs: Iterable[Any]) -> Iterator[Mapping[str, Any]]:
    """Chaque onglet (`Tab`), enfants compris, parent d'abord — la portée de `replaceAllText`."""
    for onglet in tabs:
        if not isinstance(onglet, Mapping):
            continue
        yield onglet
        yield from iterer_onglets(onglet.get("childTabs") or [])


def lire_document(reponse: Mapping[str, Any]) -> StructureDocument:
    """Réponse de `documents.get` (`includeTabsContent=True`, `MASQUE_DOCUMENT`) → modèle typé.

    `IntegrationError` sans onglet, pour la même raison que `texte()` : un document « vide »
    rendrait un rendu introuvable, pas une panne nommée.
    """
    onglets: list[OngletDocs] = []
    for onglet in iterer_onglets(reponse.get("tabs") or []):
        contenu = onglet.get("documentTab")
        if not isinstance(contenu, Mapping):
            continue
        proprietes = onglet.get("tabProperties") or {}
        onglets.append(
            OngletDocs(
                onglet_id=str(proprietes.get("tabId") or ""),
                titre=str(proprietes.get("title") or ""),
                corps=_contenu_docs((contenu.get("body") or {}).get("content") or []),
                entetes=_segments(contenu.get("headers")),
                pieds=_segments(contenu.get("footers")),
            )
        )
    if not onglets:
        raise IntegrationError(
            SERVICE_DRIVE,
            "reponse_inexploitable",
            "Le document Google lu ne porte aucun onglet exploitable.",
        )
    return StructureDocument(tuple(onglets))


def _segments(segments: Any) -> dict[str, tuple[ElementDocs, ...]]:
    if not isinstance(segments, Mapping):
        return {}
    return {
        str(identifiant): _contenu_docs((segment or {}).get("content") or [])
        for identifiant, segment in segments.items()
    }


def _contenu_docs(elements: Iterable[Any]) -> tuple[ElementDocs, ...]:
    return tuple(_element_docs(e) for e in elements if isinstance(e, Mapping))


#: Tient la place d'un élément de paragraphe qui n'est pas du texte (image en ligne, saut de
#: page, numéro de page…) : il occupe des indices dans le document, et le texte recollé doit
#: les compter pour qu'une position trouvée dans le texte soit celle de l'API.
OBJET_EN_LIGNE: Final[str] = "￼"


def _texte_fragment_docs(fragment: Mapping[str, Any]) -> str:
    """Texte d'un élément de paragraphe ; un élément sans texte (image, saut de page,
    `autoText`…) compte pour ses indices, en `OBJET_EN_LIGNE`."""
    run = fragment.get("textRun")
    if isinstance(run, Mapping) and run.get("content"):
        return str(run["content"])
    largeur = int(fragment.get("endIndex") or 0) - int(fragment.get("startIndex") or 0)
    return OBJET_EN_LIGNE * max(largeur, 0)


def _element_docs(element: Mapping[str, Any]) -> ElementDocs:
    debut = int(element.get("startIndex") or 0)
    fin = int(element.get("endIndex") or 0)
    paragraphe = element.get("paragraph")
    if isinstance(paragraphe, Mapping):
        texte = "".join(
            _texte_fragment_docs(fragment)
            for fragment in paragraphe.get("elements") or []
            if isinstance(fragment, Mapping)
        )
        return ElementDocs(debut, fin, SorteElementDocs.PARAGRAPHE, texte=texte)
    tableau = element.get("table")
    if isinstance(tableau, Mapping):
        return ElementDocs(debut, fin, SorteElementDocs.TABLEAU, tableau=_tableau_docs(tableau))
    if isinstance(element.get("tableOfContents"), Mapping):
        return ElementDocs(debut, fin, SorteElementDocs.SOMMAIRE)
    if isinstance(element.get("sectionBreak"), Mapping):
        return ElementDocs(debut, fin, SorteElementDocs.SAUT_DE_SECTION)
    return ElementDocs(debut, fin, SorteElementDocs.AUTRE)


def _tableau_docs(tableau: Mapping[str, Any]) -> TableauDocs:
    lignes: list[LigneTableauDocs] = []
    for ligne in tableau.get("tableRows") or []:
        ligne = ligne or {}
        style = ligne.get("tableRowStyle") or {}
        minimum = style.get("minRowHeight")
        lignes.append(
            LigneTableauDocs(
                debut=int(ligne.get("startIndex") or 0),
                fin=int(ligne.get("endIndex") or 0),
                cellules=tuple(
                    CelluleDocs(
                        debut=int((cellule or {}).get("startIndex") or 0),
                        fin=int((cellule or {}).get("endIndex") or 0),
                        contenu=_contenu_docs((cellule or {}).get("content") or []),
                    )
                    for cellule in ligne.get("tableCells") or []
                ),
                entete=bool(style.get("tableHeader")),
                hauteur_min_pt=_pt(minimum) if isinstance(minimum, Mapping) else None,
            )
        )
    return TableauDocs(
        nb_lignes=int(tableau.get("rows") or len(lignes)),
        nb_colonnes=int(tableau.get("columns") or 0),
        lignes=tuple(lignes),
    )
