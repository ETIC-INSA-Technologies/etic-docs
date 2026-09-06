"""Gardes FastAPI d'ETIC Docs (AUTH-01 à AUTH-06).

`require_permission` est la **dépendance de garde unique** : aucune route n'est jamais
protégée « à la main » dans un handler. **Le serveur fait autorité, toujours** — les gardes
côté interface sont cosmétiques.

Deux origines d'identité, une seule notion de droits :

- `admin` — session du satellite ouverte par le SSO ETIC Members, validée par **introspection
  à chaque requête** (la révocation passe par là, pas par `exp`).
- `carte` — requête `hubspot.fetch()` signée, résolue via la liaison de compte (AUTH-04/05).

Aucune permission n'est stockée en base : elles sont résolues auprès d'ETIC Members, unique
source de vérité (NFR-05).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Final, Literal

from fastapi import Depends
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import forbidden, unauthenticated

from . import session as session_satellite
from .etic_members import EticMembersClient, Introspection
from .hubspot_signature import (
    extraire_identite_hubspot,
    requete_signee_hubspot,
    verifier_requete_carte,
)
from .liaison import resoudre_liaison

logger = logging.getLogger(__name__)

#: Session par requête (`core/db.py`), injectée sans valeur par défaut afin que les gardes
#: restent appelables directement — `get_principal_carte(request, db)` — dans les tests.
SessionDb = Annotated[Session, Depends(get_db)]

MESSAGE_NON_AUTHENTIFIE: Final = "Authentification requise."
MESSAGE_SESSION_EXPIREE: Final = "Votre session a expiré. Reconnectez-vous."
MESSAGE_PERMISSION: Final = "Permission insuffisante."

#: En-têtes du mode `AUTH_MODE=mock` — **impossible en production** (`mode_mock_actif`).
EN_TETE_MOCK_MEMBRE: Final = "X-Mock-Membre-Id"
EN_TETE_MOCK_EMAIL: Final = "X-Mock-Email"
EN_TETE_MOCK_PERMISSIONS: Final = "X-Mock-Permissions"
EN_TETE_MOCK_SUPERADMIN: Final = "X-Mock-Superadmin"
EN_TETE_MOCK_NOM_AFFICHAGE: Final = "X-Mock-Nom-Affichage"

_VRAI: Final = frozenset({"1", "true", "vrai", "yes", "oui", "on"})


def mode_mock_actif() -> bool:
    """Vrai si `AUTH_MODE=mock` (`ARCHITECTURE.md` §3.2).

    Second verrou derrière `check_startup_configuration` (NFR-01) : le mode `mock` est
    **impossible en production**, y compris si la garde de démarrage était contournée (import
    du module sans passer par le `lifespan`, par exemple). Il ne désactive jamais la
    vérification de signature HubSpot — voir `hubspot_signature`.
    """
    settings = get_settings()
    if settings.AUTH_MODE != "mock":
        return False
    if settings.est_production:
        raise RuntimeError(
            "AUTH_MODE=mock est interdit avec APP_ENV=prod (NFR-01) : "
            "aucun contournement d'authentification en production."
        )
    return True


# --------------------------------------------------------------------------------------
# Principal
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Principal:
    """Identité et droits effectifs d'une requête (`ARCHITECTURE.md` §5.1)."""

    membre_id: str
    email: str | None
    permissions: frozenset[str]
    is_superadmin: bool
    origine: Literal["admin", "carte"]
    hubspot_user_id: str | None = None
    #: Libellé prêt à afficher, tel qu'ETIC Members le calcule (`display_name`,
    #: `AUTHENTICATION.md` §3.5) : « Prénom Nom » pour une personne, le **rôle** pour un
    #: compte fonctionnel, l'e-mail à défaut. Sert **uniquement** à nommer la session à
    #: l'écran — aucun droit ne s'y adosse, rien n'est persisté (NFR-05). `None` sur une
    #: requête de carte, qui ne passe par aucune introspection (voir `get_principal_carte`).
    nom_affichage: str | None = None

    def a_permission(self, code: str) -> bool:
        """Vrai si le principal détient `code`.

        La liste `permissions` d'ETIC Members est **déjà développée** — le wildcard `*` n'y
        apparaît jamais, y compris pour un superadministrateur. Le drapeau `is_superadmin`
        n'est donc qu'un filet : il couvre le cas où ETIC Members signale un
        superadministrateur sans développer ses codes, plutôt que de laisser un
        administrateur du SI hors de son propre outil.
        """
        return self.is_superadmin or code in self.permissions


