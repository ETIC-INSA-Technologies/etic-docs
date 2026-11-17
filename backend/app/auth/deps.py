"""Gardes FastAPI d'ETIC Docs (AUTH-01 à AUTH-06).

`require_permission` est la **dépendance de garde unique** des routes de l'admin, qu'elle
authentifie par la session (`get_principal`) : aucune n'y est protégée « à la main » dans un
handler. Les routes de la carte (`api/v1/carte.py`) ont leur propre garde, `get_principal_carte`
— qui porte la vérification de signature —, et contrôlent la permission par
`_exiger(principal, …)` en tête de handler. Les deux formes sont contrôlées structurellement
(`tests/test_auth_admin.py`). **Le serveur fait autorité, toujours** — les gardes côté
interface sont cosmétiques.

Deux origines d'identité, une seule notion de droits :

- `admin` — session ouverte par le SSO ETIC Members et tenue par `etic_auth` (`auth/sso.py`) :
  **introspection à chaque requête** (la révocation passe par là, pas par `exp`), jeton
  rafraîchi serveur-à-serveur, seuls les membres `active` admis.
- `carte` — requête `hubspot.fetch()` signée, dont l'**identité** vient de la signature et de
  la liaison de compte (AUTH-04/05), et les **droits** de `/authz/permissions` (AUTH-06).
  Les deux sont distincts : cette route ne dit pas qui parle, seulement ce que peut le membre.

Aucune permission n'est stockée en base : elles sont résolues auprès d'ETIC Members, unique
source de vérité (NFR-05).

**Boucle d'événements.** Les gardes attendent ETIC Members (`await`) : elles restent `async`,
et tout accès base — SQLAlchemy est synchrone — y passe par `run_in_threadpool` (`etic_auth`
fait de même pour la session de l'admin).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Final, Literal

from etic_auth import MembreInconnu
from etic_auth.auth import developper
from fastapi import Depends
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from app.core import limitation_debit
from app.core.chronometrage import mesurer
from app.core.config import get_settings
from app.core.constants import IMPLICATIONS_PERMISSIONS, PERMISSION_MANAGE
from app.core.db import SessionDb
from app.core.errors import (
    CODE_ACCOUNT_LINK_REQUIRED,
    CODE_ACCOUNT_LINK_STALE,
    AppError,
    forbidden,
)

from . import liage_carte
from .hubspot_signature import (
    consigner_requete_non_rejouable,
    extraire_identite_hubspot,
    verifier_requete_carte,
)
from .liaison import resoudre_liaison
from .sso import auth_de

logger = logging.getLogger(__name__)

MESSAGE_LIAISON_ORPHELINE: Final = (
    "Le compte ETIC Members associé à votre utilisateur HubSpot n'existe plus. "
    "Contactez un administrateur pour rétablir la liaison."
)

#: En-têtes du mode `AUTH_MODE=mock` — **impossible hors `dev`** (`mode_mock_actif`). Ils ne
#: fixent que les droits d'une requête de **carte** : l'admin passe toujours par la session.
EN_TETE_MOCK_MEMBRE: Final = "X-Mock-Membre-Id"
EN_TETE_MOCK_EMAIL: Final = "X-Mock-Email"
EN_TETE_MOCK_PERMISSIONS: Final = "X-Mock-Permissions"
EN_TETE_MOCK_SUPERADMIN: Final = "X-Mock-Superadmin"
EN_TETE_MOCK_NOM_AFFICHAGE: Final = "X-Mock-Nom-Affichage"

_VRAI: Final = frozenset({"1", "true", "vrai", "yes", "oui", "on"})


def mode_mock_actif() -> bool:
    """Vrai si `AUTH_MODE=mock` (`ARCHITECTURE.md` §3.2).

    Second verrou derrière `check_startup_configuration` (NFR-01), sur la **même règle**
    (`Settings.mode_mock_interdit`) : le mode `mock` est **impossible hors `dev`** — `staging`
    compris —, y compris si la garde de démarrage était contournée (import du module sans
    passer par `create_app`, par exemple). Il ne désactive jamais la vérification de
    signature HubSpot — voir `hubspot_signature`.
    """
    settings = get_settings()
    if settings.AUTH_MODE != "mock":
        return False
    if settings.mode_mock_interdit:
        raise RuntimeError(
            f"AUTH_MODE=mock est interdit avec APP_ENV={settings.APP_ENV} (NFR-01) : "
            "aucun contournement d'authentification hors développement."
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

        Les trois droits sont **cumulatifs** (AUTH-02) : `eticdocs.manage` implique
        `eticdocs.write`, qui implique `eticdocs.read`. Sans ces implications, un compte porteur
        du seul `manage` ne pourrait pas écrire depuis la carte — ses écritures sont gardées par
        `write` — et un compte `write` écrirait sans rien lire. Les implications vivent ici, au
        seul endroit qui décide d'un droit, plutôt que dupliquées dans chaque garde.
        """
        return self.is_superadmin or code in self.permissions_effectives

    @property
    def permissions_effectives(self) -> frozenset[str]:
        """Codes réellement opposables, implications comprises (`IMPLICATIONS_PERMISSIONS`).

        C'est cette liste — et non `permissions` brute — qui est servie aux interfaces :
        leur masquage doit refléter ce que le serveur autorisera, sinon la carte masque un
        bouton qui fonctionnerait. L'expansion, récursive, est celle d'`etic_auth` : la même
        que pour la session de l'admin, dont les permissions arrivent déjà développées.
        """
        return developper(self.permissions, IMPLICATIONS_PERMISSIONS)


