"""Import manuel de documents — ADM-02, INT-03, INT-04, INT-07, NFR-04.

Critère d'acceptation d'ADM-02 : « après import, le document apparaît dans l'explorateur,
dans la carte HubSpot de la transaction liée et dans le bon dossier Drive ». C'est l'étape 3
du scénario de recette §13.2, et c'est ce que ce fichier vérifie de bout en bout : dépôt
Drive (simulé au niveau de l'API Google), référencement en base, apparition dans les deux
surfaces de lecture.

Le statut attribué à l'import reste un point ouvert (§15.3) : il est **paramétrable**, et ce
comportement-là est testé — pas une valeur devinée.
"""

from __future__ import annotations

import logging

import pytest
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Parametre
from tests.aides import chemin_avec_params, erreur, evenements_audit
from tests.faux_drive import CLE_PRIVEE_CORROMPUE, erreur_http

RACINE = "/api/v1/documents"
CONTENU = b"%PDF-1.7 convention"


@pytest.fixture(autouse=True)
def _hubspot(sources_externes) -> None:
    """L'import resynchronise d'abord le JSON d'étude (§5.1.1) : HubSpot doit répondre."""
    sources_externes()


@pytest.fixture
def etude_et_type(make_etude, make_type_document):
    """Une étude numérotée et un type actif : le minimum d'un import légitime."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    type_document = make_type_document(code="CE", libelle="Convention d'étude")
    return etude, type_document


def _importer(client, entetes, etude, type_document, *, nom="convention.pdf", **champs):
    return client.post(
        RACINE,
        headers=entetes,
        files={"fichier": (nom, CONTENU, "application/pdf")},
        data={"etude_id": etude.id, "type_document_id": type_document.id, **champs},
    )


# --- Chemin complet (ADM-02, INT-03, INT-04) --------------------------------------------


def test_adm02_le_fichier_est_depose_dans_le_dossier_de_l_etude(
    client, entetes_manage, etude_et_type, drive_simule
):
    """INT-03 / §5.1.1 : `ETIC Docs/Etudes/0421 - CE`, dossier créé s'il n'existe pas."""
    etude, type_document = etude_et_type

    reponse = _importer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    noms_dossiers = [
        appel["body"]["name"]
        for appel in drive_simule.parametres("create")
        if appel["body"].get("mimeType", "").endswith("folder")
    ]
    assert noms_dossiers == ["Etudes", "0421 - CE"]
    assert drive_simule.fichiers[-1]["name"] == "convention.pdf"


def test_int04_la_base_ne_stocke_que_la_reference(
    client, entetes_manage, etude_et_type, drive_simule, db: Session
):
    """INT-04 : identifiant Drive et métadonnées, **aucun contenu binaire**."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document).json()

    assert corps["drive_file_id"] == drive_simule.fichiers[-1]["id"]
    assert corps["lien_drive"].endswith(corps["drive_file_id"])
    from app.models import Document

    document = db.get(Document, corps["id"])
    assert not any("PDF" in str(valeur) for valeur in document.__dict__.values())


