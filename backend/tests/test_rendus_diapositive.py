"""Diapositive répétée : une diapositive par élément, taille du texte bornée (GEN-12)."""

from __future__ import annotations

import pytest

from app.services.rendus.commun import GeometrieImpossibleError
from app.services.rendus.diapositive import (
    INTERLIGNE,
    TAILLE_MINIMALE_LISIBLE,
    CadreTexte,
    choisir_taille,
    lignes_estimees,
    planifier_diapositives,
)

#: Surface de 400 × 120 pt, texte du modèle en 16 pt : 50 caractères par ligne, 6 lignes.
DESCRIPTION = CadreTexte(largeur=400, hauteur=120, taille_modele=16)


def _texte(caracteres: int) -> str:
    """Mots de neuf lettres séparés d'une espace : 10 caractères par mot."""
    return " ".join(["abcdefghi"] * (caracteres // 10))


def test_gen12_estimation_des_lignes() -> None:
    assert lignes_estimees("", 400, 16) == 1
    assert lignes_estimees(_texte(50), 400, 16) == 1
    assert lignes_estimees(_texte(100), 400, 16) == 2
    assert lignes_estimees("un\ndeux\n\ntrois", 400, 16) == 4


def test_gen12_un_mot_plus_long_qu_une_ligne_est_coupe() -> None:
    assert lignes_estimees("x" * 120, 400, 16) == 3
    assert lignes_estimees("début " + "x" * 120, 400, 16) == 4


def test_gen12_texte_court_garde_la_taille_du_modele() -> None:
    choix = choisir_taille("Analyse du besoin", DESCRIPTION)
    assert choix.taille == 16
    assert choix.lignes == 1
    assert not choix.deborde


def test_gen12_texte_qui_remplit_exactement_le_cadre_garde_la_taille_du_modele() -> None:
    choix = choisir_taille(_texte(300), DESCRIPTION)
    assert (choix.taille, choix.lignes, choix.deborde) == (16, 6, False)


def test_gen12_description_longue_reduite_dans_la_plage() -> None:
    choix = choisir_taille(_texte(600), DESCRIPTION)
    assert not choix.deborde
    assert TAILLE_MINIMALE_LISIBLE <= choix.taille < 16
    assert choix.lignes * choix.taille * INTERLIGNE <= DESCRIPTION.hauteur
    plus_grande = choix.taille + 0.5
    lignes = lignes_estimees(_texte(600), DESCRIPTION.largeur, plus_grande)
    assert lignes * plus_grande * INTERLIGNE > DESCRIPTION.hauteur


def test_gen12_description_trop_longue_signalee_a_la_taille_minimale() -> None:
    choix = choisir_taille(_texte(3000), DESCRIPTION)
    assert choix.deborde
    assert choix.taille == TAILLE_MINIMALE_LISIBLE


def test_gen12_une_ligne_dans_une_pastille_basse_n_est_ni_reduite_ni_signalee() -> None:
    """La pastille « Phase {{phase.numero}} » d'une CE : forme de 22,7 pt de haut, texte à
    11 pt sur une ligne. Marges internes retirées, il reste 8,3 pt, moins qu'une ligne estimée
    (13,2 pt) : le template montre pourtant que la ligne tient."""
    pastille = CadreTexte(largeur=80 - 2 * 7.2, hauteur=22.7 - 2 * 7.2, taille_modele=11)
    choix = choisir_taille("Phase 3", pastille)
    assert (choix.taille, choix.lignes, choix.deborde) == (11, 1, False)
    # Deux lignes à la taille du modèle : la règle ordinaire s'applique.
    assert choisir_taille("Phase 3 de l'étude", pastille).deborde


def test_gen12_modele_plus_petit_que_le_minimum_n_est_jamais_agrandi() -> None:
    petit = CadreTexte(largeur=400, hauteur=20, taille_modele=8)
    assert choisir_taille("court", petit).taille == 8
    choix = choisir_taille(_texte(3000), petit)
    assert (choix.taille, choix.deborde) == (8, True)


def test_gen12_cinq_phases_font_cinq_diapositives_dans_l_ordre() -> None:
    cadres = {"titre": CadreTexte(400, 30, 24), "description": DESCRIPTION}
    elements = [{"titre": f"Phase {n}", "description": _texte(100)} for n in range(1, 6)]
    plan = planifier_diapositives(cadres, elements)
    assert [d.element for d in plan.diapositives] == [0, 1, 2, 3, 4]
    assert [t.cadre for t in plan.diapositives[0].textes] == ["titre", "description"]
    assert plan.a_reprendre == ()


def test_gen12_la_diapositive_qui_deborde_est_nommee_et_les_autres_aboutissent() -> None:
    elements = [{"description": _texte(100)}, {"description": _texte(3000)}]
    plan = planifier_diapositives({"description": DESCRIPTION}, elements)
    assert plan.a_reprendre == (1,)
    assert not plan.diapositives[0].a_reprendre


def test_gen12_liste_vide_aucune_diapositive() -> None:
    assert planifier_diapositives({"description": DESCRIPTION}, []).diapositives == ()


def test_gen12_texte_pour_un_cadre_absent_du_modele() -> None:
    with pytest.raises(ValueError, match="Cadre absent"):
        planifier_diapositives({"description": DESCRIPTION}, [{"titre": "Phase 1"}])


def test_gen12_cadre_sans_surface() -> None:
    with pytest.raises(GeometrieImpossibleError, match="surface"):
        CadreTexte(largeur=0, hauteur=100, taille_modele=12)
