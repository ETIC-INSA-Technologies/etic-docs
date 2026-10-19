"""Génération des documents — GEN-03 à GEN-08, MET-16, NFR-06 (cahier §5.5).

Ce fichier suit le **scénario de recette du Lot 2** (§13.4), étapes 5 à 8 : fixer la rétribution,
générer la proposition commerciale, la convention d'étude puis le récapitulatif de mission d'un
intervenant, exporter un PDF, se faire refuser une génération à données manquantes, et régénérer
un document signé en confirmant.

Rien n'est simulé de ce qui nous appartient : le service parle au **vrai** client Drive et au
**vrai** client Docs/Slides, posés sur les services Google simulés de `tests/faux_drive.py`.
HubSpot et l'annuaire sont mockés au niveau HTTP (`respx`). Ce qui est vérifié est donc le
comportement de bout en bout — dossier Drive, texte réellement remplacé dans le document,
lignes en base, entrées d'audit —, jamais une doublure de notre code.

**NFR-06** a sa propre section : chaque étape *après* la copie du template est mise en échec, et
le test vérifie qu'il ne reste **ni fichier orphelin ni ligne partielle**. C'est là que se juge
la génération : un échec silencieux y laisserait une convention à trous dans le dossier d'une
étude.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import Document
from app.services import audit
from tests import VARIABLES
from tests.aides import (
    appels,
    erreur,
    evenements_audit,
    lectures_associations_contacts,
    lectures_transaction,
    rattacher_balise,
)
from tests.conftest import CHEMIN_CARTE_CONTEXTE
from tests.faux_drive import MIME_PRESENTATION, erreur_http, requete_en_panne

RACINE = "/api/v1/generation"
SIMULATION = f"{RACINE}/simulation"
RETRIBUTION = f"{RACINE}/retribution"
DOCUMENTS = "/api/v1/documents"

CHEMIN_CARTE_GENERATION = "/api/v1/carte/generation"
CHEMIN_CARTE_SIMULATION = "/api/v1/carte/generation/simulation"
CHEMIN_CARTE_RETRIBUTION = "/api/v1/carte/generation/retribution"
CHEMIN_CARTE_PDF = "/api/v1/carte/documents/pdf"

#: Racine de l'arborescence Drive dans la suite : le Drive partagé lui-même, faute de
#: `GOOGLE_DRIVE_ROOT_FOLDER_ID` (voir `DriveClient.__init__`).
RACINE_DRIVE = VARIABLES["GOOGLE_SHARED_DRIVE_ID"]

#: L'intervenant et le signataire de l'étude de test. Les libellés sont ceux que HubSpot sert :
#: « Signataire » est le signataire des documents légaux, « Client.e » serait le client
#: (MET-03, §5.2) — la traduction est exercée, pas court-circuitée.
INTERVENANT = "C-INTERVENANT"
SIGNATAIRE = "C-SIGNATAIRE"

#: Données personnelles de l'intervenant, sous les **noms internes** que GEN-07 lit
#: (`contexte_etude.PROPRIETES_CONTACT_GENERATION`) : MET-18 ne se vérifie que sur des valeurs
#: qui ont réellement traversé le contexte.
DONNEES_PERSONNELLES: dict[str, str] = {
    "civilite": "Madame",
    "adresse": "12 rue des Études",
    "code_postal": "69100",
    "date_of_birth": "2004-03-07",
    "nationalite": "française",
    "n__de_securite_social": "2040369123456",
}

CONTACTS: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (
    (
        INTERVENANT,
        ("Intervenant.e",),
        {
            "firstname": "Jeanne",
            "lastname": "Martin",
            "email": "jeanne.martin@etic.test",
            **DONNEES_PERSONNELLES,
        },
    ),
    (SIGNATAIRE, ("Signataire",), {"firstname": "Paul", "lastname": "Durand"}),
)


@pytest.fixture(autouse=True)
def _sources(
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    docs_slides_simule,
) -> None:
    """Sources externes d'une génération : MET-10 la refuse si HubSpot ne répond pas.

    L'intervenant et le signataire sont associés à la transaction : la resynchronisation les
    porte dans le bloc Personnes du JSON, ce dont MET-16 a besoin pour accepter un RM.

    `docs_slides_simule` est autouse ici parce que **toute** génération lit le texte de son
    template (GEN-04) : sans lui, chaque test partirait chercher les vraies API Google. Il tire
    `drive_simule` avec lui, que les tests continuent de demander explicitement quand ils
    l'inspectent.
    """
    transaction_hubspot(proprietes={"date_de_signature": "2026-09-01"})
    contacts_hubspot(CONTACTS)
    entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
    officiers_annuaire()


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


def _erreur(reponse, statut: int) -> dict[str, Any]:
    """Enveloppe d'erreur d'une réponse **et** son code HTTP, en un seul appel lisible."""
    assert reponse.status_code == statut, reponse.text
    return erreur(reponse)


def _statut(reponse, statut: int) -> bool:
    """Vrai si la réponse est bien l'erreur attendue — `assert _statut(…)` reste lisible."""
    _erreur(reponse, statut)
    return True


@pytest.fixture
def type_ce(db: Session, make_type_document, drive_simule):
    """Une convention d'étude, template Google Docs à une balise résoluble."""
    type_document = make_type_document(code="CE", libelle="Convention d'étude")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle CE", racine=RACINE_DRIVE, texte="Convention de l'étude {{numero}}."
    )
    db.commit()
    rattacher_balise(db, type_document, "numero", "etude.numero")
    return type_document


@pytest.fixture
def type_pc(db: Session, make_type_document, drive_simule):
    """Une proposition commerciale (famille commerciale) : elle ouvre la fenêtre de rétribution."""
    type_document = make_type_document(
        code="PC",
        libelle="Proposition commerciale",
        famille="commercial",
        role_destinataire="client",
    )
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle PC",
        racine=RACINE_DRIVE,
        texte="Proposition {{numero}}",
        mime_type=MIME_PRESENTATION,
    )
    db.commit()
    rattacher_balise(db, type_document, "numero", "etude.numero")
    return type_document


@pytest.fixture
def type_rm(db: Session, make_type_document, drive_simule):
    """Un récapitulatif de mission : document intervenant, et il **utilise la rétribution**."""
    type_document = make_type_document(
        code="RM",
        libelle="Récapitulatif de mission",
        famille="intervenant",
        role_destinataire="intervenant",
    )
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle RM",
        racine=RACINE_DRIVE,
        texte="Mission de {{qui}} — rétribution {{taux}}.",
    )
    db.commit()
    rattacher_balise(db, type_document, "qui", "intervenant.nom_complet")
    rattacher_balise(db, type_document, "taux", "intervenant.taux_retribution")
    return type_document


def _type_avenant(db: Session, make_type_document, drive_simule, *, code, famille, parent):
    """Un type d'avenant doté d'un template, lié au type qu'il complète, qui en reçoit
    (§15.14, §15.15)."""
    parent.accepte_avenants = True
    type_document = make_type_document(
        code=code,
        libelle=f"Avenant {code}",
        famille=famille,
        role_destinataire="intervenant" if famille == "intervenant" else "signataire",
    )
    type_document.template_drive_file_id = drive_simule.deposer_template(
        f"Modèle {code}", racine=RACINE_DRIVE, texte="Avenant {{rang}}."
    )
    type_document.types_parents = [parent]
    db.commit()
    rattacher_balise(db, type_document, "rang", "avenant.numero")
    return type_document


@pytest.fixture
def type_av(db: Session, make_type_document, drive_simule, type_ce):
    """L'avenant à la convention d'étude (AV → CE)."""
    return _type_avenant(
        db, make_type_document, drive_simule, code="AV", famille="contractuel", parent=type_ce
    )


@pytest.fixture
def type_arm(db: Session, make_type_document, drive_simule, type_rm):
    """L'avenant au récapitulatif de mission (ARM → RM)."""
    return _type_avenant(
        db, make_type_document, drive_simule, code="ARM", famille="intervenant", parent=type_rm
    )


def _generer(client, entetes, etude, type_document, **champs):
    corps = {"etude_id": etude.id, "type_document_id": type_document.id, **champs}
    return client.post(RACINE, headers=entetes, json=corps)


def _simuler(client, entetes, etude, type_document, **champs):
    corps = {"etude_id": etude.id, "type_document_id": type_document.id, **champs}
    return client.post(SIMULATION, headers=entetes, json=corps)


def _fixer_retribution(client, entetes, etude, taux_pourcent: int, contact: str = INTERVENANT):
    return client.post(
        RETRIBUTION,
        headers=entetes,
        json={
            "etude_id": etude.id,
            "taux": [{"hubspot_contact_id": contact, "taux_pourcent": taux_pourcent}],
            "confirmation": True,
        },
    )


def _a_la_corbeille(drive_simule, file_id: str) -> bool:
    """Le fichier est-il à la corbeille du Drive ? (`create` n'y pose pas la clé)."""
    fichier = drive_simule._fichier(file_id)
    assert fichier is not None, f"fichier absent du Drive simulé : {file_id}"
    return bool(fichier.get("trashed"))


def _dossiers_crees(drive_simule) -> list[str]:
    return [
        appel["body"]["name"]
        for appel in drive_simule.parametres("create")
        if appel["body"].get("mimeType", "").endswith("folder")
    ]


# --- GEN-03 — le chemin complet ---------------------------------------------------------


