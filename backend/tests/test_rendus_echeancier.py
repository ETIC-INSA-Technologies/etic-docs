"""Échéancier : recettes, jalons, échelle, colonnes, pagination (GEN-13, §15.18)."""

from __future__ import annotations

from datetime import date

import pytest

from app.services.rendus.commun import GeometrieImpossibleError
from app.services.rendus.echeancier import (
    COLONNES_MAXIMUM,
    COLONNES_MINIMUM,
    SEMAINES_PAR_MOIS,
    NatureEchelle,
    NatureJalon,
    NatureLigne,
    PhaseEcheancier,
    StyleBarre,
    ZoneEcheancier,
    duree_etude,
    phase_finale,
    planifier_echeancier,
)
from tests.reglages_generation import recettes

#: Durées de recette réglées par défaut (registre des paramètres), sauf où un test les règle.
RECETTES = recettes()

#: 640 pt de large, colonnes de 30 pt au moins : 21 colonnes par la largeur, 20 par la borne.
ZONE = ZoneEcheancier(largeur=640, largeur_minimale_colonne=30, capacite_lignes=10)


def _sans_debordement(plan, zone: ZoneEcheancier = ZONE) -> None:
    nombre = len(plan.colonnes)
    assert COLONNES_MINIMUM <= nombre <= COLONNES_MAXIMUM
    assert nombre * zone.largeur_minimale_colonne <= zone.largeur
    assert plan.colonnes[-1].fin >= plan.duree_affichee
    for ligne in plan.lignes:
        assert 0 <= ligne.colonne_debut <= ligne.colonne_fin < nombre
        if ligne.jalon is not None:
            assert ligne.jalon.colonne < nombre
            assert 0 < ligne.jalon.position <= 1


def test_gen13_etude_de_trois_semaines_a_l_echelle_de_la_semaine() -> None:
    phases = [PhaseEcheancier(1, 1, 1), PhaseEcheancier(2, 2, 3)]
    plan = planifier_echeancier(phases, [2], ZONE, **RECETTES)
    assert plan.echelle.nature is NatureEchelle.SEMAINE
    assert plan.duree_affichee == 5
    assert [c.libelle for c in plan.colonnes] == ["S1", "S2", "S3", "S4", "S5", "S6"]
    _sans_debordement(plan)


def test_gen13_etude_de_douze_semaines_a_l_echelle_de_la_semaine() -> None:
    phases = [PhaseEcheancier(1, 1, 4), PhaseEcheancier(2, 5, 8), PhaseEcheancier(3, 9, 12)]
    plan = planifier_echeancier(phases, [3], ZONE, **RECETTES)
    assert plan.echelle.nature is NatureEchelle.SEMAINE
    assert plan.duree_affichee == 12 + RECETTES["duree_recette_finale"]
    assert len(plan.colonnes) == 14
    _sans_debordement(plan)


def test_gen13_etude_de_vingt_cinq_semaines_par_groupes_de_semaines() -> None:
    phases = [PhaseEcheancier(1, 1, 10), PhaseEcheancier(2, 11, 25)]
    plan = planifier_echeancier(phases, [2], ZONE, **RECETTES)
    assert plan.echelle.nature in (NatureEchelle.GROUPE, NatureEchelle.MOIS)
    assert plan.echelle.semaines == 2
    assert plan.colonnes[0].libelle == "S1–S2"
    assert len(plan.colonnes) == 14
    _sans_debordement(plan)

    phase_1, phase_2, recette = plan.lignes
    assert (phase_1.colonne_debut, phase_1.colonne_fin) == (0, 4)
    assert (phase_2.colonne_debut, phase_2.colonne_fin) == (5, 12)
    assert (recette.colonne_debut, recette.colonne_fin) == (12, 13)
    assert phase_2.jalon is not None
    assert (phase_2.jalon.colonne, phase_2.jalon.position) == (12, pytest.approx(0.5))
    assert recette.jalon is not None
    assert (recette.jalon.colonne, recette.jalon.position) == (13, pytest.approx(0.5))


def test_gen13_groupes_de_quatre_puis_mois() -> None:
    plan = planifier_echeancier([PhaseEcheancier(1, 1, 80)], [], ZONE, **RECETTES)
    assert (plan.echelle.nature, plan.echelle.semaines) == (NatureEchelle.GROUPE, 4)
    assert len(plan.colonnes) == 20

    plan = planifier_echeancier([PhaseEcheancier(1, 1, 85)], [], ZONE, **RECETTES)
    assert plan.echelle.nature is NatureEchelle.MOIS
    assert plan.echelle.semaines == pytest.approx(SEMAINES_PAR_MOIS)
    assert plan.colonnes[0].libelle == "M1"
    assert plan.lignes[0].colonne_fin == 19
    _sans_debordement(plan)


