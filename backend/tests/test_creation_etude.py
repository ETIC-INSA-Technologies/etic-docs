"""Création d'une étude — cahier §5.1.1 (décision §15.6), MET-01, MET-02, MET-13, MET-14.

Chaque création est déclenchée **par HTTP**, HubSpot simulé au niveau réseau : c'est le vrai
client, la vraie dérivation de l'identifiant et la vraie resynchronisation qui sont traversés.

Trois propriétés dominent ce fichier :

- l'identifiant vient **de HubSpot** (nom + type de contrat), jamais du client ;
- un refus **n'écrit rien** — sauf l'incohérence d'un identifiant en double, consignée pour
  l'écran d'administration malgré le refus ;
- un bon de commande emporte sa convention cadre, retrouvée ou créée, et jamais devinée.
"""

from __future__ import annotations

import logging

import pytest
from sqlalchemy.orm import Session

from app.core.logging import HORS_JOURNAL_ERREURS
from app.models import Etude
from app.services import etudes_json
from tests.aides import erreur, evenements_audit
from tests.conftest import CHEMIN_CARTE_ETUDES

RACINE = "/api/v1/etudes"


def _creer(client, entetes, deal_id: str):
    return client.post(RACINE, headers=entetes, json={"hubspot_deal_id": deal_id})


@pytest.fixture(autouse=True)
def _contacts(contacts_hubspot) -> None:
    """La création resynchronise l'étude : ses associations doivent répondre."""
    contacts_hubspot()


def _etudes(db: Session) -> list[Etude]:
    db.expire_all()
    return db.query(Etude).order_by(Etude.numero).all()


# --- Chemin nominal ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dealname", "type_contrat", "numero"),
    [("3732 - Audit de l'infrastructure", "CE", "3732"), ("4117 - EDF", "CC", "4117")],
)
def test_creation_ce_ou_cc_depuis_l_admin(
    client, entetes_manage, transaction_hubspot, db: Session, dealname, type_contrat, numero
):
    """§5.1.1 : l'identifiant est dérivé du nom **et** du type lus dans HubSpot."""
    transaction_hubspot(transactions={"DEAL-1": (dealname, type_contrat)})

    reponse = _creer(client, entetes_manage, "DEAL-1")

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["numero"] == numero
    assert corps["type_contrat"] == type_contrat
    assert corps["convention_cadre_id"] is None
    assert corps["hubspot_deal_id"] == "DEAL-1"


def test_l_etude_nait_avec_son_json_et_sa_fraicheur(
    client, entetes_manage, transaction_hubspot, contacts_hubspot, db: Session
):
    """Décision : synchronisation immédiate — bloc Personnes et fraîcheur dès la création."""
    transaction_hubspot(transactions={"DEAL-1": ("3732 - Audit", "CE")})
    contacts_hubspot((("C-1", ("Intervenant.e",), {}),))

    etude = _creer(client, entetes_manage, "DEAL-1").json()
    json_etude = client.get(f"{RACINE}/{etude['id']}/json", headers=entetes_manage).json()

    assert json_etude["fraicheur"]["sync_at"] is not None
    assert json_etude["payload"]["etude"] == {
        "numero": "3732",
        "hubspot_deal_id": "DEAL-1",
        "type_contrat": "CE",
        "titre": "Audit",
    }
    assert json_etude["payload"]["personnes"]["intervenants"] == [
        {"hubspot_contact_id": "C-1", "taux_retribution": None}
    ]


def test_la_creation_est_journalisee(client, entetes_manage, transaction_hubspot, db: Session):
    """NFR-04 : `etude.creation`, avec son acteur ; la resynchronisation initiale en fait partie
    et n'a pas d'entrée à elle (§15.56)."""
    transaction_hubspot(transactions={"DEAL-1": ("3732 - Audit", "CE")})

    corps = _creer(client, entetes_manage, "DEAL-1").json()

    actions = [entree.action for entree in evenements_audit(db)]
    assert actions == ["etude.creation"]
    (creation,) = evenements_audit(db, action="etude.creation")
    assert creation.cible_id == str(corps["id"])
    assert creation.acteur_id == "membre-gestionnaire"
    assert creation.details["numero"] == "3732"
    assert creation.details["automatique"] is False


