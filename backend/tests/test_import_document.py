"""Import manuel de documents — ADM-02, INT-03, INT-04, INT-07, NFR-04.

Critère d'acceptation d'ADM-02 : « après import, le document apparaît dans l'explorateur,
dans la carte HubSpot de la transaction liée et dans le bon dossier Drive ». C'est l'étape 3
du scénario de recette §13.2, et c'est ce que ce fichier vérifie de bout en bout : dépôt
Drive (simulé au niveau de l'API Google), référencement en base, apparition dans les deux
surfaces de lecture.

Le statut est **choisi obligatoirement** par l'utilisateur, sans présélection (ADM-02, §8.2,
décision §15.3) : un import qui n'en porte pas est refusé, et le document porte le statut
choisi — jamais une valeur devinée.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Document, Incoherence
from app.services import audit, documents
from tests.aides import base_contient, erreur, evenements_audit
from tests.conftest import CHEMIN_CARTE_CONTEXTE
from tests.faux_drive import CLE_PRIVEE_CORROMPUE, erreur_http

RACINE = "/api/v1/documents"
CONTENU = b"%PDF-1.7 convention"


@pytest.fixture(autouse=True)
def _hubspot(sources_externes) -> None:
    """L'import resynchronise d'abord le JSON d'étude (§5.1.1) : HubSpot doit répondre."""
    sources_externes()


@pytest.fixture
def etude_et_type(make_etude, type_reference):
    """Une étude numérotée et un type non archivé : le minimum d'un import légitime."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    type_document = type_reference("CE")
    return etude, type_document


def _importer(
    client, entetes, etude, type_document, *, depose="convention.pdf", statut="brouillon", **champs
):
    """Import complet. `statut=None` omet le champ : c'est le cas refusé (ADM-02). `depose` :
    le nom du fichier sur le poste ; `nom`, dans `champs`, le nom saisi."""
    donnees = {"etude_id": etude.id, "type_document_id": type_document.id, **champs}
    if statut is not None:
        donnees["statut"] = statut
    return client.post(
        RACINE,
        headers=entetes,
        files={"fichier": (depose, CONTENU, "application/pdf")},
        data=donnees,
    )


# --- Chemin complet (ADM-02, INT-03, INT-04) --------------------------------------------


def test_int04_la_base_ne_stocke_que_la_reference(
    client, entetes_manage, etude_et_type, drive_simule, db: Session
):
    """INT-04 : identifiant Drive et métadonnées, **aucun contenu binaire**."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document).json()

    assert corps["drive_file_id"] == drive_simule.fichiers[-1]["id"]
    assert corps["lien_drive"].endswith(corps["drive_file_id"])
    document = db.get(Document, corps["id"])
    assert not any("PDF" in str(valeur) for valeur in document.__dict__.values())


def test_adm02_le_document_apparait_dans_l_explorateur(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Première moitié du critère d'ADM-02 : visible dans l'explorateur (ADM-01)."""
    etude, type_document = etude_et_type
    _importer(client, entetes_manage, etude, type_document)

    liste = client.get(RACINE, params={"etude": etude.id}, headers=entetes_manage).json()

    assert [ligne["nom_fichier"] for ligne in liste["items"]] == [
        "0421 - CE - Convention d'étude.pdf"
    ]
    assert liste["items"][0]["type_code"] == "CE"
    assert liste["items"][0]["etude_numero"] == "0421"


def test_adm02_le_document_apparait_dans_la_carte_de_la_transaction(
    client, entetes_manage, requete_carte, etude_et_type, drive_simule, make_liaison
):
    """Seconde moitié : visible dans la carte, section « Documents d'étude » (HUB-01)."""
    etude, type_document = etude_et_type
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    _importer(client, entetes_manage, etude, type_document)

    carte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_manage
    ).json()["documents"]

    assert [document["nom_fichier"] for document in carte["contractuels"]] == [
        "0421 - CE - Convention d'étude.pdf"
    ]
    assert carte["contractuels"][0]["lien_drive"]


