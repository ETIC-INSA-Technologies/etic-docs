"""Aides des tests de génération, partagées par plusieurs modules de test.

Un module dont chaque test génère importe la fixture automatique `_sources` ; un module qui ne
génère que dans quelques tests ne l'importe pas, et y appelle `installer_sources` : ses tests
unitaires ne paient pas des sources externes dont ils ne se servent pas.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import VARIABLES
from tests.aides import erreur, rattacher_balise
from tests.faux_drive import MIME_PRESENTATION

RACINE_GENERATION = "/api/v1/generation"
SIMULATION = f"{RACINE_GENERATION}/simulation"

#: Racine de l'arborescence Drive dans la suite : le Drive partagé lui-même, faute de
#: `GOOGLE_DRIVE_ROOT_FOLDER_ID` (voir `DriveClient.__init__`).
RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]

#: L'intervenant et le signataire de l'étude de test. Les libellés sont ceux que HubSpot sert :
#: « Signataire » est le signataire des documents légaux, « Client.e » serait le client
#: (MET-03, §5.2) — la traduction est exercée, pas court-circuitée.
INTERVENANT = "C-INTERVENANT"
SIGNATAIRE = "C-SIGNATAIRE"

#: Données personnelles de l'intervenant, sous les **noms internes** que GEN-07 lit
#: (`contexte_etude.PROPRIETES_CONTACT_GENERATION`) : MET-18 ne se vérifie que sur des valeurs
#: qui ont réellement traversé le contexte.
DONNEES_PERSONNELLES: dict[str, str] = {
    "adresse": "12 rue des Études",
    "code_postal": "69100",
    "date_of_birth": "2004-03-07",
    "nationalite": "française",
    "n__de_securite_social": "2040369123456",
}

CONTACTS: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (
    (
        INTERVENANT,
        ("Intervenant.e",),
        {
            "firstname": "Jeanne",
            "lastname": "Martin",
            "email": "jeanne.martin@etic.test",
            "civilite_contact": "Mme.",
            **DONNEES_PERSONNELLES,
        },
    ),
    (
        SIGNATAIRE,
        ("Signataire",),
        {"firstname": "Paul", "lastname": "Durand", "civilite_contact": "M."},
    ),
)


def installer_sources(
    transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
) -> None:
    """Sources externes d'une génération : MET-10 la refuse si HubSpot ne répond pas.

    L'intervenant et le signataire sont associés à la transaction : la resynchronisation les
    porte dans le bloc Personnes du JSON, ce dont MET-16 a besoin pour accepter un RM. Le test
    demande aussi `docs_slides_simule` : **toute** génération lit le texte de son template
    (GEN-04), et sans lui partirait chercher les vraies API Google.
    """
    transaction_hubspot(proprietes={"date_de_signature": "2026-09-01"})
    contacts_hubspot(CONTACTS)
    entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
    officiers_annuaire()


@pytest.fixture(autouse=True)
def _sources(
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    docs_slides_simule,
) -> None:
    """`installer_sources` avant chaque test du module qui l'importe. `docs_slides_simule` tire
    `drive_simule` avec lui, que les tests demandent explicitement quand ils l'inspectent."""
    installer_sources(transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire)


def _erreur(reponse, statut: int) -> dict[str, Any]:
    """Enveloppe d'erreur d'une réponse **et** son code HTTP, en un seul appel lisible."""
    assert reponse.status_code == statut, reponse.text
    return erreur(reponse)


def _generer(client, entetes, etude, type_document, **champs):
    corps = {"etude_id": etude.id, "type_document_id": type_document.id, **champs}
    return client.post(RACINE_GENERATION, headers=entetes, json=corps)


def _simuler(client, entetes, etude, type_document, **champs):
    corps = {"etude_id": etude.id, "type_document_id": type_document.id, **champs}
    return client.post(SIMULATION, headers=entetes, json=corps)


def simulation_reussie(client, entetes, etude, type_document) -> dict[str, Any]:
    """Le corps d'une simulation qui doit aboutir."""
    reponse = _simuler(client, entetes, etude, type_document)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def type_ce_simple(db, type_reference, drive_simule):
    """Une convention d'étude, template Google Docs à une balise résoluble."""
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE", racine=RACINE_DRIVE, texte="Convention de l'étude {{numero}}."
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    return type_document


def type_pc_simple(db, type_reference, drive_simule):
    """Une proposition commerciale (famille commerciale), template Google Slides à une balise
    résoluble."""
    type_document = type_reference(
        "PC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PC",
            racine=RACINE_DRIVE,
            texte="Proposition {{numero}}",
            mime_type=MIME_PRESENTATION,
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    return type_document


def _a_la_corbeille(drive_simule, file_id: str) -> bool:
    """Le fichier est-il à la corbeille du Drive ? (`create` n'y pose pas la clé)."""
    fichier = drive_simule._fichier(file_id)
    assert fichier is not None, f"fichier absent du Drive simulé : {file_id}"
    return bool(fichier.get("trashed"))