def test_le_dossier_drive_n_est_pas_cree_a_la_creation(
    client, entetes_manage, transaction_hubspot, drive_simule
):
    """Décision : le dossier Drive naît au premier import, pas avant — pas de dossier vide."""
    transaction_hubspot(transactions={"DEAL-1": ("3732 - Audit", "CE")})

    assert _creer(client, entetes_manage, "DEAL-1").status_code == 201
    assert drive_simule.appels == []


# --- Bons de commande et convention cadre ------------------------------------------------


def test_bc_rattache_a_une_cc_existante(
    client, entetes_manage, transaction_hubspot, recherche_hubspot, make_etude, db: Session
):
    """La CC existe déjà dans ETIC Docs : le BC s'y rattache, HubSpot n'est pas interrogé."""
    convention = make_etude(numero="4117", hubspot_deal_id="DEAL-CC", type_contrat="CC")
    transaction_hubspot(transactions={"DEAL-BC": ("4117 - BC 1 - Etude de marché", "BC")})
    route_recherche = recherche_hubspot()

    reponse = _creer(client, entetes_manage, "DEAL-BC")

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["numero"] == "41171"
    assert reponse.json()["convention_cadre_id"] == convention.id
    assert route_recherche.call_count == 0


def test_bc_cree_sa_convention_cadre_depuis_hubspot(
    client, entetes_manage, transaction_hubspot, recherche_hubspot, db: Session
):
    """La CC n'existe pas encore : retrouvée dans HubSpot et créée dans la même opération.

    La recherche rend volontairement des transactions en trop — un autre numéro, un BC mal typé :
    seule compte celle dont le nom et le type dérivent **exactement** l'identifiant 4117.
    """
    transaction_hubspot(transactions={"DEAL-BC": ("4117 - BC 12 - Etude", "BC")})
    recherche_hubspot(
        (
            ("DEAL-CC", "4117 - EDF", "CC"),
            ("DEAL-AUTRE", "4118 - Autre convention", "CC"),
            ("DEAL-BRUIT", "4117 - BC 3", "CC"),
        )
    )

    reponse = _creer(client, entetes_manage, "DEAL-BC")

    assert reponse.status_code == 201, reponse.text
    convention, bon = _etudes(db)
    assert (convention.numero, convention.type_contrat, convention.hubspot_deal_id) == (
        "4117",
        "CC",
        "DEAL-CC",
    )
    assert (bon.numero, bon.type_contrat, bon.convention_cadre_id) == (
        "411712",
        "BC",
        convention.id,
    )
    creations = evenements_audit(db, action="etude.creation")
    assert [entree.details["automatique"] for entree in creations] == [True, False]
    # Les deux études naissent avec leur JSON.
    assert etudes_json.chercher(db, convention.id) is not None
    assert etudes_json.chercher(db, bon.id) is not None


@pytest.mark.parametrize(
    ("resultats", "raison"),
    [
        ((), "introuvable"),
        ((("DEAL-X", "4117 - BC 3", "CC"),), "introuvable"),
        ((("DEAL-C1", "4117 - EDF", "CC"), ("DEAL-C2", "4117 - EDF bis", "CC")), "ambigue"),
    ],
    ids=["aucune", "aucune_valide", "plusieurs"],
)
def test_bc_sans_convention_cadre_resolue_ne_cree_rien(
    client, entetes_manage, transaction_hubspot, recherche_hubspot, db: Session, resultats, raison
):
    """Sans CC unique dans HubSpot, rien n'est créé — ni le BC, ni une CC devinée."""
    transaction_hubspot(transactions={"DEAL-BC": ("4117 - BC 1", "BC")})
    recherche_hubspot(resultats)

    reponse = _creer(client, entetes_manage, "DEAL-BC")

    assert reponse.status_code == 400, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "framework_agreement_unresolved"
    assert corps["details"]["raison"] == raison
    assert _etudes(db) == []
    assert list(evenements_audit(db)) == []


def test_bc_refuse_si_l_identifiant_de_cc_est_une_ce(
    client, entetes_manage, transaction_hubspot, make_etude, db: Session
):
    """Une étude 4117 de type CE ne peut pas encadrer un bon de commande."""
    make_etude(numero="4117", hubspot_deal_id="DEAL-CE", type_contrat="CE")
    transaction_hubspot(transactions={"DEAL-BC": ("4117 - BC 1", "BC")})

    reponse = _creer(client, entetes_manage, "DEAL-BC")

    assert reponse.status_code == 400
    assert erreur(reponse)["details"]["raison"] == "type_incompatible"