def _principal_depuis_introspection(introspection: Introspection) -> Principal:
    membre_id = introspection.member_id
    if not membre_id:
        # `active: true` sans `member_id` est hors contrat : on ne devine pas d'identité.
        logger.error("introspection active sans member_id", extra={"service": "etic_members"})
        raise unauthenticated(MESSAGE_SESSION_EXPIREE, raison="introspection_incomplete")
    return Principal(
        membre_id=membre_id,
        email=introspection.email,
        permissions=frozenset(introspection.permissions),
        is_superadmin=introspection.is_superadmin,
        origine="admin",
        nom_affichage=introspection.display_name,
    )


# --------------------------------------------------------------------------------------
# Mode mock — tests uniquement, impossible en production (NFR-01)
# --------------------------------------------------------------------------------------


def entetes_mock(
    *,
    membre_id: str,
    email: str | None = None,
    permissions: tuple[str, ...] = (),
    is_superadmin: bool = False,
    nom_affichage: str | None = None,
) -> dict[str, str]:
    """En-têtes à joindre à une requête de test quand `AUTH_MODE=mock`."""
    entetes = {
        EN_TETE_MOCK_MEMBRE: membre_id,
        EN_TETE_MOCK_PERMISSIONS: ",".join(permissions),
        EN_TETE_MOCK_SUPERADMIN: "1" if is_superadmin else "0",
    }
    if email:
        entetes[EN_TETE_MOCK_EMAIL] = email
    if nom_affichage:
        entetes[EN_TETE_MOCK_NOM_AFFICHAGE] = nom_affichage
    return entetes


def _permissions_mock(request: Request) -> frozenset[str]:
    brut = request.headers.get(EN_TETE_MOCK_PERMISSIONS, "")
    return frozenset(code.strip() for code in brut.split(",") if code.strip())


def _superadmin_mock(request: Request) -> bool:
    return request.headers.get(EN_TETE_MOCK_SUPERADMIN, "").strip().lower() in _VRAI


def _principal_mock(request: Request, *, origine: Literal["admin", "carte"]) -> Principal | None:
    membre_id = request.headers.get(EN_TETE_MOCK_MEMBRE, "").strip()
    if not membre_id:
        return None
    return Principal(
        membre_id=membre_id,
        email=request.headers.get(EN_TETE_MOCK_EMAIL) or None,
        permissions=_permissions_mock(request),
        is_superadmin=_superadmin_mock(request),
        origine=origine,
        nom_affichage=request.headers.get(EN_TETE_MOCK_NOM_AFFICHAGE) or None,
    )


# --------------------------------------------------------------------------------------
# AUTH-01 — session admin
# --------------------------------------------------------------------------------------


async def get_principal(request: Request) -> Principal:
    """Résout le principal depuis la session admin, par **introspection** (AUTH-01).

    `{"active": false}` (jeton expiré, révoqué, membre désactivé, app révoquée…) purge la
    session et donne un `401 unauthenticated` : le front repasse par `/authorize`.
    """
    if mode_mock_actif():
        mock = _principal_mock(request, origine="admin")
        if mock is not None:
            return mock

    jeton = session_satellite.jeton_session(request)
    if not jeton:
        raise unauthenticated(MESSAGE_NON_AUTHENTIFIE, raison="session_absente")

    introspection = await EticMembersClient().introspecter(jeton)
    if not introspection.active:
        session_satellite.purger_session(request)
        raise unauthenticated(
            MESSAGE_SESSION_EXPIREE,
            raison="token_inactif",
            action="relancer_authorize",
        )
    return _principal_depuis_introspection(introspection)


# --------------------------------------------------------------------------------------
# AUTH-03 à AUTH-06 — carte HubSpot
# --------------------------------------------------------------------------------------