def test_gen03_le_document_apparait_dans_le_dossier_de_l_etude_au_statut_brouillon(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """Le critère d'acceptation de GEN-03, mot pour mot : « un Google Doc aux balises remplies
    apparaît dans le dossier de l'étude […] au statut `brouillon` »."""
    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["statut"] == "brouillon"
    assert corps["origine"] == "genere"
    assert corps["nom_fichier"] == "0421 - CE - Convention d'étude"
    assert corps["type_code"] == "CE"
    assert corps["etude_numero"] == "0421"
    assert corps["lien_pdf"] is None

    # Dans le dossier de l'étude (INT-03), et nulle part ailleurs.
    assert _dossiers_crees(drive_simule) == ["Etudes", "0421 - CE"]
    copie = drive_simule._fichier(corps["drive_file_id"])
    assert copie["parents"] == [
        drive_simule.dossier(drive_simule.dossier(RACINE_DRIVE, "Etudes"), "0421 - CE")
    ]

    # Balises réellement remplacées dans le document — pas seulement « l'appel a été fait ».
    assert docs_slides_simule.texte(corps["drive_file_id"]) == "Convention de l'étude 0421."
    # Le template, lui, reste intact : il appartient aux membres (ADM-03).
    assert "{{numero}}" in drive_simule.textes[type_ce.template_drive_file_id]


def test_gen03_la_generation_est_journalisee(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """NFR-04 : une entrée `document.generation` nommant le choix fait (ici, une création)."""
    corps = _generer(client, entetes_manage, etude, type_ce).json()

    entrees = evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)
    assert len(entrees) == 1
    details = entrees[0].details
    assert details["choix"] == "creation"
    assert details["type_code"] == "CE"
    assert details["drive_file_id"] == corps["drive_file_id"]
    assert details["template_drive_file_id"] == type_ce.template_drive_file_id


def test_gen03_le_document_genere_apparait_dans_l_explorateur_et_dans_la_carte(
    client,
    entetes_manage,
    requete_carte,
    make_liaison,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
):
    """Les deux surfaces de lecture le voient (ADM-01, HUB-01), au statut `brouillon`."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    _generer(client, entetes_manage, etude, type_ce)

    explorateur = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()
    assert [ligne["origine"] for ligne in explorateur["items"]] == ["genere"]

    carte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_manage
    ).json()
    assert [ligne["type_code"] for ligne in carte["documents"]["contractuels"]] == ["CE"]
    assert carte["documents"]["contractuels"][0]["origine"] == "genere"


def test_gen03_un_type_sans_template_est_refuse_avant_toute_copie(
    client, entetes_manage, etude, make_type_document, drive_simule
):
    """« un type non archivé **doté d'un template** » : sans template, rien n'est copié."""
    type_document = make_type_document(code="NDA", libelle="Accord de confidentialité")

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert _erreur(reponse, 409)["details"]["raison"] == "template_absent"
    assert drive_simule.parametres("copy") == []


def test_gen03_un_type_archive_est_refuse(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    type_ce.archive = True
    db.commit()

    assert _statut(_generer(client, entetes_manage, etude, type_ce), 400)
    assert drive_simule.parametres("copy") == []


def test_gen03_un_template_disparu_du_drive_est_refuse_avant_la_copie(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    """Un membre a supprimé le template : la configuration du type est en cause, pas la requête."""
    type_ce.template_drive_file_id = "TEMPLATE-INVENTE"
    db.commit()

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 409)["details"]["raison"] == "template_introuvable"
    assert drive_simule.parametres("copy") == []


def test_gen03_un_template_non_remplissable_est_refuse_avant_la_copie(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    """Un PDF déposé dans `Templates` n'est ni un Docs ni un Slides : il ne se remplit pas."""
    type_ce.template_drive_file_id = drive_simule.deposer_template(
        "Modèle.pdf", racine=RACINE_DRIVE, mime_type="application/pdf"
    )
    db.commit()

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 409)["details"]["raison"] == "template_non_remplissable"
    assert drive_simule.parametres("copy") == []


def test_gen03_un_template_a_la_corbeille_est_refuse_avant_la_copie(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    """Un fichier à la corbeille reste lisible par son identifiant, mais n'est plus utilisable.

    Le rattachement le refuse déjà (`types_document.verifier_template`) et l'écran des types le
    donne pour disparu : la génération doit dire la même chose, sinon elle copie un template que
    l'administrateur croit détaché.
    """
    drive_simule._fichier(type_ce.template_drive_file_id)["trashed"] = True

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 409)["details"]["raison"] == "template_introuvable"
    assert drive_simule.parametres("copy") == []


def test_gen03_une_balise_ecrite_avec_des_espaces_est_remplacee(
    client, entetes_manage, etude, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """`{{ numero }}` : le relevé tolère les espaces, la recherche de Google non.

    La clé étant celle du référentiel, GEN-04 laissait passer, et `replaceAllText` ne trouvait
    pas la forme canonique `{{numero}}` : le document contractuel partait avec son `{{…}}` en
    clair. Le remplacement vise désormais la forme **telle qu'elle est écrite**.
    """
    type_document = make_type_document(code="CE", libelle="Convention d'étude")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle CE", racine=RACINE_DRIVE, texte="Convention de l'étude {{ numero }}."
    )
    db.commit()
    rattacher_balise(db, type_document, "numero", "etude.numero")

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    genere = reponse.json()["drive_file_id"]
    assert docs_slides_simule.texte(genere) == "Convention de l'étude 0421."
    assert "{{" not in docs_slides_simule.texte(genere)


def test_gen03_une_balise_que_le_remplacement_ne_trouve_pas_refuse_et_ne_laisse_rien(
    client, entetes_manage, etude, make_type_document, drive_simule, docs_slides_simule, db: Session
):
    """Google a coupé la balise en deux fragments de mise en forme : elle n'est pas remplacée.

    Le relevé recolle les fragments (`integrations/docs_slides.texte`), le remplacement non. Un
    journal ne suffit pas : le document porterait son `{{…}}` dans une pièce contractuelle. La
    génération est refusée et la copie part à la corbeille (NFR-06).
    """
    type_document = make_type_document(code="CE", libelle="Convention d'étude")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle CE", racine=RACINE_DRIVE, texte="Convention de l'étude {{ numero }}."
    )
    db.commit()
    rattacher_balise(db, type_document, "numero", "etude.numero")
    docs_slides_simule.insaisissables.add("{{ numero }}")

    reponse = _generer(client, entetes_manage, etude, type_document)

    corps = _erreur(reponse, 409)
    assert corps["details"]["raison"] == "balise_non_remplacee"
    assert corps["details"]["balises"] == ["{{ numero }}"]
    # La copie a bien eu lieu — le refus vient d'après — et elle ne reste pas sur le Drive.
    assert len(drive_simule.parametres("copy")) == 1
    assert _a_la_corbeille(drive_simule, _copie_du_template(drive_simule)) is True
    # Aucune ligne référencée : la transaction a été annulée (NFR-06).
    assert db.query(Document).count() == 0


def test_gen03_une_balise_canonique_coupee_par_la_mise_en_forme_refuse_et_ne_laisse_rien(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """Le cas courant de la balise coupée : `{{numero}}`, écrite d'un trait, une lettre en gras.

    Le relevé recolle les fragments et trouve `numero` ; `replaceAllText` ne trouve pas
    `{{numero}}`. Le refus ne couvrait que les formes espacées : la forme canonique tombait
    dans le simple journal des balises « absentes », et la convention partait avec son
    `{{numero}}` en clair.
    """
    docs_slides_simule.insaisissables.add("{{numero}}")

    reponse = _generer(client, entetes_manage, etude, type_ce)

    corps = _erreur(reponse, 409)
    assert corps["details"]["raison"] == "balise_non_remplacee"
    assert corps["details"]["balises"] == ["{{numero}}"]
    assert _a_la_corbeille(drive_simule, _copie_du_template(drive_simule)) is True
    assert db.query(Document).count() == 0


def test_gen03_une_balise_declaree_et_absente_du_template_se_journalise_par_cle(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session, caplog
):
    """Une balise déclarée que le template ne porte pas ne refuse rien : elle se journalise,
    **par sa clé**. La balise du template, elle, n'y figure pas, même écrite avec des espaces."""
    import logging

    drive_simule.textes[type_ce.template_drive_file_id] = "Convention {{ numero }}."
    rattacher_balise(db, type_ce, "contrat", "etude.type_contrat")
    caplog.set_level(logging.INFO, logger="app.services.generation")

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    journal = [r for r in caplog.records if r.getMessage().startswith("balises déclarées")]
    assert [r.balises for r in journal] == [["contrat"]]


def test_gen03_un_read_et_un_write_ne_generent_rien_depuis_l_admin(
    client, entetes_read, entetes_write, etude, type_ce, drive_simule
):
    """ADM-06 : la génération depuis l'admin est réservée à `eticdocs.manage` (AUTH-08)."""
    for entetes in (entetes_read, entetes_write):
        assert _statut(_generer(client, entetes, etude, type_ce), 403)
    assert drive_simule.parametres("copy") == []


def test_met10_hubspot_indisponible_refuse_la_generation_sans_rien_copier(
    client, entetes_manage, etude, type_ce, drive_simule, transaction_hubspot
):
    """MET-10 : « HubSpot simulé indisponible → action refusée, aucune écriture »."""
    transaction_hubspot(statut_http=503)

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 502)["details"]["service"] == "hubspot"
    assert drive_simule.parametres("copy") == []


def test_gen03_une_facture_ne_se_genere_jamais(
    client,
    entetes_manage,
    requete_carte,
    liaison_carte,
    entetes_write,
    etude,
    make_type_document,
    drive_simule,
    db: Session,
):
    """§3.3 : « ETIC Docs ne génère aucune facture ».

    Un template rattaché par erreur à une facture ne la rend ni proposée à la carte, ni
    générable.
    """
    code = "FA"
    type_document = make_type_document(code=code, libelle="Non générable", famille="tresorerie")
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle", racine=RACINE_DRIVE, texte="{{numero}}"
    )
    db.commit()

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert _erreur(reponse, 409)["details"]["raison"] == "type_non_generable"
    assert drive_simule.parametres("copy") == []
    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    assert code not in [t["code"] for t in contexte["types_generables"]]


