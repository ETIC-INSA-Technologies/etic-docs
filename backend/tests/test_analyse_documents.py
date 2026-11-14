"""Analyse des documents commerciaux — PHA-08, PHA-09, PHA-10 (cahier §5.6, §15.43 à §15.46).

Mêmes invariants que `test_analyse_phasage.py` : aucun appel réseau (IA factice, Drive simulé
au niveau de l'API Google, HubSpot au niveau HTTP), et rien d'écrit avant la confirmation.

Le double du fournisseur rejoue la mise à jour de la fiche de l'étude de façon déterministe
(`factice.fusion_avec_fiche`) : un test programme ce que le **document** écrit, et ce que le
document ne dit pas est repris de la fiche — comme le fournisseur réel suit son introduction.
"""

from __future__ import annotations

import copy
import json
from typing import Any, get_args

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core import constants, natures
from app.core.constants import ORIGINE_DOCUMENT_GENERE
from app.integrations.ia.base import TAILLE_MAX_PDF_OCTETS
from app.models import AnalysePhasage, Document, Etude, EtudeJson
from app.schemas.etude_json.v7 import SourceAnalyse
from app.schemas.extraction_phasage import ExtractionPhasage
from app.schemas.generation import CorrectionGenerationIn
from app.services import audit, nommage
from tests import HOTE_HUBSPOT
from tests.aides import erreur, evenements_audit
from tests.conftest import MOTIF_TRANSACTION_HUBSPOT
from tests.faux_drive import MIME_PRESENTATION
from tests.phasage_exemples import (
    JEANNE,
    PAUL,
    PDF_PHASAGE,
    PROPRIETES_CONCORDANTES,
    extraction_complete,
    installateur_hubspot,
)

RACINE = "/api/v1/phasage"

#: Dates de la transaction : la signature, et une fin d'étude que la CE va repousser.
DATES_HUBSPOT = {"date_signature": "2026-11-02", "date_de_fin": "2027-02-28"}


@pytest.fixture
def etude(make_etude) -> Etude:
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def hubspot(transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire):
    return installateur_hubspot(
        transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
    )


@pytest.fixture
def ecrivable(hubspot, transaction_hubspot_modifiable, lignes_hubspot):
    """Une transaction dont les montants et les dates s'écrivent : rend les `PATCH` reçus."""

    def _installer(**proprietes: str) -> list[dict[str, str]]:
        toutes = {**PROPRIETES_CONCORDANTES, **DATES_HUBSPOT, **proprietes}
        hubspot(proprietes=toutes)
        return transaction_hubspot_modifiable(toutes)

    return _installer


