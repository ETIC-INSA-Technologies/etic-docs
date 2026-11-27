"""Correspondance HubSpot — noms propres au portail (ADM-04, décision §15.12 du cahier).

Trois familles de tests :

- la **page** (`/api/v1/correspondance-hubspot`) : lecture des défauts, validation par champ,
  vérification sur le portail des seuls noms modifiés, avertissement sur un accès refusé,
  journal d'audit, routes génériques fermées aux clés `hubspot.*` ;
- la **mise en vigueur** : au commit de l'écriture, au démarrage, jamais avant ;
- la **traduction à la frontière** : le client HubSpot demande les noms réglés et rend tout sous
  sa forme canonique — noms de propriétés, type de contrat en code, type de contact en valeur
  canonique, libellés d'association ;
  `roles_hubspot` et `numero_etude` gardent leurs tables fixes.
"""

from __future__ import annotations

import json

import httpx
import pytest
import respx
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.integrations.base import IntegrationError
from app.integrations.hubspot import (
    CLE_TYPE_CONTRAT_PORTAIL,
    PROPRIETES_CONTACT_GENERATION,
    CorrespondanceHubSpot,
    HubSpotClient,
    ProprieteInconnueError,
    correspondance_active,
    installer_correspondance,
)
from app.models import Parametre
from app.services import correspondance_hubspot, etudes, numero_etude, roles_hubspot
from app.services.audit import ACTION_PARAMETRE_MODIFICATION
from tests import HOTE_HUBSPOT
from tests.aides import erreur, evenements_audit

CHEMIN = "/api/v1/correspondance-hubspot"
CLE_TYPE = "hubspot.propriete_transaction.type_de_contrat"
CLE_FRAIS = "hubspot.propriete_transaction.frais_de_gestion"
CLE_ECO = "hubspot.propriete_transaction.eco_participation"
CLE_NIR = "hubspot.propriete_contact.n__de_securite_social"
CLE_CE = "hubspot.type_contrat.ce"
CLE_CC = "hubspot.type_contrat.cc"
CLE_BC = "hubspot.type_contrat.bc"
CLE_SIGNATAIRE = "hubspot.association.signataire"
CLE_TYPE_CONTACT = "hubspot.propriete_contact.type_de_contact"
CLE_INTERVENANT_VALIDE = "hubspot.type_contact.intervenant_valide"
CLE_INTERVENANT_ALUMNI = "hubspot.type_contact.intervenant_alumni"
CLE_CIVILITE = "hubspot.propriete_contact.civilite_contact"
CLE_MONSIEUR = "hubspot.civilite.m"
CLE_MADAME = "hubspot.civilite.mme"


def _proprietes(
    respx_router: respx.MockRouter,
    objet: str,
    *noms: str,
    statut: int = 200,
    options: dict[str, list[dict[str, str]]] | None = None,
) -> respx.Route:
    """Les propriétés du portail pour `objet`, servies en une liste (`GET /properties/{objet}`)."""
    corps = (
        {"results": [{"name": nom, "options": (options or {}).get(nom, [])} for nom in noms]}
        if statut == 200
        else {"message": "x"}
    )
    return respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path=f"/crm/properties/2026-09/{objet}"
    ).mock(return_value=httpx.Response(statut, json=corps))


def _libelles(respx_router: respx.MockRouter, *libelles: str, statut: int = 200) -> respx.Route:
    corps = {"results": [{"category": "USER_DEFINED", "typeId": 1, "label": x} for x in libelles]}
    return respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/associations/2026-09/deals/contacts/labels"
    ).mock(return_value=httpx.Response(statut, json=corps))


def _erreurs_par_champ(reponse: httpx.Response) -> dict[str, str]:
    return {
        ".".join(entree["loc"]): entree["msg"] for entree in erreur(reponse)["details"]["errors"]
    }


def _valeurs(reponse: httpx.Response) -> dict[str, str]:
    return {entree["cle"]: entree["valeur"] for entree in reponse.json()["entrees"]}


# --- Lecture --------------------------------------------------------------------------------


