"""Exécuteur des rendus d'un Google Docs : du plan aux requêtes `batchUpdate` (GEN-10, GEN-14).

Reçoit l'analyse des marqueurs de la **copie** (`marqueurs.analyser_document`), les éléments des
listes (`FournisseurElements`) et les valeurs résolues des balises ordinaires, et rend la liste
des requêtes qui composent le document — envoyée en **un seul** `batchUpdate`, donc appliquée
atomiquement par Google (`DocsSlidesClient.appliquer`). Le remplacement des balises ordinaires
vient **ensuite**, par le `replaceAllText` de toujours.

**Indices calculés de la fin vers le début.** Toutes les positions viennent d'une seule lecture
de la copie. Un lot s'applique dans l'ordre, et chaque requête décale ce qui la suit : les
opérations sont donc émises de la **dernière position du document vers la première**, chacune
ne touchant que ce qui est à sa position ou après. Aucune ne déplace ce qu'une opération
suivante vise ; aucune relecture entre deux lots n'est nécessaire. Le seul calcul qui dépend
d'une requête du même lot est celui des cellules des lignes insérées, dont la forme est fixée
par l'API : une ligne vide de `C` cellules occupe `1 + 2C` indices (un pour la ligne, puis par
cellule un pour la cellule et un pour son paragraphe vide), et le contenu de sa cellule `k`
commence à `début de ligne + 2 + 2k`.

**Tableau à lignes répétées** (GEN-10). `n` lignes vides sont insérées sous la ligne modèle,
remplies de la dernière cellule de la dernière ligne à la première — une insertion ne décale
que ce qui la suit —, puis la ligne modèle est supprimée : les lignes fixes (totaux) restent
après. Les lignes qui précèdent la ligne modèle forment l'en-tête, **épinglé**
(`pinTableHeaderRows`) : Docs le répète en haut de chaque page où le tableau se poursuit.
Le texte de chaque cellule est celui de la cellule modèle, balises d'élément remplacées pour
l'élément ; ses balises ordinaires restent, et le remplacement qui suit les remplit.

**Bloc conditionnel** (GEN-14). Gardé : ses deux paragraphes de balise sont supprimés. Supprimé :
tout, de l'ouverture à la fermeture comprise. Docs refuse de supprimer le retour à la ligne qui
précède un tableau, un sommaire ou un saut de section, comme le dernier du corps : un paragraphe
de balise ainsi placé (`ParagrapheMarque.protege`) perd son texte et reste vide.

Une liste qu'un bloc encadre est **facultative** : vide, elle retire son bloc. Toute autre liste
vide refuse la génération (`ElementManquantError`, GEN-04), comme une valeur d'élément requise
absente.

**Ligne conditionnelle** (GEN-14). Gardée : sa marque `{{#if …}}` est retirée du texte de sa
première cellule. Retirée : `deleteTableRow`. Les lignes d'un tableau se traitent de la dernière
à la première : une ligne retirée ne décale ni le début du tableau ni les lignes qui la
précèdent. Un tableau à lignes répétées n'en porte pas (constat du template).

**Paragraphe à blocs** (GEN-14, §15.34). Ses blocs `{{#if …}}…{{/if}}` partent entiers ou
perdent leurs marques, de la fin du paragraphe vers son début (`texte_conditionnel`) ; un
paragraphe qu'ils vident part entier, comme un paragraphe de balise — son texte seul s'il est
protégé.

**Blocs de la ligne modèle** (GEN-14, §15.28). Une cellule de la ligne modèle peut porter des
blocs `{{#if …}}…{{/if}}`, décidés pour chaque élément : le texte de chaque ligne est celui de
la cellule modèle, blocs retirés coupés et marques ôtées (`cellules_de_l_element`), avant ses
balises d'élément — celles d'un bloc retiré ne sont pas lues.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.integrations.docs_slides import DocsSlidesClient
from app.integrations.docs_slides_requetes import (
    Requete,
    epingler_entete_tableau_docs,
    inserer_ligne_tableau_docs,
    inserer_texte_docs,
    supprimer_intervalle_docs,
    supprimer_ligne_tableau_docs,
)
from app.integrations.drive import MIME_DOCUMENT
from app.services.rendus.commun import longueur_utf16
from app.services.rendus.conditions import DecisionBlocs, decider_analyse
from app.services.rendus.elements import FournisseurElements
from app.services.rendus.marqueurs import (
    AnalyseDocs,
    BlocDocs,
    ParagrapheABlocs,
    ParagrapheMarque,
    TableauRepete,
)
from app.services.rendus.tableau import planifier_tableau_docs
from app.services.rendus.texte_conditionnel import (
    BlocTexte,
    couper,
    intervalles_retires,
    texte_retenu,
)
from app.services.resolution_balises import MOTIF_BALISE, analyser_balise_element


@dataclass(frozen=True, slots=True)
class _Operation:
    """Requêtes qui ne touchent que `position` et ce qui la suit, dans un onglet."""

    onglet: str
    position: int
    requetes: tuple[Requete, ...]


def _onglet(nom: str) -> str | None:
    return nom or None


def _supprimer_marque(marque: ParagrapheMarque, onglet: str) -> Requete:
    """Le paragraphe d'une balise de bloc ; son texte seul s'il est protégé."""
    fin = marque.fin - 1 if marque.protege else marque.fin
    return supprimer_intervalle_docs(marque.debut, fin, onglet=_onglet(onglet))


def _supprimer_bloc(bloc: BlocDocs) -> Requete:
    """Tout le bloc, balises comprises ; le retour à la ligne final reste s'il est protégé."""
    fermeture = bloc.fermeture
    fin = fermeture.fin - 1 if fermeture.protege else fermeture.fin
    return supprimer_intervalle_docs(bloc.ouverture.debut, fin, onglet=_onglet(bloc.onglet))


