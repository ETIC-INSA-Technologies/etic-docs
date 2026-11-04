"""Liage de compte depuis la carte HubSpot (AUTH-05) — pages servies par l'API.

La connexion de l'admin elle-même (`/api/v1/auth/login`, `/callback`, `/me`, `/preferences`,
`/logout`) est celle d'`etic_auth`, posée par `create_app` (`auth/sso.py`). Ce routeur n'ajoute
que le liage de la carte, qui passe par elle sans la modifier :

1. `GET /auth/liage?jeton=…` — le lien émis par la carte : le jeton est réclamé, sa référence
   déposée dans le cookie, puis le navigateur part se connecter avec, pour retour,
   `suivant=/api/v1/auth/liage/confirmation` ;
2. `GET /auth/liage/confirmation` — au retour du SSO, la page qui montre ce qui va être lié ;
3. `POST /auth/liage/confirmer` ou `/annuler` — ses deux boutons. Seul « Lier » écrit.

Ce qu'il ne fait **jamais** : renvoyer un jeton ETIC Members au navigateur, ni prendre le membre
lié ailleurs que dans la session — jamais dans un paramètre ou un formulaire.
"""

from __future__ import annotations

import base64
import hashlib
from html import escape
from typing import Annotated, Final
from urllib.parse import urlencode

from etic_auth import ErreurAuth, Principal
from fastapi import APIRouter, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.liage_carte import CHEMIN_CONFIRMATION, DemandeLiage
from app.auth.sso import auth_de
from app.core.db import SessionDb
from app.core.errors import AppError
from app.models import LiaisonCompte
from app.services import liaisons_compte

router = APIRouter(prefix="/auth", tags=["auth"])

# Boucle d'événements : les routes qui attendent ETIC Members restent `async` et passent leurs
# accès base — SQLAlchemy est synchrone — par `run_in_threadpool` ; les autres sont `def`, que
# FastAPI exécute dans son threadpool (`ARCHITECTURE.md` §3.5).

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
    """Page de fin du liage : un titre, un message. Le message peut venir d'une erreur
    applicative, donc d'une chaîne qu'on ne maîtrise pas ici : il est échappé."""
    return _page_liage(titre, f"<p>{escape(message)}</p>", statut=statut)