def test_sans_reglage_les_noms_d_etic_sont_en_vigueur(client, entetes_manage) -> None:
    reponse = client.get(CHEMIN, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    entrees = {entree["cle"]: entree for entree in reponse.json()["entrees"]}
    assert entrees[CLE_TYPE]["valeur"] == entrees[CLE_TYPE]["defaut"] == "type_de_contrat"
    assert entrees[CLE_CE]["valeur"] == "CE"
    # Le libellé affiché, celui que l'API sert — pas le nom interne (§5.2).
    assert entrees[CLE_SIGNATAIRE]["defaut"] == "Signataire"
    assert entrees["hubspot.association.client"]["defaut"] == "Client.e"
    assert {entree["categorie"] for entree in entrees.values()} == {
        "propriete_transaction",
        "propriete_contact",
        "propriete_ligne",
        "type_contrat",
        "type_contact",
        "civilite",
        "association",
    }
    assert entrees[CLE_INTERVENANT_VALIDE]["valeur"] == "intervenant valide"
    assert entrees[CLE_INTERVENANT_ALUMNI]["valeur"] == "intervenant alumni"
    assert entrees[CLE_MONSIEUR]["valeur"] == "M."
    assert entrees[CLE_MADAME]["valeur"] == "Mme."
    assert len(entrees) == 12 + 7 + 3 + 3 + 2 + 2 + 4
    assert reponse.json()["avertissements"] == []


def test_chaque_valeur_de_liste_de_choix_est_rattachee_a_sa_propriete(
    client, entetes_manage
) -> None:
    entrees = client.get(CHEMIN, headers=entetes_manage).json()["entrees"]

    rattachees = {entree["cle"]: entree["propriete"] for entree in entrees if entree["propriete"]}
    assert rattachees == {
        CLE_CE: CLE_TYPE,
        CLE_CC: CLE_TYPE,
        CLE_BC: CLE_TYPE,
        CLE_INTERVENANT_VALIDE: CLE_TYPE_CONTACT,
        CLE_INTERVENANT_ALUMNI: CLE_TYPE_CONTACT,
        CLE_MONSIEUR: CLE_CIVILITE,
        CLE_MADAME: CLE_CIVILITE,
    }
    cles = {entree["cle"] for entree in entrees}
    assert set(rattachees.values()) <= cles


# --- Écriture et vérification ---------------------------------------------------------------


def test_un_nom_modifie_est_verifie_journalise_et_mis_en_vigueur(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    verification = _proprietes(respx_router, "deals", "management_fees", "eco_participation")

    reponse = client.put(
        CHEMIN,
        json={"valeurs": {CLE_FRAIS: "management_fees", CLE_ECO: "eco_participation"}},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    assert _valeurs(reponse)[CLE_FRAIS] == "management_fees"
    # Seul le nom modifié est vérifié et écrit : le nom inchangé ne coûte ni appel ni ligne.
    assert verification.call_count == 1
    assert db.get(Parametre, CLE_ECO) is None
    assert db.get(Parametre, CLE_FRAIS).valeur == "management_fees"
    [evenement] = evenements_audit(db, action=ACTION_PARAMETRE_MODIFICATION)
    assert evenement.cible_id == CLE_FRAIS
    assert evenement.details["valeur_apres"] == "management_fees"
    assert correspondance_active().proprietes_transaction == {"frais_de_gestion": "management_fees"}
    assert _valeurs(client.get(CHEMIN, headers=entetes_manage))[CLE_FRAIS] == "management_fees"


def test_un_nom_remis_a_son_defaut_perd_son_reglage(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    """Le ↶ de la page remet le nom par défaut : la clé est supprimée (journalisé), pas figée
    au défaut — un défaut changé dans le code s'appliquera de nouveau."""
    _proprietes(respx_router, "deals", "management_fees", "frais_de_gestion")
    client.put(CHEMIN, json={"valeurs": {CLE_FRAIS: "management_fees"}}, headers=entetes_manage)

    reponse = client.put(
        CHEMIN, json={"valeurs": {CLE_FRAIS: "frais_de_gestion"}}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert _valeurs(reponse)[CLE_FRAIS] == "frais_de_gestion"
    db.expire_all()
    assert db.get(Parametre, CLE_FRAIS) is None
    *_, evenement = evenements_audit(db, action=ACTION_PARAMETRE_MODIFICATION)
    assert evenement.details["valeur_apres"] is None
    assert correspondance_active().proprietes_transaction == {}


def test_une_propriete_inconnue_du_portail_est_refusee_sur_son_champ(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    deals = _proprietes(respx_router, "deals", "frais_de_gestion")
    contacts = _proprietes(respx_router, "contacts", "social_security_number")

    reponse = client.put(
        CHEMIN,
        json={"valeurs": {CLE_FRAIS: "management_fees", CLE_NIR: "social_security_number"}},
        headers=entetes_manage,
    )

    assert reponse.status_code == 422
    erreurs = _erreurs_par_champ(reponse)
    assert list(erreurs) == [f"body.valeurs.{CLE_FRAIS}"]
    assert "management_fees" in erreurs[f"body.valeurs.{CLE_FRAIS}"]
    # Une lecture par objet, les deux en parallèle.
    assert (deals.call_count, contacts.call_count) == (1, 1)
    # Rien n'est écrit, pas même le champ juste.
    assert db.get(Parametre, CLE_NIR) is None
    assert evenements_audit(db, action=ACTION_PARAMETRE_MODIFICATION) == []
    assert correspondance_active() == CorrespondanceHubSpot()


@pytest.mark.parametrize(
    ("valeur", "fragment"),
    [
        ("Management_Fees", "minuscules"),
        ("frais de gestion", "minuscules"),
        ("", "minuscules"),
        (12, "minuscules"),
        ("amount", "standard"),
        ("montant_total_sans_frais", "désigne déjà"),
    ],
)
def test_la_forme_est_refusee_avant_tout_appel_au_portail(
    client, entetes_manage, valeur, fragment: str
) -> None:
    """Le filet `respx` ferait échouer le test sur tout appel non déclaré à HubSpot."""
    reponse = client.put(CHEMIN, json={"valeurs": {CLE_FRAIS: valeur}}, headers=entetes_manage)

    assert reponse.status_code == 422
    assert fragment in _erreurs_par_champ(reponse)[f"body.valeurs.{CLE_FRAIS}"]


def test_une_cle_inconnue_est_refusee(client, entetes_manage) -> None:
    reponse = client.put(
        CHEMIN,
        json={"valeurs": {"hubspot.propriete_transaction.amount": "x"}},
        headers=entetes_manage,
    )

    assert reponse.status_code == 422
    assert "body.valeurs.hubspot.propriete_transaction.amount" in _erreurs_par_champ(reponse)


def test_deux_noms_peuvent_s_echanger(
    client, entetes_manage, respx_router: respx.MockRouter
) -> None:
    """Les noms d'une catégorie doivent être distincts **après** la modification, pas avant."""
    deals = _proprietes(respx_router, "deals", "eco_participation", "frais_de_gestion")

    reponse = client.put(
        CHEMIN,
        json={"valeurs": {CLE_FRAIS: "eco_participation", CLE_ECO: "frais_de_gestion"}},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    assert deals.call_count == 1


def test_les_valeurs_du_type_de_contrat_sont_verifiees_dans_les_options(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    options = [{"label": libelle, "value": libelle} for libelle in ("Etude", "Cadre", "BdC")]
    _proprietes(respx_router, "deals", "contract_type", options={"contract_type": options})

    refus = client.put(
        CHEMIN,
        json={
            "valeurs": {CLE_TYPE: "contract_type", CLE_CE: "Etude", CLE_CC: "Cadre", CLE_BC: "BC"}
        },
        headers=entetes_manage,
    )
    assert refus.status_code == 422
    assert list(_erreurs_par_champ(refus)) == [f"body.valeurs.{CLE_BC}"]

    reponse = client.put(
        CHEMIN,
        json={
            "valeurs": {CLE_TYPE: "contract_type", CLE_CE: "Etude", CLE_CC: "Cadre", CLE_BC: "BdC"}
        },
        headers=entetes_manage,
    )
    assert reponse.status_code == 200, reponse.text
    assert correspondance_active().valeurs_type_contrat == {
        "CE": "Etude",
        "CC": "Cadre",
        "BC": "BdC",
    }


def test_les_valeurs_du_type_de_contact_sont_verifiees_dans_les_options(
    client, entetes_manage, respx_router: respx.MockRouter
) -> None:
    options = [
        {"label": libelle, "value": libelle} for libelle in ("Validé", "Non validé", "Ancien")
    ]
    contacts = _proprietes(
        respx_router, "contacts", "statut_contact", options={"statut_contact": options}
    )

    refus = client.put(
        CHEMIN,
        json={
            "valeurs": {
                CLE_TYPE_CONTACT: "statut_contact",
                CLE_INTERVENANT_VALIDE: "Valide",
                CLE_INTERVENANT_ALUMNI: "Ancien",
            }
        },
        headers=entetes_manage,
    )
    assert refus.status_code == 422
    assert list(_erreurs_par_champ(refus)) == [f"body.valeurs.{CLE_INTERVENANT_VALIDE}"]

    reponse = client.put(
        CHEMIN,
        json={
            "valeurs": {
                CLE_TYPE_CONTACT: "statut_contact",
                CLE_INTERVENANT_VALIDE: "Validé",
                CLE_INTERVENANT_ALUMNI: "Ancien",
            }
        },
        headers=entetes_manage,
    )
    assert reponse.status_code == 200, reponse.text
    assert contacts.call_count == 2
    assert correspondance_active().valeurs_type_contact == {
        "intervenant valide": "Validé",
        "intervenant alumni": "Ancien",
    }
    assert correspondance_active().proprietes_contact == {"type_de_contact": "statut_contact"}


def test_les_valeurs_de_la_civilite_sont_verifiees_dans_les_options(
    client, entetes_manage, respx_router: respx.MockRouter
) -> None:
    options = [{"label": libelle, "value": libelle} for libelle in ("Homme", "Femme")]
    _proprietes(respx_router, "contacts", "civilite_contact", options={"civilite_contact": options})

    refus = client.put(
        CHEMIN, json={"valeurs": {CLE_MONSIEUR: "Homme", CLE_MADAME: "F"}}, headers=entetes_manage
    )
    assert refus.status_code == 422
    assert list(_erreurs_par_champ(refus)) == [f"body.valeurs.{CLE_MADAME}"]

    reponse = client.put(
        CHEMIN,
        json={"valeurs": {CLE_MONSIEUR: "Homme", CLE_MADAME: "Femme"}},
        headers=entetes_manage,
    )
    assert reponse.status_code == 200, reponse.text
    assert correspondance_active().valeurs_civilite_contact == {"M.": "Homme", "Mme.": "Femme"}


def test_un_libelle_d_association_inconnu_est_refuse(
    client, entetes_manage, respx_router: respx.MockRouter
) -> None:
    _libelles(respx_router, "Client.e", "Intervenant.e", "Décideur", "payeur")

    refus = client.put(
        CHEMIN, json={"valeurs": {CLE_SIGNATAIRE: "Signataire légal"}}, headers=entetes_manage
    )
    assert refus.status_code == 422
    assert list(_erreurs_par_champ(refus)) == [f"body.valeurs.{CLE_SIGNATAIRE}"]

    reponse = client.put(
        CHEMIN, json={"valeurs": {CLE_SIGNATAIRE: "Décideur"}}, headers=entetes_manage
    )
    assert reponse.status_code == 200, reponse.text
    # Clé : le libellé d'ETIC que « Décideur » remplace — celui du rôle signataire.
    assert correspondance_active().libelles_association == {
        roles_hubspot.libelle_par_defaut("signataire"): "Décideur"
    }


def test_un_acces_refuse_enregistre_avec_un_avertissement(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    """Scope manquant à l'app privée : la page fonctionne sans la vérification."""
    _proprietes(respx_router, "deals", statut=403)
    _libelles(respx_router, statut=403)

    reponse = client.put(
        CHEMIN,
        json={"valeurs": {CLE_FRAIS: "management_fees", CLE_SIGNATAIRE: "Décideur"}},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    assert len(reponse.json()["avertissements"]) == 2
    assert db.get(Parametre, CLE_FRAIS).valeur == "management_fees"


def test_hubspot_injoignable_n_enregistre_rien(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session, monkeypatch
) -> None:
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "1")
    _proprietes(respx_router, "deals", statut=500)

    reponse = client.put(
        CHEMIN, json={"valeurs": {CLE_FRAIS: "management_fees"}}, headers=entetes_manage
    )

    assert reponse.status_code == 502
    assert db.get(Parametre, CLE_FRAIS) is None


# --- Vérification de toute la correspondance ------------------------------------------------

CHEMIN_VERIFICATION = f"{CHEMIN}/verification"
CLE_MONTANT = "hubspot.propriete_transaction.montant_total_sans_frais"


def _portail(respx_router: respx.MockRouter, *, sauf: tuple[str, ...] = ()) -> list[respx.Route]:
    """Un portail qui porte tous les noms d'ETIC, sauf `sauf` : propriétés des trois objets,
    options du type de contrat, libellés d'association."""

    def _noms(categorie: str) -> list[str]:
        return [
            entree.defaut
            for entree in correspondance_hubspot.ENTREES
            if entree.categorie == categorie and entree.defaut not in sauf
        ]

    options = [{"value": code} for code in _noms("type_contrat")]
    return [
        _proprietes(
            respx_router,
            "deals",
            *_noms("propriete_transaction"),
            options={"type_de_contrat": options},
        ),
        _proprietes(respx_router, "contacts", *_noms("propriete_contact")),
        _proprietes(respx_router, "line_items", *_noms("propriete_ligne")),
        _libelles(respx_router, *_noms("association")),
    ]


def test_la_verification_controle_tous_les_noms_en_vigueur_sans_rien_ecrire(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    """Aucun nom n'a changé côté ETIC Docs : le portail a renommé sa propriété, la vérification
    le voit — défaut compris, sans réglage enregistré."""
    routes = _portail(respx_router, sauf=("montant_total_sans_frais",))

    reponse = client.post(CHEMIN_VERIFICATION, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    [ecart] = reponse.json()["ecarts"]
    assert ecart["cle"] == CLE_MONTANT
    assert "« montant_total_sans_frais » n'existe pas" in ecart["message"]
    assert reponse.json()["avertissements"] == []
    # Une lecture par nature, toutes faites.
    assert [route.call_count for route in routes] == [1, 1, 1, 1]
    assert db.query(Parametre).count() == 0
    assert evenements_audit(db, action=ACTION_PARAMETRE_MODIFICATION) == []


def test_la_verification_controle_les_valeurs_enregistrees(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    db.add(Parametre(cle=CLE_MONTANT, valeur="total_ht"))
    db.commit()
    _portail(respx_router)

    reponse = client.post(CHEMIN_VERIFICATION, headers=entetes_manage)

    [ecart] = reponse.json()["ecarts"]
    assert "« total_ht » n'existe pas" in ecart["message"]


def test_un_portail_conforme_ne_rend_aucun_ecart(
    client, entetes_manage, respx_router: respx.MockRouter
) -> None:
    _portail(respx_router)

    reponse = client.post(CHEMIN_VERIFICATION, headers=entetes_manage)

    assert reponse.json() == {"ecarts": [], "avertissements": []}


def test_la_verification_sans_acces_avertit_sans_parler_d_enregistrement(
    client, entetes_manage, respx_router: respx.MockRouter
) -> None:
    for objet in ("deals", "contacts", "line_items"):
        _proprietes(respx_router, objet, statut=403)
    _libelles(respx_router, statut=403)

    reponse = client.post(CHEMIN_VERIFICATION, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    avertissements = reponse.json()["avertissements"]
    assert len(avertissements) == 2
    assert not any("enregistré" in avertissement for avertissement in avertissements)


# --- Options des listes de choix ------------------------------------------------------------

CHEMIN_OPTIONS = f"{CHEMIN}/options"


def test_les_options_des_listes_de_choix_sont_lues_sur_le_portail(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    deals = _proprietes(
        respx_router,
        "deals",
        "type_de_contrat",
        options={
            "type_de_contrat": [
                {"value": "CE", "label": "Convention d'étude"},
                {"value": "CC", "label": ""},
            ]
        },
    )
    contacts = _proprietes(
        respx_router,
        "contacts",
        "type_de_contact",
        "civilite_contact",
        options={"civilite_contact": [{"value": "M.", "label": "Monsieur"}]},
    )

    reponse = client.get(CHEMIN_OPTIONS, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    # Le type de contact, sans options sur ce portail, est absent : il se saisit.
    assert reponse.json() == {
        "options": {
            CLE_TYPE: {
                "propriete": "type_de_contrat",
                "options": [
                    {"valeur": "CE", "libelle": "Convention d'étude"},
                    {"valeur": "CC", "libelle": "CC"},
                ],
            },
            CLE_CIVILITE: {
                "propriete": "civilite_contact",
                "options": [{"valeur": "M.", "libelle": "Monsieur"}],
            },
        },
        "avertissements": [],
    }
    # Une lecture par objet ; rien d'écrit.
    assert (deals.call_count, contacts.call_count) == (1, 1)
    assert db.query(Parametre).count() == 0


def test_les_options_sont_lues_sous_le_nom_de_propriete_en_vigueur(
    client, entetes_manage, respx_router: respx.MockRouter, db: Session
) -> None:
    db.add(Parametre(cle=CLE_TYPE_CONTACT, valeur="statut_contact"))
    db.commit()
    _proprietes(respx_router, "deals")
    _proprietes(
        respx_router,
        "contacts",
        "type_de_contact",
        "statut_contact",
        options={
            "type_de_contact": [{"value": "ancienne", "label": "ancienne"}],
            "statut_contact": [{"value": "Validé", "label": "Validé"}],
        },
    )

    reponse = client.get(CHEMIN_OPTIONS, headers=entetes_manage)

    assert reponse.json()["options"] == {
        CLE_TYPE_CONTACT: {
            "propriete": "statut_contact",
            "options": [{"valeur": "Validé", "libelle": "Validé"}],
        }
    }


def test_les_options_sans_acces_avertissent_en_nommant_les_listes(
    client, entetes_manage, respx_router: respx.MockRouter
) -> None:
    _proprietes(
        respx_router,
        "deals",
        "type_de_contrat",
        options={"type_de_contrat": [{"value": "CE", "label": "Convention d'étude"}]},
    )
    _proprietes(respx_router, "contacts", statut=403)

    reponse = client.get(CHEMIN_OPTIONS, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    # Les listes de l'objet lisible restent servies.
    assert list(reponse.json()["options"]) == [CLE_TYPE]
    [avertissement] = reponse.json()["avertissements"]
    assert avertissement.startswith(
        "Les options de « Type de contact », « Civilité contact » n'ont pas pu être lues"
    )


def test_les_options_avec_hubspot_injoignable_repondent_502(
    client, entetes_manage, respx_router: respx.MockRouter, monkeypatch
) -> None:
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "1")
    _proprietes(respx_router, "deals", statut=500)
    _proprietes(respx_router, "contacts")

    assert client.get(CHEMIN_OPTIONS, headers=entetes_manage).status_code == 502


# --- Routes génériques ----------------------------------------------------------------------


def test_les_routes_generiques_ne_touchent_pas_la_correspondance(
    client, entetes_manage, db: Session
) -> None:
    db.add(Parametre(cle=CLE_FRAIS, valeur="management_fees"))
    db.commit()

    assert client.get("/api/v1/parametres", headers=entetes_manage).json() == []
    for reponse in (
        client.put(f"/api/v1/parametres/{CLE_FRAIS}", json={"valeur": "x"}, headers=entetes_manage),
        client.put(f"/api/v1/parametres/{CLE_ECO}", json={"valeur": "x"}, headers=entetes_manage),
    ):
        assert reponse.status_code == 400
        assert "Correspondance HubSpot" in erreur(reponse)["message"]
    db.expire_all()
    assert db.get(Parametre, CLE_FRAIS).valeur == "management_fees"


# --- Mise en vigueur ------------------------------------------------------------------------


def test_le_demarrage_met_en_vigueur_la_correspondance_enregistree(db: Session) -> None:
    db.add_all(
        [
            Parametre(cle=CLE_FRAIS, valeur="management_fees"),
            # Écrite hors de l'API, une valeur non admise est ignorée.
            Parametre(cle=CLE_ECO, valeur="Eco Participation"),
            Parametre(cle=CLE_CE, valeur="Etude"),
        ]
    )
    db.commit()

    correspondance_hubspot.charger_au_demarrage()

    assert correspondance_active() == CorrespondanceHubSpot(
        proprietes_transaction={"frais_de_gestion": "management_fees"},
        valeurs_type_contrat={"CE": "Etude"},
    )


def test_une_categorie_ambigue_retombe_sur_ses_defauts(db: Session) -> None:
    db.add_all(
        [
            Parametre(cle=CLE_FRAIS, valeur="eco_participation"),
            Parametre(cle=CLE_CE, valeur="Etude"),
        ]
    )
    db.commit()

    correspondance_hubspot.charger_au_demarrage()

    assert correspondance_active() == CorrespondanceHubSpot(valeurs_type_contrat={"CE": "Etude"})


def test_un_nom_par_defaut_du_portail_distinct_du_nom_interne_est_en_vigueur_sans_reglage(
    client, entetes_manage, db: Session, monkeypatch
) -> None:
    """Une propriété renommée sur le portail d'ETIC s'inscrit dans `NOMS_PORTAIL_PAR_DEFAUT` :
    la page l'affiche comme défaut, et le client la demande sous ce nom, sans réglage enregistré
    ni nom interne changé. Revenir au nom interne est un réglage comme un autre."""
    entrees = correspondance_hubspot._entrees({"nombre_de_jeh": "jeh_vendus"})
    monkeypatch.setattr(correspondance_hubspot, "ENTREES", entrees)
    monkeypatch.setattr(correspondance_hubspot, "_PAR_CLE", {e.cle: e for e in entrees})
    cle = "hubspot.propriete_transaction.nombre_de_jeh"

    correspondance_hubspot.charger_au_demarrage()

    lues = {e["cle"]: e for e in client.get(CHEMIN, headers=entetes_manage).json()["entrees"]}
    assert lues[cle]["defaut"] == lues[cle]["valeur"] == "jeh_vendus"
    assert correspondance_active().proprietes_transaction == {"nombre_de_jeh": "jeh_vendus"}
    assert db.query(Parametre).count() == 0

    db.add(Parametre(cle=cle, valeur="nombre_de_jeh"))
    db.commit()
    correspondance_hubspot.charger_au_demarrage()

    assert correspondance_active() == CorrespondanceHubSpot()


# --- Traduction à la frontière --------------------------------------------------------------


async def test_la_transaction_est_lue_sous_les_noms_du_portail(
    respx_router: respx.MockRouter,
) -> None:
    route = respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-1"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "DEAL-1",
                "properties": {"dealname": "3732 - Audit", "contract_type": "Etude"},
            },
        )
    )
    client = HubSpotClient(
        correspondance=CorrespondanceHubSpot(
            proprietes_transaction={"type_de_contrat": "contract_type"},
            valeurs_type_contrat={"CE": "Etude"},
        )
    )

    objet = await client.transaction("DEAL-1", proprietes=("dealname", "type_de_contrat"))

    assert route.calls.last.request.url.params["properties"] == "dealname,contract_type"
    # Propriété sous son nom canonique, valeur en code.
    assert objet["properties"] == {"dealname": "3732 - Audit", "type_de_contrat": "CE"}
    assert CLE_TYPE_CONTRAT_PORTAIL not in objet


def _transaction(respx_router: respx.MockRouter, type_contrat: str | None) -> None:
    respx_router.route(method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/D").mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "D",
                "properties": {"dealname": "4117 - EDF", "contract_type": type_contrat},
            },
        )
    )


_PORTAIL = CorrespondanceHubSpot(
    proprietes_transaction={"type_de_contrat": "contract_type"},
    valeurs_type_contrat={"CE": "Etude", "CC": "Cadre"},
)


async def test_le_type_de_contrat_du_portail_se_traduit_en_code(
    respx_router: respx.MockRouter,
) -> None:
    _transaction(respx_router, " Cadre ")

    objet = await HubSpotClient(correspondance=_PORTAIL).transaction("D")

    assert etudes.identifiant_transaction(objet).type_contrat == "CC"


@pytest.mark.parametrize(
    ("brut", "cite"),
    [
        # Un code remplacé sur ce portail n'y désigne plus le même type : refusé, pas lu « CE ».
        ("CE", "inconnue (« CE »)"),
        ("Autre", "inconnue (« Autre »)"),
        (None, "vide"),
    ],
)
async def test_un_type_de_contrat_non_traduit_est_refuse_tel_que_sur_le_portail(
    respx_router: respx.MockRouter, brut: str | None, cite: str
) -> None:
    _transaction(respx_router, brut)

    objet = await HubSpotClient(correspondance=_PORTAIL).transaction("D")

    assert objet["properties"]["type_de_contrat"] is None
    with pytest.raises(AppError) as capture:
        etudes.identifiant_transaction(objet)
    # Le refus cite la propriété, la valeur et les valeurs attendues du portail.
    assert "« contract_type »" in capture.value.message
    assert cite in capture.value.message
    assert capture.value.details["attendu"] == ["Etude", "Cadre", "BC"]
    assert capture.value.details["valeur"] == brut


def test_numero_etude_garde_sa_table_fixe() -> None:
    """La traduction est faite par le client : `numero_etude` ne lit aucune correspondance."""
    installer_correspondance(_PORTAIL)

    assert numero_etude.lire_type_contrat("CE") == "CE"
    with pytest.raises(AppError) as capture:
        numero_etude.lire_type_contrat("Etude")
    assert capture.value.details["propriete"] == "type_de_contrat"
    assert capture.value.details["attendu"] == ["CE", "CC", "BC"]


async def test_la_recherche_de_cc_filtre_sur_la_propriete_et_la_valeur_du_portail(
    respx_router: respx.MockRouter,
) -> None:
    route = respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/search"
    ).mock(
        return_value=httpx.Response(
            200, json={"results": [{"id": "9", "properties": {"contract_type": "Cadre"}}]}
        )
    )
    installer_correspondance(
        CorrespondanceHubSpot(
            proprietes_transaction={"type_de_contrat": "contract_type"},
            valeurs_type_contrat={"CC": "Cadre"},
        )
    )

    resultats = await HubSpotClient().chercher_transactions(
        jeton_nom="4117", type_contrat="CC", proprietes=("type_de_contrat",)
    )

    corps = json.loads(route.calls.last.request.content)
    assert corps["filterGroups"][0]["filters"][1] == {
        "propertyName": "contract_type",
        "operator": "EQ",
        "value": "Cadre",
    }
    assert corps["properties"] == ["contract_type"]
    assert resultats[0]["properties"] == {"type_de_contrat": "CC"}


async def test_les_proprietes_de_contact_sont_rendues_sous_leur_nom_canonique(
    respx_router: respx.MockRouter,
) -> None:
    route = respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/contacts/batch/read"
    ).mock(
        return_value=httpx.Response(
            200, json={"results": [{"id": "7", "properties": {"ssn": "1850775123456"}}]}
        )
    )
    installer_correspondance(
        CorrespondanceHubSpot(proprietes_contact={"n__de_securite_social": "ssn"})
    )

    contacts = await HubSpotClient().contacts(["7"], proprietes=PROPRIETES_CONTACT_GENERATION)

    demandees = json.loads(route.calls.last.request.content)["properties"]
    assert "ssn" in demandees
    assert "n__de_securite_social" not in demandees
    assert contacts == {"7": {"n__de_securite_social": "1850775123456"}}


@pytest.mark.parametrize(
    ("brut", "canonique"),
    [
        ("Validé", "intervenant valide"),
        (" Validé ", "intervenant valide"),
        ("Non validé", "Non validé"),
        # Remplacée sur ce portail, la valeur canonique n'y désigne plus un intervenant valide.
        ("intervenant valide", None),
    ],
)
async def test_le_type_de_contact_est_rendu_en_valeur_canonique(
    respx_router: respx.MockRouter, brut: str, canonique: str | None
) -> None:
    respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/contacts/batch/read"
    ).mock(
        return_value=httpx.Response(
            200, json={"results": [{"id": "7", "properties": {"statut_contact": brut}}]}
        )
    )
    installer_correspondance(
        CorrespondanceHubSpot(
            proprietes_contact={"type_de_contact": "statut_contact"},
            valeurs_type_contact={"intervenant valide": "Validé"},
        )
    )

    contacts = await HubSpotClient().contacts(["7"], proprietes=("type_de_contact",))

    assert contacts == {"7": {"type_de_contact": canonique}}


@pytest.mark.parametrize(
    ("brut", "canonique"),
    [
        ("Homme", "M."),
        (" Femme ", "Mme."),
        # Remplacée sur ce portail, la valeur canonique n'y désigne plus un homme.
        ("M.", None),
        ("Autre", "Autre"),
    ],
)
async def test_la_civilite_est_rendue_en_valeur_canonique(
    respx_router: respx.MockRouter, brut: str, canonique: str | None
) -> None:
    respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/contacts/batch/read"
    ).mock(
        return_value=httpx.Response(
            200, json={"results": [{"id": "7", "properties": {"civilite_contact": brut}}]}
        )
    )
    installer_correspondance(
        CorrespondanceHubSpot(valeurs_civilite_contact={"M.": "Homme", "Mme.": "Femme"})
    )

    contacts = await HubSpotClient().contacts(["7"], proprietes=("civilite_contact",))

    assert contacts == {"7": {"civilite_contact": canonique}}


async def test_les_libelles_d_association_sont_rendus_sous_leur_libelle_d_etic(
    respx_router: respx.MockRouter,
) -> None:
    libelle_client = roles_hubspot.libelle_par_defaut("client")
    respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/D/associations/contacts"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "toObjectId": 7,
                        "associationTypes": [
                            {"label": "Cliente"},
                            # Le libellé d'ETIC remplacé ne désigne plus le client sur ce
                            # portail : écarté, il ne retombe pas sur le défaut.
                            {"label": libelle_client},
                            {"label": "payeur"},
                        ],
                    }
                ]
            },
        )
    )
    client = HubSpotClient(
        correspondance=CorrespondanceHubSpot(libelles_association={libelle_client: "Cliente"})
    )

    [contact] = await client.contacts_associes("D", proprietes=())

    assert contact.libelles == (libelle_client, "payeur")
    assert [roles_hubspot.role_metier_connu(libelle) for libelle in contact.libelles] == [
        "client",
        "payeur",
    ]


# --- Écriture sur une propriété inconnue du portail -----------------------------------------


def _refus_propriete_inconnue(*noms: str) -> dict[str, str]:
    """Le refus `400` de HubSpot, détail par propriété sérialisé dans `message`."""
    detail = [
        {
            "isValid": False,
            "message": f'Property "{nom}" does not exist',
            "error": "PROPERTY_DOESNT_EXIST",
            "name": nom,
        }
        for nom in noms
    ]
    return {
        "status": "error",
        "message": f"Property values were not valid: {json.dumps(detail)}",
        "correlationId": "c",
        "category": "VALIDATION_ERROR",
    }


@pytest.mark.parametrize(("code", "envoye"), [("CE", "Etude"), ("CC", "Cadre"), ("BC", "BC")])
async def test_le_type_de_contrat_ecrit_part_sous_la_valeur_du_portail(
    respx_router: respx.MockRouter, code: str, envoye: str
) -> None:
    """Écrit sous son code, le type part sous le nom et la valeur du portail — un code non
    remplacé, tel quel ; les autres propriétés ne sont pas touchées."""
    route = respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/D"
    ).mock(return_value=httpx.Response(200, json={"id": "D", "properties": {}}))

    await HubSpotClient(correspondance=_PORTAIL).modifier_transaction(
        "D", {"type_de_contrat": code, "amount": "12"}
    )

    envoyees = json.loads(route.calls.last.request.content)["properties"]
    assert envoyees == {"contract_type": envoye, "amount": "12"}