def test_int07_une_facture_arrive_dans_la_section_tresorerie(
    client,
    entetes_manage,
    requete_carte,
    make_etude,
    make_type_document,
    drive_simule,
    make_liaison,
):
    """INT-07 : « une FA importée apparaît dans la section Gestion trésorerie »."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    facture = make_type_document(code="FA", famille="tresorerie", role_destinataire="payeur")
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    _importer(client, entetes_manage, etude, facture, depose="facture.pdf", nom="Facture 1")

    carte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_manage
    ).json()["documents"]

    assert [document["nom_fichier"] for document in carte["tresorerie"]] == ["Facture 1.pdf"]
    assert carte["contractuels"] == []


def test_nfr04_l_import_est_journalise(
    client, entetes_manage, etude_et_type, drive_simule, db: Session
):
    """NFR-04 : `document.import`, avec l'acteur, la cible et de quoi retrouver le fichier."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document).json()

    (entree,) = evenements_audit(db, action="document.import")
    # L'import a d'abord resynchronisé le JSON d'étude (§5.1.1), sans entrée à part (§15.56).
    assert evenements_audit(db, action="json.resynchronisation") == []
    assert entree.cible_type == "document"
    assert entree.cible_id == str(corps["id"])
    assert entree.acteur_id == "membre-gestionnaire"
    assert entree.details["etude_numero"] == "0421"
    assert entree.details["type_code"] == "CE"
    assert entree.details["drive_file_id"] == corps["drive_file_id"]


# --- Statut choisi obligatoirement à l'import (ADM-02, décision §15.3) --------------------


@pytest.mark.parametrize("statut", ["brouillon", "envoye", "signe"])
def test_adm02_le_document_porte_le_statut_choisi(
    client, entetes_manage, etude_et_type, drive_simule, db: Session, monkeypatch, statut: str
):
    """« Le document importé porte le statut choisi » : les trois statuts sont recevables.

    Une facture déjà signée ne doit pas apparaître comme une action en attente, et une
    convention à envoyer ne doit pas être comptée comme signée.
    """
    monkeypatch.setattr(documents, "maintenant", lambda: datetime(2026, 10, 19, 23, 59, tzinfo=UTC))
    etude, type_document = etude_et_type
    champs = {"signe_le": "2026-03-02"} if statut == "signe" else {}

    reponse = _importer(client, entetes_manage, etude, type_document, statut=statut, **champs)

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["statut"] == statut
    # §15.16 : un document importé déjà signé porte la date saisie, pas celle de l'import.
    document = db.get(Document, reponse.json()["id"])
    assert document is not None
    assert document.signe_le == (date(2026, 3, 2) if statut == "signe" else None)
    details = evenements_audit(db, action=audit.ACTION_DOCUMENT_IMPORT)[-1].details
    assert details["signe_le"] == ("2026-03-02" if statut == "signe" else None)


@pytest.mark.parametrize(
    ("statut", "signe_le", "type_refus"),
    [
        ("signe", None, "missing"),
        ("brouillon", "2026-03-02", "signe_le_non_attendu"),
        ("envoye", "2026-03-02", "signe_le_non_attendu"),
        # 21 octobre à Paris dès 22 h UTC le 20 : le lendemain de « aujourd'hui » à Paris.
        ("signe", "2026-10-21", "signe_le_futur"),
    ],
)
def test_1516_la_date_de_signature_d_un_import_est_controlee_sans_rien_deposer(
    client,
    entetes_manage,
    etude_et_type,
    drive_simule,
    db: Session,
    monkeypatch,
    statut: str,
    signe_le: str | None,
    type_refus: str,
):
    """§15.16 : exigée d'un document signé, refusée de tout autre, jamais postérieure au jour
    à Paris — chaque refus avant le dépôt Drive, sur le champ `signe_le`."""
    monkeypatch.setattr(documents, "maintenant", lambda: datetime(2026, 10, 19, 22, 30, tzinfo=UTC))
    etude, type_document = etude_et_type
    champs = {} if signe_le is None else {"signe_le": signe_le}

    reponse = _importer(client, entetes_manage, etude, type_document, statut=statut, **champs)

    assert reponse.status_code == 422, reponse.text
    refus = erreur(reponse)["details"]["errors"][0]
    assert (refus["loc"], refus["type"]) == (["body", "signe_le"], type_refus)
    assert drive_simule.fichiers == []
    assert list(evenements_audit(db)) == []


def test_1516_un_document_signe_le_jour_meme_a_paris_est_accepte(
    client, entetes_manage, etude_et_type, drive_simule, monkeypatch
):
    """La borne est le jour **à Paris** : à 22 h 30 UTC le 19, il est déjà le 20 à Paris."""
    monkeypatch.setattr(documents, "maintenant", lambda: datetime(2026, 10, 19, 22, 30, tzinfo=UTC))
    etude, type_document = etude_et_type

    reponse = _importer(
        client, entetes_manage, etude, type_document, statut="signe", signe_le="2026-10-20"
    )

    assert reponse.status_code == 201, reponse.text


