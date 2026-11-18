#!/usr/bin/env python3
"""Faux ETIC Members de développement : la connexion de la démo locale (`scripts/demo-locale.sh`).

`etic_auth` n'a aucun mode « mock » : l'admin de démo se connecte donc pour de vrai, contre ce
serveur, qui tient le contrat que la bibliothèque emploie (`docs/etic-members/AUTHENTICATION.md`,
§3 SSO, §3.6 préférences, §3.10 `PATCH /me`, §4 droits) — rien de plus :

- `GET /api/v1/auth/sso/authorize` accepte aussitôt, sans écran, pour le membre courant ;
- `POST /api/ext/v1/sso/token` (code + PKCE S256, ou rafraîchissement), `/introspect`, `/revoke` ;
- `GET /api/ext/v1/me`, `PATCH /api/ext/v1/me/preferences` (thème gardé en mémoire),
  `PATCH /api/ext/v1/me` (liage de la carte) ;
- `GET /api/ext/v1/authz/permissions` (droits d'un membre, `404` s'il est inconnu).

Chaque appel serveur porte les identifiants d'application de la démo (`CODE_APPLICATION`,
`SECRET_APPLICATION`, repris par `backend/scripts/demo_locale.py`), vérifiés comme ETIC Members
les vérifie. Tout est en mémoire : un redémarrage déconnecte tout le monde.

Trois membres (`MEMBRES`) : `gestion` (`eticdocs.manage`, membre courant par défaut),
`sans-droit` (page de profil, AUTH-08) et `alumni` (`/login?erreur=account_alumni`). Changer de
membre : `curl http://127.0.0.1:8013/_demo/membre/sans-droit`, puis se reconnecter.

Usage : python scripts/faux_etic_members.py [--port 8013] [--membre gestion]
Réservé au poste de développement : il n'authentifie personne.
"""

from __future__ import annotations

import argparse
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import urlencode

import uvicorn
from etic_auth.members import code_challenge_s256
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

PORT_PAR_DEFAUT: Final = 8013
CODE_APPLICATION: Final = "eticdocs"
SECRET_APPLICATION: Final = "secret-application-de-la-demo-locale"

#: Durée de vie d'un jeton d'accès : celle du contrat. En deçà de 5 min, `etic_auth`
#: rafraîchirait à chaque requête.
DUREE_ACCES_SECONDES: Final = 3600
DUREE_RAFRAICHISSEMENT_SECONDES: Final = 30 * 24 * 3600
DUREE_CODE_SECONDES: Final = 60
THEMES: Final = frozenset({"system", "light", "dark"})


@dataclass
class Membre:
    id: str
    email: str
    display_name: str
    status: str
    permissions: list[str]
    theme: str = "system"
    hubspot_id: str | None = None


#: `membre-demo` est aussi le membre lié à la carte locale (`backend/scripts/demo_locale.py`).
MEMBRES: Final[dict[str, Membre]] = {
    "gestion": Membre(
        id="membre-demo",
        email="membre.demo@exemple.test",
        display_name="Membre de démo",
        status="active",
        permissions=["eticdocs.manage", "eticdocs.write", "eticdocs.read"],
    ),
    "sans-droit": Membre(
        id="membre-sans-droit",
        email="sans.droit@exemple.test",
        display_name="Membre sans droit",
        status="active",
        permissions=[],
    ),
    "alumni": Membre(
        id="membre-alumni",
        email="ancien@exemple.test",
        display_name="Ancien membre",
        status="alumni",
        permissions=["eticdocs.read"],
    ),
}


@dataclass
class Etat:
    """Tout ce que le faux serveur retient, en mémoire."""

    courant: str = "gestion"
    #: code → (membre, code_challenge, redirect_uri, échéance)
    codes: dict[str, tuple[str, str, str, float]] = field(default_factory=dict)
    #: jeton d'accès → (membre, échéance)
    acces: dict[str, tuple[str, float]] = field(default_factory=dict)
    #: jeton de rafraîchissement → membre
    rafraichissements: dict[str, str] = field(default_factory=dict)


ETAT = Etat()


def _erreur(statut: int, code: str, message: str = "") -> JSONResponse:
    """L'enveloppe d'erreur des API ETIC."""
    return JSONResponse(
        {"error": {"code": code, "message": message or code, "details": {}}}, status_code=statut
    )


