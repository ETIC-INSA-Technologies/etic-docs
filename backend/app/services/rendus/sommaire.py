"""Sommaire et pagination, calculés après la composition (GEN-15).

Branché par l'exécuteur Slides (`executeur_slides`), en dernier.

Les rendus ajoutent et retirent des pages (diapositives de suite, cartes paginées, blocs
supprimés) : les numéros qui en dépendent ne se connaissent qu'une fois la composition faite.
L'appelant décrit les pages **dans leur ordre final** ; ce module en tire le numéro de la
première page de chaque section que le template marque, le total des pages et le nombre de
pages d'annexe.

Une page dupliquée d'une page marquée garde la marque de son modèle : une section commence donc
à la **première** page qui la porte, et les annexes vont de la première page marquée « annexe »
jusqu'à la fin du document, marquées ou non — une diapositive de suite au sein des annexes en
fait partie.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class PageComposee:
    #: Section que la page ouvre, telle que le template la nomme ; `None` hors début de section.
    section: str | None = None
    #: La page est marquée annexe : elle et toutes les suivantes sont des annexes.
    annexe: bool = False


@dataclass(frozen=True)
class Sommaire:
    #: Numéro de la première page de chaque section, dans l'ordre où elles apparaissent.
    sections: tuple[tuple[str, int], ...]
    total_pages: int
    pages_annexe: int

    def numero(self, section: str) -> int | None:
        return dict(self.sections).get(section)


def calculer_sommaire(pages: Sequence[PageComposee], *, numero_premiere_page: int = 1) -> Sommaire:
    """Sommaire d'un document composé (GEN-15).

    `numero_premiere_page` est le numéro imprimé sur la première page (0 si la couverture ne
    compte pas) ; le total, lui, compte toutes les pages.
    """
    sections: dict[str, int] = {}
    debut_annexes: int | None = None
    for rang, page in enumerate(pages):
        if page.section is not None and page.section not in sections:
            sections[page.section] = numero_premiere_page + rang
        if page.annexe and debut_annexes is None:
            debut_annexes = rang
    return Sommaire(
        sections=tuple(sections.items()),
        total_pages=len(pages),
        pages_annexe=0 if debut_annexes is None else len(pages) - debut_annexes,
    )