def _requetes_paragraphe(
    conditionnel: ParagrapheABlocs, retires: frozenset[str]
) -> tuple[Requete, ...]:
    """Les blocs d'un paragraphe, de la fin vers le début ; le paragraphe entier s'ils le
    vident, comme un paragraphe de balise."""
    texte, marque = conditionnel.texte, conditionnel.paragraphe
    intervalles = intervalles_retires(texte, conditionnel.blocs, retires)
    if not couper(texte, intervalles).strip():
        return (_supprimer_marque(marque, conditionnel.onglet),)
    return tuple(
        supprimer_intervalle_docs(
            marque.debut + longueur_utf16(texte[:debut]),
            marque.debut + longueur_utf16(texte[:fin]),
            onglet=_onglet(conditionnel.onglet),
        )
        for debut, fin in reversed(intervalles)
    )


def texte_cellule(modele: str, liste: str, index: int, fournisseur: FournisseurElements) -> str:
    """Texte d'une cellule pour l'élément `index` : chaque balise d'élément de `liste` est
    remplacée par sa valeur ; toute autre balise reste, pour le remplacement qui suit."""

    def remplacer(trouve: re.Match[str]) -> str:
        analyse = analyser_balise_element(trouve.group(1))
        if analyse is None or analyse[0] != liste:
            return trouve.group(0)
        return fournisseur.texte(liste, index, analyse[1])

    return MOTIF_BALISE.sub(remplacer, modele)


def cellules_de_l_element(
    cellules: Sequence[str],
    blocs: Sequence[Sequence[BlocTexte]],
    retires: frozenset[str],
) -> list[str]:
    """Le texte des cellules d'une ligne modèle pour un élément, avant ses balises : les blocs
    retirés pour lui sont coupés (`retires`), les marques des autres ôtées. Ses balises d'élément
    ne sont lues qu'ensuite — celles d'un bloc retiré ne sont pas demandées (GEN-04, GEN-14)."""
    if not blocs:
        return list(cellules)
    return [
        texte_retenu(texte, blocs_cellule, retires)
        for texte, blocs_cellule in zip(cellules, blocs, strict=True)
    ]


def _requetes_tableau(
    tableau: TableauRepete,
    nombre: int,
    fournisseur: FournisseurElements,
    decision: DecisionBlocs,
) -> tuple[Requete, ...]:
    """Lignes insérées sous la ligne modèle, remplies, ligne modèle supprimée, en-tête épinglé."""
    onglet = _onglet(tableau.onglet)
    plan = planifier_tableau_docs(nombre)
    colonnes = len(tableau.cellules)
    pas = 1 + 2 * colonnes
    requetes: list[Requete] = [
        inserer_ligne_tableau_docs(tableau.debut, tableau.ligne_modele, onglet=onglet)
        for _ in range(plan.nombre_lignes)
    ]
    for index in reversed(range(plan.nombre_lignes)):
        debut_ligne = tableau.fin_ligne_modele + index * pas
        cellules = cellules_de_l_element(
            tableau.cellules, tableau.blocs, decision.retires(tableau.liste, index)
        )
        for colonne in reversed(range(colonnes)):
            texte = texte_cellule(cellules[colonne], tableau.liste, index, fournisseur)
            if texte:
                requetes.append(
                    inserer_texte_docs(texte, debut_ligne + 2 + 2 * colonne, onglet=onglet)
                )
    requetes.append(
        supprimer_ligne_tableau_docs(tableau.debut, tableau.ligne_modele, onglet=onglet)
    )
    # Les lignes qui précèdent la ligne modèle forment l'en-tête.
    if plan.entete_repete and tableau.ligne_modele:
        requetes.append(
            epingler_entete_tableau_docs(tableau.debut, tableau.ligne_modele, onglet=onglet)
        )
    return tuple(requetes)


def _dans(bloc: BlocDocs, onglet: str, position: int) -> bool:
    return bloc.onglet == onglet and bloc.ouverture.debut <= position < bloc.fermeture.fin


@dataclass(frozen=True, slots=True)
class CompositionDocs:
    """Les requêtes du lot, et ce que la génération en retient — comme `CompositionSlides`."""

    requetes: tuple[Requete, ...] = ()
    #: Un bloc a été retiré : des balises ordinaires sont parties avec, et le texte de la copie
    #: composée est à relire. Un bloc gardé ne perd que ses balises de bloc.
    retraits: bool = False


