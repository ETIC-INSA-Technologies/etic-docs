"""Avenants rattachés au document qu'ils complètent — cahier §5.3, décision §15.14.

Configuration des liens entre types (`PUT /types-document/{id}/parents`), import d'un avenant
rattaché, suppression d'une étude qui en porte. La génération d'un avenant est éprouvée avec
les autres générations, dans `tests/test_generation.py`.
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Document, Etude
from app.services import audit
from tests.aides import erreur, evenements_audit, requetes_sql

TYPES = "/api/v1/types-document"
DOCUMENTS = "/api/v1/documents"


def _parents(client, entetes, type_document, *parents):
    return client.put(
        f"{TYPES}/{type_document.id}/parents",
        headers=entetes,
        json={"type_parent_ids": [parent.id for parent in parents]},
    )


@pytest.fixture
def types(make_type_document):
    """CE et RM, et leurs avenants AV et ARM — encore sans lien."""
    return {
        "CE": make_type_document(code="CE", libelle="Convention d'étude"),
        "AV": make_type_document(code="AV", libelle="Avenant"),
        "RM": make_type_document(
            code="RM",
            libelle="Récapitulatif",
            famille="intervenant",
            role_destinataire="intervenant",
        ),
        "ARM": make_type_document(
            code="ARM",
            libelle="Avenant au RM",
            famille="intervenant",
            role_destinataire="intervenant",
        ),
    }


# --- Configuration des liens ------------------------------------------------------------


def test_un_lien_fait_d_un_type_un_avenant_et_se_journalise(
    client, entetes_manage, types, db: Session
):
    reponse = _parents(client, entetes_manage, types["AV"], types["CE"])

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["types_parents_ids"] == [types["CE"].id]
    liste = client.get(TYPES, headers=entetes_manage).json()
    assert {t["code"]: t["types_parents_ids"] for t in liste}["AV"] == [types["CE"].id]
    details = evenements_audit(db, action=audit.ACTION_TYPE_MODIFICATION)[-1].details
    assert details["operation"] == "avenants"
    assert details["types_parents"] == ["CE"]


@pytest.mark.parametrize(
    ("avenant", "parent", "raison"),
    [
        ("AV", "AV", "lien_vers_soi_meme"),
        ("AV", "RM", "lien_familles_incompatibles"),
        ("ARM", "CE", "lien_familles_incompatibles"),
    ],
)
def test_un_lien_incoherent_est_refuse(client, entetes_manage, types, avenant, parent, raison):
    reponse = _parents(client, entetes_manage, types[avenant], types[parent])

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == raison


@pytest.mark.parametrize(("modifie", "famille"), [("ARM", "contractuel"), ("RM", "contractuel")])
def test_un_type_lie_n_entre_ni_ne_sort_de_la_famille_intervenant(
    client, entetes_manage, types, db: Session, modifie, famille
):
    """Sans document, la famille d'un type change librement — sauf s'il est lié : un ARM passé
    `contractuel` ne reprendrait plus l'intervenant de son RM, un RM passé `contractuel`
    laisserait son ARM sans intervenant à reprendre."""
    _parents(client, entetes_manage, types["ARM"], types["RM"])

    reponse = client.patch(
        f"{TYPES}/{types[modifie].id}", headers=entetes_manage, json={"famille": famille}
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "famille_type_lie"
    assert db.get(type(types[modifie]), types[modifie].id).famille == "intervenant"


def test_un_type_lie_change_de_famille_hors_intervenant(client, entetes_manage, types):
    """AV passé `commercial` reste hors de la famille `intervenant` : le lien tient toujours."""
    _parents(client, entetes_manage, types["AV"], types["CE"])

    reponse = client.patch(
        f"{TYPES}/{types['AV'].id}", headers=entetes_manage, json={"famille": "commercial"}
    )

    assert reponse.status_code == 200, reponse.text


def test_un_avenant_ne_complete_pas_un_avenant_ni_n_en_recoit(
    client, entetes_manage, types, make_type_document
):
    _parents(client, entetes_manage, types["AV"], types["CE"])
    nda = make_type_document(code="NDA", libelle="Accord de confidentialité")

    vers_avenant = _parents(client, entetes_manage, types["CE"], types["AV"])
    parent_devient_avenant = _parents(client, entetes_manage, types["CE"], nda)

    assert erreur(vers_avenant)["details"]["errors"][0]["type"] == "lien_parent_avenant"
    assert parent_devient_avenant.status_code == 409
    assert erreur(parent_devient_avenant)["details"]["raison"] == "lien_type_deja_parent"


def test_un_lien_employe_par_un_document_ne_se_retire_pas(
    client, entetes_manage, types, make_document, make_etude, db: Session
):
    _parents(client, entetes_manage, types["AV"], types["CE"])
    etude = make_etude()
    ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
    avenant = make_document(etude=etude, type_document=types["AV"])
    avenant.document_parent_id = ce.id
    db.commit()

    reponse = _parents(client, entetes_manage, types["AV"])

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "lien_utilise"


def test_la_suppression_d_un_type_emporte_ses_liens(client, entetes_manage, types, db: Session):
    _parents(client, entetes_manage, types["AV"], types["CE"])

    db.delete(types["CE"])
    db.commit()
    db.expire_all()

    assert db.get(type(types["AV"]), types["AV"].id).types_parents == []


# --- Import d'un avenant (ADM-02) -------------------------------------------------------


@pytest.fixture
def etude_import(sources_externes, make_etude) -> Etude:
    sources_externes()
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


def _importer(client, entetes, etude, type_document, **champs):
    return client.post(
        DOCUMENTS,
        headers=entetes,
        files={"fichier": ("avenant.pdf", b"%PDF-1.7 avenant", "application/pdf")},
        data={
            "etude_id": etude.id,
            "type_document_id": type_document.id,
            "statut": "signe",
            **champs,
        },
    )


def test_un_avenant_importe_se_rattache_a_un_document_signe_de_l_etude(
    client, entetes_manage, types, etude_import, make_document, drive_simule, db: Session
):
    _parents(client, entetes_manage, types["AV"], types["CE"])
    ce = make_document(etude=etude_import, type_document=types["CE"], statut="signe")

    sans_parent = _importer(client, entetes_manage, etude_import, types["AV"])
    reponse = _importer(client, entetes_manage, etude_import, types["AV"], document_parent_id=ce.id)

    assert erreur(sans_parent)["details"]["errors"][0]["type"] == "document_parent_obligatoire"
    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["document_parent_id"] == ce.id
    details = evenements_audit(db, action=audit.ACTION_DOCUMENT_IMPORT)[-1].details
    assert details["document_parent_id"] == ce.id


def test_un_avenant_importe_sur_un_document_non_signe_est_refuse_sans_rien_deposer(
    client, entetes_manage, types, etude_import, make_document, drive_simule, db: Session
):
    _parents(client, entetes_manage, types["AV"], types["CE"])
    ce = make_document(etude=etude_import, type_document=types["CE"], statut="envoye")
    avant = len(drive_simule.fichiers)

    reponse = _importer(client, entetes_manage, etude_import, types["AV"], document_parent_id=ce.id)

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "document_parent_non_signe"
    assert len(drive_simule.fichiers) == avant
    assert db.query(Document).count() == 1


def test_un_document_d_une_autre_etude_n_est_pas_un_parent(
    client, entetes_manage, types, etude_import, make_etude, make_document, drive_simule
):
    _parents(client, entetes_manage, types["AV"], types["CE"])
    ailleurs = make_document(etude=make_etude(), type_document=types["CE"], statut="signe")

    reponse = _importer(
        client, entetes_manage, etude_import, types["AV"], document_parent_id=ailleurs.id
    )

    assert reponse.status_code == 404


# --- Documents servis prêts à afficher --------------------------------------------------


def test_l_explorateur_sert_rang_et_types_d_avenant_en_requetes_constantes(
    client, entetes_manage, types, make_etude, make_document, make_type_document, db: Session
):
    """`avenants.champs_sortie` : rang de chaque avenant, types acceptés à l'import (sans
    exigence de template) et générables — pour toute la page en un nombre fixe de requêtes."""
    _parents(client, entetes_manage, types["AV"], types["CE"])
    archive = make_type_document(code="AVX", libelle="Ancien avenant")
    _parents(client, entetes_manage, archive, types["CE"])
    archive.archive = True
    types["AV"].template_drive_file_id = "template-av"
    db.commit()
    lignes = {}
    for numero in ("0421", "0422"):
        etude = make_etude(numero=numero)
        ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
        lignes[numero] = [ce]
        for _ in range(2 if numero == "0421" else 1):
            avenant = make_document(etude=etude, type_document=types["AV"])
            avenant.document_parent_id = ce.id
            db.commit()
            lignes[numero].append(avenant)

    with requetes_sql() as requetes:
        reponse = client.get(DOCUMENTS, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    par_id = {item["id"]: item for item in reponse.json()["items"]}
    ce, av1, av2 = lignes["0421"]
    assert [par_id[document.id]["rang_avenant"] for document in (ce, av1, av2)] == [None, 1, 2]
    assert par_id[lignes["0422"][1].id]["rang_avenant"] == 1
    # AVX est archivé : ni accepté, ni générable ; AV accepté, et générable avec son template.
    assert [t["code"] for t in par_id[ce.id]["types_avenant_acceptes"]] == ["AV"]
    assert [t["code"] for t in par_id[ce.id]["types_avenant_possibles"]] == ["AV"]
    assert par_id[av1.id]["types_avenant_acceptes"] == []
    # Comptage, page, types d'avenant, documents d'origine, leurs avenants : jamais par ligne.
    assert len(requetes) == 5


def test_un_type_d_avenant_sans_template_s_importe_mais_ne_se_genere_pas(
    client, entetes_manage, types, make_document, db: Session
):
    _parents(client, entetes_manage, types["AV"], types["CE"])
    ce = make_document(type_document=types["CE"], statut="signe")

    item = client.get(DOCUMENTS, headers=entetes_manage).json()["items"][0]

    assert item["id"] == ce.id
    assert [t["code"] for t in item["types_avenant_acceptes"]] == ["AV"]
    assert item["types_avenant_possibles"] == []


# --- Suppression d'une étude ------------------------------------------------------------


def test_la_suppression_d_une_etude_emporte_ses_avenants(
    client, entetes_manage, types, make_etude, make_document, db: Session
):
    """`document_parent_id` est `NO ACTION` : un seul `DELETE` emporte le parent et ses avenants,
    alors même que le parent, créé le premier, est supprimé avant eux."""
    etude = make_etude()
    ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
    avenant = make_document(etude=etude, type_document=types["AV"])
    avenant.document_parent_id = ce.id
    db.commit()

    reponse = client.delete(
        f"/api/v1/etudes/{etude.id}", params={"confirmation": "true"}, headers=entetes_manage
    )

    assert reponse.status_code == 204, reponse.text
    assert db.query(Document).count() == 0


def test_un_parent_ne_se_supprime_pas_sans_ses_avenants(
    types, make_etude, make_document, db: Session
):
    """`NO ACTION` ne relâche que l'ordre : un parent supprimé seul reste refusé par la base."""
    etude = make_etude()
    ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
    avenant = make_document(etude=etude, type_document=types["AV"])
    avenant.document_parent_id = ce.id
    db.commit()

    with pytest.raises(IntegrityError):
        db.execute(delete(Document).where(Document.id == ce.id))
    db.rollback()

    assert db.query(Document).count() == 2
