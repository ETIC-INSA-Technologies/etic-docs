"""Faux `FournisseurElements` (`services/rendus/elements.py`) pour les rendus — GEN-09, GEN-04.

La résolution structurée des balises d'élément vit dans `services/resolution_balises.py` ; les
tests des rendus et de la génération composée n'en dépendent pas : ils donnent les éléments
eux-mêmes, champ par champ. Une valeur absente ou vide est une donnée manquante, comme en vrai.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from app.core.constants import ORIGINE_DONNEE_PHASAGE
from app.services.rendus.elements import ElementManquantError
from app.services.resolution_balises import DonneeManquante


class FauxElements:
    """Listes données par le test : `{"livrables": [{"nom": "Rapport", …}, …]}`.

    Une liste absente du dictionnaire est **illisible** (`ElementManquantError`), une liste
    vide compte `0`. `appels` journalise chaque `texte()` demandé.
    """

    def __init__(self, listes: Mapping[str, Sequence[Mapping[str, str]]]) -> None:
        self.listes = {nom: list(elements) for nom, elements in listes.items()}
        self.appels: list[tuple[str, int, str]] = []

    def nombre(self, liste: str) -> int:
        if liste not in self.listes:
            raise ElementManquantError(_manquante(liste, f"La liste « {liste} » est illisible."))
        return len(self.listes[liste])

    def texte(self, liste: str, index: int, champ: str) -> str:
        self.appels.append((liste, index, champ))
        elements = self.listes[liste]
        if not 0 <= index < len(elements):
            raise IndexError(index)
        valeur = elements[index].get(champ)
        if not valeur:
            raise ElementManquantError(
                _manquante(
                    f"{liste}[{index + 1}].{champ}",
                    f"Renseignez « {champ} » de l'élément {index + 1} des {liste}.",
                )
            )
        return valeur

    def nombre_champ(self, liste: str, index: int, champ: str) -> int:
        """Un champ liste s'écrit une ligne par élément (`"livrables": "A\\nB"`, comme la
        résolution l'imprime) : absent ou vide, il compte 0."""
        self.appels.append((liste, index, f"#{champ}"))
        elements = self.listes[liste]
        if not 0 <= index < len(elements):
            raise IndexError(index)
        valeur = elements[index].get(champ) or ""
        return len([ligne for ligne in valeur.split("\n") if ligne.strip()])

    def liste_vide(self, liste: str) -> None:
        raise ElementManquantError(_manquante(liste, f"Ajoutez au moins un élément aux {liste}."))

    @property
    def tolerant(self) -> bool:
        return False

    def optionnel(self, liste: str, index: int) -> bool:
        """`"optionnelle": "oui"` dans l'élément : une phase optionnelle (GEN-16)."""
        return self.listes[liste][index].get("optionnelle") == "oui"


def _manquante(cle: str, message: str) -> DonneeManquante:
    return DonneeManquante(
        cle=cle, source=cle, libelle=cle, origine=ORIGINE_DONNEE_PHASAGE, message=message
    )
