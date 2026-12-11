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

from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import Document
from app.services import audit, etudes_json, types_document
from tests.aides import (
    appels,
    dossier_signature,
    evenements_audit,
    lectures_associations_contacts,
    lectures_transaction,
    rattacher_balise,
)
from tests.aides_generation import (
    CONTACTS,
    DONNEES_PERSONNELLES,
    INTERVENANT,
    RACINE_DRIVE,
    SIGNATAIRE,
    _a_la_corbeille,
    _erreur,
    _generer,
    _simuler,
    _sources,  # noqa: F401 - sources de la génération (autouse)
    type_ce_simple,
    type_pc_simple,
)
from tests.conftest import (
    CHEMIN_BATCH_CONTACTS,
    CHEMIN_CARTE_CONTEXTE,
    CHEMIN_ENTREPRISE_HUBSPOT,
)
from tests.faux_drive import (
    MIME_PRESENTATION,
    erreur_http,
    lecture_de_contenu,
    requete_en_panne,
)

DOCUMENTS = "/api/v1/documents"

CHEMIN_CARTE_GENERATION = "/api/v1/carte/generation"
CHEMIN_CARTE_SIMULATION = "/api/v1/carte/generation/simulation"
CHEMIN_CARTE_RETRIBUTION = "/api/v1/carte/retribution"
CHEMIN_CARTE_PDF = "/api/v1/carte/documents/pdf"


def _resynchronisee(db: Session, etude) -> bool:
    """Vrai si le JSON de l'étude, absent au départ, a été écrit par une resynchronisation —
    qui, celle d'un geste, n'a pas d'entrée d'audit (§15.56)."""
    ligne = etudes_json.chercher(db, etude.id)
    return ligne is not None and ligne.sync_at is not None


def _statut(reponse, statut: int) -> bool:
    """Vrai si la réponse est bien l'erreur attendue — `assert _statut(…)` reste lisible."""
    _erreur(reponse, statut)
    return True


@pytest.fixture
def type_ce(db: Session, type_reference, drive_simule):
    return type_ce_simple(db, type_reference, drive_simule)


@pytest.fixture
def type_pc(db: Session, type_reference, drive_simule):
    """Une proposition commerciale (famille commerciale) : document client, sans taux de
    rétribution."""
    return type_pc_simple(db, type_reference, drive_simule)


@pytest.fixture
def type_rm(db: Session, type_reference, drive_simule):
    """Un récapitulatif de mission : document intervenant, et il **utilise la rétribution**."""
    type_document = type_reference(
        "RM",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle RM",
            racine=RACINE_DRIVE,
            texte="Mission de {{qui}} — rétribution {{taux}}.",
        ),
    )
    rattacher_balise(db, type_document, "qui", "intervenant.nom_complet")
    rattacher_balise(db, type_document, "taux", "intervenant.taux_retribution")
    return type_document


def _type_avenant(db: Session, type_reference, drive_simule, code: str):
    """Un type d'avenant de référence doté d'un template — lié par le seed au type qu'il
    complète, qui en reçoit (§15.14, §15.15)."""
    type_document = type_reference(
        code,
        libelle=f"Avenant {code}",
        template_drive_file_id=drive_simule.deposer_template(
            f"Modèle {code}", racine=RACINE_DRIVE, texte="Avenant {{rang}}."
        ),
    )
    rattacher_balise(db, type_document, "rang", "avenant.numero")
    return type_document


@pytest.fixture
def type_av(db: Session, type_reference, drive_simule, type_ce):
    """L'avenant à la convention d'étude (CEAV → CE)."""
    return _type_avenant(db, type_reference, drive_simule, "CEAV")


@pytest.fixture
def type_arm(db: Session, type_reference, drive_simule, type_rm):
    """L'avenant au récapitulatif de mission (RMAV → RM)."""
    return _type_avenant(db, type_reference, drive_simule, "RMAV")


@pytest.fixture
def fixer_retribution(requete_carte, liaison_carte, entetes_write, etude):
    """Fixe un taux par l'onglet « Intervenants » de la carte — sa seule voie (GEN-08) —, pour
    qu'un RM qui l'imprime puisse se générer : `fixer_retribution(55)`."""

    def _fixer(taux_pourcent: int, contact: str = INTERVENANT):
        reponse = requete_carte(
            CHEMIN_CARTE_RETRIBUTION,
            corps={
                "hubspot_deal_id": etude.hubspot_deal_id,
                "taux": [{"hubspot_contact_id": contact, "taux_pourcent": taux_pourcent}],
                "confirmation": True,
            },
            entetes_droits=entetes_write,
        )
        assert reponse.status_code == 200, reponse.text
        return reponse

    return _fixer


# --- GEN-03 — le chemin complet ---------------------------------------------------------


def test_gen03_le_document_apparait_en_brouillon_dans_son_dossier_et_se_journalise(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """Le critère d'acceptation de GEN-03, mot pour mot : « un Google Doc aux balises remplies
    apparaît dans le dossier de l'étude […] au statut `brouillon` ». Puis NFR-04, sur la même
    génération : une entrée `document.generation` nommant le choix fait (ici, une création)."""
    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, f"document : {reponse.text}"
    corps = reponse.json()
    assert corps["statut"] == "brouillon", "document : statut"
    assert corps["origine"] == "genere", "document : origine"
    assert corps["nom_fichier"] == "0421 - CE - Convention d'étude", "document : nom"
    assert corps["type_code"] == "CE", "document : type"
    assert corps["etude_numero"] == "0421", "document : étude"
    assert corps["lien_pdf"] is None, "document : sans PDF"

    # Dans le dossier de l'étude (INT-03), et nulle part ailleurs.
    assert drive_simule.dossiers_crees() == ["Etudes", "0421 - CE"], "dossier : créés"
    copie = drive_simule._fichier(corps["drive_file_id"])
    assert copie["parents"] == [
        drive_simule.dossier(drive_simule.dossier(RACINE_DRIVE, "Etudes"), "0421 - CE")
    ], "dossier : la copie dans celui de l'étude"

    # Balises réellement remplacées dans le document — pas seulement « l'appel a été fait ».
    assert docs_slides_simule.texte(corps["drive_file_id"]) == "Convention de l'étude 0421.", (
        "document : balises remplies"
    )
    # Le template, lui, reste intact : il appartient aux membres (ADM-03).
    assert "{{numero}}" in drive_simule.textes[type_ce.template_drive_file_id], "template : intact"

    # Journal (NFR-04).
    entrees = evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)
    assert len(entrees) == 1, "journal : une seule entrée de génération"
    details = entrees[0].details
    assert details["choix"] == "creation", "journal : le choix fait"
    assert details["type_code"] == "CE", "journal : le type"
    assert details["drive_file_id"] == corps["drive_file_id"], "journal : le fichier produit"
    assert details["template_drive_file_id"] == type_ce.template_drive_file_id, (
        "journal : le template copié"
    )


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
    client, entetes_manage, etude, type_reference, drive_simule
):
    """« un type non archivé **doté d'un template** » : sans template, rien n'est copié."""
    type_document = type_reference("NDA")

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert _erreur(reponse, 409)["details"]["raison"] == "template_absent"
    assert drive_simule.parametres("copy") == []


def _template_contrat(client, entetes, type_document, drive_simule, type_contrat, texte):
    """Associe au type, par l'admin, un template propre aux études de `type_contrat`."""
    template = drive_simule.deposer_template(
        f"Modèle {type_document.code} {type_contrat}", racine=RACINE_DRIVE, texte=texte
    )
    reponse = client.patch(
        f"/api/v1/types-document/{type_document.id}",
        headers=entetes,
        json={"templates_contrat": {type_contrat: template}},
    )
    assert reponse.status_code == 200, reponse.text
    return template


