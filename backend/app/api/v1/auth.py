"""Authentification de l'admin web — SSO ETIC Members (AUTH-01, AUTH-02).

Contrat de référence : `docs/etic-members/AUTHENTICATION.md`. Rien n'en est dupliqué ni
deviné ici — le protocole vit dans `auth/etic_members.py`, la session dans `auth/session.py`.

Ce routeur ne fait que quatre choses : rediriger, échanger, exposer, fermer — plus la
confirmation du liage de la carte HubSpot, seul formulaire servi par l'API. Ce qu'il ne fait
**jamais** : renvoyer un jeton ETIC Members au navigateur — ni dans une réponse, ni dans le
cookie —, exposer le secret d'application, ou décider d'un droit — les droits viennent de
l'introspection, à chaque requête.
"""

from __future__ import annotations

import base64
import hashlib
from html import escape
from typing import Annotated, Final
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, Form, Query, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth import session as session_satellite
from app.auth.deps import Principal, get_principal
from app.auth.etic_members import EticMembersClient, JetonSSO
from app.auth.liage_carte import DemandeLiage
from app.auth.session import SessionOuverte
from app.core.config import get_settings
from app.core.db import SessionDb
from app.core.errors import AppError
from app.models import LiaisonCompte
from app.schemas.auth import MeOut
from app.schemas.common import OkResponse
from app.services import liaisons_compte

router = APIRouter(prefix="/auth", tags=["auth"])

# Boucle d'événements : les routes qui attendent ETIC Members restent `async` et passent leurs
# accès base — SQLAlchemy est synchrone — par `run_in_threadpool`, regroupés en une étape
# synchrone par route ; les autres sont `def`, que FastAPI exécute dans son threadpool
# (`ARCHITECTURE.md` §3.5).

#: Chemin du callback côté backend. `AUTHENTICATION.md` §6 exige que le `redirect_uri`
#: envoyé à `/authorize` et celui envoyé à `/sso/token` soient identiques **octet pour
#: octet** : il est donc construit ici une fois, puis rejoué depuis la session.
CHEMIN_CALLBACK = "/api/v1/auth/callback"


#: Pages du liage de compte (AUTH-05), affichées dans l'onglet ouvert depuis la carte. Rédigées
#: ici, une seule fois : ce sont les seuls écrans HTML servis par l'API.
CHEMIN_CONFIRMER_LIAGE = "/api/v1/auth/liage/confirmer"
CHEMIN_ANNULER_LIAGE = "/api/v1/auth/liage/annuler"
TITRE_LIAGE_CONFIRMATION = "Lier votre compte HubSpot"
TITRE_LIAGE_OK = "Compte lié"
TITRE_LIAGE_REFUSE = "Liage refusé"
TITRE_LIAGE_ANNULE = "Liage annulé"
MESSAGE_LIAGE_OK = (
    "Votre compte ETIC Members est maintenant associé à votre utilisateur HubSpot. "
    "Vous pouvez fermer cet onglet et revenir à la fiche HubSpot."
)
MESSAGE_LIAGE_ANNULE = "Aucun compte n'a été lié. Vous pouvez fermer cet onglet."
MESSAGE_LIAGE_EXPIRE = (
    "La demande de liage n'est plus valide. Retournez sur la fiche HubSpot et relancez le "
    "liage de compte."
)
MESSAGE_LIAGE_SESSION = (
    "Votre session ETIC Members a expiré avant la confirmation. Retournez sur la fiche "
    "HubSpot et relancez le liage de compte."
)

#: Feuille de style des pages de liage. Neutres et accent repris de l'admin
#: (`frontend/src/index.css`) : ces pages sont servies par ETIC Docs, dans un onglet — elles
#: doivent lui ressembler. Le bouton principal est sombre : du blanc sur l'accent orangé ne se
#: lit pas assez.
_STYLE_LIAGE: Final = (
    "body{font-family:system-ui,sans-serif;margin:0;display:flex;min-height:100vh;"
    "align-items:center;justify-content:center;background:#f6f7f9;color:#101828}"
    "main{max-width:32rem;padding:2rem;border-top:3px solid #ff7a59;background:#fff;"
    "border-radius:8px}h1{font-size:1.25rem;text-align:center}p{line-height:1.5;"
    "color:#667085}dl{margin:1.5rem 0;display:grid;grid-template-columns:auto 1fr;"
    "gap:.5rem 1rem}dt{color:#667085}dd{margin:0;font-weight:600;overflow-wrap:anywhere}"
    ".alerte{color:#101828;background:#fff4ed;padding:.75rem 1rem;border-radius:6px}"
    "form{display:flex;gap:.75rem;justify-content:flex-end;margin-top:1.5rem}"
    "button{font:inherit;padding:.5rem 1.25rem;border-radius:6px;cursor:pointer;"
    "border:1px solid #d0d5dd;background:#fff;color:#101828}"
    "button.principal{background:#101828;border-color:#101828;color:#fff}"
)

