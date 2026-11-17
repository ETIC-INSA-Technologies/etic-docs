"""Modèle en mémoire d'un Google Slides et d'un Google Docs — la génération composée (§5.7).

Complète `FauxServiceDocsSlides` (`tests/faux_drive.py`) : un fichier peut y porter une
**structure**, un dictionnaire de la forme exacte de `presentations.get` / `documents.get`, que
les requêtes d'un `batchUpdate` modifient comme les vraies API — dupliquer une diapositive crée de
nouveaux identifiants, insérer une ligne décale les indices qui suivent, supprimer un objet le
retire, changer une taille de police la change. `get` la ressert, filtrée par le masque `fields`.

Ce qui est simulé l'est d'après la référence des deux API ; ce qu'elle refuse lève
`RequeteRefuseeError`, que le faux service traduit en `400` sans rien appliquer du lot (atomicité).
Ce que la simulation **ne sait pas faire** lève `NotImplementedError` : un test qui l'atteint doit
échouer bruyamment plutôt que passer sur une simulation fausse.

Simplifications assumées, toutes sans effet sur ce que lit `lire_structure` :

- Slides : pas de marqueurs de paragraphe (`paragraphMarker`) dans les `textElements` ; une ligne
  insérée naît vide et garde le fond de sa ligne de référence ; poser une hauteur minimale fixe la
  hauteur rendue (le contenu est supposé tenir) ;
- Docs : indices en unités UTF-16 recalculés après chaque requête — un caractère de début pour
  le tableau, un par ligne, un par cellule, un de fin ; un `insertText` qui porte des retours à
  la ligne crée autant de paragraphes ; une suppression d'éléments entiers peut s'arrêter dans le
  paragraphe suivant, qui garde sa fin ; supprimer la seule ligne d'un tableau, ou un intervalle
  qui fusionne deux paragraphes autrement, n'est pas simulé ;
- les deux : `replaceAllText` ne franchit pas un fragment (`textRun`) — comme
  `FauxServiceDocsSlides.insaisissables`, une balise coupée par la mise en forme est introuvable.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Iterator
from typing import Any

#: Taille de page d'une présentation 16:9, en EMU.
LARGEUR_PAGE_EMU = 9_144_000
HAUTEUR_PAGE_EMU = 5_143_500

#: Identifiant imposé accepté par Slides — redit ici, et non importé du client : un faux qui
#: partagerait la règle du client ne pourrait pas la contredire.
_MOTIF_IDENTIFIANT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_\-:]{4,49}")


class RequeteRefuseeError(Exception):
    """Ce que Google refuserait en `400` — le lot entier échoue."""


# --------------------------------------------------------------------------------------
# Masque `fields` (syntaxe des réponses partielles Google)
# --------------------------------------------------------------------------------------

Arbre = dict[str, "Arbre | None"]


def analyser_masque(masque: str) -> Arbre:
    """`a,b/c,d(e,f/g)` → `{"a": None, "b": {"c": None}, "d": {"e": None, "f": {"g": None}}}`.

    `None` : le champ entier. `ValueError` sur un masque mal formé — Google répondrait `400`, et
    un masque du client qui ne s'analyse pas ici est un bogue à voir tout de suite.
    """
    position = 0

    def nom() -> str:
        nonlocal position
        debut = position
        while position < len(masque) and (masque[position].isalnum() or masque[position] == "_"):
            position += 1
        if debut == position:
            raise ValueError(f"Masque mal formé à la position {position} : {masque!r}")
        return masque[debut:position]

    def liste() -> Arbre:
        nonlocal position
        arbre: Arbre = {}
        while True:
            chemin = [nom()]
            while position < len(masque) and masque[position] == "/":
                position += 1
                chemin.append(nom())
            sous: Arbre | None = None
            if position < len(masque) and masque[position] == "(":
                position += 1
                sous = liste()
                if position >= len(masque) or masque[position] != ")":
                    raise ValueError(f"Parenthèse non fermée : {masque!r}")
                position += 1
            _fusionner(arbre, chemin, sous)
            if position < len(masque) and masque[position] == ",":
                position += 1
                continue
            return arbre

    arbre = liste()
    if position != len(masque):
        raise ValueError(f"Masque mal formé à la position {position} : {masque!r}")
    return arbre


def _fusionner(arbre: Arbre, chemin: list[str], sous: Arbre | None) -> None:
    *parents, feuille = chemin
    noeud = arbre
    for partie in parents:
        existant = noeud.get(partie, {})
        if existant is None:
            return  # déjà demandé entier
        noeud[partie] = existant
        noeud = existant
    if feuille in noeud and (noeud[feuille] is None or sous is None):
        noeud[feuille] = None
    elif feuille in noeud and sous is not None:
        for cle, valeur in sous.items():
            _fusionner(noeud[feuille], [cle], valeur)  # type: ignore[arg-type]
    else:
        noeud[feuille] = sous


def filtrer(valeur: Any, arbre: Arbre | None) -> Any:
    """Réponse partielle : ne garde que les champs du masque, dans les objets et les listes."""
    if arbre is None:
        return valeur
    if isinstance(valeur, list):
        return [filtrer(element, arbre) for element in valeur]
    if isinstance(valeur, dict):
        return {cle: filtrer(valeur[cle], sous) for cle, sous in arbre.items() if cle in valeur}
    return valeur


# --------------------------------------------------------------------------------------
# Fabriques pour les tests
# --------------------------------------------------------------------------------------


def _fragment(contenu: str, taille_pt: float | None = None) -> dict[str, Any]:
    style: dict[str, Any] = {}
    if taille_pt is not None:
        style["fontSize"] = {"magnitude": taille_pt, "unit": "PT"}
    return {"textRun": {"content": contenu, "style": style}}


def _taille(largeur: float, hauteur: float) -> dict[str, Any]:
    return {
        "width": {"magnitude": largeur, "unit": "EMU"},
        "height": {"magnitude": hauteur, "unit": "EMU"},
    }


def _place(x: float, y: float) -> dict[str, Any]:
    return {"scaleX": 1, "scaleY": 1, "translateX": x, "translateY": y, "unit": "EMU"}


def forme(
    object_id: str,
    texte: str = "",
    *,
    taille_pt: float | None = None,
    titre: str = "",
    x: float = 0,
    y: float = 0,
    largeur: float = 3_000_000,
    hauteur: float = 1_000_000,
    fond: tuple[float, float, float] | None = None,
) -> dict[str, Any]:
    """Une zone de texte. `texte` reçoit le retour à la ligne final que Slides ajoute ; `fond`,
    une couleur pleine RVB (légende d'un échéancier)."""
    element: dict[str, Any] = {
        "objectId": object_id,
        "size": _taille(largeur, hauteur),
        "transform": _place(x, y),
        "shape": {
            "shapeType": "TEXT_BOX",
            "text": {"textElements": [_fragment(texte + "\n", taille_pt)] if texte else []},
        },
    }
    if titre:
        element["title"] = titre
    if fond is not None:
        rouge, vert, bleu = fond
        element["shape"]["shapeProperties"] = {
            "shapeBackgroundFill": {
                "solidFill": {"color": {"rgbColor": {"red": rouge, "green": vert, "blue": bleu}}}
            }
        }
    return element


def tableau(
    object_id: str,
    lignes: list[list[str]],
    *,
    hauteur_ligne: float = 400_000,
    largeur_colonne: float = 1_500_000,
    taille_pt: float | None = None,
) -> dict[str, Any]:
    """Un tableau Slides, une chaîne par cellule."""
    colonnes = max((len(ligne) for ligne in lignes), default=0)
    return {
        "objectId": object_id,
        "size": _taille(largeur_colonne * colonnes, hauteur_ligne * len(lignes)),
        "transform": _place(0, 0),
        "table": {
            "rows": len(lignes),
            "columns": colonnes,
            "tableColumns": [
                {"columnWidth": {"magnitude": largeur_colonne, "unit": "EMU"}}
                for _ in range(colonnes)
            ],
            "tableRows": [
                {
                    "rowHeight": {"magnitude": hauteur_ligne, "unit": "EMU"},
                    "tableCells": [
                        {
                            "rowSpan": 1,
                            "columnSpan": 1,
                            "text": {
                                "textElements": [_fragment(texte + "\n", taille_pt)]
                                if texte
                                else []
                            },
                        }
                        for texte in ligne
                    ],
                }
                for ligne in lignes
            ],
        },
    }


def image(
    object_id: str,
    *,
    titre: str = "",
    description: str = "",
    source: str = "https://exemple.test/demonstration.jpg",
) -> dict[str, Any]:
    """Une image, son texte alternatif (`title`, `description`) et l'adresse d'où elle vient."""
    element: dict[str, Any] = {
        "objectId": object_id,
        "size": _taille(1_250_000, 1_250_000),
        "transform": _place(0, 0),
        "image": {"contentUrl": source, "sourceUrl": source},
    }
    if titre:
        element["title"] = titre
    if description:
        element["description"] = description
    return element


#: Adresses qu'un `replaceImage` ne sait pas lire : Google refuse le lot en `400`.
ADRESSES_ILLISIBLES: set[str] = set()


def groupe(
    object_id: str, *enfants: dict[str, Any], titre: str = "", x: float = 0, y: float = 0
) -> dict[str, Any]:
    """Un groupe de formes, placé en `(x, y)` ; ses enfants gardent leur transformation, relative
    à celle du groupe comme chez Slides."""
    element: dict[str, Any] = {
        "objectId": object_id,
        "size": _taille(3_000_000, 1_000_000),
        "transform": _place(x, y),
        "elementGroup": {"children": list(enfants)},
    }
    if titre:
        element["title"] = titre
    return element


def diapositive(object_id: str, *elements: dict[str, Any], notes: str = "") -> dict[str, Any]:
    """Une diapositive et sa page de notes (`<id>_notes`, forme `<id>_notes_texte`)."""
    texte_notes = f"{object_id}_notes_texte"
    page_notes: dict[str, Any] = {
        "objectId": f"{object_id}_notes",
        "pageType": "NOTES",
        "notesProperties": {"speakerNotesObjectId": texte_notes},
        "pageElements": [forme(texte_notes, notes)] if notes else [],
    }
    return {
        "objectId": object_id,
        "pageType": "SLIDE",
        "pageElements": list(elements),
        "slideProperties": {"notesPage": page_notes},
    }


def presentation(*diapositives: dict[str, Any]) -> dict[str, Any]:
    structure = {
        "pageSize": _taille(LARGEUR_PAGE_EMU, HAUTEUR_PAGE_EMU),
        "slides": list(diapositives),
        "masters": [{"objectId": "maitre"}],
        "layouts": [{"objectId": "disposition"}],
    }
    reindexer(structure, document=False)
    return structure


def paragraphe(texte: str) -> dict[str, Any]:
    """Un paragraphe Docs ; le retour à la ligne final est ajouté, comme Google le rend."""
    return {"paragraph": {"elements": [_fragment(texte + "\n")]}}


def tableau_docs(lignes: list[list[str]], *, entete: int = 0) -> dict[str, Any]:
    """Un tableau Docs ; chaque cellule porte un paragraphe."""
    return {
        "table": {
            "rows": len(lignes),
            "columns": max((len(ligne) for ligne in lignes), default=0),
            "tableRows": [
                {
                    "tableRowStyle": {"tableHeader": True} if rang < entete else {},
                    "tableCells": [{"content": [paragraphe(texte)]} for texte in ligne],
                }
                for rang, ligne in enumerate(lignes)
            ],
        }
    }


def document(*elements: dict[str, Any], entete: str = "") -> dict[str, Any]:
    """Un document à un onglet `t.0` : saut de section initial, puis les éléments donnés."""
    onglet: dict[str, Any] = {"body": {"content": [{"sectionBreak": {}}, *elements]}}
    if entete:
        onglet["headers"] = {"h.0": {"content": [paragraphe(entete)]}}
    structure = {
        "documentId": "",
        "tabs": [{"tabProperties": {"tabId": "t.0", "title": "Onglet 1"}, "documentTab": onglet}],
    }
    reindexer(structure, document=True)
    return structure


def structure_par_defaut(texte: str, *, document_: bool) -> dict[str, Any]:
    """Structure d'un fichier déposé avec un simple `texte` : un paragraphe par ligne (Docs), une
    zone de texte sur une diapositive (Slides). `texte_de_structure` la ramène au même texte."""
    if document_:
        return document(*(paragraphe(ligne) for ligne in texte.split("\n")))
    return presentation(diapositive("diapositive_1", forme("forme_1", texte)))


# --------------------------------------------------------------------------------------
# Texte et indices
# --------------------------------------------------------------------------------------


def _l16(texte: str) -> int:
    """Longueur en unités UTF-16 — l'unité des indices des deux API."""
    return len(texte.encode("utf-16-le")) // 2


def _couper_chaine(texte: str, unites: int) -> tuple[str, str]:
    compte = 0
    for rang, caractere in enumerate(texte):
        if compte >= unites:
            return texte[:rang], texte[rang:]
        compte += _l16(caractere)
    return texte, ""


def _longueur(element: dict[str, Any]) -> int:
    fragment = element.get("textRun")
    return _l16(fragment["content"]) if fragment is not None else 1


def _couper(elements: list[dict[str, Any]], position: int) -> int:
    """Garantit une frontière de fragment à `position` ; rend le rang du fragment qui y commence."""
    courant = 0
    for rang, element in enumerate(elements):
        if courant == position:
            return rang
        longueur = _longueur(element)
        if courant < position < courant + longueur:
            fragment = element.get("textRun")
            if fragment is None:
                raise RequeteRefuseeError("Indice au milieu d'un objet inséré.")
            avant, apres = _couper_chaine(fragment["content"], position - courant)
            second = copy.deepcopy(element)
            fragment["content"] = avant
            second["textRun"]["content"] = apres
            elements.insert(rang + 1, second)
            return rang + 1
        courant += longueur
    if courant == position:
        return len(elements)
    raise RequeteRefuseeError(f"Indice {position} hors du texte (longueur {courant}).")


def _longueur_totale(elements: list[dict[str, Any]]) -> int:
    return sum(_longueur(element) for element in elements)


def _inserer(elements: list[dict[str, Any]], position: int, texte: str) -> None:
    rang = _couper(elements, position)
    voisin = elements[rang - 1] if rang > 0 else (elements[0] if elements else None)
    style = copy.deepcopy(((voisin or {}).get("textRun") or {}).get("style") or {})
    elements.insert(rang, {"textRun": {"content": texte, "style": style}})


def _retirer(elements: list[dict[str, Any]], debut: int, fin: int) -> None:
    premier = _couper(elements, debut)
    dernier = _couper(elements, fin)
    del elements[premier:dernier]


def _remplacer_dans(
    elements: list[dict[str, Any]], cherche: str, valeur: str, matchcase: bool
) -> int:
    """`replaceAllText` dans une liste de fragments, fragment par fragment."""
    total = 0
    for element in elements:
        fragment = element.get("textRun")
        if fragment is None:
            continue
        contenu = fragment["content"]
        if matchcase:
            total += contenu.count(cherche)
            fragment["content"] = contenu.replace(cherche, valeur)
        else:
            motif = re.compile(re.escape(cherche), re.IGNORECASE)
            fragment["content"], nombre = motif.subn(lambda _m: valeur, contenu)
            total += nombre
    return total


def reindexer(structure: dict[str, Any], *, document: bool) -> None:
    """Recalcule indices, nombres de lignes et positions de cellules — après chaque requête."""
    if document:
        for onglet in _onglets(structure.get("tabs") or []):
            contenu = onglet.get("documentTab") or {}
            _disposer((contenu.get("body") or {}).get("content") or [], 0)
            for nom in ("headers", "footers", "footnotes"):
                for segment in (contenu.get(nom) or {}).values():
                    _disposer(segment.get("content") or [], 0)
        return
    for texte in _textes_presentation(structure, notes=True):
        elements = [e for e in texte.get("textElements") or [] if _longueur(e) > 0]
        position = 0
        for element in elements:
            element["startIndex"] = position
            position += _longueur(element)
            element["endIndex"] = position
        texte["textElements"] = elements
    for element in _elements_presentation(structure, notes=False):
        table = element.get("table")
        if table is not None:
            table["rows"] = len(table["tableRows"])
            table["columns"] = len(table.get("tableColumns") or []) or table.get("columns", 0)
            for rang, ligne in enumerate(table["tableRows"]):
                for colonne, cellule in enumerate(ligne["tableCells"]):
                    cellule["location"] = {"rowIndex": rang, "columnIndex": colonne}


def _disposer(contenu: list[dict[str, Any]], position: int) -> int:
    for element in contenu:
        element["startIndex"] = position
        if "paragraph" in element:
            for fragment in element["paragraph"].get("elements") or []:
                fragment["startIndex"] = position
                position += _longueur(fragment)
                fragment["endIndex"] = position
        elif "sectionBreak" in element:
            position += 1
        elif "table" in element:
            table = element["table"]
            table["rows"] = len(table["tableRows"])
            position += 1
            for ligne in table["tableRows"]:
                ligne["startIndex"] = position
                position += 1
                for cellule in ligne["tableCells"]:
                    cellule["startIndex"] = position
                    position = _disposer(cellule["content"], position + 1)
                    cellule["endIndex"] = position
                ligne["endIndex"] = position
            position += 1
        elif "tableOfContents" in element:
            position = _disposer(element["tableOfContents"].get("content") or [], position + 1) + 1
        element["endIndex"] = position
    return position


def texte_de_structure(structure: dict[str, Any], *, document: bool) -> str:
    """Le texte « plat » du faux Drive, recalculé d'une structure — l'export PDF le reflète.

    Un paragraphe (Docs) ou une zone de texte (Slides) par ligne, sans son retour à la ligne
    final ; ni notes ni en-têtes : ce que `texte()` aurait rendu du corps.
    """
    if document:
        lignes: list[str] = []
        for onglet in _onglets(structure.get("tabs") or []):
            corps = ((onglet.get("documentTab") or {}).get("body") or {}).get("content") or []
            lignes.extend(_lignes_docs(corps))
        return "\n".join(lignes)
    return "\n".join(
        _sans_fin_de_ligne(_texte_brut(texte))
        for texte in _textes_presentation(structure, notes=False)
    )


def _sans_fin_de_ligne(texte: str) -> str:
    return texte[:-1] if texte.endswith("\n") else texte


def _texte_brut(texte: dict[str, Any]) -> str:
    return "".join(
        (e.get("textRun") or {}).get("content", "") for e in texte.get("textElements") or []
    )


def _lignes_docs(contenu: list[dict[str, Any]]) -> Iterator[str]:
    for element in contenu:
        if "paragraph" in element:
            yield _sans_fin_de_ligne(
                "".join(
                    (f.get("textRun") or {}).get("content", "")
                    for f in element["paragraph"].get("elements") or []
                )
            )
        elif "table" in element:
            for ligne in element["table"]["tableRows"]:
                for cellule in ligne["tableCells"]:
                    yield from _lignes_docs(cellule["content"])


# --------------------------------------------------------------------------------------
# Parcours
# --------------------------------------------------------------------------------------


def _onglets(tabs: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for onglet in tabs:
        yield onglet
        yield from _onglets(onglet.get("childTabs") or [])


def _pages(structure: dict[str, Any], *, notes: bool) -> Iterator[dict[str, Any]]:
    for page in structure.get("slides") or []:
        yield page
        if notes:
            page_notes = (page.get("slideProperties") or {}).get("notesPage")
            if page_notes is not None:
                yield page_notes


def _parcourir(elements: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for element in elements:
        yield element
        yield from _parcourir((element.get("elementGroup") or {}).get("children") or [])


def _elements_presentation(structure: dict[str, Any], *, notes: bool) -> Iterator[dict[str, Any]]:
    for page in _pages(structure, notes=notes):
        yield from _parcourir(page.get("pageElements") or [])


def _textes_element(element: dict[str, Any]) -> Iterator[dict[str, Any]]:
    forme_ = element.get("shape")
    if forme_ is not None:
        yield forme_.setdefault("text", {"textElements": []})
    table = element.get("table")
    if table is not None:
        for ligne in table["tableRows"]:
            for cellule in ligne["tableCells"]:
                yield cellule.setdefault("text", {"textElements": []})


def _textes_presentation(structure: dict[str, Any], *, notes: bool) -> Iterator[dict[str, Any]]:
    for element in _elements_presentation(structure, notes=notes):
        yield from _textes_element(element)


def _identifiants(structure: dict[str, Any]) -> set[str]:
    identifiants: set[str] = set()
    for page in _pages(structure, notes=True):
        identifiants.add(page["objectId"])
        identifiants.update(e["objectId"] for e in _parcourir(page.get("pageElements") or []))
    return identifiants


def _localiser(
    structure: dict[str, Any], object_id: str
) -> tuple[list[dict[str, Any]], int, dict[str, Any]]:
    """`(liste qui le contient, rang, objet)` d'une diapositive ou d'un élément de page."""
    diapositives = structure.get("slides") or []
    for rang, page in enumerate(diapositives):
        if page["objectId"] == object_id:
            return diapositives, rang, page
    for page in _pages(structure, notes=True):
        trouve = _localiser_dans(page.get("pageElements") or [], object_id)
        if trouve is not None:
            return trouve
    raise RequeteRefuseeError(f"Objet inconnu : {object_id}")


def _localiser_dans(
    elements: list[dict[str, Any]], object_id: str
) -> tuple[list[dict[str, Any]], int, dict[str, Any]] | None:
    for rang, element in enumerate(elements):
        if element["objectId"] == object_id:
            return elements, rang, element
        enfants = (element.get("elementGroup") or {}).get("children")
        if enfants:
            trouve = _localiser_dans(enfants, object_id)
            if trouve is not None:
                return trouve
    return None


def _element(structure: dict[str, Any], object_id: str, sorte: str) -> dict[str, Any]:
    _liste, _rang, element = _localiser(structure, object_id)
    if sorte not in element:
        raise RequeteRefuseeError(f"{object_id} n'est pas un élément « {sorte} ».")
    return element


def _poser_champs(cible: dict[str, Any], source: dict[str, Any], champs: str) -> None:
    """Applique un `fields` d'une requête `update…` : chaque chemin est copié de la source, ou
    effacé de la cible s'il en est absent — la sémantique des masques de mise à jour Google."""
    if not champs:
        raise RequeteRefuseeError("`fields` vide.")
    for chemin in champs.split(","):
        *parents, feuille = chemin.strip().split(".")
        valeur: Any = source
        for partie in [*parents, feuille]:
            valeur = valeur.get(partie) if isinstance(valeur, dict) else None
        noeud = cible
        for partie in parents:
            noeud = noeud.setdefault(partie, {})
        if valeur is None:
            noeud.pop(feuille, None)
        else:
            noeud[feuille] = copy.deepcopy(valeur)


# --------------------------------------------------------------------------------------
# Application d'un lot
# --------------------------------------------------------------------------------------


def appliquer_requetes(
    structure: dict[str, Any],
    requetes: list[dict[str, Any]],
    *,
    document: bool,
    insaisissables: set[str],
    nouvel_identifiant: Callable[[], str],
) -> list[dict[str, Any]]:
    """Applique les requêtes **dans l'ordre**, sur `structure` (à passer en copie : un refus en
    cours de lot la laisse à moitié modifiée). Rend une réponse par requête."""
    applicateur = _Docs if document else _Slides
    reponses: list[dict[str, Any]] = []
    for requete in requetes:
        if len(requete) != 1:
            raise RequeteRefuseeError("Une requête porte exactement une opération.")
        ((sorte, corps),) = requete.items()
        methode = getattr(applicateur, sorte, None)
        if methode is None:
            raise NotImplementedError(f"Requête non simulée : {sorte}")
        reponse = methode(structure, corps, insaisissables, nouvel_identifiant)
        reponses.append({sorte: reponse} if reponse is not None else {})
        reindexer(structure, document=document)
    return reponses


def _remplacer_partout(
    textes: Iterator[list[dict[str, Any]]], corps: dict[str, Any], insaisissables: set[str]
) -> dict[str, int]:
    critere = corps.get("containsText") or {}
    cherche = str(critere.get("text") or "")
    if not cherche:
        raise RequeteRefuseeError("Texte cherché vide.")
    if critere.get("searchByRegex"):
        raise NotImplementedError("searchByRegex n'est pas simulé.")
    total = 0
    for elements in textes:
        if cherche in insaisissables:
            continue
        total += _remplacer_dans(
            elements, cherche, str(corps.get("replaceText", "")), bool(critere.get("matchCase"))
        )
    return {"occurrencesChanged": total}


class _Slides:
    """Requêtes de `presentations.batchUpdate` — une méthode par sorte, au nom de l'API."""

    @staticmethod
    def duplicateObject(structure, corps, _insaisissables, nouvel_identifiant):  # noqa: N802
        liste, rang, objet = _localiser(structure, corps["objectId"])
        imposes = dict(corps.get("objectIds") or {})
        existants = _identifiants(structure)
        for valeur in imposes.values():
            if not _MOTIF_IDENTIFIANT.fullmatch(valeur) or valeur in existants:
                raise RequeteRefuseeError(f"Identifiant imposé refusé : {valeur}")
        copie = copy.deepcopy(objet)
        correspondance: dict[str, str] = {}

        def renommer(element: dict[str, Any]) -> None:
            ancien = element["objectId"]
            nouveau = imposes.get(ancien) or nouvel_identifiant()
            correspondance[ancien] = nouveau
            element["objectId"] = nouveau

        if liste is structure.get("slides"):
            renommer(copie)
            page_notes = (copie.get("slideProperties") or {}).get("notesPage")
            pages = [copie] + ([page_notes] if page_notes else [])
            for page in pages[1:]:
                renommer(page)
            for page in pages:
                for element in _parcourir(page.get("pageElements") or []):
                    renommer(element)
            if page_notes:
                proprietes = page_notes.setdefault("notesProperties", {})
                ancien = proprietes.get("speakerNotesObjectId")
                if ancien in correspondance:
                    proprietes["speakerNotesObjectId"] = correspondance[ancien]
        else:
            for element in _parcourir([copie]):
                renommer(element)
        liste.insert(rang + 1, copie)
        return {"objectId": copie["objectId"]}

    @staticmethod
    def deleteObject(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        liste, rang, _objet = _localiser(structure, corps["objectId"])
        del liste[rang]

    @staticmethod
    def _ligne_valide(table: dict[str, Any], cellule: dict[str, Any]) -> int:
        rang = int(cellule.get("rowIndex", 0))
        if not 0 <= rang < len(table["tableRows"]):
            raise RequeteRefuseeError(f"Ligne {rang} hors du tableau.")
        return rang

    @staticmethod
    def insertTableRows(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        table = _element(structure, corps["tableObjectId"], "table")["table"]
        nombre = int(corps.get("number", 1))
        if not 1 <= nombre <= 20:
            raise RequeteRefuseeError("insertTableRows : de 1 à 20 lignes.")
        rang = _Slides._ligne_valide(table, corps.get("cellLocation") or {})
        modele = table["tableRows"][rang]
        nouvelles = []
        for _ in range(nombre):
            ligne = copy.deepcopy(modele)
            for cellule in ligne["tableCells"]:
                cellule["text"] = {"textElements": []}
            nouvelles.append(ligne)
        position = rang + 1 if corps.get("insertBelow") else rang
        table["tableRows"][position:position] = nouvelles

    @staticmethod
    def deleteTableRow(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        table = _element(structure, corps["tableObjectId"], "table")["table"]
        rang = _Slides._ligne_valide(table, corps.get("cellLocation") or {})
        if len(table["tableRows"]) == 1:
            raise NotImplementedError("Supprimer la dernière ligne d'un tableau n'est pas simulé.")
        del table["tableRows"][rang]

    @staticmethod
    def _colonne_valide(table: dict[str, Any], cellule: dict[str, Any]) -> int:
        rang = int(cellule.get("columnIndex", 0))
        if not 0 <= rang < len(table["tableColumns"]):
            raise RequeteRefuseeError(f"Colonne {rang} hors du tableau.")
        return rang

    @staticmethod
    def insertTableColumns(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        """Les colonnes insérées prennent la largeur et le fond de la colonne de référence, et
        naissent vides."""
        table = _element(structure, corps["tableObjectId"], "table")["table"]
        nombre = int(corps.get("number", 1))
        if not 1 <= nombre <= 20:
            raise RequeteRefuseeError("insertTableColumns : de 1 à 20 colonnes.")
        reference = corps.get("cellLocation") or {}
        _Slides._ligne_valide(table, reference)
        rang = _Slides._colonne_valide(table, reference)
        position = rang + 1 if corps.get("insertRight") else rang
        colonne = table["tableColumns"][rang]
        table["tableColumns"][position:position] = [copy.deepcopy(colonne) for _ in range(nombre)]
        for ligne in table["tableRows"]:
            modele = ligne["tableCells"][rang]
            nouvelles = []
            for _ in range(nombre):
                cellule = copy.deepcopy(modele)
                cellule["text"] = {"textElements": []}
                nouvelles.append(cellule)
            ligne["tableCells"][position:position] = nouvelles

    @staticmethod
    def deleteTableColumn(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        table = _element(structure, corps["tableObjectId"], "table")["table"]
        rang = _Slides._colonne_valide(table, corps.get("cellLocation") or {})
        if len(table["tableColumns"]) == 1:
            raise NotImplementedError("Supprimer la seule colonne d'un tableau n'est pas simulé.")
        del table["tableColumns"][rang]
        for ligne in table["tableRows"]:
            del ligne["tableCells"][rang]

    @staticmethod
    def updateTableColumnProperties(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        """Slides refuse une colonne de moins de 32 pt (406 400 EMU) : la simulation aussi, pour
        qu'un rendu qui en poserait une échoue ici comme chez Google."""
        table = _element(structure, corps["objectId"], "table")["table"]
        rangs = corps.get("columnIndices")
        rangs = range(len(table["tableColumns"])) if rangs is None else rangs
        for rang in rangs:
            if not 0 <= rang < len(table["tableColumns"]):
                raise RequeteRefuseeError(f"Colonne {rang} hors du tableau.")
            colonne = table["tableColumns"][rang]
            _poser_champs(
                colonne, corps.get("tableColumnProperties") or {}, corps.get("fields", "")
            )
            largeur = colonne.get("columnWidth") or {}
            facteur = 12_700 if largeur.get("unit") == "PT" else 1
            if float(largeur.get("magnitude") or 0) * facteur < 406_400:
                raise RequeteRefuseeError("Une colonne de tableau fait au moins 32 pt.")

    @staticmethod
    def updatePageElementsZOrder(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        """Seule `BRING_TO_FRONT` est simulée : les éléments, d'une même page et hors de tout
        groupe, passent en fin de liste — devant les autres —, dans l'ordre donné."""
        if corps.get("operation") != "BRING_TO_FRONT":
            raise NotImplementedError(f"Ordre non simulé : {corps.get('operation')}")
        identifiants = list(corps.get("pageElementObjectIds") or [])
        pages = [
            page
            for page in structure.get("slides") or []
            if any(e["objectId"] in identifiants for e in page.get("pageElements") or [])
        ]
        if not identifiants or len(pages) != 1:
            raise RequeteRefuseeError("Les éléments doivent être sur une même page.")
        elements = pages[0]["pageElements"]
        par_id = {e["objectId"]: e for e in elements}
        if any(i not in par_id for i in identifiants):
            raise RequeteRefuseeError("Un élément groupé ne change pas de plan.")
        restants = [e for e in elements if e["objectId"] not in identifiants]
        pages[0]["pageElements"] = restants + [par_id[i] for i in identifiants]

    @staticmethod
    def updateTableRowProperties(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        table = _element(structure, corps["objectId"], "table")["table"]
        rangs = corps.get("rowIndices")
        rangs = range(len(table["tableRows"])) if rangs is None else rangs
        for rang in rangs:
            if not 0 <= rang < len(table["tableRows"]):
                raise RequeteRefuseeError(f"Ligne {rang} hors du tableau.")
            ligne = table["tableRows"][rang]
            proprietes = ligne.setdefault("tableRowProperties", {})
            _poser_champs(
                proprietes, corps.get("tableRowProperties") or {}, corps.get("fields", "")
            )
            if "minRowHeight" in proprietes:
                ligne["rowHeight"] = copy.deepcopy(proprietes["minRowHeight"])

    @staticmethod
    def updateTableCellProperties(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        table = _element(structure, corps["objectId"], "table")["table"]
        plage = corps.get("tableRange")
        if plage is None:
            lignes, colonnes = range(len(table["tableRows"])), range(int(table["columns"]))
        else:
            debut = plage.get("location") or {}
            ligne0, colonne0 = int(debut.get("rowIndex", 0)), int(debut.get("columnIndex", 0))
            lignes = range(ligne0, ligne0 + int(plage.get("rowSpan", 1)))
            colonnes = range(colonne0, colonne0 + int(plage.get("columnSpan", 1)))
        for rang in lignes:
            for colonne in colonnes:
                try:
                    cellule = table["tableRows"][rang]["tableCells"][colonne]
                except IndexError as exc:
                    raise RequeteRefuseeError(
                        f"Cellule ({rang}, {colonne}) hors du tableau."
                    ) from exc
                _poser_champs(
                    cellule.setdefault("tableCellProperties", {}),
                    corps.get("tableCellProperties") or {},
                    corps.get("fields", ""),
                )

    @staticmethod
    def _texte_vise(structure: dict[str, Any], corps: dict[str, Any]) -> list[dict[str, Any]]:
        _liste, _rang, element = _localiser(structure, corps["objectId"])
        cellule = corps.get("cellLocation")
        if "table" in element:
            if cellule is None:
                raise RequeteRefuseeError("cellLocation est obligatoire pour un tableau.")
            try:
                case = element["table"]["tableRows"][int(cellule.get("rowIndex", 0))]["tableCells"][
                    int(cellule.get("columnIndex", 0))
                ]
            except IndexError as exc:
                raise RequeteRefuseeError("Cellule hors du tableau.") from exc
            return case.setdefault("text", {"textElements": []}).setdefault("textElements", [])
        if cellule is not None:
            raise RequeteRefuseeError("cellLocation n'est permis que pour un tableau.")
        if "shape" not in element:
            raise RequeteRefuseeError(f"{corps['objectId']} ne porte pas de texte.")
        texte = element["shape"].setdefault("text", {"textElements": []})
        return texte.setdefault("textElements", [])

    @staticmethod
    def _bornes(elements: list[dict[str, Any]], intervalle: dict[str, Any]) -> tuple[int, int]:
        longueur = _longueur_totale(elements)
        sorte = intervalle.get("type")
        if sorte == "ALL":
            return 0, longueur
        debut = int(intervalle.get("startIndex", 0))
        fin = longueur if sorte == "FROM_START_INDEX" else int(intervalle.get("endIndex", 0))
        if sorte not in ("FIXED_RANGE", "FROM_START_INDEX") or not 0 <= debut <= fin <= longueur:
            raise RequeteRefuseeError(f"Intervalle de texte invalide : {intervalle}")
        return debut, fin

    @staticmethod
    def updateTextStyle(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        elements = _Slides._texte_vise(structure, corps)
        debut, fin = _Slides._bornes(elements, corps.get("textRange") or {})
        premier, dernier = _couper(elements, debut), _couper(elements, fin)
        for element in elements[premier:dernier]:
            _poser_champs(
                element["textRun"].setdefault("style", {}),
                corps.get("style") or {},
                corps.get("fields", ""),
            )

    @staticmethod
    def insertText(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        elements = _Slides._texte_vise(structure, corps)
        _inserer(elements, int(corps.get("insertionIndex", 0)), str(corps.get("text", "")))

    @staticmethod
    def deleteText(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        elements = _Slides._texte_vise(structure, corps)
        debut, fin = _Slides._bornes(elements, corps.get("textRange") or {})
        _retirer(elements, debut, fin)

    @staticmethod
    def _pages_visees(structure: dict[str, Any], corps: dict[str, Any], *, notes: bool) -> list:
        pages = list(_pages(structure, notes=True))
        identifiants = corps.get("pageObjectIds") or []
        if not identifiants:
            return pages if notes else list(structure.get("slides") or [])
        par_id = {page["objectId"]: page for page in pages}
        visees = []
        for identifiant in identifiants:
            page = par_id.get(identifiant)
            if page is None or (not notes and page.get("pageType") == "NOTES"):
                raise RequeteRefuseeError(f"Page refusée : {identifiant}")
            visees.append(page)
        return visees

    @staticmethod
    def replaceAllText(structure, corps, insaisissables, _nouvel):  # noqa: N802
        pages = _Slides._pages_visees(structure, corps, notes=True)
        textes = (
            texte.setdefault("textElements", [])
            for page in pages
            for element in _parcourir(page.get("pageElements") or [])
            for texte in _textes_element(element)
        )
        return _remplacer_partout(textes, corps, insaisissables)

    @staticmethod
    def replaceImage(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        """L'image prend l'adresse donnée ; place, taille et texte alternatif restent."""
        element = _element(structure, corps["imageObjectId"], "image")
        url = str(corps.get("url") or "")
        if not url.startswith("https://") or url in ADRESSES_ILLISIBLES:
            raise RequeteRefuseeError("There was a problem retrieving the image.")
        element["image"] = {"contentUrl": url, "sourceUrl": url}

    @staticmethod
    def updatePageElementTransform(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        liste, _rang, element = _localiser(structure, corps["objectId"])
        if liste is structure.get("slides"):
            raise RequeteRefuseeError("Une diapositive n'a pas de transformation.")
        nouvelle = _matrice(corps.get("transform") or {})
        if corps.get("applyMode") == "RELATIVE":
            nouvelle = _composer(nouvelle, _matrice(element.get("transform") or {}))
        elif corps.get("applyMode") != "ABSOLUTE":
            raise RequeteRefuseeError("applyMode doit valoir RELATIVE ou ABSOLUTE.")
        element["transform"] = nouvelle


_Matrice = dict[str, Any]


def _matrice(transformation: dict[str, Any]) -> _Matrice:
    facteur = 12_700 if transformation.get("unit") == "PT" else 1
    return {
        "scaleX": float(transformation.get("scaleX", 0.0)),
        "scaleY": float(transformation.get("scaleY", 0.0)),
        "shearX": float(transformation.get("shearX", 0.0)),
        "shearY": float(transformation.get("shearY", 0.0)),
        "translateX": float(transformation.get("translateX", 0.0)) * facteur,
        "translateY": float(transformation.get("translateY", 0.0)) * facteur,
        "unit": "EMU",
    }


def _composer(nouvelle: _Matrice, ancienne: _Matrice) -> _Matrice:
    """`nouvelle × ancienne` — « multiplies the new matrix onto the existing one »."""
    a, b, c, d = nouvelle["scaleX"], nouvelle["shearY"], nouvelle["shearX"], nouvelle["scaleY"]
    tx, ty = nouvelle["translateX"], nouvelle["translateY"]
    return {
        "scaleX": a * ancienne["scaleX"] + c * ancienne["shearY"],
        "shearX": a * ancienne["shearX"] + c * ancienne["scaleY"],
        "shearY": b * ancienne["scaleX"] + d * ancienne["shearY"],
        "scaleY": b * ancienne["shearX"] + d * ancienne["scaleY"],
        "translateX": a * ancienne["translateX"] + c * ancienne["translateY"] + tx,
        "translateY": b * ancienne["translateX"] + d * ancienne["translateY"] + ty,
        "unit": "EMU",
    }


# --------------------------------------------------------------------------------------
# Docs
# --------------------------------------------------------------------------------------


def _onglet_vise(structure: dict[str, Any], position: dict[str, Any]) -> dict[str, Any]:
    """`documentTab` visé : celui de `tabId`, ou le premier (« if omitted, the first tab »)."""
    if position.get("segmentId"):
        raise NotImplementedError("Requêtes structurelles hors du corps non simulées.")
    onglets = list(_onglets(structure.get("tabs") or []))
    identifiant = position.get("tabId")
    for onglet in onglets:
        if not identifiant or (onglet.get("tabProperties") or {}).get("tabId") == identifiant:
            return onglet["documentTab"]
    raise RequeteRefuseeError(f"Onglet inconnu : {identifiant}")


def _corps(structure: dict[str, Any], position: dict[str, Any]) -> list[dict[str, Any]]:
    return _onglet_vise(structure, position)["body"]["content"]


def _tableau_a(contenu: list[dict[str, Any]], index: int) -> dict[str, Any]:
    for element in contenu:
        if "table" in element:
            if element["startIndex"] == index:
                return element["table"]
            for ligne in element["table"]["tableRows"]:
                for cellule in ligne["tableCells"]:
                    if cellule["startIndex"] < index < cellule["endIndex"]:
                        return _tableau_a(cellule["content"], index)
    raise RequeteRefuseeError(f"Aucun tableau ne commence à l'indice {index}.")


def _paragraphe_et_conteneur(
    contenu: list[dict[str, Any]], index: int
) -> tuple[list[dict[str, Any]], int]:
    """Paragraphe qui contient `index` (cellules comprises), la liste qui le contient et son
    rang — l'insertion se fait dans un paragraphe existant, « not at a table's start index » ;
    un `insertText` qui porte un retour à la ligne y ajoute des paragraphes."""
    for rang, element in enumerate(contenu):
        if not element["startIndex"] <= index < element["endIndex"]:
            continue
        if "paragraph" in element:
            return contenu, rang
        if "table" in element:
            for ligne in element["table"]["tableRows"]:
                for cellule in ligne["tableCells"]:
                    if cellule["startIndex"] < index < cellule["endIndex"]:
                        return _paragraphe_et_conteneur(cellule["content"], index)
        break
    raise RequeteRefuseeError(f"L'indice {index} n'est pas dans un paragraphe.")


def _scinder(conteneur: list[dict[str, Any]], rang: int) -> None:
    """Coupe un paragraphe à chacun de ses retours à la ligne : un par paragraphe, comme Docs
    après un `insertText` qui en porte. Chaque morceau garde le style de son fragment."""
    paragraphe = conteneur[rang]["paragraph"]
    morceaux: list[list[dict[str, Any]]] = [[]]
    for fragment in paragraphe.get("elements") or []:
        run = fragment.get("textRun")
        if run is None:
            morceaux[-1].append(fragment)
            continue
        lignes = run["content"].split("\n")
        for position, ligne in enumerate(lignes):
            fin_de_ligne = position < len(lignes) - 1
            contenu = ligne + ("\n" if fin_de_ligne else "")
            if contenu:
                style = copy.deepcopy(run.get("style") or {})
                morceaux[-1].append({"textRun": {"content": contenu, "style": style}})
            if fin_de_ligne:
                morceaux.append([])
    autres = {cle: valeur for cle, valeur in paragraphe.items() if cle != "elements"}
    conteneur[rang : rang + 1] = [
        {"paragraph": {**copy.deepcopy(autres), "elements": morceau}}
        for morceau in morceaux
        if morceau
    ]


def _ligne_docs(table: dict[str, Any], cellule: dict[str, Any]) -> int:
    rang = int(cellule.get("rowIndex", 0))
    if not 0 <= rang < len(table["tableRows"]):
        raise RequeteRefuseeError(f"Ligne {rang} hors du tableau.")
    return rang


def _supprimer_intervalle(contenu: list[dict[str, Any]], debut: int, fin: int) -> None:
    touches = [e for e in contenu if e["startIndex"] < fin and e["endIndex"] > debut]
    if not touches:
        raise RequeteRefuseeError("Intervalle hors du document.")
    entiers = [e for e in touches if debut <= e["startIndex"] and e["endIndex"] <= fin]
    if len(touches) == 1 and not entiers:
        element = touches[0]
        if "table" in element:
            for ligne in element["table"]["tableRows"]:
                for cellule in ligne["tableCells"]:
                    if cellule["startIndex"] < debut and fin <= cellule["endIndex"]:
                        return _supprimer_intervalle(cellule["content"], debut, fin)
            raise RequeteRefuseeError("Supprimer une partie de tableau.")
        if "paragraph" in element:
            if fin >= element["endIndex"]:
                raise NotImplementedError("Fusionner deux paragraphes n'est pas simulé.")
            depart = element["startIndex"]
            _retirer(element["paragraph"]["elements"], debut - depart, fin - depart)
            return None
        raise RequeteRefuseeError("Intervalle dans un élément non modifiable.")
    if len(entiers) != len(touches):
        if any("table" in e for e in touches if e not in entiers):
            raise RequeteRefuseeError("Supprimer une partie de tableau.")
        dernier = touches[-1]
        if entiers == touches[:-1] and "paragraph" in dernier and fin < dernier["endIndex"]:
            # Des éléments entiers, puis le début du paragraphe suivant : il garde sa fin, retour
            # à la ligne compris — ce que fait une suppression arrêtée avant un tableau.
            _retirer(dernier["paragraph"]["elements"], 0, fin - dernier["startIndex"])
            for element in entiers:
                contenu.remove(element)
            return None
        raise NotImplementedError("Supprimer une partie de paragraphe à cheval n'est pas simulé.")
    dernier = contenu.index(touches[-1])
    if dernier == len(contenu) - 1:
        raise RequeteRefuseeError("Supprimer le dernier retour à la ligne d'un segment.")
    suivant = contenu[dernier + 1]
    if "paragraph" in touches[-1] and any(
        cle in suivant for cle in ("table", "tableOfContents", "sectionBreak")
    ):
        raise RequeteRefuseeError("Supprimer le retour à la ligne qui précède un tableau.")
    for element in touches:
        contenu.remove(element)
    return None


class _Docs:
    """Requêtes de `documents.batchUpdate` — une méthode par sorte, au nom de l'API."""

    @staticmethod
    def insertTableRow(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        cellule = corps.get("tableCellLocation") or {}
        debut = cellule.get("tableStartLocation") or {}
        table = _tableau_a(_corps(structure, debut), int(debut.get("index", -1)))
        rang = _ligne_docs(table, cellule)
        modele = table["tableRows"][rang]
        style = {
            cle: copy.deepcopy(valeur)
            for cle, valeur in (modele.get("tableRowStyle") or {}).items()
            if cle == "minRowHeight"
        }
        ligne = {
            "tableRowStyle": style,
            "tableCells": [
                {"content": [{"paragraph": {"elements": [{"textRun": {"content": "\n"}}]}}]}
                for _ in modele["tableCells"]
            ],
        }
        table["tableRows"].insert(rang + 1 if corps.get("insertBelow") else rang, ligne)

    @staticmethod
    def deleteTableRow(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        cellule = corps.get("tableCellLocation") or {}
        debut = cellule.get("tableStartLocation") or {}
        table = _tableau_a(_corps(structure, debut), int(debut.get("index", -1)))
        rang = _ligne_docs(table, cellule)
        if len(table["tableRows"]) == 1:
            raise NotImplementedError("Supprimer la seule ligne d'un tableau n'est pas simulé.")
        del table["tableRows"][rang]

    @staticmethod
    def deleteContentRange(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        intervalle = corps.get("range") or {}
        debut, fin = int(intervalle.get("startIndex", 0)), int(intervalle.get("endIndex", 0))
        if fin <= debut:
            raise RequeteRefuseeError("Intervalle vide.")
        _supprimer_intervalle(_corps(structure, intervalle), debut, fin)

    @staticmethod
    def replaceAllText(structure, corps, insaisissables, _nouvel):  # noqa: N802
        onglets = set((corps.get("tabsCriteria") or {}).get("tabIds") or [])
        segments: list[list[dict[str, Any]]] = []
        for onglet in _onglets(structure.get("tabs") or []):
            if onglets and (onglet.get("tabProperties") or {}).get("tabId") not in onglets:
                continue
            contenu = onglet["documentTab"]
            segments.append(contenu["body"]["content"])
            for nom in ("headers", "footers", "footnotes"):
                segments.extend(s["content"] for s in (contenu.get(nom) or {}).values())
        textes = (fragments for segment in segments for fragments in _fragments_docs(segment))
        return _remplacer_partout(textes, corps, insaisissables)

    @staticmethod
    def pinTableHeaderRows(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        debut = corps.get("tableStartLocation") or {}
        table = _tableau_a(_corps(structure, debut), int(debut.get("index", -1)))
        nombre = int(corps.get("pinnedHeaderRowsCount", 0))
        if not 0 <= nombre <= len(table["tableRows"]):
            raise RequeteRefuseeError("Plus de lignes d'en-tête que de lignes.")
        for rang, ligne in enumerate(table["tableRows"]):
            style = ligne.setdefault("tableRowStyle", {})
            if rang < nombre:
                style["tableHeader"] = True
            else:
                style.pop("tableHeader", None)

    @staticmethod
    def insertText(structure, corps, _insaisissables, _nouvel):  # noqa: N802
        position = corps.get("location") or {}
        texte = str(corps.get("text", ""))
        if not texte:
            raise RequeteRefuseeError("Texte inséré vide.")
        index = int(position.get("index", -1))
        conteneur, rang = _paragraphe_et_conteneur(_corps(structure, position), index)
        element = conteneur[rang]
        _inserer(element["paragraph"]["elements"], index - element["startIndex"], texte)
        if "\n" in texte:
            _scinder(conteneur, rang)


def _fragments_docs(contenu: list[dict[str, Any]]) -> Iterator[list[dict[str, Any]]]:
    for element in contenu:
        if "paragraph" in element:
            yield element["paragraph"]["elements"]
        elif "table" in element:
            for ligne in element["table"]["tableRows"]:
                for cellule in ligne["tableCells"]:
                    yield from _fragments_docs(cellule["content"])
        elif "tableOfContents" in element:
            yield from _fragments_docs(element["tableOfContents"].get("content") or [])
