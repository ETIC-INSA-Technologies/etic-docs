"""Client de l'annuaire ETIC Members (AUTH-07) — **strictement** conforme à `DIRECTORY_API.md`.

Rien n'est inventé ici au-delà du contrat de référence `docs/etic-members/DIRECTORY_API.md` :
ETIC Members est l'unique source de vérité des identités (§6.2). Ce module ne duplique aucun
domaine d'ETIC Members — **aucune table miroir, aucune `DATABASE_URL`**, uniquement des `GET`
HTTPS sur `/api/ext/v1/directory` portant les deux en-têtes d'application.

**Authentification (AUTHENTICATION.md §2.2)** : `X-Application-Code` / `X-Application-Secret` sur
chaque appel, serveur-à-serveur. Le secret ne quitte jamais le backend (NFR-02) et n'est jamais
journalisé (NFR-08). Lecture seule, à une exception près : l'identifiant HubSpot que le membre
inscrit sur sa propre fiche en confirmant le liage de la carte (`inscrire_hubspot_id`, AUTH-05).

**Scopes à rattacher à l'application `eticdocs` côté ETIC Members** (admin → onglet permissions) :

- `eticmembers.directory.read` — socle : `id`, `first_name`, `last_name`, `display_name`,
  `gender`, `status`, `account_type`, `role`, `position`, `pole`, `mandate_year`, `slack_id`,
  `hubspot_id`. C'est tout ce qu'exige AUTH-07 (dirigeants) et le lookup inverse `hubspot_id`.
- `eticmembers.directory.contact` — `email`, `phone`. **Requis** par les contacts ETIC de la
  génération (GEN-19, `CHAMPS_CONTACT_ETIC`) et par les coordonnées du président (`officiers`
  avec ces champs, qui ne demande alors que le siège du président, `seats=president`), et par
  eux seuls : le rapprochement de compte (AUTH-04) ne lit aucune donnée de contact, l'email
  n'y étant plus un critère.
- `eticmembers.directory.photo` — `has_photo` (`a_une_photo`) et la photo elle-même (`photo`).
  **Requis** par les seuls templates qui portent la photo d'un contact ETIC ou du président
  (GEN-19) : sans elle, rien ne la demande.

**Minimisation (NFR-05, §4 « bonnes pratiques »)** : chaque méthode demande le minimum de champs
via `fields=`. Moins de données transférées, moins de scope requis, moins de traces dans l'audit
d'ETIC Members — ces lectures sont **rate-limitées et journalisées** côté ETIC Members.

⚠️ **« dirigeants » ≠ « tout le CA »** (§3.1 du contrat) : `officiers()` ne couvre que les trois
postes du bureau (président, secrétaire général, trésorier). Le Conseil d'administration compte
une catégorie de plus (`board`) ; pour l'ensemble du CA, passer par
`membres(position_category="board")` — une seule valeur par appel.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import quote
from uuid import UUID

import httpx

from app.core.config import get_settings
from app.integrations.base import (
    BUDGET_APPEL_INTERACTIF_SECONDES,
    EN_TETE_CODE_APPLICATION,
    EN_TETE_SECRET_APPLICATION,
    SERVICE_ANNUAIRE,
    STATUTS_ACCES_REFUSE,
    CacheCourt,
    IntegrationError,
    appeler_json,
    client_http_partage,
    reponse_hors_contrat,
    signaler_acces_refuse,
)

logger = logging.getLogger(__name__)

CHEMIN_ANNUAIRE: Final[str] = "/api/ext/v1/directory"
#: Fiche du membre connecté (`AUTHENTICATION.md` §3.10) : seule écriture, son `hubspot_id`.
CHEMIN_ME: Final[str] = "/api/ext/v1/me"

#: Cache court des dirigeants : ils changent une fois par mandat, les lectures sont rate-limitées
#: et journalisées côté ETIC Members (§4). 5 minutes bornent la fraîcheur sans marteler l'API.
TTL_CACHE_OFFICIERS_SECONDES: Final[float] = 300.0

#: Champs des dirigeants (AUTH-07). `gender` donne leur civilité à la génération
#: (`president.civilite`). Aucun champ de contact : pas de scope contact requis.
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

#: Champs d'un **contact ETIC** de la génération (GEN-19) : ce que le document imprime — nom,
#: civilité (`gender`), poste, e-mail et téléphone. `email` et `phone` exigent le scope
#: `directory.contact` ; sans lui, l'annuaire répond `403` (jamais d'omission silencieuse,
#: `DIRECTORY_API.md` §2).
CHAMPS_CONTACT_ETIC: Final[tuple[str, ...]] = (
    "id",
    "first_name",
    "last_name",
    "display_name",
    "gender",
    "position",
    "email",
    "phone",
)

#: Champs **de contact** (scope `directory.contact`) : avec eux, `officiers` ne demande que le
#: siège du président (`seats=president`) — le seul dont la génération imprime les coordonnées.
#: Ni l'annuaire ne les sert, ni le cache ne les garde, pour les deux autres sièges.
CHAMPS_DE_CONTACT: Final[frozenset[str]] = frozenset({"email", "phone"})

#: Le membre a-t-il une photo de profil ? Scope `directory.photo`, lu par `a_une_photo`.
CHAMP_PHOTO: Final[str] = "has_photo"

#: Plafond d'une photo lue dans l'annuaire : ETIC Members borne déjà ses dépôts ; au-delà, la
#: réponse est hors contrat et n'est pas réencodée.
TAILLE_MAX_PHOTO_OCTETS: Final[int] = 10 * 1024 * 1024

#: Les sièges de `GET /directory/officers` (§3.1 du contrat), valeurs du paramètre `seats`.
SIEGES: Final[tuple[str, ...]] = ("president", "secretary_general", "treasurer")


@dataclass(frozen=True, slots=True)
class Officiers:
    """Les sièges servis par `GET /directory/officers` (§3.1 du contrat).

    Un siège vacant vaut `None` : c'est une valeur **normale**, pas une erreur (AUTH-07). Les
    membres sont restitués tels que l'API les met en forme selon `fields=`.

    `sieges_lus` : les sièges demandés, tous présents dans la réponse (un absent la rend hors
    contrat). Un siège non demandé (`seats=`) en est **absent** : son attribut vaut aussi
    `None`, mais ne dit **pas** qu'il est vacant.
    """

    president: dict[str, Any] | None = None
    secretary_general: dict[str, Any] | None = None
    treasurer: dict[str, Any] | None = None
    mandate_year: Any | None = None
    sieges_lus: frozenset[str] = frozenset(SIEGES)


@dataclass(frozen=True, slots=True)
class PageMembres:
    """Enveloppe `Paginated` de `GET /directory/members` (§3.2 du contrat)."""

    items: tuple[dict[str, Any], ...] = ()
    total: int = 0
    limit: int = 0
    offset: int = 0


#: Cache module (et non instance) : le client est souvent recréé par requête, un cache d'instance
#: ne servirait jamais. Clé = base_url, code application, champs et année de mandat.
_cache_officiers: CacheCourt[Officiers] = CacheCourt()


def vider_cache_officiers() -> None:
    """Purge le cache des dirigeants — à appeler entre deux tests (`ARCHITECTURE.md` §11)."""
    _cache_officiers.vider()


class AnnuaireClient:
    """Lecture de l'annuaire ETIC Members (AUTH-07).

    Machine à machine : les identifiants d'application (`AUTHENTICATION.md` §2.2), et le jeton
    du membre pour sa seule écriture (`inscrire_hubspot_id`).

    Les connexions sont **partagées** (`client_http_partage`) — le SSO, lui, a le client
    d'`etic_auth` —, et les identifiants d'application
    voyagent avec chaque appel, jamais dans le client partagé. Un pool neuf par instance faisait
    repayer une poignée de main TCP + TLS à chaque rapprochement de compte. Une instance ne
    détient donc rien à libérer : le pool est fermé au `lifespan` (`fermer_clients_partages`).

    Chaque appel est borné par le **budget de rejeu** interactif
    (`BUDGET_APPEL_INTERACTIF_SECONDES`, comme le SSO et HubSpot) : le rapprochement de compte
    bloque une requête de la carte, qui abandonne au bout de 15 s.
    """

    def __init__(
        self,
        *,
        base_url: str | None = None,
        code_application: str | None = None,
        secret_application: str | None = None,
    ) -> None:
        settings = get_settings()
        self._base_url = base_url or settings.ETIC_MEMBERS_API
        self._code = code_application or settings.ETIC_APP_CODE
        self._secret = secret_application or settings.ETIC_APP_SECRET

    @property
    def _client(self) -> httpx.AsyncClient:
        return client_http_partage(self._base_url)

    def _entetes(self) -> dict[str, str]:
        return {EN_TETE_CODE_APPLICATION: self._code, EN_TETE_SECRET_APPLICATION: self._secret}

    # ------------------------------------------------------------------ dirigeants

    async def officiers(
        self,
        *,
        champs: tuple[str, ...] = CHAMPS_OFFICIERS,
        mandate_year: str | int | None = None,
    ) -> Officiers:
        """Président, secrétaire général et trésorier en poste (AUTH-07), avec cache court.

        Sans champ de contact, renvoie les **trois sièges**, chacun membre ou `None` s'il est
        vacant. Voir l'avertissement du module : ce n'est pas « tout le CA ».

        **Champs de contact : le président seul** (NFR-05, minimisation). `GET /officers`
        applique ses `fields` à chaque siège renvoyé ; avec un `email` ou un `phone`, il n'est
        donc demandé que le siège du président (`seats=president`), en **un** appel. Le
        secrétaire général et le trésorier sont alors rendus **non demandés** (hors de
        `sieges_lus`) : aucun appelant de cette forme ne les lit — le contexte d'étude les lit
        sans contact, sous sa propre clé de cache.

        Un siège demandé est servi, membre ou `null` s'il est vacant (§3.1 du contrat) : absent
        de la réponse, la réponse est hors contrat (`IntegrationError` `invalid_response`),
        jamais lue comme un siège vacant. Un siège non demandé, lui, n'est jamais servi.
        """
        cle = "|".join(
            (self._base_url, self._code, ",".join(champs), str(mandate_year or "current"))
        )
        en_cache = _cache_officiers.lire(cle)
        if en_cache is not None:
            return en_cache

        params: dict[str, Any] = {"fields": ",".join(champs)}
        demandes = frozenset(SIEGES)
        if CHAMPS_DE_CONTACT.intersection(champs):
            demandes = frozenset({"president"})
            params["seats"] = "president"
        if mandate_year is not None:
            params["mandate_year"] = str(mandate_year)
        brut = await self._get("/officers", params)
        manquants = [siege for siege in SIEGES if siege in demandes and siege not in brut]
        if manquants:
            raise _hors_contrat("/officers", f"siège demandé absent : {', '.join(manquants)}")

        officiers = Officiers(
            president=brut.get("president"),
            secretary_general=brut.get("secretary_general"),
            treasurer=brut.get("treasurer"),
            mandate_year=brut.get("mandate_year"),
            sieges_lus=demandes,
        )
        _cache_officiers.ecrire(cle, officiers, TTL_CACHE_OFFICIERS_SECONDES)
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
        )

    async def nom_membre(self, membre_id: str) -> str | None:
        """`display_name` d'un membre par son identifiant (§3.3 du contrat), ou `None` s'il est
        inconnu (`404`) ou si l'identifiant n'est pas un UUID — l'annuaire répondrait `422`, que
        `_get` journalise comme un défaut de configuration : il n'est pas appelé.

        Servi quel que soit son statut : un ancien membre reste nommé. Ce chemin n'est pas
        plafonné par le limiteur de débit d'ETIC Members. Seul `display_name` est demandé : le
        libellé prêt à afficher, jamais vide (§2 du contrat).
        """
        try:
            UUID(membre_id)
        except ValueError:
            return None
        chemin = f"/members/{quote(membre_id, safe='')}"
        try:
            brut = await self._get(chemin, {"fields": "display_name"})
        except IntegrationError as exc:
            if exc.status == 404:
                return None
            raise
        nom = brut.get("display_name")
        if not isinstance(nom, str) or not nom.strip():
            raise _hors_contrat("/members/{id}", "`display_name` absent ou vide")
        return nom

    # ------------------------------------------------------------------ rapprochement AUTH-04
    #
    # `status="all"` dans les deux recherches ci-dessous : un membre **désactivé** ou **ancien**
    # est retrouvé et peut donc être lié. C'est délibéré, et c'est la contrepartie d'AUTH-06 :
    # le refus se prononce à la résolution des droits (`account_disabled`, `account_alumni`),
    # qui sait dire *pourquoi* l'accès est refusé. Filtrer ici renverrait « aucun compte
    # correspondant » à un ancien membre — un message faux, qui l'enverrait demander un liage
    # impossible au lieu de comprendre que son compte n'est plus actif.

    async def chercher_par_hubspot_id(
        self, hubspot_id: str, *, champs: tuple[str, ...] = CHAMPS_RAPPROCHEMENT
    ) -> dict[str, Any] | None:
        """Lookup inverse par identifiant d'utilisateur HubSpot, ou `None` sans membre unique.

        Seul critère du rapprochement de compte (AUTH-04), avec ses champs par défaut — **sans**
        scope contact : correspondance exacte, aucune donnée de contact lue, insensible aux
        emails discordants (§14.2). Les contacts ETIC de la génération (GEN-19) demandent
        `CHAMPS_CONTACT_ETIC`, e-mail et téléphone compris.
        """
        page = await self.membres(champs=champs, hubspot_id=hubspot_id, status="all", limit=2)
        return page.items[0] if len(page.items) == 1 else None

    async def a_une_photo(self, membre_id: str) -> bool:
        """Le membre a-t-il une photo de profil (`GET /directory/members/{id}?fields=has_photo`,
        scope `directory.photo`) ? Sans cache : la photo est lue à l'instant où Google la
        demande, la réponse doit dire la même chose. Lève l'`IntegrationError` (`404` compris)."""
        chemin = f"/members/{quote(str(UUID(membre_id)))}"
        brut = await self._get(chemin, {"fields": CHAMP_PHOTO})
        return brut.get(CHAMP_PHOTO) is True

    async def photo(self, membre_id: str) -> tuple[bytes, str] | None:
        """La photo de profil d'un membre (`GET /directory/members/{id}/photo`, scope
        `directory.photo`) et son type MIME, ou `None` s'il n'en a pas (`404`).

        Lue au moment où Google la demande (`api/v1/photos.py`), jamais conservée (NFR-05).
        """
        chemin = f"/members/{quote(str(UUID(membre_id)))}/photo"
        try:
            return await appeler_json(
                self._client,
                "GET",
                f"{CHEMIN_ANNUAIRE}{chemin}",
                service=SERVICE_ANNUAIRE,
                budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
                signaler_refus=False,
                headers=self._entetes(),
                lecture=_lire_photo,
            )
        except IntegrationError as exc:
            if exc.status == 404:
                return None
            raise _preciser(exc, "/members/{id}/photo") from exc

    # ------------------------------------------------------------------ liage (écriture)

    async def inscrire_hubspot_id(self, access_token: str, hubspot_id: str) -> None:
        """Inscrit l'identifiant d'utilisateur HubSpot du membre connecté (`PATCH
        /api/ext/v1/me`, `AUTHENTICATION.md` §3.10) — la **seule** écriture dans l'annuaire.

        **Au nom du membre**, avec son jeton d'accès (`AuthEtic.au_nom_du_membre`) : c'est sa
        session SSO qui autorise l'écriture sur sa fiche, le scope `eticmembers.directory.link`
        qui autorise ETIC Docs à la relayer. Écriture unique côté ETIC Members (jamais
        d'écrasement) et idempotente pour une même valeur.

        Lève l'`IntegrationError` brute : les refus (`409`, `403`, `422`, `401`) n'ont de sens
        que pour l'appelant (`services/liaisons_compte.py`). Le jeton n'est ni journalisé ni
        conservé.
        """
        await appeler_json(
            self._client,
            "PATCH",
            CHEMIN_ME,
            service=SERVICE_ANNUAIRE,
            budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
            # Un refus tient au jeton du membre, pas à l'app : pas d'alerte (INT-13).
            signaler_refus=False,
            headers={**self._entetes(), "Authorization": f"Bearer {access_token}"},
            json={"hubspot_id": hubspot_id},
        )

    # ------------------------------------------------------------------ interne

    async def _get(self, chemin: str, params: dict[str, Any]) -> dict[str, Any]:
        """Appel annuaire avec traduction des erreurs documentées au §4 du contrat.

        `429 + Retry-After` et les `5xx` sont rejoués par `appeler_json`, dans la limite du budget
        interactif ; les `401`/`403`/`422`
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
                budget_secondes=BUDGET_APPEL_INTERACTIF_SECONDES,
                # Signalé précisé par `_preciser` : son diagnostic est celui qu'on lit.
                signaler_refus=False,
                headers=self._entetes(),
                params=params,
            )
        except IntegrationError as exc:
            raise _preciser(exc, chemin) from exc
        if not isinstance(brut, dict):
            raise _hors_contrat(chemin, f"objet JSON attendu, {type(brut).__name__} reçu")
        return brut


def _lire_photo(reponse: httpx.Response) -> tuple[bytes, str]:
    """Corps et type d'une photo, refusés hors contrat au-delà de `TAILLE_MAX_PHOTO_OCTETS`."""
    if len(reponse.content) > TAILLE_MAX_PHOTO_OCTETS:
        raise _hors_contrat("/members/{id}/photo", "photo trop lourde")
    type_mime = reponse.headers.get("content-type", "").partition(";")[0].strip()
    return reponse.content, type_mime