#: CSP propre aux pages de liage. Celle de l'API (`main.py`, `default-src 'none'`) bloquerait
#: la feuille de style ci-dessus : seule **cette** feuille est autorisée, par son empreinte.
#: `form-action 'self'` borne le formulaire à l'API ; `frame-ancestors 'none'` interdit de
#: l'embarquer — un bouton « Lier » dans un cadre invisible serait un détournement de clic.
CSP_PAGES_LIAGE: Final = (
    "default-src 'none'; "
    "style-src 'sha256-"
    + base64.b64encode(hashlib.sha256(_STYLE_LIAGE.encode("utf-8")).digest()).decode("ascii")
    + "'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)


def _page_liage(titre: str, contenu: str, *, statut: int = status.HTTP_200_OK) -> HTMLResponse:
    """Page du liage, affichée dans l'onglet ouvert depuis la carte (AUTH-05).

    Volontairement autonome : aucun script, aucune ressource externe, aucune dépendance à
    l'admin web — cet onglet peut être fermé aussitôt lu. `contenu` est du HTML **déjà
    échappé** par l'appelant : tout texte variable passe par `escape`.
    """
    corps = (
        '<!doctype html><html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{escape(titre)} — ETIC Docs</title><style>{_STYLE_LIAGE}</style></head>"
        f"<body><main><h1>{escape(titre)}</h1>{contenu}</main></body></html>"
    )
    return HTMLResponse(
        corps,
        status_code=statut,
        headers={"Content-Security-Policy": CSP_PAGES_LIAGE, "Cache-Control": "no-store"},
    )


def _page_retour_liage(
    *, titre: str, message: str, statut: int = status.HTTP_200_OK
) -> HTMLResponse:
    """Page de fin du liage : un titre, un message. Le message peut venir d'une `AppError`,
    donc d'une chaîne applicative : il est échappé, on ne suppose pas de son contenu ce que
    l'on peut vérifier."""
    return _page_liage(titre, f"<p>{escape(message)}</p>", statut=statut)


def _page_confirmation_liage(
    *,
    demande: DemandeLiage,
    nom_membre: str,
    email_membre: str,
    jeton_confirmation: str,
) -> HTMLResponse:
    """Page intermédiaire : **rien n'est lié** tant que l'utilisateur n'a pas cliqué « Lier ».

    Elle montre les deux moitiés du liage — l'utilisateur HubSpot qui a émis le lien et le
    compte ETIC Members qui vient de se connecter — pour qu'un lien reçu d'un tiers se
    reconnaisse avant de donner à ce tiers les droits de celui qui l'ouvre. L'utilisateur
    HubSpot est désigné par son e-mail, qu'on reconnaît, l'identifiant en complément ; sans
    e-mail (HubSpot ne l'a pas transmis), par l'identifiant seul.
    """
    identifiant = f"n° {escape(demande.hubspot_user_id)}"
    utilisateur_hubspot = (
        f"{escape(demande.email_hubspot)}<br>{identifiant}"
        if demande.email_hubspot
        else identifiant
    )
    contenu = (
        "<p>Vous êtes sur le point d'associer un utilisateur HubSpot à votre compte ETIC "
        "Members. Depuis la carte ETIC Docs de HubSpot, cet utilisateur agira ensuite avec vos "
        "droits.</p><dl>"
        f"<dt>Utilisateur HubSpot</dt><dd>{utilisateur_hubspot}</dd>"
        f"<dt>Compte ETIC Members</dt><dd>{escape(nom_membre)}<br>{escape(email_membre)}</dd>"
        '</dl><p class="alerte">Ne confirmez que si vous venez de lancer ce liage vous-même, '
        "depuis la carte HubSpot. Si ce lien vous a été transmis par quelqu'un d'autre, "
        "annulez.</p>"
        f'<form method="post" action="{CHEMIN_CONFIRMER_LIAGE}">'
        f'<input type="hidden" name="jeton_confirmation" value="{escape(jeton_confirmation)}">'
        f'<button type="submit" formaction="{CHEMIN_ANNULER_LIAGE}">Annuler</button>'
        '<button type="submit" class="principal">Lier</button></form>'
    )
    return _page_liage(TITRE_LIAGE_CONFIRMATION, contenu)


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

    Le chemin est mémorisé **tel quel**, sans base : c'est le callback qui l'absolutise. Une URL
    déjà absolue échouerait à ce contrôle, qui exige un `/` initial, et la destination — un lien
    profond de la carte, par exemple (HUB-05) — serait perdue.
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
def login(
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
    vérifié et sa ligne **réclamée** ici — usage unique, garanti par la base —, et la référence
    de cette ligne est déposée dans la session, où le callback ira la chercher une fois le
    membre connu (AUTH-05, `auth/liage_carte.py`).
    """
    redirect_uri = _redirect_uri()
    # Toute connexion repart de zéro : un liage abandonné plus tôt dans ce navigateur ne doit
    # pas ressurgir au bout d'une connexion qui n'en demande pas — sa ligne est supprimée.
    liaisons_compte.abandonner_liage(request)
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
    code: Annotated[str, Query(max_length=2048, description="Code d'autorisation à usage unique.")],
    state: Annotated[
        str | None, Query(max_length=256, description="Anti-CSRF émis au login.")
    ] = None,
) -> Response:
    """Vérifie le `state`, échange le code serveur-à-serveur, ouvre la session (AUTH-01).

    Le `state` est vérifié **avant** l'échange : un code présenté sans `state` valide — ou
    périmé — n'est même pas soumis à ETIC Members. L'échange présente le `code_verifier` PKCE
    mémorisé avec lui.

    Quand le SSO a été lancé depuis la carte HubSpot, l'identité HubSpot déposée au login et
    le membre qui vient de s'authentifier sont enfin connus au même endroit (AUTH-05). Rien
    n'est lié pour autant : l'onglet affiche la **page de confirmation**, et seul son bouton
    « Lier » (`POST /auth/liage/confirmer`) écrit la liaison.
    """
    # Lu **avant** toute vérification : il décide de la forme de l'échec — page de retour
    # dans l'onglet ouvert depuis HubSpot, ou écran d'échec de l'admin.
    liage_demande = session_satellite.liage_demande(request)
    try:
        retour = session_satellite.verifier_state(request, state)
        destination = request.session.pop(session_satellite.CLE_SUIVANT, None)
        jeton = await EticMembersClient().echanger_code(
            code, retour.redirect_uri, code_verifier=retour.code_verifier
        )
    except AppError as erreur:
        if liage_demande:
            # Consommé avec le `state` : un liage dont le SSO a échoué ne survit pas.
            await run_in_threadpool(liaisons_compte.abandonner_liage, request)
            return _page_retour_liage(titre=TITRE_LIAGE_REFUSE, message=erreur.message)
        return _page_echec_connexion(erreur)

    en_attente = await run_in_threadpool(
        _ouvrir_session, request, jeton, liage_demande=liage_demande
    )

    if liage_demande:
        if en_attente is None:
            return _page_retour_liage(titre=TITRE_LIAGE_REFUSE, message=MESSAGE_LIAGE_EXPIRE)
        demande, jeton_confirmation = en_attente
        return _page_confirmation_liage(
            demande=demande,
            nom_membre=jeton.member.display_name,
            email_membre=jeton.member.email,
            jeton_confirmation=jeton_confirmation,
        )

    return RedirectResponse(
        _destination_apres_connexion(destination), status_code=status.HTTP_302_FOUND
    )


def _ouvrir_session(
    request: Request, jeton: JetonSSO, *, liage_demande: bool
) -> tuple[DemandeLiage, str] | None:
    """Partie base du callback : session ouverte, puis liage en attente préparé s'il y en a un.

    Rend `(demande, jeton de confirmation)`, ou `None` — pas de liage demandé, ou liage échu.
    """
    session_satellite.ouvrir_session(request, jeton)
    return liaisons_compte.preparer_confirmation(request) if liage_demande else None


JetonConfirmation = Annotated[
    str | None, Form(max_length=256, description="Jeton de la page de confirmation.")
]


@router.post(
    "/liage/confirmer",
    summary="Confirme le liage de compte demandé depuis la carte HubSpot",
    response_class=HTMLResponse,
)
async def confirmer_liage(
    request: Request, db: SessionDb, jeton_confirmation: JetonConfirmation = None
) -> HTMLResponse:
    """Bouton « Lier » de la page de confirmation : **seul** point qui écrit la liaison.

    Exige le jeton de confirmation de la page (anti-CSRF, en plus de `SameSite=Lax`) et la
    session ouverte au callback : le membre lié est celui de cette session, jamais une valeur
    du formulaire. Le liage local écrit, l'identifiant HubSpot est aussi inscrit chez ETIC
    Members avec le jeton du membre (`AUTHENTICATION.md` §3.10) — au mieux : un refus amont ne
    défait pas le liage local.
    """
    issue = await run_in_threadpool(_ecrire_liage, request, db, jeton_confirmation)
    if isinstance(issue, HTMLResponse):
        return issue
    session, liaison = issue

    # Seul moment où ETIC Docs se sert du jeton du membre pour ce besoin (§3.10).
    await liaisons_compte.inscrire_liage_chez_etic_members(
        access_token=session.jeton_acces,
        hubspot_user_id=liaison.hubspot_user_id,
        membre_id=session.membre_id,
    )
    return _page_retour_liage(titre=TITRE_LIAGE_OK, message=MESSAGE_LIAGE_OK)


def _ecrire_liage(
    request: Request, db: Session, jeton_confirmation: str | None
) -> HTMLResponse | tuple[SessionOuverte, LiaisonCompte]:
    """Partie base du « Lier » : confirmation vérifiée, session relue, liaison écrite.

    Rend la page de refus, ou `(session, liaison)` à inscrire chez ETIC Members.
    """
    if not liaisons_compte.confirmer_liage(request, jeton_confirmation):
        return _page_retour_liage(
            titre=TITRE_LIAGE_REFUSE,
            message=MESSAGE_LIAGE_EXPIRE,
            statut=status.HTTP_400_BAD_REQUEST,
        )

    session = session_satellite.lire_session(request, db)
    if session is None or session.echue:
        liaisons_compte.abandonner_liage(request)
        return _page_retour_liage(
            titre=TITRE_LIAGE_REFUSE,
            message=MESSAGE_LIAGE_SESSION,
            statut=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        liaison = liaisons_compte.finaliser_liage(db, request=request, membre_id=session.membre_id)
    except AppError as erreur:
        # Conflit d'association (`DATABASE.md` §4.6) : refusé, jamais écrasé. L'onglet
        # affiche la cause en clair — un JSON brut dans le navigateur n'aiderait personne.
        db.rollback()
        return _page_retour_liage(
            titre=TITRE_LIAGE_REFUSE, message=erreur.message, statut=erreur.http_status
        )
    if liaison is None:
        return _page_retour_liage(
            titre=TITRE_LIAGE_REFUSE,
            message=MESSAGE_LIAGE_EXPIRE,
            statut=status.HTTP_400_BAD_REQUEST,
        )
    return session, liaison


@router.post(
    "/liage/annuler",
    summary="Annule le liage de compte demandé depuis la carte HubSpot",
    response_class=HTMLResponse,
)
def annuler_liage(request: Request) -> HTMLResponse:
    """Bouton « Annuler » de la page de confirmation : le liage en attente est oublié.

    Sans jeton de confirmation : annuler ne donne rien à personne, et un liage oublié se
    relance depuis la carte. La demande est supprimée — e-mail HubSpot compris ; la session
    ETIC Docs ouverte par le SSO, elle, reste ouverte.
    """
    liaisons_compte.abandonner_liage(request)
    return _page_retour_liage(titre=TITRE_LIAGE_ANNULE, message=MESSAGE_LIAGE_ANNULE)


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
async def logout(request: Request, db: SessionDb) -> OkResponse:
    """Ferme la session : révocation du jeton de rafraîchissement, session serveur supprimée.

    Sans garde d'authentification : se déconnecter d'une session déjà expirée doit réussir,
    pas renvoyer 401. La révocation (`AUTHENTICATION.md` §3.9) est au mieux — une panne d'ETIC
    Members n'empêche pas de se déconnecter —, la suppression de la session serveur, elle, est
    certaine : un cookie copié avant la déconnexion ne rouvre plus rien.

    La session ETIC Members elle-même n'est pas touchée — ETIC Docs est un satellite, il ne
    déconnecte pas l'utilisateur du SSO central.
    """
    session = await run_in_threadpool(_oublier_liage_et_lire_session, request, db)
    if session is not None:
        await session_satellite.fermer_session(request, session, EticMembersClient())
    else:
        session_satellite.purger_session(request)
    return OkResponse()


def _oublier_liage_et_lire_session(request: Request, db: Session) -> SessionOuverte | None:
    """Partie base de la déconnexion : un liage laissé en attente dans ce navigateur part avec
    la session — sa ligne aussi —, puis la session serveur est relue pour être fermée."""
    liaisons_compte.abandonner_liage(request)
    return session_satellite.lire_session(request, db)