def _document(
    db: Session,
    etude: Etude,
    type_reference,
    drive_simule,
    *,
    code: str = "CE",
    mime_type: str = MIME_PRESENTATION,
    nom: str = "0421 - CE - Refonte",
    origine: str = ORIGINE_DOCUMENT_GENERE,
    contenu: bytes = b"",
) -> Document:
    """Un document de l'étude, son fichier dans le Drive simulé : par défaut, une CE générée
    — un Google Slides retouché à la main."""
    fichier = drive_simule.ajouter_fichier(
        nom, parents=("dossier-etude",), mime_type=mime_type, texte="Convention", contenu=contenu
    )
    document = Document(
        etude_id=etude.id,
        type_document_id=type_reference(code).id,
        drive_file_id=fichier,
        nom_fichier=nom,
        statut="brouillon",
        origine=origine,
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def _deposer(client, entetes, etude, **champs):
    return client.post(
        RACINE,
        headers=entetes,
        files={"fichier": ("phasage.pdf", PDF_PHASAGE, "application/pdf")},
        data={"etude_id": etude.id, **champs},
    )


def _lancer(client, entetes, etude, document, **champs):
    return client.post(
        f"{RACINE}/{etude.id}/document",
        headers=entetes,
        json={"document_id": document.id, **champs},
    )


def _analyse(db: Session, etude) -> AnalysePhasage:
    db.expire_all()
    return db.query(AnalysePhasage).filter(AnalysePhasage.etude_id == etude.id).one()


def _json(db: Session, etude) -> dict[str, Any]:
    db.expire_all()
    return dict(db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one().payload)


def _etat(client, entetes, etude) -> dict[str, Any]:
    return client.get(f"{RACINE}/{etude.id}", headers=entetes).json()


def _fichiers_crees(drive_simule) -> list[str]:
    return [
        appel["body"]["name"]
        for appel in drive_simule.parametres("create")
        if not appel["body"].get("mimeType", "").endswith("folder")
    ]


def _mis_a_la_corbeille(drive_simule) -> set[str]:
    return {
        str(appel["fileId"])
        for appel in drive_simule.parametres("update")
        if (appel.get("body") or {}).get("trashed")
    }


# --- Contrat --------------------------------------------------------------------------------


def test_les_sources_suivent_les_natures_analysables():
    """PHA-08 : le `CHECK`, le bloc `phasage` du JSON et l'API disent les mêmes sources que le
    registre des natures."""
    sources = (constants.SOURCE_ANALYSE_PHASAGE, *natures.NATURES_ANALYSABLES)
    assert sources == constants.SOURCES_ANALYSE
    assert get_args(SourceAnalyse) == constants.SOURCES_ANALYSE


@pytest.mark.parametrize(
    ("nature", "contrat", "admise"),
    [
        ("CE", "CE", True),
        ("CE", "BC", False),
        ("BC", "BC", True),
        ("BC", "CE", False),
        ("PC", "CE", True),
        ("PC", "BC", True),
        ("PC", "CC", False),
        ("CE", "CC", False),
        ("BC", "CC", False),
        ("CC", "CC", True),
        ("CC", "CE", False),
        ("CC", "BC", False),
        ("CCAV", "CC", False),
        ("CEAV", "CE", False),
        (None, "CE", False),
    ],
)
def test_pha08_la_ce_sous_une_ce_le_bc_sous_un_bc_la_pc_sous_l_une_ou_l_autre(
    nature, contrat, admise
):
    assert natures.source_analyse_admise(nature, contrat) is admise


@pytest.mark.parametrize(
    ("source", "attendu"),
    [
        ("phasage", "2392 - Phasage - Refonte.pdf"),
        ("BC", "2392 - BC (source) - Refonte.pdf"),
        ("PC", "2392 - PC (source) - Refonte.pdf"),
        ("CC", "2392 - CC (source) - Refonte.pdf"),
    ],
)
def test_pha08_un_fichier_depose_est_nomme_selon_sa_nature(source, attendu):
    assert nommage.nom_fichier_depot(Etude(numero="2392", titre="Refonte"), source) == attendu


# --- PHA-08 : sources -----------------------------------------------------------------------


def test_pha08_une_ce_en_slides_s_analyse_sans_creer_de_fichier(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    """CA de PHA-08 : le choix de la CE — un Google Slides retouché à la main — lance une
    analyse sans créer de fichier dans le Drive ; l'analyse désigne la CE et dit sa source."""
    hubspot()
    ce = _document(db, etude, type_reference, drive_simule)
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    reponse = _lancer(client, entetes_manage, etude, ce)

    assert reponse.status_code == 200, reponse.text
    assert (reponse.json()["source"], reponse.json()["document_id"]) == ("CE", ce.id)
    assert reponse.json()["fichier"] == ce.nom_fichier
    assert reponse.json()["lien_drive"].endswith(ce.drive_file_id)
    assert _fichiers_crees(drive_simule) == []
    assert [appel["fileId"] for appel in drive_simule.parametres("export_media")] == [
        ce.drive_file_id
    ]
    (demande,) = ia_factice.appels
    assert demande.nature == "CE"
    assert demande.document.contenu.startswith(b"%PDF")
    ligne = _analyse(db, etude)
    assert (ligne.source, ligne.document_id, ligne.drive_file_id) == ("CE", ce.id, ce.drive_file_id)
    assert ligne.etat == "prete"
    (depot,) = evenements_audit(db, action=audit.ACTION_PHASAGE_DEPOT)
    assert (depot.details["source"], depot.details["document_id"]) == ("CE", ce.id)


def test_pha08_une_analyse_suivante_laisse_le_document_intact(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    """CA de PHA-08 : l'analyse qui remplace celle d'une CE ne met pas la CE à la corbeille —
    seul un fichier déposé y part."""
    hubspot()
    ce = _document(db, etude, type_reference, drive_simule)
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_complete()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _lancer(client, entetes_manage, etude, ce)

    reponse = _deposer(client, entetes_manage, etude, nature="phasage", reprise="true")

    assert reponse.status_code == 200, reponse.text
    assert ce.drive_file_id not in _mis_a_la_corbeille(drive_simule)
    assert db.get(Document, ce.id) is not None
    assert _analyse(db, etude).source == "phasage"


def test_pha08_l_analyse_d_un_document_supprime_ne_jette_pas_son_fichier(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    """Le document supprimé, l'analyse ne le désigne plus (`document_id` nul) : elle sait encore
    que son fichier n'a pas été déposé, et l'analyse qui la remplace ne le jette pas."""
    hubspot()
    ce = _document(db, etude, type_reference, drive_simule)
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_complete()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _lancer(client, entetes_manage, etude, ce)
    analyse = _analyse(db, etude)
    analyse.document_id = None
    db.delete(db.get(Document, ce.id))
    db.commit()

    reponse = _deposer(client, entetes_manage, etude, nature="phasage", reprise="true")

    assert reponse.status_code == 200, reponse.text
    assert ce.drive_file_id not in _mis_a_la_corbeille(drive_simule)


def test_pha08_un_pdf_importe_trop_lourd_est_refuse_sans_etre_telecharge(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    """PHA-01, PHA-08 : la taille que le Drive donne d'un PDF importé le refuse avant de le
    télécharger — rien n'est lu, rien n'est créé."""
    hubspot()
    pc = _document(
        db,
        etude,
        type_reference,
        drive_simule,
        code="PC",
        mime_type="application/pdf",
        nom="PC signee.pdf",
        origine="importe",
        contenu=PDF_PHASAGE,
    )
    drive_simule._fichier(pc.drive_file_id)["size"] = str(TAILLE_MAX_PDF_OCTETS + 1)

    reponse = _lancer(client, entetes_manage, etude, pc)

    assert reponse.status_code == 400
    assert erreur(reponse)["details"]["raison"] == "fichier_trop_volumineux"
    assert drive_simule.parametres("get_media") == []
    assert db.query(AnalysePhasage).count() == 0


def test_pha08_un_pdf_importe_est_lu_tel_quel(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    hubspot()
    pc = _document(
        db,
        etude,
        type_reference,
        drive_simule,
        code="PC",
        mime_type="application/pdf",
        nom="PC signee.pdf",
        origine="importe",
        contenu=PDF_PHASAGE,
    )
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    reponse = _lancer(client, entetes_manage, etude, pc)

    assert reponse.status_code == 200, reponse.text
    assert drive_simule.parametres("export_media") == []
    assert ia_factice.appels[0].document.contenu == PDF_PHASAGE
    assert ia_factice.appels[0].nature == "PC"


def test_pha08_un_depot_sans_nature_est_refuse(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """CA de PHA-08 : la nature se choisit, sans valeur présélectionnée."""
    hubspot()

    reponse = _deposer(client, entetes_manage, etude)

    assert reponse.status_code == 422
    assert db.query(AnalysePhasage).count() == 0
    assert _fichiers_crees(drive_simule) == []


def test_pha08_un_pdf_depose_comme_pc_est_nomme_comme_tel(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    reponse = _deposer(client, entetes_manage, etude, nature="PC")

    assert reponse.status_code == 200, reponse.text
    assert _fichiers_crees(drive_simule) == ["0421 - PC (source) - Transaction.pdf"]
    assert (reponse.json()["source"], reponse.json()["document_id"]) == ("PC", None)
    assert ia_factice.appels[0].nature == "PC"


def test_pha08_un_bc_n_est_ni_propose_ni_admis_sur_une_etude_ce(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    """CA de PHA-08 : un BC n'est pas proposé sur une étude CE — ni parmi ses documents, ni au
    dépôt ; la CE et la PC, elles, le sont."""
    hubspot()
    bc = _document(db, etude, type_reference, drive_simule, code="BC", nom="BC")
    ce = _document(db, etude, type_reference, drive_simule, code="CE", nom="CE")
    _document(db, etude, type_reference, drive_simule, code="NDA", nom="NDA")

    etat = _etat(client, entetes_manage, etude)
    proposes = etat["documents_analysables"]
    lance = _lancer(client, entetes_manage, etude, bc)
    depose = _deposer(client, entetes_manage, etude, nature="BC")

    assert [document["id"] for document in proposes] == [ce.id]
    assert proposes[0]["nature"] == "CE"
    assert etat["natures"] == ["phasage", "PC", "CE"]
    assert lance.status_code == 409
    assert erreur(lance)["details"]["raison"] == "document_non_analysable"
    assert depose.status_code == 422
    assert erreur(depose)["details"]["errors"][0]["loc"][-1] == "nature"
    assert db.query(AnalysePhasage).count() == 0


def test_pha08_un_document_trop_lourd_pour_l_export_est_refuse_avec_la_consigne(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    """PHA-08 : au-delà de 10 Mo, le Drive n'exporte pas — refus, avec la consigne d'exporter
    le document en PDF et de le déposer ; rien n'est créé."""
    hubspot()
    ce = _document(db, etude, type_reference, drive_simule)
    drive_simule.exports_trop_volumineux.add(ce.drive_file_id)

    reponse = _lancer(client, entetes_manage, etude, ce)

    assert reponse.status_code == 400
    assert erreur(reponse)["details"]["raison"] == "export_trop_volumineux"
    assert "déposez-le" in erreur(reponse)["message"]
    assert db.query(AnalysePhasage).count() == 0
    assert ia_factice.appels == ()


def test_pha08_un_document_importe_hors_pdf_n_est_pas_propose(
    client, entetes_manage, etude, type_reference, drive_simule, db
):
    _document(
        db,
        etude,
        type_reference,
        drive_simule,
        code="PC",
        mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        nom="PC.pptx",
        origine="importe",
    )

    assert _etat(client, entetes_manage, etude)["documents_analysables"] == []


def test_pha08_la_carte_lance_l_analyse_d_un_document(
    requete_carte,
    entetes_write,
    liaison_carte,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    type_reference,
    db,
):
    hubspot()
    ce = _document(db, etude, type_reference, drive_simule)
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    reponse = requete_carte(
        "/api/v1/carte/phasage/document",
        methode="POST",
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "document_id": ce.id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["source"] == "CE"
    assert _fichiers_crees(drive_simule) == []


# --- PHA-09 : mise à jour plutôt que remplacement -------------------------------------------


def _ce_retouchee() -> dict[str, Any]:
    """Ce qu'écrit une CE retouchée : les deux phases sans leur description, une troisième, le
    JEH à 420 € et un acompte de 40 % — rien sur la synthèse, les livrables ni les éléments
    client."""
    fiche = extraction_complete()
    fiche["synthese"] = {"description": None, "objectifs": None, "limites": None}
    for phase in fiche["phases"]:
        phase["description"] = None
        phase["prix_jeh"] = 420.0
    fiche["phases"].append(
        {
            **copy.deepcopy(fiche["phases"][1]),
            "numero": 3,
            "titre": "Mise en ligne",
            "nb_jeh": 4,
            "semaine_debut": 12,
            "semaine_fin": 13,
        }
    )
    fiche["livrables"] = []
    fiche["elements_client"] = []
    fiche["acompte"] = {"actif": True, "pourcentage": 40.0}
    return fiche


def _appliquer_un_phasage(client, entetes, etude, ia_factice) -> None:
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes, etude, nature="phasage").status_code == 200
    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes)
    assert reponse.status_code == 200, reponse.text


def test_pha09_une_ce_retouchee_met_a_jour_l_etude_appliquee(
    client, entetes_manage, etude, ecrivable, drive_simule, ia_factice, type_reference, db
):
    """CA de PHA-09 : sur une étude au phasage appliqué (prix par défaut), la CE retouchée —
    une phase de plus, JEH à 420 €, acompte de 40 % — : l'aperçu annonce la phase ajoutée, les
    prix modifiés et l'acompte, garde les descriptions que la CE ne détaille pas ; l'application
    écrit les blocs, l'acompte et les montants dans HubSpot. La CE ne dit ni la date de fin ni
    la garantie : HubSpot garde les siennes."""
    ecritures = ecrivable(garantie="2")
    _appliquer_un_phasage(client, entetes_manage, etude, ia_factice)
    avant = _json(db, etude)
    ce = _document(db, etude, type_reference, drive_simule)
    ia_factice.programmer(ExtractionPhasage.model_validate(_ce_retouchee()))

    assert _lancer(client, entetes_manage, etude, ce).status_code == 200
    analyse = _etat(client, entetes_manage, etude)["analyse"]

    assert analyse["etat"] == "prete", analyse
    assert analyse["manques"] == []
    # La fiche de l'étude est partie avec la CE — sans personne ni identifiant HubSpot (NFR-05).
    demande = ia_factice.appels[-1]
    assert demande.fiche_etude is not None
    assert demande.resultat_precedent is None
    envoye = demande.fiche_etude.model_dump_json()
    for interdit in ("C-1", "Jeanne", "Martin", "DEAL-0421", "hubspot", "intervenants"):
        assert interdit not in envoye
    apercu = analyse["apercu"]
    phases = apercu["json_etude"]["phases"]
    assert [phase["description"] for phase in phases[:2]] == [
        phase["description"] for phase in avant["phases"]
    ]
    blocs = {bloc["bloc"]: bloc for bloc in apercu["changements"]["differences"]}
    assert [element["libelle"] for element in blocs["phases"]["ajoutes"]] == [
        "Phase 3 — Mise en ligne"
    ]
    assert [
        (champ["champ"], champ["avant"], champ["apres"])
        for element in blocs["phases"]["modifies"]
        for champ in element["champs"]
    ] == [("prix_jeh", "450,00 €", "420,00 €")] * 2
    assert blocs["livrables"]["inchanges"] == 1
    assert not blocs["livrables"]["retires"]
    assert blocs["synthese"]["inchanges"] == 1
    (acompte,) = blocs["acompte"]["ajoutes"]
    assert {champ["champ"]: champ["apres"] for champ in acompte["champs"]} == {
        "actif": "Oui",
        "pourcentage": "40 %",
    }
    proprietes = {p["propriete"]: p for p in apercu["changements"]["proprietes_hubspot"]}
    assert proprietes["montant_total_sans_frais"]["nouvelle"] == "10 080,00 €"
    assert proprietes["nombre_de_jeh"]["actuelle"] == "20"
    assert proprietes["nombre_de_jeh"]["nouvelle"] == "24"

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    payload = _json(db, etude)
    assert len(payload["phases"]) == 3
    assert payload["phases"][0]["description"] == avant["phases"][0]["description"]
    assert payload["synthese"] == avant["synthese"]
    assert [livrable["nom"] for livrable in payload["livrables"]] == ["Site vitrine"]
    assert payload["acompte"] == {"actif": True, "pourcentage": 40.0}
    assert payload["phasage"]["source"] == "CE"
    assert ecritures[-1]["montant_total_sans_frais"] == "10080"
    assert "date_de_fin" not in ecritures[-1]  # la CE n'en écrit pas : HubSpot la garde
    assert "garantie" not in ecritures[-1]  # de même pour la garantie
    assert payload["transaction"]["garantie_mois"] == 2.0


def test_pha09_une_date_de_fin_de_la_ce_est_annoncee_puis_ecrite_dans_hubspot(
    client, entetes_manage, etude, ecrivable, drive_simule, ia_factice, type_reference, db
):
    """CA de PHA-09 : une CE au 2027-03-31 sur une transaction au 2027-02-28 — l'aperçu marque
    la date de fin d'un « ! » (28/02/2027 → 31/03/2027) ; l'application l'écrit dans HubSpot,
    et la resynchronisation la reporte dans le JSON."""
    ecritures = ecrivable()
    ce = _document(db, etude, type_reference, drive_simule)
    fiche = extraction_complete()
    fiche["dates"] = {"signature": None, "fin_etude": "2027-03-31"}
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))

    _lancer(client, entetes_manage, etude, ce)
    apercu = _etat(client, entetes_manage, etude)["analyse"]["apercu"]

    (date_fin,) = [
        p for p in apercu["changements"]["proprietes_hubspot"] if p["propriete"] == "date_de_fin"
    ]
    assert date_fin == {
        "propriete": "date_de_fin",
        "libelle": "Date de fin d'étude",
        "actuelle": "28/02/2027",
        "nouvelle": "31/03/2027",
    }
    assert "date_signature" not in {
        p["propriete"] for p in apercu["changements"]["proprietes_hubspot"]
    }

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    (ecrite,) = ecritures
    assert ecrite["date_de_fin"] == "2027-03-31"
    assert "date_signature" not in ecrite
    assert _json(db, etude)["dates"]["fin_etude"] == "2027-03-31"
    (montants,) = [
        e
        for e in evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS)
        if "hubspot_apres" in e.details
    ]
    assert montants.details["hubspot_avant"]["date_de_fin"] == "2027-02-28"
    assert montants.details["hubspot_apres"]["date_de_fin"] == "2027-03-31"


def test_pha09_une_garantie_de_la_ce_est_annoncee_puis_ecrite_dans_hubspot(
    client, entetes_manage, etude, ecrivable, drive_simule, ia_factice, type_reference, db
):
    """Une CE qui accorde 3 mois de garantie, sur une transaction à 1 mois : l'aperçu marque la
    durée de la garantie d'un « ! » (1 mois → 3 mois), l'application l'écrit dans HubSpot avec
    les montants, et la resynchronisation la reporte dans le JSON."""
    ecritures = ecrivable(garantie="1")
    ce = _document(db, etude, type_reference, drive_simule)
    fiche = extraction_complete()
    fiche["garantie_mois"] = 3
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))

    _lancer(client, entetes_manage, etude, ce)
    analyse = _etat(client, entetes_manage, etude)["analyse"]

    assert analyse["manques"] == []
    (garantie,) = [
        p
        for p in analyse["apercu"]["changements"]["proprietes_hubspot"]
        if p["propriete"] == "garantie"
    ]
    assert garantie == {
        "propriete": "garantie",
        "libelle": "Durée de la garantie (en mois)",
        "actuelle": "1 mois",
        "nouvelle": "3 mois",
    }

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    (ecrite,) = ecritures
    assert ecrite == {"garantie": "3"}  # les montants concordent déjà : seule elle part
    assert _json(db, etude)["transaction"]["garantie_mois"] == 3.0
    (montants,) = [
        e
        for e in evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS)
        if "hubspot_apres" in e.details
    ]
    assert montants.details["hubspot_avant"]["garantie"] == 1.0
    assert montants.details["hubspot_apres"]["garantie"] == 3


def test_pha09_une_garantie_que_hubspot_porte_deja_n_est_ni_annoncee_ni_ecrite(
    client, entetes_manage, etude, ecrivable, drive_simule, ia_factice, type_reference, db
):
    ecritures = ecrivable(garantie="3")
    ce = _document(db, etude, type_reference, drive_simule)
    fiche = extraction_complete()
    fiche["garantie_mois"] = 3
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))

    _lancer(client, entetes_manage, etude, ce)
    apercu = _etat(client, entetes_manage, etude)["analyse"]["apercu"]
    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert "garantie" not in {p["propriete"] for p in apercu["changements"]["proprietes_hubspot"]}
    assert reponse.status_code == 200, reponse.text
    assert all("garantie" not in ecrite for ecrite in ecritures)


def test_pha09_un_total_imprime_different_est_annonce_et_s_applique(
    client, entetes_manage, etude, ecrivable, drive_simule, ia_factice, type_reference, db
):
    ecrivable()
    ce = _document(db, etude, type_reference, drive_simule)
    fiche = extraction_complete()
    fiche["montant_total_imprime"] = 9500.0
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))

    _lancer(client, entetes_manage, etude, ce)
    apercu = _etat(client, entetes_manage, etude)["analyse"]["apercu"]
    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    avertissement = apercu["changements"]["avertissement_montant"]
    assert "9 500,00 €" in avertissement
    assert "9 000,00 €" in avertissement
    assert reponse.status_code == 200, reponse.text


