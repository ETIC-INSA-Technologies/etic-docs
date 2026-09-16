"""Authentification de l'admin web — SSO ETIC Members (AUTH-01, AUTH-02).

Contrat de référence : `docs/etic-members/AUTHENTICATION.md`. Rien n'en est dupliqué ni
deviné ici — le protocole vit dans `auth/etic_members.py`, la session dans `auth/session.py`.

Ce routeur ne fait que quatre choses : rediriger, échanger, exposer, fermer. Ce qu'il ne fait
**jamais** : renvoyer un jeton ETIC Members au navigateur — ni dans une réponse, ni dans le
cookie —, exposer le secret d'application, ou décider d'un droit — les droits viennent de
l'introspection, à chaque requête.
"""

from __future__ import annotations

from html import escape
from typing import Annotated
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse

from app.auth import session as session_satellite
from app.auth.deps import Principal, SessionDb, get_principal
from app.auth.etic_members import EticMembersClient
from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.auth import MeOut
from app.schemas.common import OkResponse
from app.services import liaisons_compte

router = APIRouter(prefix="/auth", tags=["auth"])

#: Chemin du callback côté backend. `AUTHENTICATION.md` §6 exige que le `redirect_uri`
#: envoyé à `/authorize` et celui envoyé à `/sso/token` soient identiques **octet pour
#: octet** : il est donc construit ici une fois, puis rejoué depuis la session.
CHEMIN_CALLBACK = "/api/v1/auth/callback"


#: Titres et message de la page de retour de liage (AUTH-05). Rédigés ici, une seule fois :
#: c'est le seul écran HTML servi par l'API, et il ne doit exister qu'en un exemplaire.
TITRE_LIAGE_OK = "Compte lié"
TITRE_LIAGE_REFUSE = "Liage refusé"
MESSAGE_LIAGE_OK = (
    "Votre compte ETIC Members est maintenant associé à votre utilisateur HubSpot. "
    "Vous pouvez fermer cet onglet et revenir à la fiche HubSpot."
)


def _page_retour_liage(*, titre: str, message: str) -> HTMLResponse:
    """Page de retour du liage, affichée dans l'onglet ouvert depuis la carte (AUTH-05).

    Volontairement autonome : aucun script, aucune ressource externe, aucune dépendance à
    l'admin web — cet onglet peut être fermé aussitôt lu. Le HTML est échappé parce que le
    message vient d'une `AppError`, donc d'une chaîne applicative : on ne suppose pas de son
    contenu ce que l'on peut vérifier.
    """
    corps = (
        '<!doctype html><html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(titre)} — ETIC Docs</title>"
        # Neutres et accent repris de l'admin (`frontend/src/index.css`, CHA-01) : cette page
        # est servie par ETIC Docs, dans un onglet — elle doit lui ressembler.
        "<style>body{font-family:system-ui,sans-serif;margin:0;display:flex;"
        "min-height:100vh;align-items:center;justify-content:center;background:#f6f7f9;"
        "color:#101828}main{max-width:32rem;padding:2rem;text-align:center;"
        "border-top:3px solid #ff7a59;background:#fff;border-radius:8px}"
        "h1{font-size:1.25rem}p{line-height:1.5;color:#667085}</style></head><body><main>"
        f"<h1>{escape(titre)}</h1><p>{escape(message)}</p></main></body></html>"
    )
    return HTMLResponse(corps)