def requetes_docs(
    analyse: AnalyseDocs,
    fournisseur: FournisseurElements,
    donnees: Mapping[str, str | None],
) -> CompositionDocs:
    """Requêtes qui composent un Google Docs, de la fin du document vers son début.

    Fournisseur `tolerant` (génération forcée, `resolution_balises.ElementsTolerants`) : une
    condition qui ne se décide pas garde son bloc, et le tableau d'une liste vide ou illisible
    garde sa ligne modèle telle quelle, balises d'élément en clair.

    `donnees` : valeurs imprimées des balises ordinaires (la résolution), que les conditions
    `is` interrogent. Lève `ElementManquantError` (liste obligatoire vide, élément sans
    valeur requise) et `DonneeConditionManquanteError` (condition sur une donnée absente) :
    deux refus de GEN-04, que l'appelant traduit.

    `ValueError` sur une analyse qui porte des constats : un template mal formé est refusé
    avant la copie, il n'arrive jamais ici.

    Pure, sans appel : l'aperçu la rejoue à blanc sur le template, pour annoncer avant la copie
    ce que la composition refuserait (`generation.preparation`).
    """
    nombres, decision = decider_analyse(
        analyse, fournisseur, donnees, tolerer_indecidables=fournisseur.tolerant
    )
    supprimes = [bloc for bloc in analyse.blocs if bloc.nom in decision.supprimes]

    def retire(onglet: str, position: int, *, sauf: BlocDocs | None = None) -> bool:
        return any(_dans(bloc, onglet, position) for bloc in supprimes if bloc is not sauf)

    operations: list[_Operation] = []
    for bloc in analyse.blocs:
        if retire(bloc.onglet, bloc.ouverture.debut, sauf=bloc):
            continue
        if bloc in supprimes:
            operations.append(
                _Operation(bloc.onglet, bloc.ouverture.debut, (_supprimer_bloc(bloc),))
            )
            continue
        for marque in (bloc.ouverture, bloc.fermeture):
            operations.append(
                _Operation(bloc.onglet, marque.debut, (_supprimer_marque(marque, bloc.onglet),))
            )
    lignes_retirees = False
    for ligne in analyse.lignes:
        if retire(ligne.onglet, ligne.debut):
            continue
        onglet = _onglet(ligne.onglet)
        if ligne.nom in decision.supprimes:
            lignes_retirees = True
            requete = supprimer_ligne_tableau_docs(ligne.tableau, ligne.ligne, onglet=onglet)
        else:
            requete = supprimer_intervalle_docs(ligne.debut, ligne.fin, onglet=onglet)
        # À la position de sa marque : les lignes d'un tableau partent de la dernière à la
        # première, et une ligne retirée ne décale ni le tableau ni les lignes qui la précèdent.
        operations.append(_Operation(ligne.onglet, ligne.debut, (requete,)))
    blocs_retires = False
    # Un paragraphe du corps n'est dans aucun modèle : ses blocs se décident pour tout le
    # document.
    supprimes_noms = frozenset(decision.supprimes)
    for conditionnel in analyse.paragraphes:
        debut = conditionnel.paragraphe.debut
        if retire(conditionnel.onglet, debut):
            continue
        requetes = _requetes_paragraphe(conditionnel, supprimes_noms)
        operations.append(_Operation(conditionnel.onglet, debut, requetes))
        blocs_retires = blocs_retires or any(b.nom in supprimes_noms for b in conditionnel.blocs)
    for tableau in analyse.tableaux:
        if retire(tableau.onglet, tableau.debut):
            continue
        nombre = nombres[tableau.liste]
        if nombre == 0:
            fournisseur.liste_vide(tableau.liste)
            continue
        operations.append(
            _Operation(
                tableau.onglet,
                tableau.debut,
                _requetes_tableau(tableau, nombre, fournisseur, decision),
            )
        )
        noms = {bloc.nom for cellule in tableau.blocs for bloc in cellule}
        blocs_retires = blocs_retires or any(
            noms & decision.retires(tableau.liste, index) for index in range(nombre)
        )
    operations.sort(key=lambda operation: (operation.onglet, -operation.position))
    return CompositionDocs(
        requetes=tuple(requete for operation in operations for requete in operation.requetes),
        retraits=bool(supprimes) or lignes_retirees or blocs_retires,
    )


async def composer_docs(
    client: DocsSlidesClient,
    *,
    file_id: str,
    analyse: AnalyseDocs,
    fournisseur: FournisseurElements,
    donnees: Mapping[str, str | None],
) -> CompositionDocs:
    """Compose la copie d'un Google Docs en **un** `batchUpdate`.

    Toutes les valeurs sont lues **avant** l'envoi (`requetes_docs`) : un élément manquant
    refuse sans qu'aucune requête ne parte. Un lot refusé par Google ne laisse rien
    (atomicité) ; l'appelant met de toute façon la copie à la corbeille (NFR-06).
    """
    composition = requetes_docs(analyse, fournisseur, donnees)
    await client.appliquer(file_id=file_id, mime_type=MIME_DOCUMENT, requetes=composition.requetes)
    return composition