# --- Refus sans écriture (MET-14, §5.1.1) ------------------------------------------------


@pytest.mark.parametrize(
    ("dealname", "type_contrat", "code", "statut"),
    [
        ("Refonte du site", "CE", "invalid_deal_name", 400),
        ("3732 - Audit", None, "invalid_contract_type", 400),
        ("3732 - Audit", "Autre", "invalid_contract_type", 400),
        ("3938 - BC 2", "CE", "contract_type_mismatch", 409),
        ("4117 - EDF", "BC", "contract_type_mismatch", 409),
    ],
)
def test_une_transaction_non_conforme_est_refusee_et_tracee_hors_audit(
    client,
    entetes_manage,
    transaction_hubspot,
    db: Session,
    caplog,
    dealname,
    type_contrat,
    code,
    statut,
):
    """MET-14 : refus explicite, **log applicatif structuré**, aucune écriture ni audit."""
    transaction_hubspot(transactions={"DEAL-1": (dealname, type_contrat)})

    with caplog.at_level(logging.WARNING):
        reponse = _creer(client, entetes_manage, "DEAL-1")

    assert reponse.status_code == statut, reponse.text
    assert erreur(reponse)["code"] == code
    assert _etudes(db) == []
    assert list(evenements_audit(db)) == []
    (trace,) = [r for r in caplog.records if r.getMessage() == "création d'étude refusée"]
    assert trace.hubspot_deal_id == "DEAL-1"
    assert trace.code == code
    assert trace.acteur_id == "membre-gestionnaire"
    # Fonctionnement normal, rendu à l'utilisateur : pas au journal des erreurs.
    assert getattr(trace, HORS_JOURNAL_ERREURS) is True


def test_identifiant_en_double_refuse_et_signale(
    client, entetes_manage, transaction_hubspot, make_etude, db: Session
):
    """Décision 6a : refus **et** signalement dans l'admin — le constat survit au refus."""
    detentrice = make_etude(numero="3732", hubspot_deal_id="DEAL-A")
    transaction_hubspot(transactions={"DEAL-B": ("3732 - Autre étude", "CE")})

    reponse = _creer(client, entetes_manage, "DEAL-B")

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["code"] == "study_identifier_taken"
    assert [etude.hubspot_deal_id for etude in _etudes(db)] == ["DEAL-A"]

    liste = client.get("/api/v1/incoherences", headers=entetes_manage).json()
    (incoherence,) = liste["items"]
    assert incoherence["nature"] == "identifiant_en_double"
    assert incoherence["hubspot_deal_id"] == "DEAL-B"
    assert incoherence["etude_id"] == detentrice.id
    assert incoherence["etude_numero"] == "3732"
    assert "HubSpot" in incoherence["message"]
    assert [e.action for e in evenements_audit(db)] == ["incoherence.detection"]


def test_le_doublon_signale_est_leve_par_la_creation_qui_aboutit(
    client, entetes_manage, transaction_hubspot, make_etude, db: Session
):
    """Le nom corrigé dans HubSpot, la création aboutit et lève le signalement resté ouvert —
    avec les vérifications de la resynchronisation, en une seule lecture des incohérences."""
    make_etude(numero="3732", hubspot_deal_id="DEAL-A")
    route = transaction_hubspot(transactions={"DEAL-B": ("3732 - Autre étude", "CE")})
    assert _creer(client, entetes_manage, "DEAL-B").status_code == 409

    route.side_effect = None
    transaction_hubspot(transactions={"DEAL-B": ("3733 - Autre étude", "CE")})
    reponse = _creer(client, entetes_manage, "DEAL-B")

    assert reponse.status_code == 201, reponse.text
    ouvertes = client.get("/api/v1/incoherences", headers=entetes_manage).json()
    assert ouvertes["items"] == []
    assert len(evenements_audit(db, action="incoherence.levee")) == 1


def test_une_transaction_deja_rattachee_ne_cree_pas_de_seconde_etude(
    client, entetes_manage, make_etude
):
    """MET-02 : une transaction, une étude — sans même interroger HubSpot."""
    etude = make_etude(numero="3732", hubspot_deal_id="DEAL-1")

    reponse = _creer(client, entetes_manage, "DEAL-1")

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "study_already_exists"
    assert erreur(reponse)["details"]["etude_id"] == etude.id


