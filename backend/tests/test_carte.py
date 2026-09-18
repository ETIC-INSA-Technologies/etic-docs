"""Carte HubSpot sur la fiche Transaction — HUB-01 à HUB-06 (cahier §7).

Règle structurante de cette surface : **une transaction sans étude n'est pas une erreur**
(HUB-06). La carte doit afficher une invitation, jamais un écran rouge sur une transaction
qui n'a simplement pas encore d'étude.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy.orm import Session

from app.core.constants import PERMISSION_READ, PERMISSION_WRITE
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
    assert charge["incoherences"] == []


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
        "tronque": False,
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


# --- MET-15 et §5.1.1 : les incohérences sont couvertes par `tests/test_incoherences.py` ---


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


def test_hub01_hub02_le_contexte_embarque_les_documents(
    client,
    entetes_carte,
    entetes_read,
    make_liaison,
    make_etude,
    make_type_document,
    make_document,
    transaction_hubspot,
) -> None:
    """L'ouverture de la carte tient en un aller-retour : `/contexte` sert aussi les documents.

    Chaque `hubspot.fetch()` est relayé par HubSpot et repasse par la signature, la liaison et
    les droits ; enchaîner `/contexte` puis `/documents` doublait ce coût à chaque ouverture.
    Le contenu embarqué est **le même** que celui de `/documents`, route conservée.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    convention = make_type_document(code="CE", famille="contractuel")
    facture = make_type_document(code="FA", famille="tresorerie", role_destinataire="payeur")
    make_document(etude=etude, type_document=convention)
    make_document(etude=etude, type_document=facture)

    contexte = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_CONTEXTE,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )
    documents = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_DOCUMENTS,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    )

    assert contexte.status_code == 200, contexte.text
    embarques = contexte.json()["documents"]
    assert embarques["total"] == 2
    assert [d["type_code"] for d in embarques["contractuels"]] == ["CE"]
    assert [d["type_code"] for d in embarques["tresorerie"]] == ["FA"]
    assert embarques["autres"] == []
    assert embarques["tronque"] is False
    assert embarques == documents.json()


def test_hub01_une_liste_coupee_se_dit_coupee(
    client,
    entetes_carte,
    entetes_read,
    make_liaison,
    make_etude,
    make_type_document,
    make_document,
    monkeypatch,
) -> None:
    """Au-delà de la limite, la carte reçoit `tronque` : une liste coupée ne se dit pas complète.

    Les documents rendus sont les plus récents ; `total` reste le compte réel, pour que la carte
    puisse dire combien lui échappent et renvoyer vers l'admin.
    """
    from app.api.v1 import carte as module_carte

    monkeypatch.setattr(module_carte, "LIMITE_DOCUMENTS_CARTE", 2)
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    convention = make_type_document(code="CE", famille="contractuel")
    for _ in range(3):
        make_document(etude=etude, type_document=convention)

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
    assert len(charge["contractuels"]) == 2
    assert charge["tronque"] is True

    monkeypatch.setattr(module_carte, "LIMITE_DOCUMENTS_CARTE", 3)
    entiere = _get(
        client,
        entetes_carte,
        entetes_read,
        CHEMIN_DOCUMENTS,
        hubspot_deal_id=etude.hubspot_deal_id,
        userId="HS-1",
    ).json()
    assert len(entiere["contractuels"]) == 3
    assert entiere["tronque"] is False


def test_hub06_le_contexte_sans_etude_embarque_des_sections_vides(
    client, entetes_carte, entetes_read, make_liaison
) -> None:
    """HUB-06 : même sans étude, la carte trouve ses sections dans la réponse — vides."""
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
    embarques = reponse.json()["documents"]
    assert embarques["etude_id"] is None
    assert (embarques["contractuels"], embarques["tresorerie"], embarques["autres"]) == ([], [], [])
    assert embarques["message"]


def test_le_contexte_publie_son_chronometrage(
    client, entetes_carte, entetes_read, make_liaison, make_etude, transaction_hubspot, caplog
) -> None:
    """Diagnostic de latence : chaque étape du traitement est mesurée et publiée.

    La carte relit `Server-Timing` quand un appel est lent : l'écart avec sa propre mesure est
    le coût du relais HubSpot, que le serveur ne voit pas.
    """
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    with caplog.at_level("INFO", logger="app.core.chronometrage"):
        reponse = _get(
            client,
            entetes_carte,
            entetes_read,
            CHEMIN_CONTEXTE,
            hubspot_deal_id=etude.hubspot_deal_id,
            userId="HS-1",
        )

    assert reponse.status_code == 200, reponse.text
    etapes = {
        mesure.split(";")[0].strip() for mesure in reponse.headers["Server-Timing"].split(",")
    }
    assert {"signature", "coherence", "lecture", "total"} <= etapes
    (releve,) = [r for r in caplog.records if r.getMessage() == "carte.chronometrage"]
    assert releve.route == "contexte"
    assert set(releve.etapes_ms) == etapes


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


def test_auth06_carte_sans_droit_write_refusee_sur_une_ecriture(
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
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_WRITE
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
    assert erreur(reponse)["details"]["required_permission"] == PERMISSION_WRITE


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