def _application_admise(request: Request) -> bool:
    return request.headers.get("X-Application-Code") == CODE_APPLICATION and secrets.compare_digest(
        request.headers.get("X-Application-Secret", ""), SECRET_APPLICATION
    )


def _acces_valide(jeton: str) -> tuple[Membre, int] | None:
    """`(membre, échéance)` d'un jeton d'accès émis et non échu, ou `None`."""
    trouve = ETAT.acces.get(jeton)
    if trouve is None or trouve[1] < time.time():
        return None
    membre = _membre(trouve[0])
    return (membre, int(trouve[1])) if membre else None


def _membre_du_bearer(request: Request) -> Membre | None:
    valide = _acces_valide(request.headers.get("Authorization", "").removeprefix("Bearer "))
    return valide[0] if valide else None


def _membre(membre_id: str) -> Membre | None:
    return next((m for m in MEMBRES.values() if m.id == membre_id), None)


def _emettre(membre: Membre) -> dict[str, Any]:
    acces, rafraichissement = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    ETAT.acces[acces] = (membre.id, time.time() + DUREE_ACCES_SECONDES)
    ETAT.rafraichissements[rafraichissement] = membre.id
    return {
        "access_token": acces,
        "token_type": "Bearer",
        "expires_in": DUREE_ACCES_SECONDES,
        "refresh_token": rafraichissement,
        "refresh_expires_in": DUREE_RAFRAICHISSEMENT_SECONDES,
        "member": {"id": membre.id, "email": membre.email, "display_name": membre.display_name},
    }


def _profil(membre: Membre) -> dict[str, Any]:
    return {
        "id": membre.id,
        "email": membre.email,
        "display_name": membre.display_name,
        "status": membre.status,
        "hubspot_id": membre.hubspot_id,
        "permissions": membre.permissions,
        "is_superadmin": False,
        "preferences": {"theme": membre.theme},
    }


app = FastAPI(title="Faux ETIC Members (démo locale)", docs_url=None, redoc_url=None)


