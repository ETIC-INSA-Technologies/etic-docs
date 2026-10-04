"""Contrôle de l'origine des écritures authentifiées par cookie (anti-CSRF).

**Le trou que ce module bouche.** `SameSite=Lax` empêche le cookie de partir en *cross-site*,
pas en *same-site* : toute page d'un sous-domaine d'`etic-insa.com` (site vitrine, ETIC
Members, autre satellite) est same-site avec `docs.etic-insa.com`. Un `fetch(…, {method:
"POST", body: FormData, credentials: "include", mode: "no-cors"})` y envoie un
`multipart/form-data` — type *CORS-safelisted*, donc sans preflight : le cookie part, et le
serveur exécute. CORS ne protège que la lecture de la réponse. Les routes JSON y échappent (un
corps non JSON est refusé en 422), mais pas les dépôts de fichier (`POST /api/v1/documents`,
`POST /api/v1/phasage`).

**La règle.** Une méthode non sûre qui porte le cookie de session n'est servie que si le
navigateur atteste qu'elle vient de l'admin :

- `Sec-Fetch-Site: same-origin` — l'en-tête que les navigateurs actuels posent eux-mêmes, et
  qu'aucun script ne peut forger ;
- à défaut, un `Origin` parmi les origines admises (`CORS_ORIGINS`, origine d'`ADMIN_BASE_URL`).

Tout autre signal de navigateur — `Sec-Fetch-Site` `same-site` ou `cross-site`, `Origin`
étranger ou `null` — donne `403 forbidden`. Une requête qui ne porte **ni l'un ni l'autre**
ne vient pas d'un navigateur (un navigateur pose toujours `Origin` sur un `POST`) : elle passe,
une attaque CSRF n'ayant par définition qu'un navigateur pour véhicule.

Pourquoi `Sec-Fetch-Site` d'abord : le front sert `Referrer-Policy: no-referrer`, et avec
cette politique un navigateur peut poser `Origin: null` sur un `POST` même same-origin. Se fier
au seul `Origin` refuserait alors l'admin elle-même.

**Exemptées** : la carte (`/api/v1/carte/`), appelée de serveur à serveur par HubSpot et
authentifiée par sa signature, et la page de dépôt (`/api/v1/phasage/depot`), authentifiée par
son jeton et jamais par le cookie. ETIC Members n'a pas ce middleware : son API d'admin est
« Bearer-only, CSRF-free » (`auth/sso_cookie.py`) ; ETIC Docs, lui, s'authentifie par cookie.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Final
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.requests import cookie_parser
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import CODE_FORBIDDEN, reponse_erreur

logger = logging.getLogger(__name__)

#: Méthodes sans effet : jamais contrôlées.
METHODES_SURES: Final[frozenset[str]] = frozenset({"GET", "HEAD", "OPTIONS"})

#: Chemins qui ne s'authentifient pas par le cookie de session.
CHEMINS_EXEMPTES: Final[tuple[str, ...]] = ("/api/v1/carte/", "/api/v1/phasage/depot")

MESSAGE_ORIGINE_REFUSEE: Final[str] = (
    "Requête refusée : elle ne provient pas de l'interface d'ETIC Docs."
)


def origine_de(url: str) -> str:
    """`schéma://hôte[:port]` d'une URL, sans chemin ni slash final."""
    morceaux = urlsplit(url.strip())
    return f"{morceaux.scheme}://{morceaux.netloc}".lower()


def _porte_le_cookie(entetes: Headers, nom_cookie: str) -> bool:
    """Vrai si la requête porte le cookie de session — lu comme le lit `SessionMiddleware`."""
    return nom_cookie in cookie_parser(entetes.get("cookie", ""))


class ControleOrigineMiddleware:
    """Refuse en `403` une écriture par cookie qui ne vient pas de l'admin."""

    def __init__(self, app: ASGIApp, *, nom_cookie: str, origines: Iterable[str]) -> None:
        self.app = app
        self.nom_cookie = nom_cookie
        self.origines = frozenset(origine_de(origine) for origine in origines if origine)

    def _admise(self, entetes: Headers) -> bool:
        site = entetes.get("sec-fetch-site")
        if site == "same-origin":
            return True
        origine = entetes.get("origin")
        if origine is not None and origine != "null":
            return origine_de(origine) in self.origines
        # Ni attestation de même origine, ni origine lisible : refusé si un navigateur a parlé
        # (`Sec-Fetch-Site` autre, ou `Origin: null`), admis sinon — pas de navigateur, pas
        # de CSRF.
        return site is None and origine is None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method", "GET") in METHODES_SURES
            or scope.get("path", "").startswith(CHEMINS_EXEMPTES)
        ):
            await self.app(scope, receive, send)
            return

        entetes = Headers(scope=scope)
        if not _porte_le_cookie(entetes, self.nom_cookie) or self._admise(entetes):
            await self.app(scope, receive, send)
            return

        # Ni l'origine ni le cookie dans le journal : le chemin suffit à voir la tentative.
        logger.warning(
            "ecriture par cookie d'origine refusee",
            extra={"path": scope.get("path", ""), "raison": "origine_non_admise"},
        )
        reponse = reponse_erreur(
            CODE_FORBIDDEN, MESSAGE_ORIGINE_REFUSEE, 403, {"raison": "origine_non_admise"}
        )
        await reponse(scope, receive, send)
