"""Rédaction des incohérences : l'écart côte à côte (ETIC Docs / HubSpot), puis quoi faire."""

from __future__ import annotations

from typing import Any

import pytest

from app.integrations.hubspot import ContactAssocie
from app.services.coherence_json import controles_phasage_en_echec
from app.services.redaction_incoherences import rediger, rediger_ecart


def _lignes(nature: str, details: dict[str, Any], **kwargs: Any) -> list[tuple[str, str, str]]:
    return [
        (ligne.libelle, ligne.etic_docs, ligne.hubspot)
        for ligne in rediger(nature, details, **kwargs).comparaison
    ]


def test_type_contradictoire_montre_les_deux_types() -> None:
    details = {"type_en_base": "CE", "type_hubspot": "CC", "dealname": "4117 - Leobotics"}

    assert _lignes("type_contradictoire", details) == [
        ("Type de contrat", "Convention d'étude", "Convention cadre")
    ]
    assert rediger("type_contradictoire", details).message == (
        "Si HubSpot est juste, alignez l'étude depuis la carte HubSpot ; sinon, corrigez le "
        "type de contrat dans HubSpot."
    )


@pytest.mark.parametrize(
    ("nature", "details", "attendu"),
    [
        (
            "type_contradictoire",
            {"type_en_base": "CE", "type_hubspot": None, "raison": "invalid_contract_type"},
            [("Type de contrat", "Convention d'étude", "Non renseigné")],
        ),
        (
            "type_contradictoire",
            {
                "type_en_base": "CE",
                "type_hubspot": "BC",
                "raison": "contract_type_mismatch",
                "dealname": "4117 - Leobotics",
            },
            [
                ("Type de contrat", "Convention d'étude", "Bon de commande"),
                ("Nom de la transaction", "—", "4117 - Leobotics"),
            ],
        ),
        (
            "numero_divergent",
            {"numero_en_base": "4117", "numero_derive": "4118", "dealname": "4118 - X"},
            [("Identifiant", "4117", "4118")],
        ),
        (
            "numero_divergent",
            {"numero_en_base": "4117", "raison": "invalid_deal_name", "dealname": "Leobotics"},
            [
                ("Identifiant", "4117", "Illisible dans le nom"),
                ("Nom de la transaction", "—", "Leobotics"),
            ],
        ),
        (
            "identifiant_en_double",
            {"numero": "4117", "dealname": "4117 - Y", "hubspot_deal_id_detenteur": "123"},
            [("Identifiant 4117", "Étude de la transaction 123", "Revendiqué par « 4117 - Y »")],
        ),
        (
            "transaction_introuvable",
            {"numero": "4117", "raison": "fusionnee", "hubspot_deal_id_survivant": "789"},
            [("Transaction", "DEAL-1", "Fusionnée dans 789")],
        ),
        (
            "json_divergent",
            {
                "champs": ["dates.signature", "personnes.clients"],
                "valeurs": {
                    "dates.signature": {"etic_docs": "2026-02-02", "hubspot": None},
                    "personnes.clients": {"etic_docs": ["1"], "hubspot": ["2"]},
                },
            },
            [
                ("Date de signature", "02/02/2026", "Non renseigné"),
                ("Clients", "1 contact", "1 contact (pas les mêmes)"),
            ],
        ),
        (
            "phasage_incoherent",
            {
                "controles": ["total_jeh", "intervenant_non_associe"],
                "valeurs": {
                    "total_jeh": {"etic_docs": 12, "hubspot": 13.0},
                    "intervenant_non_associe": {"etic_docs": ["7", "8"], "hubspot": None},
                },
            },
            [
                ("Nombre total de JEH", "12", "13"),
                ("Intervenants des phases", "2 contacts", "Non associés à la transaction"),
            ],
        ),
    ],
)
def test_chaque_nature_se_lit_cote_a_cote(
    nature: str, details: dict[str, Any], attendu: list[tuple[str, str, str]]
) -> None:
    assert _lignes(nature, details, hubspot_deal_id="DEAL-1") == attendu
    assert rediger(nature, details).message


def test_un_episode_consigne_sans_valeurs_ne_les_invente_pas() -> None:
    """Un écart de JSON consigné sans ses valeurs nomme le champ, sans rien affirmer."""
    assert _lignes("json_divergent", {"champs": ["transaction.montant"]}) == [
        ("Montant de la transaction", "—", "—")
    ]


# --- Répartition des JEH d'une phase (§5.6, 2026-10-04) -----------------------------------

#: Transaction sans propriété à comparer, un seul intervenant associé : seule la répartition
#: peut échouer.
INTERVENANT = [ContactAssocie(contact_id="C-2", libelles=("Intervenant.e",))]


