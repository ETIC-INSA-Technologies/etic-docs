"""Carte HubSpot sur la fiche Transaction — HUB-01 à HUB-06 (cahier §7).

Règle structurante de cette surface : **une transaction sans étude n'est pas une erreur**
(HUB-06). La carte doit afficher une invitation, jamais un écran rouge sur une transaction
qui n'a simplement pas encore d'étude.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy.orm import Session

from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ
from app.models import Etude
from tests.aides import chemin_avec_params, erreur, evenements_audit

CHEMIN_CONTEXTE = "/api/v1/carte/contexte"
CHEMIN_DOCUMENTS = "/api/v1/carte/documents"
CHEMIN_RESYNC = "/api/v1/carte/resynchroniser"


def _get(client, entetes_carte, entetes_droits: dict[str, str], chemin_base: str, **params: str):
    """GET signé de la carte, avec les droits du compte lié (mode `mock`).

    Les routes de lecture exigent `eticdocs.read` (AUTH-06) : un test HUB-xx qui ne parle pas
    d'autorisation doit donc dire de quels droits dispose le compte lié, sans quoi il
    testerait un 403 au lieu de ce qu'il annonce.
    """
    chemin = chemin_avec_params(chemin_base, **params)
    return client.get(chemin, headers={**entetes_carte(chemin), **entetes_droits})


# --- HUB-06 : état vide explicite ---------------------------------------------------------


def test_hub06_transaction_sans_etude_etat_vide_explicite(
    client, entetes_carte, entetes_read, make_liaison
) -> None:
    """HUB-06 : `etude: null` + message, jamais une erreur."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id="DEAL-SANS-ETUDE",
        userId="HS-1",
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["hubspot_deal_id"] == "DEAL-SANS-ETUDE"
    assert charge["etude"] is None
    assert charge["json_etude"] is None
    assert charge["lien_admin"] is None
    assert charge["message"]
    assert "numéro d'étude" in charge["message"]


def test_hub06_documents_sans_etude_etat_vide_explicite(
    client, entetes_carte, entetes_read, make_liaison
) -> None:
    """HUB-06 : la section Documents suit la même règle — sections vides, pas de 404."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_DOCUMENTS,
        hubspot_deal_id="DEAL-SANS-ETUDE",
        userId="HS-1",
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["etude_id"] is None
    assert charge == {
        "hubspot_deal_id": "DEAL-SANS-ETUDE",
        "etude_id": None,
        "contractuels": [],
        "tresorerie": [],
        "autres": [],
        "total": 0,
        "message": charge["message"],
    }
    assert charge["message"]


def test_hub06_etude_sans_json_est_aussi_un_etat_vide(
    client, entetes_carte, entetes_read, make_liaison, make_etude, transaction_hubspot
) -> None:
    """HUB-06 : une étude sans JSON se signale par un message, pas par une erreur."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["etude"]["numero"] == "0421"
    assert charge["json_etude"] is None
    assert charge["message"]


# --- MET-15 : écart de numéro d'étude -------------------------------------------------------


def test_met15_transaction_renommee_signalee_sans_renumeroter(
    client, entetes_carte, entetes_read, transaction_hubspot, make_liaison, make_etude, db: Session
) -> None:
    """MET-15 : le renommage est **signalé** à la carte ; l'étude, elle, ne bouge pas."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot("0999 - Transaction renommée")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["ecart_numero"] == {
        "numero_en_base": "0421",
        "numero_derive": "0999",
    }
    db.expire_all()
    assert db.query(Etude).one().numero == "0421"


def test_met15_aucun_ecart_quand_le_nom_concorde(
    client, entetes_carte, entetes_read, transaction_hubspot, make_liaison, make_etude
) -> None:
    """MET-15 : le cas nominal ne signale rien — pas de bandeau permanent sur la carte."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot("0421 - Refonte du site")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    assert reponse.json()["ecart_numero"] is None


@pytest.mark.parametrize(
    ("cas", "dealname", "statut_http"),
    [
        ("hubspot_indisponible", None, 503),
        ("nom_non_conforme", "Refonte du site (sans numéro)", None),
    ],
)
def test_met15_controle_impossible_ne_bloque_pas_la_lecture(
    client,
    entetes_carte,
    entetes_read,
    transaction_hubspot,
    make_liaison,
    make_etude,
    cas: str,
    dealname: str | None,
    statut_http: int | None,
) -> None:
    """NFR-06 : un contrôle d'affichage qui échoue n'affirme rien et ne casse pas la carte.

    « Vérification impossible » se dit en n'affichant pas d'écart — jamais en transformant
    une consultation en erreur, ni en affirmant « aucun écart » plus fort qu'on ne le sait.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot(dealname, statut_http=statut_http)
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["ecart_numero"] is None
    assert charge["etude"]["numero"] == "0421"


# --- HUB-01, HUB-02, HUB-05 -----------------------------------------------------------------


def test_hub01_hub02_documents_repartis_par_famille(
    client, entetes_carte, entetes_read, make_liaison, make_etude, make_type_document, make_document
) -> None:
    """HUB-01/HUB-02 : la répartition vient du référentiel, pas d'une heuristique de la carte."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    convention = make_type_document(code="CE", famille="contractuel")
    facture = make_type_document(code="FA", famille="tresorerie", role_destinataire="payeur")
    divers = make_type_document(code="ZZ", famille="autre", role_destinataire="client")
    make_document(etude=etude, type_document=convention)
    make_document(etude=etude, type_document=facture)
    make_document(etude=etude, type_document=divers)

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_DOCUMENTS,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["total"] == 3
    assert [d["type_code"] for d in charge["contractuels"]] == ["CE"]
    assert [d["type_code"] for d in charge["tresorerie"]] == ["FA"]
    assert [d["type_code"] for d in charge["autres"]] == ["ZZ"]
    assert charge["message"] is None

    # HUB-01 : la carte affiche le nom du fichier, son statut et son lien d'ouverture Drive.
    # Les asserter ici évite qu'un champ disparaisse sans qu'aucun test ne bronche (INT-04).
    ligne = charge["contractuels"][0]
    assert ligne["nom_fichier"]
    assert ligne["statut"] == "brouillon"
    assert ligne["lien_drive"]
    assert ligne["etude_numero"] == "0421"


