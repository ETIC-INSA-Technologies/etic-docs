"""Analyse du phasage technique — PHA-01 à PHA-07 (cahier §5.6).

Le fil conducteur est le scénario de recette §13.4, étapes 2 à 4 (amendées le 2026-10-05) : un
phasage réel — semaines, ni prix du JEH ni intervenants — est déposé sur une transaction sans
intervenant, l'analyse passe **en attente** avec l'écart nommé ; deux intervenants sont associés
dans HubSpot, « revérifier » attend la répartition **sans nouvel appel à l'IA**, la répartition
saisie rend l'analyse prête, l'aperçu est consulté, l'application confirmée, et « Rafraîchir la
synchro » ne touche pas aux blocs qu'elle a écrits.

Deux invariants traversent tout le fichier :

- **aucun appel réseau** : le fournisseur d'IA est le double (`ia_factice`), Drive est simulé au
  niveau de l'API Google, HubSpot au niveau HTTP. Un test qui déclencherait un appel non prévu
  échouerait sur `respx` ou sur `reponse_non_programmee` ;
- **rien n'est écrit avant la confirmation** : chaque test qui fait avancer une analyse vérifie
  aussi ce que le JSON d'étude porte — ou ne porte pas — à ce moment-là.
"""

from __future__ import annotations

import copy
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, get_args

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core import constants
from app.core.constants import (
    ECART_AUCUN_INTERVENANT,
    ECART_REPARTITION_A_SAISIR,
)
from app.integrations.base import IntegrationError
from app.integrations.ia.factice import FournisseurIAFactice
from app.models import AnalysePhasage, Document, EtudeJson, Incoherence, Parametre
from app.schemas.extraction_phasage import ExtractionPhasage
from app.schemas.phasage import CodeEcart, EtatAnalyse, IssueAnalyse
from app.services import audit, parametres, prompts_ia
from tests import HOTE_HUBSPOT
from tests.aides import (
    charger_module,
    erreur,
    evenements_audit,
    lectures_associations_contacts,
    lectures_transaction,
)
from tests.conftest import CHEMIN_LIGNES, MOTIF_TRANSACTION_HUBSPOT
from tests.phasage_exemples import (
    JEANNE,
    PAUL,
    PDF_PHASAGE,
    PROPRIETES_CONCORDANTES,
    REPARTITION_JEANNE_PAUL,
    extraction_complete,
    extraction_lacunaire,
    installateur_hubspot,
)

RACINE = "/api/v1/phasage"


@pytest.fixture
def etude(make_etude):
    """Une étude CE : le type de contrat qui a un phasage technique (§5.6)."""
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def hubspot(transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire):
    """Déclare la transaction et ses contacts associés — le CRM que l'analyse confronte."""
    return installateur_hubspot(
        transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
    )


def _deposer(client, entetes, etude, *, contenu=PDF_PHASAGE, nom="phasage.pdf", **champs):
    """Dépôt depuis l'admin (ADM-06) — même service que la page de dépôt (AUTH-09)."""
    return client.post(
        RACINE,
        headers=entetes,
        files={"fichier": (nom, contenu, "application/pdf")},
        data={"etude_id": etude.id, "nature": "phasage", **champs},
    )


def _analyse(db: Session, etude) -> AnalysePhasage:
    db.expire_all()
    return db.query(AnalysePhasage).filter(AnalysePhasage.etude_id == etude.id).one()


def _json_etude(db: Session, etude) -> dict[str, Any]:
    db.expire_all()
    ligne = db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one()
    return dict(ligne.payload)


# --- PHA-01 : dépôt ------------------------------------------------------------------------


