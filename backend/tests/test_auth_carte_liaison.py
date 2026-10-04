"""Liaison de compte HubSpot ↔ ETIC Members — AUTH-04, AUTH-05, AUTH-06, NFR-05, NFR-06.

L'annuaire ETIC Members est mocké **au niveau HTTP** (`respx`) et non en remplaçant une
méthode d'`AnnuaireClient` : c'est ce qui fait que ces tests couvrent réellement la couche
d'intégration (en-têtes d'application, `fields=`, filtres) et survivent à un refactoring
interne.
"""

from __future__ import annotations

import base64
import contextlib
import importlib
import json
import logging
import re
from datetime import timedelta
from urllib.parse import quote

import httpx
import pytest
import respx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth import jeton_usage_unique, liage_carte
from app.auth.etic_members import CHEMIN_ME, CHEMIN_REVOKE
from app.auth.liaison import resoudre_liaison
from app.core.constants import PERMISSION_READ
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.integrations.annuaire import AnnuaireClient
from app.models import JetonLiage, LiaisonCompte
from tests import HOTE_ETIC_MEMBERS
from tests.aides import base_contient, chemin_avec_params, erreur, evenements_audit
from tests.conftest import CHEMIN_CARTE_CONTEXTE, CHEMIN_MEMBRES, CHEMIN_OFFICIERS
from tests.conftest import _page_membres as _page

EMAIL_MEMBRE = "clara.dupont@etic-insa.com"
#: E-mail **HubSpot** de l'utilisateur qui lance le liage — distinct de celui du membre ETIC
#: Members, sans quoi le trouver sur la page ne prouverait rien.
EMAIL_HUBSPOT = "c.dupont.hubspot@exemple.fr"
MEMBRE_ID = "membre-etic-42"


@pytest.fixture
def ouvrir_carte(requete_carte):
    """Ouverture de la carte par l'utilisateur HubSpot `user_id`, lié ou non.

    `email` est le `userEmail` que HubSpot ajoute lui-même à la query string, sous la signature.
    """

    def _ouvrir(deal_id: str, *, user_id: str, email: str | None = None):
        return requete_carte(
            CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=deal_id, user_id=user_id, userEmail=email
        )

    return _ouvrir


# --- AUTH-04 : rapprochement automatique à la première requête -----------------------------


def test_auth04_liaison_creee_des_la_premiere_requete(
    ouvrir_carte,
    droits_carte,
    transaction_hubspot,
    annuaire_route,
    make_etude,
    db: Session,
) -> None:
    """AUTH-04 : `hubspot_id` concordant → liaison créée **sans aucune interaction**."""
    transaction_hubspot()
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    route = annuaire_route(par_hubspot_id=[{"id": MEMBRE_ID, "hubspot_id": "HS-42"}])

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etude"]["numero"] == "0421"

    db.expire_all()
    liaison = db.query(LiaisonCompte).one()
    assert liaison.hubspot_user_id == "HS-42"
    assert liaison.membre_id == MEMBRE_ID
    assert liaison.methode == "rapprochement_hubspot_id"
    assert route.call_count == 1


def test_auth04_lookup_hubspot_id_prioritaire_et_sans_scope_contact(
    ouvrir_carte,
    droits_carte,
    transaction_hubspot,
    annuaire_route,
    make_etude,
    db: Session,
) -> None:
    """AUTH-04 : `hubspot_id` est le seul critère — l'e-mail, même concordant ailleurs dans
    l'annuaire, n'est jamais cherché, et le scope contact jamais exercé."""
    transaction_hubspot()
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    route = annuaire_route(
        par_hubspot_id=[{"id": MEMBRE_ID, "hubspot_id": "HS-42"}],
        par_email=[{"id": "membre-qui-ne-doit-pas-etre-choisi", "email": EMAIL_MEMBRE}],
    )

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)

    assert reponse.status_code == 200, reponse.text
    assert route.call_count == 1
    db.expire_all()
    liaison = db.query(LiaisonCompte).one()
    assert liaison.membre_id == MEMBRE_ID
    assert liaison.methode == "rapprochement_hubspot_id"
    entree = evenements_audit(db, action="compte.liage")[0]
    assert entree.details["methode"] == "rapprochement_hubspot_id"
    assert entree.details["critere"] == "hubspot_id"
    assert route.calls[0].request.url.params["fields"] == "id,first_name,last_name,hubspot_id"


def test_auth04_requetes_suivantes_sans_nouvel_appel_annuaire(
    ouvrir_carte,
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
    route = annuaire_route(par_hubspot_id=[{"id": MEMBRE_ID, "hubspot_id": "HS-42"}])

    premiere = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)
    appels_apres_liage = route.call_count

    seconde = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)
    troisieme = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42")

    assert (premiere.status_code, seconde.status_code, troisieme.status_code) == (200, 200, 200)
    assert route.call_count == appels_apres_liage
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 1