def test_hub05_lien_profond_vers_l_admin(
    client, entetes_carte, entetes_read, make_liaison, make_etude, transaction_hubspot
) -> None:
    """HUB-05 : la carte reçoit un lien profond construit depuis `ADMIN_BASE_URL`."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    assert reponse.json()["lien_admin"] == f"https://docs.test/etudes/{etude.id}"


def test_hub04_json_et_fraicheur_servis_a_la_carte(
    client,
    entetes_carte,
    entetes_read,
    entetes_manage,
    make_liaison,
    make_etude,
    transaction_hubspot,
) -> None:
    """HUB-04 : la carte affiche la fraîcheur du JSON (MET-08)."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={"payload": {"synthese": {"description": "Refonte"}}},
        headers=entetes_manage,
    )

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    charge = reponse.json()
    assert charge["json_etude"]["payload"]["synthese"]["description"] == "Refonte"
    assert charge["json_etude"]["fraicheur"]["perimee"] is False
    assert charge["message"] is None


# --- AUTH-06 : les droits sont ceux du compte lié ---------------------------------------------


def test_auth06_carte_sans_droit_manage_refusee_sur_une_ecriture(
    client, entetes_carte, entetes_read, make_liaison, make_etude, db: Session
) -> None:
    """AUTH-06 : le contrôle reste **côté serveur** et le 403 porte `required_permission`."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(CHEMIN_RESYNC, userId="HS-1")
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()

    reponse = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            **entetes_read,
            "Content-Type": "application/json",
        },
    )

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_MANAGE
    assert list(evenements_audit(db)) == []


@pytest.mark.parametrize(
    ("chemin_base", "permission"),
    [
        (CHEMIN_CONTEXTE, PERMISSION_READ),
        (CHEMIN_DOCUMENTS, PERMISSION_READ),
    ],
)
def test_auth06_carte_sans_droit_du_tout_ne_lit_rien(
    client, entetes_carte, droits_carte, make_liaison, make_etude, chemin_base, permission
) -> None:
    """AUTH-06 : sans aucun droit, la carte ne **lit** pas non plus — 403, jamais un repli.

    Un membre lié n'est pas pour autant autorisé sur ETIC Docs : `/authz/permissions` peut
    répondre `200` avec une liste vide (« tout membre actif peut se connecter, l'identité ne
    confère aucun droit en soi »). Les lectures de la carte exigent `eticdocs.read`.
    """
    droits_carte("M-1", permissions=())
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    make_etude(hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(chemin_base, hubspot_deal_id="DEAL-0421", userId="HS-1")

    reponse = client.get(chemin, headers=entetes_carte(chemin))

    assert reponse.status_code == 403, reponse.text
    assert erreur(reponse)["details"]["required_permission"] == permission


def test_auth06_carte_sans_droit_du_tout_refusee(
    client, entetes_carte, droits_carte, make_liaison, make_etude
) -> None:
    """AUTH-06 : sans droits résolus, la carte n'écrit pas — 403, jamais un repli."""
    droits_carte("M-1", permissions=())
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params(CHEMIN_RESYNC, userId="HS-1")
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()

    reponse = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            "Content-Type": "application/json",
        },
    )

    assert reponse.status_code == 403
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_MANAGE


def test_hub06_resynchronisation_sans_etude_ne_doit_pas_se_dire_forbidden(
    client, entetes_carte, entetes_manage, make_liaison
) -> None:
    """HUB-06 : « transaction sans étude » ne doit pas emprunter le code d'erreur d'AUTH-02."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    chemin = chemin_avec_params(CHEMIN_RESYNC, userId="HS-1")
    corps = json.dumps({"hubspot_deal_id": "DEAL-SANS-ETUDE"}).encode()

    reponse = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            **entetes_manage,
            "Content-Type": "application/json",
        },
    )

    assert erreur(reponse)["code"] != "forbidden", reponse.text


def test_nfr05_la_carte_ne_renvoie_aucun_email(
    client, entetes_carte, entetes_read, make_liaison, make_etude, transaction_hubspot
) -> None:
    """NFR-05 : l'e-mail n'est pas persisté et ne remonte pas de la liaison."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(hubspot_deal_id="DEAL-0421")

    reponse = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    assert "@" not in reponse.text


def test_carte_deal_id_obligatoire(client, entetes_carte, entetes_read, make_liaison) -> None:
    """Contrat : `hubspot_deal_id` est requis — un appel sans transaction est une erreur client."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    chemin = chemin_avec_params(CHEMIN_CONTEXTE, userId="HS-1")

    reponse = client.get(chemin, headers={**entetes_carte(chemin), **entetes_read})

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "validation_error"
