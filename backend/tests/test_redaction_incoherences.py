"""Rédaction des incohérences : l'écart côte à côte (ETIC Docs / HubSpot), puis quoi faire."""

from __future__ import annotations

from typing import Any

import pytest

from app.services.redaction_incoherences import rediger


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