def test_met04_le_template_du_type_de_contrat_de_l_etude_est_retenu(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """MET-04 amendée : l'étude est sous CE, le type a un template propre aux études sous CE —
    c'est lui qui est copié, et le commercial n'a rien choisi. Les balises du type valent pour
    lui comme pour le template du type."""
    propre = _template_contrat(
        client, entetes_manage, type_ce, drive_simule, "CE", "CE sous contrat {{numero}}."
    )

    corps = _generer(client, entetes_manage, etude, type_ce).json()

    assert [appel["fileId"] for appel in drive_simule.parametres("copy")] == [propre]
    assert docs_slides_simule.texte(corps["drive_file_id"]) == "CE sous contrat 0421."
    (entree,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)
    assert entree.details["template_drive_file_id"] == propre


def test_met04_sans_template_pour_son_contrat_l_etude_prend_celui_du_type(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule
):
    """Un template propre aux études sous BC ne sert pas une étude sous CE : le template du
    type est retenu."""
    _template_contrat(client, entetes_manage, type_ce, drive_simule, "BC", "BC {{numero}}")

    corps = _generer(client, entetes_manage, etude, type_ce).json()

    copies = [appel["fileId"] for appel in drive_simule.parametres("copy")]
    assert copies == [type_ce.template_drive_file_id]
    assert docs_slides_simule.texte(corps["drive_file_id"]) == "Convention de l'étude 0421."


def test_met04_un_type_sans_template_pour_l_etude_n_est_pas_proposable(
    client,
    entetes_manage,
    requete_carte,
    liaison_carte,
    entetes_write,
    etude,
    type_ce,
    type_rm,
    drive_simule,
    db: Session,
):
    """Le RM n'a qu'un template propre aux études sous BC : l'étude sous CE ne peut pas le
    générer — la carte ne le propose pas, la génération le refuse avant toute copie —, alors que
    l'admin le dit générable (pour une étude sous BC)."""
    _template_contrat(client, entetes_manage, type_rm, drive_simule, "BC", "RM BC {{qui}}")
    type_rm.template_drive_file_id = None
    db.commit()

    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    reponse = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)
    referentiel = client.get(f"/api/v1/types-document/{type_rm.id}", headers=entetes_manage)

    assert [t["code"] for t in contexte["types_generables"]] == ["CE"]
    corps = _erreur(reponse, 409)
    assert corps["details"]["raison"] == "template_absent"
    assert corps["details"]["type_contrat"] == "CE"
    assert "CE" in corps["message"]
    assert drive_simule.parametres("copy") == []
    assert referentiel.json()["generable"] is True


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
    client, entetes_manage, etude, type_reference, drive_simule, docs_slides_simule, db: Session
):
    """`{{ numero }}` : le relevé tolère les espaces, la recherche de Google non.

    La clé étant celle du référentiel, GEN-04 laissait passer, et `replaceAllText` ne trouvait
    pas la forme canonique `{{numero}}` : le document contractuel partait avec son `{{…}}` en
    clair. Le remplacement vise désormais la forme **telle qu'elle est écrite**.
    """
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE", racine=RACINE_DRIVE, texte="Convention de l'étude {{ numero }}."
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    genere = reponse.json()["drive_file_id"]
    assert docs_slides_simule.texte(genere) == "Convention de l'étude 0421."
    assert "{{" not in docs_slides_simule.texte(genere)


def test_gen03_une_balise_que_le_remplacement_ne_trouve_pas_refuse_et_ne_laisse_rien(
    client, entetes_manage, etude, type_reference, drive_simule, docs_slides_simule, db: Session
):
    """Google a coupé la balise en deux fragments de mise en forme : elle n'est pas remplacée.

    Le relevé recolle les fragments (`integrations/docs_slides.texte`), le remplacement non. Un
    journal ne suffit pas : le document porterait son `{{…}}` dans une pièce contractuelle. La
    génération est refusée et la copie part à la corbeille (NFR-06).
    """
    type_document = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE", racine=RACINE_DRIVE, texte="Convention de l'étude {{ numero }}."
        ),
    )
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


def test_une_cc_ne_se_genere_pas_sur_une_etude_ce(
    client,
    entetes_manage,
    requete_carte,
    liaison_carte,
    entetes_write,
    etude,
    type_reference,
    drive_simule,
    db: Session,
):
    """La nature fixe le contrat : une CC dotée d'un template pour tous les contrats n'est ni
    proposée à la carte d'une étude CE, ni générable sur elle."""
    type_cc = type_reference(
        "CC",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CC", racine=RACINE_DRIVE, texte="{{numero}}"
        ),
    )
    db.commit()

    reponse = _generer(client, entetes_manage, etude, type_cc)

    details = _erreur(reponse, 409)["details"]
    assert (details["raison"], details["type_contrat"]) == ("contrat_incompatible", "CE")
    assert drive_simule.parametres("copy") == []
    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    assert "CC" not in [t["code"] for t in contexte["types_generables"]]


def test_met10_un_refus_apres_la_resynchronisation_la_conserve(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    """Le JSON rafraîchi survit à **tout** refus qui suit (MET-09) — pas seulement aux données
    manquantes : ici, un template disparu du Drive."""
    type_ce.template_drive_file_id = "TEMPLATE-INVENTE"
    db.commit()

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 409)["details"]["raison"] == "template_introuvable"
    assert _resynchronisee(db, etude)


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
    assert _resynchronisee(db, etude)


def test_met10_la_generation_resynchronise_le_json_avant_de_produire(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """« une génération sur une transaction modifiée dans HubSpot produit un document à jour »."""
    _generer(client, entetes_manage, etude, type_ce)

    assert _resynchronisee(db, etude)
    # Partie du geste, la resynchronisation n'a pas d'entrée à elle (§15.56).
    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION) == []


def test_met10_la_generation_ne_lit_la_transaction_qu_une_fois(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, respx_router
):
    """Le contexte (GEN-01) reprend la transaction et les associations de contacts que la
    resynchronisation vient de lire, et l'entreprise que la transaction a rapportée : une
    lecture de l'entreprise, sans l'association qui la précédait. Six appels en tout à
    HubSpot et à l'annuaire, dont un seul `batch/read` des contacts et les associations de
    lignes de la transaction, que lit la resynchronisation (§15.41) — sans ligne, pas de
    lecture groupée des lignes."""
    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    assert lectures_transaction(respx_router, "DEAL-0421") == 1
    assert lectures_associations_contacts(respx_router, "DEAL-0421") == 1
    assert (
        appels(respx_router, "GET", "/crm/objects/2026-09/deals/DEAL-0421/associations/companies")
        == 0
    )
    assert appels(respx_router, "GET", CHEMIN_ENTREPRISE_HUBSPOT) == 1
    assert appels(respx_router, "POST", CHEMIN_BATCH_CONTACTS) == 1
    assert len(respx_router.calls) == 6


def test_civilite_du_signataire_lue_sans_appel_de_plus(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, respx_router, db
):
    """La civilité d'un contact (décision du 2026-10-20) vient de « Civilité contact », lue
    dans la lecture groupée des contacts du contexte : mêmes six appels qu'une CE sans elle."""
    type_ce.template_drive_file_id = drive_simule.deposer_template(
        "Modèle CE civilité",
        racine=RACINE_DRIVE,
        texte="{{signataire.civilite}} / {{signataire.civilite_longue}} Durand",
    )
    db.commit()
    rattacher_balise(db, type_ce, "signataire.civilite", "signataire.civilite")
    rattacher_balise(db, type_ce, "signataire.civilite_longue", "signataire.civilite_longue")

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    texte = docs_slides_simule.texte(reponse.json()["drive_file_id"])
    assert texte == "M. / Monsieur Durand"
    assert appels(respx_router, "POST", CHEMIN_BATCH_CONTACTS) == 1
    assert len(respx_router.calls) == 6
    (lecture,) = [
        appel for appel in respx_router.calls if appel.request.url.path == CHEMIN_BATCH_CONTACTS
    ]
    assert "civilite_contact" in lecture.request.content.decode()


# --- MET-16 — documents intervenants ----------------------------------------------------