def test_auth04_liaison_journalisee_une_seule_fois(
    ouvrir_carte,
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
    annuaire_route(par_hubspot_id=[{"id": MEMBRE_ID, "hubspot_id": "HS-42"}])

    ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)
    ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42")

    entrees = list(evenements_audit(db, action="compte.liage"))
    assert len(entrees) == 1
    entree = entrees[0]
    assert entree.acteur_type == "membre"
    assert entree.acteur_id == MEMBRE_ID
    assert entree.cible_type == "liaison_compte"
    assert entree.details["methode"] == "rapprochement_hubspot_id"
    assert entree.details["critere"] == "hubspot_id"


def test_nfr05_aucun_email_persiste(
    ouvrir_carte,
    droits_carte,
    transaction_hubspot,
    annuaire_route,
    make_etude,
    db: Session,
) -> None:
    """NFR-05 : l'e-mail HubSpot d'une requête liée ne survit ni en base, ni dans l'audit, ni
    en réponse."""
    transaction_hubspot()
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(par_hubspot_id=[{"id": MEMBRE_ID, "hubspot_id": "HS-42"}])

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)

    assert reponse.status_code == 200
    assert EMAIL_MEMBRE not in reponse.text
    assert not base_contient(EMAIL_MEMBRE), "l'e-mail HubSpot est persisté en base"

    entree = evenements_audit(db, action="compte.liage")[0]
    assert EMAIL_MEMBRE not in json.dumps(entree.details, ensure_ascii=False)
    assert not hasattr(db.query(LiaisonCompte).one(), "email")


def test_auth04_email_seul_ne_lie_rien_en_silence(
    ouvrir_carte, annuaire_route, make_etude, db: Session
) -> None:
    """AUTH-04 : l'e-mail n'est **jamais** un critère de liaison silencieuse.

    `userEmail` est signé par HubSpot, mais cela ne prouve pas que l'utilisateur possède la
    boîte : un super-administrateur du portail peut créer un utilisateur à l'adresse d'un
    membre. Même si l'annuaire connaît cette adresse, aucune liaison n'est écrite — l'annuaire
    n'est d'ailleurs pas interrogé par e-mail — et la carte reçoit le lien du liage explicite,
    qui exige la connexion du membre et sa confirmation (AUTH-05).
    """
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    route = annuaire_route(par_email=[{"id": MEMBRE_ID, "email": EMAIL_MEMBRE}])

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)

    assert reponse.status_code == 401, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "account_link_required"
    assert "/api/v1/auth/login?liage=" in corps["details"]["url_liage"]
    assert all("search" not in appel.request.url.params for appel in route.calls)
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    assert list(evenements_audit(db, action="compte.liage")) == []


def test_auth04_correspondance_ambigue_refusee(
    ouvrir_carte, annuaire_route, make_etude, db: Session
) -> None:
    """AUTH-04 : deux membres pour un même `hubspot_id` → aucun liage, plutôt qu'un au hasard."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(
        par_hubspot_id=[
            {"id": "membre-a", "hubspot_id": "HS-42"},
            {"id": "membre-b", "hubspot_id": "HS-42"},
        ]
    )

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)

    assert reponse.status_code == 401
    assert erreur(reponse)["code"] == "account_link_required"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


def test_auth05_sans_correspondance_la_carte_est_invitee_au_liage(
    ouvrir_carte, annuaire_route, make_etude, db: Session
) -> None:
    """AUTH-05 : aucun rapprochement possible → `account_link_required` (401), popup SSO."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route()

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-INCONNU")

    assert reponse.status_code == 401
    corps = erreur(reponse)
    assert corps["code"] == "account_link_required"
    assert corps["details"]["hubspot_user_id"] == "HS-INCONNU"
    # Le refus porte le lien de liage : la carte l'affiche sans second appel.
    assert "/api/v1/auth/login?liage=" in corps["details"]["url_liage"]
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


def test_auth04_membre_deja_lie_n_est_pas_vole(
    ouvrir_carte, annuaire_route, make_liaison, make_etude, db: Session
) -> None:
    """AUTH-04 : un membre ETIC Members n'est lié qu'à un seul utilisateur HubSpot."""
    make_liaison(hubspot_user_id="HS-PREMIER", membre_id=MEMBRE_ID)
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    # Fiche portant (à tort) le `hubspot_id` du second utilisateur : la liaison locale prime.
    annuaire_route(par_hubspot_id=[{"id": MEMBRE_ID, "hubspot_id": "HS-SECOND"}])

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-SECOND", email=EMAIL_MEMBRE)

    assert reponse.status_code == 401
    assert erreur(reponse)["code"] == "account_link_required"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 1


