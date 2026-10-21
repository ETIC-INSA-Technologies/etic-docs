"""Type de client, particulier ou entreprise, et ligne de tableau conditionnelle — GEN-14.

Critères d'acceptation (cahier GEN-14, décision de Lino du 2026-10-20) : « client particulier →
les paragraphes réservés aux entreprises disparaissent ; particulier sans SIRET → génération
possible, la ligne SIRET retirée ; entreprise sans SIRET → refus qui le nomme ; transaction sans
entreprise associée → fenêtre pré-remplie à "particulier" ».

Bout en bout, sur le dispositif de `test_generation.py` (HubSpot mocké en HTTP, services Google
simulés) : une proposition commerciale dont le template Google Docs porte un paragraphe par type
de client et un tableau de coordonnées à ligne SIRET conditionnelle. Le SIRET est une propriété
du portail sur l'entreprise (`hubspot.entreprise.siret`) : sans entreprise, il manque. Le type
de client est la donnée `etude.type_client` (« Particulier » ou « Entreprise »), qu'interroge la
condition de valeur : `{{#if type_client is Entreprise}}`.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.integrations.drive import MIME_DOCUMENT
from app.models import EtudeJson
from app.services import audit, type_client
from app.services.resolution_balises import SOURCE_TYPE_CLIENT
from tests.aides import erreur, evenements_audit, rattacher_balise
from tests.faux_docs_slides_structure import document, paragraphe, tableau_docs
from tests.test_generation import RACINE_DRIVE

SIMULATION = "/api/v1/generation/simulation"
GENERATION = "/api/v1/generation"
ENREGISTREMENT = "/api/v1/generation/type-client"
CHEMIN_CARTE_TYPE_CLIENT = "/api/v1/carte/generation/type-client"

SIRET = "12345678900011"


@pytest.fixture(autouse=True)
def _sources(transaction_hubspot, contacts_hubspot, officiers_annuaire, docs_slides_simule):
    transaction_hubspot(proprietes={"date_de_signature": "2026-09-01"})
    contacts_hubspot(())
    officiers_annuaire()


@pytest.fixture
def entreprise(entreprise_hubspot, definitions_hubspot, lecture_groupee_hubspot):
    """Associe une entreprise à la transaction, avec ou sans SIRET ; sans appel, aucune."""

    def _associer(*, siret: str | None) -> None:
        entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
        definitions_hubspot("companies", {"name": "siret"})
        lecture_groupee_hubspot("companies", {"E-1": {} if siret is None else {"siret": siret}})

    return _associer


@pytest.fixture
def sans_entreprise(entreprise_hubspot, definitions_hubspot) -> None:
    entreprise_hubspot()
    definitions_hubspot("companies", {"name": "siret"})


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


def _template() -> dict:
    return document(
        paragraphe("Proposition de l'étude {{numero}}"),
        paragraphe("{{#if type_client is Entreprise}}"),
        paragraphe("La société s'engage par son représentant légal."),
        paragraphe("{{/if}}"),
        paragraphe("{{#if type_client is Particulier}}"),
        paragraphe("Le client agit à titre personnel."),
        paragraphe("{{/if}}"),
        paragraphe("Coordonnées :"),
        tableau_docs(
            [
                ["Étude", "{{numero}}"],
                ["{{#if type_client is Entreprise}}SIRET", "{{siret}}"],
            ]
        ),
        paragraphe("Fait à Villeurbanne."),
    )


@pytest.fixture
def type_pc(db: Session, type_reference, drive_simule):
    type_document = type_reference(
        "PC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PC", racine=RACINE_DRIVE, mime_type=MIME_DOCUMENT, structure=_template()
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    rattacher_balise(db, type_document, "siret", "hubspot.entreprise.siret")
    rattacher_balise(db, type_document, "type_client", SOURCE_TYPE_CLIENT)
    return type_document


def _corps(etude, type_document, **champs: Any) -> dict[str, Any]:
    return {"etude_id": etude.id, "type_document_id": type_document.id, **champs}


def _apercu(client, entetes, etude, type_document) -> dict[str, Any]:
    reponse = client.post(SIMULATION, headers=entetes, json=_corps(etude, type_document))
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _demande(apercu: dict[str, Any]) -> dict[str, Any]:
    (demande,) = [d for d in apercu["demandes"] if d["sorte"] == "type_client"]
    return demande


# --- La règle du pré-remplissage ------------------------------------------------------------


def test_gen14_le_type_par_defaut_suit_l_entreprise_associee() -> None:
    assert type_client.par_defaut(entreprise_associee=False) == "particulier"
    assert type_client.par_defaut(entreprise_associee=True) == "entreprise"
    assert type_client.retenu(None, entreprise_associee=True) == "entreprise"


# --- Aperçu : la demande et les balises des blocs retirés ----------------------------------


@pytest.mark.usefixtures("sans_entreprise")
def test_gen14_sans_entreprise_la_fenetre_propose_particulier_et_n_exige_pas_le_siret(
    client, entetes_manage, etude, type_pc
):
    apercu = _apercu(client, entetes_manage, etude, type_pc)

    assert _demande(apercu) == {
        "sorte": "type_client",
        "type_client": "particulier",
        "enregistre": False,
    }
    # Le SIRET n'est que dans la ligne réservée aux entreprises, que la condition retire : il
    # n'est pas exigé, dès l'aperçu.
    assert apercu["donnees_manquantes"] == []
    assert apercu["generation_possible"] is True


def test_gen14_avec_entreprise_la_fenetre_propose_entreprise(
    client, entetes_manage, etude, type_pc, entreprise
):
    entreprise(siret=SIRET)

    apercu = _apercu(client, entetes_manage, etude, type_pc)

    assert _demande(apercu)["type_client"] == "entreprise"
    assert apercu["generation_possible"] is True


def test_gen14_sans_condition_sur_le_client_rien_n_est_demande(
    client, entetes_manage, etude, type_reference, drive_simule, sans_entreprise, db: Session
):
    type_document = type_reference(
        "PC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PC", racine=RACINE_DRIVE, texte="Proposition {{numero}}"
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")

    apercu = _apercu(client, entetes_manage, etude, type_document)

    assert all(demande["sorte"] != "type_client" for demande in apercu["demandes"])


# --- Génération ----------------------------------------------------------------------------


@pytest.mark.usefixtures("sans_entreprise")
def test_gen14_un_particulier_sans_siret_se_genere_sans_les_paragraphes_d_entreprise(
    client, entetes_manage, etude, type_pc, docs_slides_simule
):
    reponse = client.post(GENERATION, headers=entetes_manage, json=_corps(etude, type_pc))

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).split("\n") == [
        "Proposition de l'étude 0421",
        "Le client agit à titre personnel.",
        "Coordonnées :",
        "Étude",
        "0421",
        "Fait à Villeurbanne.",
    ]


def test_gen14_une_entreprise_porte_son_siret_et_ses_paragraphes(
    client, entetes_manage, etude, type_pc, entreprise, docs_slides_simule
):
    entreprise(siret=SIRET)

    reponse = client.post(GENERATION, headers=entetes_manage, json=_corps(etude, type_pc))

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).split("\n") == [
        "Proposition de l'étude 0421",
        "La société s'engage par son représentant légal.",
        "Coordonnées :",
        "Étude",
        "0421",
        "SIRET",
        SIRET,
        "Fait à Villeurbanne.",
    ]


def test_gen14_une_entreprise_sans_siret_est_refusee_en_le_nommant(
    client, entetes_manage, etude, type_pc, entreprise, drive_simule
):
    entreprise(siret=None)
    fichiers_avant = len(drive_simule.fichiers)

    apercu = _apercu(client, entetes_manage, etude, type_pc)
    reponse = client.post(GENERATION, headers=entetes_manage, json=_corps(etude, type_pc))

    assert apercu["generation_possible"] is False
    assert [m["cle"] for m in apercu["donnees_manquantes"]] == ["siret"]
    assert reponse.status_code == 409, reponse.text
    manquantes = erreur(reponse)["details"]["donnees_manquantes"]
    assert [m["cle"] for m in manquantes] == ["siret"]
    assert len(drive_simule.fichiers) == fichiers_avant


# --- Enregistrement du choix ---------------------------------------------------------------


@pytest.mark.usefixtures("sans_entreprise")
def test_gen14_choisir_entreprise_ecrit_le_json_journalise_et_exige_le_siret(
    client, entetes_manage, etude, type_pc, db: Session
):
    """Choisi « entreprise » sans entreprise associée : la ligne SIRET est gardée, son SIRET
    manque — le refus le dit dans l'aperçu recalculé."""
    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(etude, type_pc, type_client="entreprise"),
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    assert _demande(apercu) == {
        "sorte": "type_client",
        "type_client": "entreprise",
        "enregistre": True,
    }
    assert [m["cle"] for m in apercu["donnees_manquantes"]] == ["siret"]
    db.expire_all()
    ligne = db.get(EtudeJson, etude.id)
    assert ligne is not None
    assert ligne.payload["type_client"] == "entreprise"
    (entree,) = evenements_audit(db, action=audit.ACTION_TYPE_CLIENT_CONFIRMATION)
    assert (entree.details["type_code"], entree.details["type_client"]) == ("PC", "entreprise")

    # La resynchronisation de l'aperçu suivant conserve le choix : il pré-remplit la fenêtre.
    assert _demande(_apercu(client, entetes_manage, etude, type_pc))["enregistre"] is True


