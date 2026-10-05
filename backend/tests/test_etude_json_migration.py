"""Migrations de version du JSON d'étude — MET-07 (§5.4.3, `DATABASE.md` §8).

« Les JSON d'une version remplacée sont migrés **une fois**, par une migration de base, sans
perte des blocs issus de HubSpot ; aucun code ne lit ensuite l'ancienne version. » Les conversions
vivent donc dans les migrations — `0010` (v1 → v2), `0017` (v2 → v3) et `0020` (v3 → v4), des
instantanés que le paquet `schemas/etude_json` ne connaît pas — et c'est ici qu'elles sont
éprouvées : sur les formes réelles de payloads, en revalidant leur sortie avec le schéma courant.
Une base neuve qui rejouerait des lignes v1 les enchaîne : la chaîne complète est donc testée
aussi.

Les modules de migration sont chargés **par leur chemin** : leur nom commence par un chiffre et
n'est pas importable autrement.

Le `CHECK` des natures d'incohérence n'est pas vérifié ici : le job 5 de la CI compare chaque
liste fermée des modèles à la base migrée (`.github/scripts/migrations_postgres.py`).
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

from app.schemas.etude_json import SCHEMA_VERSION_COURANTE, payload_normalise, valider_payload
from tests.aides import charger_module

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


M0010 = charger_module(VERSIONS / "0010_json_etude_v2_incoherences_edition.py")
M0017 = charger_module(VERSIONS / "0017_json_etude_v3.py")
M0020 = charger_module(VERSIONS / "0020_json_etude_v4_sync_facultatif.py")

#: JSON d'étude v1 **tel que l'écrivait la première version publiée** (`28170fb`) : ni
#: `etude.type_contrat`, ni `etude.titre`, ni bloc `transaction`.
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

#: JSON d'étude v2 **sans** `type_contrat` ni `titre` : la forme que laissait `0010` sur une ligne
#: v1 initiale jamais réécrite depuis.
PAYLOAD_V2_SANS_IDENTITE: dict[str, Any] = M0010.convertir_v1_vers_v2(PAYLOAD_V1_INITIAL)

#: Dernière forme de la v2 : identité complète, frais fixés depuis la carte, phasage appliqué.
PAYLOAD_V2_COMPLET: dict[str, Any] = {
    **M0010.convertir_v1_vers_v2(PAYLOAD_V1_COMPLET),
    "frais_saisis": {"montant_frais_gestion": 1360.0, "montant_eco_participation": None},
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

PAYLOADS_V2 = [
    pytest.param(PAYLOAD_V2_SANS_IDENTITE, id="v2_sans_identite"),
    pytest.param(PAYLOAD_V2_COMPLET, id="v2_complete"),
]


def _vers_v3(payload: dict[str, Any], *, type_contrat: str = "CE", titre: str | None = "Site"):
    return M0017.convertir_v2_vers_v3(payload, type_contrat=type_contrat, titre=titre)


def _vers_courant(payload: dict[str, Any], **identite: Any) -> dict[str, Any]:
    """Payload v2 converti jusqu'à la version courante : `0017` puis `0020`."""
    return M0020.convertir_v3_vers_v4(_vers_v3(payload, **identite))


# --- Conversion v2 → v3 (`0017`) -----------------------------------------------------------


@pytest.mark.parametrize("payload", PAYLOADS_V2)
def test_met07_un_payload_v2_enchaine_est_valide_en_version_courante(
    payload: dict[str, Any],
) -> None:
    """La sortie des conversions est relisible par le schéma courant — sans autre traitement."""
    converti = _vers_courant(payload)

    modele = valider_payload(converti)

    assert converti["schema_version"] == SCHEMA_VERSION_COURANTE
    assert modele.schema_version == SCHEMA_VERSION_COURANTE


@pytest.mark.parametrize("titre", ["Refonte", None], ids=["avec_titre", "sans_titre"])
def test_l_identite_vient_de_la_ligne_etudes_y_compris_un_titre_nul(titre: str | None) -> None:
    """`type_contrat` et `titre` sont ceux de la ligne `etudes` — ce que le serveur réécrit à
    chaque écriture —, y compris par-dessus une valeur déjà présente : la base fait foi. Un
    titre nul reste nul (nom de transaction réduit à l'identifiant)."""
    modele = valider_payload(_vers_courant(PAYLOAD_V2_COMPLET, type_contrat="BC", titre=titre))

    assert modele.etude.type_contrat == "BC"
    assert modele.etude.titre == titre


@pytest.mark.parametrize("payload", PAYLOADS_V2)
def test_l_horodatage_de_synchronisation_change_de_nom_pas_de_valeur(
    payload: dict[str, Any],
) -> None:
    converti = _vers_v3(payload)

    assert converti["sync"] == {
        "synchronise_le": payload["sync"]["updated_at"],
        "source": payload["sync"]["source"],
    }


