"""Migration `0019` — résultats d'analyse conservés, mis au schéma du 2026-10-05.

Les conversions sont des instantanés purs (`DATABASE.md` §8) : éprouvées ici sur la forme qu'un
résultat avait avant l'amendement — des intervenants nommés dans chaque phase —, et revalidées
par le schéma d'extraction courant. Le module est chargé par son chemin : son nom commence par
un chiffre.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from app.schemas.extraction_phasage import ExtractionPhasage
from tests.aides import charger_module
from tests.phasage_exemples import extraction_complete

M0019 = charger_module(
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "0019_phasage_complete_hors_pdf.py"
)


def _resultat_avant_l_amendement() -> dict[str, Any]:
    """Un résultat tel que l'analyse le conservait : noms lus dans le PDF, pas de semaines."""
    resultat = extraction_complete()
    for phase in resultat["phases"]:
        del phase["semaine_debut"], phase["semaine_fin"]
        phase["intervenants"] = [{"prenom": "Jeanne", "nom": "Martin", "nb_jeh": phase["nb_jeh"]}]
    resultat["manques"] = [
        {"champ": "phases[1].intervenants[0].nb_jeh", "raison": "Non indiqué."},
        {"champ": "livrables[0].format", "raison": "Non précisé."},
    ]
    return resultat


def test_un_resultat_conserve_se_relit_sans_aucun_nom():
    """NFR-05 : les noms lus dans le PDF disparaissent, et le résultat reste exploitable."""
    converti = M0019.resultat_sans_intervenants(_resultat_avant_l_amendement())

    extraction = ExtractionPhasage.model_validate(converti)
    assert "Martin" not in str(converti)
    assert [manque.champ for manque in extraction.manques][:1] == ["livrables[0].format"]
    assert all(phase.semaine_debut is None for phase in extraction.phases)


def test_le_retour_arriere_rend_la_forme_que_l_ancien_code_relit():
    """`downgrade` : semaines retirées, intervenants vides — la perte documentée des noms."""
    converti = M0019.resultat_sans_intervenants(_resultat_avant_l_amendement())

    restaure = M0019.resultat_avec_intervenants_vides(converti)

    assert all(phase["intervenants"] == [] for phase in restaure["phases"])
    assert all("semaine_debut" not in phase for phase in restaure["phases"])


def test_le_retour_arriere_retire_les_semaines_du_json_d_etude():
    """Un code antérieur refuserait une clé qu'il ne connaît pas (`extra="forbid"`)."""
    payload = {"phases": [{"numero": 1, "semaine_debut": 1, "semaine_fin": 2}]}

    assert M0019.payload_sans_semaines(payload) == {"phases": [{"numero": 1}]}
