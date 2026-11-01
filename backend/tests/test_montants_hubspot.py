"""Montants de l'étude écrits dans HubSpot — seul stockage des montants (cahier §15.39).

Deux gestes écrivent dans la transaction : la fixation des frais (`test_frais.py`) et
l'**alignement des montants**, correction proposée par la carte quand le phasage ou le montant ne
concordent plus avec HubSpot. Ce module couvre le second, et le calcul commun aux deux.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import Incoherence
from app.schemas.etude_json import valider_payload
from app.services import audit, montants_hubspot
from tests.aides import evenements_audit
from tests.conftest import CHEMIN_CARTE_CONTEXTE, CHEMIN_CARTE_CORRIGER
from tests.phasage_exemples import MONTANTS_CONCORDANTS


def _modele(transaction: dict[str, Any], phases: list[dict[str, Any]] | None = None):
    return valider_payload(
        {
            "schema_version": 5,
            "etude": {
                "numero": "0421",
                "hubspot_deal_id": "DEAL-0421",
                "type_contrat": "CE",
                "titre": "Site",
            },
            "transaction": transaction,
            "phases": phases or [],
        }
    )


def _phases(*jeh: int, prix: float = 410.0) -> list[dict[str, Any]]:
    return [
        {"numero": i + 1, "titre": f"Phase {i + 1}", "nb_jeh": n, "prix_jeh": prix}
        for i, n in enumerate(jeh)
    ]


# --- Ce qu'il faut écrire -------------------------------------------------------------------


def test_les_frais_s_ecrivent_avec_le_montant_recalcule_sur_le_total_signe() -> None:
    modele = _modele({"total_signe_sans_frais": 12300.0}, _phases(10, 20))

    ecriture = montants_hubspot.ecriture_frais(
        modele, {"montant_frais_gestion": 1360.0, "montant_eco_participation": 130.0}
    )

    assert ecriture == {"frais_de_gestion": 1360.0, "eco_participation": 130.0, "amount": 13790.0}


def test_sans_total_signe_le_prix_des_phases_le_remplace_et_s_ecrit() -> None:
    """La transaction redevient complète : total signé et montant partent avec les frais."""
    modele = _modele({}, _phases(10, 20))

    ecriture = montants_hubspot.ecriture_frais(
        modele, {"montant_frais_gestion": 100.0, "montant_eco_participation": 0.0}
    )

    assert ecriture == {
        "frais_de_gestion": 100.0,
        "eco_participation": 0.0,
        "total_signe_sans_frais": 12300.0,
        "amount": 12400.0,
    }


def test_sans_prix_connu_le_montant_n_est_pas_touche() -> None:
    ecriture = montants_hubspot.ecriture_frais(
        _modele({}), {"montant_frais_gestion": 100.0, "montant_eco_participation": 5.0}
    )

    assert ecriture == {"frais_de_gestion": 100.0, "eco_participation": 5.0}


def test_l_alignement_reporte_prix_jeh_et_montant_du_phasage() -> None:
    transaction = {
        "montant": 13790.0,
        "total_signe_sans_frais": 12300.0,
        "montant_frais_gestion": 1360.0,
        "montant_eco_participation": 130.0,
    }
    modele = _modele(transaction, _phases(10, 20, 5))

    ecriture = montants_hubspot.ecriture_alignement(modele, {"nombre_de_jeh": "30"})

    assert ecriture == {"nombre_de_jeh": 35, "total_signe_sans_frais": 14350.0, "amount": 15840.0}


def test_l_alignement_garde_un_total_signe_juste_au_centime_pres() -> None:
    """3 JEH à 333,33 € pour 1000 € signés : l'écart est l'arrondi du prix, pas une erreur —
    seul le montant faux part dans HubSpot."""
    transaction = {
        "montant": 900.0,
        "total_signe_sans_frais": 1000.0,
        "montant_frais_gestion": 100.0,
        "montant_eco_participation": 0.0,
    }
    modele = _modele(transaction, _phases(3, prix=333.33))

    ecriture = montants_hubspot.ecriture_alignement(modele, {"nombre_de_jeh": "3"})

    assert ecriture == {"amount": 1100.0}


def test_l_alignement_n_ecrit_pas_ce_que_hubspot_ne_porte_pas() -> None:
    """Comme PHA-04, une valeur absente de HubSpot n'est pas comparée : seul le montant faux,
    que le bouton annonce, part dans la transaction."""
    transaction = {
        "montant": 14000.0,
        "total_signe_sans_frais": 12300.0,
        "montant_frais_gestion": 1360.0,
        "montant_eco_participation": 130.0,
    }

    ecriture = montants_hubspot.ecriture_alignement(_modele(transaction, _phases(10, 20)), {})

    assert ecriture == {"amount": 13790.0}


def test_une_etude_concordante_n_a_rien_a_aligner() -> None:
    transaction = {
        "montant": 13790.0,
        "total_signe_sans_frais": 12300.0,
        "montant_frais_gestion": 1360.0,
        "montant_eco_participation": 130.0,
    }

    assert (
        montants_hubspot.ecriture_alignement(
            _modele(transaction, _phases(10, 20)), {"nombre_de_jeh": "30"}
        )
        == {}
    )


# --- Le bouton de la carte -------------------------------------------------------------------


def _incoherence(nature: str, controles: dict[str, Any]) -> Incoherence:
    return Incoherence(
        nature=nature,
        hubspot_deal_id="DEAL-0421",
        details={"numero": "0421", "controles": list(controles), "valeurs": controles},
    )


def test_le_libelle_dit_ce_qui_part_dans_hubspot() -> None:
    phasage = _incoherence(
        "phasage_incoherent",
        {
            "total_jeh": {"etic_docs": 35, "hubspot": 30.0},
            "prix_total": {"etic_docs": 14350.0, "hubspot": 12300.0},
        },
    )

    libelle = montants_hubspot.libelle_alignement([phasage])

    assert libelle is not None
    assert libelle.startswith("Reporter le phasage dans HubSpot (14")
    assert "35 JEH) et recalculer le montant" in libelle


def test_un_phasage_incoherent_pour_un_intervenant_ne_propose_rien() -> None:
    """Réécrire un montant ne règle ni un intervenant non associé ni une répartition."""
    phasage = _incoherence(
        "phasage_incoherent", {"intervenant_non_associe": {"etic_docs": ["7"], "hubspot": None}}
    )

    assert montants_hubspot.libelle_alignement([phasage]) is None


# --- De bout en bout, par la carte -----------------------------------------------------------


@pytest.fixture
def etude_en_ecart(
    client,
    entetes_manage,
    make_etude,
    transaction_hubspot_modifiable,
    contacts_hubspot,
    liaison_carte,
):
    """Une étude dont on a ajouté une phase de 5 JEH dans ETIC Docs : HubSpot vend encore
    30 JEH pour 12 300 €. Rend l'étude et les écritures reçues par HubSpot."""
    contacts_hubspot()
    ecritures = transaction_hubspot_modifiable({**MONTANTS_CONCORDANTS, "nombre_de_jeh": "30"})
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    lu = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage).json()
    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        headers=entetes_manage,
        json={
            "payload": {**lu["payload"], "phases": _phases(10, 20, 5)},
            "confirmation": True,
            "updated_at_lu": lu["updated_at"],
        },
    )
    assert reponse.status_code == 200, reponse.text
    return etude, ecritures


