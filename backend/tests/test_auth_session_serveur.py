"""Session serveur de l'admin, telle qu'ETIC Docs règle `etic_auth` — AUTH-01, NFR-02.

Le protocole (PKCE, `state`, introspection, cache, coalescence, verrou de rafraîchissement,
traduction des erreurs d'ETIC Members) est celui de la bibliothèque, qui a ses propres tests.
Ici, ce qu'ETIC Docs en fait : sessions dans `sessions_admin`, cookie propre à l'application,
secrets tirés des `Settings`, retour vers la page de connexion de l'admin, fermeture réelle.
"""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import update

from app.auth.sso import NOM_COOKIE_HTTP, construire_auth
from app.core.config import Settings, check_startup_configuration, get_settings
from app.core.db import SessionLocal
from app.models import SessionAdmin
from tests.aides import erreur
from tests.conftest import JETON_ACCES, JETON_RAFRAICHISSEMENT, SSOSimule, reponse_jeton


def _contenu_cookie(client) -> str:
    valeur = client.cookies.get(NOM_COOKIE_HTTP)
    assert valeur, f"cookie {NOM_COOKIE_HTTP} absent : {dict(client.cookies)}"
    charge = valeur.split(".")[0]
    return base64.b64decode(charge + "=" * (-len(charge) % 4)).decode("utf-8")


def _echoir_jeton_acces() -> None:
    with SessionLocal.begin() as db:
        db.execute(
            update(SessionAdmin).values(acces_expire_at=datetime.now(UTC) - timedelta(minutes=1))
        )


def _sessions() -> int:
    with SessionLocal() as db:
        return db.query(SessionAdmin).count()


# --- Réglages tirés des `Settings` --------------------------------------------------------


def test_reglages_tires_des_settings_sans_variable_nouvelle() -> None:
    """Aucune variable propre à la bibliothèque : `redirect_uri` sur `ADMIN_BASE_URL`, le cookie
    signé par `SESSION_SECRET`, les jetons chiffrés par `ENCRYPTION_KEY` — deux secrets
    distincts, pour que l'un tourne sans rendre l'autre inutilisable (NFR-02)."""
    settings = get_settings()

    config = construire_auth(settings).config

    assert config.redirect_uri == "https://docs.test/api/v1/auth/callback"
    assert config.secret_session == settings.SESSION_SECRET
    assert config.cle_chiffrement == bytes.fromhex(settings.ENCRYPTION_KEY)
    assert config.code_application == settings.ETIC_APP_CODE
    assert config.url_members == settings.ETIC_MEMBERS_API
    # Implications des droits d'ETIC Docs : `manage ⇒ write ⇒ read`.
    assert config.implications["eticdocs.manage"] >= {"eticdocs.write", "eticdocs.read"}


def test_cookie_propre_a_eticdocs_sans_https_et_prefixe_en_https() -> None:
    """m4 : sans HTTPS, le nom par défaut de la bibliothèque serait partagé par toutes les
    applications ETIC lancées sur `127.0.0.1`. En HTTPS, `__Host-` : un autre sous-domaine
    d'etic-insa.com ne peut ni le poser ni l'écraser."""
    assert construire_auth(get_settings()).config.nom_cookie == NOM_COOKIE_HTTP

    production = Settings(APP_ENV="staging", **_secrets())
    config = construire_auth(production).config
    assert config.cookie_https
    assert config.nom_cookie.startswith("__Host-")


def _secrets() -> dict[str, str]:
    settings = get_settings()
    return {
        "SESSION_SECRET": settings.SESSION_SECRET,
        "ENCRYPTION_KEY": settings.ENCRYPTION_KEY,
        "ETIC_APP_SECRET": settings.ETIC_APP_SECRET,
    }


# --- Stockage -----------------------------------------------------------------------------


def test_aucun_jeton_dans_le_cookie_ni_en_clair_en_base(client, sso: SSOSimule) -> None:
    """Le cookie est signé, pas chiffré : il ne porte aucun jeton ETIC Members ; la table
    `sessions_admin` ne garde que des chiffrés et l'empreinte de la clé du cookie."""
    sso.connecter(client)

    contenu = _contenu_cookie(client)
    assert JETON_ACCES not in contenu
    assert JETON_RAFRAICHISSEMENT not in contenu
    assert set(json.loads(contenu)) == {"session_id"}

    with SessionLocal() as db:
        ligne = db.query(SessionAdmin).one()
    assert JETON_ACCES not in ligne.jeton_acces_chiffre
    assert JETON_RAFRAICHISSEMENT not in ligne.jeton_rafraichissement_chiffre
    assert ligne.cle_hash not in contenu  # seule l'empreinte est en base
    assert ligne.created_at is not None