def test_adm02_le_document_apparait_dans_l_explorateur(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Première moitié du critère d'ADM-02 : visible dans l'explorateur (ADM-01)."""
    etude, type_document = etude_et_type
    _importer(client, entetes_manage, etude, type_document)

    liste = client.get(RACINE, params={"etude": etude.id}, headers=entetes_manage).json()

    assert [ligne["nom_fichier"] for ligne in liste["items"]] == ["convention.pdf"]
    assert liste["items"][0]["type_code"] == "CE"
    assert liste["items"][0]["etude_numero"] == "0421"


def test_adm02_le_document_apparait_dans_la_carte_de_la_transaction(
    client, entetes_manage, entetes_carte, etude_et_type, drive_simule, make_liaison
):
    """Seconde moitié : visible dans la carte, section « Documents d'étude » (HUB-01)."""
    etude, type_document = etude_et_type
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    _importer(client, entetes_manage, etude, type_document)

    chemin = chemin_avec_params(
        "/api/v1/carte/documents", hubspot_deal_id=etude.hubspot_deal_id, userId="HS-1"
    )
    carte = client.get(chemin, headers={**entetes_carte(chemin), **entetes_manage}).json()

    assert [document["nom_fichier"] for document in carte["contractuels"]] == ["convention.pdf"]
    assert carte["contractuels"][0]["lien_drive"]


def test_int07_une_facture_arrive_dans_la_section_tresorerie(
    client,
    entetes_manage,
    entetes_carte,
    make_etude,
    make_type_document,
    drive_simule,
    make_liaison,
):
    """INT-07 : « une FA importée apparaît dans la section Gestion trésorerie »."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    facture = make_type_document(code="FA", famille="tresorerie", role_destinataire="payeur")
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    _importer(client, entetes_manage, etude, facture, nom="facture.pdf")

    chemin = chemin_avec_params(
        "/api/v1/carte/documents", hubspot_deal_id=etude.hubspot_deal_id, userId="HS-1"
    )
    carte = client.get(chemin, headers={**entetes_carte(chemin), **entetes_manage}).json()

    assert [document["nom_fichier"] for document in carte["tresorerie"]] == ["facture.pdf"]
    assert carte["contractuels"] == []


def test_nfr04_l_import_est_journalise(
    client, entetes_manage, etude_et_type, drive_simule, db: Session
):
    """NFR-04 : `document.import`, avec l'acteur, la cible et de quoi retrouver le fichier."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document).json()

    (entree,) = evenements_audit(db, action="document.import")
    # L'import a d'abord resynchronisé le JSON d'étude (§5.1.1).
    assert len(evenements_audit(db, action="json.resynchronisation")) == 1
    assert entree.cible_type == "document"
    assert entree.cible_id == str(corps["id"])
    assert entree.acteur_id == "membre-gestionnaire"
    assert entree.details["etude_numero"] == "0421"
    assert entree.details["type_code"] == "CE"
    assert entree.details["drive_file_id"] == corps["drive_file_id"]


# --- Statut à l'import (§15.3, ADM-04) ---------------------------------------------------


def test_adm02_le_statut_par_defaut_vient_des_parametres(
    client, entetes_manage, etude_et_type, drive_simule
):
    """§15.3 n'est pas tranchée : le statut est **paramétrable**, pas deviné ni bloquant."""
    etude, type_document = etude_et_type
    client.put(
        "/api/v1/parametres/documents.statut_import_defaut",
        headers=entetes_manage,
        json={"valeur": "signe"},
    )

    corps = _importer(client, entetes_manage, etude, type_document).json()

    assert corps["statut"] == "signe"


def test_adm02_sans_parametre_le_statut_est_celui_de_la_machine_a_etats(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Base neuve : repli sur le statut initial (DATA-03), jamais sur une valeur inventée."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document).json()

    assert corps["statut"] == "brouillon"


def test_adm02_un_statut_explicite_prime(client, entetes_manage, etude_et_type, drive_simule):
    """Une facture déjà signée ne doit pas apparaître comme une action en attente."""
    etude, type_document = etude_et_type

    corps = _importer(client, entetes_manage, etude, type_document, statut="signe").json()

    assert corps["statut"] == "signe"


def test_adm02_un_parametre_hors_domaine_ne_bloque_pas_l_import(
    client, entetes_manage, etude_et_type, drive_simule, db: Session
):
    """Un paramètre hors domaine ne doit ni bloquer l'import ni écrire un statut hors `CHECK`.

    `PUT /parametres` le refuse désormais (422) : il ne peut venir que d'une valeur antérieure
    à cette validation, ou écrite hors API — d'où l'écriture directe en base.
    """
    etude, type_document = etude_et_type
    db.add(Parametre(cle="documents.statut_import_defaut", valeur="archive"))
    db.commit()

    corps = _importer(client, entetes_manage, etude, type_document).json()

    assert corps["statut"] == "brouillon"


# --- Refus (gardes) ----------------------------------------------------------------------


def test_adm02_une_etude_inconnue_est_refusee_sans_rien_deposer(
    client, entetes_manage, make_type_document, drive_simule, db: Session
):
    """Tout ce qui peut refuser l'import est vérifié **avant** le dépôt Drive."""
    type_document = make_type_document(code="CE")

    reponse = client.post(
        RACINE,
        headers=entetes_manage,
        files={"fichier": ("convention.pdf", CONTENU, "application/pdf")},
        data={"etude_id": 999999, "type_document_id": type_document.id},
    )

    assert reponse.status_code == 404, reponse.text
    assert drive_simule.fichiers == []
    assert list(evenements_audit(db)) == []


def test_adm02_un_type_desactive_est_refuse(
    client, entetes_manage, make_etude, make_type_document, drive_simule
):
    """Un type désactivé (ADM-03) ne doit plus recevoir de nouveaux documents."""
    etude = make_etude(numero="0421")
    type_document = make_type_document(code="OLD", actif=False)

    reponse = _importer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 400, reponse.text
    assert erreur(reponse)["details"]["code"] == "OLD"
    assert drive_simule.fichiers == []


def test_adm02_un_chemin_dans_le_nom_de_fichier_est_neutralise(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Le nom vient du poste de l'utilisateur : il ne décide pas de l'emplacement du dépôt."""
    etude, type_document = etude_et_type

    corps = _importer(
        client, entetes_manage, etude, type_document, nom="../../etc/convention.pdf"
    ).json()

    assert corps["nom_fichier"] == "convention.pdf"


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
        "reason": "configuration_invalide",
    }
    assert list(evenements_audit(db, action="document.import")) == []


def test_int03_le_client_drive_est_partage_d_un_import_a_l_autre(
    client, entetes_manage, etude_et_type, drive_simule
):
    """Un client Drive par processus : le second import retrouve le dossier **en cache**.

    Un client neuf à chaque import rendait le cache de dossiers et le verrou de création
    inopérants — deux imports simultanés pouvaient créer deux `0421 - CE`.
    """
    etude, type_document = etude_et_type
    assert _importer(client, entetes_manage, etude, type_document).status_code == 201
    recherches_apres_premier = len(drive_simule.parametres("list"))

    reponse = _importer(client, entetes_manage, etude, type_document, nom="annexe.pdf")

    assert reponse.status_code == 201, reponse.text
    assert len(drive_simule.parametres("list")) == recherches_apres_premier
    dossiers_crees = [
        appel["body"]["name"]
        for appel in drive_simule.parametres("create")
        if appel["body"].get("mimeType", "").endswith("folder")
    ]
    assert dossiers_crees == ["Etudes", "0421 - CE"]


# --- Indisponibilité de HubSpot (MET-09, décision §15.6) ---------------------------------


def test_met09_hubspot_indisponible_n_empeche_pas_l_import(
    client,
    entetes_manage,
    etude_et_type,
    drive_simule,
    transaction_hubspot,
    contacts_hubspot,
    db: Session,
    caplog,
):
    """HubSpot en `503` : l'import aboutit, la resynchronisation est sautée **et journalisée**.

    Le travail documentaire ne dépend pas du CRM (§15.6) ; mais une resynchronisation sautée
    en silence laisserait croire le JSON à jour.
    """
    etude, type_document = etude_et_type
    transaction_hubspot(statut_http=503)
    contacts_hubspot(statut_http=503)

    with caplog.at_level(logging.WARNING, logger="app.services.documents"):
        reponse = _importer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    assert drive_simule.fichiers[-1]["name"] == "convention.pdf"
    assert len(evenements_audit(db, action="document.import")) == 1
    assert list(evenements_audit(db, action="json.resynchronisation")) == []
    (sautee,) = [
        r for r in caplog.records if r.getMessage() == "resynchronisation sautée pendant un import"
    ]
    assert sautee.service == "hubspot"
    assert sautee.etude_id == etude.id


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
        data={"etude_id": etude.id, "type_document_id": type_document.id},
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
        data={"etude_id": etude.id, "type_document_id": type_document.id},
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
        data={"etude_id": etude.id, "type_document_id": type_document.id},
    )

    assert reponse.status_code == 201, reponse.text
    televersements = [
        appel for appel in drive_simule.parametres("create") if appel.get("media_body") is not None
    ]
    assert televersements[-1]["media_body"].mimetype() == "application/pdf"