def _page_echec_connexion(erreur: AppError) -> RedirectResponse:
    """Renvoie le navigateur vers l'écran d'échec de l'admin (AUTH-01).

    `/auth/callback` du front existait sans jamais être atteint : un `state` invalide rendait
    une enveloppe JSON brute dans le navigateur, là où l'utilisateur attend un écran. Seul le
    **code** machine est transmis — ni message, ni détail : l'écran est rédigé côté front, et
    une chaîne venue de l'URL n'a rien à faire dans une page.
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return RedirectResponse(
        f"{base}/auth/callback?error={quote(erreur.code, safe='')}",
        status_code=status.HTTP_302_FOUND,
    )


def _redirect_uri() -> str:
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}{CHEMIN_CALLBACK}"


def _chemin_de_retour(suivant: str | None) -> str | None:
    """Chemin relatif de retour accepté, ou `None` — **validation à l'entrée**.

    Seul un chemin **relatif** est retenu : une URL absolue fournie par le client ferait de
    `/auth/login?suivant=…` un tremplin de phishing sur un domaine de confiance. `//` est
    rejeté aussi — `//evil.example` est une URL protocol-relative, pas un chemin.

    Le chemin est mémorisé **tel quel**, sans base : c'est le callback qui l'absolutise. La
    version précédente rangeait en session une URL déjà absolue puis la repassait dans ce
    contrôle, qui exige un `/` initial — la destination était donc systématiquement perdue et
    tout le monde revenait sur la racine, y compris depuis un lien profond de la carte
    (HUB-05).
    """
    if not suivant or not suivant.startswith("/") or suivant.startswith("//"):
        return None
    decoupe = urlsplit(suivant)
    if decoupe.scheme or decoupe.netloc:
        return None
    return suivant


def _destination_apres_connexion(chemin: str | None) -> str:
    """URL absolue de retour après un callback réussi, repli sur la racine de l'admin."""
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    chemin_sur = _chemin_de_retour(chemin)
    return f"{base}{chemin_sur}" if chemin_sur else (base or "/")


@router.get(
    "/login",
    status_code=status.HTTP_302_FOUND,
    summary="Démarre le SSO ETIC Members",
    response_class=RedirectResponse,
)
async def login(
    request: Request,
    suivant: Annotated[
        str | None, Query(max_length=2048, description="Chemin relatif de retour.")
    ] = None,
    liage: Annotated[
        str | None,
        Query(max_length=1024, description="Jeton de liage émis par la carte HubSpot (AUTH-05)."),
    ] = None,
) -> RedirectResponse:
    """302 vers ETIC Members avec un `state` anti-CSRF (AUTH-01).

    `liage` est présent quand l'utilisateur arrive depuis la carte HubSpot : le jeton est
    vérifié ici et l'identité HubSpot qu'il scelle est déposée dans la session, où le
    callback ira la chercher une fois le membre connu (AUTH-05, `auth/liage_carte.py`).
    """
    redirect_uri = _redirect_uri()
    if liage:
        liaisons_compte.memoriser_liage_demande(request, liage)
    flux = session_satellite.demarrer_flux_sso(request, redirect_uri=redirect_uri)
    # Mémorisé relatif : le callback l'absolutise. Une valeur refusée n'est pas mémorisée.
    request.session[session_satellite.CLE_SUIVANT] = _chemin_de_retour(suivant)

    url = EticMembersClient().url_authorize(
        redirect_uri, flux.state, code_verifier=flux.code_verifier
    )
    return RedirectResponse(url, status_code=status.HTTP_302_FOUND)


