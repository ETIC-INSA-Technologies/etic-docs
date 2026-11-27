"""Avenants rattachés au document qu'ils complètent — cahier §5.3, décisions §15.14 et §15.15.

Configuration de la place d'un type parmi les avenants (`PUT /types-document/{id}/avenants`),
depuis l'avenant comme depuis le type qu'il complète ; import d'un avenant rattaché, suppression
d'une étude qui en porte. La génération d'un avenant est éprouvée avec les autres générations,
dans `tests/test_generation.py`.
"""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Document, Etude, TypeDocument
from app.services import audit
from tests.aides import erreur, evenements_audit, requetes_sql

TYPES = "/api/v1/types-document"
DOCUMENTS = "/api/v1/documents"


def _avenants(
    client,
    entetes,
    type_document,
    *,
    accepte: bool = False,
    parents: Sequence[TypeDocument] = (),
    avenants: Sequence[TypeDocument] = (),
):
    return client.put(
        f"{TYPES}/{type_document.id}/avenants",
        headers=entetes,
        json={
            "accepte_avenants": accepte,
            "types_parents_ids": [parent.id for parent in parents],
            "types_avenant_ids": [avenant.id for avenant in avenants],
        },
    )


def _parents(client, entetes, type_document, *parents):
    """Le geste depuis l'avenant : les types qu'il complète."""
    return _avenants(client, entetes, type_document, parents=parents)


@pytest.fixture
def types(type_reference):
    """CE et RM, qui reçoivent des avenants, et leurs avenants CEAV et RMAV — encore sans lien.

    Types de référence privés de leurs liens de départ (CEAV et CERU → CE, RMAV et RMRU → RM) : ces
    tests posent eux-mêmes les liens dont ils parlent. Ceux du seed sont éprouvés par
    `tests/test_seed.py`."""
    return {
        "CE": type_reference("CE", types_avenant=[]),
        "CEAV": type_reference("CEAV"),
        "RM": type_reference("RM", types_avenant=[]),
        "RMAV": type_reference("RMAV"),
    }


# --- Configuration des liens ------------------------------------------------------------


def test_un_lien_fait_d_un_type_un_avenant_et_se_journalise(
    client, entetes_manage, types, db: Session
):
    reponse = _parents(client, entetes_manage, types["CEAV"], types["CE"])

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["types_parents_ids"] == [types["CE"].id]
    assert reponse.json()["accepte_avenants"] is False
    liste = {t["code"]: t for t in client.get(TYPES, headers=entetes_manage).json()}
    assert liste["CEAV"]["types_parents_ids"] == [types["CE"].id]
    # L'autre côté du même lien : la convention sait quels avenants la complètent.
    assert liste["CE"]["types_avenant_ids"] == [types["CEAV"].id]
    details = evenements_audit(db, action=audit.ACTION_TYPE_MODIFICATION)[-1].details
    assert details["operation"] == "avenants"
    assert details["types_parents"] == ["CE"]
    assert details["avant"] == {"accepte_avenants": False, "types_parents": [], "types_avenant": []}


def test_un_type_regle_ses_avenants_depuis_le_document_qu_ils_completent(
    client, entetes_manage, types, make_type_document, db: Session
):
    """Le même lien se règle depuis la convention : elle reçoit des avenants, et dit lesquels.
    Un type qui n'en recevait pas devient d'un même geste un type d'origine."""
    cc = make_type_document(code="CX", libelle="Convention maison")

    reponse = _avenants(client, entetes_manage, cc, accepte=True, avenants=[types["CEAV"]])

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["accepte_avenants"] is True
    assert reponse.json()["types_avenant_ids"] == [types["CEAV"].id]
    db.expire_all()
    assert [parent.code for parent in db.get(TypeDocument, types["CEAV"].id).types_parents] == [
        "CX"
    ]
    details = evenements_audit(db, action=audit.ACTION_TYPE_MODIFICATION)[-1].details
    assert (details["accepte_avenants"], details["types_avenant"]) == (True, ["CEAV"])
    assert details["avant"]["accepte_avenants"] is False


