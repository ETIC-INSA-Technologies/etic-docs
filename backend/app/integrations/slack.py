"""Client Slack — app « ETIC Docs » de l'espace de travail (INT-10, `INTEGRATIONS.md` §8).

Sert deux usages :

- le **canal des intervenants** d'une étude (HUB-14, `services/canal_intervenants.py`) — créer
  un canal public, le lire, le rejoindre, le retrouver par son nom, y inviter des membres
  retrouvés par leur e-mail. Personne n'en est retiré ;
- les **notifications de signature** (INT-12, `services/notifications_slack.py`) — un message
  dans le canal d'étude, le seul que l'app poste.

**Authentification** : le jeton de bot de l'app (`SLACK_BOT_TOKEN`, `xoxb-…`), porté par chaque
appel dans `Authorization: Bearer` et jamais par le client partagé, ni journalisé (NFR-02,
NFR-08). Absent, `client_slack` lève `SlackDesactiveError` : l'action n'est pas proposée.
Un bot ne peut pas inviter un compte invité de l'espace : les invitations passent, s'il est
configuré, par le jeton d'utilisateur d'un compte administrateur (`SLACK_USER_TOKEN`, `xoxp-…`,
`client_invitations`), qui rejoint le canal avant d'y inviter.

**Erreurs.** Slack répond `200` même quand il refuse : `{"ok": false, "error": "<code>"}`. Ce
refus devient une `IntegrationError(service="slack", code=<code>)`, non rejouée — un refus de
contrat ne guérit pas en le répétant. Un jeton refusé ou un droit manquant porte en plus un
`refus` rédigé (`502`) qui dit quoi corriger. Les `429` (avec `Retry-After`), `5xx`, délais et
erreurs réseau suivent la politique commune (`integrations/base.py`, `INTEGRATIONS.md` §0),
dans le budget d'un appel interactif.

**Rejeu** : les lectures, l'entrée du bot dans un canal et l'invitation sont rejouées — les
répéter ne change rien (`already_in_channel`). La **création** d'un canal ne l'est jamais
(`rejouable=False`) : son issue incertaine se lève en cherchant le canal par son nom. Un
**message** non plus : le rejouer après un succès silencieux le posterait deux fois.

**Données personnelles** (MET-18, NFR-05) : un e-mail n'est transmis qu'à `users.lookupByEmail`,
l'identifiant Slack rendu ne sert qu'à l'invitation ; ni l'un ni l'autre n'est journalisé ni
conservé.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Final

from app.core.config import get_settings
from app.core.errors import external_service_unavailable
from app.core.logging import HORS_JOURNAL_ERREURS, get_correlation_id
from app.integrations.base import (
    BUDGET_APPEL_INTERACTIF_SECONDES,
    SERVICE_SLACK,
    IntegrationError,
    appeler_json,
    client_http_partage,
    reponse_hors_contrat,
    signaler_acces_refuse,
)

logger = logging.getLogger(__name__)

#: Base de l'API Web de Slack : chaque méthode est un chemin (`/conversations.create`).
SLACK_API_BASE: Final[str] = "https://slack.com/api"

#: Taille d'une page de `conversations.list`, le maximum que Slack sert : la méthode est
#: limitée en débit (palier 2), autant lire le moins de pages possible.
TAILLE_PAGE_CANAUX: Final[int] = 1000

#: Plafond de pages lues pour retrouver un canal par son nom : 10 000 canaux publics. Au-delà,
#: la recherche s'arrête plutôt que de bloquer la requête de la carte.
PAGES_CANAUX_MAX: Final[int] = 10

#: Refus de Slack qui tiennent à l'app elle-même — jeton révoqué ou invalide, droit (scope)
#: manquant : un administrateur corrige l'installation, réessayer n'y change rien.
CODES_ACCES_REFUSE: Final[frozenset[str]] = frozenset(
    {
        "not_authed",
        "invalid_auth",
        "account_inactive",
        "token_revoked",
        "token_expired",
        "no_permission",
        "missing_scope",
        "not_allowed_token_type",
        "ekm_access_denied",
    }
)

MESSAGE_ACCES_REFUSE: Final[str] = (
    "Slack refuse l'accès à l'app « ETIC Docs » : son jeton n'est plus valide, ou il lui manque "
    "un droit. Un administrateur vérifie son installation dans l'espace de travail."
)

MESSAGE_ACCES_REFUSE_INVITATIONS: Final[str] = (
    "Slack refuse l'accès au compte qui invite au canal pour l'app « ETIC Docs » : son jeton "
    "n'est plus valide, ou il lui manque un droit. Un administrateur réinstalle l'app depuis ce "
    "compte."
)


def echapper(texte: str) -> str:
    """Échappe `&`, `<` et `>` d'un texte inséré dans un message : Slack les lirait comme une
    entité ou un lien (`<@U…>`, `<!channel>`)."""
    return texte.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class SlackDesactiveError(RuntimeError):
    """Aucun jeton de bot configuré (`SLACK_BOT_TOKEN` vide) : l'action n'est pas proposée."""


@dataclass(frozen=True, slots=True)
class CanalSlack:
    """Un canal Slack tel que `conversations.*` le décrit, réduit à ce que l'action lit."""

    id: str
    nom: str
    archive: bool = False
    #: Le bot de l'app est membre du canal.
    membre: bool = False


