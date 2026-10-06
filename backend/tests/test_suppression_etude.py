"""Suppression d'une étude d'ETIC Docs — cahier §5.1.1 (décisions des 2026-10-05 et -06).

Quatre propriétés : la suppression emporte ce que la base rattache à l'étude, mais ni le journal
d'audit ni les autres études ; une convention cadre qui encadre des BC est refusée sans recours ;
des documents référencés exigent une confirmation, comme dans ETIC Members ; le dossier Drive
n'est mis à la corbeille que sur demande, et jamais avant qu'un refus ait pu tomber.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import TYPE_CONFIRMATION_REQUISE
from app.integrations.drive import SOUS_DOSSIER_ETUDES, DriveClient
from app.models import AnalysePhasage, Document, Etude, EtudeJson, Incoherence
from app.services import audit
from tests import PORTAIL_HUBSPOT, VARIABLES
from tests.aides import erreur, evenements_audit
from tests.faux_drive import FauxServiceDrive, erreur_http

RACINE = "/api/v1/etudes"
RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]
#: Racine du client explicite de la fixture `client_drive`.
RACINE_CLIENT = "RACINE"


def _dossier_etude(drive: FauxServiceDrive, nom: str) -> str:
    return drive.dossier(drive.dossier(RACINE_DRIVE, SOUS_DOSSIER_ETUDES), nom)


def _compter(db: Session, modele: type) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(modele)) or 0


def _avec_json_et_incoherence(db: Session, etude: Etude) -> None:
    db.add_all(
        [
            EtudeJson(
                etude_id=etude.id,
                payload={},
                schema_version=1,
                sync_at=datetime(2026, 9, 1, tzinfo=UTC),
            ),
            Incoherence(
                nature="numero_divergent", hubspot_deal_id=etude.hubspot_deal_id, etude_id=etude.id
            ),
        ]
    )
    db.commit()


def test_suppression_emporte_json_et_incoherences_et_journalise(
    client, entetes_manage, db: Session, make_etude
) -> None:
    etude = make_etude(numero="3732")
    make_etude(numero="3733")
    _avec_json_et_incoherence(db, etude)
    etude_id = etude.id

    reponse = client.delete(f"{RACINE}/{etude_id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    db.expire_all()
    assert [e.numero for e in db.scalars(select(Etude))] == ["3733"]
    assert _compter(db, EtudeJson) == 0
    assert _compter(db, Incoherence) == 0
    (evenement,) = evenements_audit(db, action=audit.ACTION_ETUDE_SUPPRESSION)
    assert evenement.cible_id == str(etude_id)
    assert evenement.acteur_id == "membre-gestionnaire"
    assert evenement.details["numero"] == "3732"
    assert client.get(f"{RACINE}/{etude_id}", headers=entetes_manage).status_code == 404


def test_un_phasage_depose_n_est_pas_un_document_a_confirmer(
    client, entetes_manage, db: Session, make_etude
) -> None:
    """Le phasage n'est pas un document d'étude (§15.11) : son analyse part avec l'étude, sans
    confirmation, et son PDF reste sur le Drive, que rien ne touche."""
    etude = make_etude(numero="3732")
    db.add(
        AnalysePhasage(
            etude_id=etude.id,
            drive_file_id="drive-phasage",
            etat="appliquee",
            ecarts=[],
            contextes=[],
            nom_fichier="phasage.pdf",
            membre_id="M-1",
        )
    )
    db.commit()

    reponse = client.delete(f"{RACINE}/{etude.id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    assert _compter(db, AnalysePhasage) == 0


def test_documents_references_exigent_une_confirmation(
    client, entetes_manage, db: Session, make_document
) -> None:
    document = make_document()
    make_document()
    etude_id = document.etude_id

    refus = client.delete(f"{RACINE}/{etude_id}", headers=entetes_manage)

    assert refus.status_code == 422
    details = erreur(refus)["details"]
    assert details["errors"][0]["loc"] == ["query", "confirmation"]
    assert details["errors"][0]["type"] == TYPE_CONFIRMATION_REQUISE
    assert details["documents"] == 2
    assert _compter(db, Document) == 2
    assert evenements_audit(db, action=audit.ACTION_ETUDE_SUPPRESSION) == []

    confirmee = client.delete(
        f"{RACINE}/{etude_id}", headers=entetes_manage, params={"confirmation": "true"}
    )

    assert confirmee.status_code == 204, confirmee.text
    assert _compter(db, Document) == 0
    assert _compter(db, Etude) == 0


def test_convention_cadre_avec_bons_de_commande_refusee_meme_confirmee(
    client, entetes_manage, db: Session, make_etude
) -> None:
    cc = make_etude(numero="4117", type_contrat="CC")
    make_etude(numero="41171", type_contrat="BC", convention_cadre=cc)

    reponse = client.delete(
        f"{RACINE}/{cc.id}", headers=entetes_manage, params={"confirmation": "true"}
    )

    assert reponse.status_code == 409
    details = erreur(reponse)["details"]
    assert details["bons_de_commande"] == ["41171"]
    assert _compter(db, Etude) == 2


def test_bon_de_commande_supprime_sans_toucher_sa_convention_cadre(
    client, entetes_manage, db: Session, make_etude
) -> None:
    cc = make_etude(numero="4117", type_contrat="CC")
    bc = make_etude(numero="41171", type_contrat="BC", convention_cadre=cc)

    assert client.delete(f"{RACINE}/{bc.id}", headers=entetes_manage).status_code == 204
    assert client.delete(f"{RACINE}/{cc.id}", headers=entetes_manage).status_code == 204


def test_suppression_reservee_a_manage(client, entetes_write, db: Session, make_etude) -> None:
    etude = make_etude()

    assert client.delete(f"{RACINE}/{etude.id}", headers=entetes_write).status_code == 403
    assert _compter(db, Etude) == 1


def test_etude_inconnue_404(client, entetes_manage) -> None:
    assert client.delete(f"{RACINE}/999", headers=entetes_manage).status_code == 404


def test_lien_hubspot_vers_la_fiche_transaction(client, entetes_manage, make_etude) -> None:
    etude = make_etude(hubspot_deal_id="123456")

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()

    assert corps["lien_hubspot"] == (
        f"https://app.hubspot.com/contacts/{PORTAIL_HUBSPOT}/record/0-3/123456"
    )


# --- Dossier Drive -------------------------------------------------------------------------


def _details_audit(db: Session) -> dict:
    (evenement,) = evenements_audit(db, action=audit.ACTION_ETUDE_SUPPRESSION)
    return evenement.details


def test_sans_demande_le_drive_n_est_pas_appele(
    client, entetes_manage, db: Session, make_etude, drive_simule: FauxServiceDrive
) -> None:
    etude = make_etude(numero="3732")
    _dossier_etude(drive_simule, "3732 - CE")

    assert client.delete(f"{RACINE}/{etude.id}", headers=entetes_manage).status_code == 204

    assert drive_simule.appels == []
    assert _details_audit(db)["dossier_drive"] is None


def test_dossier_drive_mis_a_la_corbeille_sur_demande(
    client, entetes_manage, db: Session, make_etude, drive_simule: FauxServiceDrive
) -> None:
    etude = make_etude(numero="3732")
    dossier = _dossier_etude(drive_simule, "3732 - CE")
    convention = drive_simule.ajouter_fichier("Convention.pdf", parents=(dossier,))
    intervenant = drive_simule.dossier(drive_simule.dossier(dossier, "Intervenants"), "Ada L")
    autre = drive_simule.ajouter_fichier(
        "Autre.pdf", parents=(_dossier_etude(drive_simule, "3733 - CE"),)
    )

    reponse = client.delete(
        f"{RACINE}/{etude.id}", headers=entetes_manage, params={"corbeille_drive": "true"}
    )

    assert reponse.status_code == 204, reponse.text
    # Le dossier emporte son contenu, sous-dossiers d'intervenants compris — et rien d'autre.
    assert {dossier, intervenant} <= drive_simule.dossiers_corbeille.keys()
    assert drive_simule._fichier(convention)["trashed"] is True
    assert drive_simule._fichier(autre)["trashed"] is False
    assert _details_audit(db)["dossier_drive"] == "corbeille"
    assert _compter(db, Etude) == 0


def test_etude_sans_dossier_drive_supprimee_quand_meme(
    client, entetes_manage, db: Session, make_etude, drive_simule: FauxServiceDrive
) -> None:
    etude = make_etude(numero="3732")

    reponse = client.delete(
        f"{RACINE}/{etude.id}", headers=entetes_manage, params={"corbeille_drive": "true"}
    )

    assert reponse.status_code == 204, reponse.text
    assert drive_simule.dossiers_corbeille == {}
    # Ni `Etudes` ni le dossier de l'étude ne sont créés pour être aussitôt jetés.
    assert drive_simule.parametres("create") == []
    assert _details_audit(db)["dossier_drive"] == "absent"


def test_drive_indisponible_rien_n_est_supprime(
    client, entetes_manage, db: Session, make_etude, drive_simule: FauxServiceDrive
) -> None:
    etude = make_etude(numero="3732")
    drive_simule.erreur = erreur_http(500)

    reponse = client.delete(
        f"{RACINE}/{etude.id}", headers=entetes_manage, params={"corbeille_drive": "true"}
    )

    assert reponse.status_code == 502
    assert _compter(db, Etude) == 1
    assert evenements_audit(db, action=audit.ACTION_ETUDE_SUPPRESSION) == []


def test_un_refus_tombe_avant_toute_corbeille(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    document = make_document()

    reponse = client.delete(
        f"{RACINE}/{document.etude_id}",
        headers=entetes_manage,
        params={"corbeille_drive": "true"},
    )

    assert reponse.status_code == 422
    assert drive_simule.appels == []


async def test_un_dossier_mis_a_la_corbeille_quitte_le_cache(
    client_drive: DriveClient, drive_simule: FauxServiceDrive
) -> None:
    """Une étude recréée sous le même identifiant ne déposera pas dans le dossier jeté."""
    ancien = await client_drive.dossier_etude("3732", "CE")

    assert await client_drive.corbeille_dossier_etude("3732", "CE") == ancien
    assert await client_drive.dossier_etude("3732", "CE") != ancien
    assert await client_drive.corbeille_dossier_etude("0421", "CE") is None


async def test_le_cache_perime_ne_designe_pas_le_dossier_a_jeter(
    client_drive: DriveClient, drive_simule: FauxServiceDrive
) -> None:
    """Un dossier renommé par un autre worker reste en cache sous son ancien nom : la corbeille
    relit le Drive, et ne jette pas le dossier d'une autre étude."""
    dossier = await client_drive.dossier_etude("3732", "CE")
    etudes = drive_simule.dossier(RACINE_CLIENT, SOUS_DOSSIER_ETUDES)
    del drive_simule.dossiers[(etudes, "3732 - CE")]
    drive_simule.dossiers[(etudes, "3733 - CE")] = dossier

    assert await client_drive.corbeille_dossier_etude("3732", "CE") is None
    assert dossier not in drive_simule.dossiers_corbeille


def test_un_bon_de_commande_cree_pendant_la_corbeille_est_refuse(
    client, entetes_manage, db: Session, make_etude, monkeypatch
) -> None:
    """Les refus sont rejoués avant d'écrire : un BC apparu pendant l'appel Drive donne un 409,
    pas l'erreur de contrainte de la base."""
    cc = make_etude(numero="4117", type_contrat="CC")
    cc_id = cc.id

    async def _corbeille(self, numero: str, type_contrat: str) -> str:
        make_etude(numero="41171", type_contrat="BC", convention_cadre=cc)
        return "dossier-4117"

    monkeypatch.setattr(DriveClient, "corbeille_dossier_etude", _corbeille)

    reponse = client.delete(
        f"{RACINE}/{cc_id}", headers=entetes_manage, params={"corbeille_drive": "true"}
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["bons_de_commande"] == ["41171"]
    assert _compter(db, Etude) == 2
