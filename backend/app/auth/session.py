"""Session du satellite (AUTH-01).

Helpers au-dessus du `SessionMiddleware` Starlette monté par `main.py` (cookie
`eticdocs_session`, `httponly=True`, `same_site="lax"`, `https_only` hors `dev` —
`ARCHITECTURE.md` §5.1).

Deux invariants portés ici :

- **Le jeton ETIC Members reste côté serveur.** Il vit dans la session signée côté serveur et
  n'est jamais renvoyé au navigateur, jamais journalisé, jamais placé en query string.
- **`state` anti-CSRF obligatoire** : aléatoire, mémorisé le temps de l'aller-retour, vérifié
  au callback en comparaison à temps constant, puis consommé (usage unique).

Le `redirect_uri` est mémorisé à côté du `state` parce que `AUTHENTICATION.md` §5 exige que la
valeur envoyée à `/authorize` et celle envoyée à `/sso/token` soient **identiques octet pour
octet** : la rejouer depuis la session évite toute reconstruction divergente au callback.
"""

from __future__ import annotations

import secrets
from typing import Any, Final

from starlette.requests import Request

from app.core.errors import unauthenticated

#: Clés de la session du satellite. `etic_token` reprend le nom du contrat ETIC Members.
CLE_JETON: Final = "etic_token"
CLE_MEMBRE_ID: Final = "membre_id"
CLE_STATE: Final = "sso_state"
CLE_REDIRECT_URI: Final = "sso_redirect_uri"
#: Identité HubSpot déposée par `/auth/login?liage=…`, consommée au callback (AUTH-05).
#: Elle survit volontairement à `ouvrir_session` : c'est *après* l'ouverture de session, quand
#: le membre est enfin connu, que le liage peut être écrit.
CLE_LIAGE: Final = "liage_hubspot_user_id"

#: Entropie du `state` anti-CSRF (256 bits).
OCTETS_STATE: Final = 32


def session_disponible(request: Request) -> bool:
    """Vrai si le `SessionMiddleware` est monté sur cette application."""
    return "session" in request.scope


def _session(request: Request) -> dict[str, Any]:
    if not session_disponible(request):
        raise RuntimeError(
            "SessionMiddleware absent : app.auth.session exige la session Starlette "
            "montée par main.py (ARCHITECTURE.md §5.1)."
        )
    return request.session


# --------------------------------------------------------------------------------------
# Aller : /api/v1/auth/login
# --------------------------------------------------------------------------------------


def demarrer_flux_sso(request: Request, *, redirect_uri: str) -> str:
    """Génère et mémorise le `state` anti-CSRF, mémorise le `redirect_uri`, le retourne.

    Toute tentative en cours est écrasée : un seul aller-retour SSO à la fois.
    """
    state = secrets.token_urlsafe(OCTETS_STATE)
    session = _session(request)
    session[CLE_STATE] = state
    session[CLE_REDIRECT_URI] = redirect_uri
    return state


# --------------------------------------------------------------------------------------
# Retour : /api/v1/auth/callback
# --------------------------------------------------------------------------------------


def verifier_state(request: Request, state: str | None) -> str:
    """Vérifie le `state` reçu et retourne le `redirect_uri` mémorisé, en le consommant.

    Le `state` est à **usage unique** : il est retiré de la session que la vérification
    réussisse ou non, pour qu'un `state` intercepté ne puisse pas être rejoué.
    """
    session = _session(request)
    attendu = session.pop(CLE_STATE, None)
    redirect_uri = session.pop(CLE_REDIRECT_URI, None)

    if not attendu or not state or not secrets.compare_digest(str(attendu), str(state)):
        raise unauthenticated(
            "Requête d'authentification invalide ou expirée. Relancez la connexion.",
            raison="state_mismatch",
            action="relancer_authorize",
        )
    if not redirect_uri:
        raise unauthenticated(
            "Requête d'authentification incomplète. Relancez la connexion.",
            raison="redirect_uri_absent",
            action="relancer_authorize",
        )
    return str(redirect_uri)


def ouvrir_session(request: Request, *, jeton: str, membre_id: str) -> None:
    """Ouvre la session du satellite après un échange de code réussi.

    Le jeton est écrit **uniquement** ici, côté serveur.
    """
    session = _session(request)
    session[CLE_JETON] = jeton
    session[CLE_MEMBRE_ID] = membre_id
    session.pop(CLE_STATE, None)
    session.pop(CLE_REDIRECT_URI, None)


# --------------------------------------------------------------------------------------
# Liage de compte depuis la carte (AUTH-05)
# --------------------------------------------------------------------------------------


def memoriser_liage(request: Request, hubspot_user_id: str) -> None:
    """Dépose l'identité HubSpot du jeton de liage dans la session, le temps du SSO.

    Écrase une tentative précédente : comme pour le `state`, un seul liage est en cours à la
    fois dans un navigateur donné.
    """
    _session(request)[CLE_LIAGE] = hubspot_user_id


def consommer_liage(request: Request) -> str | None:
    """Retire et retourne l'identité HubSpot déposée au login, ou `None`.

    **Usage unique** : la clé est retirée que le liage aboutisse ou non. Un échec (conflit
    d'association) se rejoue depuis la carte, qui émettra un nouveau jeton — rejouer le même
    aller-retour SSO ne doit pas réécrire une liaison à l'insu de l'utilisateur.
    """
    if not session_disponible(request):
        return None
    valeur = request.session.pop(CLE_LIAGE, None)
    return str(valeur) if valeur else None


# --------------------------------------------------------------------------------------
# Lecture / purge
# --------------------------------------------------------------------------------------


def jeton_session(request: Request) -> str | None:
    """Jeton ETIC Members de la session courante, ou `None`."""
    if not session_disponible(request):
        return None
    jeton = request.session.get(CLE_JETON)
    return str(jeton) if jeton else None


def membre_id_session(request: Request) -> str | None:
    """`membre_id` mémorisé à l'ouverture de session, ou `None`.

    Valeur de confort : l'identité **faisant autorité** est celle de l'introspection.
    """
    if not session_disponible(request):
        return None
    membre_id = request.session.get(CLE_MEMBRE_ID)
    return str(membre_id) if membre_id else None


def purger_session(request: Request) -> None:
    """Vide intégralement la session (déconnexion, jeton révoqué, `active: false`)."""
    if session_disponible(request):
        request.session.clear()