def _hors_contrat(chemin: str, raison: str) -> IntegrationError:
    return reponse_hors_contrat(SERVICE_ANNUAIRE, f"annuaire {chemin}", raison)


#: Refus de **configuration** de l'annuaire : identifiants d'application (`401`), droit ou
#: application révoquée (`403`), champ ou filtre refusé (`422`) — contrat, §4.
_STATUTS_CONFIGURATION: Final[frozenset[int]] = frozenset({401, 403, 422})

#: Précisions publiées dans `error.details` d'un refus (contrat, §4) : la permission ou les
#: champs qui manquent, le champ refusé et ses valeurs admises. Jamais la valeur envoyée.
_PRECISIONS_ANNUAIRE: Final[tuple[tuple[str, str], ...]] = (
    ("required_permission", "permission requise"),
    ("required_permissions", "permissions requises"),
    ("fields", "champs demandés"),
    ("field", "champ"),
    ("allowed", "valeurs admises"),
)


def _precisions(details: Mapping[str, Any]) -> str:
    """Les précisions publiées d'un refus, « permission requise : … ; champ : … »."""
    morceaux = []
    for cle, libelle in _PRECISIONS_ANNUAIRE:
        valeur = details.get(cle)
        if isinstance(valeur, list):
            valeur = ", ".join(str(v) for v in valeur if isinstance(v, (str, int)))
        if isinstance(valeur, (str, int)) and not isinstance(valeur, bool) and str(valeur):
            morceaux.append(f"{libelle} : {valeur}")
    return " ; ".join(morceaux)