# --------------------------------------------------------------------------------------
# Mode mock — droits de la carte, tests et poste de développement, impossible hors `dev`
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


def principal_mock(request: Request, *, origine: Literal["admin", "carte"]) -> Principal | None:
    """Principal décrit par les en-têtes `X-Mock-*` de `request`, ou `None` sans eux."""
    membre_id = request.headers.get(EN_TETE_MOCK_MEMBRE, "").strip()
    if not membre_id:
        return None
    brut = request.headers.get(EN_TETE_MOCK_PERMISSIONS, "")
    return Principal(
        membre_id=membre_id,
        email=request.headers.get(EN_TETE_MOCK_EMAIL) or None,
        permissions=frozenset(code.strip() for code in brut.split(",") if code.strip()),
        is_superadmin=request.headers.get(EN_TETE_MOCK_SUPERADMIN, "").strip().lower() in _VRAI,
        origine=origine,
        nom_affichage=request.headers.get(EN_TETE_MOCK_NOM_AFFICHAGE) or None,
    )


# --------------------------------------------------------------------------------------
# AUTH-01 — session admin
# --------------------------------------------------------------------------------------


async def get_principal(request: Request) -> Principal:
    """Principal de la session admin (AUTH-01), résolu par `etic_auth` (`AuthEtic.principal`).

    Session absente ou close : `401 unauthenticated` ; membre `disabled` ou `alumni` :
    `403 account_disabled` ou `account_alumni` ; ETIC Members injoignable : `502`. Les
    permissions arrivent développées (`manage ⇒ write ⇒ read`).
    """
    principal = await auth_de(request).principal(request)
    return Principal(
        membre_id=principal.membre_id,
        email=principal.email,
        permissions=principal.permissions,
        is_superadmin=principal.is_superadmin,
        origine="admin",
        nom_affichage=principal.nom_affichage,
    )


# --------------------------------------------------------------------------------------
# AUTH-03 à AUTH-06 — carte HubSpot
# --------------------------------------------------------------------------------------


async def resoudre_droits_carte(request: Request, membre_id: str) -> tuple[frozenset[str], bool]:
    """Droits ETIC Members applicables à une requête de carte (AUTH-06) — **point unique**.

    Une requête de carte ne porte aucun jeton utilisateur : elle est signée par HubSpot, et
    c'est la liaison de compte qui donne le `membre_id`. Les droits viennent donc de
    `GET /api/ext/v1/authz/permissions` (`AUTHENTICATION.md` §4), qui ne demande que les deux
    en-têtes d'application (`etic_auth`, cache de 30 s). Il n'y a **qu'un seul chemin** : il
    n'existe pas de requête de carte porteuse d'un jeton, et le jeton obtenu au liage n'est pas
    conservé — le jeton de rafraîchissement sert à continuer la session d'un utilisateur, pas à
    lire ses droits en son absence (§0, §4).

    Séparation à ne pas perdre de vue : cette route **n'authentifie personne**. L'identité
    vient de la signature HubSpot et de la liaison ; les droits viennent d'ici. Les deux sont
    distincts (`ARCHITECTURE.md` §5).

    Le `status` fait partie du contrat, ce qui évite un second appel : le rapprochement
    automatique interroge l'annuaire avec `status="all"` (`integrations/annuaire.py`), donc un
    membre `disabled` ou `alumni` **peut** se retrouver lié — il est refusé ici, à sa première
    requête, avec un code d'erreur que la carte sait afficher (`AuthEtic.verifier_statut`).

    Un membre inconnu d'ETIC Members (`404`) est une liaison orpheline — le `membre_id` vient de
    notre propre table — : `409 account_link_stale`, qu'un rejeu ne corrigerait pas, et non le
    `502` de la bibliothèque. Aucun repli permissif : une panne sort en `502`, jamais en droits
    vides — « service indisponible » et « aucun droit » ne doivent pas se confondre.
    """
    auth = auth_de(request)
    try:
        droits = await auth.client.droits_membre(membre_id)
    except MembreInconnu:
        raise AppError(
            CODE_ACCOUNT_LINK_STALE,
            MESSAGE_LIAISON_ORPHELINE,
            http_status=409,
            details={"raison": "membre_inconnu"},
        ) from None
    auth.verifier_statut(droits.status)
    return droits.permissions, droits.is_superadmin