def test_met10_un_refus_apres_la_resynchronisation_la_conserve(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    """Le JSON rafraîchi et son entrée d'audit survivent à **tout** refus qui suit (MET-09) —
    pas seulement aux données manquantes : ici, un template disparu du Drive."""
    type_ce.template_drive_file_id = "TEMPLATE-INVENTE"
    db.commit()

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 409)["details"]["raison"] == "template_introuvable"
    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION)


def test_met10_hubspot_muet_apres_la_resynchronisation_refuse_en_502(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session, monkeypatch
):
    """HubSpot répondait à la resynchronisation, plus à l'agrégation du contexte : c'est une
    panne (`502`), pas une liste de données à renseigner — et rien n'est copié."""
    from app.services import contexte_etude

    vrai_agreger = contexte_etude.agreger

    async def _agreger_sans_hubspot(*args: Any, **kw: Any):
        contexte = await vrai_agreger(*args, **kw)
        return contexte.model_copy(update={"sources_indisponibles": ["hubspot"]})

    monkeypatch.setattr(contexte_etude, "agreger", _agreger_sans_hubspot)

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 502)["details"]["service"] == "hubspot"
    assert drive_simule.parametres("copy") == []
    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION)


def test_met10_la_generation_resynchronise_le_json_avant_de_produire(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """« une génération sur une transaction modifiée dans HubSpot produit un document à jour »."""
    _generer(client, entetes_manage, etude, type_ce)

    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION)


def test_met10_la_generation_ne_lit_la_transaction_qu_une_fois(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, respx_router
):
    """Le contexte (GEN-01) reprend la transaction et les associations de contacts que la
    resynchronisation vient de lire."""
    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    assert lectures_transaction(respx_router, "DEAL-0421") == 1
    assert lectures_associations_contacts(respx_router, "DEAL-0421") == 1


# --- MET-16 — documents intervenants ----------------------------------------------------


def test_met16_un_rm_est_depose_dans_le_dossier_de_son_intervenant(
    client, entetes_manage, etude, type_rm, drive_simule, docs_slides_simule
):
    """INT-03 : `…/0421 - CE/Intervenants/Jeanne Martin`, et le RM porte son identité (GEN-07)."""
    _fixer_retribution(client, entetes_manage, etude, 55)

    reponse = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["hubspot_contact_id"] == INTERVENANT
    assert _dossiers_crees(drive_simule) == ["Etudes", "0421 - CE", "Intervenants", "Jeanne Martin"]
    assert (
        docs_slides_simule.texte(corps["drive_file_id"])
        == "Mission de Jeanne Martin — rétribution 55\u00a0%."
    )


def test_met16_un_rm_sans_intervenant_est_refuse(
    client, entetes_manage, etude, type_rm, drive_simule
):
    """« import ou génération d'un RM sans intervenant […] → refus explicite »."""
    reponse = _generer(client, entetes_manage, etude, type_rm)

    corps = _erreur(reponse, 422)
    assert corps["details"]["errors"][0]["type"] == "intervenant_obligatoire"
    assert drive_simule.parametres("copy") == []


def test_met16_un_intervenant_sans_nom_est_annonce_par_l_apercu(
    client,
    entetes_manage,
    etude,
    make_type_document,
    contacts_hubspot,
    drive_simule,
    db: Session,
):
    """Sans prénom ni nom, aucun dossier Drive n'est possible (INT-03) — et l'aperçu le dit.

    Le constat ne vivait que dans le dépôt du fichier, donc **après** l'aperçu : la carte
    affichait un document générable, puis un refus au clic. C'est exactement ce que la
    préparation partagée entre l'aperçu et l'écriture existe pour empêcher.

    Le type n'a volontairement **aucune balise de nom** : sans quoi le nom manquerait déjà par
    sa balise, et le test passerait sans rien prouver.
    """
    contacts_hubspot(
        (
            (INTERVENANT, ("Intervenant.e",), {"firstname": "", "lastname": ""}),
            (SIGNATAIRE, ("Signataire",), {"firstname": "Paul", "lastname": "Durand"}),
        )
    )
    type_document = make_type_document(
        code="RM",
        libelle="Récapitulatif de mission",
        famille="intervenant",
        role_destinataire="intervenant",
    )
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle RM", racine=RACINE_DRIVE, texte="Mission sur l'étude {{numero}}."
    )
    db.commit()
    rattacher_balise(db, type_document, "numero", "etude.numero")

    apercu = _simuler(client, entetes_manage, etude, type_document, hubspot_contact_id=INTERVENANT)

    assert apercu.status_code == 200, apercu.text
    corps = apercu.json()
    assert corps["generation_possible"] is False
    manquante = next(
        donnee for donnee in corps["donnees_manquantes"] if donnee["cle"] == "intervenant.dossier"
    )
    assert manquante["origine"] == "hubspot"
    assert "complétez sa fiche" in manquante["message"]

    # Et la génération refuse pour la même raison, avant toute copie.
    reponse = _generer(client, entetes_manage, etude, type_document, hubspot_contact_id=INTERVENANT)
    assert _erreur(reponse, 409)["details"]["raison"] == "donnees_manquantes"
    assert drive_simule.parametres("copy") == []


def test_met16_un_rm_pour_un_contact_qui_n_est_pas_intervenant_est_refuse(
    client, entetes_manage, etude, type_rm, drive_simule
):
    """« […] ou pour un contact qui n'est pas intervenant de l'étude → refus explicite »."""
    reponse = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=SIGNATAIRE)

    corps = _erreur(reponse, 422)
    assert corps["details"]["errors"][0]["type"] == "intervenant_hors_etude"
    assert drive_simule.parametres("copy") == []


def test_met16_un_intervenant_sur_un_document_d_etude_est_refuse(
    client, entetes_manage, etude, type_ce, drive_simule
):
    """« Un document d'une autre famille ne désigne aucun intervenant. »"""
    reponse = _generer(client, entetes_manage, etude, type_ce, hubspot_contact_id=INTERVENANT)

    assert _erreur(reponse, 422)["details"]["errors"][0]["type"] == "intervenant_non_attendu"
    assert drive_simule.parametres("copy") == []


def test_met16_le_rm_apparait_sous_son_intervenant_dans_la_carte(
    client,
    entetes_manage,
    requete_carte,
    make_liaison,
    etude,
    type_rm,
    drive_simule,
    docs_slides_simule,
):
    """« un RM apparaît sous son intervenant dans la carte et dans l'admin » (HUB-03, HUB-09)."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    _fixer_retribution(client, entetes_manage, etude, 55)
    _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)

    carte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_manage
    ).json()

    intervenants = {ligne["hubspot_contact_id"]: ligne for ligne in carte["intervenants"]}
    assert [d["type_code"] for d in intervenants[INTERVENANT]["documents"]] == ["RM"]
    # Et nulle part dans les sections d'étude (HUB-01) : un RM n'y est pas un document d'étude.
    assert carte["documents"]["contractuels"] == []


def test_nfr05_aucune_donnee_personnelle_de_l_intervenant_n_entre_en_base(
    client,
    entetes_manage,
    etude,
    make_type_document,
    drive_simule,
    docs_slides_simule,
    db: Session,
    caplog,
):
    """MET-18 : « aucune donnée personnelle n'apparaît en base après une génération ».

    Les données cherchées **traversent** le contexte : le template les imprime toutes, et le
    test vérifie d'abord qu'elles sont bien dans le document — sans quoi leur absence en base
    serait garantie par construction. Puis qu'elles ne sont nulle part ailleurs : ni dans la
    ligne du document, ni dans le JSON d'étude, ni dans l'audit, ni dans les journaux.
    """
    import logging

    from app.models import EtudeJson

    type_document = make_type_document(
        code="RM",
        libelle="Récapitulatif de mission",
        famille="intervenant",
        role_destinataire="intervenant",
    )
    sources = {
        "qui": "intervenant.nom_complet",
        "civilite": "intervenant.civilite",
        "adresse": "intervenant.adresse",
        "cp": "intervenant.code_postal",
        "naissance": "intervenant.date_naissance",
        "nationalite": "intervenant.nationalite",
        "nss": "intervenant.numero_securite_sociale",
    }
    type_document.template_drive_file_id = drive_simule.deposer_template(
        "Modèle RM",
        racine=RACINE_DRIVE,
        texte=" ".join(f"{{{{{cle}}}}}" for cle in sources),
    )
    db.commit()
    for cle, source in sources.items():
        rattacher_balise(db, type_document, cle, source)

    caplog.set_level(logging.DEBUG)
    corps = _generer(
        client, entetes_manage, etude, type_document, hubspot_contact_id=INTERVENANT
    ).json()

    interdits = ("Jeanne", "Martin", *DONNEES_PERSONNELLES.values())
    texte = docs_slides_simule.texte(corps["drive_file_id"])
    assert [mot for mot in interdits if mot not in texte] == [], "le document porte l'identité"

    document = db.get(Document, corps["id"])
    valeurs = [str(valeur) for valeur in document.__dict__.values()]
    valeurs += [str(ligne.payload) for ligne in db.query(EtudeJson).all()]
    valeurs += [str(entree.details) for entree in evenements_audit(db)]
    valeurs += [
        f"{enregistrement.getMessage()} {enregistrement.__dict__}"
        for enregistrement in caplog.records
    ]
    assert not [mot for mot in interdits if any(mot in valeur for valeur in valeurs)]


# --- GEN-04 — données manquantes --------------------------------------------------------


def test_gen04_une_balise_a_la_source_perimee_refuse_la_generation_et_dit_ou_corriger(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    """Étape 7 du scénario §13.4, depuis que toute balise a une source (§15.15) : une source
    que le code ne connaît plus — catalogue retouché depuis l'enregistrement — refuse la
    génération en la nommant, et aucun fichier n'est créé."""
    rattacher_balise(db, type_ce, "a_configurer", "ancien.chemin")

    reponse = _generer(client, entetes_manage, etude, type_ce)

    details = _erreur(reponse, 409)["details"]
    assert details["raison"] == "donnees_manquantes"
    manquante = next(d for d in details["donnees_manquantes"] if d["cle"] == "a_configurer")
    assert manquante["origine"] == "configuration"
    assert manquante["source"] == "ancien.chemin"
    assert "dans les balises" in manquante["message"]
    assert drive_simule.parametres("copy") == []


