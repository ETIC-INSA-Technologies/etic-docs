"""Référentiel des types de documents et de leurs balises — ADM-03, MET-04, MET-05, NFR-04.

Le critère d'acceptation d'ADM-03 tient en une phrase : « création, modification et
désactivation d'un type ; association d'un template choisi dans la liste des templates du
Drive ; liste des balises, sources et formats éditable et persistée ». Ces tests l'exercent
**par HTTP**, depuis les mêmes gardes que l'admin réelle — un appel direct au service
prouverait le service, pas l'exigence.

Depuis §15.15, les balises se définissent — clé, source, format — dans leur propre référentiel,
éprouvé par `tests/test_balises.py` ; ici, le choix de celles qu'un type emploie et la lecture de
celles que son template porte. Les liens d'avenant sont dans `tests/test_avenants.py`.

Deux invariants sont vérifiés ici parce qu'ils ne se voient nulle part ailleurs : aucune
route ne supprime un type (`DATABASE.md` §4.3), et toute écriture laisse une entrée d'audit
(NFR-04).
"""

from __future__ import annotations

from typing import Any, get_args

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import constants
from app.core.errors import AppError
from app.models import Balise, TypeDocument, TypeDocumentBalise, TypeDocumentTemplate
from app.schemas.type_document import FamilleDocument, RoleMetier
from app.services import types_document
from tests import VARIABLES
from tests.aides import erreur, evenements_audit, rattacher_balise
from tests.faux_docs_slides_structure import (
    diapositive,
    document,
    forme,
    paragraphe,
    presentation,
    tableau_docs,
)
from tests.faux_drive import MIME_DOCUMENT, MIME_PRESENTATION, erreur_http
from tests.test_messages_utilisateur import MOTIF_INTERDIT

RACINE = "/api/v1/types-document"

#: Racine de l'arborescence Drive dans la suite : le Drive partagé lui-même, faute de
#: `GOOGLE_DRIVE_ROOT_FOLDER_ID` (voir `DriveClient.__init__`).
RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]


def _creation(**remplacements: Any) -> dict[str, Any]:
    return {
        "code": "NT",
        "libelle": "Nouveau type",
        "famille": "contractuel",
        "role_destinataire": "signataire",
        **remplacements,
    }


# --- Listes contrôlées (MET-04, MET-05) -------------------------------------------------


@pytest.mark.parametrize(
    ("contrat", "domaine"),
    [
        (FamilleDocument, constants.FAMILLES_DOCUMENT),
        (RoleMetier, constants.ROLES_METIER),
    ],
    ids=["famille", "role_destinataire"],
)
def test_met04_le_contrat_d_entree_admet_exactement_le_domaine_de_la_base(
    contrat: Any, domaine: tuple[str, ...]
) -> None:
    """Le `Literal` du schéma et le `CHECK` de la table décrivent la même liste.

    Le `CHECK` est bâti sur `core/constants.py` (`models/base.py::check_in`) : une valeur
    admise par le schéma mais absente du `CHECK` sortirait en `500` à l'écriture, et une
    valeur du `CHECK` absente du schéma serait inatteignable depuis l'admin (ADM-03) —
    exactement le cas des familles `commercial` et `intervenant` ajoutées au Lot 2.
    """
    assert set(get_args(contrat)) == set(domaine)


# --- Lecture (ADM-03, MET-04) -----------------------------------------------------------