def test_un_type_qui_ne_recoit_plus_d_avenant_perd_ses_liens(
    client, entetes_manage, types, db: Session
):
    """Sans document rattaché, retirer « reçoit des avenants » retire les liens qui y menaient."""
    _parents(client, entetes_manage, types["CEAV"], types["CE"])

    reponse = _avenants(client, entetes_manage, types["CE"])

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["accepte_avenants"] is False
    assert reponse.json()["types_avenant_ids"] == []
    db.expire_all()
    assert db.get(TypeDocument, types["CEAV"].id).types_parents == []


@pytest.mark.parametrize(
    ("modifie", "accepte", "parents", "avenants", "champ", "raison"),
    [
        pytest.param(
            "CEAV", False, ["CEAV"], [], "types_parents_ids", "lien_vers_soi_meme", id="soi"
        ),
        pytest.param(
            "CE", True, [], ["CE"], "types_avenant_ids", "lien_vers_soi_meme", id="soi_origine"
        ),
        pytest.param(
            "CEAV",
            False,
            ["RM"],
            [],
            "types_parents_ids",
            "lien_familles_incompatibles",
            id="AV_RM",
        ),
        pytest.param(
            "RMAV",
            False,
            ["CE"],
            [],
            "types_parents_ids",
            "lien_familles_incompatibles",
            id="RMAV_CE",
        ),
        pytest.param(
            "CE",
            True,
            [],
            ["RMAV"],
            "types_avenant_ids",
            "lien_familles_incompatibles",
            id="CE_RMAV",
        ),
        # Les deux listes à la fois : un type qui reçoit des avenants n'est l'avenant de personne.
        pytest.param(
            "CEAV", True, ["CE"], [], "types_parents_ids", "lien_type_deja_parent", id="deux_roles"
        ),
        pytest.param(
            "CE",
            False,
            [],
            ["CEAV"],
            "types_avenant_ids",
            "avenants_non_acceptes",
            id="avenants_sans_accepter",
        ),
        # Le parent désigné ne reçoit pas d'avenant : il faut le dire d'abord sur lui.
        pytest.param(
            "CEAV",
            False,
            ["NDA"],
            [],
            "types_parents_ids",
            "lien_parent_avenant",
            id="parent_qui_n_accepte_pas",
        ),
        # L'avenant désigné reçoit lui-même des avenants : un avenant complète l'origine.
        pytest.param(
            "CE",
            True,
            [],
            ["CC"],
            "types_avenant_ids",
            "lien_parent_avenant",
            id="avenant_qui_accepte",
        ),
        # L'autre document (§15.59) n'entre dans aucun lien, ni d'un côté ni de l'autre.
        pytest.param(
            "AUTRE",
            True,
            [],
            [],
            "types_avenant_ids",
            "lien_hors_categorie",
            id="autre_qui_accepte",
        ),
        pytest.param(
            "AUTRE",
            False,
            ["CE"],
            [],
            "types_parents_ids",
            "lien_hors_categorie",
            id="autre_avenant",
        ),
        pytest.param(
            "CE",
            True,
            [],
            ["AUTRE"],
            "types_avenant_ids",
            "lien_hors_categorie",
            id="avenant_autre",
        ),
    ],
)
def test_une_configuration_incoherente_est_refusee_sans_rien_ecrire(
    client,
    entetes_manage,
    types,
    type_reference,
    db: Session,
    modifie: str,
    accepte: bool,
    parents: list[str],
    avenants: list[str],
    champ: str,
    raison: str,
):
    tous = {
        **types,
        "NDA": type_reference("NDA"),
        "CC": type_reference("CC"),
        "AUTRE": type_reference("AUTRE"),
    }

    reponse = _avenants(
        client,
        entetes_manage,
        tous[modifie],
        accepte=accepte,
        parents=[tous[code] for code in parents],
        avenants=[tous[code] for code in avenants],
    )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["errors"][0]["loc"] == ["body", champ]
    assert corps["details"]["errors"][0]["type"] == raison
    db.expire_all()
    relu = db.get(TypeDocument, tous[modifie].id)
    # Seule la CE recevait des avenants avant l'appel ; aucun lien n'existait.
    assert relu.accepte_avenants is (modifie == "CE")
    assert (relu.types_parents, relu.types_avenant) == ([], [])
    assert evenements_audit(db, action=audit.ACTION_TYPE_MODIFICATION) == []


