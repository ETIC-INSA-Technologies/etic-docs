"""Tableau à lignes répétées : répartition sur diapositives et hauteur étirée (GEN-10)."""

from __future__ import annotations

import pytest

from app.services.rendus.commun import (
    GeometrieImpossibleError,
    repartir_equilibre,
)
from app.services.rendus.diapositive import INTERLIGNE
from app.services.rendus.tableau import (
    ETIREMENT_MAXIMAL,
    MARGE_VERTICALE_CELLULE_PT,
    ZoneTableau,
    hauteur_texte_cellule,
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
        assert all(h >= zone.hauteur_ligne_modele - 1e-6 for h in diapositive.hauteurs_lignes)
        assert all(
            h <= ETIREMENT_MAXIMAL * zone.hauteur_ligne_modele + 1e-6
            for h in diapositive.hauteurs_lignes
        )


def test_gen10_capacites_de_la_zone() -> None:
    plan = planifier_tableau_slides(BUDGET, 1)
    assert (plan.capacite, plan.capacite_derniere) == (13, 12)


def test_gen10_budget_a_deux_phases_etire_ses_lignes_dans_la_limite() -> None:
    plan = planifier_tableau_slides(BUDGET, 2)
    assert len(plan.diapositives) == 1
    (seule,) = plan.diapositives
    assert seule.avec_lignes_fixes
    assert not seule.suite
    assert seule.hauteurs_lignes == pytest.approx((ETIREMENT_MAXIMAL * 20,) * 2)
    _sans_debordement(BUDGET, plan)


def test_gen10_budget_a_six_phases_remplit_sa_zone() -> None:
    plan = planifier_tableau_slides(BUDGET, 6)
    (seule,) = plan.diapositives
    # 250 pt pour six lignes en voudraient 41,7 chacune : la limite de 40 s'applique.
    assert seule.hauteurs_lignes == pytest.approx((40,) * 6)
    _sans_debordement(BUDGET, plan)

    plan = planifier_tableau_slides(BUDGET, 7)
    (seule,) = plan.diapositives
    assert seule.hauteurs_lignes == pytest.approx((250 / 7,) * 7)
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
    assert seule.hauteurs_lignes == pytest.approx((40,))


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


@pytest.mark.parametrize(
    ("nombre", "parts", "attendu"),
    [(14, 2, (7, 7)), (15, 2, (8, 7)), (0, 1, (0,)), (3, 3, (1, 1, 1))],
)
def test_repartition_equilibree(nombre: int, parts: int, attendu: tuple[int, ...]) -> None:
    assert repartir_equilibre(nombre, parts) == attendu


# --- Tassement et hauteur réelle des lignes ------------------------------------------------

#: Une ligne de texte à 10 pt : 12 pt d'interligne et 2 × 2,4 pt de marges de cellule.
UNE_LIGNE_10 = 10 * INTERLIGNE + 2 * MARGE_VERTICALE_CELLULE_PT


def test_hauteur_texte_cellule_compte_les_lignes_et_les_marges() -> None:
    assert hauteur_texte_cellule("Phase 1", 200, 10) == pytest.approx(UNE_LIGNE_10)
    assert hauteur_texte_cellule("", 200, 10) == pytest.approx(UNE_LIGNE_10)
    # 200 pt moins 14,4 de marges, à 5 pt par caractère : 37 caractères par ligne.
    long = " ".join(["mot"] * 30)  # 119 caractères → 4 lignes
    assert hauteur_texte_cellule(long, 200, 10) == pytest.approx(
        4 * 10 * INTERLIGNE + 2 * MARGE_VERTICALE_CELLULE_PT
    )


def _budget_ce() -> ZoneTableau:
    """Le budget d'une CE : zone de 225 pt, en-tête, ligne modèle et quatre lignes fixes de
    26,25 pt, texte à 10 pt sur une ligne. Au modèle, trois phases seulement tiennent."""
    return ZoneTableau(
        hauteur_zone=225,
        hauteur_entete=26.25,
        hauteur_ligne_modele=26.25,
        hauteurs_lignes_fixes=(26.25,) * 4,
        minimums_lignes_fixes=(UNE_LIGNE_10,) * 4,
    )


def test_gen10_six_phases_et_quatre_lignes_fixes_se_tassent_sur_une_diapositive() -> None:
    zone = _budget_ce()
    au_modele = planifier_tableau_slides(ZoneTableau(225, 26.25, 26.25, (26.25,) * 4), 6)
    assert [d.nombre_elements for d in au_modele.diapositives] == [3, 3]

    plan = planifier_tableau_slides(zone, 6, (UNE_LIGNE_10,) * 6)

    (seule,) = plan.diapositives
    assert seule.nombre_elements == 6
    assert seule.tassee
    assert not seule.deborde
    assert seule.hauteur_occupee == pytest.approx(225)
    # Lignes d'éléments et lignes fixes réduites d'un même facteur, au-dessus de leur minimum.
    hauteurs = (*seule.hauteurs_lignes, *seule.hauteurs_lignes_fixes)
    assert len({round(h, 6) for h in hauteurs}) == 1
    assert UNE_LIGNE_10 <= hauteurs[0] < 26.25


def test_gen10_sans_minimum_les_lignes_ne_se_tassent_pas() -> None:
    plan = planifier_tableau_slides(ZoneTableau(225, 26.25, 26.25, (26.25,) * 4), 3)
    (seule,) = plan.diapositives
    assert not seule.tassee
    assert seule.hauteurs_lignes_fixes == (26.25,) * 4


def test_gen10_des_lignes_a_texte_long_paginent_sans_deborder() -> None:
    """Éléments à fournir : une phrase longue par ligne, sur trois lignes de texte. Le plan
    compte leur vraie hauteur : aucune diapositive ne dépasse la zone, la répartition reste
    équilibrée."""
    zone = ZoneTableau(hauteur_zone=225, hauteur_entete=26.25, hauteur_ligne_modele=26.25)
    trois_lignes = 3 * 10 * INTERLIGNE + 2 * MARGE_VERTICALE_CELLULE_PT  # 43,2 pt
    plan = planifier_tableau_slides(zone, 6, (trois_lignes,) * 6)

    assert [d.nombre_elements for d in plan.diapositives] == [3, 3]
    for diapositive in plan.diapositives:
        assert diapositive.hauteur_occupee <= 225 + 1e-6
        assert all(h >= trois_lignes - 1e-6 for h in diapositive.hauteurs_lignes)
        assert not diapositive.deborde


def test_gen10_hauteurs_inegales_reparties_sans_depasser_la_zone() -> None:
    zone = ZoneTableau(hauteur_zone=200, hauteur_entete=20, hauteur_ligne_modele=20)
    minimums = (20, 20, 100, 20, 20, 60, 20)
    plan = planifier_tableau_slides(zone, len(minimums), minimums)

    assert sum(d.nombre_elements for d in plan.diapositives) == len(minimums)
    for diapositive in plan.diapositives:
        assert diapositive.hauteur_occupee <= 200 + 1e-6
        attendus = minimums[diapositive.premier_element :][: diapositive.nombre_elements]
        assert all(
            h >= m - 1e-6 for h, m in zip(diapositive.hauteurs_lignes, attendus, strict=True)
        )


def test_gen10_une_ligne_plus_haute_que_la_zone_est_seule_et_signalee() -> None:
    zone = ZoneTableau(hauteur_zone=100, hauteur_entete=20, hauteur_ligne_modele=20)
    plan = planifier_tableau_slides(zone, 3, (20, 150, 20))

    assert [d.nombre_elements for d in plan.diapositives] == [1, 1, 1]
    assert [d.deborde for d in plan.diapositives] == [False, True, False]
