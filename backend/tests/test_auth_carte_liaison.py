"""Liaison de compte HubSpot ↔ ETIC Members — AUTH-04, AUTH-05, AUTH-06, NFR-05, NFR-06.

L'annuaire ETIC Members est mocké **au niveau HTTP** (`respx`) et non en remplaçant une
méthode d'`AnnuaireClient` : c'est ce qui fait que ces tests couvrent réellement la couche
d'intégration (en-têtes d'application, `fields=`, filtres) et survivent à un refactoring
interne.
"""

from __future__ import annotations

import json
import logging

import httpx
import pytest
import respx
from sqlalchemy.orm import Session

from app.auth.etic_members import CHEMIN_ME, CHEMIN_TOKEN
from app.auth.liaison import resoudre_liaison
from app.core.constants import PERMISSION_READ
from app.core.errors import AppError
from app.integrations.annuaire import AnnuaireClient
from app.models import LiaisonCompte
from tests import HOTE_ETIC_MEMBERS
from tests.aides import base_contient, chemin_avec_params, erreur, evenements_audit
from tests.conftest import _page_membres as _page

CHEMIN_CONTEXTE = "/api/v1/carte/contexte"
CHEMIN_LIAGE = "/api/v1/carte/liaison/demarrer"
CHEMIN_MEMBRES = "/api/ext/v1/directory/members"

EMAIL_MEMBRE = "clara.dupont@etic-insa.com"
MEMBRE_ID = "membre-etic-42"


def _requete_carte(client, entetes_carte, deal_id: str, *, user_id: str, email: str | None = None):
    chemin = chemin_avec_params(
        CHEMIN_CONTEXTE,
        hubspot_deal_id=deal_id,
        userId=user_id,
        userEmail=email,
    )
    return client.get(chemin, headers=entetes_carte(chemin))


# --- AUTH-04 : rapprochement automatique à la première requête -----------------------------


def test_auth04_liaison_creee_des_la_premiere_requete(
    client,
    entetes_carte,
    droits_carte,
    transaction_hubspot,
    annuaire_route,
    make_etude,
    db: Session,
) -> None:
    """AUTH-04 : e-mail concordant → liaison créée **sans aucune interaction** utilisateur."""
    transaction_hubspot()
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    route = annuaire_route(par_email=[{"id": MEMBRE_ID, "email": EMAIL_MEMBRE}])

    reponse = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etude"]["numero"] == "0421"

    db.expire_all()
    liaison = db.query(LiaisonCompte).one()
    assert liaison.hubspot_user_id == "HS-42"
    assert liaison.membre_id == MEMBRE_ID
    assert liaison.methode == "rapprochement_email"
    assert liaison.derniere_utilisation_at is not None
    # `hubspot_id` d'abord (sans scope contact), puis l'e-mail (NFR-03, NFR-05).
    assert route.call_count == 2


def test_auth04_lookup_hubspot_id_prioritaire_et_sans_scope_contact(
    client,
    entetes_carte,
    droits_carte,
    transaction_hubspot,
    annuaire_route,
    make_etude,
    db: Session,
) -> None:
    """AUTH-04 : une correspondance par `hubspot_id` évite l'appel e-mail — et son scope."""
    transaction_hubspot()
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    route = annuaire_route(
        par_hubspot_id=[{"id": MEMBRE_ID, "hubspot_id": "HS-42"}],
        par_email=[{"id": "membre-qui-ne-doit-pas-etre-choisi", "email": EMAIL_MEMBRE}],
    )

    reponse = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )

    assert reponse.status_code == 200, reponse.text
    assert route.call_count == 1
    db.expire_all()
    assert db.query(LiaisonCompte).one().membre_id == MEMBRE_ID
    assert route.calls[0].request.url.params["fields"] == "id,first_name,last_name,hubspot_id"