@app.exception_handler(StarletteHTTPException)
async def erreur_enveloppee(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Chemin absent (l'annuaire, non simulé) : enveloppé comme ETIC Members, refus net. Un
    `404` nu passerait pour le routeur d'un redéploiement et serait rejoué jusqu'au budget."""
    return _erreur(exc.status_code, "not_found" if exc.status_code == 404 else "http_error")


#: Chemins des appels serveur, tous porteurs des identifiants d'application.
PREFIXE_API_EXTERNE: Final = "/api/ext/"


@app.middleware("http")
async def identifiants_application(
    request: Request, suite: Callable[[Request], Awaitable[Response]]
) -> Response:
    """`401` à tout appel serveur sans les identifiants de la démo, comme ETIC Members."""
    if request.url.path.startswith(PREFIXE_API_EXTERNE) and not _application_admise(request):
        return _erreur(401, "unauthenticated", "Identifiants d'application invalides.")
    return await suite(request)


@app.get("/api/health")
def sante() -> dict[str, str]:
    return {"status": "ok", "database": "ok"}


@app.get("/_demo/membre/{cle}")
def changer_de_membre(cle: str) -> Response:
    """Membre que la prochaine connexion authentifiera."""
    if cle not in MEMBRES:
        return _erreur(404, "not_found", f"Membres : {', '.join(MEMBRES)}")
    ETAT.courant = cle
    return JSONResponse({"membre": cle, "id": MEMBRES[cle].id})


@app.get("/api/v1/auth/sso/authorize")
def autoriser(request: Request) -> Response:
    """Accepte aussitôt, pour le membre courant, et renvoie le code au `redirect_uri`."""
    parametres = request.query_params
    redirect_uri = parametres.get("redirect_uri", "")
    state = parametres.get("state", "")
    code_challenge = parametres.get("code_challenge", "")
    if (
        parametres.get("app") != CODE_APPLICATION
        or parametres.get("code_challenge_method") != "S256"
        or not code_challenge
    ):
        return _erreur(400, "invalid_request", "app, code_challenge ou méthode PKCE invalide")
    if not redirect_uri or not 16 <= len(state) <= 512:
        return _erreur(400, "invalid_request", "redirect_uri ou state invalide")
    code = secrets.token_urlsafe(32)
    membre = MEMBRES[ETAT.courant]
    ETAT.codes[code] = (membre.id, code_challenge, redirect_uri, time.time() + DUREE_CODE_SECONDES)
    separateur = "&" if "?" in redirect_uri else "?"
    return RedirectResponse(
        f"{redirect_uri}{separateur}{urlencode({'code': code, 'state': state})}", status_code=302
    )


@app.post("/api/ext/v1/sso/token")
async def jeton(request: Request) -> Response:
    corps = await request.json()
    if corps.get("grant_type") == "refresh_token":
        membre_id = ETAT.rafraichissements.pop(str(corps.get("refresh_token", "")), None)
    else:
        trouve = ETAT.codes.pop(str(corps.get("code", "")), None)
        membre_id = None
        if trouve is not None:
            membre_id, challenge, redirect_uri, echeance = trouve
            if (
                echeance < time.time()
                or redirect_uri != corps.get("redirect_uri")
                or code_challenge_s256(str(corps.get("code_verifier", ""))) != challenge
            ):
                membre_id = None
    membre = _membre(membre_id) if membre_id else None
    if membre is None:
        return _erreur(400, "invalid_grant", "Code ou jeton inconnu, déjà servi, ou PKCE faux.")
    return JSONResponse(_emettre(membre))


@app.post("/api/ext/v1/sso/introspect")
async def introspecter(request: Request) -> Response:
    valide = _acces_valide(str((await request.json()).get("token", "")))
    if valide is None:
        return JSONResponse({"active": False})
    membre, echeance = valide
    return JSONResponse(
        {
            "active": True,
            "member_id": membre.id,
            "email": membre.email,
            "display_name": membre.display_name,
            "status": membre.status,
            "permissions": membre.permissions,
            "is_superadmin": False,
            "exp": echeance,
            "app_code": CODE_APPLICATION,
        }
    )


@app.post("/api/ext/v1/sso/revoke")
async def revoquer(request: Request) -> Response:
    ETAT.rafraichissements.pop(str((await request.json()).get("token", "")), None)
    return JSONResponse({})


@app.get("/api/ext/v1/me")
def profil(request: Request) -> Response:
    membre = _membre_du_bearer(request)
    if membre is None:
        return _erreur(401, "unauthenticated", "Jeton du membre inconnu.")
    return JSONResponse(_profil(membre))


@app.patch("/api/ext/v1/me/preferences")
async def preferences(request: Request) -> Response:
    membre = _membre_du_bearer(request)
    if membre is None:
        return _erreur(401, "unauthenticated", "Jeton du membre inconnu.")
    corps = await request.json()
    if set(corps) - {"theme"} or ("theme" in corps and corps["theme"] not in THEMES):
        return _erreur(422, "validation_error", "Thème : system, light ou dark.")
    membre.theme = corps.get("theme", membre.theme)
    return JSONResponse({"theme": membre.theme})


@app.patch("/api/ext/v1/me")
async def inscrire_hubspot_id(request: Request) -> Response:
    membre = _membre_du_bearer(request)
    if membre is None:
        return _erreur(401, "unauthenticated", "Jeton du membre inconnu.")
    membre.hubspot_id = str((await request.json()).get("hubspot_id") or "") or None
    return JSONResponse(_profil(membre))


@app.get("/api/ext/v1/authz/permissions")
def droits(member_id: str = "") -> Response:
    membre = _membre(member_id)
    if membre is None:
        return _erreur(404, "not_found", "Membre inconnu.")
    return JSONResponse(
        {
            "member_id": membre.id,
            "status": membre.status,
            "permissions": membre.permissions,
            "is_superadmin": False,
        }
    )


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parseur.add_argument("--port", type=int, default=PORT_PAR_DEFAUT)
    parseur.add_argument("--membre", choices=sorted(MEMBRES), default="gestion")
    arguments = parseur.parse_args()
    ETAT.courant = arguments.membre
    uvicorn.run(app, host="127.0.0.1", port=arguments.port, log_level="info")


if __name__ == "__main__":
    main()