def test_gen14_choisir_particulier_l_emporte_sur_l_entreprise_associee(
    client, entetes_manage, etude, type_pc, entreprise, docs_slides_simule
):
    entreprise(siret=None)
    client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(etude, type_pc, type_client="particulier"),
    )

    reponse = client.post(GENERATION, headers=entetes_manage, json=_corps(etude, type_pc))

    assert reponse.status_code == 201, reponse.text
    assert "SIRET" not in docs_slides_simule.texte(reponse.json()["drive_file_id"])


@pytest.mark.usefixtures("sans_entreprise")
def test_gen14_un_type_qui_ne_demande_pas_le_type_de_client_est_refuse_avant_hubspot(
    client, entetes_manage, etude, type_reference, drive_simule, db: Session
):
    """Le template n'interroge pas le type de client : l'aperçu ne le demande pas, son
    enregistrement est refusé — avant la resynchronisation, comme l'acompte."""
    type_document = type_reference(
        "PVF",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PVF", racine=RACINE_DRIVE, texte="Procès-verbal {{numero}} ({{type_client}})"
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    rattacher_balise(db, type_document, "type_client", SOURCE_TYPE_CLIENT)

    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(etude, type_document, type_client="entreprise"),
    )

    assert reponse.status_code == 422, reponse.text
    (motif,) = erreur(reponse)["details"]["errors"]
    assert (motif["loc"], motif["type"]) == (
        ["body", "type_document_id"],
        "type_client_non_attendu",
    )
    db.expire_all()
    assert db.get(EtudeJson, etude.id) is None
    assert evenements_audit(db, action=audit.ACTION_TYPE_CLIENT_CONFIRMATION) == []
    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION) == []


