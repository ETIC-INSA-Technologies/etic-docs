"""Renommage d'un document depuis l'admin : le fichier Drive d'abord, puis la référence.

Propriétés : le fichier et son PDF exporté sont renommés sur le Drive, le nom en base suit et
le renommage est journalisé ; l'extension d'un fichier importé est gardée ; un nom vide est
refusé sur le champ ; un fichier disparu du Drive ou une panne Drive n'écrivent rien ; chaque
document porte son nom standard, celui d'un avenant compris.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.constants import ORIGINE_DOCUMENT_GENERE
from app.integrations.drive import MIME_PDF
from app.models import Document
from app.services import audit
from app.services.generation import RAISON_DOCUMENT_ABSENT_DU_DRIVE
from tests import VARIABLES
from tests.aides import erreur, evenements_audit
from tests.faux_drive import FauxServiceDrive, erreur_http

RACINE = "/api/v1/documents"
RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]


def _renommer(client, entetes, document_id: int, nom: str):
    return client.patch(f"{RACINE}/{document_id}/nom", headers=entetes, json={"nom": nom})


def test_fichier_importe_renomme_sur_le_drive_avec_son_extension(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier(
        "av1 rm1 final.pdf", parents=(RACINE_DRIVE,), mime_type=MIME_PDF
    )
    document = make_document(drive_file_id=fichier, nom_fichier="av1 rm1 final.pdf")

    reponse = _renommer(client, entetes_manage, document.id, " 3732 - RM1 AV1 - Avenant ")

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["nom_fichier"] == "3732 - RM1 AV1 - Avenant.pdf"
    assert drive_simule._fichier(fichier)["name"] == "3732 - RM1 AV1 - Avenant.pdf"
    db.expire_all()
    assert db.get(Document, document.id).nom_fichier == "3732 - RM1 AV1 - Avenant.pdf"
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_RENOMMAGE)
    assert evenement.details["nom_avant"] == "av1 rm1 final.pdf"
    assert evenement.details["nom_apres"] == "3732 - RM1 AV1 - Avenant.pdf"


def test_extension_saisie_non_doublee(
    client, entetes_manage, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier("a.PDF", parents=(RACINE_DRIVE,), mime_type=MIME_PDF)
    document = make_document(drive_file_id=fichier, nom_fichier="a.PDF")

    reponse = _renommer(client, entetes_manage, document.id, "b.pdf")

    assert reponse.json()["nom_fichier"] == "b.PDF"


def test_document_genere_renomme_avec_son_pdf(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier("ancien", parents=(RACINE_DRIVE,))
    pdf = drive_simule.ajouter_fichier("ancien.pdf", parents=(RACINE_DRIVE,), mime_type=MIME_PDF)
    document = make_document(drive_file_id=fichier, nom_fichier="ancien")
    document.origine = ORIGINE_DOCUMENT_GENERE
    document.pdf_drive_file_id = pdf
    db.commit()

    reponse = _renommer(client, entetes_manage, document.id, "nouveau")

    assert reponse.status_code == 200, reponse.text
    assert drive_simule._fichier(fichier)["name"] == "nouveau"
    assert drive_simule._fichier(pdf)["name"] == "nouveau.pdf"
    (evenement,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_RENOMMAGE)
    assert evenement.details["pdf_renomme"] is True


def test_nom_vide_refuse_sans_toucher_au_drive(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier("a.pdf", parents=(RACINE_DRIVE,), mime_type=MIME_PDF)
    document = make_document(drive_file_id=fichier, nom_fichier="a.pdf")

    reponse = _renommer(client, entetes_manage, document.id, "  .pdf ")

    assert reponse.status_code == 422
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "nom"]
    assert drive_simule.parametres("update") == []


def test_nom_inchange_ne_fait_rien(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier("a.pdf", parents=(RACINE_DRIVE,), mime_type=MIME_PDF)
    document = make_document(drive_file_id=fichier, nom_fichier="a.pdf")

    reponse = _renommer(client, entetes_manage, document.id, "a")

    assert reponse.status_code == 200, reponse.text
    assert drive_simule.parametres("update") == []
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_RENOMMAGE) == []


def test_nom_du_document_reporte_sur_le_fichier_renomme_a_la_main(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier(
        "renommé sur le Drive.pdf", parents=(RACINE_DRIVE,), mime_type=MIME_PDF
    )
    document = make_document(drive_file_id=fichier, nom_fichier="a.pdf")

    reponse = _renommer(client, entetes_manage, document.id, "a.pdf")

    assert reponse.status_code == 200, reponse.text
    assert drive_simule._fichier(fichier)["name"] == "a.pdf"


def test_fichier_a_la_corbeille_refuse_sans_le_renommer(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier(
        "a.pdf", parents=(RACINE_DRIVE,), mime_type=MIME_PDF, corbeille=True
    )
    document = make_document(drive_file_id=fichier, nom_fichier="a.pdf")

    reponse = _renommer(client, entetes_manage, document.id, "b")

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == RAISON_DOCUMENT_ABSENT_DU_DRIVE
    assert drive_simule._fichier(fichier)["name"] == "a.pdf"


def test_document_genere_perd_l_extension_saisie(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier("ancien", parents=(RACINE_DRIVE,))
    document = make_document(drive_file_id=fichier, nom_fichier="ancien")
    document.origine = ORIGINE_DOCUMENT_GENERE
    db.commit()

    reponse = _renommer(client, entetes_manage, document.id, "convention.pdf")

    assert reponse.json()["nom_fichier"] == "convention"


def test_nom_trop_long_coupe_sans_espace_avant_l_extension(
    client, entetes_manage, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier("a.pdf", parents=(RACINE_DRIVE,), mime_type=MIME_PDF)
    document = make_document(drive_file_id=fichier, nom_fichier="a.pdf")

    reponse = _renommer(client, entetes_manage, document.id, "x" * 250 + " " + "y" * 4)

    assert reponse.json()["nom_fichier"] == "x" * 250 + ".pdf"


def test_fichier_absent_du_drive_refuse(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    document = make_document(drive_file_id="disparu", nom_fichier="a.pdf")

    reponse = _renommer(client, entetes_manage, document.id, "b")

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == RAISON_DOCUMENT_ABSENT_DU_DRIVE
    db.expire_all()
    assert db.get(Document, document.id).nom_fichier == "a.pdf"


def test_drive_indisponible_rien_n_est_ecrit(
    client, entetes_manage, db: Session, make_document, drive_simule: FauxServiceDrive
) -> None:
    fichier = drive_simule.ajouter_fichier("a.pdf", parents=(RACINE_DRIVE,), mime_type=MIME_PDF)
    document = make_document(drive_file_id=fichier, nom_fichier="a.pdf")
    drive_simule.erreur = erreur_http(500)

    reponse = _renommer(client, entetes_manage, document.id, "b")

    assert reponse.status_code == 502
    db.expire_all()
    assert db.get(Document, document.id).nom_fichier == "a.pdf"
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_RENOMMAGE) == []


def test_reserve_a_la_gestion(client, entetes_write, make_document) -> None:
    document = make_document()

    assert _renommer(client, entetes_write, document.id, "b").status_code == 403


def test_nom_standard_d_un_avenant_de_rm(
    client, entetes_manage, db: Session, make_etude, make_document, type_reference
) -> None:
    """Le cas d'un avenant de RM importé sous un nom quelconque : `<étude> - RM1 AV1 - …`."""
    etude = make_etude(numero="3732")
    rm, rmav = type_reference("RM"), type_reference("RMAV")
    origine = make_document(etude=etude, type_document=rm, statut="signe", hubspot_contact_id="C1")
    origine.numero_intervenant = 1
    avenant = make_document(
        etude=etude, type_document=rmav, nom_fichier="av1 rm1.pdf", hubspot_contact_id="C1"
    )
    avenant.document_parent_id = origine.id
    db.commit()

    reponse = client.get(RACINE, headers=entetes_manage, params={"etude": etude.id})

    assert reponse.status_code == 200, reponse.text
    noms = {ligne["id"]: ligne["nom_standard"] for ligne in reponse.json()["items"]}
    assert noms[avenant.id] == f"3732 - RM1 AV1 - {rmav.libelle}.pdf"
    assert noms[origine.id] == f"3732 - RM1 - {rm.libelle}.pdf"