def test_un_type_inconnu_dans_les_liens_est_refuse(client, entetes_manage, types):
    reponse = client.put(
        f"{TYPES}/{types['CEAV'].id}/avenants",
        headers=entetes_manage,
        json={"types_parents_ids": [999999]},
    )
    inconnu = client.put(f"{TYPES}/999999/avenants", headers=entetes_manage, json={})

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "type_inconnu"
    assert inconnu.status_code == 404


@pytest.mark.parametrize("modifie", ["avenant", "origine"])
def test_un_type_lie_n_entre_ni_ne_sort_de_la_famille_intervenant(
    client, entetes_manage, make_type_document, db: Session, modifie
):
    """Sans document, la famille d'un type libre change librement — sauf s'il est lié : un
    avenant intervenant passé `contractuel` ne reprendrait plus l'intervenant de son origine,
    une origine passée `contractuel` laisserait son avenant sans intervenant à reprendre. (La
    famille d'un type de référence, elle, ne change jamais.)"""
    lies = {
        "origine": make_type_document(code="MI", famille="intervenant", accepte_avenants=True),
        "avenant": make_type_document(code="AMI", famille="intervenant"),
    }
    _parents(client, entetes_manage, lies["avenant"], lies["origine"])

    reponse = client.patch(
        f"{TYPES}/{lies[modifie].id}", headers=entetes_manage, json={"famille": "contractuel"}
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "famille_type_lie"
    assert db.get(TypeDocument, lies[modifie].id).famille == "intervenant"


def test_un_type_lie_change_de_famille_hors_intervenant(
    client, entetes_manage, types, make_type_document
):
    """Un avenant libre passé `commercial` ne désigne toujours pas d'intervenant : le lien
    tient."""
    libre = make_type_document(code="AVX", libelle="Avenant libre")
    _parents(client, entetes_manage, libre, types["CE"])

    reponse = client.patch(
        f"{TYPES}/{libre.id}", headers=entetes_manage, json={"famille": "commercial"}
    )

    assert reponse.status_code == 200, reponse.text


def test_un_avenant_ne_complete_pas_un_avenant_ni_n_en_recoit(
    client, entetes_manage, types, type_reference
):
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    nda = type_reference("NDA")

    vers_avenant = _parents(client, entetes_manage, types["CE"], types["CEAV"])
    parent_devient_avenant = _avenants(
        client, entetes_manage, types["CE"], accepte=True, parents=[nda]
    )
    avenant_recoit = _avenants(client, entetes_manage, types["CE"], accepte=True, avenants=[nda])
    nda_recoit_av = _avenants(client, entetes_manage, nda, accepte=True, avenants=[types["CE"]])

    # AV ne reçoit pas d'avenant : la CE ne peut pas le compléter.
    assert erreur(vers_avenant)["details"]["errors"][0]["type"] == "lien_parent_avenant"
    assert erreur(parent_devient_avenant)["details"]["errors"][0]["type"] == (
        "lien_type_deja_parent"
    )
    # Le NDA n'est pas un avenant, mais rien ne l'empêche d'en devenir un : accepté.
    assert avenant_recoit.status_code == 200, avenant_recoit.text
    # La CE reçoit des avenants : elle ne peut pas en être un.
    assert erreur(nda_recoit_av)["details"]["errors"][0]["loc"] == ["body", "types_avenant_ids"]


@pytest.mark.parametrize(
    "geste",
    [
        pytest.param(lambda types: (types["CEAV"], {}), id="depuis_l_avenant"),
        pytest.param(lambda types: (types["CE"], {"accepte": True}), id="depuis_l_origine"),
        pytest.param(lambda types: (types["CE"], {}), id="origine_qui_n_accepte_plus"),
    ],
)
def test_un_lien_employe_par_un_document_ne_se_retire_pas(
    client, entetes_manage, types, make_document, make_etude, db: Session, geste
):
    """`lien_utilise` se lève quel que soit le côté d'où le lien est retiré : un avenant déjà
    rattaché perdrait sinon le type qui le rendait valide."""
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    etude = make_etude()
    ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
    avenant = make_document(etude=etude, type_document=types["CEAV"])
    avenant.document_parent_id = ce.id
    db.commit()
    modifie, options = geste(types)

    reponse = _avenants(client, entetes_manage, modifie, **options)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "lien_utilise"
    assert corps["details"]["liens"] == ["CEAV → CE"]
    db.expire_all()
    assert [parent.code for parent in db.get(TypeDocument, types["CEAV"].id).types_parents] == [
        "CE"
    ]
    assert db.get(TypeDocument, types["CE"].id).accepte_avenants is True


def test_la_suppression_d_un_type_emporte_ses_liens(client, entetes_manage, types, db: Session):
    _parents(client, entetes_manage, types["CEAV"], types["CE"])

    db.delete(types["CE"])
    db.commit()
    db.expire_all()

    assert db.get(type(types["CEAV"]), types["CEAV"].id).types_parents == []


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
            "signe_le": "2026-01-15",
            **champs,
        },
    )