@router.get(
    "/callback",
    status_code=status.HTTP_302_FOUND,
    summary="Retour du SSO : vérifie le state, échange le code, ouvre la session",
    response_class=RedirectResponse,
)
async def callback(
    request: Request,
    db: SessionDb,
    code: Annotated[str, Query(max_length=2048, description="Code d'autorisation à usage unique.")],
    state: Annotated[
        str | None, Query(max_length=256, description="Anti-CSRF émis au login.")
    ] = None,
) -> Response:
    """Vérifie le `state`, échange le code serveur-à-serveur, ouvre la session (AUTH-01).

    Le `state` est vérifié **avant** l'échange : un code présenté sans `state` valide — ou
    périmé — n'est même pas soumis à ETIC Members. L'échange présente le `code_verifier` PKCE
    mémorisé avec lui.

    Quand le SSO a été lancé depuis la carte HubSpot, c'est **ici** que le liage se conclut :
    l'identité HubSpot déposée au login et le membre qui vient de s'authentifier sont enfin
    connus au même endroit (AUTH-05). L'utilisateur est alors dans un onglet ouvert depuis
    HubSpot : on lui rend une page de retour, pas une redirection vers l'admin. Le liage local
    écrit, l'identifiant HubSpot est aussi inscrit chez ETIC Members avec le jeton du membre
    (`AUTHENTICATION.md` §3.10) — au mieux : un refus amont ne défait pas le liage local.
    """
    # Lu **avant** toute vérification : il décide de la forme de l'échec — page de retour
    # dans l'onglet ouvert depuis HubSpot, ou écran d'échec de l'admin.
    liage_demande = session_satellite.CLE_LIAGE in request.session
    try:
        retour = session_satellite.verifier_state(request, state)
        destination = request.session.pop(session_satellite.CLE_SUIVANT, None)
        jeton = await EticMembersClient().echanger_code(
            code, retour.redirect_uri, code_verifier=retour.code_verifier
        )
    except AppError as erreur:
        if liage_demande:
            return _page_retour_liage(titre=TITRE_LIAGE_REFUSE, message=erreur.message)
        return _page_echec_connexion(erreur)

    session_satellite.ouvrir_session(request, jeton)

    if liage_demande:
        try:
            liaison = liaisons_compte.finaliser_liage(
                db, request=request, membre_id=jeton.member.id
            )
        except AppError as erreur:
            # Conflit d'association (`DATABASE.md` §4.6) : refusé, jamais écrasé. L'onglet
            # affiche la cause en clair — un JSON brut dans le navigateur n'aiderait personne.
            db.rollback()
            return _page_retour_liage(titre=TITRE_LIAGE_REFUSE, message=erreur.message)
        if liaison is not None:
            # Seul moment où ETIC Docs détient le jeton du membre pour ce besoin (§3.10).
            await liaisons_compte.inscrire_liage_chez_etic_members(
                access_token=jeton.access_token,
                hubspot_user_id=liaison.hubspot_user_id,
                membre_id=jeton.member.id,
            )
        return _page_retour_liage(titre=TITRE_LIAGE_OK, message=MESSAGE_LIAGE_OK)

    return RedirectResponse(
        _destination_apres_connexion(destination), status_code=status.HTTP_302_FOUND
    )


@router.get("/me", summary="Identité et droits de la session courante")
async def me(principal: Annotated[Principal, Depends(get_principal)]) -> MeOut:
    """Profil de la session (AUTH-01, AUTH-08).

    Ouvert à **tout** membre authentifié, avec ou sans droit ETIC Docs : c'est ce qui permet à
    l'admin d'afficher sa page de profil à un membre qui n'a pas `eticdocs.manage`. L'interface
    en déduit quel écran rendre ; ce choix est **cosmétique** — toutes les routes de données de
    l'admin exigent `manage` via `require_permission`, et le serveur fait autorité.
    """
    return MeOut(
        membre_id=principal.membre_id,
        email=principal.email,
        nom_affichage=principal.nom_affichage,
        permissions=sorted(principal.permissions_effectives),
        is_superadmin=principal.is_superadmin,
        origine=principal.origine,
    )


@router.post("/logout", summary="Ferme la session du satellite")
async def logout(request: Request) -> OkResponse:
    """Ferme la session : révocation du jeton de rafraîchissement, session serveur supprimée.

    Sans garde d'authentification : se déconnecter d'une session déjà expirée doit réussir,
    pas renvoyer 401. La révocation (`AUTHENTICATION.md` §3.9) est au mieux — une panne d'ETIC
    Members n'empêche pas de se déconnecter —, la suppression de la session serveur, elle, est
    certaine : un cookie copié avant la déconnexion ne rouvre plus rien.

    La session ETIC Members elle-même n'est pas touchée — ETIC Docs est un satellite, il ne
    déconnecte pas l'utilisateur du SSO central.
    """
    session = session_satellite.lire_session(request)
    if session is not None:
        await session_satellite.fermer_session(request, session, EticMembersClient())
    session_satellite.purger_session(request)
    return OkResponse()
