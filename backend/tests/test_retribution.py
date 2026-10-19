"""Rétribution des intervenants fixée depuis la carte — GEN-08, HUB-12 (cahier §5.5).

La fenêtre « Rétribution » de « Gestion intervenants » règle le taux de chaque intervenant, sur le
modèle des frais (`test_frais.py`) : lecture à l'ouverture, confirmation, chacune précédée d'une
resynchronisation (MET-10). C'est la seule voie d'écriture du taux hors de l'édition libre du
JSON (MET-17). Un document qui imprime le taux le lit : son refus sans taux est éprouvé dans
`test_generation.py`.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.services import audit
from tests.aides import erreur, evenements_audit

CHEMIN_LECTURE = "/api/v1/carte/retribution/lecture"
CHEMIN_CONFIRMATION = "/api/v1/carte/retribution"

INTERVENANT = "C-INTERVENANT"
AUTRE = "C-AUTRE"
SIGNATAIRE = "C-SIGNATAIRE"

CONTACTS: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (
    (INTERVENANT, ("Intervenant.e",), {"firstname": "Jeanne", "lastname": "Martin"}),
    (AUTRE, ("Intervenant.e",), {"firstname": "Paul", "lastname": "Second"}),
    (SIGNATAIRE, ("Signataire",), {"firstname": "Paul", "lastname": "Durand"}),
)


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture(autouse=True)
def _hubspot(transaction_hubspot, contacts_hubspot) -> None:
    """Deux intervenants et un signataire associés à la transaction : la resynchronisation qui
    précède chaque action les porte dans le bloc Personnes."""
    transaction_hubspot()
    contacts_hubspot(CONTACTS)


def _lire(requete_carte, entetes, etude):
    return requete_carte(
        CHEMIN_LECTURE, corps={"hubspot_deal_id": etude.hubspot_deal_id}, entetes_droits=entetes
    )


def _fixer(
    requete_carte, entetes, etude, taux_pourcent: int, contact: str = INTERVENANT, **corps: Any
):
    return requete_carte(
        CHEMIN_CONFIRMATION,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "taux": [{"hubspot_contact_id": contact, "taux_pourcent": taux_pourcent}],
            "confirmation": True,
            **corps,
        },
        entetes_droits=entetes,
    )


def _taux_du_json(client, entetes_manage, etude) -> dict[str, float | None]:
    payload = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()[
        "payload"
    ]
    return {
        ligne["hubspot_contact_id"]: ligne["taux_retribution"]
        for ligne in payload["personnes"]["intervenants"]
    }


def _refus(reponse, statut: int) -> str:
    assert reponse.status_code == statut, reponse.text
    return erreur(reponse)["details"]["errors"][0]["type"]


# --- Lecture ----------------------------------------------------------------------------


def test_la_fenetre_sert_un_taux_par_intervenant_de_l_etude(
    requete_carte, liaison_carte, entetes_write, etude
):
    """« fenêtre « Rétribution » → un contrôle par intervenant de l'étude », seuils servis."""
    reponse = _lire(requete_carte, entetes_write, etude)

    assert reponse.status_code == 200, reponse.text
    fenetre = reponse.json()
    assert {ligne["hubspot_contact_id"] for ligne in fenetre["taux"]} == {INTERVENANT, AUTRE}
    assert all(ligne["taux_pourcent"] is None for ligne in fenetre["taux"])
    assert fenetre["pas_pourcent"] == 1
    assert (fenetre["seuil_usuel_min_pourcent"], fenetre["seuil_usuel_max_pourcent"]) == (50, 60)


def test_un_lecteur_n_ouvre_pas_la_fenetre(requete_carte, liaison_carte, entetes_read, etude):
    """Comme les frais : la fenêtre est une écriture (AUTH-06), sa lecture comprise — elle
    resynchronise (MET-10)."""
    reponse = _lire(requete_carte, entetes_read, etude)

    assert reponse.status_code == 403, reponse.text


# --- Confirmation -----------------------------------------------------------------------


def test_un_taux_de_45_pourcent_est_accepte_et_signale_comme_inhabituel(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    """« 45 % → avertissement, enregistrement possible » : le serveur accepte et journalise."""
    reponse = _fixer(requete_carte, entetes_write, etude, 45)

    assert reponse.status_code == 200, reponse.text
    fenetre = reponse.json()
    ligne = next(t for t in fenetre["taux"] if t["hubspot_contact_id"] == INTERVENANT)
    assert ligne["taux_pourcent"] == 45
    assert ligne["inhabituel"] is True
    assert fenetre["message_inhabituel"]
    entree = evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)[-1]
    assert entree.details["inhabituels"] == [INTERVENANT]
    assert entree.details["taux_pourcent"] == {INTERVENANT: 45}


def test_un_taux_usuel_n_est_pas_signale(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    fenetre = _fixer(requete_carte, entetes_write, etude, 55).json()

    ligne = next(t for t in fenetre["taux"] if t["hubspot_contact_id"] == INTERVENANT)
    assert ligne["inhabituel"] is False
    entree = evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)[-1]
    assert entree.details["inhabituels"] == []


def test_les_taux_confirmes_sont_ecrits_dans_le_json_et_preremplis_ensuite(
    client, entetes_manage, requete_carte, liaison_carte, entetes_write, etude
):
    """« taux enregistrés et pré-remplis à la réouverture » (§5.4.1, bloc Personnes)."""
    _fixer(requete_carte, entetes_write, etude, 55)

    assert _taux_du_json(client, entetes_manage, etude)[INTERVENANT] == 0.55
    fenetre = _lire(requete_carte, entetes_write, etude).json()
    ligne = next(t for t in fenetre["taux"] if t["hubspot_contact_id"] == INTERVENANT)
    assert ligne["taux_pourcent"] == 55


def test_sans_confirmation_rien_n_est_enregistre(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    reponse = _fixer(requete_carte, entetes_write, etude, 55, confirmation=False)

    assert _refus(reponse, 422) == "confirmation_requise"
    assert not evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)


def test_un_taux_pour_un_contact_qui_n_est_pas_intervenant_est_refuse(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    reponse = _fixer(requete_carte, entetes_write, etude, 55, contact=SIGNATAIRE)

    assert _refus(reponse, 422) == "intervenant_hors_etude"
    assert not evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)


def test_la_confirmation_n_ecrit_que_les_taux_et_ne_touche_pas_aux_autres_blocs(
    client, entetes_manage, requete_carte, liaison_carte, entetes_write, etude
):
    """Écriture chirurgicale : un intervenant omis garde son taux, les clients restent."""
    _fixer(requete_carte, entetes_write, etude, 60, contact=AUTRE)

    _fixer(requete_carte, entetes_write, etude, 55, contact=INTERVENANT)

    assert _taux_du_json(client, entetes_manage, etude) == {INTERVENANT: 0.55, AUTRE: 0.6}
    payload = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()[
        "payload"
    ]
    assert payload["personnes"]["clients"] == []