def test_adm02_un_import_sans_statut_est_refuse_sans_rien_deposer(
    client, entetes_manage, etude_et_type, drive_simule, db: Session
):
    """« Un import sans statut est refusé » : aucune présélection ne le choisit à la place
    de l'utilisateur, et le refus tombe **avant** le dépôt Drive."""
    etude, type_document = etude_et_type

    reponse = _importer(client, entetes_manage, etude, type_document, statut=None)

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "validation_error"
    assert corps["details"]["errors"][0]["loc"] == ["body", "statut"]
    assert drive_simule.fichiers == []
    assert list(evenements_audit(db)) == []


def test_adm02_un_statut_hors_domaine_est_refuse_sans_rien_deposer(
    client, entetes_manage, etude_et_type, drive_simule, db: Session
):
    """Le choix se fait dans la liste des statuts existants : « archive » n'en est pas."""
    etude, type_document = etude_et_type

    reponse = _importer(client, entetes_manage, etude, type_document, statut="archive")

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["code"] == "validation_error"
    assert drive_simule.fichiers == []
    assert list(evenements_audit(db)) == []


# --- Refus (gardes) ----------------------------------------------------------------------


def test_adm02_une_etude_inconnue_est_refusee_sans_rien_deposer(
    client, entetes_manage, make_type_document, drive_simule, db: Session
):
    """Tout ce qui peut refuser l'import est vérifié **avant** le dépôt Drive."""
    type_document = make_type_document(code="CX")

    reponse = client.post(
        RACINE,
        headers=entetes_manage,
        files={"fichier": ("convention.pdf", CONTENU, "application/pdf")},
        data={"etude_id": 999999, "type_document_id": type_document.id, "statut": "brouillon"},
    )

    assert reponse.status_code == 404, reponse.text
    assert drive_simule.fichiers == []
    assert list(evenements_audit(db)) == []


def test_adm02_un_type_archive_est_refuse(
    client, entetes_manage, make_etude, make_type_document, drive_simule
):
    """Un type archivé (ADM-03) ne doit plus recevoir de nouveaux documents."""
    etude = make_etude(numero="0421")
    type_document = make_type_document(code="OLD", archive=True)

    reponse = _importer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 400, reponse.text
    assert erreur(reponse)["details"]["code"] == "OLD"
    assert drive_simule.fichiers == []


def test_adm02_un_chemin_dans_le_nom_de_fichier_est_neutralise(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Le nom vient du poste de l'utilisateur : il ne décide pas de l'emplacement du dépôt. Un
    nom saisi non plus : ses barres obliques deviennent des tirets."""
    etude, type_document = etude_et_type

    corps = _importer(
        client,
        entetes_manage,
        etude,
        type_document,
        depose="../../etc/convention.pdf",
        nom="../etc/CE signée",
    ).json()

    assert corps["nom_fichier"] == "..-etc-CE signée.pdf"


def test_adm02_le_fichier_importe_est_nomme_comme_un_document_genere(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Sans nom saisi, le nom d'un document généré du même type (§15.29), avec l'extension du
    fichier déposé ; le nom du poste ne sert qu'au contrôle du format."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document, depose="scan 12.PDF").json()

    assert corps["nom_fichier"] == "0421 - CE - Convention d'étude.PDF"
    assert drive_simule.fichiers[-1]["name"] == "0421 - CE - Convention d'étude.PDF"


@pytest.mark.parametrize(
    ("saisi", "attendu"),
    [
        ("CE signée par le client", "CE signée par le client.pdf"),
        ("CE signée.PDF", "CE signée.pdf"),
        ("   ", "0421 - CE - Convention d'étude.pdf"),
        (".pdf", "0421 - CE - Convention d'étude.pdf"),
        ("rapport.", "rapport.pdf"),
    ],
)
def test_adm02_le_nom_saisi_remplace_le_nom_standard(
    client, entetes_manage, etude_et_type, drive_simule, saisi: str, attendu: str
):
    """Un nom saisi l'emporte ; il reçoit l'extension du fichier déposé s'il ne la porte pas.
    Vide ou blanc, c'est le nom standard."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document, nom=saisi).json()

    assert corps["nom_fichier"] == attendu


@pytest.mark.parametrize("saisi", [None, "   ", ".pdf"])
def test_15_59_un_autre_document_sans_nom_saisi_est_refuse_sans_rien_deposer(
    client, entetes_manage, make_etude, type_reference, drive_simule, saisi: str | None
):
    """§15.59 : l'autre document n'a pas de nom par défaut — `422` sur `nom`, avant le Drive."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    champs = {} if saisi is None else {"nom": saisi}

    reponse = _importer(client, entetes_manage, etude, type_reference("AUTRE"), **champs)

    assert reponse.status_code == 422
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "nom"]
    assert drive_simule.fichiers == []


def test_15_59_un_autre_document_porte_son_nom_et_rejoint_les_autres_documents_de_la_carte(
    client, entetes_manage, requete_carte, make_etude, type_reference, drive_simule, make_liaison
):
    """§15.59 : importé sous le nom saisi, dans le dossier de l'étude, et listé dans la carte
    avec les documents d'étude (section des autres familles)."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    corps = _importer(
        client, entetes_manage, etude, type_reference("AUTRE"), nom="Charte fournisseur Airbus"
    ).json()

    assert corps["nom_fichier"] == "Charte fournisseur Airbus.pdf"
    # Pas de nom standard à proposer au renommage : il ne dirait pas ce qu'est le document.
    assert corps["nom_standard"] is None
    carte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_manage
    ).json()["documents"]
    assert [document["nom_fichier"] for document in carte["autres"]] == [
        "Charte fournisseur Airbus.pdf"
    ]