def test_gen04_une_propriete_hubspot_vide_est_une_donnee_manquante_d_origine_hubspot(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session, transaction_hubspot
):
    """« template contenant une balise dont la source est vide → refus listant cette donnée et
    sa provenance » — ici la date de signature, qui se corrige dans HubSpot."""
    transaction_hubspot(proprietes={"date_de_signature": ""})
    rattacher_balise(db, type_ce, "signature", "dates.signature", "date")

    details = _erreur(_generer(client, entetes_manage, etude, type_ce), 409)["details"]

    manquante = next(d for d in details["donnees_manquantes"] if d["cle"] == "signature")
    assert manquante["origine"] == "hubspot"
    assert manquante["origine_libelle"]
    assert drive_simule.parametres("copy") == []


def test_gen04_une_balise_du_template_que_le_referentiel_ignore_refuse_la_generation(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """Un `{{…}}` laissé dans un template contractuel ne doit pas survivre à la génération.

    Le texte du **template** est relevé avant la copie : la balise inconnue est une donnée
    manquante d'origine `configuration`, pas un trou dans une convention signée.
    """
    drive_simule.textes[type_ce.template_drive_file_id] += " Signé par {{oubliee}}."

    details = _erreur(_generer(client, entetes_manage, etude, type_ce), 409)["details"]

    assert [d["cle"] for d in details["donnees_manquantes"]] == ["oubliee"]
    assert drive_simule.parametres("copy") == []


def test_gen04_l_apercu_annonce_exactement_ce_que_la_generation_refuserait(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    """HUB-08 : « aperçu des données manquantes avant génération ». Rien n'est créé."""
    rattacher_balise(db, type_ce, "a_configurer", "ancien.chemin")

    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert apercu["generation_possible"] is False
    assert [d["cle"] for d in apercu["donnees_manquantes"]] == ["a_configurer"]
    assert apercu["nom_fichier"] == "0421 - CE - Convention d'étude"
    assert apercu["regeneration"] is None
    assert apercu["retribution"] is None
    assert drive_simule.parametres("copy") == []


def test_gen04_un_apercu_sans_manque_annonce_la_generation_possible(
    client, entetes_manage, etude, type_ce, drive_simule
):
    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert apercu["generation_possible"] is True
    assert apercu["donnees_manquantes"] == []
    assert drive_simule.parametres("copy") == []


# --- Propriétés du portail HubSpot désignées par les balises (§15.15) -------------------

#: Une propriété à liste de choix de la transaction, telle que le portail la définit.
MODE_DE_PAIEMENT: dict[str, Any] = {
    "name": "mode_de_paiement",
    "label": "Mode de paiement",
    "type": "enumeration",
    "options": [
        {"value": "virement", "label": "Virement bancaire"},
        {"value": "cheque", "label": "Chèque"},
    ],
}


@pytest.fixture
def ce_du_portail(db: Session, type_ce, drive_simule, lecture_groupee_hubspot):
    """La CE imprime une propriété de son entreprise et une liste de choix de sa transaction,
    lues sur le portail sous leur nom du portail."""
    drive_simule.textes[type_ce.template_drive_file_id] = (
        "Étude {{numero}} pour {{secteur}}, réglée par {{paiement}}."
    )
    rattacher_balise(db, type_ce, "secteur", "hubspot.entreprise.secteur_libre")
    rattacher_balise(db, type_ce, "paiement", "hubspot.transaction.mode_de_paiement")
    lecture_groupee_hubspot(
        "companies", {"E-1": {"secteur_libre": "Agroalimentaire", "capital": "10000"}}
    )
    lecture_groupee_hubspot("deals", {"DEAL-0421": {"mode_de_paiement": "virement;cheque"}})
    return type_ce


def _lectures_groupees(respx_router, objet: str) -> list[dict[str, Any]]:
    """Corps des lectures groupées d'un objet reçues par le HubSpot simulé, dans l'ordre."""
    import json

    return [
        json.loads(appel.request.content)
        for appel in respx_router.calls
        if appel.request.method == "POST"
        and appel.request.url.path == f"/crm/v3/objects/{objet}/batch/read"
    ]


def test_gen02_une_propriete_du_portail_se_remplit_de_bout_en_bout(
    client,
    entetes_manage,
    etude,
    ce_du_portail,
    docs_slides_simule,
    definitions_hubspot,
    respx_router,
    db: Session,
):
    """Le document imprime la valeur lue sur le portail — le **libellé** d'une option, jamais
    sa valeur interne — et HubSpot n'est interrogé que sur les propriétés que les balises
    désignent, de la seule transaction et de la seule entreprise de l'étude (NFR-05)."""
    definitions_hubspot("companies", {"name": "secteur_libre"})
    definitions_hubspot("deals", MODE_DE_PAIEMENT)

    reponse = _generer(client, entetes_manage, etude, ce_du_portail)

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == (
        "Étude 0421 pour Agroalimentaire, réglée par Virement bancaire, Chèque."
    )
    assert _lectures_groupees(respx_router, "companies") == [
        {"properties": ["secteur_libre"], "inputs": [{"id": "E-1"}]}
    ]
    assert _lectures_groupees(respx_router, "deals") == [
        {"properties": ["mode_de_paiement"], "inputs": [{"id": "DEAL-0421"}]}
    ]
    # Les contacts ne sont lus qu'une fois, par GEN-01 : aucune balise n'en désigne un.
    assert appels(respx_router, "POST", "/crm/v3/objects/contacts/batch/read") == 1
    # Rien de ce qui a été lu pour les balises n'est conservé (NFR-05).
    conserve = [str(entree.details) for entree in evenements_audit(db)]
    conserve.append(str(db.get(Document, reponse.json()["id"]).__dict__))
    assert not [texte for texte in conserve if "Agroalimentaire" in texte]


def test_gen02_des_options_illisibles_impriment_la_valeur_interne_sans_bloquer(
    client, entetes_manage, etude, ce_du_portail, docs_slides_simule, definitions_hubspot
):
    """Un accès refusé aux définitions (`403`) n'empêche pas de générer : la valeur interne
    s'imprime, comme HubSpot l'afficherait sans ses options."""
    definitions_hubspot("companies", statut_http=403)
    definitions_hubspot("deals", statut_http=403)

    reponse = _generer(client, entetes_manage, etude, ce_du_portail)

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).endswith(
        "réglée par virement;cheque."
    )


def test_nfr06_le_portail_muet_a_la_lecture_des_balises_refuse_sans_rien_copier(
    client, entetes_manage, etude, ce_du_portail, drive_simule, definitions_hubspot
):
    """Une panne de HubSpot n'est pas une donnée à renseigner : `502`, et aucune copie."""
    definitions_hubspot("companies", statut_http=503)
    definitions_hubspot("deals", MODE_DE_PAIEMENT)

    reponse = _generer(client, entetes_manage, etude, ce_du_portail)

    assert _erreur(reponse, 502)["details"]["service"] == "hubspot"
    assert drive_simule.parametres("copy") == []


def test_gen04_une_propriete_du_portail_vide_refuse_la_generation_en_la_nommant(
    client,
    entetes_manage,
    etude,
    ce_du_portail,
    drive_simule,
    definitions_hubspot,
    lecture_groupee_hubspot,
):
    """Une propriété que l'entreprise n'a pas renseignée se signale comme toute donnée manquante,
    dès l'aperçu."""
    definitions_hubspot("companies", {"name": "secteur_libre"})
    definitions_hubspot("deals", MODE_DE_PAIEMENT)
    # Même route que celle de la fixture : `respx` remplace sa réponse.
    lecture_groupee_hubspot("companies", {"E-1": {"secteur_libre": ""}})

    apercu = _simuler(client, entetes_manage, etude, ce_du_portail).json()

    (manquante,) = apercu["donnees_manquantes"]
    assert manquante["cle"] == "secteur"
    assert manquante["origine"] == "hubspot"
    assert manquante["source"] == "hubspot.entreprise.secteur_libre"
    assert drive_simule.parametres("copy") == []


def test_met18_une_propriete_de_l_intervenant_se_lit_sur_son_contact_sans_etre_conservee(
    client,
    entetes_manage,
    etude,
    type_rm,
    drive_simule,
    docs_slides_simule,
    definitions_hubspot,
    respx_router,
    db: Session,
):
    """Le contact du document, et lui seul : sa nationalité s'imprime, puis disparaît."""
    definitions_hubspot("contacts", {"name": "nationalite"})
    drive_simule.textes[type_rm.template_drive_file_id] += " Nationalité : {{nationalite}}."
    rattacher_balise(db, type_rm, "nationalite", "hubspot.intervenant.nationalite")
    _fixer_retribution(client, entetes_manage, etude, 55)

    reponse = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).endswith(
        "Nationalité : française."
    )
    (lecture,) = [
        corps
        for corps in _lectures_groupees(respx_router, "contacts")
        if corps["properties"] == ["nationalite"]
    ]
    assert lecture["inputs"] == [{"id": INTERVENANT}]
    assert not [entree for entree in evenements_audit(db) if "française" in str(entree.details)]