def test_met16_un_rm_est_depose_dans_le_dossier_de_son_intervenant(
    client,
    entetes_manage,
    etude,
    type_rm,
    drive_simule,
    docs_slides_simule,
    fixer_retribution,
    respx_router,
):
    """INT-03 : `…/0421 - CE/Intervenants/Jeanne Martin`, et le RM porte son identité (GEN-07).

    Sept appels à HubSpot et à l'annuaire : ceux d'une CE, plus la
    lecture groupée de l'identité de l'intervenant — distincte de celle du contexte, qui lit les
    contacts de la transaction sans leurs données personnelles (NFR-05)."""
    fixer_retribution(55)
    respx_router.reset()

    reponse = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)

    assert reponse.status_code == 201, reponse.text
    assert appels(respx_router, "POST", CHEMIN_BATCH_CONTACTS) == 2
    assert len(respx_router.calls) == 7
    corps = reponse.json()
    assert corps["hubspot_contact_id"] == INTERVENANT
    assert drive_simule.dossiers_crees() == ["Etudes", "0421 - CE", "Intervenants", "Jeanne Martin"]
    assert (
        docs_slides_simule.texte(corps["drive_file_id"])
        == "Mission de Jeanne MARTIN — rétribution 55\u00a0%."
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
    type_reference,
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
    type_document = type_reference(
        "RM",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle RM", racine=RACINE_DRIVE, texte="Mission sur l'étude {{numero}}."
        ),
    )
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
    etude,
    type_rm,
    drive_simule,
    docs_slides_simule,
    fixer_retribution,
):
    """« un RM apparaît sous son intervenant dans la carte et dans l'admin » (HUB-03, HUB-09)."""
    # `fixer_retribution` lie déjà le compte `HS-1` de la carte au membre `M-1`.
    fixer_retribution(55)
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
    type_reference,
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

    type_document = type_reference("RM")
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

    imprimes = ("Jeanne", "MARTIN", *DONNEES_PERSONNELLES.values())
    interdits = (*imprimes, "Martin")
    texte = docs_slides_simule.texte(corps["drive_file_id"])
    assert [mot for mot in imprimes if mot not in texte] == [], "le document porte l'identité"
    assert texte.startswith("Jeanne MARTIN Mme "), "la civilité suit « Civilité contact »"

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
    drive_simule.textes[type_ce.template_drive_file_id] += " {{a_configurer}}"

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
    drive_simule.textes[type_ce.template_drive_file_id] += " Signée le {{signature}}."

    details = _erreur(_generer(client, entetes_manage, etude, type_ce), 409)["details"]

    manquante = next(d for d in details["donnees_manquantes"] if d["cle"] == "signature")
    assert manquante["origine"] == "hubspot"
    assert manquante["origine_libelle"]
    assert manquante["destination"] is None, "corrigée dans HubSpot : aucun onglet n'y mène"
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
    drive_simule.textes[type_ce.template_drive_file_id] += " {{a_configurer}}"

    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert apercu["generation_possible"] is False
    assert [d["cle"] for d in apercu["donnees_manquantes"]] == ["a_configurer"]
    assert apercu["nom_fichier"] == "0421 - CE - Convention d'étude"
    assert apercu["regeneration"] is None
    assert drive_simule.parametres("copy") == []


def test_gen04_un_apercu_sans_manque_annonce_la_generation_possible(
    client, entetes_manage, etude, type_ce, drive_simule
):
    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert apercu["generation_possible"] is True
    assert apercu["donnees_manquantes"] == []
    assert apercu["generation_forcable"] is False
    assert drive_simule.parametres("copy") == []


# --- GEN-21 — génération forcée -----------------------------------------------------------


def _ce_a_trou(db: Session, type_ce, drive_simule) -> None:
    """Une CE dont une balise n'a pas de valeur : sa source n'existe plus."""
    rattacher_balise(db, type_ce, "a_configurer", "ancien.chemin")
    drive_simule.textes[type_ce.template_drive_file_id] += " Signé par {{a_configurer}}."