def test_adm02_un_nom_saisi_trop_long_garde_son_extension(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Le nom est borné avant l'extension, qui n'est jamais coupée."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document, nom="x" * 255).json()

    assert corps["nom_fichier"] == "x" * 251 + ".pdf"


def test_auth02_un_read_ne_peut_pas_importer(
    client, entetes_read, etude_et_type, drive_simule, db: Session
):
    """AUTH-02 : l'import est une écriture — `manage` seulement."""
    etude, type_document = etude_et_type

    reponse = _importer(client, entetes_read, etude, type_document)

    assert reponse.status_code == 403, reponse.text
    assert drive_simule.fichiers == []
    assert list(evenements_audit(db)) == []


# --- Indisponibilité du Drive (NFR-06) ---------------------------------------------------


def test_nfr06_drive_indisponible_ne_reference_rien(
    client, entetes_manage, etude_et_type, drive_simule, db: Session
):
    """NFR-06 : `502` nommant le service, aucune ligne en base, aucune entrée d'audit."""
    etude, type_document = etude_et_type
    drive_simule.erreur = erreur_http(503)

    reponse = _importer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 502, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "external_service_unavailable"
    assert corps["details"]["service"] == "drive"
    assert client.get(RACINE, headers=entetes_manage).json()["total"] == 0
    assert list(evenements_audit(db)) == []


def test_nfr06_une_cle_de_service_corrompue_repond_502_drive(
    client, entetes_manage, etude_et_type, monkeypatch: pytest.MonkeyPatch, db: Session
):
    """M8 : une `private_key` illisible sortait en `500` — c'est un `502 service=drive`.

    Sans `drive_simule` : c'est le vrai `_construire_service` qui échoue, avant tout appel
    réseau, au décodage de la clé.
    """
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", CLE_PRIVEE_CORROMPUE)
    get_settings.cache_clear()
    etude, type_document = etude_et_type

    reponse = _importer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"] == {
        "service": "drive",
        "raison": "configuration_invalide",
        "service_libelle": "Google Drive",
    }
    assert list(evenements_audit(db, action="document.import")) == []


