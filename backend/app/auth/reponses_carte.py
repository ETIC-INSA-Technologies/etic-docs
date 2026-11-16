"""Réponse en échec d'une action de la carte, rendue telle quelle à son rejeu par HubSpot (NFR-09).

Le proxy `hubspot.fetch()` retente toute réponse 5xx, en représentant **la même** requête signée
(`hubspot-card/README.md`, limites de `hubspot.fetch()`). L'anti-rejeu
(`auth/hubspot_signature.py`) refuserait cette seconde présentation en `401` « déjà prise en
compte », et c'est ce refus que la carte afficherait à la place de la panne d'origine :
l'utilisateur lirait qu'une action en échec a abouti.

La réponse ≥ 500 d'une action consignée est donc retenue quelques minutes, dans la mémoire du
processus (un seul processus : `backend/Dockerfile`), sous l'empreinte de sa signature ; le rejeu
la reçoit à l'identique, sans rien déclencher. Une réponse 2xx ou 4xx n'est pas retenue :
HubSpot ne la retente pas, et un rejeu reste refusé. Un redémarrage entre les deux
présentations fait retomber sur ce refus, sans rien rejouer.

Rien de personnel n'est retenu au-delà de ce que la réponse portait déjà : son statut, son type
de contenu et son corps — un message d'erreur —, jamais la requête.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.chronometrage import PREFIXE_CARTE
from app.integrations.base import CacheCourt

#: Clé de `request.state` où la garde d'action pose l'empreinte de la requête qu'elle consigne.
CLE_EMPREINTE_ACTION: Final = "empreinte_action_carte"

#: HubSpot retente dans la seconde ; la tolérance de la signature (5 minutes) borne de toute
#: façon la durée pendant laquelle la même requête peut être représentée.
DUREE_RETENUE_SECONDES: Final = 300.0

#: Un corps d'erreur fait quelques centaines d'octets ; au-delà, rien n'est retenu.
TAILLE_MAX_CORPS: Final = 64 * 1024


@dataclass(frozen=True)
class ReponseRetenue:
    statut: int
    corps: bytes
    type_contenu: str | None


_retenues: CacheCourt[ReponseRetenue] = CacheCourt()


def vider_reponses_retenues() -> None:
    """Purge les réponses retenues — à appeler entre deux tests (`ARCHITECTURE.md` §11)."""
    _retenues.vider()


def retenue(empreinte: str) -> ReponseRetenue | None:
    """La réponse en échec retenue pour la requête d'empreinte `empreinte`, si elle l'est."""
    return _retenues.lire(empreinte)


class ReponseRejouee(Exception):  # noqa: N818 - ce n'est pas une erreur : un rejeu servi
    """Levée par la garde d'action quand la requête rejouée a une réponse retenue."""

    def __init__(self, reponse: ReponseRetenue) -> None:
        super().__init__("réponse retenue rendue au rejeu de HubSpot")
        self.reponse = reponse


class RetenueReponsesCarteMiddleware:
    """Retient la réponse ≥ 500 d'une action de la carte consignée par la garde d'action.

    Placé autour du filet d'exceptions (`core/errors.py`) : il voit aussi le `500` d'une
    exception non gérée. Le corps est retenu tel que le routeur l'émet, sans le relevé que le
    chronométrage y ajoute plus loin : le rejeu reçoit le sien.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith(PREFIXE_CARTE):
            await self.app(scope, receive, send)
            return

        statut = 0
        type_contenu: str | None = None
        corps = bytearray()

        async def envoyer(message: Message) -> None:
            nonlocal statut, type_contenu
            if message["type"] == "http.response.start":
                statut = message["status"]
                entetes = message.get("headers", [])
                type_contenu = next(
                    (v.decode("latin-1") for n, v in entetes if n == b"content-type"), None
                )
            elif message["type"] == "http.response.body" and statut >= 500:
                corps.extend(message.get("body", b""))
                empreinte = scope.get("state", {}).get(CLE_EMPREINTE_ACTION)
                fini = not message.get("more_body", False)
                if fini and empreinte is not None and len(corps) <= TAILLE_MAX_CORPS:
                    _retenues.ecrire(
                        empreinte,
                        ReponseRetenue(statut, bytes(corps), type_contenu),
                        DUREE_RETENUE_SECONDES,
                    )
            await send(message)

        await self.app(scope, receive, envoyer)
