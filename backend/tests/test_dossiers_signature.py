"""Dossiers de signature électronique — table `dossiers_signature` (`DATABASE.md` §4.20, Lot 3).

Ce que la base tient : un dossier ouvert par document, des statuts qui sont ceux du fournisseur,
une date de fin pour un dossier clos et lui seul, un jeton de rappel jamais en clair. Ce que
l'application tient : un document en cours de signature ne change pas de statut à la main
(`409 signature_en_cours`). Et un dossier part avec son document, donc avec son étude.
"""

from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.integrations.signature.base import StatutSignature
from app.models import DossierSignature
from app.models.dossier_signature import STATUTS_DOSSIER_SIGNATURE
from app.services import audit
from tests.aides import INSTANT_SIGNATURE as _INSTANT
from tests.aides import dossier_signature as dossier
from tests.aides import erreur, evenements_audit


def _ajouter(db: Session, *dossiers: DossierSignature) -> None:
    db.add_all(dossiers)
    db.commit()


def _refuse(db: Session, *dossiers: DossierSignature) -> None:
    db.add_all(dossiers)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


# --- La table ------------------------------------------------------------------------------


def test_les_statuts_sont_ceux_du_fournisseur() -> None:
    assert tuple(statut.value for statut in StatutSignature) == STATUTS_DOSSIER_SIGNATURE
    assert set(STATUTS_DOSSIER_SIGNATURE) == {
        "brouillon",
        "envoye",
        "signe",
        "refuse",
        "expire",
        "annule",
    }


def test_un_seul_dossier_ouvert_par_document_les_clos_s_accumulent(
    db: Session, make_document
) -> None:
    document = make_document(statut="envoye")
    autre = make_document(statut="envoye")
    _ajouter(
        db,
        dossier(document, statut="refuse", motif_fin="Refusé par le signataire."),
        dossier(document, statut="annule"),
        dossier(document),
        dossier(autre),
    )

    _refuse(db, dossier(document))

    ouverts = db.scalar(
        select(func.count())
        .select_from(DossierSignature)
        .where(DossierSignature.document_id == document.id, DossierSignature.statut == "envoye")
    )
    assert ouverts == 1


def test_un_statut_hors_du_fournisseur_est_refuse(db: Session, make_document) -> None:
    _refuse(db, dossier(make_document(), statut="en_attente"))


def test_un_dossier_clos_a_une_date_de_fin_et_lui_seul(db: Session, make_document) -> None:
    document = make_document()
    _refuse(db, dossier(document, statut="signe", termine_le=None))
    _refuse(db, dossier(document, statut="envoye", termine_le=_INSTANT))
    _ajouter(db, dossier(document, statut="expire"))


def test_le_jeton_de_rappel_et_l_identifiant_du_fournisseur_sont_uniques(
    db: Session, make_document
) -> None:
    document = make_document()
    _ajouter(db, dossier(document, statut="annule", jeton_retour_empreinte="h"))
    _refuse(db, dossier(document, statut="signe", jeton_retour_empreinte="h"))

    _ajouter(db, dossier(document, statut="annule", dossier_externe_id="LC-1"))
    _refuse(db, dossier(document, statut="signe", dossier_externe_id="LC-1"))
    _refuse(db, dossier(document, statut="signe", dossier_externe_id=""))


def test_met18_aucune_colonne_de_contact() -> None:
    """Le suivi porte ordre, rôle, statut et date : ni nom, ni e-mail, ni téléphone."""
    colonnes = set(DossierSignature.__table__.columns.keys())
    assert not {c for c in colonnes if any(m in c for m in ("email", "telephone", "nom"))}


def test_le_dossier_part_avec_son_document_et_son_etude(
    client, entetes_manage, db: Session, make_document
) -> None:
    """`ON DELETE CASCADE` : la suppression d'une étude retire ses documents d'un seul `DELETE`,
    et leurs dossiers **clos** avec eux."""
    document = make_document(statut="envoye")
    _ajouter(db, dossier(document, statut="annule"), dossier(document, statut="refuse"))

    reponse = client.delete(
        f"/api/v1/etudes/{document.etude_id}",
        headers=entetes_manage,
        params={"confirmation": "true"},
    )

    assert reponse.status_code == 204, reponse.text
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(DossierSignature)) == 0


def test_une_etude_en_signature_ne_se_supprime_pas(
    client, entetes_manage, db: Session, make_document
) -> None:
    """Un envoi ouvert vit chez le prestataire : l'étude ne part pas avec lui (SIG-10)."""
    document = make_document(statut="envoye")
    _ajouter(db, dossier(document))

    reponse = client.delete(
        f"/api/v1/etudes/{document.etude_id}",
        headers=entetes_manage,
        params={"confirmation": "true"},
    )

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "signature_en_cours"
    assert corps["details"]["document_id"] == document.id
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(DossierSignature)) == 1
    assert evenements_audit(db, action=audit.ACTION_ETUDE_SUPPRESSION) == []


# --- La voie manuelle, fermée pendant la signature -----------------------------------------


@pytest.mark.parametrize("vers", ["signe", "brouillon"])
def test_un_document_en_signature_ne_change_pas_de_statut_a_la_main(
    client, entetes_manage, db: Session, make_document, vers: str
) -> None:
    document = make_document(statut="envoye")
    _ajouter(db, dossier(document))

    reponse = client.patch(
        f"/api/v1/documents/{document.id}/statut", json={"statut": vers}, headers=entetes_manage
    )

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "signature_en_cours"
    assert corps["details"]["document_id"] == document.id
    db.refresh(document)
    assert document.statut == "envoye"
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_STATUT) == []


def test_un_dossier_clos_rend_la_voie_manuelle(
    client, entetes_manage, db: Session, make_document
) -> None:
    """Un dossier refusé ou annulé ne bloque plus rien ; un dossier d'un autre document non plus."""
    document = make_document(statut="envoye")
    _ajouter(db, dossier(document, statut="annule"), dossier(make_document(statut="envoye")))

    reponse = client.patch(
        f"/api/v1/documents/{document.id}/statut", json={"statut": "signe"}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
