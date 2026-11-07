"""Suppression d'un document non signé — cahier §5.3 (décision du 2026-10-31).

Quatre propriétés : un brouillon ou un document envoyé se supprime, son fichier et son PDF
partent à la corbeille du Drive ; un document signé ou en cours de signature électronique est
refusé avant tout appel Drive ; une panne Drive ne supprime rien ; la carte agit comme l'admin,
sur les seuls documents de sa transaction.
"""

from __future__ import annotations

import logging
from datetime import date

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.errors import TYPE_CONFIRMATION_REQUISE
from app.integrations.drive import DriveClient
from app.models import Document, DossierSignature
from app.services import audit
from app.services.documents import RAISON_DOCUMENT_SIGNE, RAISON_NUMERO_EN_CIRCULATION
from app.services.suppression_document import RAISON_DOCUMENT_MODIFIE
from tests import VARIABLES
from tests.aides import compter as _compter
from tests.aides import dossier_signature, erreur, evenements_audit
from tests.faux_drive import FauxServiceDrive, erreur_http

RACINE = "/api/v1/documents"
CHEMIN_CARTE = "/api/v1/carte/documents/suppression"
RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]


def _document_sur_le_drive(make_document, drive: FauxServiceDrive, **champs) -> Document:
    fichier = drive.ajouter_fichier("3732 - CE.gdoc", parents=(RACINE_DRIVE,))
    return make_document(drive_file_id=fichier, **champs)


@pytest.mark.parametrize("statut", ["brouillon", "envoye"])
def test_document_non_signe_supprime_fichier_a_la_corbeille(
    client,
    entetes_manage,
    db: Session,
    make_document,
    drive_simule: FauxServiceDrive,
    statut: str,
) -> None:
    document = _document_sur_le_drive(make_document, drive_simule, statut=statut)
    pdf = drive_simule.ajouter_fichier("3732 - CE.pdf", parents=(RACINE_DRIVE,))
    document.pdf_drive_file_id = pdf
    db.commit()
    autre = _document_sur_le_drive(make_document, drive_simule)
    document_id, fichier = document.id, document.drive_file_id

    reponse = client.delete(f"{RACINE}/{document_id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    assert _compter(db, Document) == 1
    assert drive_simule._fichier(fichier)["trashed"] is True
    assert drive_simule._fichier(pdf)["trashed"] is True
    assert drive_simule._fichier(autre.drive_file_id)["trashed"] is False
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SUPPRESSION)
    assert evenement.cible_id == str(document_id)
    assert evenement.details["statut"] == statut
    assert evenement.details["fichiers_absents"] == 0


