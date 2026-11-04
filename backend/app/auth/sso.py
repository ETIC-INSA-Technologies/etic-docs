"""Connexion de l'admin à ETIC Members par `etic_auth` (AUTH-01, AUTH-02).

ETIC Docs ne réimplémente pas le SSO : la bibliothèque partagée des applications ETIC
(`etic-insa-auth`, module `etic_auth`) porte le flux PKCE, la session serveur chiffrée,
l'introspection à chaque requête, le rafraîchissement sous verrou, le contrôle d'origine des
écritures par cookie et les routes `/api/v1/auth/login`, `/callback`, `/me`, `/preferences` et
`/logout`. Ce module ne fait que la régler depuis les `Settings` d'ETIC Docs — aucune variable
d'environnement propre à la bibliothèque — et la rendre aux gardes (`auth/deps.py`).

`construire_auth` suppose la configuration déjà vérifiée par `check_startup_configuration` :
`ConfigSSO` refuse lui aussi un secret absent, mais avec un message qui ne dit pas quoi
corriger ni comment.
"""

from __future__ import annotations

from typing import Final

from etic_auth import AuthEtic, ConfigSSO
from etic_auth.sqlalchemy import StockageSQLAlchemy
from starlette.requests import Request

from app.core.config import Settings, lire_cle_chiffrement
from app.core.constants import IMPLICATIONS_PERMISSIONS
from app.core.db import SessionLocal
from app.core.logging import get_correlation_id
from app.models.session_admin import SessionAdmin

NOM_APPLICATION: Final = "ETIC Docs"

#: Nom du cookie sans HTTPS (poste de développement, démo). Celui de la bibliothèque,
#: `etic_session`, serait partagé par toutes les applications ETIC lancées sur `127.0.0.1` :
#: chacune écraserait la session de l'autre. En HTTPS, le nom par défaut, `__Host-etic_session`,
#: est propre à l'origine.
NOM_COOKIE_HTTP: Final = "eticdocs_session"

#: Chemins qui ne s'authentifient jamais par le cookie : la carte (signature HubSpot) et la page
#: de dépôt du phasage (jeton du lien). Exemptés du contrôle d'origine des écritures.
CHEMINS_SANS_COOKIE: Final = ("/api/v1/carte", "/api/v1/phasage/depot")


def construire_auth(settings: Settings) -> AuthEtic:
    """L'authentification de l'admin, réglée par `settings`, sessions en `sessions_admin`."""
    https = settings.cookie_https_uniquement
    config = ConfigSSO(
        nom_application=NOM_APPLICATION,
        url_members=settings.ETIC_MEMBERS_API,
        url_authorize=settings.ETIC_MEMBERS_AUTHORIZE_URL,
        code_application=settings.ETIC_APP_CODE,
        secret_application=settings.ETIC_APP_SECRET,
        # Le front et l'API sont servis sous la même origine : base du `redirect_uri`
        # (`{ADMIN_BASE_URL}/api/v1/auth/callback`, enregistré dans ETIC Members) et des
        # redirections après connexion.
        url_application=settings.ADMIN_BASE_URL,
        secret_session=settings.SESSION_SECRET,
        cle_chiffrement=lire_cle_chiffrement(settings.ENCRYPTION_KEY),
        nom_cookie="" if https else NOM_COOKIE_HTTP,
        cookie_https=https,
        implications=IMPLICATIONS_PERMISSIONS,
        chemins_sans_cookie=CHEMINS_SANS_COOKIE,
        origines_admises=tuple(settings.origines_cors),
        timeout_secondes=settings.EXTERNAL_TIMEOUT_SECONDS,
        nouvelles_tentatives=settings.EXTERNAL_MAX_RETRIES,
        id_requete=get_correlation_id,
    )
    return AuthEtic(config, StockageSQLAlchemy(SessionLocal, SessionAdmin))


def auth_de(request: Request) -> AuthEtic:
    """L'authentification de l'application qui sert `request` (posée par `create_app`)."""
    auth: AuthEtic = request.app.state.auth
    return auth