async def get_principal_carte(request: Request, db: SessionDb) -> Principal:
    """Résout le principal d'une requête signée de la carte (AUTH-03 à AUTH-06).

    Séquence, dans cet ordre strict :
    1. vérification de la **signature v3** — avant tout traitement métier (NFR-01) —, puis
       décompte de la requête dans le plafond global de la carte (`429` au-delà) ;
    2. extraction de l'identité HubSpot par le point unique du module de signature ;
    3. résolution de la liaison : liaison connue, sinon rapprochement automatique par
       `hubspot_id` (AUTH-04), sinon `account_link_required` (401) et la carte propose le liage
       SSO (AUTH-05) — y compris quand l'e-mail HubSpot désignerait un membre ;
    4. résolution des droits du **compte ETIC Members lié** (AUTH-06).

    Le refus `account_link_required` porte le lien de liage (`details.url_liage`) : la carte
    l'affiche sans second appel. Le jeton qu'il contient est émis pour l'identité que la
    signature vient d'établir — la même garantie que tout le reste de cette garde — et il est
    à usage unique et de courte durée : en émettre un à chaque refus revient à en émettre un à
    chaque affichage de l'écran de liage.
    """
    # Pas « signature » : le masquage des journaux (`CLES_SENSIBLES`) en cacherait la durée.
    with mesurer(request, "verification_hubspot"):
        await verifier_requete_carte(request)
        # Le plafond global de la carte ne compte que les requêtes signées : un anonyme ne peut
        # pas le saturer (`core/limitation_debit.py`). Le plafond par IP est déjà passé.
        limitation_debit.decompter_global(request.scope.get("path", ""))
        identite = extraire_identite_hubspot(request)

    with mesurer(request, "liaison"):
        try:
            liaison = await resoudre_liaison(
                db,
                hubspot_user_id=identite.hubspot_user_id,
                request=request,
            )
        except AppError as exc:
            if exc.code != CODE_ACCOUNT_LINK_REQUIRED:
                raise
            jeton = await run_in_threadpool(
                liage_carte.emettre_jeton, identite.hubspot_user_id, identite.email
            )
            exc.details["url_liage"] = liage_carte.url_liage(jeton)
            raise

    if mode_mock_actif():
        # La signature et la liaison restent résolues ci-dessus : le mode mock ne court-circuite
        # que la résolution des droits auprès d'ETIC Members, jamais AUTH-03 (NFR-01).
        mock = principal_mock(request, origine="carte")
        if mock is not None:
            return Principal(
                membre_id=liaison.membre_id,
                email=mock.email,
                permissions=mock.permissions,
                is_superadmin=mock.is_superadmin,
                origine="carte",
                hubspot_user_id=identite.hubspot_user_id,
            )

    with mesurer(request, "droits"):
        permissions, is_superadmin = await resoudre_droits_carte(request, liaison.membre_id)
    return Principal(
        membre_id=liaison.membre_id,
        # L'e-mail n'est pas persisté (NFR-05) : il ne remonte pas de la liaison.
        email=None,
        permissions=permissions,
        is_superadmin=is_superadmin,
        origine="carte",
        hubspot_user_id=identite.hubspot_user_id,
    )


async def get_principal_carte_action(
    request: Request, principal: Annotated[Principal, Depends(get_principal_carte)]
) -> Principal:
    """Garde des **actions** de la carte : `get_principal_carte`, plus l'anti-rejeu (NFR-09).

    Toute route d'écriture de la carte passe par ici, et par elle seule : une requête signée ne
    déclenche une action non idempotente qu'une fois — génération d'un document, dépôt ou
    application d'un phasage, confirmation d'une rétribution. Présentée deux fois, la seconde
    reçoit `401` **sans effet**, la consignation précédant tout traitement métier.

    L'ordre est celui de la dépendance : signature, identité, liaison et droits d'abord
    (`get_principal_carte`), consignation ensuite. Une requête refusée avant — signature
    invalide, portail étranger, compte non lié — n'écrit donc rien, et ne peut pas servir à
    occuper l'empreinte d'une requête légitime.

    Les lectures gardent `get_principal_carte` : rejouer une lecture ne produit rien de plus
    qu'elle-même, et l'ouverture de la carte n'a pas à payer une écriture en base.
    """
    await run_in_threadpool(consigner_requete_non_rejouable, request)
    return principal


# --------------------------------------------------------------------------------------
# AUTH-02 — la garde unique
# --------------------------------------------------------------------------------------


def require_permission(code: str) -> Callable[..., Awaitable[Principal]]:
    """Dépendance de garde **unique** des routes de l'admin (AUTH-02), sur la session admin.

    Le `403` porte `details.required_permission` — le front branche sa logique dessus.
    `permissions: []` est un cas normal : tout membre actif peut se connecter, l'identité ne
    confère aucun droit en soi.
    """

    async def garde(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not principal.a_permission(code):
            raise forbidden(required_permission=code)
        return principal

    garde.__name__ = f"require_permission_{code.replace('.', '_')}"
    return garde


#: Principal d'une route de données de l'admin, réservée à `manage` (AUTH-08).
Gestion = Annotated[Principal, Depends(require_permission(PERMISSION_MANAGE))]