def test_adm03_la_lecture_du_referentiel_liste_les_types(
    client, entetes_manage, make_type_document
):
    """MET-04 : les types configurés sont visibles — c'est ce que l'admin affiche."""
    make_type_document(code="FA", libelle="Facture d'acompte", famille="tresorerie")
    make_type_document(code="CX", libelle="Convention maison")

    reponse = client.get(RACINE, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    # Tri par code : l'ordre de création ne doit pas transparaître dans la liste.
    assert [ligne["code"] for ligne in corps] == ["CX", "FA"]
    assert corps[1]["libelle"] == "Facture d'acompte"
    assert corps[1]["famille"] == "tresorerie"
    # Les balises se lisent par type (`…/balises`) : la liste ne les charge pas pour rien.
    assert "balises" not in corps[0]


def test_adm03_les_types_archives_restent_visibles_et_filtrables(
    client, entetes_manage, make_type_document
):
    """Un archivage ne doit pas être irréversible depuis l'interface : le type reste listé, et
    le filtre `archive` sépare les types proposables à la saisie des types archivés."""
    make_type_document(code="OLD", archive=True)
    make_type_document(code="NEW")

    def codes(**params: Any) -> list[str]:
        reponse = client.get(RACINE, params=params, headers=entetes_manage)
        return [ligne["code"] for ligne in reponse.json()]

    assert codes() == ["NEW", "OLD"]
    assert codes(archive=False) == ["NEW"]
    assert codes(archive=True) == ["OLD"]


def test_adm03_le_referentiel_dit_quels_types_se_generent(
    client, entetes_manage, make_type_document, db: Session
):
    """`generable` : la règle de la génération (`types_document.est_proposable`), servie pour
    que l'écran ne la recopie pas — non archivé, pas une facture, doté d'un template."""
    for code, famille, archive, template in (
        ("AVEC", "contractuel", False, "T-AVEC"),
        ("SANS", "contractuel", False, None),
        ("OLD", "contractuel", True, "T-OLD"),
        ("FA", constants.FAMILLE_TRESORERIE, False, "T-FA"),
    ):
        make_type_document(code=code, famille=famille, archive=archive)
        db.query(TypeDocument).filter_by(code=code).update({"template_drive_file_id": template})
    db.commit()

    reponse = client.get(RACINE, headers=entetes_manage)

    assert {ligne["code"]: ligne["generable"] for ligne in reponse.json()} == {
        "AVEC": True,
        "FA": False,
        "OLD": False,
        "SANS": False,
    }


def test_met04_le_referentiel_dit_pour_quels_contrats_un_type_se_genere(
    client, entetes_manage, type_reference
):
    """`contrats_generables` : la règle du template retenu (`types_document.template_pour`),
    contrat par contrat — le template propre au contrat, sinon celui du type. L'écran de
    génération filtre par elle sans la recopier."""
    type_reference(
        "RM",
        templates_par_contrat=[
            TypeDocumentTemplate(type_contrat="BC", template_drive_file_id="T-BC")
        ],
    )
    type_reference("PC", template_drive_file_id="T-PC")

    reponse = client.get(RACINE, headers=entetes_manage)

    corps = {ligne["code"]: ligne for ligne in reponse.json()}
    assert corps["RM"]["contrats_generables"] == ["BC"]
    assert corps["RM"]["generable"] is True
    assert corps["PC"]["contrats_generables"] == ["CE", "CC", "BC"]
    assert corps["PVF"]["contrats_generables"] == []
    assert corps["PVF"]["generable"] is False


def test_une_ce_une_cc_un_bc_et_leurs_avenants_ne_se_generent_que_sous_leur_contrat(
    client, entetes_manage, type_reference
):
    """La nature fixe le contrat : un template pour tous les contrats ne fait pas proposer une
    CC sur une étude CE."""
    attendus = {
        "CE": ["CE"],
        "CEAV": ["CE"],
        "CERU": ["CE"],
        "CC": ["CC"],
        "CCAV": ["CC"],
        "BC": ["BC"],
        "BCAV": ["BC"],
        "BCRE": ["BC"],
        "BCRU": ["BC"],
    }
    for code in attendus:
        type_reference(code, template_drive_file_id="T")

    corps = {ligne["code"]: ligne for ligne in client.get(RACINE, headers=entetes_manage).json()}

    assert {code: corps[code]["contrats_generables"] for code in attendus} == attendus


def test_un_template_reserve_a_un_contrat_exclu_ne_rend_pas_le_type_generable(
    client, entetes_manage, type_reference
):
    """Une CC dont le seul template est celui des CE ne se génère nulle part."""
    type_reference(
        "CC",
        templates_par_contrat=[
            TypeDocumentTemplate(type_contrat="CE", template_drive_file_id="T-CE")
        ],
    )

    corps = {ligne["code"]: ligne for ligne in client.get(RACINE, headers=entetes_manage).json()}

    assert corps["CC"]["contrats_generables"] == []
    assert corps["CC"]["generable"] is False


def test_adm03_un_type_inconnu_repond_404(client, entetes_manage):
    reponse = client.get(f"{RACINE}/999999", headers=entetes_manage)

    assert reponse.status_code == 404
    assert erreur(reponse)["code"] == "not_found"


# --- Création (ADM-03, NFR-04) ----------------------------------------------------------


def test_adm03_creation_d_un_type_journalisee(client, entetes_manage, db: Session):
    """ADM-03 + NFR-04 : le type est créé **et** la modification du référentiel tracée."""
    reponse = client.post(RACINE, headers=entetes_manage, json=_creation())

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["code"] == "NT"
    assert corps["archive"] is False
    assert corps["template_drive_file_id"] is None

    (entree,) = evenements_audit(db, action="type.modification")
    assert entree.cible_type == "type_document"
    assert entree.cible_id == str(corps["id"])
    assert entree.details["operation"] == "creation"
    assert entree.details["code"] == "NT"
    assert entree.acteur_id == "membre-gestionnaire"
    # Par défaut, un type ne reçoit pas d'avenant : c'est un choix, pas un oubli (§15.15).
    assert corps["accepte_avenants"] is False
    assert corps["types_parents_ids"] == corps["types_avenant_ids"] == corps["balises_ids"] == []


def test_adm03_un_type_se_cree_pret_a_recevoir_des_avenants(client, entetes_manage, db: Session):
    """§15.15 : « reçoit des avenants » se dit dès la création ; les liens viennent ensuite."""
    reponse = client.post(RACINE, headers=entetes_manage, json=_creation(accepte_avenants=True))

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["accepte_avenants"] is True
    assert db.get(TypeDocument, reponse.json()["id"]).accepte_avenants is True
    (entree,) = evenements_audit(db, action="type.modification")
    assert entree.details["accepte_avenants"] is True


def test_adm03_un_avenant_se_cree_lie_aux_types_qu_il_complete(
    client, entetes_manage, make_type_document, db: Session
):
    """§15.15 : l'avenant naît lié à ses types d'origine, en une seule écriture."""
    ce = make_type_document(code="CX", accepte_avenants=True)

    reponse = client.post(RACINE, headers=entetes_manage, json=_creation(types_parents_ids=[ce.id]))

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["types_parents_ids"] == [ce.id]
    operations = [e.details["operation"] for e in evenements_audit(db, action="type.modification")]
    assert sorted(operations) == ["avenants", "creation"]


def test_adm03_un_avenant_au_lien_refuse_n_est_pas_cree(
    client, entetes_manage, make_type_document, db: Session
):
    """Un lien refusé — ici vers un type qui ne reçoit pas d'avenant — ne laisse aucun type à
    moitié configuré : la création est annulée avec lui."""
    nda = make_type_document(code="NX")

    reponse = client.post(
        RACINE, headers=entetes_manage, json=_creation(types_parents_ids=[nda.id])
    )

    assert reponse.status_code == 422, reponse.text
    assert db.query(TypeDocument).filter_by(code="NT").one_or_none() is None
    assert list(evenements_audit(db, action="type.modification")) == []


def test_adm03_un_code_deja_pris_repond_409(client, entetes_manage, make_type_document):
    """Une valeur déjà prise est un conflit explicite, jamais une erreur interne."""
    make_type_document(code="FA")

    reponse = client.post(RACINE, headers=entetes_manage, json=_creation(code="FA"))

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "conflict"
    assert corps["details"]["code"] == "FA"


def test_adm03_un_role_hors_referentiel_metier_est_refuse(client, entetes_manage):
    """MET-03 : `role_destinataire` est une clé métier, jamais un nom interne HubSpot."""
    reponse = client.post(
        RACINE, headers=entetes_manage, json=_creation(role_destinataire="signataire_decideur")
    )

    assert reponse.status_code == 422, reponse.text


# --- Modification et désactivation (ADM-03, MET-05) -------------------------------------


def test_adm03_modification_partielle_ne_touche_pas_le_reste(
    client, entetes_manage, make_type_document
):
    """MET-05 : la propriété modifiée change, les autres non."""
    type_document = make_type_document(code="CX", libelle="Convention", famille="contractuel")

    reponse = client.patch(
        f"{RACINE}/{type_document.id}",
        headers=entetes_manage,
        json={"libelle": "Convention d'étude"},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["libelle"] == "Convention d'étude"
    assert corps["famille"] == "contractuel"
    assert corps["code"] == "CX"


# --- Templates du Drive : le serveur propose, l'écran choisit (ADM-03) --------------------


def test_adm03_les_templates_proposables_sont_les_docs_et_slides_du_dossier_templates(
    client, entetes_manage, drive_simule
):
    """ADM-03 : « les fichiers Google Docs et Google Slides de `ETIC Docs/Templates` ».

    Quatre pièges dans le même dossier ou à côté : un PDF déposé là par un membre (rien ne s'en
    remplit), un template mis à la corbeille, un Google Docs rangé ailleurs dans le Drive. Aucun
    ne doit être proposé — ce sont précisément ceux que l'association refuse ensuite.
    """
    doc = drive_simule.deposer_template("Convention d'étude", racine=RACINE_DRIVE)
    slides = drive_simule.deposer_template(
        "Proposition commerciale", racine=RACINE_DRIVE, mime_type=MIME_PRESENTATION
    )
    drive_simule.deposer_template("Scan", racine=RACINE_DRIVE, mime_type="application/pdf")
    drive_simule.deposer_template("Ancien modèle", racine=RACINE_DRIVE, corbeille=True)
    drive_simule.ajouter_fichier(
        "Convention d'étude", parents=(drive_simule.dossier(RACINE_DRIVE, "Etudes"),)
    )

    reponse = client.get(f"{RACINE}/templates", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [ligne["drive_file_id"] for ligne in corps] == [doc, slides]
    assert corps[0] == {
        "drive_file_id": doc,
        "nom": "Convention d'étude",
        "mime_type": MIME_DOCUMENT,
        # Le type MIME ne s'affiche jamais tel quel : l'écran a de quoi le nommer.
        "type_libelle": "Google Docs",
        # De quoi ouvrir le template depuis l'écran, sans appel Drive de plus.
        "lien_drive": f"https://drive.google.com/open?id={doc}",
    }
    assert corps[1]["type_libelle"] == "Google Slides"


def test_adm03_le_dossier_des_templates_s_ouvre_depuis_l_ecran(
    client, entetes_manage, drive_simule
):
    """Le lien du dossier `Templates`, créé au besoin : l'écran y envoie qui doit déposer un
    template, plutôt que de le laisser le chercher dans le Drive partagé."""
    reponse = client.get(f"{RACINE}/templates/dossier", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    dossier = drive_simule.dossier(RACINE_DRIVE, "Templates")
    assert reponse.json() == {
        "drive_file_id": dossier,
        "lien_drive": f"https://drive.google.com/open?id={dossier}",
    }


def test_adm03_le_dossier_des_templates_repond_502_si_drive_ne_repond_pas(
    client, entetes_manage, drive_simule
):
    """NFR-06 : pas de lien inventé quand Drive ne répond pas."""
    drive_simule.erreur = erreur_http(503)

    reponse = client.get(f"{RACINE}/templates/dossier", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "drive"


def test_adm03_la_liste_des_templates_cree_le_dossier_templates(
    client, entetes_manage, drive_simule
):
    """INT-03 : `ETIC Docs/Templates` fait partie de l'arborescence imposée, donc créé au besoin.

    Conséquence assumée : la première consultation de la liste crée le dossier. Un écran qui
    afficherait « aucun template » sans que le dossier existe laisserait le membre chercher où
    déposer le sien.
    """
    reponse = client.get(f"{RACINE}/templates", headers=entetes_manage)

    assert reponse.json() == []
    assert (RACINE_DRIVE, "Templates") in drive_simule.dossiers


def test_adm03_la_liste_des_templates_repond_502_si_drive_ne_repond_pas(
    client, entetes_manage, drive_simule
):
    """NFR-06 : Drive fait autorité sur cette liste — sa panne se dit, elle ne s'invente pas.

    Un `200 []` ferait croire au référentiel qu'aucun template n'existe, et détacherait des
    templates bien vivants au prochain enregistrement.
    """
    drive_simule.erreur = erreur_http(503)

    reponse = client.get(f"{RACINE}/templates", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "drive"


def test_adm03_association_d_un_template_drive(
    client, entetes_manage, make_type_document, drive_simule
):
    """ADM-03 : « association d'un template choisi dans la liste des templates du Drive »."""
    type_document = make_type_document(code="CX")
    drive_simule.deposer_template("Modèle inutilisé", racine=RACINE_DRIVE)
    template = drive_simule.deposer_template("Convention d'étude", racine=RACINE_DRIVE)

    # Le template associé est l'un de ceux que le serveur propose : c'est le geste de l'écran.
    propositions = client.get(f"{RACINE}/templates", headers=entetes_manage).json()
    assert template in [ligne["drive_file_id"] for ligne in propositions]

    associe = client.patch(
        f"{RACINE}/{type_document.id}",
        headers=entetes_manage,
        json={"template_drive_file_id": template},
    )
    detache = client.patch(
        f"{RACINE}/{type_document.id}",
        headers=entetes_manage,
        json={"template_drive_file_id": None},
    )

    assert associe.status_code == 200, associe.text
    assert associe.json()["template_drive_file_id"] == template
    # `null` explicite ≠ champ absent : le détachement doit être exprimable.
    assert detache.json()["template_drive_file_id"] is None


def test_adm03_le_template_est_verifie_a_la_creation(client, entetes_manage, drive_simule):
    """Création avec template : le fichier est lu dans le Drive partagé avant l'écriture."""
    template = drive_simule.deposer_template("Facture", racine=RACINE_DRIVE)

    reponse = client.post(
        RACINE, headers=entetes_manage, json=_creation(template_drive_file_id=template)
    )

    assert reponse.status_code == 201, reponse.text
    assert [appel["fileId"] for appel in drive_simule.parametres("get")] == [template]


#: Template inutilisable : (identifiant, préparé dans le Drive simulé ; raison du refus).
_TEMPLATES_INUTILISABLES = {
    "inconnu": (lambda drive: "IDENTIFIANT-INVENTE", "template_introuvable"),
    "corbeille": (
        lambda drive: drive.deposer_template("Ancien", racine=RACINE_DRIVE, corbeille=True),
        "template_a_la_corbeille",
    ),
    "hors_templates": (
        lambda drive: drive.ajouter_fichier(
            "Hors Templates", parents=(drive.dossier(RACINE_DRIVE, "Etudes"),)
        ),
        "template_hors_dossier_templates",
    ),
    "dossier": (
        lambda drive: drive.dossier(drive.dossier(RACINE_DRIVE, "Templates"), "Archives"),
        "template_n_est_pas_un_fichier",
    ),
    "ni_docs_ni_slides": (
        lambda drive: drive.deposer_template(
            "Modèle scanné", racine=RACINE_DRIVE, mime_type="application/pdf"
        ),
        "template_non_remplissable",
    ),
}


# Création et modification passent par le même `verifier_template` : toutes les raisons à la
# création, et une à la modification pour le câblage.
@pytest.mark.parametrize(
    ("preparer", "raison", "operation"),
    [
        pytest.param(preparer, raison, "creation", id=f"creation-{nom}")
        for nom, (preparer, raison) in _TEMPLATES_INUTILISABLES.items()
    ]
    + [
        pytest.param(
            *_TEMPLATES_INUTILISABLES["inconnu"], "modification", id="modification-inconnu"
        )
    ],
)
def test_adm03_un_template_inutilisable_est_refuse_en_422(
    client,
    entetes_manage,
    make_type_document,
    drive_simule,
    db: Session,
    preparer,
    raison: str,
    operation: str,
):
    """ADM-03 : le template est « un fichier de `ETIC Docs/Templates` ». Un identifiant libre
    jamais vérifié aurait laissé la génération du Lot 2 échouer bien plus tard, loin de la
    saisie fautive. Refus explicite, et rien n'est écrit."""
    identifiant = preparer(drive_simule)
    if operation == "creation":
        reponse = client.post(
            RACINE, headers=entetes_manage, json=_creation(template_drive_file_id=identifiant)
        )
    else:
        type_document = make_type_document(code="CX")
        reponse = client.patch(
            f"{RACINE}/{type_document.id}",
            headers=entetes_manage,
            json={"template_drive_file_id": identifiant},
        )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "validation_error"
    assert corps["details"]["errors"][0]["loc"] == ["body", "template_drive_file_id"]
    assert corps["details"]["errors"][0]["type"] == raison
    assert list(evenements_audit(db)) == []


@pytest.mark.parametrize(
    ("operation", "code", "famille"),
    [
        pytest.param("creation", "FX", constants.FAMILLE_TRESORERIE, id="creation_facture"),
        pytest.param("rattachement", "FA", constants.FAMILLE_TRESORERIE, id="facture"),
        pytest.param("passage_tresorerie", "NT", "contractuel", id="famille_changee"),
    ],
)
def test_adm03_un_type_jamais_genere_ne_recoit_pas_de_template(
    client,
    entetes_manage,
    make_type_document,
    drive_simule,
    db: Session,
    operation: str,
    code: str,
    famille: str,
):
    """Une facture ne se génère jamais : lui rattacher un template est refusé à
    l'enregistrement, avant toute lecture du Drive, plutôt qu'à la génération."""
    template = drive_simule.deposer_template("Modèle", racine=RACINE_DRIVE)
    if operation == "creation":
        reponse = client.post(
            RACINE,
            headers=entetes_manage,
            json=_creation(code=code, famille=famille, template_drive_file_id=template),
        )
    else:
        type_document = make_type_document(code=code, famille=famille)
        if operation == "rattachement":
            corps = {"template_drive_file_id": template}
        else:
            type_document.template_drive_file_id = template
            db.commit()
            corps = {"famille": constants.FAMILLE_TRESORERIE}
        reponse = client.patch(f"{RACINE}/{type_document.id}", headers=entetes_manage, json=corps)

    assert reponse.status_code == 422, reponse.text
    corps_erreur = erreur(reponse)
    assert corps_erreur["details"]["errors"][0]["loc"] == ["body", "template_drive_file_id"]
    assert corps_erreur["details"]["errors"][0]["type"] == "template_type_non_generable"
    assert not MOTIF_INTERDIT.search(corps_erreur["message"])
    assert drive_simule.parametres("get") == []
    assert list(evenements_audit(db)) == []


def test_adm03_un_type_jamais_genere_se_renomme_avec_tout_le_formulaire(
    client, entetes_manage, make_type_document
):
    """L'écran renvoie tout le formulaire, template vide compris : le refus d'un template ne
    gêne pas le renommage d'un type qui n'en a pas."""
    type_document = make_type_document(code="FA", famille=constants.FAMILLE_TRESORERIE)

    renomme = client.patch(
        f"{RACINE}/{type_document.id}",
        headers=entetes_manage,
        json={
            "libelle": "Facture d'acompte",
            "famille": constants.FAMILLE_TRESORERIE,
            "template_drive_file_id": None,
        },
    )

    assert renomme.status_code == 200, renomme.text
    assert renomme.json()["libelle"] == "Facture d'acompte"


def test_adm03_drive_indisponible_a_la_verification_du_template_repond_502(
    client, entetes_manage, drive_simule, db: Session
):
    """NFR-06 : la vérification dépend de Drive — sa panne est un `502 service=drive`."""
    drive_simule.erreur = erreur_http(503)

    reponse = client.post(
        RACINE, headers=entetes_manage, json=_creation(template_drive_file_id="QUELCONQUE")
    )

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "drive"
    assert list(evenements_audit(db)) == []


def test_adm03_un_template_inchange_n_est_pas_reverifie(
    client, entetes_manage, make_type_document, drive_simule, db: Session
):
    """L'écran renvoie tout le formulaire : renommer un type ne doit pas dépendre de Drive."""
    type_document = make_type_document(code="CX")
    type_document.template_drive_file_id = "TEMPLATE-EXISTANT"
    db.commit()
    drive_simule.erreur = erreur_http(503)

    reponse = client.patch(
        f"{RACINE}/{type_document.id}",
        headers=entetes_manage,
        json={"libelle": "Convention", "template_drive_file_id": "TEMPLATE-EXISTANT"},
    )

    assert reponse.status_code == 200, reponse.text
    assert drive_simule.parametres("get") == []


def test_adm03_le_dossier_templates_est_cree_a_la_premiere_verification(
    client, entetes_manage, drive_simule
):
    """INT-03 : `ETIC Docs/Templates` existe dès qu'un template est associé."""
    template = drive_simule.ajouter_fichier("Orphelin", parents=("AILLEURS",))

    client.post(RACINE, headers=entetes_manage, json=_creation(template_drive_file_id=template))

    assert (RACINE_DRIVE, "Templates") in drive_simule.dossiers


def test_adm03_archivage_journalise(client, entetes_manage, make_type_document, db: Session):
    """L'archivage est une modification comme une autre — tracée, réversible."""
    type_document = make_type_document(code="CX")

    reponse = client.patch(
        f"{RACINE}/{type_document.id}", headers=entetes_manage, json={"archive": True}
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["archive"] is True
    (entree,) = evenements_audit(db, action="type.modification")
    assert entree.details["operation"] == "modification"
    assert entree.details["champs_modifies"] == ["archive"]
    assert entree.details["archive"] is True


# --- Suppression (ADM-03, NFR-04) -------------------------------------------------------


def test_adm03_un_type_sans_document_se_supprime_et_ses_balises_restent_au_referentiel(
    client, entetes_manage, make_type_document, db: Session
):
    """Le type disparaît, ses rattachements avec lui ; ses balises, définies une fois pour tous
    les types (§15.15), restent au référentiel. La suppression est journalisée avec ce qui ne
    se relira plus (code, libellé)."""
    type_document = make_type_document(code="NT", libelle="Nouveau type")
    rattacher_balise(db, type_document, "numero", "etude.numero")
    type_id = type_document.id

    reponse = client.delete(f"{RACINE}/{type_id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    db.expire_all()
    assert db.get(TypeDocument, type_id) is None
    assert db.scalar(select(func.count()).select_from(Balise)) == 1
    assert db.scalar(select(func.count()).select_from(TypeDocumentBalise)) == 0
    (entree,) = evenements_audit(db, action="type.suppression")
    assert entree.cible_type == "type_document"
    assert entree.cible_id == str(type_id)
    assert entree.details["code"] == "NT"
    assert entree.details["libelle"] == "Nouveau type"


def test_adm03_un_type_utilise_par_un_document_ne_se_supprime_pas(
    client, entetes_manage, make_type_document, make_document, db: Session
):
    """`409` qui propose l'archivage : ses documents perdraient leur type."""
    type_document = make_type_document(code="FA")
    make_document(type_document=type_document)

    reponse = client.delete(f"{RACINE}/{type_document.id}", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "type_utilise"
    assert corps["details"]["nb_documents"] == 1
    assert "Archivez" in corps["message"]
    db.expire_all()
    assert db.get(TypeDocument, type_document.id) is not None
    assert evenements_audit(db, action="type.suppression") == []


def test_adm03_supprimer_un_type_inconnu_repond_404(client, entetes_manage):
    reponse = client.delete(f"{RACINE}/999999", headers=entetes_manage)

    assert reponse.status_code == 404, reponse.text


def test_adm03_un_patch_vide_est_refuse(client, entetes_manage, make_type_document):
    """Un `PATCH` sans champ n'a aucun sens : le dire vaut mieux que journaliser du vide."""
    type_document = make_type_document(code="CX")

    reponse = client.patch(f"{RACINE}/{type_document.id}", headers=entetes_manage, json={})

    assert reponse.status_code == 400
    assert erreur(reponse)["code"] == "invalid_request"


def test_adm03_le_code_n_est_pas_modifiable(client, entetes_manage, make_type_document):
    """Changer un code romprait la lecture des documents déjà classés (`extra="forbid"`)."""
    type_document = make_type_document(code="CX")

    reponse = client.patch(
        f"{RACINE}/{type_document.id}", headers=entetes_manage, json={"code": "XX"}
    )

    assert reponse.status_code == 422, reponse.text


# --- Balises (ADM-03, §8.3) -------------------------------------------------------------


def _referentiel(db: Session, *definitions: tuple[str, str, str]) -> dict[str, Balise]:
    """Balises du référentiel, rattachées à aucun type : `(clé, source, format)`."""
    balises = {
        cle: Balise(cle=cle, titre=cle, source=source, format=format_)
        for cle, source, format_ in definitions
    }
    db.add_all(balises.values())
    db.commit()
    return balises


def _choisir(client, entetes, type_document, *balises: Balise):
    return client.put(
        f"{RACINE}/{type_document.id}/balises",
        headers=entetes,
        json={"balise_ids": [balise.id for balise in balises]},
    )


def test_adm03_un_type_choisit_ses_balises_dans_le_referentiel(
    client, entetes_manage, make_type_document, db: Session
):
    """ADM-03 + §15.15 : les balises se définissent une fois ; un type choisit celles que ses
    documents remplissent. La sélection est persistée, servie triée par clé, et journalisée."""
    type_document = make_type_document(code="CX")
    balises = _referentiel(
        db,
        ("signature", "dates.signature", "date"),
        ("numero_etude", "etude.numero", "texte"),
        ("inutilisee", "etude.titre", "texte"),
    )

    ecriture = _choisir(
        client, entetes_manage, type_document, balises["signature"], balises["numero_etude"]
    )
    lecture = client.get(f"{RACINE}/{type_document.id}/balises", headers=entetes_manage)
    detail = client.get(f"{RACINE}/{type_document.id}", headers=entetes_manage).json()

    assert ecriture.status_code == 200, ecriture.text
    assert [balise["cle"] for balise in lecture.json()] == ["numero_etude", "signature"]
    # L'écriture répond ce qu'une relecture rendrait.
    assert ecriture.json() == lecture.json()
    assert lecture.json()[1]["format_libelle"] == "Date"
    assert lecture.json()[1]["types_document_ids"] == [type_document.id]
    assert sorted(detail["balises_ids"]) == sorted(
        [balises["signature"].id, balises["numero_etude"].id]
    )
    (entree,) = evenements_audit(db, action="type.modification")
    assert entree.details["operation"] == "balises"
    assert entree.details["ajoutees"] == ["numero_etude", "signature"]
    assert entree.details["retirees"] == []


def test_adm03_le_choix_des_balises_remplace_le_precedent_sans_toucher_au_referentiel(
    client, entetes_manage, make_type_document, db: Session
):
    """Remplacement, pas fusion : une balise retirée quitte le type, pas le référentiel — un
    autre type l'emploie peut-être. Le journal dit ce qui entre et ce qui sort."""
    type_document = make_type_document(code="CX")
    balises = _referentiel(
        db, ("ancienne", "etude.numero", "texte"), ("nouvelle", "etude.titre", "texte")
    )
    _choisir(client, entetes_manage, type_document, balises["ancienne"])

    reponse = _choisir(client, entetes_manage, type_document, balises["nouvelle"])

    assert reponse.status_code == 200, reponse.text
    restantes = client.get(f"{RACINE}/{type_document.id}/balises", headers=entetes_manage).json()
    assert [balise["cle"] for balise in restantes] == ["nouvelle"]
    assert db.scalar(select(func.count()).select_from(Balise)) == 2
    entree = evenements_audit(db, action="type.modification")[-1]
    assert (entree.details["ajoutees"], entree.details["retirees"]) == (["nouvelle"], ["ancienne"])


def test_adm03_une_balise_demandee_deux_fois_n_est_rattachee_qu_une_fois(
    client, entetes_manage, make_type_document, db: Session
):
    type_document = make_type_document(code="CX")
    balises = _referentiel(db, ("numero", "etude.numero", "texte"))

    reponse = _choisir(client, entetes_manage, type_document, balises["numero"], balises["numero"])

    assert reponse.status_code == 200, reponse.text
    assert [balise["cle"] for balise in reponse.json()] == ["numero"]


def test_adm03_une_balise_inconnue_est_refusee_sans_rien_ecrire(
    client, entetes_manage, make_type_document, db: Session
):
    """Une balise supprimée entre le chargement de l'écran et l'enregistrement : refus sur le
    champ, et la sélection précédente reste entière."""
    type_document = make_type_document(code="CX")
    balises = _referentiel(db, ("numero", "etude.numero", "texte"))
    _choisir(client, entetes_manage, type_document, balises["numero"])

    reponse = client.put(
        f"{RACINE}/{type_document.id}/balises",
        headers=entetes_manage,
        json={"balise_ids": [balises["numero"].id, 999999]},
    )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["errors"][0]["loc"] == ["body", "balise_ids"]
    assert corps["details"]["errors"][0]["type"] == "balise_inconnue"
    assert not MOTIF_INTERDIT.search(corps["message"])
    restantes = client.get(f"{RACINE}/{type_document.id}/balises", headers=entetes_manage).json()
    assert [balise["cle"] for balise in restantes] == ["numero"]
    assert len(evenements_audit(db, action="type.modification")) == 1


def test_adm03_les_balises_d_un_type_inconnu_repondent_404(client, entetes_manage):
    """404 plutôt qu'une liste vide : « type inexistant » et « type sans balise » diffèrent."""
    lecture = client.get(f"{RACINE}/999999/balises", headers=entetes_manage)
    ecriture = client.put(
        f"{RACINE}/999999/balises", headers=entetes_manage, json={"balise_ids": []}
    )

    assert lecture.status_code == 404
    assert ecriture.status_code == 404


# --- Balises écrites dans le template (ADM-03, §15.15) ----------------------------------


@pytest.mark.parametrize(
    ("texte", "manquantes"),
    [
        ("Étude {{numero}}.", ["president", "recipient"]),
        ("Étude {{numero}}. {{#signature president}}", ["recipient"]),
        ("{{#signature president}} {{ #signature recipient }}", []),
    ],
)
def test_sig03_le_template_d_un_type_signable_signale_ses_directives_manquantes(
    client, entetes_manage, type_reference, drive_simule, docs_slides_simule, texte, manquantes
):
    """Constat **à part**, non bloquant (SIG-03) : la génération passe, l'envoi sera refusé. Les
    directives ne sont pas des balises : elles ne figurent pas parmi les clés."""
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE", racine=RACINE_DRIVE, texte=texte
        ),
    )

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["constats"] == []
    assert [c["code"] for c in corps["constats_signature"]] == ["signature_absente"] * len(
        manquantes
    )
    for constat, role in zip(corps["constats_signature"], manquantes, strict=True):
        assert f"{{{{#signature {role}}}}}" in constat["message"]
    assert all("signature" not in cle["cle"] for cle in corps["cles"])


def test_adm03_les_balises_du_template_sont_confrontees_au_referentiel(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """L'écran propose d'ajouter d'un geste ce que le template porte : chaque clé du texte, une
    fois, dans son ordre, avec la balise du référentiel qui la porte — ce que le type en emploie,
    l'écran le lit sur le type. Rien n'est écrit."""
    type_document = make_type_document(code="CX")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle CE",
        racine=RACINE_DRIVE,
        texte="Étude {{numero}} signée le {{ signature }} par {{inconnue}}. {{numero}}",
    )
    db.commit()
    numero = rattacher_balise(db, type_document, "numero", "etude.numero")
    signature = _referentiel(db, ("signature", "dates.signature", "date"))["signature"]

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {
        "cles": [
            {"cle": "numero", "balise_id": numero.id},
            {"cle": "signature", "balise_id": signature.id},
            {"cle": "inconnue", "balise_id": None},
        ],
        "constats": [],
        # Type libre : rien ne l'envoie en signature, aucune directive ne lui manque (SIG-03).
        "constats_signature": [],
    }
    assert drive_simule.parametres("copy") == []
    assert list(evenements_audit(db)) == []


def test_gen09_le_controle_du_template_nomme_ses_marqueurs_mal_formes(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """Ni balise de bloc ni balise d'élément d'une ligne modèle ne sont proposées à l'ajout : ce
    ne sont pas des balises du référentiel. Une condition hors catalogue est nommée, sans
    empêcher la lecture du reste — l'association reste libre."""
    type_document = make_type_document(code="CX")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle PVF",
        racine=RACINE_DRIVE,
        structure=document(
            paragraphe("PVF {{numero}}"),
            paragraphe("{{#if livrables plein}}"),
            tableau_docs([["Livrable"], ["{{livrable.nom}}"]], entete=1),
            paragraphe("{{/if}}"),
            paragraphe("{{#if type_client is Entreprise}}"),
            paragraphe("{{/if}}"),
        ),
    )
    db.commit()

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [cle["cle"] for cle in corps["cles"]] == ["numero", "type_client"]
    assert [constat["code"] for constat in corps["constats"]] == ["condition_inconnue"]
    assert not MOTIF_INTERDIT.search(corps["constats"][0]["message"])


def test_gen09_dans_un_rm_les_balises_de_l_intervenant_d_un_tableau_restent_proposees(
    client, entetes_manage, type_reference, drive_simule, docs_slides_simule
):
    """Un RM désigne son intervenant : `{{intervenant.nom}}` dans un tableau est la balise du
    référentiel qui le nomme, proposée à l'ajout, et la ligne n'est pas une ligne modèle de
    l'équipe. Une ligne des phases du même tableau reste, elle, une ligne modèle."""
    type_document = type_reference(
        "RM",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle RM",
            racine=RACINE_DRIVE,
            structure=document(
                tableau_docs([["Intervenant"], ["{{intervenant.nom}}"]], entete=1),
                tableau_docs([["Phase"], ["{{phase.titre}} ({{intervenant.prenom}})"]], entete=1),
                paragraphe("Fin"),
            ),
        ),
    )

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [cle["cle"] for cle in corps["cles"]] == ["intervenant.nom", "intervenant.prenom"]
    assert corps["constats"] == []


def test_gen09_le_controle_d_un_slides_lit_les_directives_de_ses_notes(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    type_document = make_type_document(code="CX")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle PC",
        racine=RACINE_DRIVE,
        mime_type=MIME_PRESENTATION,
        structure=presentation(
            diapositive("phase", forme("titre", "{{numero}}"), notes="{{#repeat bidules}}")
        ),
    )
    db.commit()

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert [constat["code"] for constat in reponse.json()["constats"]] == ["liste_inconnue"]


@pytest.mark.parametrize(
    ("preparer", "raison"),
    [
        pytest.param(lambda drive: None, "template_absent", id="sans_template"),
        pytest.param(lambda drive: "IDENTIFIANT-INVENTE", "template_introuvable", id="disparu"),
        pytest.param(
            lambda drive: drive.deposer_template("Ancien", racine=RACINE_DRIVE, corbeille=True),
            "template_introuvable",
            id="corbeille",
        ),
        pytest.param(
            lambda drive: drive.deposer_template(
                "Scan", racine=RACINE_DRIVE, mime_type="application/pdf"
            ),
            "template_non_remplissable",
            id="ni_docs_ni_slides",
        ),
    ],
)
def test_adm03_un_template_illisible_refuse_la_lecture_de_ses_balises(
    client,
    entetes_manage,
    make_type_document,
    drive_simule,
    docs_slides_simule,
    db: Session,
    preparer,
    raison: str,
):
    type_document = make_type_document(code="CX")
    type_document.template_drive_file_id = preparer(drive_simule)
    db.commit()

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == raison
    assert not MOTIF_INTERDIT.search(corps["message"])


def test_adm03_les_balises_de_chaque_template_du_type_se_lisent(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """Les balises d'un type valent pour tous ses templates (MET-04 amendée) : l'écran lit celui
    d'une étude sous BC comme celui du type, et confronte chacun aux balises du type. Sans
    template propre à la CC, une étude sous CC prend celui du type."""
    type_document = make_type_document(code="RX")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "RM", racine=RACINE_DRIVE, texte="{{numero}}"
    )
    db.commit()
    modifie = client.patch(
        f"{RACINE}/{type_document.id}",
        headers=entetes_manage,
        json={
            "templates_contrat": {
                "BC": drive_simule.deposer_template(
                    "RM BC", racine=RACINE_DRIVE, texte="{{numero}} {{numero_bc}}"
                )
            }
        },
    )
    assert modifie.status_code == 200, modifie.text

    def cles(**params: str) -> list[str]:
        reponse = client.get(
            f"{RACINE}/{type_document.id}/balises-template", params=params, headers=entetes_manage
        )
        assert reponse.status_code == 200, reponse.text
        return [cle["cle"] for cle in reponse.json()["cles"]]

    assert cles() == ["numero"]
    assert cles(type_contrat="BC") == ["numero", "numero_bc"]
    assert cles(type_contrat="CC") == ["numero"]


def test_adm03_google_indisponible_a_la_lecture_du_template_repond_502(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    type_document = make_type_document(code="CX")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle", racine=RACINE_DRIVE, texte="{{numero}}"
    )
    db.commit()
    drive_simule.erreur = erreur_http(503)

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "drive"


# --- Retrait d'une balise écrite dans un template ----------------------------------------


def _type_a_deux_templates(db: Session, make_type_document, drive_simule) -> TypeDocument:
    """Un type qui emploie `numero`, `numero_bc` et `titre` : `numero` écrit dans son template,
    `numero` et `numero_bc` dans celui des études sous BC, `titre` dans aucun."""
    type_document = make_type_document(code="RX")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "RM", racine=RACINE_DRIVE, texte="Étude {{numero}}."
    )
    db.add(
        TypeDocumentTemplate(
            type_document_id=type_document.id,
            type_contrat="BC",
            template_drive_file_id=drive_simule.deposer_template(
                "RM BC", racine=RACINE_DRIVE, texte="{{numero}} sous {{ numero_bc }}"
            ),
        )
    )
    db.commit()
    for cle in ("numero", "numero_bc", "titre"):
        rattacher_balise(db, type_document, cle, "etude.numero")
    db.commit()
    return type_document


def test_adm03_une_balise_ecrite_dans_un_template_ne_se_retire_pas_du_type(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """Sa génération serait refusée (GEN-04) : le template la perd d'abord. Le refus nomme
    chaque balise avec les templates qui l'écrivent, celui du type comme celui d'un contrat, et
    rien n'est retiré — pas même la balise qu'aucun template n'écrit."""
    type_document = _type_a_deux_templates(db, make_type_document, drive_simule)

    reponse = _choisir(client, entetes_manage, type_document)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "balises_ecrites_dans_template"
    assert corps["details"]["balises"] == {
        "numero": ["template du type", "template BC"],
        "numero_bc": ["template BC"],
    }
    assert "{{numero_bc}} : template BC" in corps["message"]
    assert not MOTIF_INTERDIT.search(corps["message"])
    db.expire_all()
    assert len(db.get(TypeDocument, type_document.id).balises) == 3
    assert list(evenements_audit(db)) == []


def test_adm03_une_balise_qu_aucun_template_n_ecrit_se_retire(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    type_document = _type_a_deux_templates(db, make_type_document, drive_simule)
    gardees = [b for b in type_document.balises if b.cle != "titre"]

    reponse = _choisir(client, entetes_manage, type_document, *gardees)

    assert reponse.status_code == 200, reponse.text
    assert sorted(b["cle"] for b in reponse.json()) == ["numero", "numero_bc"]


def test_adm03_ajouter_une_balise_ne_lit_aucun_template(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """Seul un retrait demande le contrôle : Google muet n'empêche pas d'ajouter."""
    type_document = _type_a_deux_templates(db, make_type_document, drive_simule)
    ajoutee = _referentiel(db, ("signature", "dates.signature", "date"))["signature"]
    drive_simule.erreur = erreur_http(503)

    reponse = _choisir(client, entetes_manage, type_document, *type_document.balises, ajoutee)

    assert reponse.status_code == 200, reponse.text


def test_adm03_google_indisponible_au_retrait_d_une_balise_repond_502_sans_rien_retirer(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    type_document = _type_a_deux_templates(db, make_type_document, drive_simule)
    gardees = [b for b in type_document.balises if b.cle != "titre"]
    drive_simule.erreur = erreur_http(503)

    reponse = _choisir(client, entetes_manage, type_document, *gardees)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "drive"
    db.expire_all()
    assert len(db.get(TypeDocument, type_document.id).balises) == 3


def test_adm03_une_demande_invalide_est_refusee_avant_toute_lecture_des_templates(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """`422` sur `balise_ids`, et non `502` : Google muet n'y change rien."""
    type_document = _type_a_deux_templates(db, make_type_document, drive_simule)
    drive_simule.erreur = erreur_http(503)

    reponse = client.put(
        f"{RACINE}/{type_document.id}/balises",
        headers=entetes_manage,
        json={"balise_ids": [999999]},
    )

    assert reponse.status_code == 422, reponse.text


def test_adm03_un_retrait_non_controle_est_refuse(
    make_type_document, drive_simule, db: Session, principal_manage
):
    """Une balise ajoutée au type par un autre membre pendant le contrôle n'a pas été
    cherchée dans les templates : son retrait est refusé, la sélection reste."""
    type_document = _type_a_deux_templates(db, make_type_document, drive_simule)
    gardees = [b.id for b in type_document.balises if b.cle != "titre"]

    with pytest.raises(AppError) as refus:
        types_document.remplacer_balises(
            db,
            type_document_id=type_document.id,
            balise_ids=gardees,
            principal=principal_manage,
            retraits_controles=set(),
        )

    assert refus.value.details["raison"] == "selection_changee"
    assert not MOTIF_INTERDIT.search(refus.value.message)


def test_adm03_une_balise_otee_du_template_se_voit_et_se_retire_aussitot(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """Le cache de l'analyse se règle sur la révision Docs, à jour dès l'enregistrement — pas
    sur la version Drive, publiée plusieurs minutes plus tard : la comparaison et le contrôle du
    retrait voient aussitôt la balise que l'admin vient d'ôter du template."""
    type_document = make_type_document(code="CX")
    template = drive_simule.deposer_template(
        "Modèle", racine=RACINE_DRIVE, texte="{{numero}} {{titre}}"
    )
    type_document.template_drive_file_id = template
    db.commit()
    rattacher_balise(db, type_document, "numero", "etude.numero")
    titre = rattacher_balise(db, type_document, "titre", "etude.titre")
    db.commit()

    def cles() -> list[str]:
        reponse = client.get(
            f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage
        )
        return [cle["cle"] for cle in reponse.json()["cles"]]

    assert cles() == ["numero", "titre"]
    drive_simule.textes[template] = "{{titre}}"

    assert cles() == ["titre"]
    reponse = _choisir(client, entetes_manage, type_document, titre)

    assert reponse.status_code == 200, reponse.text


def test_adm03_un_template_disparu_ne_retient_aucune_balise(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """Un template à la corbeille ne se génère plus : ce qu'il écrit ne compte pas."""
    type_document = make_type_document(code="CX")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Ancien", racine=RACINE_DRIVE, texte="{{numero}}", corbeille=True
    )
    db.commit()
    rattacher_balise(db, type_document, "numero", "etude.numero")
    db.commit()

    reponse = _choisir(client, entetes_manage, type_document)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == []


# --- Droits (AUTH-02) -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("methode", "gabarit", "options"),
    [
        ("POST", RACINE, {"json": _creation()}),
        ("PATCH", f"{RACINE}/{{id}}", {"json": {"archive": True}}),
        ("DELETE", f"{RACINE}/{{id}}", {}),
        ("PUT", f"{RACINE}/{{id}}/balises", {"json": {"balise_ids": []}}),
        ("PUT", f"{RACINE}/{{id}}/avenants", {"json": {"accepte_avenants": True}}),
    ],
    ids=["creation", "modification", "suppression", "balises", "avenants"],
)
def test_adm03_un_read_ne_modifie_pas_le_referentiel(
    client, entetes_read, make_type_document, db: Session, methode, gabarit, options
):
    """AUTH-02 : un `read` n'administre pas le référentiel — refus sans aucune écriture."""
    type_document = make_type_document(code="CX")

    reponse = client.request(
        methode, gabarit.format(id=type_document.id), headers=entetes_read, **options
    )

    assert reponse.status_code == 403, reponse.text
    assert list(evenements_audit(db)) == []


# --- Modifications refusées (ADM-03, MET-16) --------------------------------------------


@pytest.mark.parametrize("champ", ["libelle", "famille", "role_destinataire", "archive"])
def test_adm03_vider_un_champ_obligatoire_est_refuse_en_422(
    client, entetes_manage, make_type_document, db: Session, champ: str
):
    """`null` sur un champ obligatoire ne veut rien dire : refus du contrat, pas un 500 de la
    base. Seul le template se détache par `null` (testé plus haut)."""
    type_document = make_type_document(code="CX")

    reponse = client.patch(
        f"{RACINE}/{type_document.id}", headers=entetes_manage, json={champ: None}
    )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "validation_error"
    assert corps["details"]["errors"][0]["loc"] == ["body", champ]
    assert evenements_audit(db, action="type.modification") == []


def test_met16_la_famille_d_un_type_qui_a_des_documents_ne_change_pas(
    client, entetes_manage, make_type_document, make_document, db: Session
):
    """MET-16 : un type libre intervenant passé `contractuel` garderait l'intervenant de ses
    documents — les documents déjà classés deviendraient incohérents avec sa cible."""
    type_document = make_type_document(code="MI", famille="intervenant")
    make_document(type_document=type_document, hubspot_contact_id="C-1")

    reponse = client.patch(
        f"{RACINE}/{type_document.id}", headers=entetes_manage, json={"famille": "contractuel"}
    )

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "famille_type_utilise"
    assert corps["details"]["nb_documents"] == 1
    assert evenements_audit(db, action="type.modification") == []


def test_adm03_la_famille_d_un_type_sans_document_change(
    client, entetes_manage, make_type_document
):
    """Sans document classé, rien ne dépend encore de la famille : le changement passe."""
    type_document = make_type_document(code="NT", famille="contractuel")

    reponse = client.patch(
        f"{RACINE}/{type_document.id}", headers=entetes_manage, json={"famille": "commercial"}
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["famille"] == "commercial"


@pytest.mark.parametrize(
    "source",
    ["intervenant.nom", "hubspot.intervenant.firstname"],
    ids=["donnee_preparee", "propriete_du_portail"],
)
def test_adm03_une_balise_d_intervenant_est_refusee_hors_de_la_famille_intervenant(
    client, entetes_manage, make_type_document, db: Session, source: str
):
    """Refus à l'enregistrement : sur une CE, une balise qui désigne l'intervenant — donnée
    préparée ou propriété de son contact — échouerait à chaque génération (GEN-07)."""
    type_document = make_type_document(code="CX", famille="contractuel")
    balises = _referentiel(
        db, ("numero", "etude.numero", "texte"), ("nom_intervenant", source, "texte")
    )

    reponse = _choisir(
        client, entetes_manage, type_document, balises["numero"], balises["nom_intervenant"]
    )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["errors"][0]["loc"] == ["body", "balise_ids"]
    assert corps["details"]["errors"][0]["type"] == "balises_hors_famille"
    assert "nom_intervenant" in corps["message"]
    db.expire_all()
    assert db.get(TypeDocument, type_document.id).balises == []
    assert evenements_audit(db, action="type.modification") == []


def test_adm03_un_type_intervenant_ne_sort_pas_de_sa_famille_avec_ses_balises(
    client, entetes_manage, make_type_document, db: Session
):
    """Symétrique : un type libre intervenant qui porte une balise d'intervenant ne passe pas
    `contractuel` — il cesserait de désigner un intervenant."""
    type_document = make_type_document(code="MI", famille="intervenant")
    balises = _referentiel(db, ("nom_intervenant", "intervenant.nom", "texte"))
    ecriture = _choisir(client, entetes_manage, type_document, balises["nom_intervenant"])
    assert ecriture.status_code == 200, ecriture.text

    reponse = client.patch(
        f"{RACINE}/{type_document.id}", headers=entetes_manage, json={"famille": "contractuel"}
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "balises_hors_famille"
    assert erreur(reponse)["details"]["balises"] == ["nom_intervenant"]


def _avenant_de(db: Session, make_type_document):
    """Un type libre d'avenant `AV` qui complète un type libre `CO` recevant des avenants."""
    parent = make_type_document(code="CO", accepte_avenants=True)
    avenant = make_type_document(code="AV")
    avenant.types_parents = [parent]
    db.commit()
    return parent, avenant


def test_adm03_une_information_d_avenant_est_refusee_hors_d_un_type_d_avenant(
    client, entetes_manage, make_type_document, db: Session
):
    """Le rang de l'avenant, le document qu'il complète : ces informations n'existent que sur un
    avenant. Sur la CE, la balise qui les lit est refusée dès le rattachement, plutôt qu'à
    chaque génération."""
    ce, _ = _avenant_de(db, make_type_document)
    balises = _referentiel(db, ("rang", "avenant.numero", "texte"))

    reponse = _choisir(client, entetes_manage, ce, balises["rang"])

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["errors"][0]["loc"] == ["body", "balise_ids"]
    assert corps["details"]["errors"][0]["type"] == "balises_hors_avenant"
    assert "rang" in corps["message"]
    db.expire_all()
    assert db.get(TypeDocument, ce.id).balises == []


def test_adm03_une_information_d_avenant_se_rattache_a_un_type_d_avenant(
    client, entetes_manage, make_type_document, db: Session
):
    _, avenant = _avenant_de(db, make_type_document)
    balises = _referentiel(db, ("rang", "avenant.numero", "texte"))

    reponse = _choisir(client, entetes_manage, avenant, balises["rang"])

    assert reponse.status_code == 200, reponse.text
    assert [balise["cle"] for balise in reponse.json()] == ["rang"]


def test_adm03_un_avenant_ne_cesse_pas_d_en_etre_un_avec_ses_informations_d_avenant(
    client, entetes_manage, make_type_document, db: Session
):
    """Symétrique : l'AV qui imprime son rang ne redevient pas un type ordinaire."""
    _, avenant = _avenant_de(db, make_type_document)
    balises = _referentiel(db, ("rang", "avenant.numero", "texte"))
    assert _choisir(client, entetes_manage, avenant, balises["rang"]).status_code == 200

    reponse = client.put(
        f"{RACINE}/{avenant.id}/avenants",
        headers=entetes_manage,
        json={"accepte_avenants": False, "types_parents_ids": [], "types_avenant_ids": []},
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "balises_hors_avenant"
    assert erreur(reponse)["details"]["avenants"] == {"AV": ["rang"]}
    db.expire_all()
    assert [parent.code for parent in db.get(TypeDocument, avenant.id).types_parents] == ["CO"]


@pytest.mark.parametrize(
    "corps",
    [
        {"accepte_avenants": True, "types_parents_ids": [], "types_avenant_ids": []},
        {"accepte_avenants": False, "types_parents_ids": [], "types_avenant_ids": []},
    ],
    ids=["avenant_retire", "plus_d_avenants"],
)
def test_adm03_le_type_d_origine_ne_lache_pas_un_avenant_avec_ses_informations_d_avenant(
    client, entetes_manage, make_type_document, db: Session, corps
):
    """Même règle vue de la CE : décocher son seul avenant AV le ferait cesser d'en être un."""
    ce, avenant = _avenant_de(db, make_type_document)
    balises = _referentiel(db, ("rang", "avenant.numero", "texte"))
    assert _choisir(client, entetes_manage, avenant, balises["rang"]).status_code == 200

    reponse = client.put(f"{RACINE}/{ce.id}/avenants", headers=entetes_manage, json=corps)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "balises_hors_avenant"
    assert erreur(reponse)["details"]["avenants"] == {"AV": ["rang"]}
    db.expire_all()
    assert [parent.code for parent in db.get(TypeDocument, avenant.id).types_parents] == ["CO"]


def test_adm03_le_type_d_origine_lache_un_avenant_qui_en_complete_un_autre(
    client, entetes_manage, make_type_document, db: Session
):
    """AV complète aussi un second type : retiré du premier, il reste un avenant et garde sa
    balise."""
    ce, avenant = _avenant_de(db, make_type_document)
    cc = make_type_document(code="CP", accepte_avenants=True)
    avenant.types_parents = [ce, cc]
    db.commit()
    balises = _referentiel(db, ("rang", "avenant.numero", "texte"))
    assert _choisir(client, entetes_manage, avenant, balises["rang"]).status_code == 200

    reponse = client.put(
        f"{RACINE}/{ce.id}/avenants",
        headers=entetes_manage,
        json={"accepte_avenants": True, "types_parents_ids": [], "types_avenant_ids": []},
    )

    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert [parent.code for parent in db.get(TypeDocument, avenant.id).types_parents] == ["CP"]


def test_adm03_supprimer_le_type_d_origine_ne_laisse_pas_un_avenant_orphelin_de_ses_informations(
    client, entetes_manage, make_type_document, db: Session
):
    """Le type d'origine est ici un type libre : un type de référence ne se supprime pas."""
    origine, avenant = _avenant_de(db, make_type_document)
    balises = _referentiel(db, ("rang", "avenant.numero", "texte"))
    assert _choisir(client, entetes_manage, avenant, balises["rang"]).status_code == 200

    reponse = client.delete(f"{RACINE}/{origine.id}", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "balises_hors_avenant"
    assert erreur(reponse)["details"]["avenants"] == {"AV": ["rang"]}
    db.expire_all()
    assert db.get(TypeDocument, origine.id) is not None


# --- Types de référence (MET-04 amendée, §15.19) ----------------------------------------


def test_met04_un_type_de_reference_ne_se_supprime_pas(
    client, entetes_manage, types_reference, db: Session
):
    """Un type de référence s'archive, mais ne se supprime pas — même sans document."""
    ce = types_reference["CE"]

    reponse = client.delete(f"{RACINE}/{ce.id}", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "type_reference"
    assert "Archivez" in corps["message"]
    assert not MOTIF_INTERDIT.search(corps["message"])
    db.expire_all()
    assert db.get(TypeDocument, ce.id) is not None
    assert evenements_audit(db) == []


def test_un_message_nomme_le_type_par_son_code_affiche(client, entetes_manage, types_reference):
    """§15.29 : le membre lit « BC RE », jamais le code compact « BCRE »."""
    reponse = client.delete(f"{RACINE}/{types_reference['BCRE'].id}", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["message"].startswith("« BC RE » est un type de référence")


def test_met04_un_type_de_reference_s_archive(client, entetes_manage, types_reference):
    reponse = client.patch(
        f"{RACINE}/{types_reference['NDA'].id}", headers=entetes_manage, json={"archive": True}
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["archive"] is True


def test_met04_la_famille_d_un_type_de_reference_ne_change_pas(
    client, entetes_manage, types_reference, db: Session
):
    """Sa nature fixe sa famille et sa cible : un RM passé `contractuel` ne désignerait plus
    d'intervenant, même sans aucun document."""
    rm = types_reference["RM"]

    reponse = client.patch(
        f"{RACINE}/{rm.id}", headers=entetes_manage, json={"famille": "contractuel"}
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "famille_type_reference"
    db.expire_all()
    assert db.get(TypeDocument, rm.id).famille == "intervenant"
    assert evenements_audit(db) == []


def test_met05_libelle_et_destinataire_d_un_type_de_reference_se_reglent(
    client, entetes_manage, types_reference
):
    """Ce que l'admin règle sur un type de référence : libellé et rôle destinataire (MET-05) ;
    la famille renvoyée inchangée par le formulaire passe."""
    pc = types_reference["PC"]

    reponse = client.patch(
        f"{RACINE}/{pc.id}",
        headers=entetes_manage,
        json={"libelle": "Proposition", "role_destinataire": "signataire", "famille": "commercial"},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["libelle"] == "Proposition"
    assert reponse.json()["role_destinataire"] == "signataire"


@pytest.mark.parametrize("code", ["PC", " rm ", "CEAV"])
def test_met04_le_code_d_une_nature_est_refuse_a_un_type_libre(
    client, entetes_manage, db: Session, code: str
):
    """Le code d'une nature appartient à son type de référence, même absent de la base."""
    reponse = client.post(RACINE, headers=entetes_manage, json=_creation(code=code))

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "code_reserve"
    assert corps["details"]["code"] == code.strip().upper()
    assert not MOTIF_INTERDIT.search(corps["message"])
    assert db.query(TypeDocument).count() == 0


@pytest.mark.parametrize("code", ["X", "TROPLONG", "C-R", "C R", "CRÉ", "C_R"])
def test_adm03_le_code_d_un_type_libre_a_2_a_6_lettres_ou_chiffres(
    client, entetes_manage, db: Session, code: str
):
    """§15.29 : le code entre tel quel dans les références (`3732/CR`) et les noms de fichier —
    2 à 6 lettres ou chiffres, sans espace ni tiret ; refusé avec un message rédigé."""
    reponse = client.post(RACINE, headers=entetes_manage, json=_creation(code=code))

    assert reponse.status_code == 422, reponse.text
    (detail,) = erreur(reponse)["details"]["errors"]
    assert (detail["loc"][-1], detail["type"]) == ("code", "code_invalide")
    assert detail["msg"].startswith("Le code compte de 2 à 6 caractères")
    assert db.query(TypeDocument).count() == 0


@pytest.mark.parametrize(
    ("code", "enregistre"), [("cr", "CR"), (" X12 ", "X12"), ("ABC123", "ABC123")]
)
def test_adm03_un_code_libre_valide_est_mis_en_majuscules(
    client, entetes_manage, code: str, enregistre: str
):
    """« cr » et « CR » désigneraient deux types que l'unicité laisserait passer."""
    reponse = client.post(RACINE, headers=entetes_manage, json=_creation(code=code))

    assert reponse.status_code == 201, reponse.text
    assert (reponse.json()["code"], reponse.json()["code_affiche"]) == (enregistre, enregistre)


def test_met04_le_referentiel_sert_nature_et_cible(client, entetes_manage, types_reference):
    """Un type de référence porte sa nature ; la cible vient d'elle, ou de la famille d'un type
    libre : un RM désigne un intervenant, un PVFR un livrable, une facture rien."""
    libre = client.post(
        RACINE, headers=entetes_manage, json=_creation(code="MI", famille="intervenant")
    ).json()
    facture = client.post(
        RACINE, headers=entetes_manage, json=_creation(code="FA", famille="tresorerie")
    ).json()

    corps = {ligne["code"]: ligne for ligne in client.get(RACINE, headers=entetes_manage).json()}

    assert len(corps) == 19
    assert (corps["RM"]["nature"], corps["RM"]["reference"], corps["RM"]["cible"]) == (
        "RM",
        True,
        "intervenant",
    )
    assert corps["PVFR"]["cible"] == "livrable"
    assert corps["CE"]["cible"] == "etude"
    assert (libre["nature"], libre["reference"], libre["cible"]) == (None, False, "intervenant")
    assert (facture["reference"], facture["cible"]) == (False, "etude")


# --- Template selon le contrat (MET-04 amendée, ADM-03) ----------------------------------


def test_met04_un_template_par_type_de_contrat_s_associe_et_se_retire(
    client, entetes_manage, types_reference, drive_simule, db: Session
):
    """Un template propre aux études sous BC, en plus de celui du type : vérifié dans le Drive
    comme lui, journalisé comme lui, retiré par `null`."""
    rm = types_reference["RM"]
    template_bc = drive_simule.deposer_template("RM sous BC", racine=RACINE_DRIVE)

    associe = client.patch(
        f"{RACINE}/{rm.id}", headers=entetes_manage, json={"templates_contrat": {"BC": template_bc}}
    )

    assert associe.status_code == 200, associe.text
    assert associe.json()["templates_contrat"] == {"BC": template_bc}
    assert associe.json()["template_drive_file_id"] is None
    # Un template par contrat suffit à rendre le type générable — pour une étude sous BC.
    assert associe.json()["generable"] is True
    assert [appel["fileId"] for appel in drive_simule.parametres("get")] == [template_bc]
    (entree,) = evenements_audit(db, action="type.modification")
    assert entree.details["champs_modifies"] == ["templates_contrat.BC"]

    inchange = client.patch(
        f"{RACINE}/{rm.id}",
        headers=entetes_manage,
        json={"libelle": "RM", "templates_contrat": {"BC": template_bc}},
    )
    assert inchange.status_code == 200, inchange.text
    assert len(drive_simule.parametres("get")) == 1

    retire = client.patch(
        f"{RACINE}/{rm.id}", headers=entetes_manage, json={"templates_contrat": {"BC": None}}
    )

    assert retire.status_code == 200, retire.text
    assert retire.json()["templates_contrat"] == {}
    assert retire.json()["generable"] is False
    dernier = evenements_audit(db, action="type.modification")[-1]
    assert dernier.details["champs_modifies"] == ["templates_contrat.BC"]


def test_met04_un_template_par_contrat_inutilisable_est_refuse_sur_son_champ(
    client, entetes_manage, types_reference, drive_simule, db: Session
):
    reponse = client.patch(
        f"{RACINE}/{types_reference['RM'].id}",
        headers=entetes_manage,
        json={"templates_contrat": {"CC": "IDENTIFIANT-INVENTE"}},
    )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["errors"][0]["loc"] == ["body", "templates_contrat.CC"]
    assert corps["details"]["errors"][0]["type"] == "template_introuvable"
    assert evenements_audit(db) == []


@pytest.mark.parametrize("corps", [{"templates_contrat": {"XX": "T"}}, {"templates_contrat": None}])
def test_met04_un_type_de_contrat_inconnu_ou_nul_est_refuse(
    client, entetes_manage, types_reference, corps
):
    reponse = client.patch(
        f"{RACINE}/{types_reference['RM'].id}", headers=entetes_manage, json=corps
    )

    assert reponse.status_code == 422, reponse.text


@pytest.mark.parametrize("champ", ["template_drive_file_id", "templates_contrat.BC"])
def test_15_59_l_autre_document_ne_recoit_pas_de_template_et_ne_se_genere_pas(
    client, entetes_manage, type_reference, drive_simule, champ: str
):
    """§15.59 : l'autre document ne fait que s'importer — ni template, ni génération."""
    autre = type_reference("AUTRE")
    template = drive_simule.deposer_template("Modèle", racine=RACINE_DRIVE)
    corps = (
        {"template_drive_file_id": template}
        if champ == "template_drive_file_id"
        else {"templates_contrat": {"BC": template}}
    )

    reponse = client.patch(f"{RACINE}/{autre.id}", headers=entetes_manage, json=corps)

    assert reponse.status_code == 422, reponse.text
    erreur_champ = erreur(reponse)["details"]["errors"][0]
    assert (erreur_champ["loc"], erreur_champ["type"]) == (
        ["body", champ],
        "template_type_non_generable",
    )
    servi = client.get(f"{RACINE}/{autre.id}", headers=entetes_manage).json()
    assert (servi["hors_categorie"], servi["generable"], servi["famille"]) == (
        True,
        False,
        "autre",
    )


def test_15_59_l_autre_document_n_emploie_aucune_balise(
    client, entetes_manage, db: Session, type_reference
):
    """§15.59 : l'autre document ne se génère pas, aucune balise ne s'y rattache."""
    autre = type_reference("AUTRE")
    balise = rattacher_balise(db, type_reference("CE"), "numero", "etude.numero")

    reponse = client.put(
        f"{RACINE}/{autre.id}/balises", headers=entetes_manage, json={"balise_ids": [balise.id]}
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "balises_hors_categorie"
    db.expire_all()
    assert db.get(TypeDocument, autre.id).balises == []


def test_met04_un_type_jamais_genere_ne_recoit_pas_de_template_par_contrat(
    client, entetes_manage, make_type_document, drive_simule
):
    facture = make_type_document(code="FA", famille=constants.FAMILLE_TRESORERIE)

    reponse = client.patch(
        f"{RACINE}/{facture.id}",
        headers=entetes_manage,
        json={"templates_contrat": {"BC": drive_simule.deposer_template("F", racine=RACINE_DRIVE)}},
    )

    assert reponse.status_code == 422, reponse.text
    erreur_champ = erreur(reponse)["details"]["errors"][0]
    assert erreur_champ["loc"] == ["body", "templates_contrat.BC"]
    assert erreur_champ["type"] == "template_type_non_generable"
    assert drive_simule.parametres("get") == []