def test_auth04_requetes_suivantes_sans_nouvel_appel_annuaire(
    client,
    entetes_carte,
    droits_carte,
    transaction_hubspot,
    annuaire_route,
    make_etude,
    db: Session,
) -> None:
    """AUTH-04/AUTH-05 : une fois liée, la requête suivante est attribuée sans annuaire."""
    transaction_hubspot()
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    route = annuaire_route(par_email=[{"id": MEMBRE_ID, "email": EMAIL_MEMBRE}])

    premiere = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )
    appels_apres_liage = route.call_count

    seconde = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )
    troisieme = _requete_carte(client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42")

    assert (premiere.status_code, seconde.status_code, troisieme.status_code) == (200, 200, 200)
    assert route.call_count == appels_apres_liage
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 1


def test_auth04_liaison_journalisee_une_seule_fois(
    client,
    entetes_carte,
    droits_carte,
    transaction_hubspot,
    annuaire_route,
    make_etude,
    db: Session,
) -> None:
    """AUTH-04/NFR-04 : le liage produit **une** entrée `compte.liage`, la réutilisation zéro."""
    transaction_hubspot()
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(par_email=[{"id": MEMBRE_ID, "email": EMAIL_MEMBRE}])

    _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )
    _requete_carte(client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42")

    entrees = list(evenements_audit(db, action="compte.liage"))
    assert len(entrees) == 1
    entree = entrees[0]
    assert entree.acteur_type == "membre"
    assert entree.acteur_id == MEMBRE_ID
    assert entree.cible_type == "liaison_compte"
    assert entree.details["methode"] == "rapprochement_email"
    assert entree.details["critere"] == "email"


def test_nfr05_aucun_email_persiste(
    client,
    entetes_carte,
    droits_carte,
    transaction_hubspot,
    annuaire_route,
    make_etude,
    db: Session,
) -> None:
    """NFR-05 : l'e-mail de rapprochement ne survit ni en base, ni dans l'audit, ni en réponse."""
    transaction_hubspot()
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(par_email=[{"id": MEMBRE_ID, "email": EMAIL_MEMBRE}])

    reponse = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )

    assert reponse.status_code == 200
    assert EMAIL_MEMBRE not in reponse.text
    assert not base_contient(EMAIL_MEMBRE), "l'e-mail de rapprochement est persisté en base"

    entree = evenements_audit(db, action="compte.liage")[0]
    assert EMAIL_MEMBRE not in json.dumps(entree.details, ensure_ascii=False)
    assert not hasattr(db.query(LiaisonCompte).one(), "email")


def test_auth04_correspondance_non_stricte_refusee(
    client, entetes_carte, annuaire_route, make_etude, db: Session
) -> None:
    """AUTH-04 : la recherche annuaire est textuelle — l'égalité stricte est revérifiée ici."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(par_email=[{"id": "autre-membre", "email": "clara.dupont@autre-domaine.test"}])

    reponse = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["code"] == "account_link_required"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


def test_auth04_correspondance_ambigue_refusee(
    client, entetes_carte, annuaire_route, make_etude, db: Session
) -> None:
    """AUTH-04 : deux membres pour un même e-mail → aucun liage, plutôt qu'un liage au hasard."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(
        par_email=[
            {"id": "membre-a", "email": EMAIL_MEMBRE},
            {"id": "membre-b", "email": EMAIL_MEMBRE},
        ]
    )

    reponse = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["code"] == "account_link_required"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