def _canal(brut: Any) -> CanalSlack:
    if not isinstance(brut, dict) or not isinstance(brut.get("id"), str) or not brut["id"]:
        raise reponse_hors_contrat(SERVICE_SLACK, "canal", "identifiant absent")
    return CanalSlack(
        id=brut["id"],
        nom=str(brut.get("name") or ""),
        archive=bool(brut.get("is_archived")),
        membre=bool(brut.get("is_member")),
    )


class SlackClient:
    """Accès à l'API Web de Slack avec le jeton de bot de l'app (INT-10).

    Connexions partagées (`client_http_partage`), sans en-tête d'authentification : le jeton
    voyage avec chaque appel. Une instance ne détient donc rien à libérer.
    """

    def __init__(self, *, token: str, message_acces_refuse: str = MESSAGE_ACCES_REFUSE) -> None:
        self._token = token
        self._message_acces_refuse = message_acces_refuse

    def _entetes(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def _appeler(
        self,
        methode_http: str,
        methode_api: str,
        *,
        rejouable: bool = True,
        **kw: Any,
    ) -> dict[str, Any]:
        """Appel authentifié ; `{"ok": false}` devient une `IntegrationError` de son code."""
        entetes = self._entetes()
        if "json" in kw:
            # Slack exige le jeu de caractères pour un corps JSON, sans quoi il l'ignore.
            entetes["Content-Type"] = "application/json; charset=utf-8"
        reponse = await appeler_json(
            client_http_partage(SLACK_API_BASE),
            methode_http,
            f"/{methode_api}",
            service=SERVICE_SLACK,
            rejouable=rejouable,
            budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
            headers=entetes,
            **kw,
        )
        if not isinstance(reponse, dict):
            raise reponse_hors_contrat(SERVICE_SLACK, methode_api, "objet JSON attendu")
        if reponse.get("ok") is True:
            return reponse
        code = str(reponse.get("error") or "unknown_error")
        # Le code de Slack et la méthode, rien d'autre : ni corps, ni argument (NFR-08). Hors du
        # journal des erreurs, comme `integrations.base._journaliser` : l'appelant l'y inscrit.
        logger.warning(
            "integration.erreur_client",
            extra={
                "service": SERVICE_SLACK,
                "correlation_id": get_correlation_id(),
                "methode": methode_api,
                "code": code,
                HORS_JOURNAL_ERREURS: True,
            },
        )
        # Un refus de l'app elle-même vaut `403`, comme chez tout tiers (`acces_refuse`) ; tout
        # autre refus garde le `200` de la réponse : net, il n'a rien créé (`issue_incertaine`).
        acces_refuse = code in CODES_ACCES_REFUSE
        erreur = IntegrationError(
            SERVICE_SLACK,
            code,
            f"Slack a refusé {methode_api} ({code}).",
            status=403 if acces_refuse else 200,
            # Le code d'erreur de Slack est son seul motif (`channel_not_found`, …).
            motif=code,
        )
        if acces_refuse:
            erreur.refus = external_service_unavailable(
                self._message_acces_refuse, service=SERVICE_SLACK, raison=code
            )
            signaler_acces_refuse(erreur)
        raise erreur

    # ------------------------------------------------------------------ canaux

    async def canal(self, canal_id: str) -> CanalSlack:
        """`conversations.info` d'un canal **public** — un canal supprimé ou privé est
        introuvable pour l'app (`channel_not_found`)."""
        reponse = await self._appeler("GET", "conversations.info", params={"channel": canal_id})
        return _canal(reponse.get("channel"))

    async def rejoindre(self, canal_id: str) -> None:
        """`conversations.join` — le titulaire du jeton (le bot, ou le compte qui invite) entre
        dans un canal **public**, sans effet s'il y est."""
        await self._appeler("POST", "conversations.join", json={"channel": canal_id})

    async def creer_canal(self, nom: str) -> CanalSlack:
        """`conversations.create` d'un canal **public**, dont le bot est membre. Jamais rejoué :
        une seconde tentative après un succès silencieux échouerait en `name_taken`."""
        reponse = await self._appeler(
            "POST",
            "conversations.create",
            rejouable=False,
            json={"name": nom, "is_private": False},
        )
        return _canal(reponse.get("channel"))

    async def chercher_canal_public(self, nom: str) -> CanalSlack | None:
        """Le canal public non archivé de ce nom, ou `None` — `conversations.list`, paginé."""
        params: dict[str, Any] = {
            "types": "public_channel",
            "exclude_archived": "true",
            "limit": TAILLE_PAGE_CANAUX,
        }
        for _ in range(PAGES_CANAUX_MAX):
            page = await self._appeler("GET", "conversations.list", params=params)
            for brut in page.get("channels") or []:
                if isinstance(brut, dict) and brut.get("name") == nom:
                    return _canal(brut)
            suite = (page.get("response_metadata") or {}).get("next_cursor")
            if not suite:
                return None
            params = {**params, "cursor": suite}
        logger.warning(
            "canal Slack cherché sans fin de liste",
            extra={"service": SERVICE_SLACK, "pages": PAGES_CANAUX_MAX},
        )
        return None

    async def inviter(self, canal_id: str, utilisateur_id: str) -> bool:
        """`conversations.invite` d'un membre ; `False` s'il y était déjà (`already_in_channel`).
        Tout autre refus est levé, pour être rapporté sous le nom de la personne."""
        try:
            await self._appeler(
                "POST", "conversations.invite", json={"channel": canal_id, "users": utilisateur_id}
            )
        except IntegrationError as erreur:
            if erreur.code == "already_in_channel":
                return False
            raise
        return True

    # ------------------------------------------------------------------ messages

    async def publier(self, canal_id: str, texte: str) -> None:
        """`chat.postMessage` d'un texte mrkdwn (un texte venu d'ailleurs passe par `echapper`)
        dans un canal dont le bot est membre, aperçus de liens désactivés. Jamais rejoué : une
        seconde tentative après un succès silencieux posterait deux fois. Hors du canal, Slack
        refuse `not_in_channel`."""
        await self._appeler(
            "POST",
            "chat.postMessage",
            rejouable=False,
            json={
                "channel": canal_id,
                "text": texte,
                "unfurl_links": False,
                "unfurl_media": False,
            },
        )

    # ------------------------------------------------------------------ membres

    async def domaines_email(self) -> tuple[str, ...]:
        """Domaines d'e-mail de l'espace de travail (`team.info`, `email_domain`, plusieurs
        séparés par des virgules), en minuscules ; vide si l'espace n'en déclare aucun."""
        reponse = await self._appeler("GET", "team.info")
        equipe = reponse.get("team")
        brut = equipe.get("email_domain") if isinstance(equipe, dict) else None
        if not isinstance(brut, str):
            return ()
        return tuple(dict.fromkeys(d.strip().casefold() for d in brut.split(",") if d.strip()))

    async def utilisateur_par_email(self, email: str) -> str | None:
        """Identifiant du membre actif de cet e-mail (`users.lookupByEmail`), ou `None` :
        inconnu de l'espace de travail (`users_not_found`), désactivé, ou robot."""
        try:
            reponse = await self._appeler("GET", "users.lookupByEmail", params={"email": email})
        except IntegrationError as erreur:
            if erreur.code == "users_not_found":
                return None
            raise
        utilisateur = reponse.get("user")
        if not isinstance(utilisateur, dict) or not isinstance(utilisateur.get("id"), str):
            return None
        if utilisateur.get("deleted") or utilisateur.get("is_bot"):
            return None
        return utilisateur["id"]


def client_slack() -> SlackClient:
    """Le client de l'app Slack, ou `SlackDesactiveError` sans jeton configuré — point d'entrée
    **unique**, comme `integrations.signature.fournisseur_signature`."""
    settings = get_settings()
    if not settings.slack_disponible:
        raise SlackDesactiveError("Canal Slack désactivé : SLACK_BOT_TOKEN n'est pas configuré.")
    return SlackClient(token=settings.SLACK_BOT_TOKEN.strip())


def client_invitations() -> SlackClient | None:
    """Le client du compte qui invite au canal des intervenants (`SLACK_USER_TOKEN`), ou `None`
    sans jeton d'utilisateur : le bot invite alors lui-même."""
    jeton = get_settings().SLACK_USER_TOKEN.strip()
    if not jeton:
        return None
    return SlackClient(token=jeton, message_acces_refuse=MESSAGE_ACCES_REFUSE_INVITATIONS)