@pytest.mark.parametrize("payload", PAYLOADS_V2)
def test_met07_la_conversion_v3_ne_perd_aucun_bloc(payload: dict[str, Any]) -> None:
    """Rien d'autre que l'identité et le nom de l'horodatage ne bouge."""
    converti = _vers_v3(payload)

    for bloc in set(payload) - {"schema_version", "etude", "sync"}:
        assert converti[bloc] == payload[bloc], bloc


@pytest.mark.parametrize("payload", PAYLOADS_V2)
def test_le_downgrade_v3_est_sans_perte(payload: dict[str, Any]) -> None:
    """`downgrade` de `0017` : la v2 relit `type_contrat` et `titre`, seul l'horodatage reprend
    son ancien nom — l'aller-retour ne perd que ce que la base a rétabli."""
    retour = M0017.convertir_v3_vers_v2(_vers_v3(payload))

    attendu = copy.deepcopy(payload)
    attendu["etude"] = {**payload["etude"], "type_contrat": "CE", "titre": "Site"}
    assert retour == attendu


def test_les_conversions_ne_modifient_pas_le_payload_recu() -> None:
    """Fonctions **pures** : la migration lit une ligne et en écrit une autre, elle ne mute rien."""
    original = copy.deepcopy(PAYLOAD_V2_SANS_IDENTITE)

    M0017.convertir_v3_vers_v2(_vers_v3(PAYLOAD_V2_SANS_IDENTITE))

    assert original == PAYLOAD_V2_SANS_IDENTITE


# --- Conversion v3 → v4 (`0020`) -----------------------------------------------------------

#: Dernière forme de la v3 : la v2 complète convertie, bloc `sync` posé par une synchronisation.
PAYLOAD_V3_SYNCHRONISE: dict[str, Any] = _vers_v3(PAYLOAD_V2_COMPLET)

#: JSON v3 créé par l'admin avant toute synchronisation : `source = "admin"`, date de création.
PAYLOAD_V3_ADMIN: dict[str, Any] = {
    **_vers_v3(PAYLOAD_V2_SANS_IDENTITE),
    "sync": {"synchronise_le": "2026-09-01T08:00:00+00:00", "source": "admin"},
}


def test_met08_un_bloc_synchronise_ne_perd_que_sa_provenance() -> None:
    converti = M0020.convertir_v3_vers_v4(PAYLOAD_V3_SYNCHRONISE)

    assert converti["schema_version"] == SCHEMA_VERSION_COURANTE
    assert converti["sync"] == {"synchronise_le": PAYLOAD_V3_SYNCHRONISE["sync"]["synchronise_le"]}
    assert valider_payload(converti).sync is not None


def test_met08_un_json_admin_jamais_synchronise_perd_tout_son_bloc() -> None:
    """La date d'un bloc `source = "admin"` était celle de la création, pas d'une
    synchronisation : elle disparaît avec le bloc plutôt que de survivre comme fausse date."""
    converti = M0020.convertir_v3_vers_v4(PAYLOAD_V3_ADMIN)

    assert "sync" not in converti
    assert valider_payload(converti).sync is None
    assert "sync" not in payload_normalise(valider_payload(converti))


@pytest.mark.parametrize(
    "payload", [PAYLOAD_V3_SYNCHRONISE, PAYLOAD_V3_ADMIN], ids=["synchronise", "admin"]
)
def test_met07_la_conversion_v4_ne_perd_aucun_autre_bloc(payload: dict[str, Any]) -> None:
    converti = M0020.convertir_v3_vers_v4(payload)

    for bloc in set(payload) - {"schema_version", "sync"}:
        assert converti[bloc] == payload[bloc], bloc


def test_le_downgrade_v4_d_un_bloc_synchronise_est_sans_perte() -> None:
    retour = M0020.convertir_v4_vers_v3(
        M0020.convertir_v3_vers_v4(PAYLOAD_V3_SYNCHRONISE), cree_le="2026-01-01T00:00:00+00:00"
    )

    assert retour == PAYLOAD_V3_SYNCHRONISE


@pytest.mark.parametrize("bloc", ["absent", "nul"])
def test_le_downgrade_v4_sans_bloc_le_date_de_la_creation(bloc: str) -> None:
    """Sans bloc, la v3 reçoit ce qu'elle posait à un JSON créé par l'admin : `source = "admin"`
    et la date de création de la ligne. Un bloc nul est traité comme absent."""
    v4 = M0020.convertir_v3_vers_v4(PAYLOAD_V3_ADMIN)
    if bloc == "nul":
        v4["sync"] = None

    retour = M0020.convertir_v4_vers_v3(v4, cree_le="2026-09-01T08:00:00+00:00")

    assert retour == PAYLOAD_V3_ADMIN


def test_les_conversions_v4_ne_modifient_pas_le_payload_recu() -> None:
    original = copy.deepcopy(PAYLOAD_V3_ADMIN)
    v4 = M0020.convertir_v3_vers_v4(PAYLOAD_V3_ADMIN)
    v4_original = copy.deepcopy(v4)

    M0020.convertir_v4_vers_v3(v4, cree_le="2026-09-01T08:00:00+00:00")

    assert original == PAYLOAD_V3_ADMIN
    assert v4_original == v4