def test_auth05_sans_correspondance_la_carte_est_invitee_au_liage(
    client, entetes_carte, annuaire_route, make_etude, db: Session
) -> None:
    """AUTH-05 : aucun rapprochement possible → `account_link_required` (401), popup SSO."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route()

    reponse = _requete_carte(client, entetes_carte, etude.hubspot_deal_id, user_id="HS-INCONNU")

    assert reponse.status_code == 401
    corps = erreur(reponse)
    assert corps["code"] == "account_link_required"
    assert corps["details"]["hubspot_user_id"] == "HS-INCONNU"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


def test_auth04_membre_deja_lie_n_est_pas_vole(
    client, entetes_carte, annuaire_route, make_liaison, make_etude, db: Session
) -> None:
    """AUTH-04 : un membre ETIC Members n'est lié qu'à un seul utilisateur HubSpot."""
    make_liaison(hubspot_user_id="HS-PREMIER", membre_id=MEMBRE_ID)
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(par_email=[{"id": MEMBRE_ID, "email": EMAIL_MEMBRE}])

    reponse = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-SECOND", email=EMAIL_MEMBRE
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["code"] == "account_link_required"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 1


# --- AUTH-05 : liage explicite par le SSO, sans cookie sur la requête signée ---------------


def _demarrer_liage(client, entetes_carte, *, user_id: str) -> httpx.Response:
    """Premier temps du liage : la carte demande son lien de connexion (requête signée)."""
    chemin = chemin_avec_params(CHEMIN_LIAGE, userId=user_id)
    corps = json.dumps({}).encode()
    return client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            "Content-Type": "application/json",
        },
    )


def _derouler_sso(client, url_liage: str, *, membre_id: str, route_token) -> httpx.Response:
    """Deuxième et troisième temps : l'onglet ouvre le lien, le SSO revient au callback.

    Reproduit ce que fait un navigateur : le cookie de session voyage entre `/auth/login` et
    `/auth/callback`, et **jamais** sur les requêtes signées de la carte, qui partent des
    serveurs de HubSpot.
    """
    route_token.mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "jeton-utilisateur",
                "token_type": "Bearer",
                "expires_in": 3600,
                "member": {"id": membre_id, "email": EMAIL_MEMBRE, "display_name": "Clara"},
            },
        )
    )
    depart = client.get(url_liage.replace("https://docs.test", ""), follow_redirects=False)
    assert depart.status_code == 302, depart.text
    state = httpx.URL(depart.headers["location"]).params["state"]

    return client.get(
        "/api/v1/auth/callback",
        params={"code": "code-sso", "state": state},
        follow_redirects=False,
    )


@pytest.fixture
def route_token(respx_router: respx.MockRouter) -> respx.Route:
    """`POST /sso/token` d'ETIC Members — l'échange du code au retour du SSO."""
    return respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_TOKEN)


def test_auth05_liage_complet_sans_cookie_sur_la_requete_signee(
    client, entetes_carte, droits_carte, transaction_hubspot, route_token, make_etude, db: Session
) -> None:
    """AUTH-05 : le flux complet aboutit **sans** cookie sur la requête de la carte.

    C'est le cas qui condamnait l'implémentation précédente : `hubspot.fetch()` est relayé par
    les serveurs de HubSpot, sans cookie. Ici, l'identité HubSpot voyage dans le jeton de liage
    et se rejoint au callback, où le membre vient d'être authentifié.
    """
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    ouverture = _demarrer_liage(client, entetes_carte, user_id="HS-SSO")
    assert ouverture.status_code == 200, ouverture.text
    url_liage = ouverture.json()["url_liage"]
    assert "/api/v1/auth/login?liage=" in url_liage
    # Le jeton ne porte rien de lisible : l'identité HubSpot y est scellée, pas exposée.
    assert "HS-SSO" not in url_liage

    retour = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)
    assert retour.status_code == 200, retour.text
    assert "Compte lié" in retour.text

    db.expire_all()
    liaison = db.query(LiaisonCompte).one()
    assert liaison.hubspot_user_id == "HS-SSO"
    assert liaison.membre_id == MEMBRE_ID
    assert liaison.methode == "sso"
    assert len(list(evenements_audit(db, action="compte.liage"))) == 1

    # Critère d'acceptation AUTH-05 : plus aucune interaction ensuite.
    client.cookies.clear()
    suivante = _requete_carte(client, entetes_carte, etude.hubspot_deal_id, user_id="HS-SSO")
    assert suivante.status_code == 200, suivante.text


def test_auth05_jeton_de_liage_a_usage_unique(
    client, entetes_carte, route_token, make_etude, db: Session
) -> None:
    """AUTH-05 : rejouer le même aller-retour SSO ne relie rien une seconde fois.

    La clé de session est retirée à la consommation : le second passage est une connexion
    admin ordinaire, qui redirige au lieu de lier.
    """
    make_etude(hubspot_deal_id="DEAL-0421")
    url_liage = _demarrer_liage(client, entetes_carte, user_id="HS-SSO").json()["url_liage"]

    premier = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)
    assert premier.status_code == 200

    second = client.get(
        "/api/v1/auth/callback",
        params={"code": "code-sso", "state": "state-perime"},
        follow_redirects=False,
    )
    # Le liage ayant été consommé, ce second passage est une connexion admin ordinaire : son
    # `state` invalide la renvoie vers l'écran d'échec du front, sans rien lier.
    assert second.status_code == 302
    assert "error=unauthenticated" in second.headers["location"]

    db.expire_all()
    assert db.query(LiaisonCompte).count() == 1
    assert len(list(evenements_audit(db, action="compte.liage"))) == 1


def test_auth05_liage_refuse_sur_conflit_sans_rien_ecrire(
    client, entetes_carte, route_token, make_liaison, db: Session
) -> None:
    """AUTH-05 : un membre déjà lié à un autre utilisateur HubSpot n'est pas réassocié."""
    make_liaison(hubspot_user_id="HS-PREMIER", membre_id=MEMBRE_ID)
    url_liage = _demarrer_liage(client, entetes_carte, user_id="HS-SECOND").json()["url_liage"]

    retour = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert retour.status_code == 200
    assert "Liage refusé" in retour.text
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 1
    assert db.query(LiaisonCompte).one().hubspot_user_id == "HS-PREMIER"


