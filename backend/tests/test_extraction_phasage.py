"""Schéma du résultat d'extraction — PHA-02 (`app/schemas/extraction_phasage.py`).

Ce que ces tests prouvent, exigence par exigence :

- un phasage complet produit un résultat **sans manque** ;
- un phasage sans dates ni répartition des JEH produit les **manques correspondants** et
  **aucune valeur inventée** — les champs restent nuls, les listes vides ;
- un résultat **hors schéma est rejeté**, y compris sur les contraintes que la sortie
  structurée du fournisseur ne sait pas imposer (bornes, longueurs, cohérence des dates) ;
- **aucune donnée personnelle du CRM** ne peut entrer dans ce schéma (NFR-05).
"""

from __future__ import annotations

import json
import re

import pytest
from pydantic import ValidationError

from app.schemas.extraction_phasage import (
    RAISON_DATES_ABSENTES,
    RAISON_JEH_INTERVENANT_ABSENT,
    RAISON_REPARTITION_ABSENTE,
    ExtractionPhasage,
    Manque,
)
from tests.phasage_exemples import extraction_complete, extraction_lacunaire


def _champs(fiche: ExtractionPhasage) -> list[str]:
    return [manque.champ for manque in fiche.manques]


# --- Phasage complet ------------------------------------------------------------------------


def test_pha02_un_phasage_complet_ne_produit_aucun_manque() -> None:
    """PHA-02 : tout est écrit dans le document, donc rien n'est déclaré manquant."""
    fiche = ExtractionPhasage.model_validate(extraction_complete())

    assert fiche.manques == []
    assert [phase.numero for phase in fiche.phases] == [1, 2]
    assert fiche.phases[0].intervenants[0].nom == "Martin"
    assert fiche.phases[0].intervenants[0].nb_jeh == 5


def test_pha06_les_noms_de_champs_sont_ceux_du_json_d_etude() -> None:
    """PHA-06 : l'application est une recopie, pas une table de correspondance.

    Les champs communs au JSON d'étude portent **le même nom** des deux côtés ; si l'un des
    deux schémas dérive, ce test le dit avant que l'application ne le découvre.
    """
    from app.schemas.etude_json.v2 import Livrable, Phase, Synthese

    communs_phase = {"numero", "titre", "description", "nb_jeh", "prix_jeh", "date_debut"}
    assert communs_phase <= set(Phase.model_fields)
    assert communs_phase <= set(
        ExtractionPhasage.model_fields["phases"].annotation.__args__[0].model_fields
    )
    assert set(Synthese.model_fields) == {"description", "objectifs", "limites"}
    assert {"nom", "fonctionnalites", "utilisation", "ressources", "format"} <= set(
        Livrable.model_fields
    )


# --- Phasage lacunaire ----------------------------------------------------------------------


def test_pha02_sans_dates_ni_repartition_les_manques_sont_declares() -> None:
    """PHA-02 : les deux trous nommés par l'exigence sont signalés, phase par phase."""
    fiche = ExtractionPhasage.model_validate(extraction_lacunaire())

    assert _champs(fiche) == [
        "phases[0].date_debut",
        "phases[0].intervenants",
        "phases[1].date_debut",
        "phases[1].intervenants",
    ]
    raisons = {manque.raison for manque in fiche.manques}
    assert raisons == {RAISON_DATES_ABSENTES, RAISON_REPARTITION_ABSENTE}


def test_pha02_sans_dates_ni_repartition_aucune_valeur_n_est_inventee() -> None:
    """PHA-02 : « aucune valeur inventée » — les champs absents restent nuls et vides."""
    fiche = ExtractionPhasage.model_validate(extraction_lacunaire())

    for phase in fiche.phases:
        assert phase.date_debut is None
        assert phase.date_fin is None
        assert phase.intervenants == []
    # Le nombre de JEH de la phase, lui, était écrit : il n'a pas été réparti pour autant.
    assert [phase.nb_jeh for phase in fiche.phases] == [8, 12]


def test_pha02_un_intervenant_sans_jeh_est_un_manque() -> None:
    """PHA-02 : « une répartition absente est un manque », y compris partielle."""
    charge = extraction_complete()
    charge["phases"][0]["intervenants"][1]["nb_jeh"] = None

    fiche = ExtractionPhasage.model_validate(charge)

    assert _champs(fiche) == ["phases[0].intervenants[1].nb_jeh"]
    assert fiche.manques[0].raison == RAISON_JEH_INTERVENANT_ABSENT
    assert fiche.phases[0].intervenants[1].nb_jeh is None


