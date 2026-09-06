"""Authentification de l'admin web — SSO ETIC Members (AUTH-01, AUTH-02).

Contrat de référence : `Docs/ETIC Members/AUTHENTICATION.md`. Rien n'en est dupliqué ni
deviné ici — le protocole vit dans `auth/etic_members.py`, la session dans `auth/session.py`.

Ce routeur ne fait que trois choses : rediriger, échanger, exposer. Ce qu'il ne fait
**jamais** : renvoyer le jeton ETIC Members au navigateur, exposer le secret d'application,
ou décider d'un droit — les droits viennent de l'introspection, à chaque requête.
"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import RedirectResponse

from app.auth import session as session_satellite
from app.auth.deps import Principal, get_principal
from app.auth.etic_members import EticMembersClient
from app.core.config import get_settings
from app.schemas.auth import MeOut
from app.schemas.common import OkResponse

router = APIRouter(prefix="/auth", tags=["auth"])

#: Chemin du callback côté backend. `AUTHENTICATION.md` §5 exige que le `redirect_uri`
#: envoyé à `/authorize` et celui envoyé à `/sso/token` soient identiques **octet pour
#: octet** : il est donc construit ici une fois, puis rejoué depuis la session.
CHEMIN_CALLBACK = "/api/v1/auth/callback"


def _redirect_uri() -> str:
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}{CHEMIN_CALLBACK}"


def _destination_apres_connexion(suivant: str | None) -> str:
    """Destination navigateur après un callback réussi, sans redirection ouverte.

    Seul un chemin **relatif** est accepté : une URL absolue fournie par le client ferait de
    `/auth/login?suivant=…` un tremplin de phishing sur un domaine de confiance. `//` est
    rejeté aussi — `//evil.example` est une URL protocol-relative, pas un chemin.
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    if not suivant or not suivant.startswith("/") or suivant.startswith("//"):
        return base or "/"
    decoupe = urlsplit(suivant)
    if decoupe.scheme or decoupe.netloc:
        return base or "/"
    return f"{base}{suivant}"


@router.get(
    "/login",
    status_code=status.HTTP_302_FOUND,
    summary="Démarre le SSO ETIC Members",
    response_class=RedirectResponse,
)
async def login(
    request: Request,
    suivant: Annotated[str | None, Query(description="Chemin relatif de retour.")] = None,
) -> RedirectResponse:
    """302 vers ETIC Members avec un `state` anti-CSRF (AUTH-01)."""
    redirect_uri = _redirect_uri()
    state = session_satellite.demarrer_flux_sso(request, redirect_uri=redirect_uri)
    request.session["sso_suivant"] = _destination_apres_connexion(suivant)

    url = EticMembersClient().url_authorize(redirect_uri, state)
    return RedirectResponse(url, status_code=status.HTTP_302_FOUND)


@router.get(
    "/callback",
    status_code=status.HTTP_302_FOUND,
    summary="Retour du SSO : vérifie le state, échange le code, ouvre la session",
    response_class=RedirectResponse,
)
async def callback(
    request: Request,
    code: Annotated[str, Query(description="Code d'autorisation à usage unique.")],
    state: Annotated[str | None, Query(description="Anti-CSRF émis au login.")] = None,
) -> RedirectResponse:
    """Vérifie le `state`, échange le code serveur-à-serveur, ouvre la session (AUTH-01).

    Le `state` est vérifié **avant** l'échange : un code présenté sans `state` valide n'est
    même pas soumis à ETIC Members.
    """
    redirect_uri = session_satellite.verifier_state(request, state)
    destination = request.session.pop("sso_suivant", None)

    jeton = await EticMembersClient().echanger_code(code, redirect_uri)
    session_satellite.ouvrir_session(request, jeton=jeton.access_token, membre_id=jeton.member.id)

    return RedirectResponse(
        _destination_apres_connexion(destination), status_code=status.HTTP_302_FOUND
    )


@router.get("/me", summary="Identité et droits de la session courante")
async def me(principal: Annotated[Principal, Depends(get_principal)]) -> MeOut:
    """Profil de la session (AUTH-01, AUTH-02).

    Les permissions servent à l'interface à masquer ce qui n'est pas permis. Ce masquage est
    **cosmétique** : le serveur fait autorité via `require_permission`.
    """
    return MeOut(
        membre_id=principal.membre_id,
        email=principal.email,
        nom_affichage=principal.nom_affichage,
        permissions=sorted(principal.permissions),
        is_superadmin=principal.is_superadmin,
        origine=principal.origine,
    )


@router.post("/logout", summary="Ferme la session du satellite")
async def logout(request: Request) -> OkResponse:
    """Purge la session locale.

    Sans garde d'authentification : se déconnecter d'une session déjà expirée doit réussir,
    pas renvoyer 401. La session ETIC Members elle-même n'est pas touchée — ETIC Docs est un
    satellite, il ne déconnecte pas l'utilisateur du SSO central.
    """
    session_satellite.purger_session(request)
    return OkResponse()
