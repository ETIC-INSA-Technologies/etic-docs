"""Synthèse d'une convention cadre saisie à sa génération — GEN-20 (§15.33).

Critères d'acceptation : « CC dont le template imprime description et objectifs → la fenêtre les
demande, avec ses consignes ; enregistrés, ils sont écrits dans le JSON — un objectif par ligne —
et pré-remplissent la génération suivante ; non enregistrés, la donnée manquante renvoie à la
fenêtre, pas au phasage ; une CE n'est pas concernée ».

Sur le dispositif de `test_generation.py` (HubSpot mocké en HTTP, services Google simulés).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core import libelles
from app.core.constants import ORIGINE_DONNEE_PHASAGE, ORIGINE_DONNEE_SYNTHESE_CC
from app.models import Balise, EtudeJson
from app.schemas.etude_json import EtudeJsonV7
from app.schemas.etude_json.v7 import Synthese
from app.services import audit
from app.services.generation import demandes
from tests.aides import erreur, evenements_audit, rattacher_balise
from tests.aides_generation import RACINE_DRIVE

SIMULATION = "/api/v1/generation/simulation"
GENERATION = "/api/v1/generation"
ENREGISTREMENT = "/api/v1/generation/synthese-cc"
CHEMIN_CARTE = "/api/v1/carte/generation/synthese-cc"

DESCRIPTION = "Accompagner la cliente dans la modernisation de ses outils numériques."
OBJECTIFS = ["Auditer l'existant", "Prototyper de nouveaux outils"]


@pytest.fixture(autouse=True)
def _sources(transaction_hubspot, contacts_hubspot, officiers_annuaire, docs_slides_simule):
    transaction_hubspot(type_contrat="CC")
    contacts_hubspot(())
    officiers_annuaire()


@pytest.fixture
def cc(make_etude):
    return make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CC")


def _type_avec(db: Session, type_reference, drive_simule, code: str, texte: str):
    type_document = type_reference(
        code,
        template_drive_file_id=drive_simule.deposer_template(
            f"Modèle {code}", racine=RACINE_DRIVE, texte=texte
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    rattacher_balise(db, type_document, "description", "synthese.description")
    rattacher_balise(db, type_document, "objectifs", "synthese.objectifs")
    return type_document


@pytest.fixture
def type_cc(db: Session, type_reference, drive_simule):
    return _type_avec(
        db,
        type_reference,
        drive_simule,
        "CC",
        "Convention cadre {{numero}}. Objet : {{description}} Objectifs : {{objectifs}}",
    )


def _corps(etude, type_document, **champs: Any) -> dict[str, Any]:
    return {"etude_id": etude.id, "type_document_id": type_document.id, **champs}


def _apercu(client, entetes, etude, type_document) -> dict[str, Any]:
    reponse = client.post(SIMULATION, headers=entetes, json=_corps(etude, type_document))
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _demandes(apercu: dict[str, Any]) -> list[dict[str, Any]]:
    return [d for d in apercu["demandes"] if d["sorte"] == "synthese_cc"]


# --- La demande, lue dans le JSON ------------------------------------------------------------


@pytest.mark.parametrize(
    ("description", "objectifs", "attendue"),
    [
        # Une synthèse à moitié écrite (édition du JSON, MET-17) n'est pas « enregistrée » : la
        # balise qui manque refuse encore la génération.
        ("Moderniser\n", None, ("Moderniser", (), False)),
        (None, "Auditer", (None, ("Auditer",), False)),
        # Complète : espaces retirés, lignes vides écartées.
        (" Moderniser ", "Auditer le besoin\n\nPrototyper", None),
    ],
)
def test_gen20_la_demande_relit_la_synthese_du_json(description, objectifs, attendue):
    modele = EtudeJsonV7.model_construct(
        synthese=Synthese(description=description, objectifs=objectifs)
    )
    balises = [Balise(cle="objectifs", source="synthese.objectifs")]

    (demande,) = demandes.demande_synthese_cc(
        modele, type_contrat="CC", cles_template=["objectifs"], balises=balises
    )

    if attendue is None:
        attendue = ("Moderniser", ("Auditer le besoin", "Prototyper"), True)
    assert (demande.description, demande.objectifs, demande.enregistre) == attendue
    assert (
        demandes.demande_synthese_cc(
            modele, type_contrat="CE", cles_template=["objectifs"], balises=balises
        )
        == ()
    )


# --- Aperçu ----------------------------------------------------------------------------------


def test_gen20_une_cc_demande_sa_synthese_et_la_donnee_manquante_renvoie_a_la_fenetre(
    client, entetes_manage, cc, type_cc
):
    apercu = _apercu(client, entetes_manage, cc, type_cc)

    assert _demandes(apercu) == [
        {
            "sorte": "synthese_cc",
            "description": None,
            "objectifs": [],
            "enregistre": False,
            "consignes": list(libelles.CONSIGNES_SYNTHESE_CC),
        }
    ]
    manquantes = {m["cle"]: m for m in apercu["donnees_manquantes"]}
    assert set(manquantes) == {"description", "objectifs"}
    assert {m["origine"] for m in manquantes.values()} == {ORIGINE_DONNEE_SYNTHESE_CC}
    assert "fenêtre de génération" in manquantes["description"]["message"]


def test_gen20_une_ce_ne_demande_rien_et_garde_le_phasage_pour_origine(
    client, entetes_manage, make_etude, transaction_hubspot, type_reference, drive_simule, db
):
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    type_ce = _type_avec(
        db, type_reference, drive_simule, "CE", "CE {{numero}} : {{description}} {{objectifs}}"
    )

    apercu = _apercu(client, entetes_manage, etude, type_ce)

    assert _demandes(apercu) == []
    assert {m["origine"] for m in apercu["donnees_manquantes"]} == {ORIGINE_DONNEE_PHASAGE}

    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(etude, type_ce, description=DESCRIPTION, objectifs=OBJECTIFS),
    )
    assert reponse.status_code == 422, reponse.text
    (motif,) = erreur(reponse)["details"]["errors"]
    assert motif["type"] == "synthese_cc_non_attendue"


def test_gen20_un_template_de_cc_sans_synthese_ne_la_demande_pas(
    client, entetes_manage, cc, type_reference, drive_simule, db: Session
):
    type_cc = type_reference(
        "CC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CC", racine=RACINE_DRIVE, texte="Convention cadre {{numero}}"
        ),
    )
    rattacher_balise(db, type_cc, "numero", "etude.numero")
    # La balise est déclarée sur le type, mais ce template ne la porte pas.
    rattacher_balise(db, type_cc, "description", "synthese.description")

    assert _demandes(_apercu(client, entetes_manage, cc, type_cc)) == []
    resynchronisations = len(evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION))

    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(cc, type_cc, description=DESCRIPTION, objectifs=OBJECTIFS),
    )
    assert reponse.status_code == 422, reponse.text
    # Refusé avant HubSpot : ni resynchronisation, ni écriture.
    db.expire_all()
    assert (
        len(evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION)) == resynchronisations
    )
    assert evenements_audit(db, action=audit.ACTION_SYNTHESE_CC_CONFIRMATION) == []


# --- Enregistrement --------------------------------------------------------------------------


def test_gen20_enregistrer_ecrit_le_json_journalise_et_pre_remplit_la_suivante(
    client, entetes_manage, cc, type_cc, docs_slides_simule, db: Session
):
    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(
            cc,
            type_cc,
            description=f"  {DESCRIPTION} ",
            objectifs=[f" {OBJECTIFS[0]}", *OBJECTIFS[1:]],
        ),
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    (demande,) = _demandes(apercu)
    assert (demande["description"], demande["objectifs"], demande["enregistre"]) == (
        DESCRIPTION,
        OBJECTIFS,
        True,
    )
    assert apercu["donnees_manquantes"] == []
    db.expire_all()
    ligne = db.get(EtudeJson, cc.id)
    assert ligne is not None
    assert ligne.payload["synthese"]["description"] == DESCRIPTION
    assert ligne.payload["synthese"]["objectifs"] == "\n".join(OBJECTIFS)
    (entree,) = evenements_audit(db, action=audit.ACTION_SYNTHESE_CC_CONFIRMATION)
    assert (entree.details["type_code"], entree.details["objectifs"]) == ("CC", 2)

    # La resynchronisation de l'aperçu suivant conserve la synthèse : la fenêtre la ressert.
    (suivante,) = _demandes(_apercu(client, entetes_manage, cc, type_cc))
    assert suivante["objectifs"] == OBJECTIFS

    generation = client.post(GENERATION, headers=entetes_manage, json=_corps(cc, type_cc))
    assert generation.status_code == 201, generation.text
    texte = docs_slides_simule.texte(generation.json()["drive_file_id"])
    assert DESCRIPTION in texte
    assert "\n".join(OBJECTIFS) in texte


@pytest.mark.parametrize(
    "champs",
    [
        {"description": " ", "objectifs": OBJECTIFS},
        {"description": DESCRIPTION, "objectifs": []},
        {"description": DESCRIPTION, "objectifs": ["   "]},
        {"description": DESCRIPTION, "objectifs": ["Deux\nlignes"]},
    ],
    ids=["description-vide", "sans-objectif", "objectif-vide", "objectif-multiligne"],
)
def test_gen20_une_saisie_incomplete_est_refusee(
    client, entetes_manage, cc, type_cc, champs, db: Session
):
    reponse = client.post(
        ENREGISTREMENT, headers=entetes_manage, json=_corps(cc, type_cc, **champs)
    )

    assert reponse.status_code == 422, reponse.text
    assert evenements_audit(db, action=audit.ACTION_SYNTHESE_CC_CONFIRMATION) == []


# --- Carte -----------------------------------------------------------------------------------


def _corps_carte(cc, type_cc) -> dict[str, Any]:
    return {
        "hubspot_deal_id": cc.hubspot_deal_id,
        "type_document_id": type_cc.id,
        "description": DESCRIPTION,
        "objectifs": OBJECTIFS,
    }


def test_gen20_la_carte_enregistre_et_recoit_l_apercu_recalcule(
    requete_carte, liaison_carte, entetes_write, cc, type_cc
):
    reponse = requete_carte(
        CHEMIN_CARTE, corps=_corps_carte(cc, type_cc), entetes_droits=entetes_write
    )

    assert reponse.status_code == 200, reponse.text
    (demande,) = _demandes(reponse.json())
    assert demande["enregistre"] is True


def test_gen20_un_read_n_enregistre_rien_depuis_la_carte(
    requete_carte, liaison_carte, entetes_read, cc, type_cc, db: Session
):
    reponse = requete_carte(
        CHEMIN_CARTE, corps=_corps_carte(cc, type_cc), entetes_droits=entetes_read
    )

    assert reponse.status_code == 403, reponse.text
    assert evenements_audit(db, action=audit.ACTION_SYNTHESE_CC_CONFIRMATION) == []