def test_gen21_un_manage_force_la_generation_et_la_balise_reste_en_clair(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """L'aperçu propose de forcer, la génération forcée produit le document, la balise sans
    valeur reste telle quelle, et la réponse liste ce qui n'a pas été rempli, avec où le
    corriger. Le journal dit que la génération a été forcée."""
    _ce_a_trou(db, type_ce, drive_simule)

    apercu = _simuler(client, entetes_manage, etude, type_ce).json()
    assert apercu["generation_possible"] is False
    assert apercu["generation_forcable"] is True

    reponse = _generer(client, entetes_manage, etude, type_ce, forcer=True)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert docs_slides_simule.texte(corps["drive_file_id"]) == (
        "Convention de l'étude 0421. Signé par {{a_configurer}}."
    )
    (manquante,) = corps["balises_non_remplacees"]
    assert manquante["cle"] == "a_configurer"
    assert manquante["message"] == apercu["donnees_manquantes"][0]["message"]
    (entree,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)
    assert entree.details["forcee"] is True
    assert entree.details["balises_non_remplacees"] == ["a_configurer"]


def test_gen21_un_document_aux_balises_en_clair_ne_s_exporte_pas_en_pdf(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    """La génération forcée a laissé `{{a_configurer}}` : l'export PDF — et donc l'envoi en
    signature, qui exporte d'abord — est refusé sans rien déposer. Le document complété à la
    main s'exporte."""
    _ce_a_trou(db, type_ce, drive_simule)
    document = _generer(client, entetes_manage, etude, type_ce, forcer=True).json()

    refus = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage)

    details = _erreur(refus, 409)["details"]
    assert details["raison"] == "balises_non_remplacees"
    assert details["balises"] == ["{{a_configurer}}"]
    assert [nom for nom, _ in drive_simule.appels if nom == "export_media"] == []

    drive_simule.textes[document["drive_file_id"]] = "Convention de l'étude 0421. Signé par X."
    reponse = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text


def test_gen21_sans_forcer_les_donnees_manquantes_refusent_toujours(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    _ce_a_trou(db, type_ce, drive_simule)

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert _erreur(reponse, 409)["details"]["raison"] == "donnees_manquantes"
    assert drive_simule.parametres("copy") == []


def test_gen21_forcer_une_generation_complete_ne_change_rien(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, db: Session
):
    reponse = _generer(client, entetes_manage, etude, type_ce, forcer=True)

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["balises_non_remplacees"] == []
    (entree,) = evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)
    assert entree.details["forcee"] is False


def test_gen21_un_write_ne_force_pas_depuis_la_carte(
    client, requete_carte, liaison_carte, entetes_write, etude, type_ce, drive_simule, db: Session
):
    """Forcer est réservé à `eticdocs.manage` : l'aperçu ne le propose pas à un `write`, et la
    génération forcée lui est refusée avant toute lecture."""
    _ce_a_trou(db, type_ce, drive_simule)
    corps = {"hubspot_deal_id": etude.hubspot_deal_id, "type_document_id": type_ce.id}

    apercu = requete_carte(CHEMIN_CARTE_SIMULATION, corps=corps, entetes_droits=entetes_write)
    reponse = requete_carte(
        CHEMIN_CARTE_GENERATION, corps={**corps, "forcer": True}, entetes_droits=entetes_write
    )

    assert apercu.status_code == 200, apercu.text
    assert apercu.json()["generation_forcable"] is False
    assert _statut(reponse, 403)
    assert drive_simule.parametres("copy") == []


def test_gen21_un_manage_force_depuis_la_carte(
    client,
    requete_carte,
    liaison_carte,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    db: Session,
):
    _ce_a_trou(db, type_ce, drive_simule)
    corps = {"hubspot_deal_id": etude.hubspot_deal_id, "type_document_id": type_ce.id}

    apercu = requete_carte(CHEMIN_CARTE_SIMULATION, corps=corps, entetes_droits=entetes_manage)
    reponse = requete_carte(
        CHEMIN_CARTE_GENERATION, corps={**corps, "forcer": True}, entetes_droits=entetes_manage
    )

    assert apercu.json()["generation_forcable"] is True
    assert reponse.status_code == 200, reponse.text
    contexte = reponse.json()
    assert [d["statut"] for d in contexte["documents"]["contractuels"]] == ["brouillon"]
    assert [d["cle"] for d in contexte["balises_non_remplacees"]] == ["a_configurer"]


def test_gen21_un_intervenant_sans_nom_refuse_meme_force(
    client,
    entetes_manage,
    etude,
    type_reference,
    contacts_hubspot,
    drive_simule,
    db: Session,
):
    """Sans nom, l'intervenant n'a pas de dossier (INT-03) : forcer le déposerait ailleurs."""
    contacts_hubspot(
        (
            (INTERVENANT, ("Intervenant.e",), {"firstname": "", "lastname": ""}),
            (SIGNATAIRE, ("Signataire",), {"firstname": "Paul", "lastname": "Durand"}),
        )
    )
    type_document = type_reference(
        "RM",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle RM", racine=RACINE_DRIVE, texte="Mission sur l'étude {{numero}}."
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")

    apercu = _simuler(client, entetes_manage, etude, type_document, hubspot_contact_id=INTERVENANT)
    reponse = _generer(
        client, entetes_manage, etude, type_document, hubspot_contact_id=INTERVENANT, forcer=True
    )

    assert apercu.json()["generation_forcable"] is False
    assert _erreur(reponse, 409)["details"]["raison"] == "donnees_manquantes"
    assert drive_simule.parametres("copy") == []


def test_gen04_une_balise_declaree_absente_du_template_retenu_n_est_pas_exigee(
    client, entetes_manage, etude, type_ce, drive_simule, db: Session
):
    """Les balises d'un type valent pour tous ses templates, un par type de contrat (§15.19) :
    une balise déclarée que le template retenu ne porte pas ne refuse rien — l'aperçu et la
    génération suivent la même règle."""
    rattacher_balise(db, type_ce, "a_configurer", "ancien.chemin")

    apercu = _simuler(client, entetes_manage, etude, type_ce).json()
    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert apercu["generation_possible"] is True, apercu["donnees_manquantes"]
    assert reponse.status_code == 201, reponse.text


# --- Cache de l'analyse des templates (`types_document._cache_templates`) ----------------


def _lectures_template(drive_simule, file_id: str) -> tuple[int, int]:
    """`(files.get, documents.get + presentations.get)` reçus par ce fichier, à cet instant —
    lectures de contenu seulement, sans celles de la révision, qui précèdent chaque examen."""
    metadonnees = sum(1 for kw in drive_simule.parametres("get") if kw.get("fileId") == file_id)
    contenus = sum(
        1
        for nom, kw in drive_simule.appels
        if nom in ("get.documentId", "get.presentationId")
        and file_id in (kw.get("documentId"), kw.get("presentationId"))
        and lecture_de_contenu(kw)
    )
    return metadonnees, contenus


@pytest.mark.parametrize("fixture_type", ["type_ce", "type_pc"])
def test_gen04_un_second_apercu_ne_relit_pas_un_template_inchange(
    client, entetes_manage, etude, drive_simule, request, fixture_type: str
):
    """Un parcours de la fenêtre de génération examine plusieurs fois le même template : passé
    le premier aperçu, il ne reste que le `files.get` — présence, corbeille, version —, ni
    `documents.get` ni `presentations.get`, Google Docs comme Google Slides."""
    type_document = request.getfixturevalue(fixture_type)
    template = type_document.template_drive_file_id

    assert _simuler(client, entetes_manage, etude, type_document).status_code == 200
    assert _lectures_template(drive_simule, template) == (1, 1)
    second = _simuler(client, entetes_manage, etude, type_document)

    assert second.status_code == 200, second.text
    assert second.json()["generation_possible"] is True
    assert _lectures_template(drive_simule, template) == (2, 1)


def test_gen04_un_template_modifie_est_relu_des_l_apercu_suivant(
    client, entetes_manage, etude, type_ce, drive_simule
):
    """La révision Docs indexe le cache : le template modifié entre deux aperçus est relu, et
    l'aperçu suivant annonce la balise qu'il vient de recevoir."""
    template = type_ce.template_drive_file_id
    assert _simuler(client, entetes_manage, etude, type_ce).json()["generation_possible"]
    drive_simule.textes[template] += " {{ajoutee}}"

    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert _lectures_template(drive_simule, template) == (2, 2)
    assert apercu["generation_possible"] is False
    assert [d["cle"] for d in apercu["donnees_manquantes"]] == ["ajoutee"]


def test_gen04_un_template_sans_revision_est_relu_a_chaque_apercu(
    client, entetes_manage, etude, type_ce, drive_simule, monkeypatch
):
    """Sans révision dans la réponse, rien ne dit que le template est inchangé : pas de cache."""
    monkeypatch.setattr(drive_simule, "revision", lambda identifiant: "")
    template = type_ce.template_drive_file_id

    _simuler(client, entetes_manage, etude, type_ce)
    _simuler(client, entetes_manage, etude, type_ce)

    assert _lectures_template(drive_simule, template) == (2, 2)


def test_gen03_une_generation_apres_l_apercu_ne_relit_que_les_metadonnees_du_template(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule
):
    """L'aperçu puis la génération : un seul `documents.get` du template en tout, et la
    génération remplit bien la copie avec ce que l'analyse en cache annonçait."""
    template = type_ce.template_drive_file_id
    assert _simuler(client, entetes_manage, etude, type_ce).status_code == 200

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    assert _lectures_template(drive_simule, template) == (2, 1)
    texte = docs_slides_simule.texte(reponse.json()["drive_file_id"])
    assert texte == "Convention de l'étude 0421."


async def test_gen04_l_analyse_en_cache_depend_de_la_cible_et_ne_se_partage_pas(
    type_reference, drive_simule, docs_slides_simule
):
    """Un même fichier examiné pour deux cibles est lu deux fois : la cible entre dans la clé.
    Et l'examen rendu est une copie — le modifier ne touche pas l'examen suivant."""
    template = drive_simule.deposer_template(
        "Modèle commun", racine=RACINE_DRIVE, texte="{{numero}} {{intervenant.nom}}"
    )
    type_ce = type_reference("CE", template_drive_file_id=template)
    type_rm = type_reference("RM", template_drive_file_id=template)

    premier = await types_document.examiner_template(type_ce)
    premier.formes.clear()
    second = await types_document.examiner_template(type_ce)
    await types_document.examiner_template(type_rm)

    assert list(second.formes) == ["numero", "intervenant.nom"]
    assert second.fichier is not premier.fichier
    assert _lectures_template(drive_simule, template) == (3, 2)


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
        and appel.request.url.path == f"/crm/objects/2026-09/{objet}/batch/read"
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
    assert appels(respx_router, "POST", CHEMIN_BATCH_CONTACTS) == 1
    # Rien de ce qui a été lu pour les balises n'est conservé (NFR-05).
    conserve = [str(entree.details) for entree in evenements_audit(db)]
    conserve.append(str(db.get(Document, reponse.json()["id"]).__dict__))
    assert not [texte for texte in conserve if "Agroalimentaire" in texte]


def test_gen02_les_definitions_du_portail_se_lisent_une_fois_pour_deux_generations(
    client,
    entetes_manage,
    etude,
    ce_du_portail,
    docs_slides_simule,
    definitions_hubspot,
    respx_router,
):
    """Cache court du processus (`TTL_CACHE_DEFINITIONS_SECONDES`) : la seconde génération
    imprime les mêmes libellés d'option sans relire les définitions — une lecture par objet."""
    definitions_hubspot("companies", {"name": "secteur_libre"})
    definitions_hubspot("deals", MODE_DE_PAIEMENT)

    for _ in range(2):
        reponse = _generer(client, entetes_manage, etude, ce_du_portail)
        assert reponse.status_code == 201, reponse.text
        assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).endswith(
            "réglée par Virement bancaire, Chèque."
        )

    assert appels(respx_router, "GET", "/crm/properties/2026-09/") == 2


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
    fixer_retribution,
):
    """Le contact du document, et lui seul : sa nationalité s'imprime, puis disparaît.

    Elle est lue **avec son identité** (GEN-07), dans la même lecture groupée : deux lectures de
    contacts en tout — celle du contexte (GEN-01), qui ne la demande pas, et celle-là."""
    definitions_hubspot("contacts", {"name": "nationalite"})
    drive_simule.textes[type_rm.template_drive_file_id] += " Nationalité : {{nationalite}}."
    rattacher_balise(db, type_rm, "nationalite", "hubspot.intervenant.nationalite")
    fixer_retribution(55)
    respx_router.reset()

    reponse = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]).endswith(
        "Nationalité : française."
    )
    lectures = _lectures_groupees(respx_router, "contacts")
    assert len(lectures) == 2
    (lecture,) = [corps for corps in lectures if "nationalite" in corps["properties"]]
    assert lecture["inputs"] == [{"id": INTERVENANT}]
    assert not [entree for entree in evenements_audit(db) if "française" in str(entree.details)]


def test_nfr05_sans_balise_du_portail_la_generation_n_interroge_pas_hubspot_de_plus(
    client, entetes_manage, etude, type_ce, docs_slides_simule, respx_router
):
    """Les balises ordinaires ne coûtent aucun appel : ni définitions, ni lecture groupée de
    la transaction ou de l'entreprise, et les contacts ne sont lus qu'une fois (GEN-01)."""
    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    assert appels(respx_router, "GET", "/crm/properties/2026-09/") == 0
    assert appels(respx_router, "POST", "/crm/objects/2026-09/deals/batch/read") == 0
    assert appels(respx_router, "POST", "/crm/objects/2026-09/companies/batch/read") == 0
    assert appels(respx_router, "POST", CHEMIN_BATCH_CONTACTS) == 1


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


@pytest.mark.parametrize(
    "changement",
    [{"drive_file_id": "fichier-regenere"}, {"pdf_drive_file_id": "pdf-concurrent"}],
    ids=["regeneration_concurrente", "double_export"],
)
def test_gen05_un_document_change_pendant_l_export_ne_recoit_pas_le_pdf(
    client,
    entetes_manage,
    etude,
    type_ce,
    drive_simule,
    docs_slides_simule,
    db: Session,
    monkeypatch,
    changement,
):
    """La ligne change **pendant** l'export : une régénération a remplacé le fichier (le PDF
    produit serait celui de l'ancien), ou un second export a rattaché le sien (l'un des deux
    resterait orphelin). L'`UPDATE` conditionnel refuse, `409 pdf_concurrent`, le PDF produit
    part à la corbeille et rien n'est journalisé.

    Le changement est fait dans la transaction de l'export, juste avant le rattachement : c'est
    ce que verrait l'`UPDATE` si l'autre requête l'avait validé entre-temps.
    """
    from sqlalchemy import update

    from app.services.generation import export_pdf

    document = _generer(client, entetes_manage, etude, type_ce).json()
    vrai_referencer = export_pdf._referencer_pdf
    produits: list[str] = []

    def _changer_pendant(session: Session, **kwargs: Any) -> None:
        produits.append(kwargs["fichier"].id)
        session.execute(update(Document).where(Document.id == document["id"]).values(**changement))
        vrai_referencer(session, **kwargs)

    monkeypatch.setattr(export_pdf, "_referencer_pdf", _changer_pendant)

    reponse = client.post(f"{DOCUMENTS}/{document['id']}/pdf", headers=entetes_manage)

    assert _erreur(reponse, 409)["details"]["raison"] == "pdf_concurrent"
    assert len(produits) == 1
    assert _a_la_corbeille(drive_simule, produits[0]) is True
    db.expire_all()
    assert db.get(Document, document["id"]).pdf_drive_file_id != produits[0]
    assert not evenements_audit(db, action=audit.ACTION_DOCUMENT_EXPORT_PDF)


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


