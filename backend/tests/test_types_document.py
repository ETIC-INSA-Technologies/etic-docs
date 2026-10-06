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
from app.models import Balise, TypeDocument, TypeDocumentBalise
from app.schemas.type_document import FamilleDocument, RoleMetier
from tests import VARIABLES
from tests.aides import erreur, evenements_audit, rattacher_balise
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
    make_type_document(code="CE", libelle="Convention d'étude")

    reponse = client.get(RACINE, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    # Tri par code : l'ordre de création ne doit pas transparaître dans la liste.
    assert [ligne["code"] for ligne in corps] == ["CE", "FA"]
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
    make_type_document(code="CE")

    def codes(**params: Any) -> list[str]:
        reponse = client.get(RACINE, params=params, headers=entetes_manage)
        return [ligne["code"] for ligne in reponse.json()]

    assert codes() == ["CE", "OLD"]
    assert codes(archive=False) == ["CE"]
    assert codes(archive=True) == ["OLD"]


def test_adm03_le_referentiel_dit_quels_types_se_generent(
    client, entetes_manage, make_type_document, db: Session
):
    """`generable` : la règle de la génération (`types_document.est_proposable`), servie pour
    que l'écran ne la recopie pas — non archivé, pas une facture, doté d'un template."""
    for code, famille, archive, template in (
        ("CE", "contractuel", False, "T-CE"),
        ("NDA", "contractuel", False, None),
        ("OLD", "contractuel", True, "T-OLD"),
        ("FA", constants.FAMILLE_TRESORERIE, False, "T-FA"),
    ):
        make_type_document(code=code, famille=famille, archive=archive)
        db.query(TypeDocument).filter_by(code=code).update({"template_drive_file_id": template})
    db.commit()

    reponse = client.get(RACINE, headers=entetes_manage)

    assert {ligne["code"]: ligne["generable"] for ligne in reponse.json()} == {
        "CE": True,
        "FA": False,
        "NDA": False,
        "OLD": False,
    }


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
    ce = make_type_document(code="CE", accepte_avenants=True)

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
    nda = make_type_document(code="NDA")

    reponse = client.post(
        RACINE, headers=entetes_manage, json=_creation(types_parents_ids=[nda.id])
    )

    assert reponse.status_code == 422, reponse.text
    assert db.query(TypeDocument).filter_by(code="NT").one_or_none() is None
    assert list(evenements_audit(db, action="type.modification")) == []


def test_adm03_le_code_est_normalise_avant_enregistrement(client, entetes_manage):
    """« ce » et « CE » désigneraient deux types que l'unicité laisserait passer."""
    reponse = client.post(RACINE, headers=entetes_manage, json=_creation(code=" ce "))

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["code"] == "CE"


def test_adm03_un_code_deja_pris_repond_409(client, entetes_manage, make_type_document):
    """Une valeur déjà prise est un conflit explicite, jamais une erreur interne."""
    make_type_document(code="CE")

    reponse = client.post(RACINE, headers=entetes_manage, json=_creation(code="CE"))

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "conflict"
    assert corps["details"]["code"] == "CE"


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
    type_document = make_type_document(code="CE", libelle="Convention", famille="contractuel")

    reponse = client.patch(
        f"{RACINE}/{type_document.id}",
        headers=entetes_manage,
        json={"libelle": "Convention d'étude"},
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["libelle"] == "Convention d'étude"
    assert corps["famille"] == "contractuel"
    assert corps["code"] == "CE"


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
    }
    assert corps[1]["type_libelle"] == "Google Slides"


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
    type_document = make_type_document(code="CE")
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


@pytest.mark.parametrize(
    ("preparer", "raison"),
    [
        pytest.param(lambda drive: "IDENTIFIANT-INVENTE", "template_introuvable", id="inconnu"),
        pytest.param(
            lambda drive: drive.deposer_template("Ancien", racine=RACINE_DRIVE, corbeille=True),
            "template_a_la_corbeille",
            id="corbeille",
        ),
        pytest.param(
            lambda drive: drive.ajouter_fichier(
                "Hors Templates", parents=(drive.dossier(RACINE_DRIVE, "Etudes"),)
            ),
            "template_hors_dossier_templates",
            id="hors_templates",
        ),
        pytest.param(
            lambda drive: drive.dossier(drive.dossier(RACINE_DRIVE, "Templates"), "Archives"),
            "template_n_est_pas_un_fichier",
            id="dossier",
        ),
        pytest.param(
            lambda drive: drive.deposer_template(
                "Modèle scanné", racine=RACINE_DRIVE, mime_type="application/pdf"
            ),
            "template_non_remplissable",
            id="ni_docs_ni_slides",
        ),
    ],
)
@pytest.mark.parametrize("operation", ["creation", "modification"])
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
        type_document = make_type_document(code="CE")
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
    type_document = make_type_document(code="CE")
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
    type_document = make_type_document(code="CE")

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
    type_document = make_type_document(code="CE")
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
    type_document = make_type_document(code="CE")

    reponse = client.patch(f"{RACINE}/{type_document.id}", headers=entetes_manage, json={})

    assert reponse.status_code == 400
    assert erreur(reponse)["code"] == "invalid_request"


def test_adm03_le_code_n_est_pas_modifiable(client, entetes_manage, make_type_document):
    """Changer un code romprait la lecture des documents déjà classés (`extra="forbid"`)."""
    type_document = make_type_document(code="CE")

    reponse = client.patch(
        f"{RACINE}/{type_document.id}", headers=entetes_manage, json={"code": "XX"}
    )

    assert reponse.status_code == 422, reponse.text


# --- Balises (ADM-03, §8.3) -------------------------------------------------------------


def _referentiel(db: Session, *definitions: tuple[str, str, str]) -> dict[str, Balise]:
    """Balises du référentiel, rattachées à aucun type : `(clé, source, format)`."""
    balises = {
        cle: Balise(cle=cle, source=source, format=format_) for cle, source, format_ in definitions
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
    type_document = make_type_document(code="CE")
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
    type_document = make_type_document(code="CE")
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
    type_document = make_type_document(code="CE")
    balises = _referentiel(db, ("numero", "etude.numero", "texte"))

    reponse = _choisir(client, entetes_manage, type_document, balises["numero"], balises["numero"])

    assert reponse.status_code == 200, reponse.text
    assert [balise["cle"] for balise in reponse.json()] == ["numero"]


def test_adm03_une_balise_inconnue_est_refusee_sans_rien_ecrire(
    client, entetes_manage, make_type_document, db: Session
):
    """Une balise supprimée entre le chargement de l'écran et l'enregistrement : refus sur le
    champ, et la sélection précédente reste entière."""
    type_document = make_type_document(code="CE")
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


def test_adm03_les_balises_du_template_sont_confrontees_au_referentiel(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """L'écran propose d'ajouter d'un geste ce que le template porte : chaque clé du texte, une
    fois, dans son ordre, avec la balise du référentiel qui la porte — ce que le type en emploie,
    l'écran le lit sur le type. Rien n'est écrit."""
    type_document = make_type_document(code="CE")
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
    }
    assert drive_simule.parametres("copy") == []
    assert list(evenements_audit(db)) == []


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
    type_document = make_type_document(code="CE")
    type_document.template_drive_file_id = preparer(drive_simule)
    db.commit()

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == raison
    assert not MOTIF_INTERDIT.search(corps["message"])


def test_adm03_google_indisponible_a_la_lecture_du_template_repond_502(
    client, entetes_manage, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    type_document = make_type_document(code="CE")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle", racine=RACINE_DRIVE, texte="{{numero}}"
    )
    db.commit()
    drive_simule.erreur = erreur_http(503)

    reponse = client.get(f"{RACINE}/{type_document.id}/balises-template", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "drive"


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
    type_document = make_type_document(code="CE")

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
    type_document = make_type_document(code="CE")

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
    """MET-16 : un RM passé `contractuel` garderait son intervenant, une CE passée
    `intervenant` n'en aurait pas — les documents déjà classés deviendraient incohérents."""
    type_document = make_type_document(code="RM", famille="intervenant")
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
    type_document = make_type_document(code="CE", famille="contractuel")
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
    """Symétrique : un RM qui porte une balise d'intervenant ne passe pas `contractuel`."""
    type_document = make_type_document(code="RM", famille="intervenant")
    balises = _referentiel(db, ("nom_intervenant", "intervenant.nom", "texte"))
    ecriture = _choisir(client, entetes_manage, type_document, balises["nom_intervenant"])
    assert ecriture.status_code == 200, ecriture.text

    reponse = client.patch(
        f"{RACINE}/{type_document.id}", headers=entetes_manage, json={"famille": "contractuel"}
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "balises_hors_famille"
    assert erreur(reponse)["details"]["balises"] == ["nom_intervenant"]


def _avenant_de(db: Session, make_type_document, parent_code: str = "CE"):
    """Un type d'avenant `AV` qui complète un type `parent_code` recevant des avenants."""
    parent = make_type_document(code=parent_code, accepte_avenants=True)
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
    assert [parent.code for parent in db.get(TypeDocument, avenant.id).types_parents] == ["CE"]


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
    assert [parent.code for parent in db.get(TypeDocument, avenant.id).types_parents] == ["CE"]


def test_adm03_le_type_d_origine_lache_un_avenant_qui_en_complete_un_autre(
    client, entetes_manage, make_type_document, db: Session
):
    """AV complète aussi la CC : retiré de la CE, il reste un avenant et garde sa balise."""
    ce, avenant = _avenant_de(db, make_type_document)
    cc = make_type_document(code="CC", accepte_avenants=True)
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
    assert [parent.code for parent in db.get(TypeDocument, avenant.id).types_parents] == ["CC"]


def test_adm03_supprimer_le_type_d_origine_ne_laisse_pas_un_avenant_orphelin_de_ses_informations(
    client, entetes_manage, make_type_document, db: Session
):
    ce, avenant = _avenant_de(db, make_type_document)
    balises = _referentiel(db, ("rang", "avenant.numero", "texte"))
    assert _choisir(client, entetes_manage, avenant, balises["rang"]).status_code == 200

    reponse = client.delete(f"{RACINE}/{ce.id}", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "balises_hors_avenant"
    assert erreur(reponse)["details"]["avenants"] == {"AV": ["rang"]}
    db.expire_all()
    assert db.get(TypeDocument, ce.id) is not None