def test_int03_le_client_drive_est_partage_d_un_import_a_l_autre(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Un client Drive par processus : le second import retrouve le dossier **en cache**.

    Un client neuf à chaque import rendait le cache de dossiers et le verrou de création
    inopérants — deux imports simultanés pouvaient créer deux `0421 - CE`. Le premier import
    crée `ETIC Docs/Etudes/0421 - CE` et y dépose le fichier (ADM-02, INT-03, §5.1.1).
    """
    etude, type_document = etude_et_type
    assert _importer(client, entetes_manage, etude, type_document).status_code == 201
    recherches_apres_premier = len(drive_simule.parametres("list"))

    reponse = _importer(client, entetes_manage, etude, type_document, nom="Annexe")

    assert reponse.status_code == 201, reponse.text
    assert len(drive_simule.parametres("list")) == recherches_apres_premier
    assert drive_simule.dossiers_crees() == ["Etudes", "0421 - CE"]
    assert [fichier["name"] for fichier in drive_simule.fichiers] == [
        "0421 - CE - Convention d'étude.pdf",
        "Annexe.pdf",
    ]


# --- Refus de l'import faute de synchronisation (MET-10, cahier §5.1.1) -----------------


def test_met10_hubspot_indisponible_refuse_l_import(
    client,
    entetes_manage,
    etude_et_type,
    drive_simule,
    transaction_hubspot,
    contacts_hubspot,
    db: Session,
    caplog,
):
    """HubSpot en `503` : l'import est **refusé** (502), rien n'est déposé ni écrit.

    L'import suivait une exception — il était maintenu, la resynchronisation sautée —, au motif
    que le dossier Drive était désigné par l'identifiant en base. Les documents intervenants
    ont périmé ce motif (leur dossier est nommé depuis HubSpot, MET-18) : l'import suit
    désormais MET-10 comme toute autre action. L'incident reste journalisé (NFR-06).
    """
    etude, type_document = etude_et_type
    transaction_hubspot(statut_http=503)
    contacts_hubspot(statut_http=503)

    with caplog.at_level(logging.ERROR, logger="app.main"):
        reponse = _importer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 502, reponse.text
    (incident,) = [r for r in caplog.records if r.getMessage() == "integration_error_non_traduite"]
    assert incident.service == "hubspot"
    assert erreur(reponse)["details"]["service"] == "hubspot"
    assert drive_simule.fichiers == []
    assert db.query(Document).count() == 0
    assert evenements_audit(db, action="document.import") == []
    assert evenements_audit(db, action="json.resynchronisation") == []


def test_une_etude_incoherente_refuse_l_import(
    client,
    entetes_manage,
    etude_et_type,
    drive_simule,
    transaction_hubspot,
    contacts_hubspot,
    db: Session,
    caplog,
):
    """Transaction renommée : la resynchronisation refuse (MET-15), donc l'import aussi.

    Même verdict que MET-10 sur toute autre action (`test_synchronisation_action.py`) : une
    règle unique, plus d'exception à faire tenir avec elle (décision du 2026-09-24, cahier
    §5.1.1). L'incohérence, elle, est consignée et l'incident journalisé — un refus muet
    laisserait l'utilisateur sans rien à corriger.
    """
    etude, type_document = etude_et_type
    transaction_hubspot("9999 - Transaction renommée dans HubSpot")
    contacts_hubspot()

    with caplog.at_level(logging.WARNING, logger="app.services.etudes_json"):
        reponse = _importer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["code"] == "study_number_mismatch"
    assert drive_simule.fichiers == []
    assert db.query(Document).count() == 0
    assert evenements_audit(db, action="document.import") == []
    assert evenements_audit(db, action="json.resynchronisation") == []
    assert [e.details["nature"] for e in evenements_audit(db, action="incoherence.detection")] == [
        "numero_divergent"
    ]
    # Le constat survit au 409 : l'incohérence est en base.
    assert [ligne.nature for ligne in db.query(Incoherence)] == ["numero_divergent"]
    (refus,) = [
        r
        for r in caplog.records
        if r.getMessage() == "resynchronisation refusée : étude incohérente avec sa transaction"
    ]
    assert refus.etude_id == etude.id


# --- Contrôle du format (liste blanche, type établi par le serveur) ----------------------


@pytest.mark.parametrize(
    ("nom", "contenu"),
    [
        ("page.html", b"<html><script>alert(1)</script></html>"),
        ("image.svg", b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>'),
        ("sans_extension", b"%PDF-1.7"),
    ],
)
def test_adm02_un_format_hors_liste_blanche_est_refuse_sans_rien_deposer(
    client, entetes_manage, etude_et_type, drive_simule, nom: str, contenu: bytes
):
    """HTML, SVG ou fichier sans extension : refusés avant tout dépôt Drive."""
    etude, type_document = etude_et_type

    reponse = client.post(
        RACINE,
        headers=entetes_manage,
        files={"fichier": (nom, contenu, "application/pdf")},
        data={"etude_id": etude.id, "type_document_id": type_document.id, "statut": "brouillon"},
    )

    assert reponse.status_code == 400, reponse.text
    assert erreur(reponse)["details"]["raison"] == "format_non_accepte"
    assert drive_simule.fichiers == []


@pytest.mark.parametrize("nom", ["facture.pdf", "photo.jpg", "rapport.docx"])
def test_adm02_un_contenu_deguise_est_refuse_sans_rien_deposer(
    client, entetes_manage, etude_et_type, drive_simule, nom: str
):
    """Un HTML renommé et déclaré sous un type de confiance ne passe pas : le contenu fait foi."""
    etude, type_document = etude_et_type

    reponse = client.post(
        RACINE,
        headers=entetes_manage,
        files={"fichier": (nom, b"<html><script>alert(1)</script></html>", "image/jpeg")},
        data={"etude_id": etude.id, "type_document_id": type_document.id, "statut": "brouillon"},
    )

    assert reponse.status_code == 400, reponse.text
    assert erreur(reponse)["details"]["raison"] == "contenu_incoherent"
    assert drive_simule.fichiers == []


def test_adm02_le_type_mime_declare_par_le_client_est_ignore(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Le type transmis au Drive est déduit de l'extension vérifiée, jamais recopié du client."""
    etude, type_document = etude_et_type

    reponse = client.post(
        RACINE,
        headers=entetes_manage,
        files={"fichier": ("convention.pdf", CONTENU, "text/html")},
        data={"etude_id": etude.id, "type_document_id": type_document.id, "statut": "brouillon"},
    )

    assert reponse.status_code == 201, reponse.text
    televersements = [
        appel for appel in drive_simule.parametres("create") if appel.get("media_body") is not None
    ]
    assert televersements[-1]["media_body"].mimetype() == "application/pdf"


