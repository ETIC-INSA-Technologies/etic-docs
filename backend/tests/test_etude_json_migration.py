"""Migration du JSON d'étude v1 → v2 — MET-07 (§5.4.3, `DATABASE.md` §8).

« Les JSON en version 1 sont migrés **une fois**, par une migration de base, sans perte des
blocs issus de HubSpot ; aucun code ne lit ensuite la version 1. » La conversion vit donc dans
la migration `0010` — un instantané, que le paquet `schemas/etude_json` ne connaît pas — et
c'est ici qu'elle est éprouvée : sur les formes réelles de payloads v1, en revalidant sa sortie
avec le schéma v2.

Le module de migration est chargé **par son chemin** : son nom commence par un chiffre et n'est
pas importable autrement. C'est ce qui permet de tester une fonction que le code applicatif
n'importe jamais.
"""

from __future__ import annotations

import copy
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from app.core.constants import NATURES_INCOHERENCE
from app.schemas.etude_json import SCHEMA_VERSION_COURANTE, payload_normalise, valider_payload

CHEMIN_MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "0010_json_etude_v2_incoherences_edition.py"
)


def _migration() -> ModuleType:
    """Charge la migration `0010` par son chemin (nom de module non importable)."""
    specification = importlib.util.spec_from_file_location("migration_0010", CHEMIN_MIGRATION)
    assert specification is not None
    assert specification.loader is not None
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


MIGRATION = _migration()

#: JSON d'étude v1 **tel que l'écrivait la première version publiée** (`28170fb`) : ni
#: `etude.type_contrat`, ni `etude.titre`, ni bloc `transaction`. Des lignes de cette forme
#: existent en base : la conversion doit les accepter telles quelles.
PAYLOAD_V1_INITIAL: dict[str, Any] = {
    "schema_version": 1,
    "etude": {"numero": "0421", "hubspot_deal_id": "DEAL-0421"},
    "synthese": {"description": "Refonte", "objectifs": None, "limites": None},
    "dates": {"signature": "2026-01-07", "fin_etude": "2026-03-31"},
    "taux": {"frais_gestion": None, "eco_participation": None},
    "phases": [
        {
            "numero": 1,
            "titre": "Cadrage",
            "description": None,
            "nb_jeh": 4,
            "prix_jeh": 400.0,
            "prix_phase": 1600.0,
            "date_debut": None,
            "date_fin": None,
        }
    ],
    "livrables": [],
    "elements_client": [],
    "totaux": {"prix_total": 1600.0, "nb_jeh_total": 4},
    "personnes": {"intervenants": [{"hubspot_contact_id": "C-2"}], "clients": []},
    "sync": {"updated_at": "2026-08-20T10:00:00+00:00", "source": "hubspot"},
}

#: Dernière forme de la v1 : `type_contrat`, `titre` et bloc `transaction` ajoutés en place.
PAYLOAD_V1_COMPLET: dict[str, Any] = {
    **PAYLOAD_V1_INITIAL,
    "etude": {
        "numero": "0421",
        "hubspot_deal_id": "DEAL-0421",
        "type_contrat": "CE",
        "titre": "Refonte du site",
    },
    "transaction": {
        "montant": 13790.0,
        "montant_frais_gestion": 1360.0,
        "montant_eco_participation": 130.0,
    },
}

PAYLOADS_V1 = [
    pytest.param(PAYLOAD_V1_INITIAL, id="v1_initiale"),
    pytest.param(PAYLOAD_V1_COMPLET, id="v1_complete"),
]


# --- Conversion v1 → v2 --------------------------------------------------------------------


@pytest.mark.parametrize("payload", PAYLOADS_V1)
def test_met07_un_payload_v1_converti_est_valide_en_v2(payload: dict[str, Any]) -> None:
    """La sortie de la conversion est relisible par le schéma courant — sans autre traitement."""
    converti = MIGRATION.convertir_v1_vers_v2(payload)

    modele = valider_payload(converti)

    assert converti["schema_version"] == SCHEMA_VERSION_COURANTE
    assert modele.schema_version == SCHEMA_VERSION_COURANTE


@pytest.mark.parametrize("payload", PAYLOADS_V1)
def test_met07_la_conversion_ne_perd_aucun_bloc_issu_de_hubspot(payload: dict[str, Any]) -> None:
    """« Sans perte des blocs issus de HubSpot » : identité, montants, dates, personnes."""
    modele = valider_payload(MIGRATION.convertir_v1_vers_v2(payload))
    normalise = payload_normalise(modele)

    for bloc in ("etude", "dates", "transaction"):
        for champ, attendu in payload.get(bloc, {}).items():
            assert normalise[bloc][champ] == attendu, f"{bloc}.{champ}"
    assert [p["hubspot_contact_id"] for p in normalise["personnes"]["intervenants"]] == [
        p["hubspot_contact_id"] for p in payload["personnes"]["intervenants"]
    ]
    assert normalise["synthese"] == payload["synthese"]
    assert [phase["titre"] for phase in normalise["phases"]] == [
        phase["titre"] for phase in payload["phases"]
    ]


