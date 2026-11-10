"""Analyse d'une convention cadre — cahier §5.6, §15.55, PHA-08, PHA-09.

Une étude CC s'analyse à partir de sa seule CC : synthèse (description, objectifs), type de
client, et deux dates écrites dans HubSpot — la dernière des dates des cartouches de signature,
et cette date plus la durée de la convention. Ni phase, ni montant, ni ligne ; aucun manque ne
bloque. Mêmes invariants que `test_analyse_documents.py` : aucun appel réseau, rien d'écrit
avant la confirmation.
"""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from app.integrations.ia import prompt
from app.models import AnalysePhasage, Document, Etude, EtudeJson
from app.schemas.etude_json.v7 import LONGUEUR_MAX_TEXTE
from app.schemas.extraction_convention_cadre import (
    LONGUEUR_MAX_OBJECTIF,
    RAISON_DESCRIPTION_TROP_LONGUE,
    RAISON_OBJECTIFS_EN_TROP,
    ExtractionConventionCadre,
    FicheConventionCadre,
)
from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import analyse_phasage, audit, convention_cadre, etudes_json
from tests import HOTE_HUBSPOT
from tests.aides import erreur, evenements_audit
from tests.conftest import MOTIF_TRANSACTION_HUBSPOT
from tests.faux_drive import MIME_PRESENTATION
from tests.phasage_exemples import PDF_PHASAGE, extraction_complete, installateur_hubspot

RACINE = "/api/v1/phasage"

#: Ce que HubSpot porte avant l'analyse : la date à laquelle ETIC a signé, sans date de fin.
DATES_HUBSPOT = {"date_signature": "2026-04-07"}


def _cc_lue(**changements: Any) -> dict[str, Any]:
    """La CC 3766 : ETIC signe le 07/04/2026, le client le 13/04/2026, pour deux ans."""
    return {
        "manques": [],
        "synthese": {
            "description": "Accompagnement de Terre & Cie dans ses projets numériques.",
            "objectifs": ["Prototyper de nouveaux services", "Auditer le site existant"],
        },
        "type_client": "entreprise",
        "dates_signature": ["2026-04-07", "2026-04-13"],
        "duree_mois": 24,
        **changements,
    }


def _programmer(ia_factice, **changements: Any) -> None:
    ia_factice.programmer(ExtractionConventionCadre.model_validate(_cc_lue(**changements)))


@pytest.fixture
def cc(make_etude) -> Etude:
    return make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CC")


@pytest.fixture
def etude_ce(make_etude) -> Etude:
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def transaction_cc(
    respx_router, transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
):
    """La transaction d'une CC, dont les propriétés s'écrivent : rend les `PATCH` reçus."""

    def _installer(**proprietes: str) -> list[dict[str, str]]:
        etat = {**DATES_HUBSPOT, **proprietes}
        ecritures: list[dict[str, str]] = []
        transaction_hubspot(type_contrat="CC", proprietes=etat)
        contacts_hubspot(())
        entreprise_hubspot()
        officiers_annuaire()

        def _ecrire(requete: httpx.Request) -> httpx.Response:
            ecrites = json.loads(requete.content)["properties"]
            ecritures.append(ecrites)
            etat.update(ecrites)
            deal_id = requete.url.path.rsplit("/", 1)[-1]
            return httpx.Response(200, json={"id": deal_id, "properties": ecrites})

        respx_router.route(
            method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
        ).mock(side_effect=_ecrire)
        return ecritures

    return _installer


def _deposer(client, entetes, etude, nature="CC", **champs):
    return client.post(
        RACINE,
        headers=entetes,
        files={"fichier": ("cc.pdf", PDF_PHASAGE, "application/pdf")},
        data={"etude_id": etude.id, "nature": nature, **champs},
    )


def _analyse(db: Session, etude) -> AnalysePhasage:
    db.expire_all()
    return db.query(AnalysePhasage).filter(AnalysePhasage.etude_id == etude.id).one()