def test_nfr05_sans_balise_du_portail_la_generation_n_interroge_pas_hubspot_de_plus(
    client, entetes_manage, etude, type_ce, docs_slides_simule, respx_router
):
    """Les balises ordinaires ne coûtent aucun appel : ni définitions, ni lecture groupée de
    la transaction ou de l'entreprise, et les contacts ne sont lus qu'une fois (GEN-01)."""
    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    assert appels(respx_router, "GET", "/crm/v3/properties/") == 0
    assert appels(respx_router, "POST", "/crm/v3/objects/deals/batch/read") == 0
    assert appels(respx_router, "POST", "/crm/v3/objects/companies/batch/read") == 0
    assert appels(respx_router, "POST", "/crm/v3/objects/contacts/batch/read") == 1


# --- GEN-05 — export PDF ----------------------------------------------------------------


def test_gen05_l_export_cree_le_pdf_dans_le_meme_dossier_et_le_rattache(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """« l'action “Exporter en PDF” crée le PDF dans le même dossier » et à côté du document."""
    document = _generer(client, entetes_manage, etude, type_ce).json()

    reponse = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["pdf_drive_file_id"]
    assert corps["lien_pdf"].endswith(corps["pdf_drive_file_id"])
    pdf = drive_simule._fichier(corps["pdf_drive_file_id"])
    assert pdf["name"] == "0421 - CE - Convention d'étude.pdf"
    assert pdf["parents"] == drive_simule._fichier(document["drive_file_id"])["parents"]
    # Le PDF reflète le document rempli, pas le template.
    assert b"Convention de l'\xc3\xa9tude 0421." in drive_simule.contenus[pdf["id"]]
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_EXPORT_PDF)


def test_gen05_un_second_export_met_le_pdf_precedent_a_la_corbeille(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule
):
    """Drive tolère les homonymes : sans corbeille, le dossier accumulerait des PDF jumeaux."""
    document = _generer(client, entetes_manage, etude, type_ce).json()
    premier = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage).json()

    second = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage).json()

    assert second["pdf_drive_file_id"] != premier["pdf_drive_file_id"]
    assert _a_la_corbeille(drive_simule, premier["pdf_drive_file_id"]) is True
    assert _a_la_corbeille(drive_simule, second["pdf_drive_file_id"]) is False


def test_gen05_un_document_mis_a_la_corbeille_ne_produit_pas_de_pdf(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """Un membre a jeté le document à la corbeille du Drive : il reste lisible par son
    identifiant, mais déposer un PDF à côté le ferait vivre dans un dossier que personne ne
    regarde. Même refus qu'un fichier disparu."""
    document = _generer(client, entetes_manage, etude, type_ce).json()
    drive_simule._fichier(document["drive_file_id"])["trashed"] = True

    reponse = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage)

    assert _erreur(reponse, 409)["details"]["raison"] == "document_absent_du_drive"
    assert drive_simule.parametres("export_media") == []
    assert db.get(Document, document["id"]).pdf_drive_file_id is None


def test_gen05_un_document_importe_ne_s_exporte_pas(
    client, entetes_manage, etude, type_ce, make_document, drive_simule
):
    """Un `.docx` ou un PDF déposé par un membre n'est pas un document natif Google."""
    document = make_document(etude=etude, type_document=type_ce)

    reponse = client.post(f"{DOCUMENTS}/{document.id}/pdf", headers=entetes_manage)

    assert _erreur(reponse, 409)["details"]["raison"] == "export_impossible"
    assert drive_simule.parametres("export_media") == []


def test_gen05_un_document_disparu_du_drive_ne_produit_pas_de_pdf(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """NFR-06 : le fichier a été supprimé du Drive entre-temps. La référence en base ne désigne
    plus rien — un refus nommé, et non un `502` qui inviterait à réessayer."""
    document = _generer(client, entetes_manage, etude, type_ce).json()
    drive_simule.fichiers = [
        f for f in drive_simule.fichiers if f["id"] != document["drive_file_id"]
    ]

    reponse = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage)

    assert _erreur(reponse, 409)["details"]["raison"] == "document_absent_du_drive"
    assert db.get(Document, document["id"]).pdf_drive_file_id is None


# --- GEN-06 — régénération --------------------------------------------------------------


def test_gen06_regenerer_un_brouillon_le_remplace_et_met_l_ancien_a_la_corbeille(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """« régénération d'un brouillon → un seul document, le nouveau » ; l'ancien fichier part à
    la corbeille — récupérable, jamais supprimé définitivement (précision du 2026-09-26)."""
    premier = _generer(client, entetes_manage, etude, type_ce).json()

    second = _generer(client, entetes_manage, etude, type_ce).json()

    assert second["id"] == premier["id"], "le nouveau prend la place de l'ancien"
    assert second["drive_file_id"] != premier["drive_file_id"]
    assert _a_la_corbeille(drive_simule, premier["drive_file_id"]) is True
    assert _a_la_corbeille(drive_simule, second["drive_file_id"]) is False

    liste = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()
    assert liste["total"] == 1
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)[-1].details["choix"] == (
        "remplacement"
    )


def test_gen06_regenerer_oublie_le_pdf_du_brouillon_remplace(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule
):
    """Le PDF exporté ne reflète plus le document : il est oublié et mis à la corbeille."""
    document = _generer(client, entetes_manage, etude, type_ce).json()
    pdf = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage).json()

    regenere = _generer(client, entetes_manage, etude, type_ce).json()

    assert regenere["pdf_drive_file_id"] is None
    assert _a_la_corbeille(drive_simule, pdf["pdf_drive_file_id"]) is True


def test_gen06_un_brouillon_envoye_pendant_la_generation_n_est_pas_remplace(
    client,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    db: Session,
    monkeypatch,
):
    """Le brouillon passe à `envoye` **pendant** la copie : la régénération, décidée avant, ne
    doit ni réécrire sa ligne ni mettre à la corbeille le fichier réellement envoyé.

    Le passage à `envoye` est fait dans la transaction de la génération, juste avant le
    référencement : c'est ce que verrait l'`UPDATE` conditionnel si un `manage` l'avait validé
    entre-temps.
    """
    from sqlalchemy import update
    from sqlalchemy.orm import object_session

    from app.services import generation

    premier = _generer(client, entetes_manage, etude, type_ce).json()
    vrai_remplacements = generation._remplacements

    def _envoyer_pendant(preparation: Any) -> dict[str, str]:
        brouillon = preparation.regeneration.document
        object_session(brouillon).execute(
            update(Document).where(Document.id == brouillon.id).values(statut="envoye")
        )
        return vrai_remplacements(preparation)

    monkeypatch.setattr(generation, "_remplacements", _envoyer_pendant)

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 409)["details"]["raison"] == "brouillon_modifie"
    monkeypatch.undo()
    db.expire_all()
    assert db.get(Document, premier["id"]).drive_file_id == premier["drive_file_id"]
    assert _a_la_corbeille(drive_simule, premier["drive_file_id"]) is False
    assert _a_la_corbeille(drive_simule, _copie_du_template(drive_simule)) is True


def test_gen06_une_corbeille_en_echec_apres_le_commit_ne_fait_pas_echouer_la_generation(
    client,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    monkeypatch,
    caplog,
):
    """Le `commit` est passé, le brouillon est remplacé ; seule sa mise à la corbeille échoue.

    La génération a eu lieu : elle répond `201`, et l'ancien fichier, resté sur le Drive sans
    référence, est journalisé avec son identifiant pour être retrouvé (NFR-06, NFR-08).
    """
    import logging

    from app.integrations.base import IntegrationError
    from app.integrations.drive import DriveClient

    premier = _generer(client, entetes_manage, etude, type_ce).json()
    vrai_supprimer = DriveClient.supprimer

    async def _supprimer(self: Any, file_id: str) -> bool:
        if file_id == premier["drive_file_id"]:
            raise IntegrationError("drive", "http_503", "Drive indisponible")
        return await vrai_supprimer(self, file_id)

    monkeypatch.setattr(DriveClient, "supprimer", _supprimer)
    caplog.set_level(logging.ERROR, logger="app.services.generation")

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["drive_file_id"] != premier["drive_file_id"]
    assert _a_la_corbeille(drive_simule, premier["drive_file_id"]) is False
    journal = [r for r in caplog.records if "non mis à la corbeille" in r.getMessage()]
    assert [r.drive_file_id for r in journal] == [premier["drive_file_id"]]


def test_gen06_un_brouillon_importe_n_est_jamais_remplace(
    client, entetes_manage, etude, type_ce, make_document, drive_simule, docs_slides_simule
):
    """ETIC Docs ne met pas à la corbeille le fichier qu'un membre a déposé."""
    importe = make_document(etude=etude, type_document=type_ce, statut="brouillon")

    genere = _generer(client, entetes_manage, etude, type_ce).json()

    assert genere["id"] != importe.id
    liste = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()
    assert liste["total"] == 2


def test_gen06_regenerer_un_document_signe_exige_une_confirmation_suggerant_un_avenant(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule, db: Session
):
    """« régénération d'un document signé → confirmation proposant l'avenant » (AV pour une CE),
    lu dans les liens du référentiel (§15.14)."""
    document = _generer(client, entetes_manage, etude, type_ce).json()
    _passer_a(client, entetes_manage, document["id"], "envoye", "signe")
    drive_simule.appels.clear()

    reponse = _generer(client, entetes_manage, etude, type_ce)

    details = _erreur(reponse, 422)["details"]
    assert details["errors"][0]["type"] == "confirmation_requise"
    assert details["avenant"] == {"id": type_av.id, "code": "AV", "libelle": type_av.libelle}
    assert "avenant" in details["errors"][0]["msg"].lower()
    assert drive_simule.parametres("copy") == []


