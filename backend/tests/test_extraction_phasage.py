"""Schéma du résultat d'extraction — PHA-02 (`app/schemas/extraction_phasage.py`).

Ce que ces tests prouvent, exigence par exigence :

- un phasage complet produit un résultat **sans manque** ;
- un phasage ni situé en semaines ni daté produit les **manques correspondants** et **aucune
  valeur inventée** — les champs restent nuls ;
- un résultat **hors schéma est rejeté**, y compris sur les contraintes que la sortie
  structurée du fournisseur ne sait pas imposer (bornes, longueurs, cohérence des dates) ;
- **aucune personne** ne peut entrer dans ce schéma (NFR-05, amendement du 2026-10-05).
"""

from __future__ import annotations

import json
import re

import pytest
from pydantic import ValidationError

from app.schemas.extraction_phasage import (
    RAISON_PLANIFICATION_ABSENTE,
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
    assert [(p.semaine_debut, p.semaine_fin) for p in fiche.phases] == [(1, 4), (5, 11)]


def test_pha06_les_noms_de_champs_sont_ceux_du_json_d_etude() -> None:
    """PHA-06 : l'application est une recopie, pas une table de correspondance.

    Les champs communs au JSON d'étude portent **le même nom** des deux côtés ; si l'un des
    deux schémas dérive, ce test le dit avant que l'application ne le découvre.
    """
    from app.schemas.etude_json import Livrable, Phase, Synthese

    communs_phase = {
        "numero",
        "titre",
        "description",
        "nb_jeh",
        "prix_jeh",
        "semaine_debut",
        "semaine_fin",
        "date_debut",
    }
    assert communs_phase <= set(Phase.model_fields)
    assert communs_phase <= set(
        ExtractionPhasage.model_fields["phases"].annotation.__args__[0].model_fields
    )
    assert set(Synthese.model_fields) == {"description", "objectifs", "limites"}
    assert {"nom", "fonctionnalites", "utilisation", "ressources", "format"} <= set(
        Livrable.model_fields
    )


# --- Phasage lacunaire ----------------------------------------------------------------------


def test_pha02_une_phase_ni_situee_ni_datee_est_un_manque() -> None:
    """PHA-02 : le trou nommé par l'exigence est signalé, phase par phase."""
    fiche = ExtractionPhasage.model_validate(extraction_lacunaire())

    assert _champs(fiche) == ["phases[0].semaine_debut", "phases[1].semaine_debut"]
    assert {manque.raison for manque in fiche.manques} == {RAISON_PLANIFICATION_ABSENTE}


def test_pha02_sans_planification_aucune_valeur_n_est_inventee() -> None:
    """PHA-02 : « aucune valeur inventée » — les champs absents restent nuls."""
    fiche = ExtractionPhasage.model_validate(extraction_lacunaire())

    for phase in fiche.phases:
        assert phase.semaine_debut is None
        assert phase.date_debut is None
        assert phase.date_fin is None
        assert phase.prix_jeh is None
    assert [phase.nb_jeh for phase in fiche.phases] == [8, 12]


def test_pha02_un_manque_deja_declare_n_est_pas_redouble() -> None:
    """Le filet du backend complète la liste ; il ne double pas ce que le fournisseur a dit,
    même sous un autre champ de planification."""
    charge = extraction_lacunaire()
    charge["manques"] = [
        {"champ": "phases[0].date_debut", "raison": "Le calendrier de la phase 1 n'est pas donné."}
    ]

    fiche = ExtractionPhasage.model_validate(charge)

    assert _champs(fiche) == ["phases[0].date_debut", "phases[1].semaine_debut"]
    assert fiche.manques[0].raison == "Le calendrier de la phase 1 n'est pas donné."


def test_un_phasage_sans_livrable_n_a_pas_de_manque() -> None:
    """Une mission sans livrable client est courante (décision du 2026-10-22) : l'absence de
    livrable que le fournisseur déclare ne laisse pas l'analyse incomplète."""
    charge = extraction_complete()
    charge["livrables"] = []
    charge["manques"] = [
        {"champ": "livrables", "raison": "Le document ne cite aucun livrable."},
        {"champ": "livrables[0].nom", "raison": "Aucun livrable n'est nommé."},
    ]

    assert ExtractionPhasage.model_validate(charge).manques == []


def test_un_phasage_sans_element_client_n_a_pas_de_manque() -> None:
    """Beaucoup de missions se font sans rien recevoir du client : l'absence d'élément à
    fournir que le fournisseur déclare ne laisse pas l'analyse incomplète."""
    charge = extraction_complete()
    charge["elements_client"] = []
    charge["manques"] = [
        {"champ": "elements_client", "raison": "Le document ne cite aucun élément à fournir."},
        {"champ": "elements_client[0].nom", "raison": "Aucun élément n'est nommé."},
    ]

    assert ExtractionPhasage.model_validate(charge).manques == []


def test_un_manque_sur_un_element_client_existant_reste_declare() -> None:
    """Un élément cité dont le document tait un champ reste un manque."""
    charge = extraction_complete()
    assert charge["elements_client"], "le jeu complet doit citer un élément à fournir"
    charge["manques"] = [
        {"champ": "elements_client[0].format", "raison": "Le format n'est pas donné."}
    ]

    assert _champs(ExtractionPhasage.model_validate(charge)) == ["elements_client[0].format"]


def test_un_manque_sur_un_livrable_existant_reste_declare() -> None:
    """Un livrable cité dont le document tait un champ reste un manque."""
    charge = extraction_complete()
    charge["manques"] = [{"champ": "livrables[0].format", "raison": "Le format n'est pas donné."}]

    assert _champs(ExtractionPhasage.model_validate(charge)) == ["livrables[0].format"]


def test_les_limites_d_un_livrable_se_lisent_sans_jamais_manquer() -> None:
    """Les limites propres à un livrable se recopient quand le document les écrit ; absentes,
    elles ne sont pas un manque — le fournisseur les déclare-t-il, le filet les retire —, et un
    résultat conservé avant leur ajout reste lisible."""
    charge = extraction_complete()
    assert "limites" not in charge["livrables"][0]
    ancien = ExtractionPhasage.model_validate(charge)
    assert ancien.livrables[0].limites is None

    charge["livrables"][0]["limites"] = "Hébergement\nMaintenance"
    charge["manques"] = [
        {"champ": "livrables[0].limites", "raison": "Le document ne dit pas ses limites."}
    ]
    fiche = ExtractionPhasage.model_validate(charge)

    assert fiche.livrables[0].limites == "Hébergement\nMaintenance"
    assert fiche.manques == []
    charge["livrables"][0]["limites"] = ""
    assert ExtractionPhasage.model_validate(charge).livrables[0].limites is None


def test_les_textes_qui_enumerent_s_ecrivent_un_element_par_ligne() -> None:
    """La consigne passe par la description de chaque champ, toujours envoyée : un prompt
    système remplacé dans l'admin ne la retire pas. Un élément client n'a pas de limites."""
    schema = ExtractionPhasage.model_json_schema()
    definitions = schema["$defs"]
    descriptions = [
        definitions["SyntheseExtraite"]["properties"]["objectifs"]["description"],
        definitions["SyntheseExtraite"]["properties"]["limites"]["description"],
        definitions["PhaseExtraite"]["properties"]["description"]["description"],
        definitions["LivrableExtrait"]["properties"]["fonctionnalites"]["description"],
        definitions["LivrableExtrait"]["properties"]["limites"]["description"],
    ]
    assert all("saut de ligne" in description for description in descriptions)
    assert "limites" not in definitions["ElementClientExtrait"]["properties"]


@pytest.mark.parametrize(
    "planification",
    [
        pytest.param({"date_debut": "2026-10-05"}, id="une_date"),
        pytest.param({"semaine_debut": 2, "semaine_fin": 3}, id="semaines"),
    ],
)
def test_pha02_une_phase_situee_n_est_pas_signalee(planification: dict) -> None:
    """Une date, ou les deux semaines, situent la phase : le filet ne s'y substitue pas."""
    charge = extraction_lacunaire()
    charge["phases"][0].update(planification)
    charge["phases"][1].update(planification)

    assert ExtractionPhasage.model_validate(charge).manques == []


def test_pha02_une_seule_semaine_ne_situe_pas_la_phase() -> None:
    """Une semaine de début sans semaine de fin ne dit pas quand la phase s'achève."""
    charge = extraction_lacunaire()
    charge["phases"][0]["semaine_debut"] = 2

    fiche = ExtractionPhasage.model_validate(charge)

    assert _champs(fiche) == ["phases[0].semaine_debut", "phases[1].semaine_debut"]


# --- Hors schéma : rejet --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("chemin", "valeur"),
    [
        pytest.param(("phases", 0, "nb_jeh"), -1, id="jeh_negatif"),
        pytest.param(("phases", 0, "numero"), 0, id="numero_nul"),
        pytest.param(("phases", 0, "titre"), "", id="titre_vide"),
        pytest.param(("phases", 0, "prix_jeh"), -10.0, id="prix_negatif"),
        pytest.param(("phases", 0, "date_debut"), "05/10/2026", id="date_non_iso"),
        pytest.param(("phases", 0, "semaine_debut"), 0, id="semaine_nulle"),
        pytest.param(("phases", 0, "semaine_debut"), 9, id="semaine_fin_avant_debut"),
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


def test_pha02_une_date_de_fin_avant_le_debut_est_rejetee() -> None:
    """Même invariant que le JSON d'étude : refusé ici, pas à l'application."""
    charge = extraction_complete()
    charge["phases"][0].update(date_debut="2026-12-31", date_fin="2026-10-05")

    with pytest.raises(ValidationError):
        ExtractionPhasage.model_validate(charge)


def test_pha02_un_intervenant_n_est_plus_demande_au_document() -> None:
    """Amendement du 2026-10-05 : une phase qui citerait des intervenants est hors schéma."""
    charge = extraction_complete()
    charge["phases"][0]["intervenants"] = [{"prenom": "Jeanne", "nom": "Martin", "nb_jeh": 8}]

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


def test_nfr05_le_schema_ne_peut_porter_aucune_personne() -> None:
    """NFR-05, INT-09 : l'IA lit un PDF ; aucune personne n'entre dans ce schéma — ni donnée
    du CRM ou de l'annuaire, ni nom lu dans le document (amendement du 2026-10-05).

    Vérifié sur le schéma JSON lui-même — c'est-à-dire sur ce qui est **envoyé au
    fournisseur** — et non sur une liste de champs tenue à la main.
    """
    schema = json.dumps(ExtractionPhasage.model_json_schema(), ensure_ascii=False)
    interdits = re.compile(
        r"hubspot|contact_id|\bemail\b|telephone|adresse|prenom|intervenant", re.IGNORECASE
    )

    noms = re.findall(r'"([a-z_]+)"\s*:\s*\{', schema)
    assert not [nom for nom in noms if interdits.search(nom)]