def test_une_transaction_inconnue_de_hubspot_repond_404(
    client, entetes_manage, transaction_hubspot
):
    """Ce n'est pas une panne : un 404 du CRM ne doit pas sortir en « service indisponible »."""
    transaction_hubspot(transactions={"DEAL-AUTRE": ("3732 - Audit", "CE")})

    reponse = _creer(client, entetes_manage, "DEAL-INCONNU")

    assert reponse.status_code == 404, reponse.text
    assert erreur(reponse)["code"] == "not_found"


def test_hubspot_indisponible_ne_cree_rien(client, entetes_manage, transaction_hubspot, db):
    """NFR-06 : `502` nommant HubSpot, aucune étude, aucune entrée d'audit."""
    transaction_hubspot(statut_http=503)

    reponse = _creer(client, entetes_manage, "DEAL-1")

    assert reponse.status_code == 502
    assert erreur(reponse)["details"]["service"] == "hubspot"
    assert _etudes(db) == []
    assert list(evenements_audit(db)) == []


def test_le_client_ne_fournit_ni_nom_ni_numero(client, entetes_manage):
    """MET-13 : aucune seconde voie d'attribution — le contrat refuse ces champs."""
    for champ in ({"dealname": "3732 - Audit"}, {"numero": "3732"}, {"type_contrat": "CE"}):
        reponse = client.post(
            RACINE, headers=entetes_manage, json={"hubspot_deal_id": "DEAL-1", **champ}
        )
        assert reponse.status_code == 422, champ


# --- Depuis la carte (HUB-06) ------------------------------------------------------------


@pytest.fixture
def creer_depuis_la_carte(requete_carte):
    """Bouton « Créer l'étude » de la carte, avec les droits du compte lié `HS-1`."""
    return lambda entetes_droits, deal_id: requete_carte(
        CHEMIN_CARTE_ETUDES, corps={"hubspot_deal_id": deal_id}, entetes_droits=entetes_droits
    )


@pytest.mark.parametrize("identite", ["entetes_write", "entetes_manage"])
def test_creation_depuis_l_etat_vide_de_la_carte(
    request: pytest.FixtureRequest,
    creer_depuis_la_carte,
    identite: str,
    make_liaison,
    transaction_hubspot,
    db: Session,
):
    """§5.1.1 : bouton « Créer l'étude » de la carte — requête signée, `write` requis (qu'un
    `manage` détient par implication).

    La réponse est le contexte complet de la carte, relu en base : la carte quitte l'état vide
    sans relire `/contexte`. Le lien vers l'admin n'y figure que pour un `manage` (HUB-05).
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(transactions={"DEAL-1": ("3732 - Audit", "CE")})

    reponse = creer_depuis_la_carte(request.getfixturevalue(identite), "DEAL-1")

    assert reponse.status_code == 201, reponse.text
    assert [etude.numero for etude in _etudes(db)] == ["3732"]
    contexte = reponse.json()
    assert contexte["etude"] == {"numero": "3732"}
    assert set(contexte["fraicheur"]) == {"sync_at"}
    assert (contexte["incoherences"], contexte["correction"]) == ([], None)
    assert contexte["documents"] == {
        "commerciaux": [],
        "contractuels": [],
        "tresorerie": [],
        "autres": [],
        "total": 0,
        "tronque": False,
    }
    assert (contexte["lien_admin"] is not None) is (identite == "entetes_manage")


def test_un_read_ne_cree_pas_d_etude_depuis_la_carte(
    creer_depuis_la_carte, entetes_read, make_liaison, db: Session
):
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    reponse = creer_depuis_la_carte(entetes_read, "DEAL-1")

    assert reponse.status_code == 403
    assert _etudes(db) == []


# --- Recherche par type (§5.1.1) ---------------------------------------------------------


def test_les_etudes_se_filtrent_par_type_de_contrat(client, entetes_manage, make_etude):
    """« Trier et exclure certains types lors de recherches » : ici, exclure les CC."""
    convention = make_etude(numero="4117", type_contrat="CC")
    make_etude(numero="41171", type_contrat="BC", convention_cadre=convention)
    make_etude(numero="3732", type_contrat="CE")

    reponse = client.get(
        RACINE, params=[("type_contrat", "CE"), ("type_contrat", "BC")], headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert sorted(ligne["numero"] for ligne in reponse.json()["items"]) == ["3732", "41171"]