def test_gen06_regenerer_un_brouillon_en_change_l_auteur(
    client, entetes, principal_manage, etude, type_ce, drive_simule, docs_slides_simule
):
    """L'auteur d'un document est celui de son fichier actuel ; le précédent reste au journal."""
    premier = _generer(client, entetes(principal_manage), etude, type_ce).json()
    autre = replace(principal_manage, membre_id="membre-second")

    second = _generer(client, entetes(autre), etude, type_ce).json()

    assert (premier["cree_par"], second["cree_par"]) == ("membre-gestionnaire", "membre-second")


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

    from app.services.generation import ecriture

    premier = _generer(client, entetes_manage, etude, type_ce).json()
    vrai_remplacements = ecriture._remplacements

    def _envoyer_pendant(preparation: Any) -> Any:
        brouillon = preparation.regeneration.document
        object_session(brouillon).execute(
            update(Document).where(Document.id == brouillon.id).values(statut="envoye")
        )
        return vrai_remplacements(preparation)

    monkeypatch.setattr(ecriture, "_remplacements", _envoyer_pendant)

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


def test_gen06_ce_signee_apercu_et_refus_demandent_confirmation_et_avenant_puis_nouvelle_ce(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule, db: Session
):
    """Le parcours de la fenêtre sur une CE signée, en trois temps :

    1. l'aperçu pose la confirmation comme une demande (§5.7), avec l'avenant suggéré et son
       document, sans retirer la possibilité de générer ;
    2. « régénération d'un document signé → confirmation proposant l'avenant » (AV pour une CE),
       lu dans les liens du référentiel (§15.14) : sans confirmation, refus, rien de copié ;
    3. « après confirmation, deux documents, l'ancien intact » ; chaque cas est journalisé.
    """
    signe = _generer(client, entetes_manage, etude, type_ce).json()
    _passer_a(client, entetes_manage, signe["id"], "envoye", "signe")
    avenant_suggere = {
        "id": type_av.id,
        "code": "CEAV",
        "code_affiche": "CE AV",
        "libelle": type_av.libelle,
    }

    # 1. L'aperçu.
    apercu = _simuler(client, entetes_manage, etude, type_ce).json()
    assert _sans_acompte(apercu["demandes"]) == [
        {"sorte": "confirmation", "document_id": signe["id"], "avenant": avenant_suggere}
    ], "aperçu : la confirmation demandée, avec l'avenant suggéré"
    assert apercu["regeneration"]["issue"] == "confirmation", "aperçu : issue de la régénération"
    assert "confirmation_requise" not in apercu["regeneration"], "aperçu : pas de refus"
    # La confirmation se donne à la génération : elle ne retire pas la possibilité de générer.
    assert apercu["generation_possible"] is True, "aperçu : génération possible"

    # 2. La génération sans confirmation.
    drive_simule.appels.clear()
    reponse = _generer(client, entetes_manage, etude, type_ce)

    details = _erreur(reponse, 422)["details"]
    assert details["errors"][0]["type"] == "confirmation_requise", "refus sans confirmation"
    assert details["avenant"] == avenant_suggere, "refus sans confirmation : l'avenant suggéré"
    assert "avenant" in details["errors"][0]["msg"].lower(), "refus sans confirmation : message"
    assert drive_simule.parametres("copy") == [], "refus sans confirmation : rien de copié"

    # 3. La génération confirmée.
    nouveau = _generer(client, entetes_manage, etude, type_ce, confirmation=True).json()

    assert nouveau["id"] != signe["id"], "après confirmation : un nouveau document"
    assert nouveau["statut"] == "brouillon", "après confirmation : le nouveau en brouillon"
    ancien = db.get(Document, signe["id"])
    assert ancien.statut == "signe", "après confirmation : l'ancien reste signé"
    assert ancien.drive_file_id == signe["drive_file_id"], "après confirmation : ancien fichier"
    assert _a_la_corbeille(drive_simule, signe["drive_file_id"]) is False, (
        "après confirmation : l'ancien fichier hors de la corbeille"
    )
    assert evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)[-1].details["choix"] == (
        "nouveau"
    ), "après confirmation : journalisé comme un nouveau document"


def test_gen06_une_cible_en_cours_de_signature_ne_se_regenere_pas(
    client,
    entetes_manage,
    etude,
    type_ce,
    type_rm,
    drive_simule,
    docs_slides_simule,
    db: Session,
    fixer_retribution,
):
    """Un document en signature électronique peut revenir en brouillon (refus, expiration,
    annulation) : la génération de sa cible attend la fin du dossier, même confirmée — refus
    avant toute copie. Une autre cible, ou un dossier clos, ne bloquent rien."""
    fixer_retribution(55)
    ce = _generer(client, entetes_manage, etude, type_ce).json()
    _passer_a(client, entetes_manage, ce["id"], "envoye")
    ouvert = dossier_signature(db.get(Document, ce["id"]))
    db.add(ouvert)
    db.commit()
    drive_simule.appels.clear()

    reponse = _generer(client, entetes_manage, etude, type_ce, confirmation=True)

    details = _erreur(reponse, 409)["details"]
    assert details == {"raison": "signature_en_cours", "document_id": ce["id"]}
    assert drive_simule.parametres("copy") == [], "refus avant toute copie"
    # Une autre cible de la même étude se génère.
    rm = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)
    assert rm.status_code == 201, rm.text

    # Le dossier clos, la cible se régénère (après confirmation : le document est envoyé).
    ouvert.statut, ouvert.termine_le = "annule", ouvert.envoye_le
    db.commit()
    nouveau = _generer(client, entetes_manage, etude, type_ce, confirmation=True)
    assert nouveau.status_code == 201, nouveau.text


def test_gen06_un_document_seulement_envoye_ne_suggere_pas_d_avenant(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule
):
    """Seul un document signé reçoit un avenant (§15.14) : envoyé, la confirmation reste due,
    sans suggestion."""
    ce = _generer(client, entetes_manage, etude, type_ce).json()
    _passer_a(client, entetes_manage, ce["id"], "envoye")

    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert _sans_acompte(apercu["demandes"]) == [
        {"sorte": "confirmation", "document_id": ce["id"], "avenant": None}
    ]