def _ouvertes(db: Session) -> set[str]:
    db.expire_all()
    return {i.nature for i in db.query(Incoherence).filter(Incoherence.levee_at.is_(None))}


def test_la_carte_reporte_le_phasage_dans_hubspot_et_leve_l_incoherence(
    requete_carte, entetes_write, etude_en_ecart, db: Session
) -> None:
    etude, ecritures = etude_en_ecart
    assert _ouvertes(db) == {"phasage_incoherent"}
    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    assert "Reporter le phasage dans HubSpot" in contexte["correction"]["libelle"]

    reponse = requete_carte(
        CHEMIN_CARTE_CORRIGER,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert ecritures == [
        {"nombre_de_jeh": "35", "total_signe_sans_frais": "14350", "amount": "15840"}
    ]
    assert _ouvertes(db) == set()
    assert reponse.json()["correction"] is None
    (entree,) = evenements_audit(db, action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS)
    assert entree.details["hubspot_avant"] == {
        "nombre_de_jeh": 30.0,
        "total_signe_sans_frais": 12300.0,
        "amount": 13790.0,
    }


def test_un_montant_faux_dans_hubspot_se_recalcule_depuis_la_carte(
    requete_carte,
    entetes_write,
    make_etude,
    transaction_hubspot_modifiable,
    contacts_hubspot,
    liaison_carte,
    db: Session,
) -> None:
    contacts_hubspot()
    ecritures = transaction_hubspot_modifiable({**MONTANTS_CONCORDANTS, "amount": "14000"})
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    requete_carte(
        "/api/v1/carte/resynchroniser",
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )
    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    assert contexte["correction"]["libelle"].startswith("Corriger le montant dans HubSpot")

    reponse = requete_carte(
        CHEMIN_CARTE_CORRIGER,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert ecritures == [{"amount": "13790"}]
    assert _ouvertes(db) == set()