def test_gen13_la_largeur_borne_le_nombre_de_colonnes() -> None:
    etroite = ZoneEcheancier(largeur=300, largeur_minimale_colonne=30, capacite_lignes=10)
    plan = planifier_echeancier([PhaseEcheancier(1, 1, 12)], [], etroite, **RECETTES)
    assert plan.echelle.semaines == 2
    assert len(plan.colonnes) == 6
    _sans_debordement(plan, etroite)


def test_gen13_chaque_recette_suit_sa_phase_avec_la_duree_parametree() -> None:
    """La recette du livrable final (phase 3, la dernière) dure `duree_recette_finale`, celle
    d'un livrable intermédiaire (phase 1) `duree_recette_intermediaire`."""
    phases = [PhaseEcheancier(1, 1, 2), PhaseEcheancier(2, 3, 5), PhaseEcheancier(3, 6, 8)]
    plan = planifier_echeancier(
        phases, [1, 3, 3], ZONE, duree_recette_intermediaire=2, duree_recette_finale=3
    )
    resume = [(lg.nature, lg.numero_phase, lg.semaine_debut, lg.semaine_fin) for lg in plan.lignes]
    assert resume == [
        (NatureLigne.PHASE, 1, 1, 2),
        (NatureLigne.RECETTE, 1, 3, 4),
        (NatureLigne.PHASE, 2, 3, 5),
        (NatureLigne.PHASE, 3, 6, 8),
        (NatureLigne.RECETTE, 3, 9, 11),
    ]
    assert plan.duree_etude == 11
    assert [lg.style for lg in plan.lignes] == [
        StyleBarre.PHASE,
        StyleBarre.RECETTE,
        StyleBarre.PHASE,
        StyleBarre.PHASE,
        StyleBarre.RECETTE,
    ]


def test_gen13_recettes_par_defaut_une_semaine_puis_deux_pour_le_livrable_final() -> None:
    phases = [
        PhaseEcheancier(1, 1, 2),
        PhaseEcheancier(2, 3, 4),
        PhaseEcheancier(3, 5, 6, optionnelle=True),
    ]
    plan = planifier_echeancier(phases, [1, 2, 3], ZONE, **RECETTES)
    recettes = [
        (lg.numero_phase, lg.semaine_debut, lg.semaine_fin)
        for lg in plan.lignes
        if lg.nature is NatureLigne.RECETTE
    ]
    # La phase 2 est la dernière non optionnelle : elle livre le livrable final.
    assert recettes == [(1, 3, 3), (2, 5, 6), (3, 7, 7)]
    assert phase_finale(phases) == 2
    assert phase_finale([PhaseEcheancier(1, 1, 2, optionnelle=True)]) is None


def test_gen13_jalons_envoye_et_valide() -> None:
    plan = planifier_echeancier([PhaseEcheancier(1, 2, 3)], [1], ZONE, **RECETTES)
    phase, recette = plan.lignes
    assert phase.jalon is not None
    assert recette.jalon is not None
    assert (phase.jalon.nature, phase.jalon.semaine) == (NatureJalon.ENVOYE, 3)
    assert (phase.jalon.colonne, phase.jalon.position) == (2, pytest.approx(1))
    assert (recette.jalon.nature, recette.jalon.semaine) == (NatureJalon.VALIDE, 5)
    assert recette.jalon.colonne == 4


def test_gen13_phase_sans_livrable_n_a_ni_recette_ni_jalon() -> None:
    plan = planifier_echeancier([PhaseEcheancier(1, 1, 4)], [], ZONE, **RECETTES)
    (ligne,) = plan.lignes
    assert ligne.nature is NatureLigne.PHASE
    assert ligne.jalon is None
    assert plan.duree_etude == 4


def test_gen13_aucune_recette_ne_suit_une_phase_sans_livrable_entre_deux_qui_livrent() -> None:
    """La recette vérifie un livrable : la phase 2, qui n'en produit aucun, n'en a pas, ni de
    jalon, même entourée de phases qui livrent."""
    phases = [PhaseEcheancier(1, 1, 2), PhaseEcheancier(2, 3, 4), PhaseEcheancier(3, 5, 6)]
    plan = planifier_echeancier(phases, [1, 3], ZONE, **RECETTES)
    assert [(lg.nature, lg.numero_phase) for lg in plan.lignes] == [
        (NatureLigne.PHASE, 1),
        (NatureLigne.RECETTE, 1),
        (NatureLigne.PHASE, 2),
        (NatureLigne.PHASE, 3),
        (NatureLigne.RECETTE, 3),
    ]
    assert plan.lignes[2].jalon is None