def test_gen06_un_document_intervenant_ne_regenere_que_celui_du_meme_intervenant(
    client,
    entetes_manage,
    etude,
    type_rm,
    drive_simule,
    docs_slides_simule,
    contacts_hubspot,
    db: Session,
    fixer_retribution,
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
    fixer_retribution(55)
    fixer_retribution(55, contact=autre)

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
    # Un brouillon généré se remplace sans accord : aucune demande de confirmation.
    assert _sans_acompte(apercu["demandes"]) == []
    assert apercu["regeneration"]["document"]["statut"] == "brouillon"


def _passer_a(client, entetes, document_id: int, *statuts: str) -> None:
    """Fait suivre la machine à états au document (DATA-03) : `brouillon → envoye → signe`."""
    for statut in statuts:
        reponse = client.patch(
            f"{DOCUMENTS}/{document_id}/statut", headers=entetes, json={"statut": statut}
        )
        assert reponse.status_code == 200, reponse.text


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


# --- GEN-08 — un document qui imprime le taux le lit, il ne le règle pas -------------------
#
# Le réglage du taux, dans l'onglet « Intervenants », est éprouvé dans `test_retribution.py`.


def test_gen08_un_rm_sans_retribution_est_refuse_en_renvoyant_a_la_fenetre(
    client, entetes_manage, etude, type_rm, drive_simule
):
    """« RM sans taux enregistré → génération refusée, la donnée manquante renvoyant à
    l'onglet » : origine `retribution` (GEN-04), lue aussi dans l'admin — qui n'a pas l'onglet,
    d'où la carte nommée."""
    reponse = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT)

    details = _erreur(reponse, 409)["details"]
    manquante = next(d for d in details["donnees_manquantes"] if d["cle"] == "taux")
    assert manquante["origine"] == "retribution"
    assert "« Intervenants »" in manquante["message"]
    assert "carte d'étude" in manquante["message"]
    assert drive_simule.parametres("copy") == []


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
    from app.services.generation import ecriture

    def _echouer(*args: Any, **kw: Any):
        raise RuntimeError("insertion refusée")

    monkeypatch.setattr(ecriture, "_referencer", _echouer)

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

    from app.services.generation import ecriture

    premier = _generer(client, entetes_manage, etude, type_ce).json()

    vrai_commit = SessionSqlAlchemy.commit
    vrai_referencer = ecriture._referencer
    etat = {"reference": False}

    def _referencer_puis_casser(*args: Any, **kw: Any):
        document = vrai_referencer(*args, **kw)
        etat["reference"] = True
        return document

    def _commit(self: Any) -> None:
        if etat["reference"]:
            raise RuntimeError("commit refusé")
        vrai_commit(self)

    monkeypatch.setattr(ecriture, "_referencer", _referencer_puis_casser)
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

    from app.services.generation import export_pdf

    monkeypatch.setattr(
        export_pdf, "_referencer_pdf", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("non"))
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
    type_rm,
    drive_simule,
):
    """Un `write` n'a pas accès au référentiel (ADM-03) : la liste arrive avec le contexte —
    les types semés sans template (NDA, PVF…) n'y sont pas."""
    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()

    assert [t["code"] for t in contexte["types_generables"]] == ["CE", "RM"]
    # La cible, et elle seule, range le type dans la carte : la famille n'est plus servie.
    assert contexte["types_generables"] == [
        {
            "id": type_ce.id,
            "code": "CE",
            "code_affiche": "CE",
            "libelle": type_ce.libelle,
            "cible": "etude",
        },
        {
            "id": type_rm.id,
            "code": "RM",
            "code_affiche": "RM",
            "libelle": type_rm.libelle,
            "cible": "intervenant",
        },
    ]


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