@pytest.fixture
def route_me(respx_router: respx.MockRouter) -> respx.Route:
    """`PATCH /api/ext/v1/me` d'ETIC Members — inscription de `hubspot_id` (§3.10)."""
    return respx_router.route(method="PATCH", host=HOTE_ETIC_MEMBERS, path=CHEMIN_ME)


def test_auth05_liage_inscrit_hubspot_id_chez_etic_members(
    client, entetes_carte, route_token, route_me, db: Session
) -> None:
    """§3.10 : juste après l'échange, `PATCH /me` au nom du membre, avec **son** jeton."""
    route_me.mock(return_value=httpx.Response(200, json={}))
    url_liage = _demarrer_liage(client, entetes_carte, user_id="83871199").json()["url_liage"]

    retour = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert "Compte lié" in retour.text
    assert route_me.call_count == 1
    requete = route_me.calls[0].request
    assert requete.headers["Authorization"] == "Bearer jeton-utilisateur"
    assert requete.headers["X-Application-Code"] == "eticdocs"
    assert json.loads(requete.content) == {"hubspot_id": "83871199"}


@pytest.mark.parametrize(
    ("statut", "corps"),
    [
        (409, {"error": {"code": "conflict", "details": {"reason": "hubspot_id_already_set"}}}),
        (409, {"error": {"code": "conflict", "details": {"reason": "hubspot_id_taken"}}}),
        (403, {"error": {"code": "forbidden", "message": "Permission insuffisante."}}),
        (403, {"error": {"code": "member_disabled", "message": "Compte désactivé."}}),
        (401, {"error": {"code": "unauthenticated", "message": "Jeton applicatif invalide."}}),
    ],
    ids=["deja-renseigne", "pris", "scope-absent", "membre-desactive", "jeton-revoque"],
)
def test_auth05_refus_amont_n_empeche_pas_le_liage_local(
    client, entetes_carte, route_token, route_me, db: Session, caplog, statut, corps
) -> None:
    route_me.mock(return_value=httpx.Response(statut, json=corps))
    url_liage = _demarrer_liage(client, entetes_carte, user_id="83871199").json()["url_liage"]

    with caplog.at_level(logging.WARNING, logger="app.services.liaisons_compte"):
        retour = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert "Compte lié" in retour.text
    db.expire_all()
    assert db.query(LiaisonCompte).one().hubspot_user_id == "83871199"
    assert any("liage HubSpot refusé" in r.getMessage() for r in caplog.records)


def test_auth05_liage_refuse_localement_n_inscrit_rien_amont(
    client, entetes_carte, route_token, route_me, make_liaison
) -> None:
    """Un conflit local n'est pas propagé à l'annuaire d'ETIC Members."""
    make_liaison(hubspot_user_id="11111111", membre_id=MEMBRE_ID)
    url_liage = _demarrer_liage(client, entetes_carte, user_id="22222222").json()["url_liage"]

    retour = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert "Liage refusé" in retour.text
    assert route_me.call_count == 0


def test_auth05_liage_exige_la_signature(client, entetes_manage) -> None:
    """AUTH-05/AUTH-03 : l'identité HubSpot n'est jamais lue d'une requête non signée.

    Même munie d'une session d'administration, une requête non signée n'obtient pas de jeton
    de liage : l'identité HubSpot ne se déclare pas, elle se prouve.
    """
    reponse = client.post(
        chemin_avec_params(CHEMIN_LIAGE, userId="HS-USURPE"),
        json={},
        headers=entetes_manage,
    )

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["raison"] == "signature_absente"


@pytest.mark.parametrize("jeton", ["jeton-forge", ""])
def test_auth05_jeton_de_liage_forge_refuse(client, jeton: str) -> None:
    """AUTH-05 : un jeton fabriqué dans la barre d'adresse ne dépose aucune identité.

    Un jeton vide n'est pas un jeton : c'est une connexion admin ordinaire, qui redirige.
    """
    reponse = client.get(
        "/api/v1/auth/login", params={"liage": jeton} if jeton else {}, follow_redirects=False
    )

    if jeton:
        assert reponse.status_code == 400
        assert erreur(reponse)["details"]["raison"] == "jeton_liage_invalide"
    else:
        assert reponse.status_code == 302