async def test_une_ecriture_sur_une_propriete_inconnue_nomme_la_propriete(
    respx_router: respx.MockRouter,
) -> None:
    respx_router.route(method="PATCH", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/D").mock(
        return_value=httpx.Response(400, json=_refus_propriete_inconnue("total_ht"))
    )
    client = HubSpotClient(
        correspondance=CorrespondanceHubSpot(
            proprietes_transaction={"montant_total_sans_frais": "total_ht"}
        )
    )

    with pytest.raises(ProprieteInconnueError) as refus:
        await client.modifier_transaction("D", {"montant_total_sans_frais": "10", "amount": "12"})

    assert refus.value.objet == "deals"
    assert refus.value.proprietes == {"montant_total_sans_frais": "total_ht"}
    message = refus.value.refus.message
    assert "« total_ht » (Montant total sans frais) n'existe pas" in message
    assert "Correspondance HubSpot" in message


async def test_une_propriete_standard_inconnue_ne_renvoie_pas_a_la_correspondance(
    respx_router: respx.MockRouter,
) -> None:
    """Détail structuré seul (`"name"`), sans la phrase : la propriété est nommée quand même ;
    standard, elle ne se règle pas dans la page, qui n'est donc pas citée."""
    detail = json.dumps([{"error": "PROPERTY_DOESNT_EXIST", "name": "amount"}])
    respx_router.route(method="PATCH", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/D").mock(
        return_value=httpx.Response(
            400, json={"message": f"Property values were not valid: {detail}"}
        )
    )

    with pytest.raises(ProprieteInconnueError) as refus:
        await HubSpotClient().modifier_transaction("D", {"amount": "12"})

    assert refus.value.proprietes == {"amount": "amount"}
    message = refus.value.refus.message
    assert "« amount »" in message
    assert "Correspondance HubSpot" not in message