# --- MET-16 : documents intervenants ------------------------------------------------------
#
# « Un document intervenant désigne un intervenant de l'étude, par son identifiant de contact
# HubSpot, présent dans le bloc Personnes du JSON au moment de son import » (§5.3). Les
# intervenants de l'étude viennent de la resynchronisation que l'import déclenche : ce sont les
# contacts que HubSpot associe à la transaction sous le libellé « Intervenant.e ».

CONTACT_JEANNE = "CONTACT-JEANNE"
CONTACT_INCONNU = "CONTACT-ETRANGER"


@pytest.fixture
def etude_avec_intervenant(
    make_etude, type_reference, transaction_hubspot, contacts_hubspot, entreprise_hubspot
):
    """Une étude dont HubSpot associe Jeanne Martin comme **intervenante**, et un type RM.

    Les libellés déclarés sont les **noms internes** HubSpot : `intervenant` ici, traduit par
    `services/roles_hubspot.py`. Prénom et nom ne servent qu'à nommer le dossier Drive — ils ne
    sont persistés nulle part (MET-18, NFR-05).
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    recapitulatif = type_reference("RM")
    transaction_hubspot()
    contacts_hubspot(
        ((CONTACT_JEANNE, ("Intervenant.e",), {"firstname": "Jeanne", "lastname": "Martin"}),)
    )
    entreprise_hubspot()
    return etude, recapitulatif


def test_met16_un_rm_atterrit_dans_le_dossier_de_son_intervenant(
    client, entetes_manage, etude_avec_intervenant, drive_simule, db: Session
):
    """INT-03 : `ETIC Docs/Etudes/0421 - CE/Intervenants/Jeanne Martin`, créé s'il n'existe pas."""
    etude, recapitulatif = etude_avec_intervenant

    reponse = _importer(
        client, entetes_manage, etude, recapitulatif, hubspot_contact_id=CONTACT_JEANNE
    )

    assert reponse.status_code == 201, reponse.text
    assert drive_simule.dossiers_crees() == ["Etudes", "0421 - CE", "Intervenants", "Jeanne Martin"]
    assert reponse.json()["hubspot_contact_id"] == CONTACT_JEANNE


def test_met16_un_rm_importe_porte_le_numero_de_son_intervenant(
    client, entetes_manage, etude_avec_intervenant, drive_simule
):
    """§15.29 : le premier RM de l'intervenant lui donne le n° 1, que son nom porte comme celui
    d'un RM généré ; un second RM de la même personne le reprend. Le nom ne dit rien de la
    personne : c'est son dossier qui la désigne (MET-18)."""
    etude, recapitulatif = etude_avec_intervenant

    noms = [
        _importer(
            client, entetes_manage, etude, recapitulatif, hubspot_contact_id=CONTACT_JEANNE
        ).json()["nom_fichier"]
        for _ in range(2)
    ]

    assert noms == ["0421 - RM1 - Récapitulatif de mission.pdf"] * 2


