"""Les réglages que la génération passe aux rendus et aux balises, lus au registre des paramètres
(`parametres.defauts()`) : les rendus n'ont pas de défaut, et un test qui n'en règle aucun reçoit
celui que la production appliquerait sans enregistrement."""

from __future__ import annotations

from typing import Any

from app.services import parametres
from app.services.rendus.executeur_slides import ParametresEcheancier
from app.services.resolution_balises import ContexteGeneration


def recettes() -> dict[str, int]:
    """Les durées de recette par défaut, sous les noms des arguments de l'échéancier
    (`planifier_echeancier`, `duree_etude`)."""
    defauts = parametres.defauts()
    return {
        "duree_recette_intermediaire": int(
            defauts[parametres.CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES]
        ),
        "duree_recette_finale": int(defauts[parametres.CLE_DUREE_RECETTE_FINALE_SEMAINES]),
    }


def parametres_echeancier(**surcharges: Any) -> ParametresEcheancier:
    """`ParametresEcheancier` aux durées de recette par défaut, sauf `surcharges`."""
    return ParametresEcheancier(**{**recettes(), **surcharges})


def contexte_generation(**surcharges: Any) -> ContexteGeneration:
    """`ContexteGeneration` aux paramètres par défaut, sauf `surcharges`."""
    defauts = parametres.defauts()
    cles = (
        parametres.CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES,
        parametres.CLE_DUREE_RECETTE_FINALE_SEMAINES,
        parametres.CLE_DELAI_VALIDITE_PROPOSITION_JOURS,
    )
    return ContexteGeneration(**{**{cle: int(defauts[cle]) for cle in cles}, **surcharges})