def test_gen14_un_type_archive_est_refuse_avant_hubspot(
    client, entetes_manage, etude, type_pc, db: Session
):
    type_pc.archive = True
    db.flush()

    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(etude, type_pc, type_client="entreprise"),
    )

    assert reponse.status_code == 400, reponse.text
    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION) == []


def test_gen14_un_type_de_client_inconnu_est_refuse(client, entetes_manage, etude, type_pc):
    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(etude, type_pc, type_client="association"),
    )

    assert reponse.status_code == 422, reponse.text


@pytest.mark.usefixtures("sans_entreprise")
def test_gen14_la_carte_enregistre_et_recoit_l_apercu_recalcule(
    requete_carte, liaison_carte, entetes_write, etude, type_pc
):
    reponse = requete_carte(
        CHEMIN_CARTE_TYPE_CLIENT,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_pc.id,
            "type_client": "entreprise",
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert _demande(reponse.json())["enregistre"] is True


def test_gen14_un_write_n_enregistre_rien_depuis_l_admin(
    client, entetes_write, etude, type_pc, db: Session
):
    """L'admin exige `eticdocs.manage` (AUTH-02) : `write` ne suffit pas."""
    reponse = client.post(
        ENREGISTREMENT, headers=entetes_write, json=_corps(etude, type_pc, type_client="entreprise")
    )

    assert reponse.status_code == 403, reponse.text
    db.expire_all()
    assert db.get(EtudeJson, etude.id) is None
    assert evenements_audit(db, action=audit.ACTION_TYPE_CLIENT_CONFIRMATION) == []


def test_gen14_un_read_n_enregistre_rien_depuis_la_carte(
    requete_carte, liaison_carte, entetes_read, etude, type_pc, db: Session
):
    """La carte exige `eticdocs.write` pour écrire le JSON (AUTH-06)."""
    reponse = requete_carte(
        CHEMIN_CARTE_TYPE_CLIENT,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_pc.id,
            "type_client": "entreprise",
        },
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403, reponse.text
    db.expire_all()
    assert db.get(EtudeJson, etude.id) is None
    assert evenements_audit(db, action=audit.ACTION_TYPE_CLIENT_CONFIRMATION) == []


def test_gen14_le_type_de_client_s_imprime_particulier_ou_entreprise() -> None:
    assert type_client.libelle("particulier") == "Particulier"
    assert type_client.libelle("entreprise") == "Entreprise"