# --- Chaîne v1 → v2 → v3 → v4 (`0010`, `0017` puis `0020`) ---------------------------------


@pytest.mark.parametrize("payload", PAYLOADS_V1)
def test_met07_un_payload_v1_enchaine_est_valide_en_version_courante(
    payload: dict[str, Any],
) -> None:
    """Ce que fait `alembic upgrade head` d'une base qui porte encore des lignes v1."""
    modele = valider_payload(_vers_courant(M0010.convertir_v1_vers_v2(payload)))

    assert modele.schema_version == SCHEMA_VERSION_COURANTE


@pytest.mark.parametrize("payload", PAYLOADS_V1)
def test_met07_la_chaine_ne_perd_aucun_bloc_issu_de_hubspot(payload: dict[str, Any]) -> None:
    """« Sans perte des blocs issus de HubSpot » : montants, dates, personnes — et l'identité,
    reprise de la base."""
    normalise = payload_normalise(
        valider_payload(_vers_courant(M0010.convertir_v1_vers_v2(payload), titre="Refonte du site"))
    )

    for bloc in ("dates", "transaction"):
        for champ, attendu in payload.get(bloc, {}).items():
            assert normalise[bloc][champ] == attendu, f"{bloc}.{champ}"
    for champ, attendu in payload["etude"].items():
        assert normalise["etude"][champ] == attendu, f"etude.{champ}"
    assert [p["hubspot_contact_id"] for p in normalise["personnes"]["intervenants"]] == [
        p["hubspot_contact_id"] for p in payload["personnes"]["intervenants"]
    ]
    assert normalise["synthese"] == payload["synthese"]


@pytest.mark.parametrize("payload", PAYLOADS_V1)
def test_met07_la_v2_n_invente_ni_repartition_ni_retribution(payload: dict[str, Any]) -> None:
    """Les nouveautés de la v2 naissent **vides** : fabriquer une répartition de JEH ou un taux
    contractuel que personne n'a décidés serait pire que de les laisser à remplir."""
    normalise = payload_normalise(
        valider_payload(_vers_courant(M0010.convertir_v1_vers_v2(payload)))
    )

    assert all(phase["intervenants"] == [] for phase in normalise["phases"])
    assert normalise["totaux"]["jeh_par_intervenant"] == []
    assert all(p["taux_retribution"] is None for p in normalise["personnes"]["intervenants"])
    assert normalise["phasage"] == {"analyse_id": None, "applique_le": None, "fichier": None}
    assert normalise["transaction"]["total_signe_sans_frais"] is None


def test_la_v2_retire_le_bloc_taux_et_initialise_le_total_signe() -> None:
    """Décision §15.8, amendée le 2026-09-23 : les frais sont des **montants**, jamais des taux.
    Le bloc `taux` disparaît sans se convertir et `total_signe_sans_frais` naît vide."""
    v1_avec_taux = {
        **PAYLOAD_V1_COMPLET,
        "taux": {"frais_gestion": 0.05, "eco_participation": 0.01},
    }

    converti = M0010.convertir_v1_vers_v2(v1_avec_taux)

    assert "taux" not in converti
    assert converti["transaction"]["total_signe_sans_frais"] is None
    assert converti["transaction"]["montant_frais_gestion"] == 1360.0


def test_met06_les_champs_calcules_sont_recalcules_a_la_relecture() -> None:
    """MET-06 : un payload converti dont les totaux étaient faux est réparé par la relecture."""
    fausse = {**PAYLOAD_V1_COMPLET, "totaux": {"prix_total": 1.0, "nb_jeh_total": 99}}

    modele = valider_payload(_vers_courant(M0010.convertir_v1_vers_v2(fausse)))

    assert modele.totaux.prix_total == 1600.0
    assert modele.totaux.nb_jeh_total == 4


@pytest.mark.parametrize("payload", PAYLOADS_V1)
def test_le_downgrade_v2_rend_un_payload_v1_identique(payload: dict[str, Any]) -> None:
    """`downgrade` de `0010` : aller-retour sans perte pour tout ce qui existait en v1."""
    assert M0010.convertir_v2_vers_v1(M0010.convertir_v1_vers_v2(payload)) == payload


def test_le_downgrade_v2_perd_ce_que_la_v1_ne_sait_pas_porter() -> None:
    """Perte assumée et documentée : répartition des JEH, rétributions, analyse appliquée."""
    retour = M0010.convertir_v2_vers_v1(PAYLOAD_V2_COMPLET)

    assert retour["schema_version"] == 1
    assert "phasage" not in retour
    assert "total_signe_sans_frais" not in retour["transaction"]
    assert retour["taux"] == {"frais_gestion": None, "eco_participation": None}
    assert "intervenants" not in retour["phases"][0]
    assert retour["personnes"]["intervenants"] == [{"hubspot_contact_id": "C-2"}]