async def test_un_autre_refus_de_hubspot_reste_une_erreur_d_integration(
    respx_router: respx.MockRouter,
) -> None:
    respx_router.route(method="PATCH", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/D").mock(
        return_value=httpx.Response(
            400, json={"status": "error", "message": "x", "category": "VALIDATION_ERROR"}
        )
    )

    with pytest.raises(IntegrationError) as refus:
        await HubSpotClient().modifier_transaction("D", {"amount": "12"})

    assert not isinstance(refus.value, ProprieteInconnueError)


async def test_une_ligne_ecrite_sur_une_propriete_inconnue_est_reconnue(
    respx_router: respx.MockRouter,
) -> None:
    """Les lots rendent le détail sous `errors[]` : il y est cherché aussi."""
    corps = _refus_propriete_inconnue("prix_unitaire")
    respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/line_items"
    ).mock(return_value=httpx.Response(400, json={"status": "error", "errors": [corps]}))
    client = HubSpotClient(
        correspondance=CorrespondanceHubSpot(proprietes_ligne={"price": "prix_unitaire"})
    )

    with pytest.raises(ProprieteInconnueError) as refus:
        await client.creer_ligne("D", {"name": "Phase 1", "price": "450"})

    assert refus.value.proprietes == {"price": "prix_unitaire"}


async def test_une_ligne_modifiee_sur_une_propriete_inconnue_est_reconnue(
    respx_router: respx.MockRouter,
) -> None:
    corps = _refus_propriete_inconnue("prix_unitaire")
    respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/line_items/batch/update"
    ).mock(return_value=httpx.Response(400, json={"status": "error", "errors": [corps]}))
    client = HubSpotClient(
        correspondance=CorrespondanceHubSpot(proprietes_ligne={"price": "prix_unitaire"})
    )

    with pytest.raises(ProprieteInconnueError) as refus:
        await client.modifier_lignes("D", {"L1": {"name": "Phase 1", "price": "450"}})

    assert refus.value.proprietes == {"price": "prix_unitaire"}