def test_gen13_phase_optionnelle_a_la_couleur_option_et_hors_de_la_duree() -> None:
    phases = [PhaseEcheancier(1, 1, 4), PhaseEcheancier(2, 5, 10, optionnelle=True)]
    plan = planifier_echeancier(phases, [1, 2], ZONE, **RECETTES)
    assert [lg.style for lg in plan.lignes] == [
        StyleBarre.PHASE,
        StyleBarre.RECETTE,
        StyleBarre.OPTION,
        StyleBarre.OPTION,
    ]
    assert plan.duree_etude == 6
    # La phase 1, dernière non optionnelle, livre le livrable final : 2 semaines de recette ;
    # l'option, après elle, une recette intermédiaire d'une semaine.
    assert plan.duree_affichee == 11


def test_la_duree_de_l_etude_est_celle_du_plan() -> None:
    """`duree_etude`, que lit la balise `etude.duree_semaines`, rend la durée du plan ; un
    rattachement à une phase absente y est ignoré (l'échéancier, lui, le refuse)."""
    phases = [
        PhaseEcheancier(1, 1, 2),
        PhaseEcheancier(2, 3, 5),
        PhaseEcheancier(3, 6, 9, optionnelle=True),
    ]
    reglages = {"duree_recette_intermediaire": 2, "duree_recette_finale": 3}
    plan = planifier_echeancier(phases, [1, 2, 3], ZONE, **reglages)
    assert duree_etude(phases, [1, 2, 3], **reglages) == plan.duree_etude == 8
    assert duree_etude(phases, [1, 2, 7], **RECETTES) == 5 + RECETTES["duree_recette_finale"]
    assert duree_etude([PhaseEcheancier(1, 1, 2, optionnelle=True)], [1], **RECETTES) == 0


def test_gen13_sans_recettes_ni_ligne_de_recette_ni_jalon_valide() -> None:
    """Sans recettes : une ligne par phase, le jalon « envoyé » au bout d'une phase qui livre,
    aucun « validé » ; la durée s'arrête à la dernière phase non optionnelle."""
    phases = [
        PhaseEcheancier(1, 1, 2),
        PhaseEcheancier(2, 3, 5),
        PhaseEcheancier(3, 6, 9, optionnelle=True),
    ]
    plan = planifier_echeancier(phases, [1, 2, 3], ZONE, **RECETTES, avec_recettes=False)

    assert [ligne.nature for ligne in plan.lignes] == [NatureLigne.PHASE] * 3
    assert [ligne.jalon.nature for ligne in plan.lignes if ligne.jalon is not None] == [
        NatureJalon.ENVOYE
    ] * 3
    assert plan.duree_affichee == 9
    assert plan.duree_etude == 5
    assert duree_etude(phases, [1, 2, 3], **RECETTES, avec_recettes=False) == 5
    _sans_debordement(plan)


def test_gen13_douze_lignes_font_deux_diapositives() -> None:
    phases = [PhaseEcheancier(n, 2 * n - 1, 2 * n) for n in range(1, 7)]
    plan = planifier_echeancier(phases, list(range(1, 7)), ZONE, **RECETTES)
    assert len(plan.lignes) == 12
    assert [len(p.lignes) for p in plan.pages] == [6, 6]
    assert [p.mention for p in plan.pages] == ["(1/2)", "(2/2)"]
    assert plan.pages[1].lignes[0].numero_phase == 4


def test_gen13_exactement_la_capacite_tient_sur_une_diapositive() -> None:
    phases = [PhaseEcheancier(n, n, n) for n in range(1, 6)]
    plan = planifier_echeancier(phases, list(range(1, 6)), ZONE, **RECETTES)
    assert len(plan.lignes) == 10
    (page,) = plan.pages
    assert page.mention == ""


def test_gen13_une_phase_n_est_pas_separee_de_sa_recette() -> None:
    phases = [PhaseEcheancier(n, n, n) for n in range(1, 12)]
    livrent = [n for n in range(1, 12) if n != 5]
    plan = planifier_echeancier(phases, livrent, ZONE, **RECETTES)
    assert len(plan.lignes) == 21
    for page in plan.pages:
        assert len(page.lignes) <= ZONE.capacite_lignes
        assert page.lignes[0].nature is NatureLigne.PHASE
        assert page.lignes[-1].nature is NatureLigne.RECETTE or not any(
            lg.nature is NatureLigne.RECETTE and lg.numero_phase == page.lignes[-1].numero_phase
            for lg in plan.lignes
        )
    assert sum(len(p.lignes) for p in plan.pages) == 21


def test_gen13_capacite_d_une_ligne_separe_phase_et_recette() -> None:
    zone = ZoneEcheancier(largeur=640, largeur_minimale_colonne=30, capacite_lignes=1)
    plan = planifier_echeancier([PhaseEcheancier(1, 1, 2)], [1], zone, **RECETTES)
    assert [len(p.lignes) for p in plan.pages] == [1, 1]