def test_gen06_apres_confirmation_l_ancien_est_conserve_et_un_nouveau_document_est_cree(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """« après confirmation, deux documents, l'ancien intact » ; chaque cas est journalisé."""
    signe = _generer(client, entetes_manage, etude, type_ce).json()
    _passer_a(client, entetes_manage, signe["id"], "envoye", "signe")

    nouveau = _generer(client, entetes_manage, etude, type_ce, confirmation=True).json()

    assert nouveau["id"] != signe["id"]
    assert nouveau["statut"] == "brouillon"
    ancien = db.get(Document, signe["id"])
    assert ancien.statut == "signe"
    assert ancien.drive_file_id == signe["drive_file_id"]
    assert _a_la_corbeille(drive_simule, signe["drive_file_id"]) is False
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)[-1].details["choix"] == (
        "nouveau"
    )


def test_gen06_l_avenant_suggere_pour_un_rm_est_un_arm(
    client, entetes_manage, etude, type_rm, type_arm, drive_simule, docs_slides_simule
):
    """« AV pour une CE ou un BC, ARM pour un RM »."""
    _fixer_retribution(client, entetes_manage, etude, 55)
    rm = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT).json()
    _passer_a(client, entetes_manage, rm["id"], "envoye", "signe")

    apercu = _simuler(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT).json()

    assert apercu["regeneration"]["issue"] == "confirmation"
    assert apercu["regeneration"]["confirmation_requise"] is True
    assert apercu["regeneration"]["avenant"]["code"] == "ARM"


def test_gen06_un_document_seulement_envoye_ne_suggere_pas_d_avenant(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule
):
    """Seul un document signé reçoit un avenant (§15.14) : envoyé, la confirmation reste due,
    sans suggestion."""
    ce = _generer(client, entetes_manage, etude, type_ce).json()
    _passer_a(client, entetes_manage, ce["id"], "envoye")

    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert apercu["regeneration"]["confirmation_requise"] is True
    assert apercu["regeneration"]["avenant"] is None


def test_gen06_un_document_intervenant_ne_regenere_que_celui_du_meme_intervenant(
    client,
    entetes_manage,
    etude,
    type_rm,
    drive_simule,
    docs_slides_simule,
    contacts_hubspot,
    db: Session,
):
    """« pour un document intervenant, de même intervenant » : le RM de Jeanne ne remplace pas
    celui de Paul."""
    autre = "C-AUTRE"
    contacts_hubspot(
        (
            *CONTACTS,
            (autre, ("Intervenant.e",), {"firstname": "Paul", "lastname": "Second"}),
        )
    )
    _fixer_retribution(client, entetes_manage, etude, 55)
    _fixer_retribution(client, entetes_manage, etude, 55, contact=autre)

    premier = _generer(
        client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT
    ).json()
    second = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=autre).json()

    assert second["id"] != premier["id"]
    assert _a_la_corbeille(drive_simule, premier["drive_file_id"]) is False


def test_gen06_l_apercu_annonce_le_remplacement_d_un_brouillon_sans_confirmation(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule
):
    _generer(client, entetes_manage, etude, type_ce)

    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert apercu["regeneration"]["issue"] == "remplacement"
    assert apercu["regeneration"]["confirmation_requise"] is False
    assert apercu["regeneration"]["avenant"] is None
    assert apercu["regeneration"]["document"]["statut"] == "brouillon"


def _passer_a(client, entetes, document_id: int, *statuts: str) -> None:
    """Fait suivre la machine à états au document (DATA-03) : `brouillon → envoye → signe`."""
    for statut in statuts:
        reponse = client.patch(
            f"{DOCUMENTS}/{document_id}/statut", headers=entetes, json={"statut": statut}
        )
        assert reponse.status_code == 200, reponse.text


# --- GEN-08 — rétribution ---------------------------------------------------------------


def test_gen08_la_generation_d_une_pc_ouvre_une_fenetre_avec_un_controle_par_intervenant(
    client, entetes_manage, etude, type_pc, drive_simule
):
    """« génération d'une PC → fenêtre avec un contrôle par intervenant », pré-remplie."""
    apercu = _simuler(client, entetes_manage, etude, type_pc).json()

    fenetre = apercu["retribution"]
    assert [ligne["hubspot_contact_id"] for ligne in fenetre["taux"]] == [INTERVENANT]
    assert fenetre["taux"][0]["taux_pourcent"] is None
    assert fenetre["pas_pourcent"] == 1
    assert (fenetre["seuil_usuel_min_pourcent"], fenetre["seuil_usuel_max_pourcent"]) == (50, 60)


def test_gen03_une_presentation_google_slides_se_genere_de_bout_en_bout(
    client, entetes_manage, etude, type_pc, drive_simule, docs_slides_simule
):
    """Le chemin Slides complet : copie, remplissage par l'API Slides, référencement."""
    reponse = _generer(client, entetes_manage, etude, type_pc)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert docs_slides_simule.texte(corps["drive_file_id"]) == "Proposition 0421"
    assert drive_simule._fichier(corps["drive_file_id"])["mimeType"] == MIME_PRESENTATION
    assert drive_simule.parametres("batchUpdate.presentationId")
    assert not drive_simule.parametres("batchUpdate.documentId")


def test_gen08_un_type_hors_famille_commerciale_n_ouvre_pas_la_fenetre(
    client, entetes_manage, etude, type_ce, drive_simule
):
    assert _simuler(client, entetes_manage, etude, type_ce).json()["retribution"] is None


def test_gen08_un_taux_de_45_pourcent_est_accepte_et_signale_comme_inhabituel(
    client, entetes_manage, etude, db: Session
):
    """« 45 % → avertissement, génération possible » : le serveur accepte et journalise."""
    reponse = _fixer_retribution(client, entetes_manage, etude, 45)

    assert reponse.status_code == 200, reponse.text
    fenetre = reponse.json()
    assert fenetre["taux"][0]["taux_pourcent"] == 45
    assert fenetre["taux"][0]["inhabituel"] is True
    assert fenetre["message_inhabituel"]
    entree = evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)[-1]
    assert entree.details["inhabituels"] == [INTERVENANT]
    assert entree.details["taux_pourcent"] == {INTERVENANT: 45}


def test_gen08_un_taux_usuel_n_est_pas_signale(client, entetes_manage, etude, db: Session):
    fenetre = _fixer_retribution(client, entetes_manage, etude, 55).json()

    assert fenetre["taux"][0]["inhabituel"] is False
    assert (
        evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)[-1].details[
            "inhabituels"
        ]
        == []
    )


def test_gen08_les_taux_confirmes_sont_ecrits_dans_le_json_et_prerempllis_ensuite(
    client, entetes_manage, etude, type_pc, drive_simule
):
    """« taux enregistrés et pré-remplis à la génération suivante » (§5.4.1, bloc Personnes)."""
    _fixer_retribution(client, entetes_manage, etude, 55)

    json_etude = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert json_etude["payload"]["personnes"]["intervenants"][0]["taux_retribution"] == 0.55

    apercu = _simuler(client, entetes_manage, etude, type_pc).json()
    assert apercu["retribution"]["taux"][0]["taux_pourcent"] == 55


def test_gen08_sans_confirmation_rien_n_est_enregistre(client, entetes_manage, etude, db: Session):
    """Même parcours que l'édition du JSON (MET-17) : simulation, puis confirmation explicite."""
    reponse = client.post(
        RETRIBUTION,
        headers=entetes_manage,
        json={
            "etude_id": etude.id,
            "taux": [{"hubspot_contact_id": INTERVENANT, "taux_pourcent": 55}],
        },
    )

    assert _erreur(reponse, 422)["details"]["errors"][0]["type"] == "confirmation_requise"
    assert not evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)


def test_gen08_un_taux_pour_un_contact_qui_n_est_pas_intervenant_est_refuse(
    client, entetes_manage, etude, db: Session
):
    reponse = _fixer_retribution(client, entetes_manage, etude, 55, contact=SIGNATAIRE)

    assert _erreur(reponse, 422)["details"]["errors"][0]["type"] == "intervenant_hors_etude"
    assert not evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)


def test_gen08_un_rm_sans_retribution_est_refuse_en_indiquant_de_generer_la_pc(
    client, entetes_manage, etude, type_rm, drive_simule
):
    """« RM sans rétribution → refus indiquant de générer la PC » : donnée manquante d'origine
    `retribution` (GEN-04)."""
    reponse = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)

    details = _erreur(reponse, 409)["details"]
    manquante = next(d for d in details["donnees_manquantes"] if d["cle"] == "taux")
    assert manquante["origine"] == "retribution"
    assert "proposition commerciale" in manquante["message"]
    assert drive_simule.parametres("copy") == []


def test_gen08_la_confirmation_n_ecrit_que_les_taux_et_ne_touche_pas_aux_autres_blocs(
    client, entetes_manage, etude, contacts_hubspot, db: Session
):
    """Écriture chirurgicale : un intervenant omis garde son taux, les clients restent."""
    autre = "C-AUTRE"
    contacts_hubspot(
        (
            *CONTACTS,
            (autre, ("Intervenant.e",), {"firstname": "Paul", "lastname": "Second"}),
        )
    )
    _fixer_retribution(client, entetes_manage, etude, 60, contact=autre)

    _fixer_retribution(client, entetes_manage, etude, 55, contact=INTERVENANT)

    payload = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()[
        "payload"
    ]
    taux = {
        ligne["hubspot_contact_id"]: ligne["taux_retribution"]
        for ligne in payload["personnes"]["intervenants"]
    }
    assert taux == {INTERVENANT: 0.55, autre: 0.6}
    assert [c["hubspot_contact_id"] for c in payload["personnes"]["clients"]] == []


# --- NFR-06 — un échec après la copie ne laisse rien -------------------------------------