def test_met16_le_rm_apparait_sous_son_intervenant_dans_l_explorateur(
    client, entetes_manage, etude_avec_intervenant, drive_simule
):
    """Seconde moitié du critère : filtrable par intervenant dans l'admin (ADM-01)."""
    etude, recapitulatif = etude_avec_intervenant
    _importer(client, entetes_manage, etude, recapitulatif, hubspot_contact_id=CONTACT_JEANNE)

    liste = client.get(
        RACINE, params={"intervenant": CONTACT_JEANNE}, headers=entetes_manage
    ).json()

    assert [ligne["type_code"] for ligne in liste["items"]] == ["RM"]
    assert liste["items"][0]["hubspot_contact_id"] == CONTACT_JEANNE


def test_met18_ni_le_prenom_ni_le_nom_de_l_intervenant_n_entrent_en_base(
    client, entetes_manage, etude_avec_intervenant, drive_simule, db: Session
):
    """MET-18 / NFR-05 : le nom sert à nommer un dossier Drive, puis disparaît — ni colonne,
    ni payload JSON, ni entrée d'audit ne le portent. NFR-04 : l'entrée d'audit de l'import
    porte l'identifiant de contact, jamais le nom."""
    etude, recapitulatif = etude_avec_intervenant
    _importer(client, entetes_manage, etude, recapitulatif, hubspot_contact_id=CONTACT_JEANNE)

    assert not base_contient("Jeanne")
    assert not base_contient("Martin")
    assert base_contient(CONTACT_JEANNE)
    entree = evenements_audit(db, action="document.import")[-1]
    assert entree.details["hubspot_contact_id"] == CONTACT_JEANNE, "NFR-04 : audit de l'import"
    assert "Jeanne" not in str(entree.details), "NFR-04 : audit de l'import"


def test_met16_un_rm_sans_intervenant_est_refuse_sans_rien_deposer(
    client, entetes_manage, etude_avec_intervenant, drive_simule, db: Session
):
    """« Import d'un RM sans intervenant → refus explicite » : 422 sur le champ fautif, et
    rien n'est déposé sur le Drive."""
    etude, recapitulatif = etude_avec_intervenant

    reponse = _importer(client, entetes_manage, etude, recapitulatif)

    assert reponse.status_code == 422, reponse.text
    details = erreur(reponse)["details"]
    assert details["errors"][0]["loc"] == ["body", "hubspot_contact_id"]
    assert details["errors"][0]["type"] == "intervenant_obligatoire"
    assert drive_simule.fichiers == []


@pytest.mark.parametrize("sorte", ["rm_de_reference", "type_libre_intervenant"])
def test_met04_la_cible_du_type_exige_l_intervenant(
    client,
    entetes_manage,
    etude_avec_intervenant,
    types_reference,
    make_type_document,
    drive_simule,
    sorte: str,
):
    """MET-04 amendée : c'est la cible du type qui exige l'intervenant — celle de sa nature pour
    le RM semé, celle de sa famille pour un type libre de la famille `intervenant`."""
    etude, _ = etude_avec_intervenant
    type_document = (
        types_reference["RM"]
        if sorte == "rm_de_reference"
        else make_type_document(code="MI", famille="intervenant")
    )

    sans = _importer(client, entetes_manage, etude, type_document)
    avec = _importer(
        client, entetes_manage, etude, type_document, hubspot_contact_id=CONTACT_JEANNE
    )

    assert sans.status_code == 422, sans.text
    assert erreur(sans)["details"]["errors"][0]["type"] == "intervenant_obligatoire"
    assert avec.status_code == 201, avec.text
    assert avec.json()["hubspot_contact_id"] == CONTACT_JEANNE