def test_gen13_dates_des_colonnes_depuis_la_signature() -> None:
    signature = date(2026, 10, 7)  # mercredi : semaine 1 le lundi 2026-10-12 (§5.4.2)
    plan = planifier_echeancier(
        [PhaseEcheancier(1, 2, 3)], [], ZONE, date_signature=signature, **RECETTES
    )
    assert plan.colonnes[0].date_debut == date(2026, 10, 12)
    assert plan.colonnes[1].date_debut == date(2026, 10, 19)

    mois = planifier_echeancier(
        [PhaseEcheancier(1, 1, 85)], [], ZONE, date_signature=signature, **RECETTES
    )
    assert mois.colonnes[1].date_debut == date(2026, 11, 11)


def test_gen13_sans_signature_les_colonnes_n_ont_pas_de_date() -> None:
    plan = planifier_echeancier([PhaseEcheancier(1, 1, 3)], [], ZONE, **RECETTES)
    assert all(c.date_debut is None for c in plan.colonnes)


def test_gen13_aucune_phase() -> None:
    plan = planifier_echeancier([], [], ZONE, **RECETTES)
    assert plan.lignes == ()
    assert len(plan.pages) == 1
    assert plan.pages[0].lignes == ()
    assert len(plan.colonnes) == COLONNES_MINIMUM
    assert (plan.duree_affichee, plan.duree_etude) == (0, 0)


def test_gen13_livrable_rattache_a_une_phase_absente() -> None:
    with pytest.raises(ValueError, match="phase absente"):
        planifier_echeancier([PhaseEcheancier(1, 1, 3)], [2], ZONE, **RECETTES)


def test_gen13_semaines_incoherentes() -> None:
    with pytest.raises(ValueError, match="incohérentes"):
        PhaseEcheancier(1, 4, 2)


def test_gen13_etude_trop_longue_pour_la_zone() -> None:
    with pytest.raises(GeometrieImpossibleError, match="ne tient pas"):
        planifier_echeancier([PhaseEcheancier(1, 1, 200)], [], ZONE, **RECETTES)


def test_gen13_zone_trop_etroite_pour_le_minimum_de_colonnes() -> None:
    etroite = ZoneEcheancier(largeur=100, largeur_minimale_colonne=30, capacite_lignes=10)
    with pytest.raises(GeometrieImpossibleError, match="trop étroite"):
        planifier_echeancier([PhaseEcheancier(1, 1, 3)], [], etroite, **RECETTES)


def _zone_ce() -> ZoneEcheancier:
    """L'échéancier d'une CE : 219,6 pt de zone, en-tête de 25,7 pt, lignes de 23,4 pt (huit
    au modèle), libellés à 10 pt — une ligne tassée en garde 12 + 2 × 2,4 = 16,8."""
    hauteur_lignes = 219.6 - 25.7
    return ZoneEcheancier(
        largeur=640,
        largeur_minimale_colonne=30,
        capacite_lignes=int(hauteur_lignes // 23.4),
        hauteur_lignes=hauteur_lignes,
        hauteur_ligne_modele=23.4,
        hauteur_ligne_minimale=19.2,
    )


def test_gen13_six_phases_et_quatre_recettes_se_tassent_sur_une_diapositive() -> None:
    zone = _zone_ce()
    assert zone.capacite_lignes == 8
    phases = [PhaseEcheancier(n, 2 * n - 1, 2 * n) for n in range(1, 7)]

    plan = planifier_echeancier(phases, [2, 3, 5, 6], zone, **RECETTES)

    (page,) = plan.pages
    assert len(page.lignes) == 10
    assert page.mention == ""
    assert page.hauteur_ligne == pytest.approx((219.6 - 25.7) / 10)
    assert page.hauteur_ligne >= 19.2


def test_gen13_au_dela_du_tassement_la_pagination_reste_equilibree() -> None:
    zone = _zone_ce()
    assert zone.capacite_tassee == 10
    phases = [PhaseEcheancier(n, n, n) for n in range(1, 7)]

    plan = planifier_echeancier(phases, list(range(1, 7)), zone, **RECETTES)

    # Douze lignes : deux diapositives de six, à la hauteur de la ligne modèle.
    assert [len(p.lignes) for p in plan.pages] == [6, 6]
    assert [p.hauteur_ligne for p in plan.pages] == [None, None]


def test_gen13_sans_hauteurs_les_lignes_ne_se_tassent_pas() -> None:
    phases = [PhaseEcheancier(n, n, n) for n in range(1, 7)]
    zone = ZoneEcheancier(largeur=640, largeur_minimale_colonne=30, capacite_lignes=8)
    plan = planifier_echeancier(phases, [2, 3, 5, 6], zone, **RECETTES)
    assert [len(p.lignes) for p in plan.pages] == [5, 5]