def _phase(numero: int, nb_jeh: int, *repartition: tuple[str, int]) -> dict[str, Any]:
    return {
        "numero": numero,
        "nb_jeh": nb_jeh,
        "intervenants": [{"hubspot_contact_id": c, "nb_jeh": jeh} for c, jeh in repartition],
    }


def test_la_repartition_est_un_controle_de_phasage_que_l_analyse_lit_tel_quel() -> None:
    """La même règle sert à l'analyse (PHA-04 : l'écart la met en attente) et au JSON persisté
    (MET-17) : `controles_phasage_en_echec` est leur source commune. Les valeurs ont la forme
    des écarts que l'admin et la carte affichent : une phrase par phase côté ETIC Docs, et une
    chaîne côté HubSpot — `None` s'y lirait « aucun contact ne correspond »."""
    payload = {
        "phases": [
            _phase(1, 8, ("C-2", 8)),
            _phase(2, 10, ("C-2", 4)),
            _phase(3, 6, ("C-2", 3), ("C-2", 3)),
            _phase(4, 5),
        ]
    }

    echecs = controles_phasage_en_echec(payload, {}, INTERVENANT)

    assert list(echecs) == ["repartition_jeh_phase"]
    assert echecs["repartition_jeh_phase"]["etic_docs"] == [
        "Phase 2 : 4 JEH répartis sur 10",
        "Phase 3 : intervenant cité plusieurs fois",
    ]
    assert echecs["repartition_jeh_phase"]["hubspot"] == "—"


def test_la_repartition_se_redige_une_ligne_par_phase_sans_renvoyer_a_hubspot() -> None:
    payload = {"phases": [_phase(1, 10, ("C-2", 4)), _phase(2, 6, ("C-2", 3), ("C-2", 3))]}
    details = {
        "controles": ["repartition_jeh_phase"],
        "valeurs": controles_phasage_en_echec(payload, {}, INTERVENANT),
    }

    assert _lignes("phasage_incoherent", details) == [
        ("Répartition des JEH d'une phase", "Phase 1 : 4 JEH répartis sur 10", "—"),
        ("Répartition des JEH d'une phase", "Phase 2 : intervenant cité plusieurs fois", "—"),
    ]
    assert rediger("phasage_incoherent", details).message == "Reprenez le phasage de l'étude."


def test_avec_un_autre_controle_la_consigne_renvoie_aussi_a_hubspot() -> None:
    details = {
        "controles": ["total_jeh", "repartition_jeh_phase"],
        "valeurs": {"total_jeh": {"etic_docs": 12, "hubspot": 13.0}},
    }

    assert _lignes("phasage_incoherent", details)[1] == (
        "Répartition des JEH d'une phase",
        "—",
        "—",
    )
    assert "HubSpot" in rediger("phasage_incoherent", details).message


@pytest.mark.parametrize(
    ("ecart", "valeurs", "attendu"),
    [
        (
            "aucun_intervenant",
            {"etic_docs": None, "hubspot": None},
            (
                "Phases sans intervenant",
                "Aucun contact associé avec le libellé « Intervenant.e »",
            ),
        ),
        (
            "repartition_a_saisir",
            {"etic_docs": "a_saisir", "hubspot": 2},
            ("À saisir", "2 intervenants"),
        ),
        (
            "repartition_a_saisir",
            {"etic_docs": "contact_desassocie", "hubspot": 3},
            (
                "À revoir : elle donne des JEH à un contact qui n'est plus intervenant",
                "3 intervenants",
            ),
        ),
        (
            "repartition_a_saisir",
            {"etic_docs": "phases_modifiees", "hubspot": 2},
            ("À revoir : les JEH des phases ont changé depuis la saisie", "2 intervenants"),
        ),
        (
            "prix_jeh_indetermine",
            {"etic_docs": None, "hubspot": None},
            ("Absent du phasage", "Nombre de JEH, montant ou frais non renseignés"),
        ),
        ("total_jeh", {"etic_docs": 12, "hubspot": 10.0}, ("12", "10")),
        (
            "prix_total",
            {"etic_docs": 4000, "hubspot": None},
            ("4\u202f000,00\xa0€", "Non renseigné"),
        ),
        (
            "repartition_jeh_phase",
            {"etic_docs": ["Phase 1 : 8 JEH répartis sur 10"], "hubspot": "—", "phases": []},
            ("Phase 1 : 8 JEH répartis sur 10", "—"),
        ),
    ],
)
def test_un_ecart_d_analyse_arrive_redige_des_deux_cotes(
    ecart: str, valeurs: dict[str, Any], attendu: tuple[str, str]
) -> None:
    """Admin et carte affichent ces deux textes tels quels : un écart du complément arrive
    rédigé du contrôle, un total se lit comme dans l'incohérence."""
    ligne = rediger_ecart(ecart, valeurs)
    assert (ligne.etic_docs, ligne.hubspot) == attendu