@pytest.mark.parametrize(
    ("droits", "code"),
    [
        ({"permissions": ()}, "forbidden"),
        ({"permissions": (PERMISSION_READ,), "status": "disabled"}, "account_disabled"),
        ({"permissions": (PERMISSION_READ,), "status": "alumni"}, "account_alumni"),
    ],
    ids=["sans-read", "desactive", "alumni"],
)
def test_auth04_rapprochement_persiste_meme_si_la_requete_est_refusee(
    ouvrir_carte,
    droits_carte,
    annuaire_route,
    make_etude,
    db: Session,
    droits: dict,
    code: str,
) -> None:
    """AUTH-04 : le rapprochement est un fait établi par l'annuaire, pas un effet de la
    requête qui l'a déclenché. Un `403` (droits, statut) ne l'annule pas : sans quoi l'annuaire
    serait réinterrogé à **chaque** ouverture de la carte."""
    droits_carte(MEMBRE_ID, **droits)
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    route = annuaire_route(par_hubspot_id=[{"id": MEMBRE_ID, "hubspot_id": "HS-42"}])

    premiere = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)
    appels = route.call_count
    seconde = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)

    assert (premiere.status_code, seconde.status_code) == (403, 403)
    assert erreur(premiere)["code"] == code
    assert route.call_count == appels, "l'annuaire a été réinterrogé : liaison non persistée"
    db.expire_all()
    liaison = db.query(LiaisonCompte).one()
    assert (liaison.hubspot_user_id, liaison.membre_id) == ("HS-42", MEMBRE_ID)
    # Le liage est journalisé avec lui, une seule fois (NFR-04).
    assert len(list(evenements_audit(db, action="compte.liage"))) == 1


# --- AUTH-05 : liage explicite par le SSO, sans cookie sur la requête signée ---------------


@pytest.fixture
def demarrer_liage(ouvrir_carte, annuaire_route):
    """Premier temps du liage : la carte s'ouvre pour un utilisateur HubSpot non lié.

    Requête signée ordinaire : aucun rapprochement n'aboutit (annuaire sans correspondance),
    la garde répond `account_link_required` (401) et porte **dans ce refus** le lien de
    connexion qui liera le compte (`details.url_liage`) — la carte l'affiche sans second
    appel. Rend ce lien.

    `email` est le `userEmail` que HubSpot ajoute lui-même à la query string, sous la
    signature — celui que la page de confirmation affichera.
    """
    annuaire_route()

    def _demarrer(*, user_id: str, email: str | None = None, deal_id: str = "DEAL-0421") -> str:
        reponse = ouvrir_carte(deal_id, user_id=user_id, email=email)
        assert reponse.status_code == 401, reponse.text
        corps = erreur(reponse)
        assert corps["code"] == "account_link_required"
        assert corps["details"]["hubspot_user_id"] == user_id
        return corps["details"]["url_liage"]

    return _demarrer


def _derouler_sso(client, url_liage: str, *, membre_id: str, route_token) -> httpx.Response:
    """Deuxième et troisième temps : l'onglet ouvre le lien, le SSO revient au callback.

    Reproduit ce que fait un navigateur : le cookie de session voyage entre `/auth/login` et
    `/auth/callback`, et **jamais** sur les requêtes signées de la carte, qui partent des
    serveurs de HubSpot. Rend la réponse du callback — la page de confirmation.
    """
    route_token.mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "jeton-utilisateur",
                "token_type": "Bearer",
                "expires_in": 3600,
                "refresh_token": "refresh-utilisateur",
                "refresh_expires_in": 2_592_000,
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


def _jeton_confirmation(page: httpx.Response) -> str:
    """Jeton anti-CSRF du formulaire « Lier », lu dans la page comme le ferait un navigateur."""
    trouve = re.search(r'name="jeton_confirmation" value="([^"]+)"', page.text)
    assert trouve, f"page sans formulaire de confirmation : {page.text}"
    return trouve.group(1)


def _confirmer(client, page: httpx.Response) -> httpx.Response:
    """Quatrième temps : l'utilisateur clique « Lier » sur la page de confirmation."""
    return client.post(
        "/api/v1/auth/liage/confirmer", data={"jeton_confirmation": _jeton_confirmation(page)}
    )


def _lignes_jetons_liage(db: Session) -> list[tuple]:
    """`(hubspot_user_id, email_hubspot, consomme_at)` de chaque ligne `jetons_liage`.

    En SQL brut, sans passer par le modèle : c'est l'état **en base** qui compte ici, pas celui
    qu'une session aurait gardé en mémoire.
    """
    db.expire_all()
    return [
        tuple(ligne)
        for ligne in db.execute(
            text("SELECT hubspot_user_id, email_hubspot, consomme_at FROM jetons_liage")
        )
    ]