def test_session_ouverte_resout_le_principal(client, sso: SSOSimule) -> None:
    sso.connecter(client, "M-1", permissions=("eticdocs.manage",))

    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["membre_id"] == "M-1"
    assert corps["permissions"] == ["eticdocs.manage", "eticdocs.read", "eticdocs.write"]
    assert corps["preferences"] == {"theme": "system"}
    # Le jeton du membre sert à lire ses préférences, et ne revient jamais au navigateur.
    assert sso.profil.calls[-1].request.headers["Authorization"] == f"Bearer {JETON_ACCES}"
    assert JETON_ACCES not in reponse.text


# --- Retour du SSO ------------------------------------------------------------------------


def test_echec_du_sso_renvoie_a_la_page_de_connexion_de_l_admin(client, sso: SSOSimule) -> None:
    """Un `state` absent ou faux n'est pas échangé, et le navigateur revient sur `/login` de
    l'admin avec le seul code machine, que la page rédige."""
    retour = client.get(
        "/api/v1/auth/callback", params={"code": "c", "state": "faux"}, follow_redirects=False
    )

    assert retour.status_code == 302
    assert retour.headers["location"] == "https://docs.test/login?erreur=unauthenticated"
    assert sso.token.call_count == 0


def test_alumni_refuse_des_le_retour_du_sso(client, sso: SSOSimule) -> None:
    """m5 : un ancien membre n'obtient pas de session, ni de jeton de rafraîchissement vivant."""
    sso.membre("M-1", statut="alumni")
    retour = sso.retour(client, client.get("/api/v1/auth/login", follow_redirects=False))

    assert retour.headers["location"] == "https://docs.test/login?erreur=account_alumni"
    assert _sessions() == 0
    assert sso.revoke.call_count == 1


# --- Déconnexion --------------------------------------------------------------------------


def test_logout_revoque_et_le_cookie_copie_ne_rouvre_rien(client, sso: SSOSimule) -> None:
    sso.connecter(client)
    copie = client.cookies.get(NOM_COOKIE_HTTP)

    assert client.post("/api/v1/auth/logout").status_code == 200

    assert json.loads(sso.revoke.calls[-1].request.content) == {"token": JETON_RAFRAICHISSEMENT}
    assert _sessions() == 0
    client.cookies.set(NOM_COOKIE_HTTP, copie)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_logout_aboutit_meme_si_etic_members_est_indisponible(client, sso: SSOSimule) -> None:
    sso.connecter(client)
    sso.revoke.mock(return_value=httpx.Response(503))

    assert client.post("/api/v1/auth/logout").status_code == 200
    assert _sessions() == 0


# --- Rafraîchissement ---------------------------------------------------------------------


def test_jeton_proche_de_l_echeance_rafraichi_dans_sessions_admin(client, sso: SSOSimule) -> None:
    """Le rafraîchissement remplace les deux jetons dans la même ligne, sans repousser sa fin."""
    sso.connecter(client)
    with SessionLocal() as db:
        fin = db.query(SessionAdmin).one().expire_at
    _echoir_jeton_acces()
    sso.token.mock(
        return_value=httpx.Response(
            200, json=reponse_jeton("M-1", acces="a-2", rafraichissement="r-2")
        )
    )

    assert client.get("/api/v1/auth/me").status_code == 200

    assert json.loads(sso.token.calls[-1].request.content) == {
        "grant_type": "refresh_token",
        "refresh_token": JETON_RAFRAICHISSEMENT,
    }
    with SessionLocal() as db:
        ligne = db.query(SessionAdmin).one()
    assert ligne.expire_at == fin
    _echoir_jeton_acces()
    sso.token.mock(
        return_value=httpx.Response(
            200, json=reponse_jeton("M-1", acces="a-3", rafraichissement="r-3")
        )
    )
    assert client.get("/api/v1/auth/me").status_code == 200
    assert json.loads(sso.token.calls[-1].request.content)["refresh_token"] == "r-2"


def test_rafraichissement_refuse_ferme_la_session(client, sso: SSOSimule) -> None:
    sso.connecter(client)
    _echoir_jeton_acces()
    sso.token.mock(return_value=httpx.Response(400, json={"error": {"code": "invalid_grant"}}))

    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["action"] == "relancer_authorize"
    assert _sessions() == 0


# --- Configuration ------------------------------------------------------------------------


def test_etic_members_en_clair_refuse_hors_dev() -> None:
    reglages = Settings(APP_ENV="staging", ETIC_MEMBERS_API="http://members.test")
    with pytest.raises(RuntimeError, match="ETIC_MEMBERS_API"):
        check_startup_configuration(reglages)