def test_pha02_un_manque_deja_declare_n_est_pas_redouble() -> None:
    """Le filet du backend complète la liste ; il ne double pas ce que le fournisseur a dit."""
    charge = extraction_lacunaire()
    charge["manques"] = [
        {"champ": "phases[0].date_debut", "raison": "Le calendrier de la phase 1 n'est pas donné."}
    ]

    fiche = ExtractionPhasage.model_validate(charge)

    assert _champs(fiche) == [
        "phases[0].date_debut",
        "phases[0].intervenants",
        "phases[1].date_debut",
        "phases[1].intervenants",
    ]
    assert fiche.manques[0].raison == "Le calendrier de la phase 1 n'est pas donné."


def test_pha02_une_phase_partiellement_datee_n_est_pas_signalee() -> None:
    """Une seule date écrite est une information : le filet ne s'y substitue pas."""
    charge = extraction_complete()
    charge["phases"][0]["date_fin"] = None

    fiche = ExtractionPhasage.model_validate(charge)

    assert fiche.manques == []


# --- Hors schéma : rejet --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("chemin", "valeur"),
    [
        pytest.param(("phases", 0, "nb_jeh"), -1, id="jeh_negatif"),
        pytest.param(("phases", 0, "numero"), 0, id="numero_nul"),
        pytest.param(("phases", 0, "titre"), "", id="titre_vide"),
        pytest.param(("phases", 0, "prix_jeh"), -10.0, id="prix_negatif"),
        pytest.param(("phases", 0, "date_debut"), "05/10/2026", id="date_non_iso"),
        pytest.param(("phases", 0, "date_debut"), "2026-12-31", id="fin_avant_debut"),
        pytest.param(("livrables", 0, "nom"), "", id="livrable_sans_nom"),
    ],
)
def test_pha02_un_resultat_hors_schema_est_rejete(chemin: tuple, valeur: object) -> None:
    """PHA-02 : « un résultat hors schéma est rejeté ».

    Ces contraintes-là sont **celles que la sortie structurée ne sait pas imposer** : le SDK
    les relègue dans la description du schéma. C'est donc bien la validation du backend, et
    elle seule, qui les fait tenir.
    """
    charge = extraction_complete()
    bloc, rang, champ = chemin
    charge[bloc][rang][champ] = valeur

    with pytest.raises(ValidationError):
        ExtractionPhasage.model_validate(charge)


def test_pha02_une_cle_inconnue_est_rejetee() -> None:
    """`extra="forbid"` : un champ que personne n'a demandé ne passe pas en silence."""
    charge = extraction_complete()
    charge["phases"][0]["hubspot_contact_id"] = "42"

    with pytest.raises(ValidationError):
        ExtractionPhasage.model_validate(charge)


def test_pha02_un_intervenant_sans_nom_est_rejete() -> None:
    """Une ligne qui ne nomme personne ne se rapproche de rien (PHA-04) : c'est un manque."""
    charge = extraction_complete()
    charge["phases"][0]["intervenants"][0]["nom"] = ""

    with pytest.raises(ValidationError):
        ExtractionPhasage.model_validate(charge)


def test_pha02_la_liste_des_manques_est_obligatoire() -> None:
    """Un fournisseur qui omet la liste n'a pas répondu à la question posée."""
    charge = extraction_complete()
    del charge["manques"]

    with pytest.raises(ValidationError):
        ExtractionPhasage.model_validate(charge)


def test_pha02_un_champ_extractible_omis_est_rejete() -> None:
    """Les feuilles sont **obligatoires et nullables** : se taire n'est pas répondre `null`."""
    charge = extraction_complete()
    del charge["phases"][0]["date_debut"]

    with pytest.raises(ValidationError):
        ExtractionPhasage.model_validate(charge)


def test_un_manque_cite_un_champ_et_une_raison() -> None:
    """PHA-02 : `manques` porte le champ concerné **et** la raison, ni l'un ni l'autre vide."""
    with pytest.raises(ValidationError):
        Manque(champ="", raison="Rien.")
    with pytest.raises(ValidationError):
        Manque(champ="synthese.objectifs", raison="")


# --- Minimisation (NFR-05) ------------------------------------------------------------------


def test_nfr05_le_schema_ne_peut_porter_aucune_donnee_du_crm() -> None:
    """NFR-05, INT-09 : l'IA lit un PDF ; rien du CRM ni de l'annuaire n'entre dans ce schéma.

    Vérifié sur le schéma JSON lui-même — c'est-à-dire sur ce qui est **envoyé au
    fournisseur** — et non sur une liste de champs tenue à la main.
    """
    schema = json.dumps(ExtractionPhasage.model_json_schema(), ensure_ascii=False)
    interdits = re.compile(r"hubspot|contact_id|\bemail\b|telephone|adresse", re.IGNORECASE)

    noms = re.findall(r'"([a-z_]+)"\s*:\s*\{', schema)
    assert not [nom for nom in noms if interdits.search(nom)]
