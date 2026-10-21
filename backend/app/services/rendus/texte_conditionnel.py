"""Blocs conditionnels du texte d'un modèle : `{{#if …}}…{{/if}}` dans une phrase (GEN-14).

Lu par l'analyse des marqueurs (`marqueurs`), appliqué par les exécuteurs Docs et Slides.

Dans le texte d'un **modèle** — une cellule de la ligne modèle d'un tableau (Docs, Slides), une
forme d'une diapositive répétée (Slides) —, un bloc conditionnel entoure une partie du texte :
quelques mots, une phrase, plusieurs paragraphes. Sa condition est celle du catalogue
(`conditions`) ; quand elle interroge l'élément du modèle (`phase.livrables count 1`), elle est
décidée **pour chaque élément**, et chaque ligne ou copie a son texte.

Gardé, le bloc perd ses deux marques ; retiré, il part entier, de `{{#if` à `/if}}`. Une ligne
qui ne portait que des marques ou des blocs retirés disparaît avec un retour à la ligne : le sien,
ou celui qui la précède quand elle est la dernière. Le dernier retour à la ligne d'un texte ne
part jamais — Slides ne le supprime pas.

Positions en **caractères** du texte lu (indices Python) ; `indice_api` les traduit en indices
de l'API Slides, que `deleteText` attend.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from app.integrations.docs_slides_structure import TexteSlides
from app.services.rendus.commun import longueur_utf16
from app.services.rendus.conditions import Condition


@dataclass(frozen=True, slots=True)
class BlocTexte:
    """Un bloc `{{#if …}}…{{/if}}` du texte d'un modèle."""

    nom: str
    condition: Condition
    #: Liste dont la condition interroge l'élément courant (`phases` pour `phase.livrables`) ;
    #: `None` pour une condition sur toute l'étude, la même pour chaque élément.
    element: str | None
    #: `[debut, fin[` de `{{#if …}}`, puis de `{{/if}}`, en caractères du texte.
    ouverture: tuple[int, int]
    fermeture: tuple[int, int]
    #: Blocs du même texte qui le contiennent : retiré avec l'un d'eux.
    parents: frozenset[str] = frozenset()


def intervalles_retires(
    texte: str, blocs: Sequence[BlocTexte], retires: Collection[str]
) -> tuple[tuple[int, int], ...]:
    """Ce qui part du texte, `[debut, fin[` en caractères, dans l'ordre et disjoints : les
    blocs retirés (`retires` : leurs noms), les marques des blocs gardés, et les lignes que cela
    vide."""
    retires = frozenset(retires)
    masque = [False] * len(texte)

    def couvrir(debut: int, fin: int) -> None:
        masque[debut:fin] = [True] * (fin - debut)

    for bloc in blocs:
        if bloc.parents & retires:
            continue
        if bloc.nom in retires:
            couvrir(bloc.ouverture[0], bloc.fermeture[1])
        else:
            couvrir(*bloc.ouverture)
            couvrir(*bloc.fermeture)
    if not any(masque):
        return ()
    _vider_les_lignes(texte, masque)
    intervalles: list[tuple[int, int]] = []
    debut: int | None = None
    for position, retire in enumerate([*masque, False]):
        if retire and debut is None:
            debut = position
        elif not retire and debut is not None:
            intervalles.append((debut, position))
            debut = None
    return tuple(intervalles)


def _vider_les_lignes(texte: str, masque: list[bool]) -> None:
    """Une ligne qui avait du texte, et dont il ne reste que des espaces, part entière avec un
    retour à la ligne : le sien, sauf le dernier du texte, sinon celui qui la précède."""
    final = len(texte) - 1 if texte.endswith("\n") else len(texte)
    debut = 0
    while debut <= len(texte):
        fin = texte.find("\n", debut)
        fin = len(texte) if fin < 0 else fin
        ligne = range(debut, fin)
        if (
            any(masque[i] for i in ligne)
            and texte[debut:fin].strip()
            and all(masque[i] or texte[i].isspace() for i in ligne)
        ):
            masque[debut:fin] = [True] * (fin - debut)
            if fin < final:
                masque[fin] = True
            else:
                precedent = debut - 1
                while precedent >= 0 and masque[precedent]:
                    precedent -= 1
                if precedent >= 0 and texte[precedent] == "\n":
                    masque[precedent] = True
        debut = fin + 1


def texte_retenu(texte: str, blocs: Sequence[BlocTexte], retires: Collection[str]) -> str:
    """Le texte d'un modèle pour un élément : blocs retirés coupés, marques des autres ôtées."""
    if not blocs:
        return texte
    return couper(texte, intervalles_retires(texte, blocs, retires))


def couper(texte: str, intervalles: Sequence[tuple[int, int]]) -> str:
    """Le texte sans ses intervalles retirés."""
    morceaux: list[str] = []
    position = 0
    for debut, fin in intervalles:
        morceaux.append(texte[position:debut])
        position = fin
    morceaux.append(texte[position:])
    return "".join(morceaux)


def couper_fragments(contenus: Sequence[str], intervalles: Sequence[tuple[int, int]]) -> list[str]:
    """Chaque fragment d'un texte sans ce qui en est retiré ; les intervalles sont des positions
    du texte entier, fragments mis bout à bout."""
    resultat: list[str] = []
    position = 0
    for contenu in contenus:
        fin_fragment = position + len(contenu)
        locaux = [
            (max(debut, position) - position, min(fin, fin_fragment) - position)
            for debut, fin in intervalles
            if debut < fin_fragment and fin > position
        ]
        resultat.append(couper(contenu, locaux))
        position = fin_fragment
    return resultat


def indice_api(texte: TexteSlides, unites: int, *, fin: bool) -> int:
    """Une position du texte lu, en unités UTF-16, en indice de l'API : celle de chaque fragment
    (`FragmentTexte.debut`), qui compte aussi ce que la lecture omet (un numéro de diapositive
    automatique). `fin` : la position termine un intervalle, elle reste dans son fragment."""
    lu, api = 0, texte.fragments[0].debut if texte.fragments else 0
    position = 0
    for fragment in texte.fragments:
        if position < unites or (position == unites and not fin):
            lu, api = position, fragment.debut
        position += longueur_utf16(fragment.contenu)
    return api + unites - lu


def intervalles_api(
    texte: TexteSlides, intervalles: Sequence[tuple[int, int]]
) -> tuple[tuple[int, int], ...]:
    """Les intervalles de `intervalles_retires`, en indices de l'API du texte."""
    contenu = texte.texte
    return tuple(
        (
            indice_api(texte, longueur_utf16(contenu[:debut]), fin=False),
            indice_api(texte, longueur_utf16(contenu[:fin]), fin=True),
        )
        for debut, fin in intervalles
    )
