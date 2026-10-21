"""Tableau à lignes répétées : répartition sur diapositives et hauteur étirée (GEN-10)."""

from __future__ import annotations

import pytest

from app.integrations.docs_slides_structure import EMU_PAR_PT
from app.services.rendus.commun import (
    GeometrieImpossibleError,
    en_emu,
    en_points,
    repartir_equilibre,
)
from app.services.rendus.tableau import (
    ETIREMENT_MAXIMAL,
    ZoneTableau,
    planifier_tableau_docs,
    planifier_tableau_slides,
)

#: Zone du budget : 300 pt, en-tête de 30 pt, lignes de 20 pt, une ligne de total de 20 pt.
#: Capacité : 13 lignes sans le total, 12 avec.
BUDGET = ZoneTableau(
    hauteur_zone=300, hauteur_entete=30, hauteur_ligne_modele=20, hauteurs_lignes_fixes=(20,)
)


def _sans_debordement(zone: ZoneTableau, plan) -> None:
    for diapositive in plan.diapositives:
        assert diapositive.hauteur_occupee <= zone.hauteur_zone + 1e-6
        assert diapositive.hauteur_ligne >= zone.hauteur_ligne_modele
        assert diapositive.hauteur_ligne <= ETIREMENT_MAXIMAL * zone.hauteur_ligne_modele


def test_gen10_capacites_de_la_zone() -> None:
    plan = planifier_tableau_slides(BUDGET, 1)
    assert (plan.capacite, plan.capacite_derniere) == (13, 12)


def test_gen10_budget_a_deux_phases_etire_ses_lignes_dans_la_limite() -> None:
    plan = planifier_tableau_slides(BUDGET, 2)
    assert len(plan.diapositives) == 1
    (seule,) = plan.diapositives
    assert seule.avec_lignes_fixes
    assert not seule.suite
    assert seule.hauteur_ligne == pytest.approx(ETIREMENT_MAXIMAL * 20)
    _sans_debordement(BUDGET, plan)


def test_gen10_budget_a_six_phases_remplit_sa_zone() -> None:
    plan = planifier_tableau_slides(BUDGET, 6)
    (seule,) = plan.diapositives
    # 250 pt pour six lignes en voudraient 41,7 chacune : la limite de 40 s'applique.
    assert seule.hauteur_ligne == pytest.approx(40)
    _sans_debordement(BUDGET, plan)

    plan = planifier_tableau_slides(BUDGET, 7)
    (seule,) = plan.diapositives
    assert seule.hauteur_ligne == pytest.approx(250 / 7)
    assert seule.hauteur_occupee == pytest.approx(300)


def test_gen10_budget_a_quinze_phases_a_une_diapositive_de_suite_et_le_total_a_la_fin() -> None:
    plan = planifier_tableau_slides(BUDGET, 15)
    premiere, suite = plan.diapositives
    assert (premiere.nombre_elements, suite.nombre_elements) == (8, 7)
    assert list(premiere.elements) == list(range(8))
    assert list(suite.elements) == list(range(8, 15))
    assert not premiere.avec_lignes_fixes
    assert suite.avec_lignes_fixes
    assert suite.suite
    assert not premiere.suite
    for diapositive in plan.diapositives:
        assert diapositive.hauteur_occupee == pytest.approx(300)
    _sans_debordement(BUDGET, plan)


def test_gen10_exactement_la_capacite_tient_sur_une_diapositive() -> None:
    plan = planifier_tableau_slides(BUDGET, 12)
    (seule,) = plan.diapositives
    assert seule.nombre_elements == 12
    assert seule.hauteur_occupee == pytest.approx(300)
    _sans_debordement(BUDGET, plan)


def test_gen10_un_de_plus_que_la_capacite_passe_sur_deux_diapositives() -> None:
    plan = planifier_tableau_slides(BUDGET, 13)
    assert [d.nombre_elements for d in plan.diapositives] == [7, 6]
    _sans_debordement(BUDGET, plan)


def test_gen10_lignes_fixes_hautes_reduisent_la_derniere_diapositive() -> None:
    # Dix lignes fixes : la dernière ne tient que 3 éléments, la première 13.
    zone = ZoneTableau(300, 30, 20, (20,) * 10)
    plan = planifier_tableau_slides(zone, 12)
    assert (plan.capacite, plan.capacite_derniere) == (13, 3)
    assert [d.nombre_elements for d in plan.diapositives] == [9, 3]
    _sans_debordement(zone, plan)


def test_gen10_longue_liste_sur_trois_diapositives() -> None:
    plan = planifier_tableau_slides(BUDGET, 30)
    assert [d.nombre_elements for d in plan.diapositives] == [10, 10, 10]
    assert [d.avec_lignes_fixes for d in plan.diapositives] == [False, False, True]


def test_gen10_un_seul_element() -> None:
    plan = planifier_tableau_slides(BUDGET, 1)
    (seule,) = plan.diapositives
    assert seule.nombre_elements == 1
    assert seule.hauteur_ligne == pytest.approx(40)


def test_gen10_liste_vide_garde_en_tete_et_lignes_fixes() -> None:
    plan = planifier_tableau_slides(BUDGET, 0)
    (seule,) = plan.diapositives
    assert seule.nombre_elements == 0
    assert seule.avec_lignes_fixes
    assert seule.hauteur_occupee == pytest.approx(50)


def test_gen10_sans_ligne_fixe_les_deux_capacites_sont_egales() -> None:
    plan = planifier_tableau_slides(ZoneTableau(300, 30, 20), 14)
    assert (plan.capacite, plan.capacite_derniere) == (13, 13)
    assert [d.nombre_elements for d in plan.diapositives] == [7, 7]


def test_gen10_zone_trop_petite_pour_une_ligne_et_le_total() -> None:
    with pytest.raises(GeometrieImpossibleError, match="ne contient pas"):
        planifier_tableau_slides(ZoneTableau(60, 30, 20, (20,)), 1)


def test_gen10_ligne_modele_sans_hauteur() -> None:
    with pytest.raises(GeometrieImpossibleError, match="pas de hauteur"):
        ZoneTableau(300, 30, 0)


def test_gen10_docs_n_a_rien_a_paginer() -> None:
    plan = planifier_tableau_docs(40)
    assert plan.nombre_lignes == 40
    assert plan.entete_repete


def test_conversions_points_emu() -> None:
    assert EMU_PAR_PT == 12_700
    assert en_emu(1) == 12_700
    assert en_emu(72) == 914_400
    assert en_points(914_400) == pytest.approx(72)


@pytest.mark.parametrize(
    ("nombre", "parts", "attendu"),
    [(14, 2, (7, 7)), (15, 2, (8, 7)), (0, 1, (0,)), (3, 3, (1, 1, 1))],
)
def test_repartition_equilibree(nombre: int, parts: int, attendu: tuple[int, ...]) -> None:
    assert repartir_equilibre(nombre, parts) == attendu
