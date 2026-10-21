"""Gardes FastAPI d'ETIC Docs (AUTH-01 à AUTH-06).

`require_permission` est la **dépendance de garde unique** des routes de l'admin, qu'elle
authentifie par la session (`get_principal`) : aucune n'y est protégée « à la main » dans un
handler. Les routes de la carte (`api/v1/carte.py`) ont leur propre garde, `get_principal_carte`
— qui porte la vérification de signature —, et contrôlent la permission par
`_exiger(principal, …)` en tête de handler. Les deux formes sont contrôlées structurellement
(`tests/test_auth_admin.py`). **Le serveur fait autorité, toujours** — les gardes côté
interface sont cosmétiques.

Deux origines d'identité, une seule notion de droits :

- `admin` — session du satellite ouverte par le SSO ETIC Members, validée par **introspection
  à chaque requête** (la révocation passe par là, pas par `exp`) et prolongée par le jeton de
  rafraîchissement, serveur-à-serveur, sans renvoyer l'utilisateur vers `/authorize`.
- `carte` — requête `hubspot.fetch()` signée, dont l'**identité** vient de la signature et de
  la liaison de compte (AUTH-04/05), et les **droits** de `/authz/permissions` (AUTH-06).
  Les deux sont distincts : cette route ne dit pas qui parle, seulement ce que peut le membre.

Aucune permission n'est stockée en base : elles sont résolues auprès d'ETIC Members, unique
source de vérité (NFR-05).

**Boucle d'événements.** Les gardes attendent ETIC Members (`await`) : elles restent `async`,
et tout accès base — SQLAlchemy est synchrone — y passe par `run_in_threadpool`. Exécuté sur la
boucle, chaque aller-retour PostgreSQL de l'authentification bloquerait toutes les requêtes du
processus (un seul worker uvicorn). La session admin est lue par la `SessionDb` de la requête :
une connexion par requête, pas deux. Seules les écritures qui doivent survivre à un rollback de
la requête (rafraîchissement, suppression de session) gardent leur propre transaction.
"""

from __future__ import annotations

import asyncio
import logging
import weakref
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Final, Literal

from fastapi import Depends
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from app.core import limitation_debit
from app.core.chronometrage import mesurer
from app.core.config import get_settings
from app.core.constants import IMPLICATIONS_PERMISSIONS, PERMISSION_MANAGE
from app.core.db import SessionDb
from app.core.errors import (
    CODE_ACCOUNT_ALUMNI,
    CODE_ACCOUNT_DISABLED,
    CODE_ACCOUNT_LINK_REQUIRED,
    CODE_UNAUTHENTICATED,
    AppError,
    forbidden,
    unauthenticated,
)

from . import liage_carte
from . import session as session_satellite
from .etic_members import (
    STATUT_ACTIF,
    STATUT_ALUMNI,
    STATUT_DESACTIVE,
    EticMembersClient,
    Introspection,
)
from .hubspot_signature import (
    consigner_requete_non_rejouable,
    extraire_identite_hubspot,
    verifier_requete_carte,
)
from .liaison import resoudre_liaison
from .session import SessionOuverte

logger = logging.getLogger(__name__)

MESSAGE_SESSION_EXPIREE: Final = "Votre session a expiré. Reconnectez-vous."
MESSAGE_COMPTE_DESACTIVE: Final = (
    "Votre compte ETIC Members est désactivé. Contactez un administrateur."
)
MESSAGE_COMPTE_ALUMNI: Final = (
    "Votre compte ETIC Members est celui d'un ancien membre : l'accès aux études d'ETIC "
    "n'est plus ouvert."
)