def test_auth05_connexion_admin_ordinaire_ne_lie_aucun_compte(
    client, route_token, db: Session
) -> None:
    """AUTH-05 : se connecter à l'admin n'est pas un liage — aucune liaison, redirection."""
    depart = client.get("/api/v1/auth/login", follow_redirects=False)
    state = httpx.URL(depart.headers["location"]).params["state"]
    route_token.mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "jeton-utilisateur",
                "token_type": "Bearer",
                "expires_in": 3600,
                "member": {"id": MEMBRE_ID, "email": EMAIL_MEMBRE, "display_name": "Clara"},
            },
        )
    )

    retour = client.get(
        "/api/v1/auth/callback",
        params={"code": "code-sso", "state": state},
        follow_redirects=False,
    )

    assert retour.status_code == 302
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


# --- NFR-06 : annuaire indisponible ---------------------------------------------------------


def test_nfr06_annuaire_indisponible_etat_degrade_sans_ecriture(
    client, entetes_carte, annuaire_route, make_etude, db: Session
) -> None:
    """NFR-06 : « service indisponible » ≠ « compte inconnu » — 502 explicite, aucune écriture."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(statut=503)

    reponse = _requete_carte(
        client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE
    )

    assert reponse.status_code == 502, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "external_service_unavailable"
    assert corps["details"]["service"] == "annuaire"

    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    assert list(evenements_audit(db)) == []


def test_nfr06_annuaire_mal_configure_ne_se_confond_pas_avec_un_inconnu(
    client, entetes_carte, annuaire_route, make_etude, db: Session
) -> None:
    """NFR-06 : un scope annuaire manquant (403) remonte en 502, pas en `account_link_required`."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(statut=403)

    reponse = _requete_carte(client, entetes_carte, etude.hubspot_deal_id, user_id="HS-42")

    assert reponse.status_code == 502
    assert erreur(reponse)["code"] == "external_service_unavailable"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


# --- Service : `resoudre_liaison(..., annuaire=...)` ----------------------------------------


async def test_auth04_resoudre_liaison_accepte_un_annuaire_injecte(
    respx_router: respx.MockRouter, db: Session
) -> None:
    """AUTH-04 : le service accepte un `AnnuaireClient` fourni — mocké au niveau HTTP."""
    respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_MEMBRES).mock(
        side_effect=lambda requete: _page(
            [{"id": MEMBRE_ID, "hubspot_id": "HS-42"}]
            if requete.url.params.get("hubspot_id")
            else []
        )
    )

    async with AnnuaireClient() as annuaire:
        liaison = await resoudre_liaison(db, hubspot_user_id="HS-42", annuaire=annuaire)

    assert liaison.membre_id == MEMBRE_ID
    assert liaison.methode == "rapprochement_email"


async def test_auth04_resoudre_liaison_sans_correspondance_leve_401(
    respx_router: respx.MockRouter, db: Session
) -> None:
    """AUTH-04/AUTH-05 : sans correspondance, le service lève `account_link_required`."""
    respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_MEMBRES).mock(
        return_value=_page([])
    )

    async with AnnuaireClient() as annuaire:
        with pytest.raises(AppError) as capture:
            await resoudre_liaison(db, hubspot_user_id="HS-INCONNU", annuaire=annuaire)

    assert capture.value.code == "account_link_required"
    assert capture.value.http_status == 401


async def test_auth07_officiers_lus_avec_les_entetes_d_application(
    respx_router: respx.MockRouter,
) -> None:
    """AUTH-07 : les dirigeants sont lus avec les deux en-têtes d'application, champs minimaux."""
    route = respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path="/api/ext/v1/directory/officers"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "president": {"id": "m-1", "display_name": "A"},
                "secretary_general": None,
                "treasurer": {"id": "m-3", "display_name": "C"},
                "mandate_year": "2026",
            },
        )
    )

    async with AnnuaireClient() as annuaire:
        officiers = await annuaire.officiers()
        # Cache court : le second appel ne repart pas sur le réseau.
        await annuaire.officiers()

    assert officiers.president == {"id": "m-1", "display_name": "A"}
    assert officiers.secretary_general is None
    assert route.call_count == 1
    entetes = route.calls[0].request.headers
    assert entetes["X-Application-Code"] == "eticdocs"
    assert entetes["X-Application-Secret"]