def test_met04_un_type_de_reference_sans_cible_ne_designe_pas_d_intervenant(
    client, entetes_manage, etude_avec_intervenant, types_reference, drive_simule
):
    etude, _ = etude_avec_intervenant

    reponse = _importer(
        client, entetes_manage, etude, types_reference["NDA"], hubspot_contact_id=CONTACT_JEANNE
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "intervenant_non_attendu"
    assert drive_simule.fichiers == []


def test_met16_un_rm_pour_un_contact_hors_etude_est_refuse_sans_rien_deposer(
    client, entetes_manage, etude_avec_intervenant, drive_simule
):
    """« … ou pour un contact qui n'est pas intervenant de l'étude → refus explicite »."""
    etude, recapitulatif = etude_avec_intervenant

    reponse = _importer(
        client, entetes_manage, etude, recapitulatif, hubspot_contact_id=CONTACT_INCONNU
    )

    assert reponse.status_code == 422, reponse.text
    details = erreur(reponse)["details"]
    assert details["errors"][0]["type"] == "intervenant_hors_etude"
    assert drive_simule.fichiers == []


def test_met16_un_document_d_une_autre_famille_ne_designe_aucun_intervenant(
    client, entetes_manage, etude_avec_intervenant, type_reference, drive_simule
):
    """« Un document d'une autre famille ne désigne aucun intervenant » : le poser sur une
    convention d'étude est refusé, pas ignoré en silence."""
    etude, _ = etude_avec_intervenant
    convention = type_reference("CE")

    reponse = _importer(
        client, entetes_manage, etude, convention, hubspot_contact_id=CONTACT_JEANNE
    )

    assert reponse.status_code == 422, reponse.text
    details = erreur(reponse)["details"]
    assert details["errors"][0]["type"] == "intervenant_non_attendu"
    assert drive_simule.fichiers == []


def test_met16_un_document_d_une_autre_famille_reste_a_la_racine_de_l_etude(
    client, entetes_manage, etude_avec_intervenant, type_reference, drive_simule
):
    """Sans intervenant, rien ne change : la convention part dans `0421 - CE`, sans détour par
    `Intervenants/`."""
    etude, _ = etude_avec_intervenant
    convention = type_reference("CE")

    reponse = _importer(client, entetes_manage, etude, convention)

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["hubspot_contact_id"] is None
    assert drive_simule.dossiers_crees() == ["Etudes", "0421 - CE"]


def test_met16_un_intervenant_sans_nom_dans_hubspot_est_refuse(
    client,
    entetes_manage,
    make_etude,
    type_reference,
    drive_simule,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
):
    """Le dossier s'appelle `<Prénom Nom>` (INT-03) : sans aucun des deux, il n'y a pas de
    dossier à nommer, et déposer sous un nom vide perdrait le fichier."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    recapitulatif = type_reference("RM")
    transaction_hubspot()
    contacts_hubspot(((CONTACT_JEANNE, ("Intervenant.e",), {}),))
    entreprise_hubspot()

    reponse = _importer(
        client, entetes_manage, etude, recapitulatif, hubspot_contact_id=CONTACT_JEANNE
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "intervenant_sans_nom"
    assert drive_simule.fichiers == []


def test_met16_un_rm_sur_une_etude_sans_intervenant_est_refuse(
    client,
    entetes_manage,
    make_etude,
    type_reference,
    drive_simule,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
):
    """Une étude encore sans JSON reçoit le sien de la resynchronisation qui ouvre l'import ;
    la transaction n'associant aucun intervenant, le refus est explicite plutôt qu'un
    rattachement au hasard."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    recapitulatif = type_reference("RM")
    transaction_hubspot()
    contacts_hubspot()
    entreprise_hubspot()

    reponse = _importer(
        client, entetes_manage, etude, recapitulatif, hubspot_contact_id=CONTACT_JEANNE
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "intervenant_hors_etude"
    assert drive_simule.fichiers == []


def test_nfr06_hubspot_indisponible_bloque_un_import_intervenant(
    client,
    entetes_manage,
    make_etude,
    type_reference,
    drive_simule,
    db: Session,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
):
    """Le CRM tombe **après** la resynchronisation, au moment de nommer le dossier.

    Le dossier d'un intervenant s'appelle `<Prénom Nom>` (INT-03) et ces deux champs ne
    vivent que dans HubSpot (MET-18) : sans le CRM, il n'y a pas de dossier à nommer. L'import
    répond `502 service=hubspot` plutôt que de déposer sous un nom inventé, et rien n'est
    déposé. La resynchronisation, elle, a abouti : c'est bien la **lecture du nom** qui échoue
    — le second appel à HubSpot du même import.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    recapitulatif = type_reference("RM")
    transaction_hubspot()
    entreprise_hubspot()
    # Associations servies (la resynchronisation pose l'intervenant dans le JSON), lecture
    # groupée des contacts en panne : c'est elle qui porte `firstname` / `lastname`.
    contacts_hubspot(((CONTACT_JEANNE, ("Intervenant.e",), {}),)).mock(
        return_value=httpx.Response(503)
    )

    reponse = _importer(
        client, entetes_manage, etude, recapitulatif, hubspot_contact_id=CONTACT_JEANNE
    )

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "hubspot"
    assert drive_simule.fichiers == []