def _json(db: Session, etude) -> dict[str, Any]:
    db.expire_all()
    return dict(db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one().payload)


def _etat(client, entetes, etude) -> dict[str, Any]:
    return client.get(f"{RACINE}/{etude.id}", headers=entetes).json()


def _document(db: Session, etude, type_reference, drive_simule, *, code="CC") -> Document:
    fichier = drive_simule.ajouter_fichier(
        f"4117 - {code}", parents=("dossier-etude",), mime_type=MIME_PRESENTATION, texte=code
    )
    document = Document(
        etude_id=etude.id,
        type_document_id=type_reference(code).id,
        drive_file_id=fichier,
        nom_fichier=f"4117 - {code}",
        statut="brouillon",
        origine="genere",
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def _fichiers_crees(drive_simule) -> list[str]:
    return [
        appel["body"]["name"]
        for appel in drive_simule.parametres("create")
        if not appel["body"].get("mimeType", "").endswith("folder")
    ]


def _correction(**champs: Any) -> dict[str, Any]:
    return {
        "convention_cadre": {
            "description": "Accompagnement numérique.",
            "objectifs": ["Prototyper"],
            "type_client": "entreprise",
            **champs,
        }
    }


# --- Dates : la dernière signature, et la durée ---------------------------------------------


def _extraction(**changements: Any) -> ExtractionConventionCadre:
    return ExtractionConventionCadre.model_validate(_cc_lue(**changements))


def test_la_date_de_signature_est_la_derniere_des_cartouches_et_la_fin_s_en_calcule():
    """§15.55, CC 3766 : 07/04/2026 et 13/04/2026 → signée le 13/04/2026, fin au 13/04/2028."""
    extraction = _extraction(dates_signature=["2026-04-13", "2026-04-07"])

    assert convention_cadre.date_signature(extraction) == date(2026, 4, 13)
    assert convention_cadre.date_fin(extraction) == date(2028, 4, 13)
    assert convention_cadre.proprietes_du_document(extraction) == {
        "date_signature": "2026-04-13",
        "date_de_fin": "2028-04-13",
    }


@pytest.mark.parametrize(
    ("dates", "duree", "attendu"),
    [
        # Une seule date lue suffit : c'est la dernière des cartouches.
        (["2026-04-13"], 24, {"date_signature": "2026-04-13", "date_de_fin": "2028-04-13"}),
        (
            ["2026-04-13", "2026-04-13"],
            24,
            {"date_signature": "2026-04-13", "date_de_fin": "2028-04-13"},
        ),
        ([], 24, {}),
        (["2026-04-07", "2026-04-13"], None, {"date_signature": "2026-04-13"}),
        # Une durée hors bornes se lit absente : la date de fin aussi, sans rejet.
        (["2026-04-13"], 120_000, {"date_signature": "2026-04-13"}),
        (["2026-04-13"], 1_201, {"date_signature": "2026-04-13"}),
        # Une date de fin qui sortirait du calendrier est absente, sans lever.
        (["9999-06-01"], 12, {"date_signature": "9999-06-01"}),
    ],
)
def test_la_date_de_signature_et_la_fin_ne_s_ecrivent_que_lues(dates, duree, attendu):
    extraction = _extraction(dates_signature=dates, duree_mois=duree)

    assert convention_cadre.proprietes_du_document(extraction) == attendu


@pytest.mark.parametrize(
    ("jour", "mois", "attendu"),
    [
        (date(2026, 1, 31), 1, date(2026, 2, 28)),
        (date(2028, 2, 29), 12, date(2029, 2, 28)),
        (date(2026, 11, 15), 3, date(2027, 2, 15)),
        (date(2026, 4, 13), 120_000, None),
        (date(9999, 12, 1), 1, None),
    ],
)
def test_ajouter_des_mois_garde_le_quantieme_ou_le_dernier_jour(jour, mois, attendu):
    assert convention_cadre.ajouter_mois(jour, mois) == attendu


# --- Le schéma d'extraction -----------------------------------------------------------------


def test_le_schema_ne_lit_ni_montant_ni_personne_ni_phase():
    """§5.6 : une CC n'a ni phase, ni montant, ni acompte, ni garantie ; personne n'y est nommé.
    Les manques viennent en dernier, comme pour le phasage."""
    proprietes = list(ExtractionConventionCadre.model_json_schema()["properties"])

    assert proprietes == ["synthese", "type_client", "dates_signature", "duree_mois", "manques"]


def test_type_dates_et_duree_ne_sont_jamais_des_manques():
    extraction = _extraction(
        manques=[
            {"champ": "type_client", "raison": "Non dit."},
            {"champ": "dates_signature[0]", "raison": "Non lue."},
            {"champ": "duree_mois", "raison": "Non écrite."},
            {"champ": "synthese.description", "raison": "Le document ne décrit pas l'objet."},
        ],
        duree_mois=0,
        type_client="",
        synthese={"description": "  ", "objectifs": []},
    )

    assert [manque.champ for manque in extraction.manques] == ["synthese.description"]
    # Côté IA, « absent » s'écrit 0 ou chaîne vide : la validation les ramène à `None`.
    assert extraction.duree_mois is None
    assert extraction.type_client is None
    assert extraction.synthese.description is None


def test_un_objectif_tient_sur_une_ligne():
    extraction = _extraction(
        synthese={"description": None, "objectifs": ["Prototyper\nde nouveaux services", "  "]}
    )

    assert extraction.synthese.objectifs == ["Prototyper de nouveaux services"]


def test_des_objectifs_hors_bornes_ne_rejettent_pas_l_analyse():
    """La sortie structurée ne garantit ni le nombre ni la longueur : un objectif trop long est
    écarté, les quinze premiers des autres retenus, et un manque facultatif le dit."""
    objectifs = ["x" * (LONGUEUR_MAX_OBJECTIF + 1), *(f"Objectif {n}" for n in range(17))]

    extraction = _extraction(synthese={"description": "Objet.", "objectifs": objectifs})

    assert extraction.synthese.objectifs == [f"Objectif {n}" for n in range(15)]
    (manque,) = extraction.manques
    assert manque.champ == "synthese.objectifs[15]"
    assert manque.raison == (
        "Un objectif du document dépasse 1 000 caractères : il n'est pas repris. "
        + RAISON_OBJECTIFS_EN_TROP
    )
    # Relu tel quel : le manque reste, sans doublon.
    relu = ExtractionConventionCadre.model_validate(extraction.model_dump(mode="json"))
    assert relu.manques == extraction.manques


def test_une_description_trop_longue_ne_rejette_pas_l_analyse():
    extraction = _extraction(
        synthese={"description": "x" * (LONGUEUR_MAX_TEXTE + 1), "objectifs": []},
        manques=[{"champ": "synthese.description", "raison": "Trop longue."}],
    )

    assert extraction.synthese.description is None
    assert [(m.champ, m.raison) for m in extraction.manques] == [
        ("synthese.description", RAISON_DESCRIPTION_TROP_LONGUE)
    ]


def test_la_fiche_reprend_le_json_sans_les_bornes_de_la_saisie():
    """MET-17 : le JSON édité librement peut porter plus de quinze objectifs, ou un objectif
    trop long — la fiche les transmet tels quels, type de client compris."""
    objectifs = ["y" * (LONGUEUR_MAX_OBJECTIF + 1), *(f"Objectif {n}" for n in range(16))]
    modele = SimpleNamespace(
        synthese=SimpleNamespace(description="Objet.", objectifs="\n".join(objectifs)),
        type_client="particulier",
    )

    fiche = convention_cadre.fiche_etude(modele)  # type: ignore[arg-type]

    assert fiche is not None
    assert fiche.synthese.objectifs == objectifs
    assert fiche.type_client == "particulier"


# --- Sources admises ------------------------------------------------------------------------


def test_une_etude_cc_n_admet_que_sa_cc():
    assert analyse_phasage.natures_admises("CC") == ["CC"]
    assert "CC" not in analyse_phasage.natures_admises("CE")
    assert "CC" not in analyse_phasage.natures_admises("BC")


def test_un_depot_de_cc_est_nomme_et_lu_par_l_analyse_de_la_cc(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    """PHA-08 : `<identifiant> - CC (source) - <titre>.pdf` ; l'IA reçoit le schéma, le prompt
    système et la consigne de la CC — et l'analyse, sans rien à confronter, est prête."""
    transaction_cc()
    _programmer(ia_factice)

    reponse = _deposer(client, entetes_manage, cc)

    assert reponse.status_code == 200, reponse.text
    assert _fichiers_crees(drive_simule) == ["4117 - CC (source) - Transaction.pdf"]
    (demande,) = ia_factice.appels
    assert demande.nature == "CC"
    assert demande.schema is ExtractionConventionCadre
    assert demande.consignes.systeme == prompt.PROMPT_SYSTEME_CONVENTION_CADRE
    ligne = _analyse(db, cc)
    assert (ligne.source, ligne.etat) == ("CC", "prete")


@pytest.mark.parametrize("nature", ["phasage", "PC", "CE", "BC"])
def test_sous_une_cc_aucune_autre_source_n_est_admise(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db, nature
):
    transaction_cc()

    reponse = _deposer(client, entetes_manage, cc, nature=nature)

    assert reponse.status_code == 422
    (champ,) = erreur(reponse)["details"]["errors"]
    assert (champ["loc"][-1], champ["type"]) == ("nature", "nature_non_admise")
    assert _fichiers_crees(drive_simule) == []
    assert db.query(AnalysePhasage).count() == 0


def test_une_cc_ne_se_lit_pas_sous_une_ce(
    client,
    entetes_manage,
    etude_ce,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    drive_simule,
    ia_factice,
    type_reference,
    db,
):
    installateur_hubspot(
        transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
    )()
    document = _document(db, etude_ce, type_reference, drive_simule)

    depose = _deposer(client, entetes_manage, etude_ce)
    lance = client.post(
        f"{RACINE}/{etude_ce.id}/document",
        headers=entetes_manage,
        json={"document_id": document.id},
    )

    assert depose.status_code == 422
    assert lance.status_code == 409
    assert erreur(lance)["details"]["raison"] == "document_non_analysable"
    assert db.query(AnalysePhasage).count() == 0


def test_la_cc_de_l_etude_est_proposee_et_s_analyse_sans_fichier_depose(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, type_reference, db
):
    """PHA-08 : la CC référencée est exportée pour la seule analyse ; une PC ne l'est pas."""
    transaction_cc()
    document = _document(db, cc, type_reference, drive_simule)
    pc = _document(db, cc, type_reference, drive_simule, code="PC")
    _programmer(ia_factice)

    etat = _etat(client, entetes_manage, cc)
    proposes = etat["documents_analysables"]
    refuse = client.post(
        f"{RACINE}/{cc.id}/document", headers=entetes_manage, json={"document_id": pc.id}
    )
    lance = client.post(
        f"{RACINE}/{cc.id}/document", headers=entetes_manage, json={"document_id": document.id}
    )

    assert [propose["id"] for propose in proposes] == [document.id]
    # L'admin propose au dépôt les natures que l'étude admet, celles de la page de dépôt.
    assert (etat["phasage_attendu"], etat["natures"]) == (False, ["CC"])
    assert refuse.status_code == 409
    assert "seule la convention cadre" in erreur(refuse)["message"]
    assert lance.status_code == 200, lance.text
    assert (lance.json()["source"], lance.json()["document_id"]) == ("CC", document.id)
    assert _fichiers_crees(drive_simule) == []


# --- Aperçu, manques, correction ------------------------------------------------------------


def test_l_apercu_annonce_la_synthese_le_type_de_client_et_les_deux_dates(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    """PHA-09 : « ce qui change » par bloc — synthèse et type de client seulement —, puis les
    deux dates marquées d'un « ! », la date de fin calculée comprise. Aucun montant."""
    transaction_cc()
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)

    analyse = _etat(client, entetes_manage, cc)["analyse"]

    assert analyse["etat"] == "prete"
    assert analyse["manques"] == []
    changements = analyse["apercu"]["changements"]
    assert [bloc["bloc"] for bloc in changements["differences"]] == ["synthese", "type_client"]
    assert changements["proprietes_hubspot"] == [
        {
            "propriete": "date_signature",
            "libelle": "Date de signature",
            "actuelle": "07/04/2026",
            "nouvelle": "13/04/2026",
        },
        {
            "propriete": "date_de_fin",
            "libelle": "Date de fin d'étude",
            "actuelle": None,
            "nouvelle": "13/04/2028",
        },
    ]
    assert changements["avertissement_montant"] is None
    assert analyse["apercu"]["json_etude"]["synthese"]["objectifs"] == (
        "Prototyper de nouveaux services\nAuditer le site existant"
    )


def test_les_manques_d_une_cc_sont_facultatifs(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    """Ni description ni objectifs : l'analyse est prête et s'applique, ses manques sont
    facultatifs — la génération les redemandera (GEN-20)."""
    ecritures = transaction_cc()
    _programmer(
        ia_factice,
        synthese={"description": None, "objectifs": []},
        manques=[
            {"champ": "synthese.description", "raison": "Le document ne décrit pas l'objet."},
            {"champ": "synthese.objectifs", "raison": "Le document n'énonce aucun objectif."},
        ],
    )
    _deposer(client, entetes_manage, cc)

    analyse = _etat(client, entetes_manage, cc)["analyse"]
    reponse = client.post(f"{RACINE}/{cc.id}/appliquer", headers=entetes_manage)

    assert analyse["etat"] == "prete"
    assert [(m["champ"], m["bloquant"]) for m in analyse["manques"]] == [
        ("synthese.description", False),
        ("synthese.objectifs", False),
    ]
    assert analyse["issues"] == []
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "appliquee"
    assert ecritures
    # Une synthèse vide s'écrit absente, comme la fenêtre de GEN-20 la lit : ni chaîne vide, ni
    # ligne vide — l'aperçu de ce qui change ne la dirait pas ajoutée.
    synthese = _json(db, cc)["synthese"]
    assert (synthese["description"], synthese["objectifs"]) == (None, None)


def test_les_objectifs_non_retenus_s_affichent_et_la_correction_les_leve(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    transaction_cc()
    _programmer(
        ia_factice,
        synthese={"description": "Objet.", "objectifs": [f"Objectif {n}" for n in range(16)]},
    )
    _deposer(client, entetes_manage, cc)

    analyse = _etat(client, entetes_manage, cc)["analyse"]
    corrigee = client.post(
        f"{RACINE}/{cc.id}/corriger",
        headers=entetes_manage,
        json=_correction(objectifs=[f"Objectif {n}" for n in range(15)]),
    )

    assert analyse["etat"] == "prete"
    assert [(m["champ"], m["raison"], m["bloquant"]) for m in analyse["manques"]] == [
        ("synthese.objectifs[15]", RAISON_OBJECTIFS_EN_TROP, False)
    ]
    assert corrigee.status_code == 200, corrigee.text
    assert corrigee.json()["manques"] == []


def test_ce_que_la_cc_ne_dit_pas_garde_la_valeur_de_l_etude(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    """PHA-09 : une analyse sans description ni objectifs laisse ceux que l'étude porte, comme
    le type de client — et « ce qui change » n'annonce aucun retrait."""
    transaction_cc()
    _programmer(ia_factice)
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)
    client.post(f"{RACINE}/{cc.id}/appliquer", headers=entetes_manage)
    avant = _json(db, cc)
    _deposer(client, entetes_manage, cc)

    # Le résultat vidé de sa synthèse et de son type de client — sans passer par la fiche,
    # que le fournisseur factice fusionnerait.
    corrigee = client.post(
        f"{RACINE}/{cc.id}/corriger",
        headers=entetes_manage,
        json=_correction(description=None, objectifs=[], type_client=None),
    )
    changements = corrigee.json()["apercu"]["changements"]
    reponse = client.post(f"{RACINE}/{cc.id}/appliquer", headers=entetes_manage)

    assert corrigee.status_code == 200, corrigee.text
    assert _analyse(db, cc).resultat["synthese"] == {"description": None, "objectifs": []}

    for bloc in changements["differences"]:
        assert (bloc["ajoutes"], bloc["modifies"], bloc["retires"]) == ([], [], []), bloc
    assert reponse.status_code == 200, reponse.text
    apres = _json(db, cc)
    assert apres["synthese"] == avant["synthese"]
    assert apres["type_client"] == "entreprise"


def test_l_application_d_une_cc_ne_lit_pas_les_contacts(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db, monkeypatch
):
    """Une CC n'écrit que ses dates : l'application ne lit de HubSpot rien de plus que la
    transaction que l'écriture relit — ni contacts, ni confrontation."""
    transaction_cc()
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)

    async def _interdite(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("lecture des contacts pour une CC")

    monkeypatch.setattr(analyse_phasage, "_lire_transaction", _interdite)
    reponse = client.post(f"{RACINE}/{cc.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text


def test_les_objectifs_s_ecrivent_et_se_relisent_un_par_ligne():
    """Le bloc `synthese` porte les objectifs d'une CC un par ligne ; aucun : absent. La relecture
    est celle de l'écriture, et d'elle seule — la fenêtre de GEN-20, la fiche de l'étude et
    l'application d'une analyse partagent la paire."""
    objectifs = ["Prototyper de nouveaux services", "Auditer le site existant"]

    texte = etudes_json.objectifs_en_texte(objectifs)

    assert texte == "Prototyper de nouveaux services\nAuditer le site existant"
    assert etudes_json.objectifs_en_lignes(texte) == objectifs
    assert etudes_json.objectifs_en_texte([]) is None
    assert etudes_json.objectifs_en_lignes(None) == []
    assert etudes_json.objectifs_en_lignes(" Prototyper \n\n  ") == ["Prototyper"]


def test_l_apercu_se_corrige_sans_appel_a_l_ia(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    transaction_cc()
    _programmer(
        ia_factice,
        synthese={"description": None, "objectifs": []},
        type_client=None,
        manques=[{"champ": "synthese.description", "raison": "Le document ne décrit rien."}],
    )
    _deposer(client, entetes_manage, cc)

    reponse = client.post(
        f"{RACINE}/{cc.id}/corriger",
        headers=entetes_manage,
        json=_correction(objectifs=["Prototyper", "Auditer"], type_client="particulier"),
    )

    assert reponse.status_code == 200, reponse.text
    analyse = reponse.json()
    assert analyse["manques"] == []  # la description saisie comble le manque
    payload = analyse["apercu"]["json_etude"]
    assert payload["synthese"]["description"] == "Accompagnement numérique."
    assert payload["synthese"]["objectifs"] == "Prototyper\nAuditer"
    assert payload["type_client"] == "particulier"
    assert len(ia_factice.appels) == 1
    (correction,) = evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION)
    assert correction.details["listes"] == ["convention_cadre"]


@pytest.mark.parametrize(
    ("corps", "statut"),
    [
        ({"phases": []}, 409),  # une CC n'a pas de phases
        (_correction(objectifs=["Deux\nlignes"]), 422),  # un objectif tient sur une ligne
        (_correction(objectifs=[f"Objectif {n}" for n in range(16)]), 422),
        ({}, 422),
    ],
)
def test_une_correction_hors_forme_est_refusee(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db, corps, statut
):
    transaction_cc()
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)
    avant = _analyse(db, cc).resultat

    reponse = client.post(f"{RACINE}/{cc.id}/corriger", headers=entetes_manage, json=corps)

    assert reponse.status_code == statut, reponse.text
    assert _analyse(db, cc).resultat == avant


def test_la_correction_d_une_cc_est_refusee_sur_un_phasage(
    client,
    entetes_manage,
    etude_ce,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    drive_simule,
    ia_factice,
    db,
):
    installateur_hubspot(
        transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
    )()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude_ce, nature="phasage")

    reponse = client.post(
        f"{RACINE}/{etude_ce.id}/corriger", headers=entetes_manage, json=_correction()
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["details"]["errors"][0]["loc"][-1] == "convention_cadre"


def test_la_synthese_d_une_cc_ne_se_corrige_que_par_convention_cadre(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    """PHA-10, §5.6 : `synthese` — la correction d'une analyse à phases — est refusée sur une CC,
    dont la synthèse va avec son type de client (`convention_cadre`) ; rien n'est rangé."""
    transaction_cc()
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)
    avant = _analyse(db, cc).resultat

    reponse = client.post(
        f"{RACINE}/{cc.id}/corriger",
        headers=entetes_manage,
        json={"synthese": {"description": "Autre.", "objectifs": None, "limites": None}},
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["details"]["errors"][0]["loc"][-1] == "synthese"
    db.expire_all()
    assert _analyse(db, cc).resultat == avant


def test_rien_ne_se_repartit_sur_une_cc(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    transaction_cc()
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)

    reponse = client.post(f"{RACINE}/{cc.id}/repartir", headers=entetes_manage, json={"phases": []})

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "analyse_sans_phases"


def test_completer_renvoie_la_fiche_de_la_cc(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    """PHA-05 : « compléter » repart du résultat conservé, dans le schéma de la CC."""
    transaction_cc()
    _programmer(ia_factice)
    _programmer(ia_factice, type_client="particulier")
    _deposer(client, entetes_manage, cc)

    reponse = client.post(
        f"{RACINE}/{cc.id}/completer",
        headers=entetes_manage,
        json={"contexte": "Le client est un particulier."},
    )

    assert reponse.status_code == 200, reponse.text
    _, second = ia_factice.appels
    assert isinstance(second.resultat_precedent, ExtractionConventionCadre)
    assert second.fiche_etude is None
    assert second.consignes.systeme == prompt.PROMPT_SYSTEME_CONVENTION_CADRE
    assert _analyse(db, cc).resultat["type_client"] == "particulier"


# --- Application ----------------------------------------------------------------------------


def test_l_application_ecrit_la_synthese_et_les_seules_dates_dans_hubspot(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, lignes_hubspot, db
):
    """§5.6, §15.55 : la synthèse et le type de client dans le JSON, `limites` gardées ; dans
    HubSpot, les deux dates et rien d'autre — ni montant, ni ligne —, journalisées."""
    ecritures = transaction_cc()
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)

    reponse = client.post(f"{RACINE}/{cc.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "appliquee"
    assert ecritures == [{"date_signature": "2026-04-13", "date_de_fin": "2028-04-13"}]
    assert lignes_hubspot.get(cc.hubspot_deal_id, {}) == {}
    payload = _json(db, cc)
    assert payload["synthese"]["description"] == (
        "Accompagnement de Terre & Cie dans ses projets numériques."
    )
    assert payload["synthese"]["objectifs"] == (
        "Prototyper de nouveaux services\nAuditer le site existant"
    )
    assert payload["type_client"] == "entreprise"
    assert payload["phasage"]["source"] == "CC"
    assert payload["phases"] == []
    assert payload["dates"] == {"signature": "2026-04-13", "fin_etude": "2028-04-13"}
    (ecrites,) = [
        e
        for e in evenements_audit(db, action=audit.ACTION_PHASAGE_MONTANTS)
        if "hubspot_apres" in e.details
    ]
    # Le journal masque toute clé qui dit « signature » : seule la date de fin s'y relit.
    assert set(ecrites.details["hubspot_apres"]) == {"date_signature", "date_de_fin"}
    assert ecrites.details["hubspot_avant"]["date_de_fin"] is None
    assert ecrites.details["hubspot_apres"]["date_de_fin"] == "2028-04-13"


def test_sans_date_lue_hubspot_garde_les_siennes(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    ecritures = transaction_cc()
    _programmer(ia_factice, dates_signature=[])
    _deposer(client, entetes_manage, cc)

    apercu = _etat(client, entetes_manage, cc)["analyse"]["apercu"]
    reponse = client.post(f"{RACINE}/{cc.id}/appliquer", headers=entetes_manage)

    assert apercu["changements"]["proprietes_hubspot"] == []
    assert reponse.status_code == 200, reponse.text
    assert ecritures == []
    assert _json(db, cc)["dates"]["signature"] == "2026-04-07"


def test_un_refus_de_hubspot_n_applique_rien(
    client,
    entetes_manage,
    cc,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    respx_router,
    drive_simule,
    ia_factice,
    db,
):
    transaction_hubspot(type_contrat="CC", proprietes=DATES_HUBSPOT)
    contacts_hubspot(())
    entreprise_hubspot()
    officiers_annuaire()
    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(return_value=httpx.Response(403, json={"status": "error", "category": "MISSING_SCOPES"}))
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)
    avant = _json(db, cc)

    reponse = client.post(f"{RACINE}/{cc.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert _json(db, cc)["synthese"] == avant["synthese"]
    assert _analyse(db, cc).etat == "prete"


def test_une_nouvelle_analyse_recoit_la_fiche_de_la_cc(
    client, entetes_manage, cc, transaction_cc, drive_simule, ia_factice, db
):
    """PHA-09 : la synthèse et le type de client appliqués partent avec l'analyse suivante."""
    transaction_cc()
    _programmer(ia_factice)
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)
    client.post(f"{RACINE}/{cc.id}/appliquer", headers=entetes_manage)

    reponse = _deposer(client, entetes_manage, cc)

    assert reponse.status_code == 200, reponse.text
    fiche = ia_factice.appels[1].fiche_etude
    assert isinstance(fiche, FicheConventionCadre)
    assert fiche.synthese.objectifs == [
        "Prototyper de nouveaux services",
        "Auditer le site existant",
    ]
    assert fiche.type_client == "entreprise"


def test_la_carte_sert_l_apercu_d_une_cc_avec_son_type_de_client(
    requete_carte,
    entetes_write,
    liaison_carte,
    client,
    entetes_manage,
    cc,
    transaction_cc,
    drive_simule,
    ia_factice,
    db,
):
    transaction_cc()
    _programmer(ia_factice)
    _deposer(client, entetes_manage, cc)

    reponse = requete_carte(
        "/api/v1/carte/phasage",
        hubspot_deal_id=cc.hubspot_deal_id,
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()["analyse"]["apercu"]
    assert apercu["type_client"] == "entreprise"
    assert apercu["phases"] == []
    assert apercu["montants_hubspot"] == {"message": None}
    assert [p["propriete"] for p in apercu["changements"]["proprietes_hubspot"]] == [
        "date_signature",
        "date_de_fin",
    ]