def test_pha01_un_pdf_depose_apparait_dans_le_drive_de_l_etude_et_lance_une_analyse(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-01 : le PDF est dans le Drive de l'étude et l'analyse démarre.

    Le phasage n'est pas un document d'étude (§15.11) : aucune ligne `documents`, l'analyse
    désigne elle-même le fichier, et l'écran l'ouvre par son lien.
    """
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    reponse = _deposer(client, entetes_manage, etude)

    assert reponse.status_code == 200, reponse.text
    dossiers = [
        appel["body"]["name"]
        for appel in drive_simule.parametres("create")
        if appel["body"].get("mimeType", "").endswith("folder")
    ]
    assert dossiers == ["Etudes", "0421 - CE"]
    depose = drive_simule.fichiers[-1]
    # Nom standardisé (§15.40) : numéro et titre de l'étude, pas le nom du fichier déposé.
    assert depose["name"] == "0421 - Phasage - Transaction.pdf"

    assert db.query(Document).count() == 0
    analyse = _analyse(db, etude)
    assert (analyse.drive_file_id, analyse.nom_fichier) == (depose["id"], depose["name"])
    assert reponse.json()["lien_drive"] == f"https://drive.google.com/open?id={depose['id']}"
    (depot,) = evenements_audit(db, action="phasage.depot")
    assert depot.details["drive_file_id"] == depose["id"]
    assert evenements_audit(db, action="document.import") == []
    assert len(ia_factice.appels) == 1
    # Le PDF déposé est analysé tel qu'il a été reçu, sans être relu sur le Drive.
    assert ia_factice.appels[0].document.contenu == PDF_PHASAGE
    assert drive_simule.parametres("get_media") == []


def test_nfr10_depot_et_analyse_journalisent_leur_duree_par_etape(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, caplog
):
    """NFR-10 : où passe le temps d'une analyse se lit dans les logs, étape par étape."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    with caplog.at_level(logging.INFO, logger="app.services.analyse_phasage"):
        _deposer(client, entetes_manage, etude)

    (depot,) = [e for e in caplog.records if e.getMessage() == "phasage.depot"]
    (fin,) = [e for e in caplog.records if e.getMessage() == "phasage.analyse.terminee"]
    assert set(depot.etapes_ms) == {"verifications", "resynchronisation", "drive", "referencement"}
    assert fin.analyse_id == depot.analyse_id
    assert fin.etat == "prete"
    assert set(fin.etapes_ms) == {"preparation", "ia", "evaluation"}


def test_nfr10_la_duree_de_l_analyse_est_servie_avec_son_resultat(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """NFR-10 : l'écran dit combien de temps a pris l'analyse, du dépôt à son résultat.

    Elle est servie avec l'état qui suit `en_cours` — la carte cesse alors d'interroger, elle
    ne la lirait pas plus tard — et pas pendant l'analyse, qui n'a pas encore de durée.
    """
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    reponse = _deposer(client, entetes_manage, etude)

    assert reponse.json()["etat"] == "en_cours"
    assert reponse.json()["duree_analyse_s"] is None
    servie = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert servie["etat"] == "prete"
    ligne = _analyse(db, etude)
    assert ligne.analyse_lancee_le <= ligne.analyse_terminee_le
    attendue = (ligne.analyse_terminee_le - ligne.analyse_lancee_le).total_seconds()
    assert servie["duree_analyse_s"] == round(attendue, 1)


def test_nfr10_une_analyse_echouee_n_affiche_pas_de_duree(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Un échec peut être constaté au redémarrage, bien après : sa « durée » serait l'attente."""
    hubspot()
    ia_factice.programmer_panne(code="timeout")

    _deposer(client, entetes_manage, etude)

    servie = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert servie["etat"] == "echouee"
    assert servie["duree_analyse_s"] is None


def test_nfr10_completer_relance_la_mesure(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """« Compléter » est une nouvelle analyse : sa durée court depuis sa demande, pas le dépôt."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    premiere = _analyse(db, etude)
    lancee_au_depot = premiere.analyse_lancee_le
    terminee_au_depot = premiere.analyse_terminee_le

    reponse = client.post(
        f"{RACINE}/{etude.id}/completer",
        headers=entetes_manage,
        json={"contexte": "Les phases courent du 5 octobre au 18 décembre ; Jeanne fait 5 JEH."},
    )

    assert reponse.json()["duree_analyse_s"] is None
    ligne = _analyse(db, etude)
    assert ligne.etat == "prete"
    assert ligne.analyse_lancee_le >= terminee_au_depot > lancee_au_depot
    assert ligne.analyse_terminee_le >= ligne.analyse_lancee_le


def test_pha01_un_fichier_qui_n_est_pas_un_pdf_est_refuse_avec_un_message_explicite(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-01 : refus explicite, **sans rien déposer ni écrire** (NFR-06)."""
    hubspot()

    reponse = _deposer(client, entetes_manage, etude, contenu=b"PK\x03\x04zip", nom="phasage.docx")

    assert reponse.status_code == 400
    assert erreur(reponse)["details"]["raison"] == "format_non_accepte"
    assert "PDF" in erreur(reponse)["message"]
    assert drive_simule.fichiers == []
    assert db.query(AnalysePhasage).count() == 0


def test_pha01_un_fichier_trop_volumineux_est_refuse_avant_tout_depot(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session, monkeypatch
):
    """CA de PHA-01 : le refus dit qu'il s'agit de la taille, et rien n'atteint le Drive."""
    from app.services import analyse_phasage

    monkeypatch.setattr(analyse_phasage, "TAILLE_MAX_PDF_OCTETS", 64)
    hubspot()

    reponse = _deposer(client, entetes_manage, etude, contenu=PDF_PHASAGE + b"0" * 128)

    assert reponse.status_code == 400
    assert erreur(reponse)["details"]["raison"] == "fichier_trop_volumineux"
    assert drive_simule.fichiers == []
    assert db.query(AnalysePhasage).count() == 0


def test_pha01_une_convention_cadre_n_a_pas_de_phasage(
    client, entetes_manage, make_etude, hubspot, drive_simule, ia_factice, db: Session
):
    """§5.6 : une CC n'a pas de phases propres ; le dépôt d'un phasage est refusé sur la nature
    — seule sa CC s'y analyse —, rien n'est déposé."""
    cc = make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CC")
    hubspot()

    reponse = _deposer(client, entetes_manage, cc)

    assert reponse.status_code == 422
    (champ,) = erreur(reponse)["details"]["errors"]
    assert champ["type"] == "nature_non_admise"
    assert "seule la convention cadre" in champ["msg"]
    assert drive_simule.fichiers == []


def test_pha01_sans_cle_api_le_depot_est_refuse_sans_laisser_de_fichier(
    client, entetes_manage, etude, hubspot, drive_simule, db: Session
):
    """INT-09, NFR-06 : la clé est lue **avant** le Drive — sinon le fichier resterait orphelin."""
    hubspot()

    reponse = _deposer(client, entetes_manage, etude)

    assert reponse.status_code == 404
    assert "clé API" in erreur(reponse)["message"]
    assert drive_simule.fichiers == []
    assert db.query(AnalysePhasage).count() == 0


# --- PHA-03 : états, une seule analyse ouverte, redémarrage --------------------------------


def test_pha03_une_seconde_analyse_n_est_pas_lancee_tant_qu_une_autre_est_ouverte(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-03 : le second dépôt est refusé, et l'analyse ouverte reste la seule."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude).status_code == 200

    reponse = _deposer(client, entetes_manage, etude, nom="phasage-bis.pdf")

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "analyse_deja_ouverte"
    assert db.query(AnalysePhasage).count() == 1


def test_pha05_reprendre_de_zero_remplace_l_analyse_precedente_et_jette_son_pdf(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-05 et §15.40 : « reprendre de zéro » remplace l'analyse en cours.

    Aucun historique : la précédente est supprimée et son PDF part à la corbeille du Drive ;
    seule l'entrée d'audit du dépôt dit ce qu'il a remplacé.
    """
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    premiere = _analyse(db, etude)
    premiere_id, premier_pdf = premiere.id, premiere.drive_file_id

    reponse = _deposer(client, entetes_manage, etude, nom="phasage-v2.pdf", reprise="true")

    assert reponse.status_code == 200, reponse.text
    nouvelle = _analyse(db, etude)
    assert (nouvelle.id, nouvelle.etat) == (reponse.json()["id"], "prete")
    assert drive_simule._fichier(premier_pdf)["trashed"] is True
    assert not drive_simule._fichier(nouvelle.drive_file_id).get("trashed")
    depot = evenements_audit(db, action="phasage.depot")[-1]
    assert depot.details["fichier_depose"] == "phasage-v2.pdf"
    assert depot.details["remplace"] == {
        "analyse_id": premiere_id,
        "etat": "incomplete",
        "drive_file_id": premier_pdf,
    }


@pytest.mark.parametrize(
    ("titre", "attendu"),
    [
        (
            "Cartographie des exigences cyber IoT",
            "2392 - Phasage - Cartographie des exigences cyber IoT.pdf",
        ),
        ("IoT/Cloud", "2392 - Phasage - IoT-Cloud.pdf"),
        (None, "2392 - Phasage.pdf"),
    ],
)
def test_le_nom_du_phasage_est_standardise(titre, attendu):
    """§15.40 : `<numéro> - Phasage - <titre>.pdf` ; une barre oblique ne tronque pas le titre."""
    from app.models import Etude
    from app.services.nommage import nom_fichier_depot

    assert nom_fichier_depot(Etude(numero="2392", titre=titre), "phasage") == attendu


def test_un_depot_remplace_aussi_une_analyse_appliquee(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """§15.40 : une analyse close est remplacée sans reprise de zéro — une seule par étude."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_complete()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    premiere = _analyse(db, etude)
    premiere.etat = "appliquee"
    premier_pdf = premiere.drive_file_id
    db.commit()

    reponse = _deposer(client, entetes_manage, etude)

    assert reponse.status_code == 200, reponse.text
    assert _analyse(db, etude).id == reponse.json()["id"]
    assert drive_simule._fichier(premier_pdf)["trashed"] is True


def test_un_echec_de_la_corbeille_ne_defait_pas_le_depot(
    client,
    entetes_manage,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    db: Session,
    caplog,
    monkeypatch,
):
    """§15.40, NFR-06 : le PDF remplacé qui ne part pas à la corbeille est journalisé, et le
    dépôt, déjà validé, reste acquis."""
    from app.integrations.base import IntegrationError
    from app.integrations.drive import DriveClient

    async def panne(self, file_id: str) -> bool:
        raise IntegrationError("drive", "http_503", "Panne simulée.", 503)

    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_complete()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    premiere = _analyse(db, etude)
    premiere.etat = "appliquee"
    premier_pdf = premiere.drive_file_id
    db.commit()
    monkeypatch.setattr(DriveClient, "supprimer", panne)

    with caplog.at_level(logging.ERROR, logger="app.services.generation.ecriture"):
        reponse = _deposer(client, entetes_manage, etude)

    assert reponse.status_code == 200, reponse.text
    assert _analyse(db, etude).id == reponse.json()["id"]
    assert not drive_simule._fichier(premier_pdf).get("trashed")
    (erreur,) = [e for e in caplog.records if e.levelno == logging.ERROR]
    assert (erreur.drive_file_id, erreur.raison) == (premier_pdf, "document remplacé")


def test_pha03_une_analyse_restee_en_cours_au_demarrage_passe_a_echouee_et_est_relancable(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-03 : un redémarrage laisse l'analyse dans un état explicite, relançable.

    La tâche de fond d'un processus disparu n'a plus personne pour l'achever : l'analyse doit
    quitter les états ouverts, sans quoi l'étude resterait bloquée derrière elle.
    """
    from app.services import analyse_phasage

    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    ligne = _analyse(db, etude)
    ligne.etat = "en_cours"
    db.commit()

    assert analyse_phasage.echouer_les_analyses_interrompues() == 1

    db.expire_all()
    ligne = _analyse(db, etude)
    assert ligne.etat == "echouee"
    assert ligne.erreur["code"] == "interrompue"
    # Relançable : l'étude n'a plus d'analyse ouverte, un nouveau dépôt passe.
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude, nom="relance.pdf").status_code == 200


def test_pha03_une_panne_du_fournisseur_laisse_l_analyse_echouee_avec_un_message_lisible(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """NFR-06, §13.4 étape 11 : fournisseur indisponible → `echouee`, sans corruption."""
    hubspot()
    ia_factice.programmer_panne(code="timeout")

    assert _deposer(client, entetes_manage, etude).status_code == 200

    ligne = _analyse(db, etude)
    assert ligne.etat == "echouee"
    assert ligne.erreur["code"] == "timeout"
    assert "temps imparti" in ligne.erreur["message"]
    assert db.query(EtudeJson).one().payload["phases"] == []


def test_pha02_un_phasage_lacunaire_rend_l_analyse_incomplete_sans_rien_inventer(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-02 / PHA-03 : les manques sont nommés, et aucune valeur n'est inventée."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_lacunaire()))

    _deposer(client, entetes_manage, etude)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()
    assert corps["analyse"]["etat"] == "incomplete"
    champs = {manque["champ"] for manque in corps["analyse"]["manques"]}
    assert champs == {"phases[0].semaine_debut", "phases[1].semaine_debut"}
    assert corps["analyse"]["apercu"] is None


def test_pha06_un_document_sans_phase_ne_devient_jamais_prete(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-06 : un résultat sans phase n'est pas applicable — il effacerait celles du JSON."""
    vide = extraction_complete()
    vide["phases"] = []
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(vide))

    _deposer(client, entetes_manage, etude)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert corps["etat"] == "incomplete"
    assert [manque["champ"] for manque in corps["manques"]] == ["phases"]


@pytest.mark.parametrize("action", ["reverifier", "appliquer"])
def test_pha03_aucune_action_pendant_qu_une_analyse_est_en_cours(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session, action
):
    """PHA-03 : tant que la tâche de fond travaille, l'analyse ne se reprend pas.

    L'état est posé à la main : sous le client de test, la tâche de fond s'exécute avant que la
    réponse du dépôt ne revienne, et `en_cours` n'est donc jamais observable autrement.
    """
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)
    ligne = _analyse(db, etude)
    ligne.etat = "en_cours"
    db.commit()

    reponse = client.post(f"{RACINE}/{etude.id}/{action}", headers=entetes_manage)

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] in {"analyse_en_cours", "analyse_non_prete"}
    assert _json_etude(db, etude)["phases"] == []


def test_pha05_completer_pendant_une_analyse_en_cours_est_refuse(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-03 : un second appel au fournisseur ne se superpose pas au premier."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)
    ligne = _analyse(db, etude)
    ligne.etat = "en_cours"
    db.commit()
    appels_avant = len(ia_factice.appels)

    reponse = client.post(
        f"{RACINE}/{etude.id}/completer", headers=entetes_manage, json={"contexte": "Un ajout."}
    )

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "analyse_en_cours"
    assert len(ia_factice.appels) == appels_avant


def test_pha06_l_apercu_ne_pretend_pas_que_l_analyse_est_appliquee(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-06 : rien n'est écrit tant qu'on n'a pas confirmé — la date d'application non plus."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)

    apercu = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]["apercu"]

    assert apercu["json_etude"]["phasage"]["applique_le"] is None
    assert apercu["json_etude"]["phasage"]["analyse_id"] == str(_analyse(db, etude).id)


# --- PHA-04 : cohérence avec HubSpot, bloquante --------------------------------------------


def test_pha04_une_transaction_sans_intervenant_met_l_analyse_en_attente_avec_l_ecart_nomme(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-04 et §13.4 étape 2 : en attente, écart nommé, **rien n'est écrit**."""
    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    _deposer(client, entetes_manage, etude)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert corps["etat"] == "en_attente"
    assert [ecart["ecart"] for ecart in corps["ecarts"]] == [ECART_AUCUN_INTERVENANT]
    # Rien à comparer : un titre, la consigne qui nomme le libellé à associer, l'issue qui lève.
    assert corps["ecarts"][0]["comparaison"] == []
    assert "« Intervenant.e »" in corps["ecarts"][0]["consigne"]
    assert corps["issues"] == ["reverifier"]
    assert corps["ecarts"][0]["ecart_libelle"]
    assert corps["repartition"] is None
    assert _json_etude(db, etude)["phases"] == []


def test_pha04_deux_intervenants_attendent_la_repartition_et_la_proposent(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-04 : deux contacts « Intervenant.e » → en attente de la répartition, que
    l'écran peut saisir sans relire HubSpot : intervenants et phases à répartir sont servis."""
    hubspot(contacts=(JEANNE, PAUL))
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    _deposer(client, entetes_manage, etude)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert corps["etat"] == "en_attente"
    assert [ecart["ecart"] for ecart in corps["ecarts"]] == [ECART_REPARTITION_A_SAISIR]
    assert corps["repartition"]["intervenants"] == ["C-1", "C-2"]
    # Une valeur par intervenant, dans l'ordre des colonnes : rien de saisi, donc 0 partout.
    a_zero = [
        {"hubspot_contact_id": "C-1", "nb_jeh": 0},
        {"hubspot_contact_id": "C-2", "nb_jeh": 0},
    ]
    assert [
        (phase["numero"], phase["nb_jeh"], phase["intervenants"])
        for phase in corps["repartition"]["phases"]
    ] == [(1, 8, a_zero), (2, 12, a_zero)]


def test_pha04_un_seul_intervenant_realise_tous_les_jeh(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-04 : un seul intervenant → prête, tous les JEH à lui, sans saisie."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]

    assert corps["etat"] == "prete"
    assert corps["repartition"] is None
    phases = corps["apercu"]["json_etude"]["phases"]
    assert [phase["intervenants"] for phase in phases] == [
        [{"hubspot_contact_id": "C-1", "nb_jeh": 8}],
        [{"hubspot_contact_id": "C-1", "nb_jeh": 12}],
    ]


def test_pha04_le_prix_du_jeh_absent_du_phasage_est_le_prix_par_defaut_signale(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-04, ADM-04 : une phase sans prix prend le prix par défaut des paramètres, lu au
    contrôle — pas celui de la transaction, que le phasage alimente —, et l'analyse le dit."""
    db.add(Parametre(cle=parametres.CLE_PRIX_JEH_DEFAUT, valeur=400))
    db.commit()
    hubspot(proprietes={"montant_total_sans_frais": "", "amount": ""})
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    _deposer(client, entetes_manage, etude)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert corps["etat"] == "prete"
    assert corps["ecarts"] == []
    phases = corps["apercu"]["json_etude"]["phases"]
    assert [phase["prix_jeh"] for phase in phases] == [400.0, 400.0]
    assert corps["apercu"]["json_etude"]["totaux"]["prix_total"] == 8000.0
    assert corps["prix_jeh_defaut"] == {
        "prix_jeh": 400.0,
        "phases": [1, 2],
        "message": "Prix du JEH par défaut (400,00 €) appliqué aux phases 1 et 2, dont le "
        "phasage ne donne pas le prix.",
    }


def test_pha04_un_prix_ecrit_par_le_phasage_n_est_pas_signale(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice
):
    """Toutes les phases chiffrées par le document : aucun avertissement."""
    hubspot()
    ia_factice.programmer(_avec_prix_ecrit(450.0))

    _deposer(client, entetes_manage, etude)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert corps["etat"] == "prete"
    assert corps["prix_jeh_defaut"] is None


def test_pha04_un_ecart_retire_du_contrat_n_est_plus_servi(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Une analyse mise en attente faute de prix du JEH, avant le prix par défaut, garde son
    écart en base : il n'est pas servi, et l'issue est de revérifier, qui le recalcule."""
    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    ligne = _analyse(db, etude)
    ligne.ecarts = [{"ecart": "prix_jeh_indetermine", "valeurs": {"etic_docs": None}}]
    db.commit()

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]

    assert corps["etat"] == "en_attente"
    assert corps["ecarts"] == []
    assert corps["issues"] == ["reverifier"]


def _avec_prix_ecrit(prix: float) -> ExtractionPhasage:
    """Le phasage complet, quand il écrit lui-même le prix du JEH de chaque phase."""
    fiche = extraction_complete()
    for phase in fiche["phases"]:
        phase["prix_jeh"] = prix
    return ExtractionPhasage.model_validate(fiche)


def test_15_40_le_prix_et_les_jeh_de_la_transaction_ne_retiennent_pas_l_analyse(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-04 amendé (§15.39) : le phasage détermine le montant total sans frais et les JEH,
    que son application écrit dans HubSpot — une transaction qui en porte d'autres ne met
    pas l'analyse en attente."""
    hubspot(proprietes={"montant_total_sans_frais": "7000", "nombre_de_jeh": "30"})
    ia_factice.programmer(_avec_prix_ecrit(320.0))

    _deposer(client, entetes_manage, etude)

    ligne = _analyse(db, etude)
    assert ligne.etat == "prete"
    assert ligne.ecarts == []


def test_pha04_hubspot_indisponible_conserve_le_resultat_en_attente(
    client,
    entetes_manage,
    etude,
    hubspot,
    transaction_hubspot,
    drive_simule,
    ia_factice,
    db: Session,
):
    """NFR-06, §13.4 étape 11 : le CRM injoignable ne fait perdre ni le résultat ni l'état.

    MET-10 refuse l'action avant tout traitement (`502`), et l'analyse reste exactement où elle
    était — c'est ce qui permet de revérifier plus tard sans redéposer.
    """
    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    assert _analyse(db, etude).etat == "en_attente"

    transaction_hubspot(statut_http=503)
    reponse = client.post(f"{RACINE}/{etude.id}/reverifier", headers=entetes_manage)

    assert reponse.status_code == 502
    assert erreur(reponse)["details"]["service"] == "hubspot"
    ligne = _analyse(db, etude)
    assert ligne.etat == "en_attente"
    assert ligne.resultat is not None


# --- PHA-05 : sortir de l'attente sans perdre le travail fait ------------------------------


def test_pha05_reverifier_repasse_l_analyse_a_prete_sans_nouvel_appel_a_l_ia(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-05 : l'analyse devient prête **sans appel au fournisseur**."""
    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    assert _analyse(db, etude).etat == "en_attente"
    appels_avant = len(ia_factice.appels)

    hubspot(contacts=(JEANNE,))  # l'intervenant est associé dans HubSpot
    reponse = client.post(f"{RACINE}/{etude.id}/reverifier", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "prete"
    assert len(ia_factice.appels) == appels_avant
    assert _json_etude(db, etude)["phases"] == []


def _amener_a_la_repartition(client, entetes, etude, hubspot, ia_factice) -> None:
    hubspot(contacts=(JEANNE, PAUL))
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes, etude).status_code == 200


def _repartir(client, entetes, etude, phases=None):
    return client.post(
        f"{RACINE}/{etude.id}/repartir",
        headers=entetes,
        json={"phases": phases or REPARTITION_JEANNE_PAUL},
    )


def test_pha05_repartir_rend_l_analyse_prete_sans_appel_a_l_ia(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-05 et §13.4 étape 3 : une répartition juste → prête, sans appel au
    fournisseur ; elle est conservée, journalisée, et rien n'est encore écrit au JSON."""
    _amener_a_la_repartition(client, entetes_manage, etude, hubspot, ia_factice)
    appels_avant = len(ia_factice.appels)

    reponse = _repartir(client, entetes_manage, etude)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "prete"
    assert corps["repartition"]["phases"][0]["intervenants"] == REPARTITION_JEANNE_PAUL[0]
    assert len(ia_factice.appels) == appels_avant
    assert _analyse(db, etude).repartition == REPARTITION_JEANNE_PAUL
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_REPARTITION)
    assert _json_etude(db, etude)["phases"] == []


def test_pha05_une_repartition_fausse_est_refusee_en_nommant_la_phase(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-05 : une phase qui ne somme pas à ses JEH est refusée au bord, rien n'est
    rangé ni journalisé."""
    _amener_a_la_repartition(client, entetes_manage, etude, hubspot, ia_factice)
    fausse = [
        [{"hubspot_contact_id": "C-1", "nb_jeh": 5}, {"hubspot_contact_id": "C-2", "nb_jeh": 2}],
        [{"hubspot_contact_id": "C-2", "nb_jeh": 12}],
    ]

    reponse = _repartir(client, entetes_manage, etude, fausse)

    assert reponse.status_code == 422
    assert "Phase 1 : 7 JEH répartis sur 8." in reponse.text
    assert _analyse(db, etude).repartition is None
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_REPARTITION) == []


def test_pha05_la_repartition_saisie_est_celle_que_l_application_ecrit(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-06 : la saisie s'écrit telle quelle, un intervenant à zéro absent de sa phase."""
    _amener_a_la_repartition(client, entetes_manage, etude, hubspot, ia_factice)
    _repartir(client, entetes_manage, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    payload = _json_etude(db, etude)
    assert [phase["intervenants"] for phase in payload["phases"]] == [
        REPARTITION_JEANNE_PAUL[0],
        [{"hubspot_contact_id": "C-2", "nb_jeh": 12}],
    ]
    assert payload["totaux"]["jeh_par_intervenant"] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 5},
        {"hubspot_contact_id": "C-2", "nb_jeh": 15},
    ]


def test_pha05_une_repartition_citant_un_contact_desassocie_est_a_revoir(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Paul est désassocié après la saisie, un autre intervenant associé : la saisie ne vaut
    plus, l'analyse attend une nouvelle répartition — rien n'est attribué à sa place."""
    _amener_a_la_repartition(client, entetes_manage, etude, hubspot, ia_factice)
    _repartir(client, entetes_manage, etude)
    autre = ("C-3", ("Intervenant.e",), {"firstname": "Léa", "lastname": "Roux"})

    hubspot(contacts=(JEANNE, autre))
    corps = client.post(f"{RACINE}/{etude.id}/reverifier", headers=entetes_manage).json()

    assert corps["etat"] == "en_attente"
    assert [ecart["ecart"] for ecart in corps["ecarts"]] == [ECART_REPARTITION_A_SAISIR]
    assert corps["repartition"]["intervenants"] == ["C-1", "C-3"]


def test_pha05_une_repartition_qui_omet_un_intervenant_ajoute_refuse_l_application(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Lou est associé après la saisie de Jeanne et Paul : la saisie, qui ne le cite pas, ne lui
    donne pas 0 en silence — l'application est refusée et l'analyse attend une nouvelle
    répartition, comme la même omission en correction de l'aperçu (décision du 2026-10-21)."""
    _amener_a_la_repartition(client, entetes_manage, etude, hubspot, ia_factice)
    assert _repartir(client, entetes_manage, etude).json()["etat"] == "prete"
    lou = ("C-3", ("Intervenant.e",), {"firstname": "Lou", "lastname": "Garnier"})

    hubspot(contacts=(JEANNE, PAUL, lou))
    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    analyse = _analyse(db, etude)
    assert analyse.etat == "en_attente"
    assert [ecart["valeurs"]["etic_docs"] for ecart in analyse.ecarts] == ["intervenant_omis"]
    assert _json_etude(db, etude)["phases"] == []


def test_pha05_completer_reprend_le_resultat_conserve_et_le_document(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-05 : « compléter » lève un manque, avec le résultat précédent en entrée."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    assert _analyse(db, etude).etat == "incomplete"

    reponse = client.post(
        f"{RACINE}/{etude.id}/completer",
        headers=entetes_manage,
        json={"contexte": "Les phases courent du 5 octobre au 18 décembre ; Jeanne fait 5 JEH."},
    )

    assert reponse.status_code == 200, reponse.text
    assert _analyse(db, etude).etat == "prete"
    demande = ia_factice.appels[-1]
    assert demande.contexte is not None
    assert demande.contexte.startswith("Les phases courent")
    assert demande.resultat_precedent is not None
    # Le document n'est plus en mémoire : « compléter » le relit sur le Drive.
    assert demande.document.contenu == PDF_PHASAGE
    assert len(drive_simule.parametres("get_media")) == 1


def test_pha05_un_contexte_de_4001_caracteres_est_refuse(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-05 : la borne est de 4000 caractères, et le refus est au bord (422)."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_lacunaire()))
    _deposer(client, entetes_manage, etude)
    appels_avant = len(ia_factice.appels)

    reponse = client.post(
        f"{RACINE}/{etude.id}/completer", headers=entetes_manage, json={"contexte": "a" * 4001}
    )

    assert reponse.status_code == 422
    assert len(ia_factice.appels) == appels_avant

    # La borne elle-même passe : un schéma resté sur une ancienne limite le refuserait.
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    reponse = client.post(
        f"{RACINE}/{etude.id}/completer", headers=entetes_manage, json={"contexte": "a" * 4000}
    )
    assert reponse.status_code == 200, reponse.text


def test_pha05_le_contexte_complementaire_est_conserve_et_servi(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Le contexte de l'étude est servi : l'écran pré-remplit le suivant avec lui."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    client.post(
        f"{RACINE}/{etude.id}/completer",
        headers=entetes_manage,
        json={"contexte": "Jeanne fait 5 JEH sur la phase 1."},
    )

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]

    assert corps["contexte"] == "Jeanne fait 5 JEH sur la phase 1."


def test_pha05_un_second_completer_remplace_le_contexte(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Un seul contexte, commun : le second « compléter » le remplace — l'écran l'a
    pré-rempli avec le premier, que l'utilisateur a gardé, modifié ou retiré. Ce que le premier
    avait apporté reste dans la fiche de base, jointe à chaque « compléter »."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    for texte in ("Les phases courent du 5 octobre au 18 décembre.", "Jeanne fait 5 JEH."):
        reponse = client.post(
            f"{RACINE}/{etude.id}/completer", headers=entetes_manage, json={"contexte": texte}
        )
        assert reponse.status_code == 200, reponse.text

    assert ia_factice.appels[0].contexte is None
    assert ia_factice.appels[0].resultat_precedent is None
    assert ia_factice.appels[-1].contexte == "Jeanne fait 5 JEH."
    assert ia_factice.appels[-1].resultat_precedent is not None
    assert _analyse(db, etude).contexte == "Jeanne fait 5 JEH."
    assert _analyse(db, etude).etat == "prete"


def test_pha05_completer_part_de_la_fiche_corrigee(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """La fiche de base est la fiche **actuelle** : corrections de l'aperçu comprises."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    ligne = _analyse(db, etude)
    corrigee = copy.deepcopy(ligne.resultat or {})
    corrigee["phases"][0]["titre"] = "Titre corrigé à la main"
    ligne.resultat = corrigee
    db.commit()

    reponse = client.post(
        f"{RACINE}/{etude.id}/completer", headers=entetes_manage, json={"contexte": "Précision."}
    )

    assert reponse.status_code == 200, reponse.text
    base = ia_factice.appels[-1].resultat_precedent
    assert base is not None
    assert base.phases[0].titre == "Titre corrigé à la main"


# --- PHA-01 : contexte au dépôt (décision de Lino du 2026-10-28) ---------------------------


def test_pha01_le_contexte_du_depot_est_range_et_transmis_a_la_premiere_analyse(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Le contexte du dépôt part avec le premier appel, sans fiche de base."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    reponse = _deposer(
        client, entetes_manage, etude, contexte="  La phase 2 est offerte au client.  "
    )

    assert reponse.status_code == 200, reponse.text
    demande = ia_factice.appels[0]
    assert demande.contexte == "La phase 2 est offerte au client."
    assert demande.resultat_precedent is None
    assert _analyse(db, etude).contexte == "La phase 2 est offerte au client."
    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert corps["contexte"] == "La phase 2 est offerte au client."
    # Journalisé comme un « compléter » : la longueur, jamais le texte (NFR-04).
    evenement = evenements_audit(db, action=audit.ACTION_PHASAGE_CONTEXTE)[0]
    assert evenement.details["longueur_contexte"] == len("La phase 2 est offerte au client.")
    assert evenement.details["au_depot"] is True
    assert "offerte" not in str(evenement.details)


def test_adm04_l_analyse_part_avec_les_prompts_regles(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Le prompt système réglé dans l'admin vaut pour la prochaine analyse."""
    db.add(
        Parametre(
            cle=prompts_ia.cle(prompts_ia.ANALYSE_PHASAGE, "systeme"), valeur="Système réglé."
        )
    )
    db.commit()
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    reponse = _deposer(client, entetes_manage, etude)

    assert reponse.status_code == 200, reponse.text
    assert ia_factice.appels[0].consignes.systeme == "Système réglé."


def test_pha01_le_contexte_survit_au_depot_suivant_qui_le_renvoie(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Le contexte est celui de l'étude : un nouveau dépôt qui le renvoie — l'écran l'a
    pré-rempli — le garde, et le transmet à la nouvelle analyse."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_complete()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude, contexte="La phase 2 est offerte.")

    reponse = _deposer(
        client, entetes_manage, etude, contexte="La phase 2 est offerte.", reprise="true"
    )

    assert reponse.status_code == 200, reponse.text
    assert ia_factice.appels[-1].contexte == "La phase 2 est offerte."
    assert ia_factice.appels[-1].resultat_precedent is None
    assert _analyse(db, etude).contexte == "La phase 2 est offerte."
    # Inchangé : aucune entrée `phasage.contexte` pour le second dépôt.
    assert len(evenements_audit(db, action=audit.ACTION_PHASAGE_CONTEXTE)) == 1


@pytest.mark.parametrize("contexte", ["", "   \n  "])
def test_pha01_un_contexte_de_depot_vide_efface_celui_de_l_etude(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session, contexte
):
    """Vide ou blanc, le champ efface le contexte de l'étude — ni 422, ni contexte transmis —
    et l'effacement est journalisé (longueur nulle)."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_complete()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude, contexte="Ancien contexte.")

    reponse = _deposer(client, entetes_manage, etude, contexte=contexte, reprise="true")

    assert reponse.status_code == 200, reponse.text
    assert ia_factice.appels[-1].contexte is None
    assert _analyse(db, etude).contexte is None
    evenements = evenements_audit(db, action=audit.ACTION_PHASAGE_CONTEXTE)
    assert [e.details["longueur_contexte"] for e in evenements] == [
        len("Ancien contexte."),
        0,
    ]


def test_pha01_les_fins_de_ligne_du_formulaire_ne_comptent_qu_une_fois(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Un formulaire multipart envoie les sauts de ligne en CRLF : 999 caractères saisis,
    dont 99 sauts de ligne, en font 1099 sur le fil, et restent admis — rangés en LF."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    saisi = "\n".join(["123456789"] * 100)
    assert len(saisi) == 999

    reponse = _deposer(client, entetes_manage, etude, contexte=saisi.replace("\n", "\r\n"))

    assert reponse.status_code == 200, reponse.text
    assert _analyse(db, etude).contexte == saisi


def test_pha01_un_contexte_de_depot_trop_long_est_refuse_avant_tout_depot(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Même borne que « compléter » : 422 sur `contexte`, rien sur le Drive, aucun appel."""
    hubspot()

    reponse = _deposer(client, entetes_manage, etude, contexte="a" * 4001)

    assert reponse.status_code == 422
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "contexte"]
    assert drive_simule.fichiers == []
    assert ia_factice.appels == ()
    assert db.query(AnalysePhasage).count() == 0


def test_pha03_une_analyse_abandonnee_pendant_l_appel_n_est_pas_rouverte(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, principal_manage, db: Session
):
    """PHA-03 : l'abandon promet que le résultat d'un appel en vol ne sera pas retenu.

    L'abandon arrive pendant l'appel au fournisseur ; quand l'appel aboutit, l'analyse reste
    `abandonnee`, sans résultat, et l'étude peut recevoir un nouveau dépôt. L'appel, facturé,
    est compté.
    """
    from app.core.db import SessionLocal
    from app.services import analyse_phasage

    def abandonner_pendant_l_appel() -> None:
        with SessionLocal() as autre:
            analyse_phasage._abandonner(
                autre, etude_id=etude.id, principal=principal_manage, request=None
            )

    hubspot()
    ia_factice.pendant_l_appel(abandonner_pendant_l_appel)
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    assert _deposer(client, entetes_manage, etude).status_code == 200

    ligne = _analyse(db, etude)
    assert ligne.etat == "abandonnee"
    assert ligne.resultat is None
    assert ligne.nb_appels_ia == 1
    analyse = evenements_audit(db, action=audit.ACTION_PHASAGE_ANALYSE)[0]
    assert analyse.details["retenu"] is False
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude, nom="relance.pdf").status_code == 200


def test_pha05_une_reprise_de_zero_pendant_l_appel_ne_trouble_pas_la_nouvelle(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-05 : l'analyse remplacée pendant son appel ne trouble pas la nouvelle.

    Le second dépôt (reprise de zéro) a lieu pendant le premier appel et supprime la première
    analyse (§15.40) : sa tâche, en aboutissant, ne trouve plus de ligne, et n'écrit rien sur la
    nouvelle.
    """
    from app.core.db import SessionLocal
    from app.models import Etude

    def reprendre_pendant_l_appel() -> None:
        # La reprise de zéro, telle que `_ouvrir_analyse` l'écrit : suppression de l'ouverte et
        # nouvelle ligne `en_cours`, dans une même transaction.
        with SessionLocal.begin() as autre:
            premiere = autre.query(AnalysePhasage).one()
            autre.delete(premiere)
            autre.flush()
            autre.add(
                AnalysePhasage(
                    etude_id=autre.get(Etude, etude.id).id,
                    drive_file_id=premiere.drive_file_id,
                    source="phasage",
                    fichier_depose=True,
                    etat="en_cours",
                    ecarts=[],
                    contexte=None,
                    nom_fichier="phasage-v2.pdf",
                    membre_id=premiere.membre_id,
                )
            )

    hubspot()
    ia_factice.pendant_l_appel(reprendre_pendant_l_appel)
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    assert _deposer(client, entetes_manage, etude).status_code == 200

    db.expire_all()
    (ligne,) = db.query(AnalysePhasage).all()
    assert (ligne.nom_fichier, ligne.etat, ligne.resultat) == ("phasage-v2.pdf", "en_cours", None)
    assert ligne.nb_appels_ia == 0


def test_pha07_une_reponse_rejetee_est_comptee_et_journalisee(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-07 : un appel facturé dont la réponse est rejetée laisse sa trace de coût."""
    hubspot()
    ia_factice.programmer_rejet(consommation_entree=1200, consommation_sortie=16000)

    assert _deposer(client, entetes_manage, etude).status_code == 200

    ligne = _analyse(db, etude)
    assert ligne.etat == "echouee"
    assert ligne.erreur["code"] == "reponse_tronquee"
    assert (ligne.nb_appels_ia, ligne.consommation_entree, ligne.consommation_sortie) == (
        1,
        1200,
        16000,
    )
    analyse = evenements_audit(db, action=audit.ACTION_PHASAGE_ANALYSE)[0]
    assert analyse.details["code"] == "reponse_tronquee"


def test_pha05_un_completer_sur_une_ligne_perimee_est_refuse(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, principal_manage, db: Session
):
    """PHA-05 : deux « compléter » concurrents ne lancent qu'un appel, sans perdre de contexte.

    Le second a lu l'analyse avant que le premier ne la remette `en_cours` : la ligne qu'il
    tient est périmée, et l'écriture la relit en base avant de décider.
    """
    from app.core.db import SessionLocal
    from app.core.errors import AppError
    from app.services import analyse_phasage

    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_lacunaire()))
    _deposer(client, entetes_manage, etude)

    with SessionLocal() as second:
        perimee = analyse_phasage.obtenir_ouverte(second, etude.id)
        with SessionLocal.begin() as premier:
            ligne = analyse_phasage.obtenir_ouverte(premier, etude.id)
            analyse_phasage._consigner_contexte(
                premier,
                ligne,
                texte="Premier.",
                principal=principal_manage,
                request=None,
            )

        with pytest.raises(AppError) as refus:
            analyse_phasage._consigner_contexte(
                second,
                perimee,
                texte="Second.",
                principal=principal_manage,
                request=None,
            )
        second.rollback()

    assert refus.value.details["raison"] == "analyse_en_cours"
    assert _analyse(db, etude).contexte == "Premier."


# --- PHA-06 : aperçu et confirmation -------------------------------------------------------


def _amener_a_prete(client, entetes, etude, hubspot, ia_factice) -> None:
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes, etude).status_code == 200


def test_pha06_l_apercu_reflete_exactement_le_resultat(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-06 : synthèse, phases et leurs semaines, prix et intervenants, livrables,
    totaux calculés — et aucun nom de personne."""
    _amener_a_la_repartition(client, entetes_manage, etude, hubspot, ia_factice)
    _repartir(client, entetes_manage, etude)

    apercu = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]["apercu"]

    json_etude = apercu["json_etude"]
    assert json_etude["synthese"]["objectifs"].startswith("Moderniser")
    assert [phase["numero"] for phase in json_etude["phases"]] == [1, 2]
    premiere = json_etude["phases"][0]
    assert premiere["intervenants"] == REPARTITION_JEANNE_PAUL[0]
    assert (premiere["semaine_debut"], premiere["semaine_fin"]) == (1, 4)
    assert premiere["prix_jeh"] == parametres.defauts()[parametres.CLE_PRIX_JEH_DEFAUT]
    # Pas de signature sur la transaction : les semaines ne se datent pas encore (MET-06).
    assert (premiere["date_debut"], premiere["date_fin"]) == (None, None)
    assert json_etude["totaux"]["nb_jeh_total"] == 20
    assert json_etude["totaux"]["prix_total"] == 9000.0
    assert {"hubspot_contact_id": "C-2", "nb_jeh": 15} in json_etude["totaux"][
        "jeh_par_intervenant"
    ]
    assert [livrable["nom"] for livrable in json_etude["livrables"]] == ["Site vitrine"]
    assert [element["nom"] for element in json_etude["elements_client"]] == ["Chartre graphique"]
    # À côté du payload, ce que son application changera (PHA-09) — rien d'autre.
    assert set(apercu) == {"json_etude", "changements", "avertissement_phases_gratuites"}


def test_met06_les_semaines_se_datent_depuis_la_signature(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de MET-06 (amendé le 2026-10-05) : sans signature, dates vides et semaines
    conservées ; la resynchronisation qui apporte la signature — un mercredi — date les phases
    du lundi suivant au vendredi de leur dernière semaine, sans rien toucher d'autre."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)
    client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)
    avant = _json_etude(db, etude)
    assert [phase["date_debut"] for phase in avant["phases"]] == [None, None]

    hubspot(proprietes={"date_signature": "2026-10-07"})
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    apres = _json_etude(db, etude)
    assert [(phase["date_debut"], phase["date_fin"]) for phase in apres["phases"]] == [
        ("2026-10-12", "2026-11-06"),
        ("2026-11-09", "2026-12-25"),
    ]
    for champ in ("semaine_debut", "semaine_fin", "intervenants", "prix_jeh", "titre"):
        assert [p[champ] for p in apres["phases"]] == [p[champ] for p in avant["phases"]]


def test_pha06_tant_que_l_apercu_n_est_pas_confirme_le_json_est_inchange(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-06 : rien n'est écrit tant que l'utilisateur ne confirme pas."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)

    client.get(f"{RACINE}/{etude.id}", headers=entetes_manage)

    payload = _json_etude(db, etude)
    assert payload["phases"] == []
    assert payload["livrables"] == []
    assert payload["synthese"]["objectifs"] is None
    assert payload["phasage"]["analyse_id"] is None


def test_pha06_la_confirmation_ecrit_les_blocs_de_phasage_et_le_bloc_phasage(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-06 et §13.4 étape 4 : phases, livrables, objectifs, limites, JEH par personne."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "appliquee"
    payload = _json_etude(db, etude)
    assert [phase["titre"] for phase in payload["phases"]] == [
        "Cadrage et maquettes",
        "Intégration et recette",
    ]
    assert payload["synthese"]["limites"].startswith("L'hébergement")
    assert [livrable["nom"] for livrable in payload["livrables"]] == ["Site vitrine"]
    assert payload["totaux"]["jeh_par_intervenant"] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 20},
    ]
    assert payload["phasage"]["analyse_id"] == str(_analyse(db, etude).id)
    assert payload["phasage"]["fichier"] == "0421 - Phasage - Transaction.pdf"
    assert payload["phasage"]["applique_le"] is not None
    # Le phasage ne donne aucun prix : l'audit garde le prix par défaut et ses phases (PHA-04).
    (entree,) = evenements_audit(db, action=audit.ACTION_PHASAGE_APPLICATION)
    assert entree.details["prix_jeh_par_defaut"] == {"prix_jeh": 450.0, "phases": [1, 2]}


# --- §15.39 : l'application écrit les montants dans HubSpot ---------------------------------

#: Une transaction neuve : le nombre de JEH et un total saisis d'avance, aucun frais.
SANS_FRAIS = {
    "montant_total_sans_frais": "9000",
    "nombre_de_jeh": "30",
    "amount": "",
    "frais_de_gestion": "",
    "eco_participation": "",
}


def _ouvertes(db: Session) -> set[str]:
    db.expire_all()
    return {i.nature for i in db.query(Incoherence).filter(Incoherence.levee_at.is_(None))}


def test_15_40_l_application_ecrit_les_montants_en_un_seul_patch(
    client,
    entetes_manage,
    etude,
    hubspot,
    transaction_hubspot_modifiable,
    drive_simule,
    ia_factice,
    db: Session,
):
    """Le commercial n'a qu'à importer le phasage : le montant total sans frais et les JEH
    viennent des phases, les frais des pourcentages par défaut — 15 % et 3 % du montant
    total, frais compris —, et le montant est la somme. Un seul PATCH, journalisé — après les
    lignes, qui ont leur propre entrée."""
    hubspot(proprietes=SANS_FRAIS)
    ecritures = transaction_hubspot_modifiable({**PROPRIETES_CONCORDANTES, **SANS_FRAIS})
    ia_factice.programmer(_avec_prix_ecrit(320.0))
    _deposer(client, entetes_manage, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "appliquee"
    assert reponse.json()["avertissement"] is None
    # 6 400 / 0,82 = 7 804,88 € : 1 170,73 € et 234,15 €.
    assert ecritures == [
        {
            "montant_total_sans_frais": "6400",
            "nombre_de_jeh": "20",
            "frais_de_gestion": "1170.73",
            "eco_participation": "234.15",
            "amount": "7804.88",
        }
    ]
    assert _json_etude(db, etude)["transaction"]["montant"] == 7804.88
    assert _ouvertes(db) == set()
    lignes, montants = evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS)
    assert len(lignes.details["lignes"]["creees"]) == 4  # deux phases, deux frais
    assert montants.details["hubspot_apres"]["amount"] == 7804.88


def test_15_40_un_prix_different_de_hubspot_n_ouvre_aucune_incoherence(
    client,
    entetes_manage,
    etude,
    hubspot,
    transaction_hubspot_modifiable,
    drive_simule,
    ia_factice,
    db: Session,
):
    """L'analyse et l'application se contrôlent contre la transaction que l'écriture des
    montants laissera : 20 JEH à 320 € contre 30 JEH pour 9 000 € dans HubSpot n'ouvrent pas
    de `phasage_incoherent` — ni ouvert puis levé, ni consigné dans l'audit (PHA-04, MET-17)."""
    hubspot(proprietes=SANS_FRAIS)
    transaction_hubspot_modifiable({**PROPRIETES_CONCORDANTES, **SANS_FRAIS})
    ia_factice.programmer(_avec_prix_ecrit(320.0))
    _deposer(client, entetes_manage, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert [(i.nature, i.details) for i in db.query(Incoherence)] == []
    assert evenements_audit(db, action=audit.ACTION_INCOHERENCE_DETECTION) == []
    assert evenements_audit(db, action=audit.ACTION_INCOHERENCE_LEVEE) == []


def test_15_40_une_etude_ancienne_garde_ses_frais_a_l_application(
    client,
    entetes_manage,
    etude,
    hubspot,
    transaction_hubspot_modifiable,
    drive_simule,
    ia_factice,
):
    """Des frais que HubSpot porte déjà — 0 compris — ne sont pas écrasés par les défauts."""
    proprietes = {**PROPRIETES_CONCORDANTES, "montant_total_sans_frais": "9000", "amount": "9000"}
    hubspot(proprietes=proprietes)
    ecritures = transaction_hubspot_modifiable(proprietes)
    ia_factice.programmer(_avec_prix_ecrit(320.0))
    _deposer(client, entetes_manage, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert ecritures == [{"montant_total_sans_frais": "6400", "amount": "6400"}]


#: Refus de HubSpot d'une application privée sans le scope d'écriture, tel que HubSpot le sert.
REFUS_SCOPE = {
    "status": "error",
    "message": "This app hasn't been granted all required scopes to make this call.",
    "category": "MISSING_SCOPES",
}


def test_pha06_un_refus_de_hubspot_refuse_l_application(
    client,
    entetes_manage,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    respx_router,
    lignes_hubspot,
    db: Session,
    caplog,
):
    """HubSpot refuse d'écrire les lignes (scope manquant) : `502` qui le dit, rien
    d'appliqué — JSON inchangé, analyse `prete`, aucun audit d'application ni d'écriture —, et
    la cause lisible dans les journaux. L'application relancée, une fois la cause levée,
    aboutit (§15.39)."""
    hubspot(proprietes=SANS_FRAIS)
    scope_accorde = False

    def _creer(requete: httpx.Request) -> httpx.Response:
        if not scope_accorde:
            return httpx.Response(403, json=REFUS_SCOPE)
        lignes = lignes_hubspot.setdefault(etude.hubspot_deal_id, {})
        identifiant = f"N{len(lignes) + 1}"
        proprietes = json.loads(requete.content)["properties"]
        lignes[identifiant] = {**proprietes, "createdate": "2099-01-01T00:00:00.000Z"}
        return httpx.Response(201, json={"id": identifiant})

    respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_LIGNES).mock(
        side_effect=_creer
    )
    ia_factice.programmer(_avec_prix_ecrit(320.0))
    _deposer(client, entetes_manage, etude)
    avant = _json_etude(db, etude)

    with caplog.at_level(logging.WARNING, logger="app.services.montants_hubspot"):
        reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    erreur = reponse.json()["error"]
    assert "les lignes de la transaction" in erreur["message"]
    assert "droit requis" in erreur["message"]
    assert erreur["details"]["statut"] == 403
    assert _json_etude(db, etude)["phases"] == avant["phases"]
    assert _analyse(db, etude).etat == "prete"
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_APPLICATION) == []
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS) == []
    (refus,) = [e for e in caplog.records if e.getMessage() == "écriture refusée par HubSpot"]
    assert (refus.statut, refus.categorie) == (403, "MISSING_SCOPES")
    assert "required scopes" in refus.message_hubspot

    scope_accorde = True
    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(return_value=httpx.Response(200, json={"id": "x", "properties": {}}))
    relance = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert relance.status_code == 200, relance.text
    assert _analyse(db, etude).etat == "appliquee"
    assert len(lignes_hubspot[etude.hubspot_deal_id]) == 2 + 2  # deux phases, deux frais


def test_pha06_une_ecriture_partielle_est_defaite_et_n_est_pas_adoptee(
    client,
    entetes_manage,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    respx_router,
    lignes_hubspot,
    db: Session,
):
    """Les lignes passent, puis HubSpot refuse les montants : les lignes créées sont
    supprimées, et la resynchronisation suivante n'adopte aucune phase (§15.41) — le JSON
    reste celui d'avant l'application."""
    hubspot(proprietes=SANS_FRAIS)
    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(return_value=httpx.Response(403, json=REFUS_SCOPE))
    ia_factice.programmer(_avec_prix_ecrit(320.0))
    _deposer(client, entetes_manage, etude)
    avant = _json_etude(db, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert "les montants de la transaction" in reponse.json()["error"]["message"]
    assert "Rien n'a été modifié" in reponse.json()["error"]["message"]
    assert lignes_hubspot.get(etude.hubspot_deal_id, {}) == {}
    assert _analyse(db, etude).etat == "prete"

    resynchro = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert resynchro.status_code == 200, resynchro.text
    assert _json_etude(db, etude)["phases"] == avant["phases"]
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS) == []


def test_pha06_une_ecriture_que_hubspot_ne_laisse_pas_defaire_est_auditee(
    client,
    entetes_manage,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    respx_router,
    lignes_hubspot,
    db: Session,
):
    """HubSpot refuse les montants, puis la suppression des lignes créées : la réponse dit
    qu'une partie de l'écriture reste dans HubSpot, et l'audit garde les lignes restées."""
    hubspot(proprietes=SANS_FRAIS)
    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(return_value=httpx.Response(403, json=REFUS_SCOPE))
    respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path=f"{CHEMIN_LIGNES}/batch/archive"
    ).mock(side_effect=None, return_value=httpx.Response(403, json=REFUS_SCOPE))
    ia_factice.programmer(_avec_prix_ecrit(320.0))
    _deposer(client, entetes_manage, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert "n'a pas pu être défaite" in reponse.json()["error"]["message"]
    assert _analyse(db, etude).etat == "prete"
    (entree,) = evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS)
    restes = entree.details["restes_dans_hubspot"]["lignes_creees"]
    assert sorted(restes) == sorted(lignes_hubspot[etude.hubspot_deal_id])


def test_pha06_une_propriete_inconnue_du_portail_est_nommee_dans_le_refus(
    client,
    entetes_manage,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    respx_router,
    lignes_hubspot,
    db: Session,
):
    """HubSpot refuse les montants pour une propriété absente du portail : « Écrire dans
    HubSpot » échouerait de même. Le refus est le `409` qui nomme la propriété et renvoie à la
    correspondance, après la remise en état — rien n'est appliqué."""
    hubspot(proprietes=SANS_FRAIS)
    detail = (
        '[{"error":"PROPERTY_DOESNT_EXIST",'
        '"message":"Property \\"nombre_de_jeh\\" does not exist"}]'
    )
    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(return_value=httpx.Response(400, json={"message": detail}))
    ia_factice.programmer(_avec_prix_ecrit(320.0))
    _deposer(client, entetes_manage, etude)
    avant = _json_etude(db, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    erreur = reponse.json()["error"]
    assert "« nombre_de_jeh »" in erreur["message"]
    assert "Correspondance HubSpot" in erreur["message"]
    assert "Rien n'a été modifié" in erreur["message"]
    assert erreur["details"]["proprietes"] == ["nombre_de_jeh"]
    assert lignes_hubspot.get(etude.hubspot_deal_id, {}) == {}
    assert _json_etude(db, etude)["phases"] == avant["phases"]
    assert _analyse(db, etude).etat == "prete"
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_APPLICATION) == []
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS) == []


def test_15_40_une_resynchronisation_en_echec_apres_l_ecriture_n_est_pas_un_refus(
    client,
    entetes_manage,
    etude,
    hubspot,
    transaction_hubspot_modifiable,
    drive_simule,
    ia_factice,
    db: Session,
    monkeypatch,
):
    """HubSpot accepte les montants, puis la resynchronisation qui suit échoue : ils sont
    écrits — et journalisés —, l'avertissement ne dit pas le contraire, et aucune incohérence
    n'est rétablie sur l'ancienne transaction. Le JSON a une synchronisation de retard."""
    from app.services import etudes_json

    hubspot(proprietes=SANS_FRAIS)
    ecritures = transaction_hubspot_modifiable({**PROPRIETES_CONCORDANTES, **SANS_FRAIS})
    ia_factice.programmer(_avec_prix_ecrit(320.0))
    _deposer(client, entetes_manage, etude)
    resynchroniser = etudes_json.resynchroniser

    async def _en_panne_apres_ecriture(*args, **kwargs):
        if kwargs.get("transaction") is not None:
            raise IntegrationError("hubspot", "http_503", "Indisponible.", 503)
        return await resynchroniser(*args, **kwargs)

    monkeypatch.setattr(etudes_json, "resynchroniser", _en_panne_apres_ecriture)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "appliquee"
    avertissement = reponse.json()["avertissement"]
    assert "n'ont pas pu être écrits" not in avertissement
    assert "écrits dans HubSpot" in avertissement
    assert len(ecritures) == 1
    assert len(evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS)) == 2  # lignes, montants
    assert _ouvertes(db) == set()


def test_15_40_l_application_garde_le_prix_par_defaut_de_l_apercu_confirme(
    client,
    entetes_manage,
    etude,
    hubspot,
    transaction_hubspot_modifiable,
    drive_simule,
    ia_factice,
    db: Session,
):
    """Le prix du JEH par défaut change dans les Paramètres entre l'aperçu et la
    confirmation : l'application écrit — dans le JSON et dans HubSpot — le prix montré, pas
    le nouveau (PHA-04, PHA-06)."""
    proprietes = {**SANS_FRAIS, "montant_total_sans_frais": "7000"}
    hubspot(proprietes=proprietes)
    ecritures = transaction_hubspot_modifiable({**PROPRIETES_CONCORDANTES, **proprietes})
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    assert _analyse(db, etude).etat == "prete"
    db.add(Parametre(cle=parametres.CLE_PRIX_JEH_DEFAUT, valeur=500))
    db.commit()

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert {phase["prix_jeh"] for phase in _json_etude(db, etude)["phases"]} == {450.0}
    # 20 JEH à 450 € : 9 000 € sans frais, comme l'aperçu l'a montré.
    assert ecritures[0]["montant_total_sans_frais"] == "9000"
    (entree,) = evenements_audit(db, action=audit.ACTION_PHASAGE_APPLICATION)
    assert entree.details["prix_jeh_par_defaut"]["prix_jeh"] == 450.0


@pytest.mark.parametrize("action", ["reverifier", "appliquer"])
def test_pha04_le_controle_reprend_la_transaction_lue_par_la_resynchronisation(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, respx_router, action
):
    """MET-10 puis PHA-04 : une seule lecture de la transaction et de ses associations de
    contacts, celle de la resynchronisation."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)
    transaction_avant = lectures_transaction(respx_router, "DEAL-0421")
    associations_avant = lectures_associations_contacts(respx_router, "DEAL-0421")

    reponse = client.post(f"{RACINE}/{etude.id}/{action}", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert lectures_transaction(respx_router, "DEAL-0421") == transaction_avant + 1
    assert lectures_associations_contacts(respx_router, "DEAL-0421") == associations_avant + 1


def test_pha06_une_confirmation_remplace_integralement_les_blocs_de_phasage(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-06, PHA-09 : une phase ou un livrable d'une analyse précédente que la nouvelle ne cite
    plus disparaît — la liste que le document donne fait foi."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)
    client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    allegee = extraction_complete()
    allegee["phases"] = allegee["phases"][:1]
    allegee["phases"][0]["nb_jeh"] = 20
    allegee["livrables"][0]["nom"] = "Maquettes"
    allegee["livrables"][0]["phase"] = 1
    ia_factice.programmer(ExtractionPhasage.model_validate(allegee))
    hubspot(proprietes={"montant_total_sans_frais": "9000"})
    _deposer(client, entetes_manage, etude, nom="phasage-v2.pdf")
    client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    payload = _json_etude(db, etude)
    assert len(payload["phases"]) == 1
    assert [livrable["nom"] for livrable in payload["livrables"]] == ["Maquettes"]


def test_pha06_une_analyse_en_attente_ne_s_applique_pas(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-04 : rien n'est appliqué tant qu'un écart dure."""
    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "analyse_non_prete"
    assert _json_etude(db, etude)["phases"] == []


def test_pha06_un_ecart_apparu_depuis_renvoie_l_analyse_en_attente_sans_ecrire(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-04 rejoué à l'application : HubSpot a changé entre « prête » et la confirmation."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)
    hubspot(contacts=())  # Jeanne est désassociée entre-temps

    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["ecarts"] == [ECART_AUCUN_INTERVENANT]
    assert _analyse(db, etude).etat == "en_attente"
    assert _json_etude(db, etude)["phases"] == []


def test_pha06_les_documents_deja_generes_ne_sont_pas_modifies(
    client,
    entetes_manage,
    etude,
    hubspot,
    drive_simule,
    ia_factice,
    make_type_document,
    make_document,
    db: Session,
):
    """CA de PHA-06 : l'application écrit le JSON, pas les documents déjà produits."""
    type_ce = make_type_document(code="CX", libelle="Convention d'étude")
    document = make_document(etude=etude, type_document=type_ce, nom_fichier="CE-0421.docx")
    avant = (document.drive_file_id, document.statut, document.nom_fichier)
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)

    client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)

    db.expire_all()
    relu = db.get(Document, document.id)
    assert (relu.drive_file_id, relu.statut, relu.nom_fichier) == avant


def test_met09_une_resynchronisation_ne_modifie_pas_les_blocs_du_phasage(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """§13.4 étape 4 : « Rafraîchir la synchro » ne touche pas ce que le phasage a écrit."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)
    client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)
    avant = _json_etude(db, etude)

    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    apres = _json_etude(db, etude)
    for bloc in ("synthese", "phases", "livrables", "elements_client", "totaux", "phasage"):
        assert apres[bloc] == avant[bloc], bloc


# --- PHA-07 : traçabilité ------------------------------------------------------------------


def test_pha07_le_cycle_complet_se_reconstitue_dans_le_journal_d_audit(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """CA de PHA-07 : dépôt, appel à l'IA, contexte, revérification, répartition et
    application journalisés."""
    hubspot(contacts=())
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    client.post(
        f"{RACINE}/{etude.id}/completer",
        headers=entetes_manage,
        json={"contexte": "La phase 1 couvre les semaines 1 à 4, la phase 2 les semaines 5 à 11."},
    )
    hubspot(contacts=(JEANNE, PAUL))
    client.post(f"{RACINE}/{etude.id}/reverifier", headers=entetes_manage)
    _repartir(client, entetes_manage, etude)
    reponse = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text

    actions = [evenement.action for evenement in evenements_audit(db)]
    for attendue in (
        audit.ACTION_PHASAGE_DEPOT,
        audit.ACTION_PHASAGE_ANALYSE,
        audit.ACTION_PHASAGE_CONTEXTE,
        audit.ACTION_PHASAGE_REVERIFICATION,
        audit.ACTION_PHASAGE_REPARTITION,
        audit.ACTION_PHASAGE_APPLICATION,
    ):
        assert attendue in actions, attendue
    assert actions.count(audit.ACTION_PHASAGE_ANALYSE) == 2


def test_pha07_le_modele_et_la_consommation_sont_consignes_sur_l_analyse(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-07 : le modèle servi et les cumuls de consommation se relisent sur la ligne."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)

    ligne = _analyse(db, etude)

    assert ligne.modele == "factice-1"
    assert ligne.nb_appels_ia == 1
    assert ligne.consommation_entree > 0
    assert ligne.consommation_sortie > 0


def test_nfr05_le_contexte_complementaire_n_entre_pas_dans_le_journal_d_audit(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """§11.3 : le journal d'audit est lisible par tout `manage` — il porte la longueur,
    jamais le texte, qui reste sur la ligne d'analyse."""
    hubspot()
    ia_factice.programmer(
        ExtractionPhasage.model_validate(extraction_lacunaire()),
        ExtractionPhasage.model_validate(extraction_complete()),
    )
    _deposer(client, entetes_manage, etude)
    client.post(
        f"{RACINE}/{etude.id}/completer",
        headers=entetes_manage,
        json={"contexte": "Secret de polichinelle 0421."},
    )

    evenement = evenements_audit(db, action=audit.ACTION_PHASAGE_CONTEXTE)[0]
    assert "Secret de polichinelle" not in str(evenement.details)
    assert evenement.details["longueur_contexte"] == len("Secret de polichinelle 0421.")


# --- Droits (ADM-06) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("methode", "chemin"),
    [
        ("get", ""),
        ("post", "/reverifier"),
        ("post", "/repartir"),
        ("post", "/appliquer"),
        ("post", "/abandonner"),
    ],
)
def test_adm06_les_routes_d_admin_du_phasage_exigent_manage(
    client, entetes_write, etude, methode, chemin
):
    """AUTH-08 : l'admin est réservée à `eticdocs.manage`, phasage compris."""
    reponse = getattr(client, methode)(f"{RACINE}/{etude.id}{chemin}", headers=entetes_write)

    assert reponse.status_code == 403
    assert erreur(reponse)["details"]["required_permission"] == "eticdocs.manage"


def test_pha03_une_etude_sans_analyse_n_est_pas_une_erreur(client, entetes_manage, etude):
    """PHA-03 : l'écran doit pouvoir inviter à déposer, pas afficher un échec."""
    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()

    assert corps == {
        "analyse": None,
        "phasage_attendu": True,
        "natures": ["phasage", "PC", "CE"],
        "depot_possible": True,
        "documents_analysables": [],
    }


def test_pha03_abandonner_ferme_l_analyse_sans_rien_ecrire(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-03 : l'analyse abandonnée reste jusqu'au dépôt suivant (§15.40), qui est admis."""
    _amener_a_prete(client, entetes_manage, etude, hubspot, ia_factice)

    reponse = client.post(f"{RACINE}/{etude.id}/abandonner", headers=entetes_manage)

    assert reponse.status_code == 200
    assert reponse.json()["etat"] == "abandonnee"
    assert _analyse(db, etude).resultat is not None
    assert _json_etude(db, etude)["phases"] == []


def test_le_double_du_fournisseur_ne_sort_jamais_sur_le_reseau(
    ia_factice: FournisseurIAFactice,
):
    """INT-08 : la suite s'exécute sur l'implémentation factice, sans appel réseau."""
    assert ia_factice.appels == ()


# --- Échecs et états périmés ---------------------------------------------------------------


def test_pha03_un_pdf_illisible_par_le_fournisseur_ne_dit_pas_de_relancer(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """NFR-06 : un `400` du fournisseur (PDF protégé, endommagé) se reproduirait à l'identique."""
    hubspot()
    ia_factice.programmer_panne(code="http_400")

    _deposer(client, entetes_manage, etude)

    ligne = _analyse(db, etude)
    assert ligne.etat == "echouee"
    assert "ne parvient pas à lire ce document" in ligne.erreur["message"]
    assert "Relancez" not in ligne.erreur["message"]


def test_pha03_une_cle_api_retiree_avant_la_tache_dit_a_qui_s_adresser(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session, monkeypatch
):
    """INT-09 : la clé devenue illisible entre le dépôt et la tâche n'est pas un échec générique."""
    from app.core.errors import not_found
    from app.services import analyse_phasage

    def _cle_retiree(_db):
        raise not_found("La clé API du fournisseur d'IA n'est pas enregistrée : renseignez-la.")

    hubspot()
    monkeypatch.setattr(analyse_phasage, "fournisseur_ia", _cle_retiree)

    _deposer(client, entetes_manage, etude)

    ligne = _analyse(db, etude)
    assert ligne.etat == "echouee"
    assert ligne.erreur["message"].startswith("La clé API du fournisseur d'IA")
    assert ligne.erreur["code"] == "parametres_ia_illisibles"


class _CrmEnPanne:
    """HubSpot dont les deux lectures de l'évaluation échouent."""

    async def contacts_associes(self, *_args, **_kwargs):
        raise IntegrationError("hubspot", "http_503", "Indisponible.", 503)


async def test_pha04_une_attente_pour_hubspot_indisponible_ne_garde_pas_d_ecart_perime(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session, monkeypatch
):
    """Les écarts d'un contrôle précédent ne décrivent plus une analyse qu'on n'a pas pu
    confronter : l'écran afficherait sinon « cohérence non vérifiée » **et** un vieil écart."""
    from app.services import analyse_phasage, etudes

    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    ligne = _analyse(db, etude)
    assert ligne.etat == "en_attente"
    assert ligne.ecarts

    async def _transaction_en_panne(*_args, **_kwargs):
        raise IntegrationError("hubspot", "http_503", "Indisponible.", 503)

    monkeypatch.setattr(etudes, "lire_transaction", _transaction_en_panne)
    await analyse_phasage.evaluer(
        db,
        analyse_id=ligne.id,
        depuis=analyse_phasage.ETATS_REVERIFIABLES,
        hubspot=_CrmEnPanne(),  # type: ignore[arg-type]
    )

    ligne = _analyse(db, etude)
    assert ligne.etat == "en_attente"
    assert ligne.erreur["code"] == "hubspot_indisponible"
    assert ligne.ecarts == []


def _laisser_en_cours(db: Session, etude, *, depuis_minutes: int) -> None:
    ligne = _analyse(db, etude)
    ligne.etat = "en_cours"
    ligne.updated_at = datetime.now(UTC) - timedelta(minutes=depuis_minutes)
    db.commit()


def test_pha03_une_analyse_en_cours_sans_tache_depuis_longtemps_est_fermee_a_la_lecture(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """PHA-03 : une tâche morte sans redémarrage ne bloque pas l'étude jusqu'au prochain."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    _laisser_en_cours(db, etude, depuis_minutes=20)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()

    assert corps["analyse"]["etat"] == "echouee"
    assert corps["analyse"]["erreur"]["code"] == "interrompue"
    assert corps["depot_possible"] is True


def test_pha03_une_analyse_en_cours_recente_reste_en_cours(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """La tâche d'une analyse récente peut encore aboutir : rien n'est fermé."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    _laisser_en_cours(db, etude, depuis_minutes=2)

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()

    assert corps["analyse"]["etat"] == "en_cours"
    assert corps["depot_possible"] is False


@pytest.mark.parametrize(
    ("contrat", "domaine"),
    [
        (EtatAnalyse, constants.ETATS_ANALYSE),
        (CodeEcart, constants.ECARTS_PHASAGE),
        (IssueAnalyse, constants.ISSUES_ECART),
    ],
    ids=["etat", "ecart", "issue"],
)
def test_les_codes_servis_sont_exactement_ceux_du_domaine(
    contrat: Any, domaine: tuple[str, ...]
) -> None:
    """Le `Literal` servi aux écrans et le domaine de la base décrivent la même liste : un état
    ajouté d'un seul côté ferait échouer la réponse (500) ou serait inconnu des écrans."""
    assert list(get_args(contrat)) == list(domaine)


# --- Migration 0044 : un seul contexte par étude --------------------------------------------

M0044 = charger_module(
    Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0044_contexte_phasage_commun.py"
)


def test_0044_les_contextes_d_une_analyse_sont_reunis_dans_l_ordre() -> None:
    """Rien de ce qui a été écrit n'est perdu : les textes, dans l'ordre, une ligne vide entre."""
    contextes = [
        {"texte": "Premier.", "membre_id": "M-1", "ajoute_le": "2026-10-28T10:00:00+00:00"},
        {"texte": "  ", "membre_id": "M-1", "ajoute_le": "2026-10-28T11:00:00+00:00"},
        {"texte": "Second.", "membre_id": "M-2", "ajoute_le": "2026-10-29T10:00:00+00:00"},
    ]

    assert M0044.contexte_reuni(contextes) == "Premier.\n\nSecond."
    assert M0044.contexte_reuni([]) is None
    assert M0044.contexte_reuni(None) is None
