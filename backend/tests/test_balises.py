"""Référentiel des balises — ADM-03, décision §15.15 (2026-10-06), NFR-04, NFR-06.

Une balise se définit **une fois** — clé unique, source, format — puis se rattache aux types de
documents qui l'emploient (`tests/test_types_document.py`). Sa source est une donnée préparée
par ETIC Docs (le catalogue de `services/resolution_balises.py`) ou une **propriété du portail
HubSpot**, `hubspot.<provenance>.<nom interne>`, que l'admin choisit dans la liste que le portail
sert. Tout est vérifié à l'enregistrement : à la génération, le template est déjà copié.

Ces tests passent par HTTP, avec les mêmes gardes que l'admin réelle ; HubSpot est simulé au
niveau HTTP (`respx`), c'est donc le vrai client qui est exercé.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import constants
from app.models import Balise, TypeDocument, TypeDocumentBalise
from app.services import audit
from tests import VARIABLES
from tests.aides import appels, erreur, evenements_audit, rattacher_balise
from tests.test_messages_utilisateur import MOTIF_INTERDIT

RACINE = "/api/v1/balises"

#: Propriétés du portail pour les entreprises, telles que HubSpot les sert : dans le désordre,
#: une masquée de l'interface, une date, une liste de choix.
PROPRIETES_ENTREPRISE: tuple[dict[str, Any], ...] = (
    {
        "name": "secteur",
        "label": "Secteur d'activité",
        "type": "enumeration",
        "groupName": "companyinformation",
        "options": [{"value": "btp", "label": "Bâtiment"}, {"value": "it", "label": "Numérique"}],
    },
    {"name": "name", "label": "Nom de l'entreprise", "type": "string"},
    {"name": "date_creation", "label": "date de création", "type": "date"},
    {"name": "hs_object_id", "label": "Identifiant", "type": "number", "hidden": True},
)


def _corps(**remplacements: Any) -> dict[str, Any]:
    return {
        "cle": "numero_etude",
        "titre": "Numéro de l'étude",
        "source": "etude.numero",
        "format": "texte",
        "description": "Numéro à 4 chiffres",
        **remplacements,
    }


def _creer(client, entetes, **remplacements: Any):
    return client.post(RACINE, headers=entetes, json=_corps(**remplacements))


def _refus(reponse) -> tuple[list[str], str]:
    """`loc` et `type` du champ refusé — et l'assurance que c'est bien un `422`."""
    assert reponse.status_code == 422, reponse.text
    (champ,) = erreur(reponse)["details"]["errors"]
    return champ["loc"], champ["type"]


def _hubspot_lu(respx_router) -> int:
    return appels(respx_router, "GET", "/crm/properties/2026-09/")


# --- Lecture ----------------------------------------------------------------------------


def test_adm03_le_referentiel_liste_les_balises_triees_avec_leurs_types(
    client, entetes_manage, type_reference, db: Session
):
    """Chaque balise est servie prête à afficher : d'où vient la donnée, son libellé, qui
    l'emploie."""
    ce = type_reference("CE")
    rm = type_reference("RM")
    rattacher_balise(db, rm, "signature", "dates.signature", "date")
    rattacher_balise(db, ce, "signature", "dates.signature", "date")
    rattacher_balise(db, rm, "intervenant", "intervenant.nom_complet")
    db.add(Balise(cle="activite", titre="Activité", source="hubspot.entreprise.secteur"))
    db.commit()

    reponse = client.get(RACINE, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    par_cle = {balise["cle"]: balise for balise in reponse.json()}
    assert list(par_cle) == ["activite", "intervenant", "signature"]
    # Types triés par code, quel que soit l'ordre des rattachements.
    assert par_cle["signature"]["types_document_ids"] == [ce.id, rm.id]
    assert par_cle["signature"]["provenance"] == "transaction"
    assert par_cle["signature"]["format_libelle"] == "Date"
    assert par_cle["signature"]["propriete_hubspot"] is None
    assert par_cle["intervenant"]["intervenant"] is True
    assert par_cle["activite"]["provenance"] == "entreprise"
    assert par_cle["activite"]["propriete_hubspot"] == "secteur"
    assert par_cle["activite"]["source_libelle"] == "Entreprise — propriété HubSpot « secteur »"
    assert par_cle["activite"]["types_document_ids"] == []
    assert par_cle["activite"]["created_at"]
    assert par_cle["activite"]["updated_at"]


def test_adm03_les_provenances_et_le_catalogue_sont_servis_a_l_editeur(client, entetes_manage):
    """L'écran range les sources par provenance — « d'où vient l'information ? » — et sait
    lesquelles ouvrent la liste des propriétés du portail."""
    reponse = client.get(f"{RACINE}/sources", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    provenances = {p["cle"]: p for p in corps["provenances"]}
    assert list(provenances) == list(constants.PROVENANCES_BALISE)
    assert {cle for cle, p in provenances.items() if p["hubspot"]} == set(
        constants.OBJETS_HUBSPOT_PAR_PROVENANCE
    )
    assert provenances["annuaire"]["libelle"] == "Bureau"
    assert corps["formats_propriete"] == ["texte", "montant", "montant_lettres", "date"]

    par_chemin = {source["chemin"]: source for source in corps["sources"]}
    assert par_chemin["dates.signature"]["format_defaut"] == "date"
    assert par_chemin["dates.signature"]["origine_libelle"] == "HubSpot"
    assert par_chemin["dates.signature"]["provenance"] == "transaction"
    assert par_chemin["entreprise.nom"]["provenance"] == "entreprise"
    assert par_chemin["president.nom_complet"]["provenance"] == "annuaire"
    assert par_chemin["phases"]["provenance"] == "phasage"
    assert par_chemin["phases"]["liste"] is True
    assert par_chemin["intervenant.taux_retribution"]["intervenant"] is True
    # Un élément d'une source indexée a ses propres formats : `phases[2].prix_phase` est un
    # montant, pas une liste — l'écran le sait dès la saisie du rang.
    assert par_chemin["phases[].prix_phase"]["formats_admis"] == ["liste"]
    assert par_chemin["phases[].prix_phase"]["formats_admis_element"] == [
        "montant",
        "montant_lettres",
    ]
    assert par_chemin["phases[].prix_phase"]["format_defaut_element"] == "montant"
    assert par_chemin["dates.signature"]["formats_admis_element"] == []
    assert par_chemin["dates.signature"]["format_defaut_element"] is None
    # Les propriétés du portail ne sont pas au catalogue : le portail les sert lui-même.
    assert not [chemin for chemin in par_chemin if chemin.startswith("hubspot.")]
    # Aucun libellé ne renvoie au cahier : ces textes s'affichent tels quels.
    textes = [s["libelle"] for s in corps["sources"]] + [p["libelle"] for p in corps["provenances"]]
    assert not [texte for texte in textes if MOTIF_INTERDIT.search(texte)]


def test_adm03_les_proprietes_du_portail_sont_servies_triees_sans_les_masquees(
    client, entetes_manage, definitions_hubspot
):
    """Le portail fait autorité sur ses propriétés : lues à chaque appel, triées par libellé
    (sans égard à la casse), celles que HubSpot masque de son interface écartées."""
    definitions_hubspot("companies", *PROPRIETES_ENTREPRISE)

    reponse = client.get(f"{RACINE}/proprietes-hubspot/entreprise", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert [p["nom"] for p in reponse.json()] == ["date_creation", "name", "secteur"]
    par_nom = {p["nom"]: p for p in reponse.json()}
    assert par_nom["date_creation"]["format_conseille"] == "date"
    assert par_nom["name"]["format_conseille"] == "texte"
    assert par_nom["secteur"]["liste_de_choix"] is True
    assert par_nom["secteur"]["groupe"] == "companyinformation"
    assert par_nom["name"]["liste_de_choix"] is False


@pytest.mark.parametrize(
    ("provenance", "objet"),
    [("transaction", "deals"), ("signataire", "contacts"), ("intervenant", "contacts")],
)
def test_adm03_chaque_provenance_hubspot_lit_les_proprietes_de_son_objet(
    client, entetes_manage, definitions_hubspot, provenance: str, objet: str
):
    route = definitions_hubspot(objet, {"name": "jobtitle", "label": "Poste"})

    reponse = client.get(f"{RACINE}/proprietes-hubspot/{provenance}", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert [p["nom"] for p in reponse.json()] == ["jobtitle"]
    assert route.call_count == 1


def test_adm03_une_provenance_qui_n_est_pas_un_objet_hubspot_est_refusee(
    client, entetes_manage, respx_router
):
    reponse = client.get(f"{RACINE}/proprietes-hubspot/phasage", headers=entetes_manage)

    assert reponse.status_code == 422, reponse.text
    assert _hubspot_lu(respx_router) == 0


def test_nfr06_le_portail_injoignable_a_la_liste_des_proprietes_repond_502(
    client, entetes_manage, definitions_hubspot
):
    definitions_hubspot("companies", statut_http=503)

    reponse = client.get(f"{RACINE}/proprietes-hubspot/entreprise", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert erreur(reponse)["details"]["service"] == "hubspot"


# --- Création ---------------------------------------------------------------------------


def test_adm03_creation_d_une_balise_normalisee_et_journalisee(client, entetes_manage, db: Session):
    reponse = _creer(
        client,
        entetes_manage,
        cle="  numero_etude ",
        titre=" Numéro de l'étude ",
        source=" etude.numero",
        description="  ",
    )

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert (corps["cle"], corps["titre"], corps["source"], corps["description"]) == (
        "numero_etude",
        "Numéro de l'étude",
        "etude.numero",
        None,
    )
    assert corps["types_document_ids"] == []
    assert corps["provenance"] == "etude"
    (entree,) = evenements_audit(db, action=audit.ACTION_BALISE_CREATION)
    assert entree.cible_type == "balise"
    assert entree.cible_id == str(corps["id"])
    assert entree.details == {"cle": "numero_etude", "source": "etude.numero", "format": "texte"}


@pytest.mark.parametrize(
    "cle",
    ["{{numero}}", "numero}", "deux\nlignes", " "],
    ids=["accolades", "accolade", "ligne", "vide"],
)
def test_adm03_une_cle_qu_un_template_ne_peut_pas_ecrire_est_refusee(
    client, entetes_manage, db: Session, cle: str
):
    loc, raison = _refus(_creer(client, entetes_manage, cle=cle))

    assert (loc, raison) == (["body", "cle"], "cle_invalide")
    assert db.scalar(select(func.count()).select_from(Balise)) == 0
    assert evenements_audit(db) == []


@pytest.mark.parametrize(
    ("titre", "raison"),
    [
        (None, "missing"),
        ("", "string_too_short"),
        ("   ", "titre_invalide"),
        ("Montant\nHT", "titre_invalide"),
    ],
    ids=["absent", "vide", "blanc", "deux_lignes"],
)
def test_adm03_une_balise_sans_titre_est_refusee(
    client, entetes_manage, db: Session, titre: str | None, raison: str
):
    corps = {champ: valeur for champ, valeur in _corps(titre=titre).items() if valeur is not None}

    loc, refus = _refus(client.post(RACINE, headers=entetes_manage, json=corps))

    assert (loc, refus) == (["body", "titre"], raison)
    assert db.scalar(select(func.count()).select_from(Balise)) == 0


def test_adm03_une_cle_deja_prise_est_refusee(client, entetes_manage, db: Session):
    """Une clé, une définition : `{{date_signature}}` veut dire la même chose partout."""
    _creer(client, entetes_manage)

    reponse = _creer(client, entetes_manage, source="etude.titre")

    assert _refus(reponse) == (["body", "cle"], "cle_deja_prise")
    assert erreur(reponse)["details"]["cle"] == "numero_etude"
    assert len(evenements_audit(db, action=audit.ACTION_BALISE_CREATION)) == 1


@pytest.mark.parametrize(
    "source",
    ["phases.titre", "hubspot.etude.numero", "hubspot.entreprise.Nom", "hubspot.entreprise"],
    ids=["hors_catalogue", "provenance_sans_objet", "nom_mal_forme", "sans_nom"],
)
def test_adm03_une_source_qui_ne_designe_rien_est_refusee_sans_consulter_le_portail(
    client, entetes_manage, respx_router, source: str
):
    reponse = _creer(client, entetes_manage, source=source)

    assert _refus(reponse) == (["body", "source"], "source_inconnue")
    assert _hubspot_lu(respx_router) == 0


@pytest.mark.parametrize(
    ("source", "format_"),
    [("phases", "date"), ("dates.signature", "liste"), ("hubspot.entreprise.name", "liste")],
)
def test_adm03_un_format_que_la_source_n_admet_pas_est_refuse(
    client, entetes_manage, respx_router, source: str, format_: str
):
    """Le couple est vérifié, pas la source seule ; une propriété du portail ne s'imprime
    jamais en liste."""
    reponse = _creer(client, entetes_manage, source=source, format=format_)

    assert _refus(reponse) == (["body", "format"], "format_incompatible")
    assert format_ not in erreur(reponse)["details"]["formats_admis"]
    assert _hubspot_lu(respx_router) == 0


def test_adm03_une_propriete_du_portail_se_verifie_sur_le_portail(
    client, entetes_manage, definitions_hubspot, db: Session
):
    route = definitions_hubspot("companies", *PROPRIETES_ENTREPRISE)

    connue = _creer(client, entetes_manage, cle="activite", source="hubspot.entreprise.secteur")
    inconnue = _creer(client, entetes_manage, cle="capital", source="hubspot.entreprise.capital")

    assert connue.status_code == 201, connue.text
    assert connue.json()["propriete_hubspot"] == "secteur"
    assert _refus(inconnue) == (["body", "source"], "propriete_inconnue")
    assert erreur(inconnue)["details"]["propriete"] == "capital"
    assert "capital" in erreur(inconnue)["message"]
    assert route.call_count == 2
    assert [b.cle for b in db.scalars(select(Balise))] == ["activite"]


@pytest.mark.parametrize("statut", [503, 403], ids=["injoignable", "acces_refuse"])
def test_nfr06_le_portail_injoignable_n_empeche_pas_d_enregistrer_une_balise(
    client, entetes_manage, definitions_hubspot, db: Session, caplog, statut: int
):
    """Bloquer la configuration sur une panne du CRM serait pire qu'une propriété mal nommée,
    que la génération signalerait de toute façon (GEN-04). L'incident est journalisé."""
    definitions_hubspot("contacts", statut_http=statut)
    caplog.set_level(logging.WARNING, logger="app.services.balises")

    reponse = _creer(client, entetes_manage, cle="poste", source="hubspot.signataire.jobtitle")

    assert reponse.status_code == 201, reponse.text
    assert evenements_audit(db, action=audit.ACTION_BALISE_CREATION)
    journal = [r for r in caplog.records if "non vérifiée" in r.getMessage()]
    assert [(r.service, r.objet) for r in journal] == [("hubspot", "contacts")]


# --- Modification -----------------------------------------------------------------------


def test_adm03_une_balise_modifiee_change_pour_tous_les_types_qui_l_emploient(
    client, entetes_manage, type_reference, db: Session
):
    """C'est l'intérêt d'une définition unique : les types suivent. Le journal garde ce qui
    a changé et sa valeur d'avant."""
    ce = type_reference("CE")
    av = type_reference("CEAV")
    balise = rattacher_balise(db, ce, "date_signature", "dates.signature", "date")
    rattacher_balise(db, av, "date_signature", "dates.signature", "date")

    reponse = client.put(
        f"{RACINE}/{balise.id}",
        headers=entetes_manage,
        json=_corps(cle="date_signature", source="dates.fin_etude", format="date"),
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["source"] == "dates.fin_etude"
    assert reponse.json()["types_document_ids"] == [ce.id, av.id]
    for type_document in (ce, av):
        lues = client.get(
            f"/api/v1/types-document/{type_document.id}/balises", headers=entetes_manage
        )
        assert [b["source"] for b in lues.json()] == ["dates.fin_etude"]
    (entree,) = evenements_audit(db, action=audit.ACTION_BALISE_MODIFICATION)
    assert entree.details["champs_modifies"] == ["description", "source", "titre"]
    assert entree.details["avant"] == {
        "description": None,
        "source": "dates.signature",
        "titre": "date_signature",
    }


def test_adm03_une_balise_garde_sa_propre_cle_et_ne_prend_pas_celle_d_une_autre(
    client, entetes_manage, db: Session
):
    premiere = _creer(client, entetes_manage).json()
    _creer(client, entetes_manage, cle="titre", source="etude.titre")

    inchangee = client.put(f"{RACINE}/{premiere['id']}", headers=entetes_manage, json=_corps())
    prise = client.put(
        f"{RACINE}/{premiere['id']}", headers=entetes_manage, json=_corps(cle="titre")
    )

    assert inchangee.status_code == 200, inchangee.text
    assert _refus(prise) == (["body", "cle"], "cle_deja_prise")
    db.expire_all()
    assert db.get(Balise, premiere["id"]).cle == "numero_etude"


def test_adm03_le_portail_n_est_consulte_que_si_la_source_change(
    client, entetes_manage, definitions_hubspot, db: Session
):
    """L'écran renvoie toute la définition : renommer une balise ne dépend pas de HubSpot."""
    db.add(Balise(cle="activite", titre="Activité", source="hubspot.entreprise.secteur"))
    db.commit()
    balise = db.scalar(select(Balise))
    route = definitions_hubspot("companies", statut_http=503)

    reponse = client.put(
        f"{RACINE}/{balise.id}",
        headers=entetes_manage,
        json=_corps(cle="secteur_activite", source="hubspot.entreprise.secteur"),
    )

    assert reponse.status_code == 200, reponse.text
    assert route.call_count == 0


def test_adm03_une_balise_employee_hors_famille_intervenant_ne_designe_pas_l_intervenant(
    client, entetes_manage, type_reference, db: Session
):
    """Elle ne serait plus jamais remplie sur la CE qui l'emploie (GEN-07) : `409`, qui nomme
    les types à corriger d'abord. Sur un RM seul, le passage est accepté."""
    ce = type_reference("CE")
    rm = type_reference("RM")
    sur_ce = rattacher_balise(db, ce, "nom", "client.nom")
    rattacher_balise(db, rm, "nom", "client.nom")
    sur_rm = rattacher_balise(db, rm, "contact", "signataire.nom")

    refusee = client.put(
        f"{RACINE}/{sur_ce.id}",
        headers=entetes_manage,
        json=_corps(cle="nom", source="intervenant.nom"),
    )
    acceptee = client.put(
        f"{RACINE}/{sur_rm.id}",
        headers=entetes_manage,
        json=_corps(cle="contact", source="intervenant.nom"),
    )

    assert refusee.status_code == 409, refusee.text
    corps = erreur(refusee)
    assert corps["details"]["raison"] == "balise_employee_hors_famille"
    assert corps["details"]["types"] == ["CE"]
    assert not MOTIF_INTERDIT.search(corps["message"])
    assert acceptee.status_code == 200, acceptee.text
    assert acceptee.json()["intervenant"] is True
    assert len(evenements_audit(db, action=audit.ACTION_BALISE_MODIFICATION)) == 1


def test_adm03_une_balise_employee_hors_avenant_ne_lit_pas_le_document_d_origine(
    client, entetes_manage, type_reference, db: Session
):
    """Même règle pour les informations d'un avenant : employée par la CE, la balise ne passe pas
    au rang de l'avenant ; employée par le seul CEAV, qui la complète (lien semé), si."""
    ce = type_reference("CE")
    av = type_reference("CEAV")
    sur_ce = rattacher_balise(db, ce, "numero", "etude.numero")
    sur_av = rattacher_balise(db, av, "titre", "etude.titre")

    refusee = client.put(
        f"{RACINE}/{sur_ce.id}",
        headers=entetes_manage,
        json=_corps(cle="numero", source="avenant.numero"),
    )
    acceptee = client.put(
        f"{RACINE}/{sur_av.id}",
        headers=entetes_manage,
        json=_corps(cle="titre", source="avenant.numero"),
    )

    assert refusee.status_code == 409, refusee.text
    corps = erreur(refusee)
    assert corps["details"]["raison"] == "balise_employee_hors_avenant"
    assert corps["details"]["types"] == ["CE"]
    assert not MOTIF_INTERDIT.search(corps["message"])
    assert acceptee.status_code == 200, acceptee.text
    assert acceptee.json()["provenance"] == "avenant"
    assert acceptee.json()["avenant"] is True


def test_adm03_modifier_une_balise_inconnue_repond_404(client, entetes_manage):
    reponse = client.put(f"{RACINE}/999999", headers=entetes_manage, json=_corps())

    assert reponse.status_code == 404, reponse.text


# --- Suppression ------------------------------------------------------------------------


def test_adm03_supprimer_une_balise_la_retire_des_types_et_le_journal_les_nomme(
    client, entetes_manage, type_reference, db: Session
):
    """Pas de refus : l'écran nomme les types concernés avant de confirmer, et l'entrée d'audit
    les garde. Les types eux-mêmes ne bougent pas."""
    ce = type_reference("CE")
    av = type_reference("CEAV")
    balise = rattacher_balise(db, av, "numero", "etude.numero")
    rattacher_balise(db, ce, "numero", "etude.numero")
    gardee = rattacher_balise(db, ce, "titre", "etude.titre")
    balise_id = balise.id

    reponse = client.delete(f"{RACINE}/{balise_id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    db.expire_all()
    assert db.get(Balise, balise_id) is None
    assert db.scalars(select(TypeDocumentBalise.balise_id)).all() == [gardee.id]
    assert [b.cle for b in db.get(TypeDocument, ce.id).balises] == ["titre"]
    assert db.get(TypeDocument, av.id) is not None
    (entree,) = evenements_audit(db, action=audit.ACTION_BALISE_SUPPRESSION)
    assert entree.cible_id == str(balise_id)
    assert entree.details == {
        "cle": "numero",
        "source": "etude.numero",
        "types_retires": ["CE", "CEAV"],
    }


def test_adm03_une_balise_ecrite_dans_un_template_d_un_type_qui_l_emploie_ne_se_supprime_pas(
    client, entetes_manage, type_reference, drive_simule, docs_slides_simule, db: Session
):
    """La supprimer la retirerait du type : même refus que ce retrait. Le refus nomme le type et
    ses templates ; un type qui l'emploie sans l'écrire ne compte pas."""
    ce = type_reference(
        "CE",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle CE", racine=VARIABLES["GOOGLE_SHARED_DRIVE_ID"], texte="Étude {{numero}}"
        ),
    )
    pc = type_reference("PC")
    balise = rattacher_balise(db, ce, "numero", "etude.numero")
    rattacher_balise(db, pc, "numero", "etude.numero")
    db.commit()

    reponse = client.delete(f"{RACINE}/{balise.id}", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "balise_ecrite_dans_template"
    assert corps["details"]["types"] == {"CE": ["template du type"]}
    assert not MOTIF_INTERDIT.search(corps["message"])
    db.expire_all()
    assert db.get(Balise, balise.id) is not None
    assert evenements_audit(db, action=audit.ACTION_BALISE_SUPPRESSION) == []


def test_adm03_supprimer_une_balise_inconnue_repond_404(client, entetes_manage, db: Session):
    reponse = client.delete(f"{RACINE}/999999", headers=entetes_manage)

    assert reponse.status_code == 404, reponse.text
    assert evenements_audit(db) == []


# --- Droits (AUTH-08) -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("methode", "chemin", "options"),
    [
        ("GET", RACINE, {}),
        ("GET", f"{RACINE}/sources", {}),
        ("GET", f"{RACINE}/proprietes-hubspot/entreprise", {}),
        ("POST", RACINE, {"json": _corps()}),
        ("PUT", f"{RACINE}/{{id}}", {"json": _corps(cle="autre")}),
        ("DELETE", f"{RACINE}/{{id}}", {}),
    ],
    ids=["liste", "sources", "proprietes", "creation", "modification", "suppression"],
)
def test_auth08_le_referentiel_des_balises_est_reserve_a_un_gestionnaire(
    client, entetes_write, respx_router, db: Session, methode, chemin, options
):
    balise = Balise(cle="numero", titre="Numéro", source="etude.numero", format="texte")
    db.add(balise)
    db.commit()

    reponse = client.request(methode, chemin.format(id=balise.id), headers=entetes_write, **options)

    assert reponse.status_code == 403, reponse.text
    assert evenements_audit(db) == []
    assert _hubspot_lu(respx_router) == 0
    db.expire_all()
    assert db.get(Balise, balise.id).cle == "numero"