@pytest.mark.parametrize("payload", PAYLOADS_V1)
def test_met07_la_conversion_n_invente_ni_repartition_ni_retribution(
    payload: dict[str, Any],
) -> None:
    """Les nouveautés de la v2 naissent **vides** : fabriquer une répartition de JEH ou un taux
    contractuel que personne n'a décidés serait pire que de les laisser à remplir."""
    normalise = payload_normalise(valider_payload(MIGRATION.convertir_v1_vers_v2(payload)))

    assert all(phase["intervenants"] == [] for phase in normalise["phases"])
    assert normalise["totaux"]["jeh_par_intervenant"] == []
    assert all(p["taux_retribution"] is None for p in normalise["personnes"]["intervenants"])
    assert normalise["phasage"] == {"analyse_id": None, "applique_le": None, "fichier": None}
    assert normalise["transaction"]["total_signe_sans_frais"] is None


def test_la_conversion_retire_le_bloc_taux_et_initialise_le_total_signe() -> None:
    """Décision §15.8, amendée le 2026-09-23 : les frais de gestion et l'éco-participation sont
    des **montants**, jamais des taux. Le bloc `taux` disparaît sans se convertir — le
    pourcentage qu'un montant représente varie d'une étude à l'autre sans règle — et
    `total_signe_sans_frais` naît vide : la resynchronisation suivante le lit dans HubSpot,
    plutôt qu'un `montant - frais - éco` posé ici passerait pour une donnée lue.
    """
    v1_avec_taux = {
        **PAYLOAD_V1_COMPLET,
        "taux": {"frais_gestion": 0.05, "eco_participation": 0.01},
    }

    converti = MIGRATION.convertir_v1_vers_v2(v1_avec_taux)

    assert "taux" not in converti
    assert converti["transaction"]["total_signe_sans_frais"] is None
    # Les montants en euros, eux, traversent la conversion intacts.
    assert converti["transaction"]["montant_frais_gestion"] == 1360.0
    assert valider_payload(converti).transaction.montant_eco_participation == 130.0


def test_met06_les_champs_calcules_sont_recalcules_a_la_relecture() -> None:
    """MET-06 : un payload converti dont les totaux étaient faux est réparé par la relecture."""
    fausse = {**PAYLOAD_V1_COMPLET, "totaux": {"prix_total": 1.0, "nb_jeh_total": 99}}

    modele = valider_payload(MIGRATION.convertir_v1_vers_v2(fausse))

    assert modele.totaux.prix_total == 1600.0
    assert modele.totaux.nb_jeh_total == 4


def test_la_conversion_ne_modifie_pas_le_payload_recu() -> None:
    """Fonction **pure** : la migration lit une ligne et en écrit une autre, elle ne mute rien."""
    original = copy.deepcopy(PAYLOAD_V1_COMPLET)

    MIGRATION.convertir_v1_vers_v2(PAYLOAD_V1_COMPLET)

    assert original == PAYLOAD_V1_COMPLET
    assert PAYLOAD_V1_COMPLET["schema_version"] == 1
    assert "intervenants" not in PAYLOAD_V1_COMPLET["phases"][0]


# --- Retour arrière v2 → v1 ----------------------------------------------------------------


@pytest.mark.parametrize("payload", PAYLOADS_V1)
def test_le_downgrade_rend_un_payload_que_la_v1_savait_relire(payload: dict[str, Any]) -> None:
    """`downgrade` retire ce que la v1 ne connaît pas : `extra="forbid"` la ferait sinon
    échouer sur chaque clé nouvelle, et repose le bloc `taux` qu'elle attend — **vide**, un
    montant en euros ne se reconvertissant pas en taux. Aller-retour sans perte pour tout ce
    qui existait en v1 et que la v2 porte encore."""
    aller = MIGRATION.convertir_v1_vers_v2(payload)

    retour = MIGRATION.convertir_v2_vers_v1(aller)

    assert retour == payload


def test_le_downgrade_perd_ce_que_la_v1_ne_sait_pas_porter() -> None:
    """Perte assumée et documentée : répartition des JEH, rétributions, analyse appliquée."""
    v2 = payload_normalise(
        valider_payload(
            {
                **MIGRATION.convertir_v1_vers_v2(PAYLOAD_V1_COMPLET),
                "phases": [
                    {
                        "numero": 1,
                        "titre": "Cadrage",
                        "nb_jeh": 4,
                        "prix_jeh": 400.0,
                        "intervenants": [{"hubspot_contact_id": "C-2", "nb_jeh": 4}],
                    }
                ],
                "personnes": {
                    "intervenants": [{"hubspot_contact_id": "C-2", "taux_retribution": 0.55}],
                    "clients": [],
                },
                "phasage": {"analyse_id": "ANA-1", "applique_le": None, "fichier": "p.pdf"},
            }
        )
    )

    retour = MIGRATION.convertir_v2_vers_v1(v2)

    assert retour["schema_version"] == 1
    assert "phasage" not in retour
    assert "total_signe_sans_frais" not in retour["transaction"]
    assert retour["taux"] == {"frais_gestion": None, "eco_participation": None}
    assert "intervenants" not in retour["phases"][0]
    assert "jeh_par_intervenant" not in retour["totaux"]
    assert retour["personnes"]["intervenants"] == [{"hubspot_contact_id": "C-2"}]


# --- Incohérences : le `CHECK` de la migration suit le domaine -----------------------------


def test_le_check_de_la_migration_declare_exactement_les_natures_du_domaine() -> None:
    """Une nature ajoutée à `NATURES_INCOHERENCE` sans passer par une migration serait refusée
    par la base en production, et nulle part ailleurs : SQLite crée le schéma depuis les modèles."""
    declarees = {
        valeur.strip().strip("'")
        for valeur in MIGRATION._CHECK_NATURE_0010.split("(", 1)[1].rstrip(")").split(",")
    }

    assert declarees == set(NATURES_INCOHERENCE)