def _preciser(exc: IntegrationError, chemin: str) -> IntegrationError:
    """Enrichit le message d'une erreur annuaire sans changer son code machine (§4 du contrat).

    Ces refus sont des défauts de **configuration** (identifiants, droit, champ demandé), que
    l'appelant traduit en `502` générique : le diagnostic précis n'existe que dans les logs et
    le journal des erreurs, où il entre ici, une fois (`journalisee`) — d'où le niveau `error`,
    qui doit alerter l'exploitant. Un refus d'accès (`401`, `403`) est signalé ici, précisé, et
    non par `appeler_json` (`signaler_refus=False`). Le message dit ce qu'ETIC Members publie —
    son code (`application_revoked`, `forbidden`…), son message et ses précisions —, jamais une
    cause déduite du statut ; ni corps de réponse ni paramètre de requête (NFR-08).
    """
    if exc.status not in _STATUTS_CONFIGURATION:
        return exc
    precisions = _precisions(exc.details)
    message = (
        f"ETIC Members a refusé la demande (HTTP {exc.status}, code {exc.code}){exc.cause}."
        + (f" {precisions[:1].upper()}{precisions[1:]}." if precisions else "")
        + f" (annuaire {chemin})"
    )
    logger.error(
        "annuaire.refus_de_configuration",
        extra={**exc.contexte_journal, "detail": message},
    )
    precisee = exc.preciser(exc.code, message)
    precisee.journalisee = True
    if exc.status in STATUTS_ACCES_REFUSE:
        signaler_acces_refuse(precisee)
    return precisee
