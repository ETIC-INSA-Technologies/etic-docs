"""Acompte et type de client depuis l'onglet Trésorerie de la carte (GEN-18, GEN-14).

Les mêmes choix que les fenêtres de la génération, sans type de document : la lecture propose
ce que la fenêtre proposerait, l'écriture passe par la même resynchronisation et le même
chemin journalisé (`services/acompte_client.py`).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import EtudeJson
from app.services import audit, parametres
from tests.aides import erreur, evenements_audit

LECTURE = "/api/v1/carte/acompte-client/lecture"
ACOMPTE = "/api/v1/carte/acompte"
TYPE_CLIENT = "/api/v1/carte/type-client"


@pytest.fixture(autouse=True)
def _sources(transaction_hubspot, contacts_hubspot, officiers_annuaire) -> None:
    transaction_hubspot()
    contacts_hubspot(())
    officiers_annuaire()


@pytest.fixture
def sans_entreprise(entreprise_hubspot, definitions_hubspot) -> None:
    entreprise_hubspot()
    definitions_hubspot("companies", {"name": "siret"})


@pytest.fixture
def avec_entreprise(entreprise_hubspot, definitions_hubspot) -> None:
    entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
    definitions_hubspot("companies", {"name": "siret"})


def _envoyer(requete_carte, entetes, chemin: str, etude, **champs: Any):
    return requete_carte(
        chemin, corps={"hubspot_deal_id": etude.hubspot_deal_id, **champs}, entetes_droits=entetes
    )


@pytest.mark.usefixtures("sans_entreprise")
def test_gen18_la_tresorerie_propose_l_acompte_par_defaut_et_le_type_deduit(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    """Rien d'enregistré : l'acompte actif au pourcentage des Paramètres, sans montant
    (aucun JSON), et particulier faute d'entreprise associée."""
    reponse = _envoyer(requete_carte, entetes_write, LECTURE, etude)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["acompte"] == {
        "sorte": "acompte",
        "actif": True,
        "pourcentage": parametres.pourcentage_acompte_defaut(db),
        "enregistre": False,
        "montants": None,
        "sans_montants": (
            "Montant total de l'étude inconnu : appliquez l'analyse d'un document, ou fixez "
            "les frais."
        ),
    }
    assert corps["type_client"] == {
        "sorte": "type_client",
        "type_client": "particulier",
        "enregistre": False,
    }


@pytest.mark.usefixtures("avec_entreprise")
def test_gen14_la_tresorerie_deduit_entreprise_d_une_entreprise_associee(
    requete_carte, liaison_carte, entetes_write, etude
):
    reponse = _envoyer(requete_carte, entetes_write, LECTURE, etude)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["type_client"]["type_client"] == "entreprise"


@pytest.mark.usefixtures("sans_entreprise")
def test_gen18_la_tresorerie_enregistre_l_acompte_sans_type_de_document(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    reponse = _envoyer(requete_carte, entetes_write, ACOMPTE, etude, actif=False, pourcentage=40)

    assert reponse.status_code == 200, reponse.text
    acompte = reponse.json()["acompte"]
    assert (acompte["actif"], acompte["pourcentage"], acompte["enregistre"]) == (False, 40, True)
    db.expire_all()
    assert db.get(EtudeJson, etude.id).payload["acompte"] == {"actif": False, "pourcentage": 40}
    (entree,) = evenements_audit(db, action=audit.ACTION_ACOMPTE_CONFIRMATION)
    assert entree.details["type_code"] is None


@pytest.mark.usefixtures("sans_entreprise")
def test_gen14_la_tresorerie_enregistre_le_type_de_client_puis_le_relit(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    reponse = _envoyer(requete_carte, entetes_write, TYPE_CLIENT, etude, type_client="entreprise")
    relu = _envoyer(requete_carte, entetes_write, LECTURE, etude)

    assert reponse.status_code == 200, reponse.text
    attendu = {"sorte": "type_client", "type_client": "entreprise", "enregistre": True}
    assert reponse.json()["type_client"] == attendu
    assert relu.json()["type_client"] == attendu
    (entree,) = evenements_audit(db, action=audit.ACTION_TYPE_CLIENT_CONFIRMATION)
    assert (entree.details["type_code"], entree.details["type_client"]) == (None, "entreprise")


@pytest.mark.usefixtures("sans_entreprise")
def test_gen18_la_tresorerie_refuse_un_acompte_hors_plage(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    reponse = _envoyer(requete_carte, entetes_write, ACOMPTE, etude, actif=True, pourcentage=0.5)

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"][-1] == "pourcentage"
    db.expire_all()
    assert db.get(EtudeJson, etude.id) is None


@pytest.mark.parametrize(
    ("chemin", "champs"),
    [
        (LECTURE, {}),
        (ACOMPTE, {"actif": True, "pourcentage": 30}),
        (TYPE_CLIENT, {"type_client": "entreprise"}),
    ],
)
def test_gen18_un_read_n_accede_pas_a_l_acompte_ni_au_type_de_client(
    requete_carte, liaison_carte, entetes_read, etude, chemin, champs, db: Session
):
    reponse = _envoyer(requete_carte, entetes_read, chemin, etude, **champs)

    assert reponse.status_code == 403, reponse.text
    db.expire_all()
    assert db.get(EtudeJson, etude.id) is None