def _cookies_decodes(client) -> str:
    """Contenu lisible de tous les cookies du navigateur simulé.

    Le cookie de session Starlette est **signé, pas chiffré** : `base64(json).horodatage.sig`.
    On le décode comme le ferait n'importe qui qui le lit — c'est ce contenu qui ne doit rien
    porter de personnel.
    """
    morceaux = []
    for valeur in client.cookies.values():
        morceaux.append(valeur)
        charge = valeur.split(".")[0]
        with contextlib.suppress(ValueError, UnicodeDecodeError):
            morceaux.append(base64.urlsafe_b64decode(charge + "=" * (-len(charge) % 4)).decode())
    return "\n".join(morceaux)


def _lier(client, url_liage: str, *, membre_id: str, route_token) -> httpx.Response:
    """Flux complet : lien ouvert, SSO, confirmation « Lier »."""
    page = _derouler_sso(client, url_liage, membre_id=membre_id, route_token=route_token)
    assert page.status_code == 200, page.text
    return _confirmer(client, page)


@pytest.fixture
def route_me(respx_router: respx.MockRouter) -> respx.Route:
    """`PATCH /api/ext/v1/me` d'ETIC Members — inscription de `hubspot_id` (§3.10)."""
    return respx_router.route(method="PATCH", host=HOTE_ETIC_MEMBERS, path=CHEMIN_ME)


def test_auth05_liage_complet_sans_cookie_sur_la_requete_signee(
    client,
    ouvrir_carte,
    demarrer_liage,
    droits_carte,
    transaction_hubspot,
    route_token,
    make_etude,
    db: Session,
) -> None:
    """AUTH-05 : le flux complet aboutit **sans** cookie sur la requête de la carte.

    C'est le cas qui condamnait l'implémentation précédente : `hubspot.fetch()` est relayé par
    les serveurs de HubSpot, sans cookie. Ici, l'identité HubSpot voyage dans le jeton de liage
    et se rejoint au callback, où le membre vient d'être authentifié, puis l'utilisateur
    confirme. Le lien est celui que porte le refus `account_link_required` de la carte : il
    suffit à dérouler le liage, après quoi la même requête aboutit.
    """
    droits_carte(MEMBRE_ID, permissions=(PERMISSION_READ,))
    transaction_hubspot()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    url_liage = demarrer_liage(user_id="HS-SSO", deal_id=etude.hubspot_deal_id)
    assert "/api/v1/auth/login?liage=" in url_liage
    # Le jeton ne porte rien de lisible : l'identité HubSpot y est scellée, pas exposée.
    assert "HS-SSO" not in url_liage

    retour = _lier(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)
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
    suivante = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-SSO")
    assert suivante.status_code == 200, suivante.text


def test_auth05_retour_du_sso_n_ecrit_rien_sans_confirmation(
    client, demarrer_liage, route_token, route_me, db: Session
) -> None:
    """AUTH-05 : au retour du SSO, l'onglet affiche **ce qui va être lié** — l'utilisateur
    HubSpot et le compte ETIC Members connecté — et n'écrit rien : ni liaison, ni audit, ni
    `PATCH /me`. C'est ce qui empêche un lien de liage transmis par un tiers de lier, en un
    clic, son compte HubSpot au compte de celui qui l'ouvre."""
    route_me.mock(return_value=httpx.Response(200, json={}))
    url_liage = demarrer_liage(user_id="83871199")

    page = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert page.status_code == 200, page.text
    assert "83871199" in page.text
    assert "Clara" in page.text
    assert EMAIL_MEMBRE in page.text
    assert 'action="/api/v1/auth/liage/confirmer"' in page.text
    assert 'formaction="/api/v1/auth/liage/annuler"' in page.text
    # La page se protège du détournement de clic, et n'autorise que sa propre feuille de style.
    csp = page.headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in csp
    assert "form-action 'self'" in csp
    assert "unsafe-inline" not in csp
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    assert list(evenements_audit(db, action="compte.liage")) == []
    assert route_me.call_count == 0


def test_auth05_confirmation_sans_jeton_valide_ne_lie_rien(
    client, demarrer_liage, route_token, route_me, db: Session
) -> None:
    """AUTH-05 : « Lier » sans le jeton de la page (formulaire forgé ailleurs) ne lie rien, et
    abandonne le liage — il ne se retente pas avec un autre jeton."""
    route_me.mock(return_value=httpx.Response(200, json={}))
    url_liage = demarrer_liage(user_id="83871199")
    page = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    forge = client.post("/api/v1/auth/liage/confirmer", data={"jeton_confirmation": "forge"})
    apres = _confirmer(client, page)

    assert forge.status_code == 400
    assert "Liage refusé" in forge.text
    assert apres.status_code == 400
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    assert route_me.call_count == 0
    # Le liage abandonné emporte sa ligne, sans attendre son échéance.
    assert _lignes_jetons_liage(db) == []