def _corbeille(drive_simule) -> list[str]:
    """Fichiers mis à la corbeille, dans l'ordre des appels."""
    return [
        appel["fileId"]
        for appel in drive_simule.parametres("update")
        if (appel.get("body") or {}).get("trashed")
    ]


def _copie_du_template(drive_simule) -> str:
    """Identifiant de la copie du template déposée par la génération, quel que soit son sort."""
    copies = [f for f in drive_simule.fichiers if f["name"] == "0421 - CE - Convention d'étude"]
    assert copies, "aucune copie du template : l'échec est survenu **avant** la copie"
    return str(copies[-1]["id"])


def test_nfr06_un_echec_du_remplissage_des_balises_ne_laisse_ni_fichier_ni_ligne(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """La copie existe déjà quand le `batchUpdate` échoue : elle doit partir à la corbeille.

    La panne est posée sur le **seul** `batchUpdate`, et non sur `drive_simule.erreur` : une panne
    globale du Drive frapperait aussi la mise à la corbeille, et le test ne distinguerait plus
    « la copie a été compensée » de « la compensation a échoué ».
    """
    documents_reels = docs_slides_simule.documents

    class _DocumentsEnPanne:
        """Le vrai double, `batchUpdate` excepté : la lecture du template doit aboutir."""

        def __getattr__(self, nom: str) -> Any:
            return getattr(documents_reels(), nom)

        def batchUpdate(self, **kw: Any):  # noqa: N802 - nom imposé par l'API Google
            drive_simule.appels.append(("batchUpdate.documentId", kw))
            # La panne est portée par `execute`, pas par la construction : `googleapiclient`
            # sépare les deux, et seule l'exécution passe par la traduction du client (NFR-06).
            return requete_en_panne(drive_simule, 500)

    docs_slides_simule.documents = _DocumentsEnPanne  # type: ignore[method-assign]
    try:
        reponse = _generer(client, entetes_manage, etude, type_ce)
    finally:
        docs_slides_simule.documents = documents_reels  # type: ignore[method-assign]

    assert _statut(reponse, 502)
    assert db.query(Document).count() == 0, "aucune ligne partielle"
    assert [appel["body"]["name"] for appel in drive_simule.parametres("copy")] == [
        "0421 - CE - Convention d'étude"
    ], "la copie a bien eu lieu : c'est ce qui rend la compensation nécessaire"
    assert _a_la_corbeille(drive_simule, _copie_du_template(drive_simule)) is True


def test_nfr06_un_echec_du_referencement_en_base_ne_laisse_pas_de_fichier_orphelin(
    client,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    db: Session,
    monkeypatch,
):
    """La copie est faite, les balises remplies, et l'insertion échoue : rien ne doit rester."""
    from app.services import generation

    def _echouer(*args: Any, **kw: Any):
        raise RuntimeError("insertion refusée")

    monkeypatch.setattr(generation, "_referencer", _echouer)

    with pytest.raises(RuntimeError):
        _generer(client, entetes_manage, etude, type_ce)

    assert db.query(Document).count() == 0
    assert _a_la_corbeille(drive_simule, _copie_du_template(drive_simule)) is True


def test_nfr06_un_echec_du_commit_ne_laisse_ni_copie_ni_brouillon_perdu(
    client,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    db: Session,
    monkeypatch,
):
    """Le cas qui décide de l'ordre des gestes : le `commit` échoue **après** le référencement.

    Ce test est la raison pour laquelle le service `commit` lui-même, au lieu de laisser la
    dépendance de requête le faire : un `commit` refusé après le retour du service serait hors de
    portée de toute compensation, et laisserait la copie sur le Drive sans rien qui la référence.

    Il est aussi la raison pour laquelle la corbeille du **brouillon remplacé** suit le `commit` :
    le document régénéré garde son fichier d'origine, intact et toujours référencé.
    """
    from sqlalchemy.orm import Session as SessionSqlAlchemy

    from app.services import generation

    premier = _generer(client, entetes_manage, etude, type_ce).json()

    vrai_commit = SessionSqlAlchemy.commit
    vrai_referencer = generation._referencer
    etat = {"reference": False}

    def _referencer_puis_casser(*args: Any, **kw: Any):
        document = vrai_referencer(*args, **kw)
        etat["reference"] = True
        return document

    def _commit(self: Any) -> None:
        if etat["reference"]:
            raise RuntimeError("commit refusé")
        vrai_commit(self)

    monkeypatch.setattr(generation, "_referencer", _referencer_puis_casser)
    monkeypatch.setattr(SessionSqlAlchemy, "commit", _commit)

    with pytest.raises(RuntimeError):
        _generer(client, entetes_manage, etude, type_ce)

    monkeypatch.undo()
    assert db.query(Document).count() == 1, "aucune ligne créée, aucune ligne perdue"
    document = db.query(Document).one()
    assert document.drive_file_id == premier["drive_file_id"]
    assert _a_la_corbeille(drive_simule, premier["drive_file_id"]) is False, (
        "le brouillon remplacé garde son fichier : sa corbeille suit le commit"
    )
    assert _a_la_corbeille(drive_simule, _copie_du_template(drive_simule)) is True


def test_nfr06_un_echec_de_l_export_pdf_ne_laisse_pas_de_pdf_orphelin(
    client,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    db: Session,
    monkeypatch,
):
    """Le PDF est téléversé, puis le rattachement échoue : le PDF part à la corbeille."""
    document = _generer(client, entetes_manage, etude, type_ce).json()

    from app.services import generation

    monkeypatch.setattr(
        generation, "_referencer_pdf", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("non"))
    )

    with pytest.raises(RuntimeError):
        client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage)

    assert db.get(Document, document["id"]).pdf_drive_file_id is None
    pdf = next(f for f in drive_simule.fichiers if str(f["name"]).endswith(".pdf"))
    assert _a_la_corbeille(drive_simule, pdf["id"]) is True


def test_nfr06_le_drive_indisponible_refuse_la_generation_sans_ecriture(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """Panne du Drive avant la copie : erreur explicite, aucune ligne (NFR-06)."""
    drive_simule.erreur = erreur_http(503)

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 502)["details"]["service"] == "drive"
    assert db.query(Document).count() == 0


# --- HUB-08 à HUB-10 — la carte ---------------------------------------------------------


def test_hub08_la_carte_genere_un_document_et_rend_le_contexte_a_jour(
    client,
    requete_carte,
    liaison_carte,
    entetes_write,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
):
    """« génération d'une CE depuis la carte ; la nouvelle entrée apparaît au statut brouillon »."""
    reponse = requete_carte(
        CHEMIN_CARTE_GENERATION,
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "type_document_id": type_ce.id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    contexte = reponse.json()
    assert [d["statut"] for d in contexte["documents"]["contractuels"]] == ["brouillon"]


def test_hub08_la_carte_recoit_la_liste_des_types_generables(
    client,
    requete_carte,
    liaison_carte,
    entetes_write,
    etude,
    type_ce,
    make_type_document,
    drive_simule,
):
    """Un `write` n'a pas accès au référentiel (ADM-03) : la liste arrive avec le contexte."""
    make_type_document(code="NDA", libelle="Sans template")

    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()

    assert [t["code"] for t in contexte["types_generables"]] == ["CE"]
    assert contexte["types_generables"][0]["famille"] == "contractuel"


def test_hub08_un_read_ne_genere_rien_depuis_la_carte(
    client, requete_carte, liaison_carte, entetes_read, etude, type_ce, drive_simule
):
    """§7.1 : les actions de la carte sont des écritures, réservées à `eticdocs.write`."""
    reponse = requete_carte(
        CHEMIN_CARTE_GENERATION,
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "type_document_id": type_ce.id},
        entetes_droits=entetes_read,
    )

    assert _statut(reponse, 403)
    assert drive_simule.parametres("copy") == []


def test_nfr09_une_generation_de_la_carte_ne_se_rejoue_pas(
    client,
    requete_carte,
    liaison_carte,
    entetes_carte,
    entetes_write,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    db: Session,
):
    """NFR-09 : « la même requête signée présentée deux fois → la seconde est rejetée (401) »."""
    import json as json_module

    from tests import PORTAIL_HUBSPOT
    from tests.aides import chemin_avec_params
    from tests.conftest import USER_ID_CARTE

    chemin = chemin_avec_params(
        CHEMIN_CARTE_GENERATION, userId=USER_ID_CARTE, portalId=PORTAIL_HUBSPOT
    )
    corps = json_module.dumps(
        {"hubspot_deal_id": etude.hubspot_deal_id, "type_document_id": type_ce.id}
    ).encode()
    entetes = {
        **entetes_carte(chemin, methode="POST", corps=corps),
        **entetes_write,
        "Content-Type": "application/json",
    }

    premiere = client.post(chemin, content=corps, headers=entetes)
    seconde = client.post(chemin, content=corps, headers=entetes)

    assert premiere.status_code == 200, premiere.text
    assert _statut(seconde, 401)
    assert db.query(Document).count() == 1


def test_hub10_la_carte_exporte_en_pdf_et_le_lien_apparait_a_cote_du_document(
    client,
    requete_carte,
    liaison_carte,
    entetes_write,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
):
    """« le lien du PDF apparaît à côté du document » (HUB-10, GEN-05)."""
    document = _generer(client, entetes_manage, etude, type_ce).json()

    contexte = requete_carte(
        CHEMIN_CARTE_PDF,
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "document_id": document["id"]},
        entetes_droits=entetes_write,
    ).json()

    ligne = contexte["documents"]["contractuels"][0]
    assert ligne["lien_pdf"] is not None
    assert ligne["lien_drive"] != ligne["lien_pdf"]