def test_fichier_deja_absent_du_drive_supprime_quand_meme(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    document = make_document(drive_file_id="disparu")

    reponse = client.delete(f"{RACINE}/{document.id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    assert _compter(db, Document) == 0
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SUPPRESSION)
    assert evenement.details["fichiers_absents"] == 1


def test_document_signe_refuse_sans_toucher_au_drive(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    document = _document_sur_le_drive(make_document, drive_simule, statut="signe")

    reponse = client.delete(f"{RACINE}/{document.id}", headers=entetes_manage)

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == RAISON_DOCUMENT_SIGNE
    assert drive_simule.parametres("update") == []
    assert _compter(db, Document) == 1
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_SUPPRESSION) == []


def test_document_en_signature_refuse(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    document = _document_sur_le_drive(make_document, drive_simule, statut="envoye")
    db.add(dossier_signature(document))
    db.commit()

    reponse = client.delete(f"{RACINE}/{document.id}", headers=entetes_manage)

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "signature_en_cours"
    assert drive_simule.parametres("update") == []
    assert _compter(db, Document) == 1


def test_dossiers_de_signature_clos_partent_avec_le_document(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    """Un brouillon revenu d'un envoi refusé garde son dossier clos : il suit le document."""
    document = _document_sur_le_drive(make_document, drive_simule)
    db.add(dossier_signature(document, statut="refuse"))
    db.commit()

    reponse = client.delete(f"{RACINE}/{document.id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    assert _compter(db, DossierSignature) == 0


def test_drive_indisponible_rien_n_est_supprime(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    document = _document_sur_le_drive(make_document, drive_simule)
    drive_simule.erreur = erreur_http(500)

    reponse = client.delete(f"{RACINE}/{document.id}", headers=entetes_manage)

    assert reponse.status_code == 502
    assert _compter(db, Document) == 1
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_SUPPRESSION) == []


def test_signe_pendant_la_corbeille_refuse_avant_d_ecrire(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive, monkeypatch
) -> None:
    """Les refus sont rejoués avant d'écrire : un document signé pendant l'appel Drive reste."""
    document = _document_sur_le_drive(make_document, drive_simule, statut="envoye")
    document_id = document.id
    original = DriveClient.supprimer

    async def _supprimer_puis_signer(self, file_id: str) -> bool:
        db.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(statut="signe", signe_le=date(2026, 10, 31))
        )
        db.commit()
        return await original(self, file_id)

    monkeypatch.setattr(DriveClient, "supprimer", _supprimer_puis_signer)

    reponse = client.delete(f"{RACINE}/{document_id}", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    assert _compter(db, Document) == 1


def test_regenere_pendant_la_corbeille_n_est_pas_supprime(
    client,
    entetes_manage,
    db: Session,
    make_document,
    drive_simule: FauxServiceDrive,
    monkeypatch,
    caplog,
) -> None:
    """Un brouillon remplacé pendant l'appel Drive (GEN-06) désigne un autre fichier, que rien
    n'a jeté : le `DELETE` conditionnel ne le trouve pas, la référence reste. Le fichier jeté
    est journalisé, faute d'entrée d'audit."""
    document = _document_sur_le_drive(make_document, drive_simule)
    document_id, fichier = document.id, document.drive_file_id
    original = DriveClient.supprimer

    async def _supprimer_puis_regenerer(self, file_id: str) -> bool:
        db.execute(
            update(Document).where(Document.id == document_id).values(drive_file_id="nouveau")
        )
        db.commit()
        return await original(self, file_id)

    monkeypatch.setattr(DriveClient, "supprimer", _supprimer_puis_regenerer)

    with caplog.at_level(logging.WARNING, logger="app.services.suppression_document"):
        reponse = client.delete(f"{RACINE}/{document_id}", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == RAISON_DOCUMENT_MODIFIE
    assert _compter(db, Document) == 1
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_SUPPRESSION) == []
    (signalement,) = [r for r in caplog.records if getattr(r, "cause", None)]
    assert signalement.document_id == document_id
    assert signalement.drive_file_ids == [fichier]


def test_pdf_jete_d_abord_une_panne_ne_touche_pas_le_fichier(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    document = _document_sur_le_drive(make_document, drive_simule)
    document.pdf_drive_file_id = drive_simule.ajouter_fichier("x.pdf", parents=(RACINE_DRIVE,))
    db.commit()
    fichier = document.drive_file_id
    drive_simule.erreur = erreur_http(500)

    reponse = client.delete(f"{RACINE}/{document.id}", headers=entetes_manage)

    assert reponse.status_code == 502
    assert drive_simule._fichier(fichier)["trashed"] is False
    assert _compter(db, Document) == 1


# --- Avenant ou RM envoyé : numéro en circulation (§15.38) ----------------------------------


@pytest.fixture
def numerotes(make_etude, make_document, type_reference, db: Session) -> dict[str, Document]:
    """Sur l'étude DEAL-0421 : une CE signée et son avenant envoyé, un RM envoyé, un RM
    brouillon."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    ce = make_document(etude=etude, type_document=type_reference("CE"), statut="signe")
    avenant = make_document(etude=etude, type_document=type_reference("CEAV"), statut="envoye")
    avenant.document_parent_id = ce.id
    rm = make_document(etude=etude, type_document=type_reference("RM"), statut="envoye")
    brouillon = make_document(etude=etude, type_document=type_reference("RM"))
    db.commit()
    return {"avenant": avenant, "rm": rm, "brouillon": brouillon}


@pytest.mark.parametrize("cle", ["avenant", "rm"])
def test_admin_supprime_un_avenant_ou_un_rm_envoye_apres_confirmation(
    client, entetes_manage, db: Session, numerotes, drive_simule, cle: str
) -> None:
    document_id = numerotes[cle].id

    refus = client.delete(f"{RACINE}/{document_id}", headers=entetes_manage)

    assert refus.status_code == 422
    details = erreur(refus)["details"]
    assert details["errors"][0]["loc"] == ["query", "confirmation"]
    assert details["errors"][0]["type"] == TYPE_CONFIRMATION_REQUISE
    assert drive_simule.appels == []

    confirmee = client.delete(
        f"{RACINE}/{document_id}", headers=entetes_manage, params={"confirmation": "true"}
    )

    assert confirmee.status_code == 204, confirmee.text
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_SUPPRESSION)
    assert evenement.details["numero_en_jeu"] is True


def test_admin_propose_la_suppression_d_un_rm_envoye(client, entetes_manage, numerotes) -> None:
    lignes = client.get(RACINE, headers=entetes_manage).json()["items"]

    assert {ligne["id"]: ligne["supprimable"] for ligne in lignes}[numerotes["rm"].id] is True


@pytest.mark.parametrize("cle", ["avenant", "rm"])
def test_la_carte_ne_supprime_pas_un_avenant_ou_un_rm_envoye(
    requete_carte, liaison_carte, entetes_write, db: Session, numerotes, drive_simule, cle: str
) -> None:
    reponse = requete_carte(
        CHEMIN_CARTE,
        corps={"hubspot_deal_id": "DEAL-0421", "document_id": numerotes[cle].id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == RAISON_NUMERO_EN_CIRCULATION
    assert drive_simule.appels == []
    assert _compter(db, Document) == 4


def test_la_carte_ne_propose_pas_la_suppression_d_un_avenant_envoye(
    requete_carte, liaison_carte, transaction_hubspot, entetes_write, numerotes
) -> None:
    transaction_hubspot("DEAL-0421")
    contexte = requete_carte(
        "/api/v1/carte/contexte", hubspot_deal_id="DEAL-0421", entetes_droits=entetes_write
    ).json()

    supprimables = {d["id"]: d["supprimable"] for d in contexte["documents"]["contractuels"]}
    assert supprimables[numerotes["avenant"].id] is False


def test_un_rm_brouillon_se_supprime_sans_confirmation(
    client, entetes_manage, numerotes, drive_simule
) -> None:
    reponse = client.delete(f"{RACINE}/{numerotes['brouillon'].id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text


def test_un_rm_revenu_en_brouillon_apres_signature_a_circule(
    requete_carte, liaison_carte, entetes_write, db: Session, numerotes, drive_simule
) -> None:
    """Un envoi en signature refusé ramène le RM en brouillon : sa référence est sortie."""
    brouillon = numerotes["brouillon"]
    db.add(dossier_signature(brouillon, statut="refuse"))
    db.commit()

    reponse = requete_carte(
        CHEMIN_CARTE,
        corps={"hubspot_deal_id": "DEAL-0421", "document_id": brouillon.id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == RAISON_NUMERO_EN_CIRCULATION


def test_un_avenant_qui_n_est_pas_le_dernier_demande_confirmation_meme_brouillon(
    client, entetes_manage, db: Session, numerotes, make_document, type_reference, drive_simule
) -> None:
    """Supprimer AV1 renumérote les suivants : AV2, signé, deviendrait AV1."""
    avenant = numerotes["avenant"]
    avenant.statut = "brouillon"
    suivant = make_document(
        etude=avenant.etude, type_document=type_reference("CEAV"), statut="signe"
    )
    suivant.document_parent_id = avenant.document_parent_id
    db.commit()

    reponse = client.delete(f"{RACINE}/{avenant.id}", headers=entetes_manage)

    assert reponse.status_code == 422, reponse.text
    assert "changeraient de numéro" in erreur(reponse)["details"]["errors"][0]["msg"]


def test_une_rupture_envoyee_se_supprime_depuis_la_carte(
    requete_carte,
    liaison_carte,
    transaction_hubspot,
    entetes_write,
    db: Session,
    numerotes,
    type_reference,
    make_document,
    drive_simule,
) -> None:
    """Une rupture n'imprime pas de numéro (§15.29) : rien n'est en jeu."""
    transaction_hubspot("DEAL-0421")
    avenant = numerotes["avenant"]
    rupture = make_document(
        etude=avenant.etude, type_document=type_reference("CERU"), statut="envoye"
    )
    rupture.document_parent_id = avenant.document_parent_id
    db.commit()

    reponse = requete_carte(
        CHEMIN_CARTE,
        corps={"hubspot_deal_id": "DEAL-0421", "document_id": rupture.id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text


def test_suppression_admin_reservee_a_manage(
    client, entetes_write, make_document, drive_simule
) -> None:
    document = make_document()

    assert client.delete(f"{RACINE}/{document.id}", headers=entetes_write).status_code == 403


def test_document_inconnu_404(client, entetes_manage) -> None:
    assert client.delete(f"{RACINE}/999", headers=entetes_manage).status_code == 404


# --- Carte HubSpot --------------------------------------------------------------------------


def test_la_carte_supprime_et_rend_le_contexte(
    requete_carte,
    liaison_carte,
    transaction_hubspot,
    entetes_write,
    db: Session,
    make_etude,
    make_document,
    drive_simule: FauxServiceDrive,
) -> None:
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot("DEAL-0421")
    document = _document_sur_le_drive(make_document, drive_simule, etude=etude)

    reponse = requete_carte(
        CHEMIN_CARTE,
        corps={"hubspot_deal_id": "DEAL-0421", "document_id": document.id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert _compter(db, Document) == 0
    contexte = reponse.json()
    assert contexte["documents"]["contractuels"] == []
    assert contexte["documents"]["commerciaux"] == []


def test_la_carte_ne_supprime_pas_le_document_d_une_autre_etude(
    requete_carte,
    liaison_carte,
    transaction_hubspot,
    entetes_write,
    db: Session,
    make_etude,
    make_document,
    drive_simule: FauxServiceDrive,
) -> None:
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    autre = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")
    document = _document_sur_le_drive(make_document, drive_simule, etude=autre)

    reponse = requete_carte(
        CHEMIN_CARTE,
        corps={"hubspot_deal_id": "DEAL-0421", "document_id": document.id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 404
    assert _compter(db, Document) == 1
    assert drive_simule.parametres("update") == []


def test_la_carte_exige_write(
    requete_carte, liaison_carte, entetes_read, db: Session, make_etude, make_document
) -> None:
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    document = make_document(etude=etude)

    reponse = requete_carte(
        CHEMIN_CARTE,
        corps={"hubspot_deal_id": "DEAL-0421", "document_id": document.id},
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403
    assert _compter(db, Document) == 1


@pytest.mark.parametrize(
    ("statut", "dossier", "motif"),
    [
        ("brouillon", None, None),
        ("envoye", None, None),
        ("signe", None, "Un document signé ne se supprime pas"),
        ("envoye", "envoye", "en cours de signature électronique"),
    ],
)
def test_supprimable_servi_a_l_admin(
    client, entetes_manage, db: Session, make_document, statut, dossier, motif
) -> None:
    """`supprimable` et son motif viennent du même refus : l'un est nul quand l'autre est vrai."""
    document = make_document(statut=statut)
    if dossier is not None:
        db.add(dossier_signature(document, statut=dossier))
        db.commit()

    (ligne,) = client.get(RACINE, headers=entetes_manage).json()["items"]

    assert ligne["supprimable"] is (motif is None)
    if motif is None:
        assert ligne["motif_non_supprimable"] is None
    else:
        assert motif in ligne["motif_non_supprimable"]