def test_auth05_annuler_ne_lie_rien(
    client, demarrer_liage, route_token, route_me, db: Session
) -> None:
    """AUTH-05 : « Annuler » oublie le liage ; un « Lier » ultérieur n'a plus rien à lier."""
    url_liage = demarrer_liage(user_id="83871199")
    page = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    annulation = client.post(
        "/api/v1/auth/liage/annuler", data={"jeton_confirmation": _jeton_confirmation(page)}
    )
    tardive = _confirmer(client, page)

    assert annulation.status_code == 200
    assert "Liage annulé" in annulation.text
    assert tardive.status_code == 400
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    assert route_me.call_count == 0


def test_auth05_jeton_de_liage_a_usage_unique(
    client, demarrer_liage, route_token, db: Session
) -> None:
    """AUTH-05 : le jeton de liage est consommé **côté serveur** à sa première présentation.

    Rouvrir le même lien — dans ce navigateur ou dans un autre, avant son échéance — est
    refusé : un lien qui a fuité (historique, journal, message transféré) ne sert plus.
    """
    url_liage = demarrer_liage(user_id="HS-SSO")
    chemin = url_liage.replace("https://docs.test", "")

    premier = client.get(chemin, follow_redirects=False)
    client.cookies.clear()
    rejeu = client.get(chemin, follow_redirects=False)

    assert premier.status_code == 302
    assert rejeu.status_code == 400
    assert erreur(rejeu)["details"]["raison"] == "jeton_liage_deja_utilise"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


def test_auth05_confirmation_a_usage_unique(
    client, demarrer_liage, route_token, db: Session
) -> None:
    """AUTH-05 : rejouer le « Lier », ou le retour du SSO, ne relie rien une seconde fois."""
    url_liage = demarrer_liage(user_id="HS-SSO")
    page = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    premier = _confirmer(client, page)
    rejeu = _confirmer(client, page)
    second = client.get(
        "/api/v1/auth/callback",
        params={"code": "code-sso", "state": "state-perime"},
        follow_redirects=False,
    )

    assert premier.status_code == 200
    assert "Compte lié" in premier.text
    assert rejeu.status_code == 400
    # Le liage ayant été consommé, ce retour est une connexion admin ordinaire : son `state`
    # invalide la renvoie vers l'écran d'échec du front, sans rien lier.
    assert second.status_code == 302
    assert "error=unauthenticated" in second.headers["location"]
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 1
    assert len(list(evenements_audit(db, action="compte.liage"))) == 1


def test_auth05_jeton_de_liage_valable_cinq_minutes(
    client, demarrer_liage, monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    """AUTH-05 : au-delà de cinq minutes, le lien de liage est refusé à l'ouverture."""
    url_liage = demarrer_liage(user_id="HS-SSO")
    plus_tard = jeton_usage_unique.instant() + timedelta(seconds=5 * 60 + 1)
    monkeypatch.setattr(jeton_usage_unique, "instant", lambda: plus_tard)

    reponse = client.get(url_liage.replace("https://docs.test", ""), follow_redirects=False)

    assert reponse.status_code == 400
    assert erreur(reponse)["details"]["raison"] == "jeton_liage_expire"
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    # Présenter un lien échu est une écriture sur la table : sa ligne est purgée au passage.
    assert _lignes_jetons_liage(db) == []


def test_auth05_liage_abandonne_ne_survit_pas_a_une_connexion_ordinaire(
    client, demarrer_liage, route_token, db: Session
) -> None:
    """AUTH-05 : un liage ouvert puis abandonné (onglet fermé avant le SSO) ne ressurgit pas
    au bout d'une connexion à l'admin lancée ensuite dans le même navigateur."""
    url_liage = demarrer_liage(user_id="HS-SSO")
    assert client.get(url_liage.replace("https://docs.test", ""), follow_redirects=False)

    depart = client.get("/api/v1/auth/login", follow_redirects=False)
    state = httpx.URL(depart.headers["location"]).params["state"]
    route_token.mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "jeton-utilisateur",
                "token_type": "Bearer",
                "expires_in": 3600,
                "refresh_token": "refresh-utilisateur",
                "refresh_expires_in": 2_592_000,
                "member": {"id": MEMBRE_ID, "email": EMAIL_MEMBRE, "display_name": "Clara"},
            },
        )
    )
    retour = client.get(
        "/api/v1/auth/callback", params={"code": "code-sso", "state": state}, follow_redirects=False
    )

    assert retour.status_code == 302, retour.text
    assert "/auth/callback?error" not in retour.headers["location"]
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0