def _page_confirmation_liage(
    *,
    demande: DemandeLiage,
    nom_membre: str,
    email_membre: str | None,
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
    compte = escape(nom_membre)
    if email_membre and email_membre != nom_membre:
        compte = f"{compte}<br>{escape(email_membre)}"
    contenu = (
        "<p>Vous êtes sur le point d'associer un utilisateur HubSpot à votre compte ETIC "
        "Members. Depuis la carte ETIC Docs de HubSpot, cet utilisateur agira ensuite avec vos "
        "droits.</p><dl>"
        f"<dt>Utilisateur HubSpot</dt><dd>{utilisateur_hubspot}</dd>"
        f"<dt>Compte ETIC Members</dt><dd>{compte}</dd>"
        '</dl><p class="alerte">Ne confirmez que si vous venez de lancer ce liage vous-même, '
        "depuis la carte HubSpot. Si ce lien vous a été transmis par quelqu'un d'autre, "
        "annulez.</p>"
        f'<form method="post" action="{CHEMIN_CONFIRMER_LIAGE}">'
        f'<input type="hidden" name="jeton_confirmation" value="{escape(jeton_confirmation)}">'
        f'<button type="submit" formaction="{CHEMIN_ANNULER_LIAGE}">Annuler</button>'
        '<button type="submit" class="principal">Lier</button></form>'
    )
    return _page_liage(TITRE_LIAGE_CONFIRMATION, contenu)


def _page_liage_expire() -> HTMLResponse:
    """Plus de liage à proposer ni à confirmer : échu, déjà consommé, ou jamais demandé."""
    return _page_retour_liage(
        titre=TITRE_LIAGE_REFUSE, message=MESSAGE_LIAGE_EXPIRE, statut=status.HTTP_400_BAD_REQUEST
    )


async def _principal_ou_refus(request: Request) -> Principal | HTMLResponse:
    """Le principal de la session, ou la page qui dit pourquoi il n'y en a pas — session
    expirée, compte désactivé ou ancien membre, ETIC Members indisponible. Sans session admise,
    le liage en attente est abandonné ; une panne d'ETIC Members (`502`) le laisse en place, et
    la page se recharge ou le « Lier » se retente."""
    try:
        return await auth_de(request).principal(request)
    except ErreurAuth as erreur:
        if erreur.http_status != status.HTTP_502_BAD_GATEWAY:
            await run_in_threadpool(liaisons_compte.abandonner_liage, request)
        message = MESSAGE_LIAGE_SESSION if erreur.http_status == 401 else erreur.message
        return _page_retour_liage(
            titre=TITRE_LIAGE_REFUSE, message=message, statut=erreur.http_status
        )


@router.get(
    "/liage",
    status_code=status.HTTP_302_FOUND,
    summary="Démarre le liage de compte demandé depuis la carte HubSpot",
    response_class=RedirectResponse,
)
def demarrer_liage(
    request: Request,
    jeton: Annotated[
        str, Query(max_length=1024, description="Jeton de liage émis par la carte HubSpot.")
    ],
) -> RedirectResponse:
    """302 vers la connexion ETIC Members, retour sur la page de confirmation (AUTH-05).

    Le jeton est vérifié et sa ligne **réclamée** ici — usage unique, garanti par la base ; un
    lien périmé ou déjà ouvert répond `400 invalid_request`. Seule la référence de la ligne
    entre dans le cookie, où la page de confirmation ira la chercher une fois le membre connu.
    """
    liaisons_compte.memoriser_liage_demande(request, jeton)
    connexion = f"{auth_de(request).config.prefixe_routes}/login"
    return RedirectResponse(
        f"{connexion}?{urlencode({'suivant': CHEMIN_CONFIRMATION})}",
        status_code=status.HTTP_302_FOUND,
    )


@router.get(
    "/liage/confirmation",
    summary="Page de confirmation du liage de compte, au retour du SSO",
    response_class=HTMLResponse,
)
async def page_confirmation_liage(request: Request) -> HTMLResponse:
    """L'identité HubSpot déposée par `/auth/liage` et le membre qui vient de se connecter
    sont enfin connus au même endroit (AUTH-05). Rien n'est lié pour autant : seul le bouton
    « Lier » de cette page (`POST /auth/liage/confirmer`) écrit la liaison.
    """
    principal = await _principal_ou_refus(request)
    if isinstance(principal, HTMLResponse):
        return principal

    en_attente = await run_in_threadpool(liaisons_compte.preparer_confirmation, request)
    if en_attente is None:
        return _page_liage_expire()
    demande, jeton_confirmation = en_attente
    return _page_confirmation_liage(
        demande=demande,
        nom_membre=principal.nom_affichage or principal.email or principal.membre_id,
        email_membre=principal.email,
        jeton_confirmation=jeton_confirmation,
    )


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

    Exige le jeton de confirmation de la page (anti-CSRF, en plus de `SameSite=Lax` et du
    contrôle d'origine) et une session admise : le membre lié est celui de cette session,
    jamais une valeur du formulaire. Le liage local écrit, l'identifiant HubSpot est aussi
    inscrit chez ETIC Members avec le jeton du membre (`AUTHENTICATION.md` §3.10) — au mieux :
    un refus amont ne défait pas le liage local.
    """
    if not await run_in_threadpool(liaisons_compte.confirmer_liage, request, jeton_confirmation):
        return _page_liage_expire()

    principal = await _principal_ou_refus(request)
    if isinstance(principal, HTMLResponse):
        return principal

    issue = await run_in_threadpool(_ecrire_liage, request, db, principal.membre_id)
    if isinstance(issue, HTMLResponse):
        return issue

    # Seul moment où ETIC Docs se sert du jeton du membre pour ce besoin (§3.10).
    await auth_de(request).au_nom_du_membre(
        request,
        lambda jeton: liaisons_compte.inscrire_liage_chez_etic_members(
            jeton, hubspot_user_id=issue.hubspot_user_id, membre_id=principal.membre_id
        ),
    )
    return _page_retour_liage(titre=TITRE_LIAGE_OK, message=MESSAGE_LIAGE_OK)


def _ecrire_liage(request: Request, db: Session, membre_id: str) -> HTMLResponse | LiaisonCompte:
    """Partie base du « Lier » : la liaison écrite, ou la page de refus."""
    try:
        liaison = liaisons_compte.finaliser_liage(db, request=request, membre_id=membre_id)
    except AppError as erreur:
        # Conflit d'association (`DATABASE.md` §4.6) : refusé, jamais écrasé. L'onglet
        # affiche la cause en clair — un JSON brut dans le navigateur n'aiderait personne.
        db.rollback()
        return _page_retour_liage(
            titre=TITRE_LIAGE_REFUSE, message=erreur.message, statut=erreur.http_status
        )
    if liaison is None:
        return _page_liage_expire()
    return liaison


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