def test_pha09_un_total_imprime_egal_n_avertit_pas(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    hubspot()
    ce = _document(db, etude, type_reference, drive_simule)
    fiche = extraction_complete()
    fiche["montant_total_imprime"] = 9000.0
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))

    _lancer(client, entetes_manage, etude, ce)
    apercu = _etat(client, entetes_manage, etude)["analyse"]["apercu"]

    assert apercu["changements"]["avertissement_montant"] is None


def test_pha09_une_panne_de_hubspot_n_applique_ni_montants_ni_dates(
    client,
    entetes_manage,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    type_reference,
    respx_router,
    lignes_hubspot,
    db,
):
    """PHA-06, PHA-09 : HubSpot refuse l'écriture qui porte les montants et la date de fin —
    `502`, rien d'appliqué, l'analyse reste prête."""
    hubspot(proprietes=DATES_HUBSPOT)
    envoyees: list[dict[str, str]] = []

    def _refuser(requete: httpx.Request) -> httpx.Response:
        envoyees.append(json.loads(requete.content)["properties"])
        return httpx.Response(403, json={"status": "error", "category": "MISSING_SCOPES"})

    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(side_effect=_refuser)
    ce = _document(db, etude, type_reference, drive_simule)
    fiche = extraction_complete()
    for phase in fiche["phases"]:
        phase["prix_jeh"] = 420.0
    fiche["dates"] = {"signature": None, "fin_etude": "2027-03-31"}
    fiche["garantie_mois"] = 3
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))
    _lancer(client, entetes_manage, etude, ce)
    avant = _json(db, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert envoyees
    assert envoyees[0]["date_de_fin"] == "2027-03-31"
    assert envoyees[0]["garantie"] == "3"
    assert _json(db, etude)["phases"] == avant["phases"]
    assert _json(db, etude)["dates"] == avant["dates"]
    assert _json(db, etude)["transaction"] == avant["transaction"]
    assert _analyse(db, etude).etat == "prete"
    assert lignes_hubspot.get(etude.hubspot_deal_id, {}) == {}  # lignes créées défaites


def test_pha09_sans_fiche_l_analyse_procede_comme_un_premier_phasage(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, type_reference, db
):
    hubspot()
    ce = _document(db, etude, type_reference, drive_simule)
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    _lancer(client, entetes_manage, etude, ce)

    assert ia_factice.appels[0].fiche_etude is None


# --- PHA-10 : finaliser une analyse incomplète ----------------------------------------------


def _sans_jeh_phase_2() -> ExtractionPhasage:
    fiche = extraction_complete()
    fiche["phases"][1]["nb_jeh"] = None
    fiche["synthese"]["limites"] = None
    fiche["manques"] = [
        {"champ": "synthese.limites", "raison": "Le document ne dit pas les limites."}
    ]
    return ExtractionPhasage.model_validate(fiche)


def _phases_corrigees(phases: list[dict[str, Any]], **changements: Any) -> list[dict[str, Any]]:
    """Les phases d'un résultat servi, renvoyées à leur place (`origine` omise)."""
    return [
        {
            champ: phase[champ]
            for champ in (
                "titre",
                "description",
                "offerte",
                "optionnelle",
                "nb_jeh",
                "semaine_debut",
                "semaine_fin",
            )
        }
        | changements.get(str(phase["numero"]), {})
        for phase in phases
    ]


def test_pha10_une_phase_sans_jeh_retient_l_analyse_incomplete(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """CA de PHA-10 : une phase sans JEH est un manque bloquant, nommé « Phase 2 — nombre de
    JEH », qui ouvre la correction de la phase 2 ; l'analyse ne s'applique pas. Un texte
    absent n'est qu'un manque facultatif."""
    hubspot()
    ia_factice.programmer(_sans_jeh_phase_2())
    _deposer(client, entetes_manage, etude, nature="phasage")

    analyse = _etat(client, entetes_manage, etude)["analyse"]
    applique = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert analyse["etat"] == "incomplete"
    bloquant, facultatif = analyse["manques"]
    assert bloquant["bloquant"] is True
    assert bloquant["element_libelle"] == "Phase 2 - nombre de JEH"
    assert bloquant["cible"] == {"type": "phase", "rang": 1}
    assert facultatif["bloquant"] is False
    assert facultatif["cible"] == {"type": "synthese", "rang": None}
    assert analyse["apercu"] is None
    assert [phase["nb_jeh"] for phase in analyse["resultat"]["phases"]] == [8, None]
    assert applique.status_code == 409


def test_pha10_trois_jeh_saisis_rendent_l_analyse_prete_sans_appel_au_fournisseur(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """CA de PHA-10 : 3 JEH saisis sur la phase 2 → `prete`, applicable, aucun appel au
    fournisseur ; le manque comblé quitte la liste, le facultatif reste."""
    hubspot()
    ia_factice.programmer(_sans_jeh_phase_2())
    _deposer(client, entetes_manage, etude, nature="phasage")
    phases = _etat(client, entetes_manage, etude)["analyse"]["resultat"]["phases"]

    reponse = client.post(
        f"{RACINE}/{etude.id}/corriger",
        headers=entetes_manage,
        json={"phases": _phases_corrigees(phases, **{"2": {"nb_jeh": 3}})},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "prete"
    assert [m["element_libelle"] for m in reponse.json()["manques"]] == [
        "Synthèse - limites de l'étude"
    ]
    assert reponse.json()["apercu"]["json_etude"]["phases"][1]["nb_jeh"] == 3
    assert len(ia_factice.appels) == 1


def test_pha10_la_synthese_se_complete_sans_appel_au_fournisseur(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """PHA-10 : la ligne « Synthèse » ouvre sa correction comme les autres. Les limites saisies
    comblent le manque, sans appel à l'IA ; les phases ne sont pas touchées, et le bloquant
    reste. Un champ vidé efface ce qu'il portait."""
    hubspot()
    ia_factice.programmer(_sans_jeh_phase_2())
    _deposer(client, entetes_manage, etude, nature="phasage")
    synthese = _etat(client, entetes_manage, etude)["analyse"]["resultat"]["synthese"]

    reponse = client.post(
        f"{RACINE}/{etude.id}/corriger",
        headers=entetes_manage,
        json={"synthese": {**synthese, "limites": "Hors hébergement", "objectifs": ""}},
    )

    assert reponse.status_code == 200, reponse.text
    analyse = reponse.json()
    assert analyse["etat"] == "incomplete"
    assert analyse["resultat"]["synthese"] == {
        "description": synthese["description"],
        "objectifs": None,
        "limites": "Hors hébergement",
    }
    assert [m["element_libelle"] for m in analyse["manques"]] == ["Phase 2 - nombre de JEH"]
    assert [phase["nb_jeh"] for phase in analyse["resultat"]["phases"]] == [8, None]
    assert len(ia_factice.appels) == 1


def test_pha10_la_fenetre_de_generation_ne_corrige_pas_la_synthese() -> None:
    """La synthèse ne se corrige que dans l'aperçu d'une analyse : la fenêtre de génération la
    refuse, comme tout champ qu'elle ne connaît pas."""
    with pytest.raises(ValidationError):
        CorrectionGenerationIn.model_validate(
            {"etude_id": 1, "type_document_id": 1, "synthese": {"description": "X"}}
        )


def test_pha10_deux_intervenants_cites_a_zero_ne_font_pas_une_repartition(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """PHA-10 : avec deux intervenants, l'éditeur cite chacun à 0 sur chaque phase tant que
    rien n'est réparti. Sur une analyse incomplète, ce n'est pas une répartition : les JEH saisis
    lèvent le bloquant, et l'analyse attend la répartition (PHA-05) au lieu d'être refusée."""
    hubspot((JEANNE, PAUL))
    ia_factice.programmer(_sans_jeh_phase_2())
    _deposer(client, entetes_manage, etude, nature="phasage")
    phases = _etat(client, entetes_manage, etude)["analyse"]["resultat"]["phases"]
    a_zero = [{"hubspot_contact_id": contact, "nb_jeh": 0} for contact in (JEANNE[0], PAUL[0])]
    corrigees = [
        phase | {"intervenants": a_zero}
        for phase in _phases_corrigees(phases, **{"2": {"nb_jeh": 3}})
    ]

    reponse = client.post(
        f"{RACINE}/{etude.id}/corriger", headers=entetes_manage, json={"phases": corrigees}
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "en_attente"
    assert len(ia_factice.appels) == 1


def test_pha10_une_correction_peut_laisser_un_bloquant_sans_en_ajouter(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """PHA-10 : corriger la phase 1 laisse la phase 2 à compléter — l'analyse reste
    incomplète ; retirer les semaines de la phase 1 ajouterait un bloquant, refusé."""
    hubspot()
    ia_factice.programmer(_sans_jeh_phase_2())
    _deposer(client, entetes_manage, etude, nature="phasage")
    phases = _etat(client, entetes_manage, etude)["analyse"]["resultat"]["phases"]

    laissee = client.post(
        f"{RACINE}/{etude.id}/corriger",
        headers=entetes_manage,
        json={"phases": _phases_corrigees(phases, **{"1": {"titre": "Cadrage"}})},
    )
    ajoutee = client.post(
        f"{RACINE}/{etude.id}/corriger",
        headers=entetes_manage,
        json={
            "phases": _phases_corrigees(
                phases, **{"1": {"semaine_debut": None, "semaine_fin": None}}
            )
        },
    )

    assert laissee.status_code == 200, laissee.text
    assert laissee.json()["etat"] == "incomplete"
    assert laissee.json()["resultat"]["phases"][0]["titre"] == "Cadrage"
    assert ajoutee.status_code == 422
    assert "phase 1" in erreur(ajoutee)["details"]["errors"][0]["msg"]


def test_pha10_une_phase_a_0_jeh_n_est_pas_bloquante_et_l_apercu_avertit(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """Une phase à 0 JEH n'est plus un bloquant (GEN-16) : l'analyse est prête, et l'aperçu
    avertit qu'une phase gratuite se marque offerte. Marquée offerte, l'avertissement tombe."""
    hubspot()
    fiche = extraction_complete()
    fiche["phases"][1]["nb_jeh"] = 0
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))
    _deposer(client, entetes_manage, etude, nature="phasage")
    analyse = _etat(client, entetes_manage, etude)["analyse"]

    assert analyse["manques"] == []
    assert analyse["apercu"]["avertissement_phases_gratuites"] == (
        "La phase 2 est à 0 € : si elle est gratuite, marquez-la offerte. Sinon, donnez ses JEH "
        "et son prix."
    )

    phases = analyse["apercu"]["json_etude"]["phases"]
    offerte = client.post(
        f"{RACINE}/{etude.id}/corriger",
        headers=entetes_manage,
        json={"phases": _phases_corrigees(phases, **{"2": {"offerte": True}})},
    )

    assert offerte.status_code == 200, offerte.text
    assert offerte.json()["apercu"]["avertissement_phases_gratuites"] is None


def test_pha06_une_correction_qui_met_une_phase_a_0_jeh_est_admise(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """Passer une phase à 0 JEH dans la correction de l'aperçu est admis, avec l'avertissement ;
    vider le champ, non : le nombre n'est pas connu."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude, nature="phasage")
    phases = _etat(client, entetes_manage, etude)["analyse"]["apercu"]["json_etude"]["phases"]

    vide = client.post(
        f"{RACINE}/{etude.id}/corriger",
        headers=entetes_manage,
        json={"phases": _phases_corrigees(phases, **{"1": {"nb_jeh": None}})},
    )
    a_zero = client.post(
        f"{RACINE}/{etude.id}/corriger",
        headers=entetes_manage,
        json={"phases": _phases_corrigees(phases, **{"1": {"nb_jeh": 0}})},
    )

    assert vide.status_code == 422
    assert a_zero.status_code == 200, a_zero.text
    assert "La phase 1 est à 0 €" in a_zero.json()["apercu"]["avertissement_phases_gratuites"]


def test_pha10_une_analyse_dont_seuls_des_textes_manquent_s_applique(
    client, entetes_manage, etude, ecrivable, drive_simule, ia_factice, db
):
    """CA de PHA-10 : seuls des textes manquent → `prete`, les manques listés (facultatifs), et
    l'analyse s'applique, le champ resté vide."""
    ecrivable()
    fiche = extraction_complete()
    fiche["synthese"]["limites"] = None
    fiche["livrables"][0]["format"] = None
    fiche["manques"] = [
        {"champ": "synthese.limites", "raison": "Pas de limites."},
        {"champ": "livrables[0].format", "raison": "Pas de format."},
    ]
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))
    _deposer(client, entetes_manage, etude, nature="phasage")

    analyse = _etat(client, entetes_manage, etude)["analyse"]
    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert analyse["etat"] == "prete"
    assert [(m["champ"], m["bloquant"]) for m in analyse["manques"]] == [
        ("synthese.limites", False),
        ("livrables[0].format", False),
    ]
    assert analyse["manques"][1]["cible"] == {"type": "livrable", "rang": 0}
    assert reponse.status_code == 200, reponse.text
    assert _json(db, etude)["synthese"]["limites"] is None


def test_pha10_une_analyse_incomplete_conservee_sans_bloquant_se_reverifie(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db
):
    """Un résultat rangé `incomplete` avant le classement des manques, à qui il ne reste que
    des facultatifs : l'issue principale est de revérifier, qui le rend prêt sans appel."""
    hubspot()
    fiche = extraction_complete()
    fiche["synthese"]["limites"] = None
    fiche["manques"] = [{"champ": "synthese.limites", "raison": "Pas de limites."}]
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))
    _deposer(client, entetes_manage, etude, nature="phasage")
    ligne = _analyse(db, etude)
    ligne.etat = "incomplete"
    db.commit()

    issues = _etat(client, entetes_manage, etude)["analyse"]["issues"]
    reponse = client.post(f"{RACINE}/{etude.id}/reverifier", headers=entetes_manage)

    assert issues[0] == "reverifier"
    assert reponse.json()["etat"] == "prete"
    assert len(ia_factice.appels) == 1
