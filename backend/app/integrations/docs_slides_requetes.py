"""Constructeurs des requêtes `batchUpdate` de la génération composée (§5.7, GEN-09 à GEN-15).

Des fonctions **pures** : chacune rend le dictionnaire d'**une** requête de l'API, sans appel ni
état. Elles s'enchaînent dans une liste que `DocsSlidesClient.appliquer()` envoie en un seul
`batchUpdate`, appliqué **atomiquement** et **dans l'ordre** par Google : une requête voit l'effet
des précédentes (une ligne insérée décale les indices des suivantes, une diapositive dupliquée
existe pour la requête d'après).

Les noms et les champs suivent la référence, vérifiée le 2026-10-19 :

https://developers.google.com/workspace/slides/api/reference/rest/v1/presentations/request
https://developers.google.com/workspace/docs/api/reference/rest/v1/documents/request

Deux API, deux vocabulaires, et des pièges de nom : Slides insère **des** lignes
(`insertTableRows`, jusqu'à 20 par requête) dans un tableau désigné par son identifiant ; Docs en
insère **une** (`insertTableRow`) dans un tableau désigné par l'**indice de son début**. Les
fonctions Docs portent le suffixe `_docs` ; les autres visent Slides.

Ce que ces fonctions vérifient : seulement ce que la référence énonce et qu'un appelant peut
manquer sans le voir avant le `400` de Google — format des identifiants imposés, nombre de lignes
insérées. Le reste (un objet inexistant, un indice hors du tableau) ne
se sait qu'avec le document : c'est Google qui refuse, et le lot entier avec.

**Aucun scope de plus** : toutes ces requêtes passent par `presentations.batchUpdate` et
`documents.batchUpdate`, déjà couvertes par `auth/drive` (`INTEGRATIONS.md` §3.2). Un scope
s'accorde par méthode, pas par sorte de requête.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Final

from app.integrations.docs_slides_structure import Couleur, Transformation

#: Lignes insérées au plus par une requête `insertTableRows` (Slides) — « Maximum 20 ».
MAX_LIGNES_PAR_INSERTION: Final[int] = 20

#: Identifiant imposé à un objet dupliqué : « must start with `[a-zA-Z0-9_]` », la suite peut
#: aussi porter `-` et `:`, longueur de 5 à 50.
_MOTIF_IDENTIFIANT_OBJET: Final[re.Pattern[str]] = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_\-:]{4,49}")


Requete = dict[str, Any]


def identifiant_objet_valide(identifiant: str) -> bool:
    """Un identifiant imposé (`duplicateObject.objectIds`) serait-il accepté par Slides ?"""
    return _MOTIF_IDENTIFIANT_OBJET.fullmatch(identifiant) is not None


# --------------------------------------------------------------------------------------
# Slides
# --------------------------------------------------------------------------------------


def dupliquer_objet(object_id: str, nouveaux_ids: Mapping[str, str] | None = None) -> Requete:
    """`duplicateObject` : duplique une diapositive ou un élément, placé juste après l'original.

    `nouveaux_ids` va d'un identifiant **existant** (l'objet, ou l'un de ses éléments quand c'est
    une diapositive) à celui de sa copie. L'imposer permet d'enchaîner, dans le même lot, des
    requêtes sur la copie sans attendre la réponse ; un identifiant omis est tiré au hasard par
    Google, et se lit dans la réponse (`duplicateObject.objectId`). Les valeurs doivent être
    uniques dans la présentation.

    `ValueError` sur un identifiant imposé que Slides refuserait.
    """
    requete: dict[str, Any] = {"objectId": object_id}
    if nouveaux_ids:
        invalides = sorted(v for v in nouveaux_ids.values() if not identifiant_objet_valide(v))
        if invalides:
            raise ValueError(f"Identifiants d'objet refusés par Slides : {invalides}")
        requete["objectIds"] = dict(nouveaux_ids)
    return {"duplicateObject": requete}


def supprimer_objet(object_id: str) -> Requete:
    """`deleteObject` : supprime une diapositive ou un élément de page (un groupe, avec ses
    enfants)."""
    return {"deleteObject": {"objectId": object_id}}


def _cellule(ligne: int, colonne: int) -> dict[str, int]:
    return {"rowIndex": ligne, "columnIndex": colonne}


def inserer_lignes_tableau(
    tableau_id: str, ligne: int, *, nombre: int = 1, dessous: bool = True, colonne: int = 0
) -> Requete:
    """`insertTableRows` : `nombre` lignes au-dessous (ou au-dessus) de la ligne de référence.

    `ValueError` hors de 1 à `MAX_LIGNES_PAR_INSERTION` : au-delà, enchaîner plusieurs requêtes.
    """
    if not 1 <= nombre <= MAX_LIGNES_PAR_INSERTION:
        raise ValueError(f"insertTableRows insère de 1 à 20 lignes, pas {nombre}.")
    return {
        "insertTableRows": {
            "tableObjectId": tableau_id,
            "cellLocation": _cellule(ligne, colonne),
            "insertBelow": dessous,
            "number": nombre,
        }
    }


def supprimer_ligne_tableau(tableau_id: str, ligne: int, *, colonne: int = 0) -> Requete:
    """`deleteTableRow` : supprime la ligne de cette cellule (toutes celles qu'elle couvre si elle
    est fusionnée verticalement)."""
    return {
        "deleteTableRow": {"tableObjectId": tableau_id, "cellLocation": _cellule(ligne, colonne)}
    }


def inserer_colonnes_tableau(
    tableau_id: str, colonne: int, *, nombre: int = 1, droite: bool = True, ligne: int = 0
) -> Requete:
    """`insertTableColumns` : `nombre` colonnes à droite (ou à gauche) de la colonne de
    référence, qui leur donne son style (GEN-13, colonnes de temps de l'échéancier).

    `ValueError` hors de 1 à `MAX_LIGNES_PAR_INSERTION` : la référence borne aussi les colonnes
    à 20 par requête.
    """
    if not 1 <= nombre <= MAX_LIGNES_PAR_INSERTION:
        raise ValueError(f"insertTableColumns insère de 1 à 20 colonnes, pas {nombre}.")
    return {
        "insertTableColumns": {
            "tableObjectId": tableau_id,
            "cellLocation": _cellule(ligne, colonne),
            "insertRight": droite,
            "number": nombre,
        }
    }


def supprimer_colonne_tableau(tableau_id: str, colonne: int, *, ligne: int = 0) -> Requete:
    """`deleteTableColumn` : supprime la colonne de cette cellule."""
    return {
        "deleteTableColumn": {
            "tableObjectId": tableau_id,
            "cellLocation": _cellule(ligne, colonne),
        }
    }


def regler_largeur_colonnes(
    tableau_id: str, largeur_emu: float, *, colonnes: Sequence[int]
) -> Requete:
    """`updateTableColumnProperties` : largeur de colonnes, en EMU (GEN-13). Slides refuserait
    une colonne de moins de 32 pt (406 400 EMU) : l'échéancier n'en pose jamais de plus étroite
    (`marqueurs.LARGEUR_MINIMALE_COLONNE_PT` ; à confirmer, `INTEGRATIONS.md` §7)."""
    if not colonnes:
        raise ValueError("Aucune colonne à régler.")
    return {
        "updateTableColumnProperties": {
            "objectId": tableau_id,
            "columnIndices": list(colonnes),
            "tableColumnProperties": {"columnWidth": {"magnitude": largeur_emu, "unit": "EMU"}},
            "fields": "columnWidth",
        }
    }


def mettre_au_premier_plan(object_ids: Sequence[str]) -> Requete:
    """`updatePageElementsZOrder` (`BRING_TO_FRONT`) : des éléments d'une même page passent
    devant les autres, dans l'ordre donné (GEN-13, jalons posés sur le tableau)."""
    if not object_ids:
        raise ValueError("Aucun élément à mettre au premier plan.")
    return {
        "updatePageElementsZOrder": {
            "pageElementObjectIds": list(object_ids),
            "operation": "BRING_TO_FRONT",
        }
    }


def regler_hauteur_min_lignes(
    tableau_id: str, hauteur_emu: float, *, lignes: Sequence[int] | None = None
) -> Requete:
    """`updateTableRowProperties` : hauteur **minimale** des lignes, en EMU (GEN-10, lignes
    étirées pour remplir la zone). `lignes` omis : toutes les lignes du tableau."""
    requete: dict[str, Any] = {
        "objectId": tableau_id,
        "tableRowProperties": {"minRowHeight": {"magnitude": hauteur_emu, "unit": "EMU"}},
        "fields": "minRowHeight",
    }
    if lignes is not None:
        requete["rowIndices"] = list(lignes)
    return {"updateTableRowProperties": requete}


def _couleur_opaque(couleur: Couleur) -> dict[str, Any]:
    if couleur.rvb is not None:
        rouge, vert, bleu = couleur.rvb
        return {"rgbColor": {"red": rouge, "green": vert, "blue": bleu}}
    if couleur.theme:
        return {"themeColor": couleur.theme}
    raise ValueError("Couleur sans valeur RVB ni couleur de thème.")


def colorer_cellules(
    tableau_id: str,
    couleur: Couleur,
    *,
    ligne: int,
    colonne: int,
    nb_lignes: int = 1,
    nb_colonnes: int = 1,
) -> Requete:
    """`updateTableCellProperties` : fond plein des cellules d'un rectangle (GEN-13, barres de
    l'échéancier). La couleur se lit d'ordinaire dans le template (`Couleur`)."""
    return {
        "updateTableCellProperties": {
            "objectId": tableau_id,
            "tableRange": {
                "location": _cellule(ligne, colonne),
                "rowSpan": nb_lignes,
                "columnSpan": nb_colonnes,
            },
            "tableCellProperties": {
                "tableCellBackgroundFill": {"solidFill": {"color": _couleur_opaque(couleur)}}
            },
            "fields": "tableCellBackgroundFill.solidFill.color",
        }
    }


def _intervalle(debut: int | None, fin: int | None) -> dict[str, Any]:
    """`Range` Slides : tout le texte, à partir d'un indice, ou un intervalle fixe."""
    if debut is None and fin is None:
        return {"type": "ALL"}
    if fin is None:
        return {"type": "FROM_START_INDEX", "startIndex": debut}
    if debut is None:
        debut = 0
    if fin <= debut:
        raise ValueError(f"Intervalle de texte vide ou inversé : [{debut}, {fin}[.")
    return {"type": "FIXED_RANGE", "startIndex": debut, "endIndex": fin}


def changer_taille_texte(
    objet_id: str,
    taille_pt: float,
    *,
    cellule: tuple[int, int] | None = None,
    debut: int | None = None,
    fin: int | None = None,
) -> Requete:
    """`updateTextStyle` : taille de police, en points (GEN-12, texte ajusté à son cadre).

    Tout le texte de l'objet sans `debut` ni `fin`. `cellule` (`(ligne, colonne)`) est
    **obligatoire** pour un tableau et interdit ailleurs : c'est l'appelant qui sait ce qu'il vise.
    """
    requete: dict[str, Any] = {
        "objectId": objet_id,
        "style": {"fontSize": {"magnitude": taille_pt, "unit": "PT"}},
        "textRange": _intervalle(debut, fin),
        "fields": "fontSize",
    }
    if cellule is not None:
        requete["cellLocation"] = _cellule(*cellule)
    return {"updateTextStyle": requete}


def _critere(cherche: str) -> dict[str, Any]:
    # `matchCase` : `{{Client}}` et `{{client}}` sont deux balises, pas une (GEN-02).
    return {"text": cherche, "matchCase": True}


def remplacer_tout_texte(cherche: str, remplacement: str, *, pages: Sequence[str] = ()) -> Requete:
    """`replaceAllText` (Slides) : toutes les occurrences, **limitées à des pages** si `pages`
    n'est pas vide — c'est ce qui remplit les balises d'élément d'une diapositive dupliquée sans
    toucher aux autres (GEN-12). Omis, aucune restriction : comme `remplacer_balises`.

    Une page de notes ou un identifiant inconnu dans `pages` vaut un `400` (référence).
    """
    requete: dict[str, Any] = {"containsText": _critere(cherche), "replaceText": str(remplacement)}
    if pages:
        requete["pageObjectIds"] = list(pages)
    return {"replaceAllText": requete}


def transformer_element(
    object_id: str, transformation: Transformation, *, relative: bool = False
) -> Requete:
    """`updatePageElementTransform` : place et échelle d'un élément (GEN-11, GEN-13).

    `ABSOLUTE` remplace la transformation de l'élément ; `relative=True` la **compose** avec
    l'existante (`RELATIVE`, « multiplies the new matrix onto the existing one ») — un décalage
    pur se donne alors en translation seule, échelle 1.
    """
    return {
        "updatePageElementTransform": {
            "objectId": object_id,
            "transform": {
                "scaleX": transformation.echelle_x,
                "scaleY": transformation.echelle_y,
                "shearX": transformation.cisaillement_x,
                "shearY": transformation.cisaillement_y,
                "translateX": transformation.translation_x_emu,
                "translateY": transformation.translation_y_emu,
                "unit": "EMU",
            },
            "applyMode": "RELATIVE" if relative else "ABSOLUTE",
        }
    }


def inserer_texte(
    objet_id: str, texte: str, *, rang: int = 0, cellule: tuple[int, int] | None = None
) -> Requete:
    """`insertText` (Slides) : texte inséré à l'indice `rang` d'une forme ou d'une cellule — une
    cellule d'une ligne insérée naît vide, c'est ainsi qu'on la remplit (GEN-10)."""
    requete: dict[str, Any] = {"objectId": objet_id, "text": texte, "insertionIndex": rang}
    if cellule is not None:
        requete["cellLocation"] = _cellule(*cellule)
    return {"insertText": requete}


def supprimer_texte(
    objet_id: str,
    *,
    cellule: tuple[int, int] | None = None,
    debut: int | None = None,
    fin: int | None = None,
) -> Requete:
    """`deleteText` (Slides) : tout le texte d'une forme ou d'une cellule, ou un intervalle."""
    requete: dict[str, Any] = {"objectId": objet_id, "textRange": _intervalle(debut, fin)}
    if cellule is not None:
        requete["cellLocation"] = _cellule(*cellule)
    return {"deleteText": requete}


# --------------------------------------------------------------------------------------
# Docs
# --------------------------------------------------------------------------------------


def _position(index: int, onglet: str | None) -> dict[str, Any]:
    """`Location` du **corps** (`segmentId` omis). `onglet` omis : le premier onglet, d'après la
    référence — à préciser dès qu'un document en a plusieurs."""
    position: dict[str, Any] = {"index": index}
    if onglet:
        position["tabId"] = onglet
    return position


def _cellule_docs(debut_tableau: int, ligne: int, colonne: int, onglet: str | None) -> Any:
    return {
        "tableStartLocation": _position(debut_tableau, onglet),
        "rowIndex": ligne,
        "columnIndex": colonne,
    }


def inserer_ligne_tableau_docs(
    debut_tableau: int,
    ligne: int,
    *,
    colonne: int = 0,
    dessous: bool = True,
    onglet: str | None = None,
) -> Requete:
    """`insertTableRow` : **une** ligne, vide, sous (ou sur) la ligne de référence d'un tableau
    désigné par l'indice de son début (`ElementDocs.debut`). Décale tout ce qui suit."""
    return {
        "insertTableRow": {
            "tableCellLocation": _cellule_docs(debut_tableau, ligne, colonne, onglet),
            "insertBelow": dessous,
        }
    }


def supprimer_ligne_tableau_docs(
    debut_tableau: int, ligne: int, *, colonne: int = 0, onglet: str | None = None
) -> Requete:
    """`deleteTableRow` : supprime une ligne (GEN-14, ligne conditionnelle ; ligne modèle)."""
    return {
        "deleteTableRow": {
            "tableCellLocation": _cellule_docs(debut_tableau, ligne, colonne, onglet)
        }
    }


def supprimer_intervalle_docs(debut: int, fin: int, *, onglet: str | None = None) -> Requete:
    """`deleteContentRange` : supprime `[debut, fin[` du corps (GEN-14, paragraphe conditionnel).

    Google refuse (`400`) ce qui laisserait une structure invalide : le dernier retour à la ligne
    d'un segment ou d'une cellule, une **partie** de tableau (une ligne s'enlève par
    `supprimer_ligne_tableau_docs`), le retour à la ligne qui précède un tableau sans le tableau.
    """
    if fin <= debut:
        raise ValueError(f"Intervalle vide ou inversé : [{debut}, {fin}[.")
    intervalle: dict[str, Any] = {"startIndex": debut, "endIndex": fin}
    if onglet:
        intervalle["tabId"] = onglet
    return {"deleteContentRange": {"range": intervalle}}


def epingler_entete_tableau_docs(
    debut_tableau: int, nb_lignes: int = 1, *, onglet: str | None = None
) -> Requete:
    """`pinTableHeaderRows` : les `nb_lignes` premières lignes forment l'en-tête, **répété en
    haut de chaque page** (GEN-10, tableau Docs sur plusieurs pages). `0` désépingle tout.

    C'est la requête que la référence décrit pour cet usage ; `updateTableRowStyle.tableHeader`
    n'y est documenté que comme un état (« Whether the row is a table header »).
    """
    if nb_lignes < 0:
        raise ValueError("Nombre de lignes d'en-tête négatif.")
    return {
        "pinTableHeaderRows": {
            "tableStartLocation": _position(debut_tableau, onglet),
            "pinnedHeaderRowsCount": nb_lignes,
        }
    }


def inserer_texte_docs(texte: str, index: int, *, onglet: str | None = None) -> Requete:
    """`insertText` (Docs) : texte inséré à `index`, dans un paragraphe existant — c'est ainsi
    qu'on remplit une cellule d'une ligne insérée (GEN-10). Un `\\n` crée un paragraphe."""
    return {"insertText": {"text": texte, "location": _position(index, onglet)}}