#: En-têtes du mode `AUTH_MODE=mock` — **impossible hors `dev`** (`mode_mock_actif`).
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
    passer par le `lifespan`, par exemple). Il ne désactive jamais la vérification de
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
        bouton qui fonctionnerait.
        """
        implicites = (
            implique
            for code in self.permissions
            for implique in IMPLICATIONS_PERMISSIONS.get(code, frozenset())
        )
        return self.permissions.union(implicites)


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
# Mode mock — tests et poste de développement uniquement, impossible hors `dev` (NFR-01)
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
# Statut du membre — une seule règle pour les deux surfaces
# --------------------------------------------------------------------------------------


def verifier_statut_membre(statut: str | None) -> None:
    """Refuse tout membre qui n'est pas `active` (`ARCHITECTURE.md` §5.2, décision « statut »).

    - `disabled` → `account_disabled` (403) : message « compte désactivé », pas une panne.
    - `alumni` → `account_alumni` (403) : le contrat laisse la décision au satellite, et ETIC
      Docs refuse — un ancien membre n'a pas vocation à agir sur les études d'ETIC. Code
      distinct de `disabled`, parce que le message à afficher n'est pas le même.
    - tout autre statut, ou aucun → refus : un statut inconnu ne vaut pas « actif ».

    Appliquée à la carte (`/authz/permissions`) **et** à l'admin (introspection) : ETIC Members
    rend un jeton actif à un `alumni`, et une règle tenue d'un seul côté ouvrait à un ancien
    membre l'admin web qu'on lui refusait dans HubSpot.
    """
    if statut == STATUT_ACTIF:
        return
    if statut == STATUT_DESACTIVE:
        raise AppError(
            CODE_ACCOUNT_DISABLED,
            MESSAGE_COMPTE_DESACTIVE,
            http_status=403,
            details={"statut": statut},
        )
    if statut == STATUT_ALUMNI:
        raise AppError(
            CODE_ACCOUNT_ALUMNI,
            MESSAGE_COMPTE_ALUMNI,
            http_status=403,
            details={"statut": statut},
        )
    # Une évolution d'ETIC Members se voit dans les logs, pas dans des droits supposés.
    logger.error(
        "statut de membre hors contrat",
        extra={"service": "etic_members", "statut": statut},
    )
    raise forbidden(raison="statut_inconnu")


# --------------------------------------------------------------------------------------
# AUTH-01 — session admin
# --------------------------------------------------------------------------------------

#: Un verrou par session serveur, le temps d'un rafraîchissement. Références faibles : un verrou
#: disparaît dès que plus aucune requête ne l'attend, la table ne grossit pas. Le processus est
#: unique (un seul worker uvicorn, `backend/Dockerfile`) : un verrou mémoire suffit.
_verrous_rafraichissement: weakref.WeakValueDictionary[str, asyncio.Lock] = (
    weakref.WeakValueDictionary()
)


def _verrou_rafraichissement(cle_hash: str) -> asyncio.Lock:
    verrou = _verrous_rafraichissement.get(cle_hash)
    if verrou is None:
        verrou = asyncio.Lock()
        _verrous_rafraichissement[cle_hash] = verrou
    return verrou


async def _session_fermee(request: Request, session: SessionOuverte, *, raison: str) -> AppError:
    """Supprime la session serveur et le cookie ; rend le `401` qui renvoie vers `/authorize`."""
    await run_in_threadpool(session_satellite.supprimer_session, session.cle_hash)
    session_satellite.purger_session(request)
    return unauthenticated(MESSAGE_SESSION_EXPIREE, raison=raison, action="relancer_authorize")


async def _rafraichir(
    request: Request, session: SessionOuverte, client: EticMembersClient
) -> SessionOuverte:
    """Rafraîchit **une seule fois**, sous verrou, les jetons d'une session (§3.8).

    Deux requêtes concurrentes d'un même onglet arrivent souvent ensemble au moment où le jeton
    échoit. La première rafraîchit ; la seconde, qui attendait le verrou, relit la session et y
    trouve un jeton de rafraîchissement différent de celui qu'elle détenait : elle repart avec
    les nouveaux jetons, sans présenter à ETIC Members un jeton déjà consommé — ce qu'il
    traiterait comme un vol, en révoquant toute la chaîne.
    """
    async with _verrou_rafraichissement(session.cle_hash):
        actuelle = await run_in_threadpool(session_satellite.relire_session, session.cle_hash)
        if actuelle is None:
            session_satellite.purger_session(request)
            raise unauthenticated(
                MESSAGE_SESSION_EXPIREE, raison="session_absente", action="relancer_authorize"
            )
        if actuelle.jeton_rafraichissement != session.jeton_rafraichissement:
            return actuelle

        try:
            jeton = await client.rafraichir(actuelle.jeton_rafraichissement)
        except AppError as erreur:
            if erreur.code == CODE_UNAUTHENTICATED:
                # `invalid_grant` : chaîne révoquée, membre désactivé ou déconnecté d'ETIC Members.
                raise await _session_fermee(
                    request, actuelle, raison="rafraichissement_refuse"
                ) from None
            raise

        if jeton.member.id != actuelle.membre_id:
            # Hors contrat : un rafraîchissement ne change pas de membre. On n'en devine rien.
            logger.error(
                "rafraîchissement rendu pour un autre membre", extra={"service": "etic_members"}
            )
            raise await _session_fermee(request, actuelle, raison="rafraichissement_incoherent")

        nouvelle = await run_in_threadpool(
            session_satellite.enregistrer_rafraichissement, actuelle, jeton
        )
        client.oublier_jeton(actuelle.jeton_acces)
        return nouvelle


async def get_principal(request: Request, db: SessionDb) -> Principal:
    """Résout le principal depuis la session admin, par **introspection** (AUTH-01).

    Séquence :
    1. session serveur désignée par le cookie — absente : `401` ; échue : révoquée, `401` ;
    2. jeton d'accès proche de son échéance : **rafraîchi** d'abord, de façon proactive ;
    3. introspection (cache 30 s). `{"active": false}` : un rafraîchissement est tenté, s'il ne
       vient pas d'avoir lieu, puis une seconde introspection (§7) ; sinon la session est fermée
       et le `401` renvoie le front vers `/authorize` ;
    4. statut du membre : seul `active` passe (`verifier_statut_membre`).
    """
    if mode_mock_actif():
        mock = _principal_mock(request, origine="admin")
        if mock is not None:
            return mock

    session = await run_in_threadpool(session_satellite.lire_session, request, db)
    if session is None:
        raise unauthenticated(raison="session_absente")

    client = EticMembersClient()
    if session.echue:
        await session_satellite.fermer_session(request, session, client)
        raise unauthenticated(
            MESSAGE_SESSION_EXPIREE, raison="session_echue", action="relancer_authorize"
        )

    rafraichie = False
    if session.a_rafraichir:
        try:
            session = await _rafraichir(request, session, client)
            rafraichie = True
        except AppError as erreur:
            # ETIC Members injoignable alors que le jeton vit encore : la marge de 5 min sert
            # précisément à ne pas couper l'utilisateur. La requête suivante retentera.
            if erreur.http_status != 502 or session.acces_expire:
                raise
            logger.warning("rafraîchissement proactif reporté", extra={"service": "etic_members"})

    introspection = await client.introspecter(session.jeton_acces)
    if not introspection.active and not rafraichie:
        session = await _rafraichir(request, session, client)
        introspection = await client.introspecter(session.jeton_acces)

    if not introspection.active:
        raise await _session_fermee(request, session, raison="token_inactif")

    verifier_statut_membre(introspection.status)
    return _principal_depuis_introspection(introspection)


# --------------------------------------------------------------------------------------
# AUTH-03 à AUTH-06 — carte HubSpot
# --------------------------------------------------------------------------------------


async def resoudre_droits_carte(membre_id: str) -> tuple[frozenset[str], bool]:
    """Droits ETIC Members applicables à une requête de carte (AUTH-06) — **point unique**.

    Une requête de carte ne porte aucun jeton utilisateur : elle est signée par HubSpot, et
    c'est la liaison de compte qui donne le `membre_id`. Les droits viennent donc de
    `GET /api/ext/v1/authz/permissions` (`AUTHENTICATION.md` §4), qui ne demande que les deux
    en-têtes d'application. Il n'y a **qu'un seul chemin** : il n'existe pas de requête de
    carte porteuse d'un jeton, et le jeton obtenu au liage n'est pas conservé — le jeton de
    rafraîchissement sert à continuer la session d'un utilisateur, pas à lire ses droits en
    son absence (§0, §4).

    Séparation à ne pas perdre de vue : cette route **n'authentifie personne**. L'identité
    vient de la signature HubSpot et de la liaison ; les droits viennent d'ici. Les deux sont
    distincts (`ARCHITECTURE.md` §5).

    Le `status` fait partie du contrat, ce qui évite un second appel : le rapprochement
    automatique interroge l'annuaire avec `status="all"` (`integrations/annuaire.py`), donc un
    membre `disabled` ou `alumni` **peut** se retrouver lié — il est refusé ici, à sa première
    requête, avec un code d'erreur que la carte sait afficher (`verifier_statut_membre`).

    Aucun repli permissif : une panne sort en `502` (levé par le client), jamais en droits
    vides — « service indisponible » et « aucun droit » ne doivent pas se confondre.
    """
    droits = await EticMembersClient().droits_membre(membre_id)
    verifier_statut_membre(droits.status)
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
    with mesurer(request, "signature"):
        await verifier_requete_carte(request)
        # Le plafond global de la carte ne compte que les requêtes signées : un anonyme ne peut
        # plus le saturer (`core/limitation_debit.py`, audit M1). Le plafond par IP est passé.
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
        mock = _principal_mock(request, origine="carte")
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
