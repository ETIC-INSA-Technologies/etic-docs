"""Client de l'annuaire ETIC Members (AUTH-07) — **strictement** conforme à `DIRECTORY_API.md`.

Rien n'est inventé ici au-delà du contrat de référence `docs/etic-members/DIRECTORY_API.md` :
ETIC Members est l'unique source de vérité des identités (§6.2). Ce module ne duplique aucun
domaine d'ETIC Members — **aucune table miroir, aucune `DATABASE_URL`**, uniquement des `GET`
HTTPS sur `/api/ext/v1/directory` portant les deux en-têtes d'application.

**Authentification (AUTHENTICATION.md §2.2)** : `X-Application-Code` / `X-Application-Secret` sur
chaque appel, serveur-à-serveur. Le secret ne quitte jamais le backend (NFR-02) et n'est jamais
journalisé (NFR-08). Lecture seule : l'annuaire n'expose aucune écriture.

**Scopes à rattacher à l'application `eticdocs` côté ETIC Members** (admin → onglet permissions) :

- `eticmembers.directory.read` — socle : `id`, `first_name`, `last_name`, `display_name`,
  `gender`, `status`, `account_type`, `role`, `position`, `pole`, `mandate_year`, `slack_id`,
  `hubspot_id`. C'est tout ce qu'exige AUTH-07 (dirigeants) et le lookup inverse `hubspot_id`.
- `eticmembers.directory.contact` — `email`, `phone`. Nécessaire au **seul** rapprochement par
  email d'AUTH-04. Le contact reste **opt-in** : sans `fields=` explicite, l'API ne sert jamais
  ces champs, même scope détenu (§2 du contrat).

**Minimisation (NFR-05, §4 « bonnes pratiques »)** : chaque méthode demande le minimum de champs
via `fields=`. Moins de données transférées, moins de scope requis, moins de traces dans l'audit
d'ETIC Members — ces lectures sont **rate-limitées et journalisées** côté ETIC Members.

⚠️ **« dirigeants » ≠ « tout le CA »** (§3.1 du contrat) : `officiers()` ne couvre que les trois
postes du bureau (président, secrétaire général, trésorier). Le Conseil d'administration compte
une catégorie de plus (`board`) ; pour l'ensemble du CA, passer par
`membres(position_category="board")` — une seule valeur par appel.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Final, Self

from app.integrations.base import (
    SERVICE_ANNUAIRE,
    IntegrationError,
    appeler_json,
    client_http,
    parametre_configuration,
)

CHEMIN_ANNUAIRE: Final[str] = "/api/ext/v1/directory"

#: Cache court des dirigeants : ils changent une fois par mandat, les lectures sont rate-limitées
#: et journalisées côté ETIC Members (§4). 5 minutes bornent la fraîcheur sans marteler l'API.
TTL_CACHE_OFFICIERS_SECONDES: Final[float] = 300.0

#: Champs des dirigeants (AUTH-07). `gender` sert aux accords en français à la génération (Lot 2 :
#: « le président » / « la présidente »). Aucun champ de contact : pas de scope contact requis.
CHAMPS_OFFICIERS: Final[tuple[str, ...]] = (
    "id",
    "first_name",
    "last_name",
    "display_name",
    "gender",
    "position",
)

#: Champs du rapprochement AUTH-04 par identifiant HubSpot — scope `directory.read` seul.
CHAMPS_RAPPROCHEMENT: Final[tuple[str, ...]] = ("id", "first_name", "last_name", "hubspot_id")

#: Champs du rapprochement AUTH-04 par email — exige le scope `directory.contact`.
CHAMPS_RAPPROCHEMENT_EMAIL: Final[tuple[str, ...]] = ("id", "email")


@dataclass(frozen=True, slots=True)
class Officiers:
    """Les **trois** sièges servis par `GET /directory/officers` (§3.1 du contrat).

    Un siège vacant vaut `None` : c'est une valeur **normale**, pas une erreur (AUTH-07). Les
    membres sont restitués tels que l'API les met en forme selon `fields=`.
    """

    president: dict[str, Any] | None = None
    secretary_general: dict[str, Any] | None = None
    treasurer: dict[str, Any] | None = None
    mandate_year: Any | None = None


@dataclass(frozen=True, slots=True)
class PageMembres:
    """Enveloppe `Paginated` de `GET /directory/members` (§3.2 du contrat)."""

    items: tuple[dict[str, Any], ...] = ()
    total: int = 0
    limit: int = 0
    offset: int = 0
    _brut: dict[str, Any] = field(default_factory=dict, repr=False)


#: Cache module (et non instance) : le client est souvent recréé par requête, un cache d'instance
#: ne servirait jamais. Clé = (base_url, code application, champs, année de mandat).
_CACHE_OFFICIERS: dict[tuple[str, str, str, str], tuple[float, Officiers]] = {}


def vider_cache_officiers() -> None:
    """Purge le cache des dirigeants — à appeler entre deux tests (`ARCHITECTURE.md` §11)."""
    _CACHE_OFFICIERS.clear()


class AnnuaireClient:
    """Lecture de l'annuaire ETIC Members (AUTH-07).

    Machine à machine : aucun jeton utilisateur n'intervient ici, seuls les identifiants
    d'application (`AUTHENTICATION.md` §2.2).
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        code_application: str | None = None,
        secret_application: str | None = None,
        ttl_cache: float = TTL_CACHE_OFFICIERS_SECONDES,
    ) -> None:
        self._base_url = base_url or str(
            parametre_configuration("ETIC_MEMBERS_API", "https://auth.etic-insa.com")
        )
        self._code = code_application or str(parametre_configuration("ETIC_APP_CODE", "") or "")
        self._secret = secret_application or str(
            parametre_configuration("ETIC_APP_SECRET", "") or ""
        )
        self._ttl = float(ttl_cache)
        self._client = client_http(
            self._base_url,
            headers={
                "X-Application-Code": self._code,
                "X-Application-Secret": self._secret,
            },
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ dirigeants

    async def officiers(
        self,
        *,
        champs: tuple[str, ...] = CHAMPS_OFFICIERS,
        mandate_year: str | int | None = None,
    ) -> Officiers:
        """Président, secrétaire général et trésorier en poste (AUTH-07), avec cache court.

        Renvoie **exactement trois sièges**, chacun membre ou `None` s'il est vacant. Voir
        l'avertissement du module : ce n'est pas « tout le CA ».
        """
        cle = (self._base_url, self._code, ",".join(champs), str(mandate_year or "current"))
        entree = _CACHE_OFFICIERS.get(cle)
        maintenant = time.monotonic()
        if entree and maintenant - entree[0] < self._ttl:
            return entree[1]

        params: dict[str, Any] = {"fields": ",".join(champs)}
        if mandate_year is not None:
            params["mandate_year"] = str(mandate_year)
        brut = await self._get("/officers", params)

        officiers = Officiers(
            president=brut.get("president"),
            secretary_general=brut.get("secretary_general"),
            treasurer=brut.get("treasurer"),
            mandate_year=brut.get("mandate_year"),
        )
        _CACHE_OFFICIERS[cle] = (maintenant, officiers)
        return officiers

    # ------------------------------------------------------------------ membres

    async def membres(
        self,
        *,
        champs: tuple[str, ...] = CHAMPS_RAPPROCHEMENT,
        status: str | None = None,
        account_type: str | None = None,
        pole: str | None = None,
        position_category: str | None = None,
        position_code: str | None = None,
        group: str | None = None,
        mandate_year: str | int | None = None,
        slack_id: str | None = None,
        hubspot_id: str | None = None,
        search: str | None = None,
        sort_by: str | None = None,
        sort_dir: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PageMembres:
        """Liste paginée et filtrable de membres (§3.2 du contrat).

        Les filtres reprennent **exactement** ceux du document, sans en inventer d'autres. Les
        champs demandés par défaut sont ceux du rapprochement (AUTH-04) : demander plus, c'est
        exiger plus de scope et journaliser plus de données côté ETIC Members (NFR-05).
        """
        params: dict[str, Any] = {
            "fields": ",".join(champs),
            "status": status,
            "account_type": account_type,
            "pole": pole,
            "position_category": position_category,
            "position_code": position_code,
            "group": group,
            "mandate_year": None if mandate_year is None else str(mandate_year),
            "slack_id": slack_id,
            "hubspot_id": hubspot_id,
            "search": search,
            "sort_by": sort_by,
            "sort_dir": sort_dir,
            "limit": limit,
            "offset": offset,
        }
        brut = await self._get("/members", {c: v for c, v in params.items() if v is not None})
        items = brut.get("items") or []
        if not isinstance(items, list) or not all(isinstance(m, dict) for m in items):
            raise _hors_contrat("/members", "`items` n'est pas une liste d'objets")
        return PageMembres(
            items=tuple(items),
            total=int(brut.get("total") or 0),
            limit=int(brut.get("limit") or limit),
            offset=int(brut.get("offset") or offset),
            _brut=brut,
        )

    async def membre(
        self,
        membre_id: str,
        *,
        champs: tuple[str, ...] = CHAMPS_RAPPROCHEMENT,
        mandate_year: str | int | None = None,
    ) -> dict[str, Any] | None:
        """Un membre par son identifiant (§3.3) — typiquement le `member_id` de l'introspection SSO.

        Renvoie `None` si l'annuaire ne connaît pas l'identifiant (`404`) : c'est une réponse
        exploitable, pas une panne de service.
        """
        params: dict[str, Any] = {"fields": ",".join(champs)}
        if mandate_year is not None:
            params["mandate_year"] = str(mandate_year)
        try:
            return await self._get(f"/members/{membre_id}", params)
        except IntegrationError as exc:
            if exc.status == 404:
                return None
            raise

    # ------------------------------------------------------------------ rapprochement AUTH-04
    #
    # `status="all"` dans les deux recherches ci-dessous : un membre **désactivé** ou **ancien**
    # est retrouvé et peut donc être lié. C'est délibéré, et c'est la contrepartie d'AUTH-06 :
    # le refus se prononce à la résolution des droits (`account_disabled`, `account_alumni`),
    # qui sait dire *pourquoi* l'accès est refusé. Filtrer ici renverrait « aucun compte
    # correspondant » à un ancien membre — un message faux, qui l'enverrait demander un liage
    # impossible au lieu de comprendre que son compte n'est plus actif.

    async def chercher_par_hubspot_id(self, hubspot_id: str) -> dict[str, Any] | None:
        """Lookup inverse par identifiant HubSpot (AUTH-04) — **sans** scope contact.

        À privilégier sur la recherche par email : c'est une correspondance exacte, elle ne lit
        aucune donnée de contact et elle est insensible aux emails discordants (§14.2).
        """
        page = await self.membres(
            champs=CHAMPS_RAPPROCHEMENT, hubspot_id=hubspot_id, status="all", limit=2
        )
        return page.items[0] if len(page.items) == 1 else None

    async def chercher_par_email(self, email: str) -> dict[str, Any] | None:
        """Rapprochement par email (AUTH-04) — exige le scope `eticmembers.directory.contact`.

        `search` est une recherche **textuelle** (et ne couvre l'email qu'avec le scope contact) :
        on re-vérifie donc l'égalité stricte côté satellite. Rapprocher sur une correspondance
        approximative lierait un compte HubSpot au mauvais membre.

        L'email n'est **jamais persisté** par ETIC Docs : il ne sert qu'à cette résolution
        (`ARCHITECTURE.md` §10, NFR-05).
        """
        cible = email.strip().lower()
        if not cible:
            return None
        page = await self.membres(
            champs=CHAMPS_RAPPROCHEMENT_EMAIL, search=cible, status="all", limit=10
        )
        correspondances = [
            membre
            for membre in page.items
            if str(membre.get("email") or "").strip().lower() == cible
        ]
        return correspondances[0] if len(correspondances) == 1 else None

    # ------------------------------------------------------------------ référentiels

    async def reference(self) -> dict[str, Any]:
        """Vocabulaires contrôlés des filtres (§3.4) : pôles, postes, catégories, statuts."""
        return await self._get("/reference", {})

    # ------------------------------------------------------------------ interne

    async def _get(self, chemin: str, params: dict[str, Any]) -> dict[str, Any]:
        """Appel annuaire avec traduction des erreurs documentées au §4 du contrat.

        `429 + Retry-After` et les `5xx` sont rejoués par `appeler_json` ; les `401`/`403`/`422`
        ne le sont **jamais** : ce sont des défauts de configuration ou de requête, qu'un rejeu
        ne corrigerait pas et qui doivent remonter tels quels à l'exploitant.

        Toute route de l'annuaire répond par un **objet** JSON (§3 du contrat). Un autre corps
        (liste, chaîne, corps vide) est une réponse hors contrat : `invalid_response`, traitée
        comme une indisponibilité (NFR-06), et non un `AttributeError` qui répondrait `500`.
        """
        try:
            brut = await appeler_json(
                self._client,
                "GET",
                f"{CHEMIN_ANNUAIRE}{chemin}",
                service=SERVICE_ANNUAIRE,
                params=params,
            )
        except IntegrationError as exc:
            raise _preciser(exc, chemin) from exc
        if not isinstance(brut, dict):
            raise _hors_contrat(chemin, f"objet JSON attendu, {type(brut).__name__} reçu")
        return brut


def _hors_contrat(chemin: str, raison: str) -> IntegrationError:
    """Réponse annuaire lisible mais hors contrat — message pour les journaux seulement."""
    return IntegrationError(
        SERVICE_ANNUAIRE,
        "invalid_response",
        f"Réponse hors contrat (annuaire {chemin}) : {raison}.",
    )


_MESSAGES_ANNUAIRE: Final[dict[int, str]] = {
    401: (
        "Identifiants d'application ETIC Members absents ou invalides "
        "(X-Application-Code / X-Application-Secret)."
    ),
    403: (
        "Application révoquée ou scope annuaire manquant (eticmembers.directory.read / .contact)."
    ),
    422: "Champ ou filtre d'annuaire invalide : voir DIRECTORY_API.md §2 et §3.2.",
}


def _preciser(exc: IntegrationError, chemin: str) -> IntegrationError:
    """Enrichit le message d'une erreur annuaire sans changer son code machine (§4 du contrat)."""
    message = _MESSAGES_ANNUAIRE.get(exc.status or 0)
    if message is None:
        return exc
    return IntegrationError(
        exc.service,
        exc.code,
        f"{message} (annuaire {chemin})",
        exc.status,
        exc.details,
        exc.message_amont,
    )