def test_hub08_la_carte_apercoit_avant_de_generer(
    client, requete_carte, liaison_carte, entetes_write, etude, type_rm, drive_simule
):
    """L'aperçu de la carte est le même que celui de l'admin, taux manquant compris."""
    reponse = requete_carte(
        CHEMIN_CARTE_SIMULATION,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_rm.id,
            "hubspot_contact_id": INTERVENANT,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    assert apercu["type_code"] == "RM"
    assert [d["origine"] for d in apercu["donnees_manquantes"]] == ["retribution"]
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

    from app.services.generation import ecriture

    ce = _ce_signee(client, entetes_manage, etude, type_ce)
    vrai_remplacements = ecriture._remplacements

    def _avenant_pendant(preparation: Any) -> Any:
        session = object_session(preparation.parent)
        session.add(
            Document(
                etude_id=etude.id,
                type_document_id=type_av.id,
                drive_file_id="AV-CONCURRENT",
                nom_fichier="0421 - CE AV1 - Avenant CEAV",
                statut="brouillon",
                origine="genere",
                document_parent_id=ce["id"],
            )
        )
        session.flush()
        return vrai_remplacements(preparation)

    monkeypatch.setattr(ecriture, "_remplacements", _avenant_pendant)

    reponse = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"])

    assert _erreur(reponse, 409)["details"]["raison"] == "avenant_concurrent"
    monkeypatch.undo()
    copies = [f for f in drive_simule.fichiers if f["name"] == "0421 - CE AV1 - Avenant CEAV"]
    assert copies
    assert _a_la_corbeille(drive_simule, str(copies[-1]["id"])) is True


def test_un_avenant_d_un_autre_type_cree_pendant_la_copie_ne_prend_pas_le_rang(
    client,
    entetes_manage,
    etude,
    type_ce,
    type_av,
    make_type_document,
    drive_simule,
    docs_slides_simule,
    monkeypatch,
):
    """§15.27 : chaque type d'avenant se numérote à part. Une rupture de la CE créée pendant la
    copie ne prend pas le rang de l'CEAV1 : la génération aboutit."""
    from sqlalchemy.orm import object_session

    from app.services.generation import ecriture

    ce = _ce_signee(client, entetes_manage, etude, type_ce)
    rupture = make_type_document(code="RUPT", libelle="Rupture")
    vrai_remplacements = ecriture._remplacements

    def _rupture_pendant(preparation: Any) -> Any:
        session = object_session(preparation.parent)
        session.add(
            Document(
                etude_id=etude.id,
                type_document_id=rupture.id,
                drive_file_id="RUPT-CONCURRENTE",
                nom_fichier="0421 - RUPT1 - Rupture",
                statut="brouillon",
                origine="genere",
                document_parent_id=ce["id"],
            )
        )
        session.flush()
        return vrai_remplacements(preparation)

    monkeypatch.setattr(ecriture, "_remplacements", _rupture_pendant)

    reponse = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"])

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["nom_fichier"] == "0421 - CE AV1 - Avenant CEAV"


def test_gen06_deux_premieres_generations_simultanees_ne_font_qu_un_brouillon(
    client, entetes_manage, etude, type_ce, drive_simule, docs_slides_simule, monkeypatch
):
    """Aucun brouillon à la préparation, donc rien à remplacer : une génération concurrente du
    même type pour la même cible crée le sien pendant la copie. La base n'admet qu'un brouillon
    généré par cible (`uq_documents_brouillon_genere`) : la seconde est refusée, sa copie part à
    la corbeille (NFR-06)."""
    from sqlalchemy.orm import object_session

    from app.services.generation import ecriture

    vrai_remplacements = ecriture._remplacements

    def _brouillon_pendant(preparation: Any) -> Any:
        session = object_session(preparation.etude)
        session.add(
            Document(
                etude_id=etude.id,
                type_document_id=type_ce.id,
                drive_file_id="CE-CONCURRENTE",
                nom_fichier="0421 - CE - Convention d'étude",
                statut="brouillon",
                origine="genere",
            )
        )
        session.flush()
        return vrai_remplacements(preparation)

    monkeypatch.setattr(ecriture, "_remplacements", _brouillon_pendant)

    reponse = _generer(client, entetes_manage, etude, type_ce)

    corps = _erreur(reponse, 409)
    assert corps["details"]["raison"] == "brouillon_concurrent"
    assert corps["details"]["contrainte"] == "uq_documents_brouillon_genere"
    assert _a_la_corbeille(drive_simule, _copie_du_template(drive_simule)) is True


def test_avenant_genere_depuis_une_ce_signee_porte_son_rang(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule, db: Session
):
    """AV1 puis AV2 : rattachés à la CE, numérotés dans l'ordre, journalisés avec leur parent."""
    ce = _ce_signee(client, entetes_manage, etude, type_ce)

    apercu = _simuler(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()
    av1 = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"])

    assert apercu["nom_fichier"] == "0421 - CE AV1 - Avenant CEAV"
    assert apercu["regeneration"] is None
    assert av1.status_code == 201, av1.text
    av1 = av1.json()
    assert av1["document_parent_id"] == ce["id"]
    assert av1["nom_fichier"] == "0421 - CE AV1 - Avenant CEAV"
    assert av1["types_avenant_possibles"] == []
    assert docs_slides_simule.texte(av1["drive_file_id"]) == "Avenant 1."
    details = evenements_audit(db, action=audit.ACTION_DOCUMENT_GENERATION)[-1].details
    assert details["document_parent_id"] == ce["id"]

    # Un avenant signé n'appelle aucune confirmation : en refaire un, c'est faire le suivant.
    _passer_a(client, entetes_manage, av1["id"], "envoye", "signe")
    av2 = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()
    assert av2["nom_fichier"] == "0421 - CE AV2 - Avenant CEAV"

    liste = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()
    parent = next(d for d in liste["items"] if d["id"] == ce["id"])
    rangs = {d["id"]: d["rang_avenant"] for d in liste["items"]}
    assert (rangs[ce["id"]], rangs[av1["id"]], rangs[av2["id"]]) == (None, 1, 2)
    assert parent["types_avenant_possibles"] == [
        {"id": type_av.id, "code": "CEAV", "code_affiche": "CE AV", "libelle": "Avenant CEAV"}
    ]


def test_avenant_rang_tient_a_un_recul_de_l_horloge(
    client, entetes_manage, etude, type_ce, type_av, drive_simule, docs_slides_simule, db: Session
):
    """AV2 horodaté avant AV1 (l'horloge murale a reculé entre les deux) : AV2 reste le second."""
    ce = _ce_signee(client, entetes_manage, etude, type_ce)
    av1 = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()
    _passer_a(client, entetes_manage, av1["id"], "envoye", "signe")
    document_av1 = db.get(Document, av1["id"])
    assert document_av1 is not None
    document_av1.created_at = datetime(2999, 1, 1, tzinfo=UTC)
    db.commit()

    av2 = _generer(client, entetes_manage, etude, type_av, document_parent_id=ce["id"]).json()

    assert av2["nom_fichier"] == "0421 - CE AV2 - Avenant CEAV"
    liste = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()
    rangs = {d["id"]: d["rang_avenant"] for d in liste["items"]}
    assert (rangs[av1["id"]], rangs[av2["id"]]) == (1, 2)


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
    assert second["nom_fichier"] == "0421 - CE AV1 - Avenant CEAV"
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


def test_gen06_rm_signe_suggere_l_arm_qui_reprend_son_intervenant_sans_le_laisser_changer(
    client,
    entetes_manage,
    etude,
    type_rm,
    type_arm,
    drive_simule,
    docs_slides_simule,
    fixer_retribution,
):
    """Un RM signé, en trois temps :

    1. son aperçu suggère l'avenant d'un RM : « AV pour une CE ou un BC, RMAV pour un RM » ;
    2. l'aperçu de l'ARM sert l'intervenant du RM, non modifiable (§5.7) ;
    3. l'ARM généré reprend cet intervenant, et un autre est refusé
       (`intervenant_different_du_parent`).
    """
    fixer_retribution(55)
    rm = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT).json()
    _passer_a(client, entetes_manage, rm["id"], "envoye", "signe")

    # 1. L'aperçu du RM signé.
    apercu = _simuler(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT).json()
    assert apercu["regeneration"]["issue"] == "confirmation", "aperçu du RM : confirmation due"
    # Après la désignation de l'intervenant, la confirmation, en dernier (§5.7).
    assert [demande["sorte"] for demande in apercu["demandes"]] == [
        "intervenant",
        "confirmation",
    ], "aperçu du RM : l'intervenant, puis la confirmation"
    confirmation = apercu["demandes"][-1]
    assert confirmation["avenant"]["code"] == "RMAV", "aperçu du RM : avenant suggéré RMAV"
    assert confirmation["document_id"] == rm["id"], "aperçu du RM : document à compléter"

    # 2. L'aperçu de l'ARM, avant sa génération.
    apercu_arm = _simuler(
        client, entetes_manage, etude, type_arm, document_parent_id=rm["id"]
    ).json()
    assert apercu_arm["demandes"] == [
        {
            "sorte": "intervenant",
            "hubspot_contact_id": INTERVENANT,
            "modifiable": False,
            "options": [INTERVENANT],
        }
    ], "aperçu de l'ARM : l'intervenant du RM, non modifiable"
    assert apercu_arm["generation_possible"] is True, "aperçu de l'ARM : génération possible"

    # 3. La génération de l'ARM.
    arm = _generer(client, entetes_manage, etude, type_arm, document_parent_id=rm["id"])
    autre = _generer(
        client,
        entetes_manage,
        etude,
        type_arm,
        document_parent_id=rm["id"],
        hubspot_contact_id="C-AUTRE",
    )

    assert arm.status_code == 201, f"génération de l'ARM : {arm.text}"
    assert arm.json()["hubspot_contact_id"] == INTERVENANT, "génération de l'ARM : intervenant"
    # Le RM est le premier de l'étude : son intervenant est le n° 1 (§15.29).
    assert rm["nom_fichier"] == "0421 - RM1 - Récapitulatif de mission", "nom du RM"
    assert arm.json()["nom_fichier"] == "0421 - RM1 AV1 - Avenant RMAV", "nom de l'ARM"
    assert (
        _erreur(autre, 422)["details"]["errors"][0]["type"] == "intervenant_different_du_parent"
    ), "ARM pour un autre intervenant : refusé"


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
        {"id": type_av.id, "code": "CEAV", "code_affiche": "CE AV", "libelle": "Avenant CEAV"}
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


# --- Demandes de la fenêtre (§5.7) : ce que la fenêtre demande, le serveur le décide ----------
# Ailleurs, dans leur parcours : la confirmation d'une CE signée
# (`test_gen06_ce_signee_apercu_…`), l'intervenant non modifiable d'un ARM
# (`test_gen06_rm_signe_…`), le livrable d'un PVFR (`test_documents_livrable.py`).


def _sans_acompte(demandes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Les demandes hors fenêtre d'acompte, qu'une CE pose toujours (GEN-18,
    `tests/test_acompte.py`)."""
    return [demande for demande in demandes if demande["sorte"] != "acompte"]


def test_demandes_un_document_d_etude_ne_demande_rien(
    client, entetes_manage, etude, type_pc, drive_simule
):
    """Cible `etude`, sans régénération : rien d'autre que la fenêtre d'acompte d'une PC
    (GEN-18), et la génération est possible — un template qui n'imprime pas l'acompte
    n'attend pas qu'il soit enregistré."""
    apercu = _simuler(client, entetes_manage, etude, type_pc).json()

    assert [demande["sorte"] for demande in apercu["demandes"]] == ["acompte"]
    assert _sans_acompte(apercu["demandes"]) == []
    assert apercu["generation_possible"] is True


def test_demandes_un_rm_sans_intervenant_le_demande_sans_rien_lire_d_autre(
    client, entetes_manage, etude, type_rm, drive_simule
):
    """L'aperçu ne refuse pas l'intervenant manquant : il le **demande**, avec les intervenants
    de l'étude, et s'arrête là — ni template lu, ni copie, ni données manquantes."""
    reponse = _simuler(client, entetes_manage, etude, type_rm)

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()
    assert apercu["demandes"] == [
        {
            "sorte": "intervenant",
            "hubspot_contact_id": None,
            "modifiable": True,
            "options": [INTERVENANT],
        }
    ]
    assert apercu["generation_possible"] is False
    assert apercu["donnees_manquantes"] == []
    assert apercu["regeneration"] is None
    assert apercu["nom_fichier"] == "0421 - RM - Récapitulatif de mission"
    assert drive_simule.parametres("get") == []
    assert drive_simule.parametres("copy") == []


def test_demandes_un_rm_avec_intervenant_est_repondu_et_modifiable(
    client, entetes_manage, etude, type_rm, drive_simule, fixer_retribution
):
    fixer_retribution(55)

    apercu = _simuler(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT).json()

    assert apercu["demandes"] == [
        {
            "sorte": "intervenant",
            "hubspot_contact_id": INTERVENANT,
            "modifiable": True,
            "options": [INTERVENANT],
        }
    ]
    assert apercu["generation_possible"] is True


def test_demandes_un_intervenant_etranger_a_l_etude_reste_refuse(
    client, entetes_manage, etude, type_rm, drive_simule
):
    """Une réponse n'échappe pas à l'invariant de MET-16 : seule l'absence se demande."""
    reponse = _simuler(client, entetes_manage, etude, type_rm, hubspot_contact_id="C-INCONNU")

    assert reponse.status_code == 422, reponse.text


def test_demandes_la_carte_recoit_les_memes_demandes(
    requete_carte, liaison_carte, entetes_write, etude, type_rm, drive_simule
):
    """HUB-09 : la carte rend la même demande que l'admin, par la même construction."""
    reponse = requete_carte(
        CHEMIN_CARTE_SIMULATION,
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "type_document_id": type_rm.id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert [demande["sorte"] for demande in reponse.json()["demandes"]] == ["intervenant"]


# --------------------------------------------------------------------------------------
# Nommage (§15.29) : rupture unique et sans numéro, numéro d'intervenant figé, références
# --------------------------------------------------------------------------------------


def _type_rupture(db: Session, type_reference, drive_simule):
    """La rupture de la CE, dont le template imprime sa référence et celle de la CE."""
    type_document = type_reference(
        "CERU",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CERU", racine=RACINE_DRIVE, texte="Rupture {{ref}} de {{origine}}."
        ),
    )
    rattacher_balise(db, type_document, "ref", "document.reference")
    rattacher_balise(db, type_document, "origine", "avenant.reference_origine")
    return type_document


def test_nommage_une_rupture_n_a_pas_de_numero_et_reste_unique(
    client, entetes_manage, etude, type_ce, type_reference, drive_simule, docs_slides_simule, db
):
    """§15.29 : la rupture de la CE est `0421/CE/RU`, nommée « 0421 - CE RU - … » ; son
    brouillon se régénère, mais une seconde, la première envoyée, est refusée."""
    ce = _ce_signee(client, entetes_manage, etude, type_ce)
    type_ru = _type_rupture(db, type_reference, drive_simule)

    premiere = _generer(client, entetes_manage, etude, type_ru, document_parent_id=ce["id"])
    assert premiere.status_code == 201, premiere.text
    premiere = premiere.json()
    assert premiere["nom_fichier"] == ("0421 - CE RU - Avenant de rupture de la convention d'étude")
    assert premiere["rang_avenant"] is None
    assert docs_slides_simule.texte(premiere["drive_file_id"]) == "Rupture 0421/CE/RU de 0421/CE."

    regeneree = _generer(client, entetes_manage, etude, type_ru, document_parent_id=ce["id"])
    assert regeneree.status_code == 201, regeneree.text
    assert regeneree.json()["id"] == premiere["id"]

    _passer_a(client, entetes_manage, premiere["id"], "envoye")
    seconde = _generer(client, entetes_manage, etude, type_ru, document_parent_id=ce["id"])
    corps = _erreur(seconde, 409)
    assert corps["details"]["raison"] == "rupture_deja_engagee"
    assert "il ne peut en avoir qu'un" in corps["message"]
    liste = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()
    origine = next(d for d in liste["items"] if d["id"] == ce["id"])
    assert "CERU" not in [t["code"] for t in origine["types_avenant_possibles"]]


def test_nommage_le_rm_porte_le_numero_fige_de_son_intervenant(
    client,
    entetes_manage,
    etude,
    type_rm,
    type_arm,
    make_document,
    drive_simule,
    docs_slides_simule,
    fixer_retribution,
    db: Session,
):
    """§15.29 : un autre intervenant a reçu le premier RM de l'étude (n° 1) ; celui de
    l'intervenant est donc le n° 2. Régénéré après signature, son RM garde ce numéro, que son
    avenant reprend (`0421/RM2/AV1`)."""
    fixer_retribution(55)
    autre = make_document(etude=etude, type_document=type_rm, hubspot_contact_id="C-AUTRE")
    autre.numero_intervenant = 1
    db.commit()
    rattacher_balise(db, type_arm, "ref", "document.reference")
    rattacher_balise(db, type_arm, "num", "intervenant.numero")
    type_arm.template_drive_file_id = drive_simule.deposer_template(
        "Modèle RMAV numéroté", racine=RACINE_DRIVE, texte="{{ref}} n° {{num}} ({{rang}})."
    )
    db.commit()

    rm = _generer(client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT).json()
    assert rm["nom_fichier"] == "0421 - RM2 - Récapitulatif de mission"
    assert db.get(Document, rm["id"]).numero_intervenant == 2  # type: ignore[union-attr]
    _passer_a(client, entetes_manage, rm["id"], "envoye", "signe")

    nouveau = _generer(
        client, entetes_manage, etude, type_rm, hubspot_contact_id=INTERVENANT, confirmation=True
    )
    assert nouveau.status_code == 201, nouveau.text
    assert nouveau.json()["id"] != rm["id"]
    assert nouveau.json()["nom_fichier"] == "0421 - RM2 - Récapitulatif de mission"

    avenant = _generer(client, entetes_manage, etude, type_arm, document_parent_id=rm["id"])
    assert avenant.status_code == 201, avenant.text
    assert avenant.json()["nom_fichier"] == "0421 - RM2 AV1 - Avenant RMAV"
    assert docs_slides_simule.texte(avenant.json()["drive_file_id"]) == "0421/RM2/AV1 n° 2 (1)."


# --- Plusieurs contacts « Signataire » : choisi à la génération ---------------------------

AUTRE_SIGNATAIRE = "C-SIGNATAIRE-2"


@pytest.fixture
def deux_signataires(contacts_hubspot, db: Session, type_ce, drive_simule):
    """Deux contacts portent le libellé « Signataire » ; le template de la CE imprime son nom."""
    contacts_hubspot(
        (
            *CONTACTS,
            (
                AUTRE_SIGNATAIRE,
                ("Signataire",),
                {"firstname": "Lina", "lastname": "Roux", "email": "lina@client.test"},
            ),
        )
    )
    type_ce.template_drive_file_id = drive_simule.deposer_template(
        "Modèle CE signataire", racine=RACINE_DRIVE, texte="Signé par {{signataire.nom_complet}}."
    )
    db.commit()
    rattacher_balise(db, type_ce, "signataire.nom_complet", "signataire.nom_complet")


def test_signataire_l_apercu_fait_choisir_sans_preselection(
    client, entetes_manage, etude, type_ce, deux_signataires
):
    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    (demande,) = [d for d in apercu["demandes"] if d["sorte"] == "signataire"]
    assert demande == {
        "sorte": "signataire",
        "signataire_contact_id": None,
        "options": [
            {"hubspot_contact_id": SIGNATAIRE, "nom_complet": "Paul Durand", "email": None},
            {
                "hubspot_contact_id": AUTRE_SIGNATAIRE,
                "nom_complet": "Lina Roux",
                "email": "lina@client.test",
            },
        ],
    }
    assert apercu["generation_possible"] is False
    (manquante,) = apercu["donnees_manquantes"]
    assert manquante["message"].endswith("choisissez celui qui signe ce document.")


def test_signataire_choisi_l_apercu_le_garde_et_la_generation_l_imprime_et_le_retient(
    client, entetes_manage, etude, type_ce, deux_signataires, docs_slides_simule, db: Session
):
    apercu = _simuler(
        client, entetes_manage, etude, type_ce, signataire_contact_id=AUTRE_SIGNATAIRE
    ).json()
    assert apercu["generation_possible"] is True
    assert apercu["cible"]["signataire_contact_id"] == AUTRE_SIGNATAIRE

    reponse = _generer(
        client, entetes_manage, etude, type_ce, signataire_contact_id=AUTRE_SIGNATAIRE
    )

    assert reponse.status_code == 201, reponse.text
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == "Signé par Lina ROUX."
    document = db.get(Document, reponse.json()["id"])
    assert document is not None
    assert document.signataire_contact_id == AUTRE_SIGNATAIRE


@pytest.mark.parametrize("forcer", [False, True])
def test_signataire_non_choisi_la_generation_est_refusee_meme_forcee(
    client, entetes_manage, etude, type_ce, deux_signataires, drive_simule, forcer
):
    details = _erreur(_generer(client, entetes_manage, etude, type_ce, forcer=forcer), 422)[
        "details"
    ]

    assert details["errors"][0]["loc"] == ["body", "signataire_contact_id"]
    assert details["errors"][0]["type"] == "signataire_obligatoire"
    assert drive_simule.parametres("copy") == []


def test_signataire_un_contact_sans_le_libelle_est_redemande_puis_refuse(
    client, entetes_manage, etude, type_ce, deux_signataires
):
    """L'aperçu redemande un choix qui n'est plus valable ; la génération le refuse."""
    apercu = _simuler(
        client, entetes_manage, etude, type_ce, signataire_contact_id=INTERVENANT
    ).json()
    (demande,) = [d for d in apercu["demandes"] if d["sorte"] == "signataire"]
    assert demande["signataire_contact_id"] is None
    assert apercu["cible"]["signataire_contact_id"] is None

    details = _erreur(
        _generer(client, entetes_manage, etude, type_ce, signataire_contact_id=INTERVENANT), 422
    )["details"]

    assert details["errors"][0]["type"] == "signataire_inconnu"


def test_signataire_non_choisi_la_generation_n_est_pas_forcable(
    client, entetes_manage, etude, type_ce, deux_signataires
):
    apercu = _simuler(client, entetes_manage, etude, type_ce).json()

    assert apercu["generation_forcable"] is False


def test_signataire_un_type_libre_ne_le_demande_pas(
    client, entetes_manage, etude, deux_signataires, make_type_document, drive_simule, db
):
    """Un type libre ne s'envoie pas en signature : sans balise du signataire, rien à choisir."""
    type_libre = make_type_document(code="CR")
    type_libre.template_drive_file_id = drive_simule.deposer_template(
        "Modèle CR", racine=RACINE_DRIVE, texte="Compte rendu."
    )
    db.commit()

    apercu = _simuler(client, entetes_manage, etude, type_libre).json()

    assert [d for d in apercu["demandes"] if d["sorte"] == "signataire"] == []


def test_signataire_unique_rien_a_choisir_et_le_document_le_retient(
    client, entetes_manage, etude, type_ce, db: Session
):
    apercu = _simuler(client, entetes_manage, etude, type_ce).json()
    assert [d for d in apercu["demandes"] if d["sorte"] == "signataire"] == []

    reponse = _generer(client, entetes_manage, etude, type_ce)

    assert reponse.status_code == 201, reponse.text
    document = db.get(Document, reponse.json()["id"])
    assert document is not None
    assert document.signataire_contact_id == SIGNATAIRE
