"""Grille de cartes paginée : variante retenue, cartes supprimées, pagination (GEN-11)."""

from __future__ import annotations

import pytest

from app.services.rendus.commun import GeometrieImpossibleError
from app.services.rendus.grille import Variante, planifier_grille

UNE_LIGNE = Variante("une_ligne", 4)
DEUX_LIGNES = Variante("deux_lignes", 10)
VARIANTES = (DEUX_LIGNES, UNE_LIGNE)


def test_gen11_trois_phases_prennent_la_variante_a_quatre() -> None:
    plan = planifier_grille(VARIANTES, [False] * 3)
    (diapositive,) = plan.diapositives
    assert diapositive.variante == "une_ligne"
    assert [c.element for c in diapositive.cartes] == [0, 1, 2]
    assert diapositive.cartes_supprimees == (3,)
    assert plan.variantes_supprimees == ("deux_lignes",)


def test_gen11_sept_phases_prennent_la_variante_a_dix() -> None:
    plan = planifier_grille(VARIANTES, [False] * 7)
    (diapositive,) = plan.diapositives
    assert diapositive.variante == "deux_lignes"
    assert diapositive.cartes_supprimees == (7, 8, 9)
    assert plan.variantes_supprimees == ("une_ligne",)


def test_gen11_quatorze_phases_font_deux_diapositives_de_sept() -> None:
    plan = planifier_grille(VARIANTES, [False] * 14)
    assert [len(d.cartes) for d in plan.diapositives] == [7, 7]
    assert [d.variante for d in plan.diapositives] == ["deux_lignes", "deux_lignes"]
    assert [c.element for c in plan.diapositives[1].cartes] == list(range(7, 14))
    assert plan.diapositives[1].cartes_supprimees == (7, 8, 9)


def test_gen11_exactement_la_capacite_ne_supprime_aucune_carte() -> None:
    plan = planifier_grille(VARIANTES, [False] * 4)
    (diapositive,) = plan.diapositives
    assert diapositive.variante == "une_ligne"
    assert diapositive.cartes_supprimees == ()


def test_gen11_exactement_la_plus_grande_capacite_tient_sur_une_diapositive() -> None:
    plan = planifier_grille(VARIANTES, [False] * 10)
    assert len(plan.diapositives) == 1


def test_gen11_une_seule_phase() -> None:
    plan = planifier_grille(VARIANTES, [False])
    (diapositive,) = plan.diapositives
    assert diapositive.variante == "une_ligne"
    assert diapositive.cartes_supprimees == (1, 2, 3)


def test_gen11_liste_vide_supprime_toutes_les_variantes() -> None:
    plan = planifier_grille(VARIANTES, [])
    assert plan.diapositives == ()
    assert set(plan.variantes_supprimees) == {"une_ligne", "deux_lignes"}


def test_gen11_les_diapositives_paginees_gardent_la_meme_variante() -> None:
    plan = planifier_grille((Variante("cinq", 5), Variante("six", 6)), [False] * 11)
    assert [len(d.cartes) for d in plan.diapositives] == [6, 5]
    assert [d.variante for d in plan.diapositives] == ["six", "six"]
    assert plan.diapositives[1].cartes_supprimees == (5,)


def test_gen11_la_carte_d_une_phase_optionnelle_prend_le_style_option() -> None:
    plan = planifier_grille(VARIANTES, [False, True, False])
    assert [c.option for c in plan.diapositives[0].cartes] == [False, True, False]


@pytest.mark.parametrize(
    ("variantes", "message"),
    [
        ((), "aucune variante"),
        ((Variante("a", 0),), "aucune carte"),
        ((Variante("a", 4), Variante("a", 10)), "même nom"),
        ((Variante("a", 4), Variante("b", 4)), "même capacité"),
    ],
)
def test_gen11_variantes_invalides(variantes: tuple[Variante, ...], message: str) -> None:
    with pytest.raises(GeometrieImpossibleError, match=message):
        planifier_grille(variantes, [False])