def test_auth05_echec_du_sso_consomme_le_liage(
    client, demarrer_liage, route_token, db: Session
) -> None:
    """AUTH-05 : un `state` refusé consomme le liage avec lui — le retour suivant, même
    valide, est une connexion ordinaire."""
    url_liage = demarrer_liage(user_id="HS-SSO")
    client.get(url_liage.replace("https://docs.test", ""), follow_redirects=False)

    echec = client.get(
        "/api/v1/auth/callback",
        params={"code": "code-sso", "state": "state-falsifie"},
        follow_redirects=False,
    )
    rejeu = client.get(
        "/api/v1/auth/callback",
        params={"code": "code-sso", "state": "state-falsifie"},
        follow_redirects=False,
    )

    assert echec.status_code == 200
    assert "Liage refusé" in echec.text
    # Plus de liage en session : l'échec suivant est celui d'une connexion ordinaire.
    assert rejeu.status_code == 302
    assert "error=unauthenticated" in rejeu.headers["location"]
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    assert _lignes_jetons_liage(db) == []


def test_auth05_liage_refuse_sur_conflit_sans_rien_ecrire(
    client, demarrer_liage, route_token, make_liaison, db: Session
) -> None:
    """AUTH-05 : un membre déjà lié à un autre utilisateur HubSpot n'est pas réassocié."""
    make_liaison(hubspot_user_id="HS-PREMIER", membre_id=MEMBRE_ID)
    url_liage = demarrer_liage(user_id="HS-SECOND")

    retour = _lier(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert retour.status_code == 409
    assert "Liage refusé" in retour.text
    db.expire_all()
    assert db.query(LiaisonCompte).count() == 1
    assert db.query(LiaisonCompte).one().hubspot_user_id == "HS-PREMIER"


def test_auth05_liage_inscrit_hubspot_id_chez_etic_members(
    client, demarrer_liage, route_token, route_me, db: Session
) -> None:
    """§3.10 : après confirmation, `PATCH /me` au nom du membre, avec **son** jeton."""
    route_me.mock(return_value=httpx.Response(200, json={}))
    url_liage = demarrer_liage(user_id="83871199")

    retour = _lier(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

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
    client, demarrer_liage, route_token, route_me, db: Session, caplog, statut, corps
) -> None:
    route_me.mock(return_value=httpx.Response(statut, json=corps))
    url_liage = demarrer_liage(user_id="83871199")

    with caplog.at_level(logging.WARNING, logger="app.services.liaisons_compte"):
        retour = _lier(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert "Compte lié" in retour.text
    db.expire_all()
    assert db.query(LiaisonCompte).one().hubspot_user_id == "83871199"
    assert any("liage HubSpot refusé" in r.getMessage() for r in caplog.records)


def test_auth05_liage_refuse_localement_n_inscrit_rien_amont(
    client, demarrer_liage, route_token, route_me, make_liaison
) -> None:
    """Un conflit local n'est pas propagé à l'annuaire d'ETIC Members."""
    make_liaison(hubspot_user_id="11111111", membre_id=MEMBRE_ID)
    url_liage = demarrer_liage(user_id="22222222")

    retour = _lier(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert "Liage refusé" in retour.text
    assert route_me.call_count == 0


def test_auth05_liage_exige_la_signature(client, entetes_manage, db: Session) -> None:
    """AUTH-05/AUTH-03 : l'identité HubSpot n'est jamais lue d'une requête non signée.

    Même munie d'une session d'administration, une requête non signée n'obtient pas de jeton
    de liage : l'identité HubSpot ne se déclare pas, elle se prouve. Le refus est celui de la
    signature (`unauthenticated`), jamais `account_link_required` et son lien.
    """
    reponse = client.get(
        chemin_avec_params(CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-0421", userId="HS-USURPE"),
        headers=entetes_manage,
    )

    assert reponse.status_code == 401
    corps = erreur(reponse)
    assert corps["code"] == "unauthenticated"
    assert corps["details"]["raison"] == "signature_absente"
    assert "url_liage" not in corps["details"]
    assert _lignes_jetons_liage(db) == []


@pytest.mark.parametrize(
    ("jeton", "raison"),
    [
        ("jeton-forge", "jeton_liage_illisible"),
        ("A" * 43, "jeton_liage_invalide"),
        ("", None),
    ],
)
def test_auth05_jeton_de_liage_forge_refuse(client, jeton: str, raison: str | None) -> None:
    """AUTH-05 : un jeton fabriqué dans la barre d'adresse ne dépose aucune identité.

    De forme inattendue, il est refusé sans consulter la base ; bien formé mais inconnu, il ne
    désigne aucune ligne. Un jeton vide n'est pas un jeton : c'est une connexion admin
    ordinaire, qui redirige.
    """
    reponse = client.get(
        "/api/v1/auth/login", params={"liage": jeton} if jeton else {}, follow_redirects=False
    )

    if jeton:
        assert reponse.status_code == 400
        assert erreur(reponse)["details"]["raison"] == raison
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
                "refresh_token": "refresh-utilisateur",
                "refresh_expires_in": 2_592_000,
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


# --- AUTH-05 : jetons de liage en base (usage unique, e-mail HubSpot) -----------------------


def test_auth05_page_de_confirmation_affiche_l_email_hubspot(
    client, demarrer_liage, route_token, db: Session
) -> None:
    """AUTH-05 : l'utilisateur HubSpot à lier est désigné par son **e-mail**, qu'on reconnaît
    — l'identifiant numérique en complément. L'e-mail reste côté serveur : ni dans le lien, ni
    dans le cookie, à aucun moment du parcours."""
    url_liage = demarrer_liage(user_id="83871199", email=EMAIL_HUBSPOT)

    page = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert page.status_code == 200, page.text
    assert EMAIL_HUBSPOT in page.text
    assert "83871199" in page.text
    for forme in (EMAIL_HUBSPOT, quote(EMAIL_HUBSPOT, safe="")):
        assert forme not in url_liage
    # Le jeton est un aléa brut : il ne porte rien de l'identité qu'il désigne.
    jeton = httpx.URL(url_liage).params["liage"]
    assert len(jeton) == 43
    assert "83871199" not in jeton
    lisible = _cookies_decodes(client)
    assert EMAIL_HUBSPOT not in lisible
    assert "83871199" not in lisible
    assert all(EMAIL_HUBSPOT not in entete for entete in page.headers.get_list("set-cookie"))


def test_auth05_sans_email_hubspot_la_page_affiche_l_identifiant_seul(
    client, demarrer_liage, route_token
) -> None:
    """AUTH-05 : HubSpot n'a pas transmis d'e-mail — la page désigne l'utilisateur par son
    identifiant, sans case vide ni valeur inventée."""
    url_liage = demarrer_liage(user_id="83871199")

    page = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)

    assert page.status_code == 200, page.text
    assert "<dd>n° 83871199</dd>" in page.text


@pytest.mark.parametrize("issue", ["confirmation", "annulation"])
def test_auth05_email_hubspot_efface_a_la_consommation_definitive(
    client, demarrer_liage, route_token, route_me, db: Session, issue: str
) -> None:
    """NFR-05 : l'e-mail HubSpot n'est gardé que le temps du liage — la ligne qui le porte
    disparaît dès le « Lier » ou l'« Annuler », sans attendre son échéance."""
    route_me.mock(return_value=httpx.Response(200, json={}))
    url_liage = demarrer_liage(user_id="83871199", email=EMAIL_HUBSPOT)
    page = _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)
    assert base_contient(EMAIL_HUBSPOT), "l'e-mail doit être gardé jusqu'à la confirmation"

    if issue == "confirmation":
        fin = _confirmer(client, page)
        assert "Compte lié" in fin.text
    else:
        fin = client.post("/api/v1/auth/liage/annuler")
        assert "Liage annulé" in fin.text

    assert not base_contient(EMAIL_HUBSPOT)
    assert _lignes_jetons_liage(db) == []


def test_auth05_email_hubspot_efface_a_l_echeance(
    client, demarrer_liage, route_token, monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    """NFR-05 : un liage laissé en plan (onglet fermé sur la page de confirmation) ne garde
    pas l'e-mail au-delà de son échéance — la première écriture suivante sur la table le
    purge, sans tâche planifiée."""
    url_liage = demarrer_liage(user_id="83871199", email=EMAIL_HUBSPOT)
    _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)
    assert base_contient(EMAIL_HUBSPOT)

    plus_tard = jeton_usage_unique.instant() + timedelta(seconds=10 * 60 + 1)
    monkeypatch.setattr(jeton_usage_unique, "instant", lambda: plus_tard)
    demarrer_liage(user_id="11111111")

    assert not base_contient(EMAIL_HUBSPOT)
    assert [ligne[0] for ligne in _lignes_jetons_liage(db)] == ["11111111"]


def test_auth05_deconnexion_efface_le_liage_en_attente(
    client, demarrer_liage, route_token, respx_router: respx.MockRouter, db: Session
) -> None:
    """NFR-05 : se déconnecter depuis la page de confirmation abandonne le liage — sa ligne,
    e-mail HubSpot compris, part avec la session."""
    respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_REVOKE).mock(
        return_value=httpx.Response(200)
    )
    url_liage = demarrer_liage(user_id="83871199", email=EMAIL_HUBSPOT)
    _derouler_sso(client, url_liage, membre_id=MEMBRE_ID, route_token=route_token)
    assert base_contient(EMAIL_HUBSPOT)

    assert client.post("/api/v1/auth/logout").status_code == 200

    assert _lignes_jetons_liage(db) == []


def test_auth05_jeton_de_liage_a_usage_unique_apres_redemarrage(
    client, demarrer_liage, db: Session
) -> None:
    """AUTH-05 : l'usage unique tient à la base, pas à la mémoire d'un processus.

    Recharger le module reproduit ce que voit un autre worker, ou l'API après un
    redémarrage : aucun état en mémoire. Le lien déjà ouvert reste refusé.
    """
    url_liage = demarrer_liage(user_id="HS-SSO")
    chemin = url_liage.replace("https://docs.test", "")
    assert client.get(chemin, follow_redirects=False).status_code == 302

    importlib.reload(liage_carte)
    client.cookies.clear()
    rejeu = client.get(chemin, follow_redirects=False)

    assert rejeu.status_code == 400
    assert erreur(rejeu)["details"]["raison"] == "jeton_liage_deja_utilise"


def test_auth05_reclamation_unique_entre_deux_sessions_de_base(db: Session) -> None:
    """AUTH-05 : deux transactions qui réclament le même jeton — deux workers — n'en voient
    aboutir qu'une. La seconde avait pourtant lu la ligne encore libre : c'est l'`UPDATE`
    conditionnel qui tranche, pas une vérification préalable en Python."""
    jeton = liage_carte.emettre_jeton("83871199", EMAIL_HUBSPOT)

    with SessionLocal() as premiere, SessionLocal() as seconde:
        vue_par_la_seconde = seconde.scalar(select(JetonLiage))
        assert vue_par_la_seconde is not None
        assert vue_par_la_seconde.consomme_at is None

        gagnant = liage_carte.JETONS.reclamer(premiere, jeton, JetonLiage.id)
        premiere.commit()
        perdant = liage_carte.JETONS.reclamer(seconde, jeton, JetonLiage.id)
        seconde.commit()

    assert gagnant is not None
    assert perdant is None
    assert len(_lignes_jetons_liage(db)) == 1


# --- NFR-06 : annuaire indisponible ---------------------------------------------------------


def test_nfr06_annuaire_indisponible_etat_degrade_sans_ecriture(
    ouvrir_carte, annuaire_route, make_etude, db: Session
) -> None:
    """NFR-06 : « service indisponible » ≠ « compte inconnu » — 502 explicite, aucune écriture."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(statut=503)

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42", email=EMAIL_MEMBRE)

    assert reponse.status_code == 502, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "external_service_unavailable"
    assert corps["details"]["service"] == "annuaire"

    db.expire_all()
    assert db.query(LiaisonCompte).count() == 0
    assert list(evenements_audit(db)) == []


def test_nfr06_annuaire_mal_configure_ne_se_confond_pas_avec_un_inconnu(
    ouvrir_carte, annuaire_route, make_etude, db: Session
) -> None:
    """NFR-06 : un scope annuaire manquant (403) remonte en 502, pas en `account_link_required`."""
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    annuaire_route(statut=403)

    reponse = ouvrir_carte(etude.hubspot_deal_id, user_id="HS-42")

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

    annuaire = AnnuaireClient()
    liaison = await resoudre_liaison(db, hubspot_user_id="HS-42", annuaire=annuaire)

    assert liaison.membre_id == MEMBRE_ID
    # La méthode dit le critère qui a établi la liaison : ici `hubspot_id`, pas l'e-mail.
    assert liaison.methode == "rapprochement_hubspot_id"


async def test_auth04_resoudre_liaison_sans_correspondance_leve_401(
    respx_router: respx.MockRouter, db: Session
) -> None:
    """AUTH-04/AUTH-05 : sans correspondance, le service lève `account_link_required`."""
    respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_MEMBRES).mock(
        return_value=_page([])
    )

    annuaire = AnnuaireClient()
    with pytest.raises(AppError) as capture:
        await resoudre_liaison(db, hubspot_user_id="HS-INCONNU", annuaire=annuaire)

    assert capture.value.code == "account_link_required"
    assert capture.value.http_status == 401


async def test_auth07_officiers_lus_avec_les_entetes_d_application(
    respx_router: respx.MockRouter,
) -> None:
    """AUTH-07 : les dirigeants sont lus avec les deux en-têtes d'application, champs minimaux."""
    route = respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_OFFICIERS).mock(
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

    annuaire = AnnuaireClient()
    officiers = await annuaire.officiers()
    # Cache court : le second appel ne repart pas sur le réseau.
    await annuaire.officiers()

    assert officiers.president == {"id": "m-1", "display_name": "A"}
    assert officiers.secretary_general is None
    assert route.call_count == 1
    entetes = route.calls[0].request.headers
    assert entetes["X-Application-Code"] == "eticdocs"
    assert entetes["X-Application-Secret"]