def test_un_avenant_importe_se_rattache_a_un_document_signe_de_l_etude(
    client, entetes_manage, types, etude_import, make_document, drive_simule, db: Session
):
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    ce = make_document(etude=etude_import, type_document=types["CE"], statut="signe")

    sans_parent = _importer(client, entetes_manage, etude_import, types["CEAV"])
    reponse = _importer(
        client, entetes_manage, etude_import, types["CEAV"], document_parent_id=ce.id
    )

    assert erreur(sans_parent)["details"]["errors"][0]["type"] == "document_parent_obligatoire"
    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["document_parent_id"] == ce.id
    assert reponse.json()["nom_fichier"].startswith("0421 - CE AV1 - "), "§15.29"
    details = evenements_audit(db, action=audit.ACTION_DOCUMENT_IMPORT)[-1].details
    assert details["document_parent_id"] == ce.id


def test_un_avenant_importe_sur_un_document_non_signe_est_refuse_sans_rien_deposer(
    client, entetes_manage, types, etude_import, make_document, drive_simule, db: Session
):
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    ce = make_document(etude=etude_import, type_document=types["CE"], statut="envoye")
    avant = len(drive_simule.fichiers)

    reponse = _importer(
        client, entetes_manage, etude_import, types["CEAV"], document_parent_id=ce.id
    )

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "document_parent_non_signe"
    assert len(drive_simule.fichiers) == avant
    assert db.query(Document).count() == 1


def test_un_document_d_une_autre_etude_n_est_pas_un_parent(
    client, entetes_manage, types, etude_import, make_etude, make_document, drive_simule
):
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    ailleurs = make_document(etude=make_etude(), type_document=types["CE"], statut="signe")

    reponse = _importer(
        client, entetes_manage, etude_import, types["CEAV"], document_parent_id=ailleurs.id
    )

    assert reponse.status_code == 404


# --- Documents servis prêts à afficher --------------------------------------------------