def test_hub10_la_carte_n_exporte_pas_le_document_d_une_autre_etude(
    client,
    requete_carte,
    liaison_carte,
    entetes_write,
    entetes_manage,
    etude,
    make_etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
):
    """La carte d'une transaction n'agit que sur les documents de la sienne."""
    autre = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")
    document = _generer(client, entetes_manage, autre, type_ce).json()

    reponse = requete_carte(
        CHEMIN_CARTE_PDF,
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "document_id": document["id"]},
        entetes_droits=entetes_write,
    )

    assert _statut(reponse, 404)
    assert drive_simule.parametres("export_media") == []


def test_hub09_la_carte_confirme_la_retribution_et_recoit_la_fenetre_a_jour(
    client, requete_carte, liaison_carte, entetes_write, etude
):
    reponse = requete_carte(
        CHEMIN_CARTE_RETRIBUTION,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "taux": [{"hubspot_contact_id": INTERVENANT, "taux_pourcent": 45}],
            "confirmation": True,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["taux"][0]["inhabituel"] is True


def test_hub08_la_carte_apercoit_avant_de_generer(
    client, requete_carte, liaison_carte, entetes_write, etude, type_pc, drive_simule
):
    """L'aperçu de la carte est le même que celui de l'admin, fenêtre de rétribution comprise."""
    reponse = requete_carte(
        CHEMIN_CARTE_SIMULATION,
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "type_document_id": type_pc.id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    assert apercu["type_code"] == "PC"
    assert apercu["retribution"]["taux"][0]["hubspot_contact_id"] == INTERVENANT
    assert drive_simule.parametres("copy") == []


# --- Avenants rattachés au document qu'ils complètent (§5.3, §15.14) --------------------------


def _ce_signee(client, entetes, etude, type_ce) -> dict[str, Any]:
    ce = _generer(client, entetes, etude, type_ce).json()
    _passer_a(client, entetes, ce["id"], "envoye", "signe")
    return ce


def test_un_avenant_concurrent_ne_produit_pas_deux_fichiers_de_meme_rang(
    client,
    entetes_manage,
    etude,
    type_ce,
    type_av,
    drive_simule,
    docs_slides_simule,
    db: Session,
    monkeypatch,
):
    """Un autre avenant de la CE est créé **pendant** la copie : le rang décidé avant (`AV1`)
    est pris. La génération est refusée et sa copie part à la corbeille (NFR-06)."""
    from sqlalchemy.orm import object_session

    from app.services import generation

    ce = _ce_signee(client, entetes_manage, etude, type_ce)
    vrai_remplacements = generation._remplacements

    def _avenant_pendant(preparation: Any) -> dict[str, str]:
        session = object_session(preparation.parent)
        session.add(
            Document(
                etude_id=etude.id,
                type_document_id=type_av.id,
                drive_file_id="AV-CONCURRENT",
                nom_fichier="0421 - AV1 - Avenant AV",
                statut="brouillon",
                origine="genere",
                document_parent_id=ce["id"],
            )
        )
        session.flush()
        return vrai_remplacements(preparation)

    monkeypatch.setattr(generation, "_remplacements", _avenant_pendant)

    reponse = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"])

    assert _erreur(reponse, 409)["details"]["raison"] == "avenant_concurrent"
    monkeypatch.undo()
    copies = [f for f in drive_simule.fichiers if f["name"] == "0421 - AV1 - Avenant AV"]
    assert copies
    assert _a_la_corbeille(drive_simule, str(copies[-1]["id"])) is True


def test_avenant_genere_depuis_une_ce_signee_porte_son_rang(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule, db: Session
):
    """AV1 puis AV2 : rattachés à la CE, numérotés dans l'ordre, journalisés avec leur parent."""
    ce = _ce_signee(client, entetes_manage, etude, type_ce)

    apercu = _simuler(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()
    av1 = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"])

    assert apercu["nom_fichier"] == "0421 - AV1 - Avenant AV"
    assert apercu["regeneration"] is None
    assert av1.status_code == 201, av1.text
    av1 = av1.json()
    assert av1["document_parent_id"] == ce["id"]
    assert av1["nom_fichier"] == "0421 - AV1 - Avenant AV"
    assert av1["types_avenant_possibles"] == []
    assert docs_slides_simule.texte(av1["drive_file_id"]) == "Avenant 1."
    details = evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)[-1].details
    assert details["document_parent_id"] == ce["id"]

    # Un avenant signé n'appelle aucune confirmation : en refaire un, c'est faire le suivant.
    _passer_a(client, entetes_manage, av1["id"], "envoye", "signe")
    av2 = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()
    assert av2["nom_fichier"] == "0421 - AV2 - Avenant AV"

    liste = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()
    parent = next(d for d in liste["items"] if d["id"] == ce["id"])
    rangs = {d["id"]: d["rang_avenant"] for d in liste["items"]}
    assert (rangs[ce["id"]], rangs[av1["id"]], rangs[av2["id"]]) == (None, 1, 2)
    assert parent["types_avenant_possibles"] == [
        {"id": type_av.id, "code": "AV", "libelle": "Avenant AV"}
    ]


def test_avenant_cite_la_date_de_signature_de_son_document_d_origine(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule, db: Session
):
    """§15.16 : `avenant.date_origine` imprime `signe_le` du document complété."""
    ce = _ce_signee(client, entetes_manage, etude, type_ce)
    db.get(Document, ce["id"]).signe_le = date(2026, 9, 1)  # type: ignore[union-attr]
    type_av.template_drive_file_id = drive_simule.deposer_template(
        "Modèle AV daté", racine=RACINE_DRIVE, texte="Avenant {{rang}} du {{date_ce}}."
    )
    db.commit()
    rattacher_balise(db, type_av, "date_ce", "avenant.date_origine", "date")

    av = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"])

    assert av.status_code == 201, av.text
    assert docs_slides_simule.texte(av.json()["drive_file_id"]) == (
        "Avenant 1 du 1er septembre 2026."
    )


def test_avenant_un_brouillon_genere_se_remplace_et_garde_son_rang(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule
):
    ce = _ce_signee(client, entetes_manage, etude, type_ce)
    premier = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()

    second = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()

    assert second["id"] == premier["id"]
    assert second["nom_fichier"] == "0421 - AV1 - Avenant AV"
    assert _a_la_corbeille(drive_simule, premier["drive_file_id"]) is True


def test_avenant_refuse_sans_parent_sur_un_parent_non_signe_ou_hors_type(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule
):
    """Le contrôle est fait avant la copie : aucun fichier créé."""
    sans_parent = _generer(client, entetes_manage, etude, type_av)
    assert _erreur(sans_parent, 422)["details"]["errors"][0]["type"] == (
        "document_parent_obligatoire"
    )

    brouillon = _generer(client, entetes_manage, etude, type_ce).json()
    non_signe = _generer(client, entetes_manage, etude, type_av, document_parent_id=brouillon["id"])
    assert _erreur(non_signe, 409)["details"]["raison"] == "document_parent_non_signe"

    non_attendu = _generer(
        client, entetes_manage, etude, type_ce, document_parent_id=brouillon["id"]
    )
    assert _erreur(non_attendu, 422)["details"]["errors"][0]["type"] == (
        "document_parent_non_attendu"
    )

    inconnu = _generer(client, entetes_manage, etude, type_av, document_parent_id=999_999)
    assert _statut(inconnu, 404)
    assert len(drive_simule.parametres("copy")) == 1  # la seule CE générée


def test_avenant_un_avenant_ne_complete_pas_un_avenant(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule
):
    ce = _ce_signee(client, entetes_manage, etude, type_ce)
    av = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()
    _passer_a(client, entetes_manage, av["id"], "envoye", "signe")

    reponse = _generer(client, entetes_manage, etude, type_av, document_parent_id=av["id"])

    assert _erreur(reponse, 422)["details"]["errors"][0]["type"] == "document_parent_avenant"


def test_avenant_un_arm_reprend_l_intervenant_de_son_rm(
    client, entetes_manage, etude, type_rm, type_arm, drive_simule, docs_slides_simule
):
    _fixer_retribution(client, entetes_manage, etude, 55)
    rm = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT).json()
    _passer_a(client, entetes_manage, rm["id"], "envoye", "signe")

    arm = _generer(client, entetes_manage, etude, type_arm, document_parent_id=rm["id"])
    autre = _generer(
        client,
        entetes_manage,
        etude,
        type_arm,
        document_parent_id=rm["id"],
        hubspot_contact_id="C-AUTRE",
    )

    assert arm.status_code == 201, arm.text
    assert arm.json()["hubspot_contact_id"] == INTERVENANT
    assert arm.json()["nom_fichier"] == "0421 - ARM1 - Avenant ARM"
    assert _erreur(autre, 422)["details"]["errors"][0]["type"] == "intervenant_different_du_parent"


def test_avenant_la_carte_propose_l_avenant_sur_le_document_signe_et_pas_au_menu(
    client,
    requete_carte,
    liaison_carte,
    entetes_write,
    entetes_manage,
    etude,
    type_ce,
    type_av,
    drive_simule,
    docs_slides_simule,
):
    """« + → Faire un avenant » : le type d'avenant est servi sur la CE signée, pas dans
    `types_generables` ; la génération passe par `document_parent_id`."""
    ce = _ce_signee(client, entetes_manage, etude, type_ce)

    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    assert [t["code"] for t in contexte["types_generables"]] == ["CE"]
    carte_ce = contexte["documents"]["contractuels"][0]
    assert carte_ce["types_avenant_possibles"] == [
        {"id": type_av.id, "code": "AV", "libelle": "Avenant AV"}
    ]

    reponse = requete_carte(
        CHEMIN_CARTE_GENERATION,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_av.id,
            "document_parent_id": ce["id"],
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    documents = reponse.json()["documents"]["contractuels"]
    avenant = next(d for d in documents if d["document_parent_id"] == ce["id"])
    assert avenant["rang_avenant"] == 1