async def resoudre_droits_carte(
    membre_id: str,
    *,
    jeton: str | None = None,
) -> tuple[frozenset[str], bool]:
    """Droits ETIC Members applicables à une requête de carte (AUTH-06) — **point unique**.

    TODO(Lot 1 — AUTH-06) : **à confirmer auprès d'ETIC Members en début de projet.** Une
    requête de carte ne porte aucun jeton utilisateur, et ni `AUTHENTICATION.md` ni
    `DIRECTORY_API.md` n'exposent de moyen, avec les seuls identifiants d'application, de lire
    les permissions d'un membre donné (`/sso/introspect`, `/me` et `/me/permissions` exigent
    tous un jeton utilisateur ; l'annuaire ne sert pas de permissions). Tant que ce point
    n'est pas tranché, la carte obtient une liste **vide** — un état explicitement prévu par
    `AUTHENTICATION.md` §3.4 (« tout membre actif peut se connecter, l'identité ne confère
    aucun droit en soi ») — et les routes gardées répondent `403`. Aucun droit n'est inventé,
    aucun repli permissif n'est codé.

    Le chemin nominal est déjà écrit : dès qu'un jeton utilisateur est disponible, il est
    introspecté et vérifié comme appartenant bien au membre lié.
    """
    if jeton:
        introspection = await EticMembersClient().introspecter(jeton)
        if introspection.active and introspection.member_id == membre_id:
            return frozenset(introspection.permissions), introspection.is_superadmin
        raise unauthenticated(MESSAGE_SESSION_EXPIREE, raison="token_inactif")
    return frozenset(), False


async def get_principal_carte(request: Request, db: SessionDb) -> Principal:
    """Résout le principal d'une requête signée de la carte (AUTH-03 à AUTH-06).

    Séquence, dans cet ordre strict :
    1. vérification de la **signature v3** — avant tout traitement métier (NFR-01) ;
    2. extraction de l'identité HubSpot par le point unique du module de signature ;
    3. résolution de la liaison : liaison connue, sinon rapprochement automatique (AUTH-04),
       sinon `account_link_required` (401) et la carte propose la popup SSO (AUTH-05) ;
    4. résolution des droits du **compte ETIC Members lié** (AUTH-06).
    """
    corps = await verifier_requete_carte(request)
    identite = extraire_identite_hubspot(request, corps=corps)

    if mode_mock_actif():
        # La signature reste vérifiée ci-dessus : le mode mock ne court-circuite que la
        # résolution des droits auprès d'ETIC Members, jamais AUTH-03 (NFR-01).
        mock = _principal_mock(request, origine="carte")
        if mock is not None:
            liaison_mock = await resoudre_liaison(
                db,
                hubspot_user_id=identite.hubspot_user_id,
                email=identite.email,
                request=request,
            )
            return Principal(
                membre_id=liaison_mock.membre_id,
                email=mock.email,
                permissions=mock.permissions,
                is_superadmin=mock.is_superadmin,
                origine="carte",
                hubspot_user_id=identite.hubspot_user_id,
            )

    liaison = await resoudre_liaison(
        db,
        hubspot_user_id=identite.hubspot_user_id,
        email=identite.email,
        request=request,
    )
    permissions, is_superadmin = await resoudre_droits_carte(liaison.membre_id)
    return Principal(
        membre_id=liaison.membre_id,
        # L'e-mail n'est pas persisté (NFR-05) : il ne remonte pas de la liaison.
        email=None,
        permissions=permissions,
        is_superadmin=is_superadmin,
        origine="carte",
        hubspot_user_id=identite.hubspot_user_id,
    )


# --------------------------------------------------------------------------------------
# AUTH-02 — la garde unique
# --------------------------------------------------------------------------------------


async def resoudre_principal(request: Request, db: SessionDb) -> Principal:
    """Aiguillage d'origine : requête signée HubSpot → carte, sinon session admin.

    Permet à `require_permission` d'être la garde unique des deux surfaces (§5.1 et §5.2)
    sans qu'un routeur ait à choisir son mode d'authentification. L'aiguillage se fait sur la
    **présence** de l'en-tête de signature ; sa validité, elle, est vérifiée juste après —
    une requête portant un en-tête de signature bidon obtient donc un `401`, jamais un repli
    sur la session admin.
    """
    if requete_signee_hubspot(request):
        return await get_principal_carte(request, db)
    return await get_principal(request)


def require_permission(code: str) -> Callable[..., Awaitable[Principal]]:
    """Dépendance de garde **unique** (AUTH-02).

    Le `403` porte `details.required_permission` — le front branche sa logique dessus.
    `permissions: []` est un cas normal : tout membre actif peut se connecter, l'identité ne
    confère aucun droit en soi.
    """

    async def garde(principal: Annotated[Principal, Depends(resoudre_principal)]) -> Principal:
        if not principal.a_permission(code):
            raise forbidden(MESSAGE_PERMISSION, required_permission=code)
        return principal

    garde.__name__ = f"require_permission_{code.replace('.', '_')}"
    return garde