def test_l_explorateur_sert_rang_et_types_d_avenant_en_requetes_constantes(
    client, entetes_manage, types, make_etude, make_document, make_type_document, db: Session
):
    """`avenants.champs_sortie` : rang de chaque avenant, types acceptés à l'import (sans
    exigence de template) et générables — pour toute la page en un nombre fixe de requêtes."""
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    archive = make_type_document(code="AVX", libelle="Ancien avenant")
    _parents(client, entetes_manage, archive, types["CE"])
    archive.archive = True
    types["CEAV"].template_drive_file_id = "template-av"
    db.commit()
    lignes = {}
    for numero in ("0421", "0422"):
        etude = make_etude(numero=numero)
        ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
        lignes[numero] = [ce]
        for _ in range(2 if numero == "0421" else 1):
            avenant = make_document(etude=etude, type_document=types["CEAV"])
            avenant.document_parent_id = ce.id
            db.commit()
            lignes[numero].append(avenant)
    # Signés, sans avenant dans la page : leurs avenants (aucun) se lisent avec la page, pas un
    # par un — `types_acceptes` cherche une rupture engagée sur chaque document signé.
    for numero in ("0423", "0424"):
        make_document(etude=make_etude(numero=numero), type_document=types["CE"], statut="signe")

    with requetes_sql() as requetes:
        reponse = client.get(DOCUMENTS, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    par_id = {item["id"]: item for item in reponse.json()["items"]}
    ce, av1, av2 = lignes["0421"]
    assert [par_id[document.id]["rang_avenant"] for document in (ce, av1, av2)] == [None, 1, 2]
    assert par_id[lignes["0422"][1].id]["rang_avenant"] == 1
    # AVX est archivé : ni accepté, ni générable ; AV accepté, et générable avec son template.
    assert [t["code"] for t in par_id[ce.id]["types_avenant_acceptes"]] == ["CEAV"]
    assert [t["code"] for t in par_id[ce.id]["types_avenant_possibles"]] == ["CEAV"]
    assert par_id[av1.id]["types_avenant_acceptes"] == []
    # Comptage, page, types d'avenant et leurs templates par contrat, avenants des lignes,
    # documents d'origine et leurs avenants, derniers dossiers de signature (SIG-09) : jamais
    # par ligne.
    assert len(requetes) == 8, requetes


def test_un_type_d_avenant_sans_template_s_importe_mais_ne_se_genere_pas(
    client, entetes_manage, types, make_document, db: Session
):
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    ce = make_document(type_document=types["CE"], statut="signe")

    item = client.get(DOCUMENTS, headers=entetes_manage).json()["items"][0]

    assert item["id"] == ce.id
    assert [t["code"] for t in item["types_avenant_acceptes"]] == ["CEAV"]
    assert item["types_avenant_possibles"] == []


def test_met04_chaque_nature_d_avenant_se_numerote_a_part(
    client, entetes_manage, types, make_etude, make_document, type_reference, db: Session
):
    """§15.27 : chaque nature d'avenant se numérote parmi les siennes, au même document
    d'origine — le CEAV après une rupture est le n° 2 ; la rupture, unique, n'a pas de numéro
    (§15.29)."""
    cer = type_reference("CERU")
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    _parents(client, entetes_manage, cer, types["CE"])
    etude = make_etude()
    ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
    avenants = []
    for type_avenant in (types["CEAV"], cer, types["CEAV"]):
        avenant = make_document(etude=etude, type_document=type_avenant)
        avenant.document_parent_id = ce.id
        db.commit()
        avenants.append(avenant)

    par_id = {
        item["id"]: item for item in client.get(DOCUMENTS, headers=entetes_manage).json()["items"]
    }

    assert [par_id[avenant.id]["rang_avenant"] for avenant in avenants] == [1, None, 2]
    assert [par_id[avenant.id]["type_code_affiche"] for avenant in avenants] == [
        "CE AV",
        "CE RU",
        "CE AV",
    ]


# --- Une seule rupture par document d'origine (§15.29) ----------------------------------


def _rupture_de_la_ce(client, entetes, types, type_reference) -> TypeDocument:
    rupture = type_reference("CERU")
    _parents(client, entetes, rupture, types["CE"])
    return rupture


def _passer_a(client, entetes, document_id: int, statut: str):
    return client.patch(
        f"{DOCUMENTS}/{document_id}/statut", headers=entetes, json={"statut": statut}
    )


def test_une_seconde_rupture_est_refusee_a_son_envoi(
    client, entetes_manage, types, make_etude, make_document, type_reference, db: Session
):
    """Deux brouillons de rupture au même document (un importé, un généré) : le premier envoyé
    engage la rupture, le second ne peut plus l'être — refusé sans trace."""
    rupture = _rupture_de_la_ce(client, entetes_manage, types, type_reference)
    etude = make_etude()
    ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
    premiere, seconde = (make_document(etude=etude, type_document=rupture) for _ in range(2))
    premiere.document_parent_id = seconde.document_parent_id = ce.id
    db.commit()
    assert _passer_a(client, entetes_manage, premiere.id, "envoye").status_code == 200

    reponse = _passer_a(client, entetes_manage, seconde.id, "envoye")

    assert reponse.status_code == 409, reponse.text
    details = erreur(reponse)["details"]
    assert (details["raison"], details["document_id"]) == ("rupture_deja_engagee", premiere.id)
    db.expire_all()
    assert db.get(Document, seconde.id).statut == "brouillon"
    (entree,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_STATUT)
    assert entree.cible_id == str(premiere.id)


def test_un_avenant_ordinaire_s_envoie_a_cote_d_une_rupture_envoyee(
    client, entetes_manage, types, make_etude, make_document, type_reference, db: Session
):
    rupture = _rupture_de_la_ce(client, entetes_manage, types, type_reference)
    _parents(client, entetes_manage, types["CEAV"], types["CE"])
    etude = make_etude()
    ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
    engagee = make_document(etude=etude, type_document=rupture, statut="envoye")
    avenant = make_document(etude=etude, type_document=types["CEAV"])
    engagee.document_parent_id = avenant.document_parent_id = ce.id
    db.commit()

    assert _passer_a(client, entetes_manage, avenant.id, "envoye").status_code == 200


def test_une_rupture_engagee_pendant_l_import_d_une_autre_est_refusee(
    client,
    entetes_manage,
    types,
    etude_import,
    make_document,
    type_reference,
    drive_simule,
    monkeypatch,
    db: Session,
):
    """Le contrôle de `verifier_parent` précède le dépôt ; une rupture envoyée entre-temps (un
    autre import, un changement de statut) est vue au référencement, sous verrou du document
    d'origine."""
    from app.integrations.drive import DriveClient

    rupture = _rupture_de_la_ce(client, entetes_manage, types, type_reference)
    ce = make_document(etude=etude_import, type_document=types["CE"], statut="signe")
    concurrente = make_document(etude=etude_import, type_document=rupture)
    concurrente.document_parent_id = ce.id
    db.commit()
    televerser = DriveClient.televerser_dans_etude

    async def _envoyee_pendant_le_depot(self, *args, **kwargs):
        concurrente.statut = "envoye"
        db.commit()
        return await televerser(self, *args, **kwargs)

    monkeypatch.setattr(DriveClient, "televerser_dans_etude", _envoyee_pendant_le_depot)

    reponse = _importer(client, entetes_manage, etude_import, rupture, document_parent_id=ce.id)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "rupture_deja_engagee"
    db.expire_all()
    assert db.query(Document).count() == 2
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_IMPORT) == []


# --- Suppression d'une étude ------------------------------------------------------------


def test_la_suppression_d_une_etude_emporte_ses_avenants(
    client, entetes_manage, types, make_etude, make_document, db: Session
):
    """`document_parent_id` est `NO ACTION` : un seul `DELETE` emporte le parent et ses avenants,
    alors même que le parent, créé le premier, est supprimé avant eux."""
    etude = make_etude()
    ce = make_document(etude=etude, type_document=types["CE"], statut="signe")
    avenant = make_document(etude=etude, type_document=types["CEAV"])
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
    avenant = make_document(etude=etude, type_document=types["CEAV"])
    avenant.document_parent_id = ce.id
    db.commit()

    with pytest.raises(IntegrityError):
        db.execute(delete(Document).where(Document.id == ce.id))
    db.rollback()

    assert db.query(Document).count() == 2
