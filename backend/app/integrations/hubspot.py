"""Client HubSpot — app privée, **lecture seule** (INT-01, INT-02).

Ce module lit ce dont le socle a besoin : la transaction (dont `dealname`, d'où est dérivé le
numéro d'étude — MET-13), ses **contacts avec les libellés d'association** (§5.2) et son
entreprise. Rien d'autre. Aucune écriture : les Lots 1 et 2 ne modifient pas le CRM.

⚠️ **Les noms internes d'association HubSpot sont trompeurs** (§5.2) :

| Rôle métier | Libellé affiché | Nom interne HubSpot |
|---|---|---|
| Client | « Client.e » | `signataire` ⚠️ |
| Intervenant | « Intervenant.e » | `intervenant` |
| Signataire des documents légaux | « Signataire » | `signataire_decideur` ⚠️ |
| Payeur | « payeur » | `payeur` |

Confondre les deux enverrait une convention d'étude au mauvais contact. C'est précisément
pourquoi **ce client n'interprète rien** : il restitue les libellés **bruts** tels que HubSpot les
fournit, et le mapping rôle métier ↔ nom interne vit en un **unique** endroit du code,
`app/services/roles_hubspot.py` (MET-03). Ne dupliquez pas ce mapping ici.

**Scopes de l'app privée à cocher — lecture seule, moindre privilège (INT-02, NFR-03) :**

- `crm.objects.deals.read` — lecture de la transaction et de ses associations sortantes ;
- `crm.objects.contacts.read` — lecture des contacts associés (batch read) ;
- `crm.objects.companies.read` — lecture de l'entreprise associée.

Aucun scope d'écriture (`*.write`), aucun scope de schéma (`crm.schemas.*.read` : inutile, les
libellés d'association sont servis en ligne par l'API v4), aucun scope `tickets`, `quotes` ou
`line_items` — seul le Lot 3 pourra demander les deux derniers, s'il les utilise (§7.4).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final

import httpx

from app.core.config import get_settings
from app.integrations.base import (
    BUDGET_APPEL_INTERACTIF_SECONDES,
    SERVICE_HUBSPOT,
    IntegrationError,
    appeler_json,
    client_http_partage,
)

#: Propriétés minimales de la transaction. `dealname` est obligatoire : MET-13 en dérive le
#: numéro d'étude. Toute propriété ajoutée ici est une donnée de plus copiée hors du CRM (NFR-05).
PROPRIETES_TRANSACTION: Final[tuple[str, ...]] = (
    "hs_object_id",
    "dealname",
    # Type de contrat (CE, CC, BC) : avec `dealname`, il dérive l'identifiant d'étude (§5.1.1).
    "type_de_contrat",
    "dealstage",
    "pipeline",
    "amount",
    # Montants et dates du JSON d'étude (blocs `transaction` et `dates`, §5.4.1). Frais de
    # gestion et éco-participation sont des **montants** en euros (§15.8, amendée le
    # 2026-10-04) ; `total_signe_sans_frais` porte le prix des phases, auquel le contrôle de
    # cohérence du phasage compare `totaux.prix_total` (§5.6), et sur lequel se calculent les
    # frais par défaut.
    "total_signe_sans_frais",
    "frais_de_gestion",
    "eco_participation",
    # Nombre de JEH vendus : hors du JSON d'étude (le total y est calculé depuis les phases),
    # lu pour le contrôle de cohérence du phasage avec la transaction (§5.6).
    "nombre_de_jeh",
    "date_signature",
    "date_de_fin",
    "closedate",
    "createdate",
    "hs_lastmodifieddate",
)

#: Propriétés de contact : strictement ce qu'exigent l'acheminement des documents (§5.3) et
#: l'affichage de la carte (HUB-03). Pas d'adresse, pas de champ marketing (NFR-05).
PROPRIETES_CONTACT: Final[tuple[str, ...]] = (
    "hs_object_id",
    "firstname",
    "lastname",
    "email",
    "phone",
    "jobtitle",
)

#: Propriétés de contact lues **uniquement à la génération d'un document intervenant**
#: (GEN-07). Ce sont les données personnelles que le récapitulatif de mission imprime :
#: civilité, adresse, date de naissance, nationalité, numéro de sécurité sociale. Elles sont
#: lues au moment de la génération, portées en mémoire jusqu'au document, et **jamais
#: persistées** (MET-18, NFR-05) — c'est pourquoi elles forment un tuple **distinct** de
#: `PROPRIETES_CONTACT` : la resynchronisation du JSON d'étude, la carte et l'agrégation du
#: contexte ne doivent pas les lire, et un tuple commun les leur aurait servies à chaque appel.
#:
#: ⚠️ `code_postal` et `n__de_securite_social` sont des propriétés **numériques non formatées**
#: du portail : HubSpot les sert en chaînes, zéros de tête compris (`01190`). Elles se recopient
#: telles quelles — les convertir en nombre perdrait le zéro de tête. `date_of_birth` est, sur
#: ce portail, une propriété **texte** : ce n'est pas une date HubSpot, et rien ne garantit son
#: format.
PROPRIETES_CONTACT_GENERATION: Final[tuple[str, ...]] = (
    *PROPRIETES_CONTACT,
    "civilite",
    "adresse",
    "code_postal",
    "date_of_birth",
    "nationalite",
    "n__de_securite_social",
)

#: Propriétés d'entreprise : identité et adresse de facturation, utiles à la génération (Lot 2).
PROPRIETES_ENTREPRISE: Final[tuple[str, ...]] = (
    "hs_object_id",
    "name",
    "domain",
    "address",
    "zip",
    "city",
    "country",
)

_LIMITE_ASSOCIATIONS: Final[int] = 500  # maximum accepté par l'API v4
_LIMITE_RECHERCHE: Final[int] = 100  # maximum accepté par l'API de recherche v3
_TAILLE_LOT_CONTACTS: Final[int] = 100  # maximum accepté par le batch read v3
_TAILLE_LOT_TRANSACTIONS: Final[int] = 100  # idem


@dataclass(frozen=True, slots=True)
class ContactAssocie:
    """Un contact associé à la transaction, avec ses **libellés d'association bruts** (§5.2).

    `libelles` n'est pas interprété ici : `app/services/roles_hubspot.py` en déduit le rôle métier
    (MET-03). Un contact peut porter plusieurs libellés (un client également payeur, par exemple).
    """

    contact_id: str
    libelles: tuple[str, ...]
    proprietes: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class EntrepriseAssociee:
    """L'entreprise associée à la transaction (INT-01)."""

    entreprise_id: str
    proprietes: dict[str, Any] = field(default_factory=dict)


class HubSpotClient:
    """Accès **en lecture seule** au CRM HubSpot (INT-01, INT-02).

    Le jeton d'app privée est lu depuis la configuration (`HUBSPOT_PRIVATE_APP_TOKEN`) et n'est
    **jamais** journalisé (NFR-02, NFR-08).

    Les connexions sont **partagées** entre instances (`client_http_partage`) : HubSpot est
    interrogé à chaque ouverture de la carte, et un pool neuf par instance faisait repayer une
    poignée de main TCP + TLS à chaque fois. Le pool ne porte aucun en-tête d'authentification :
    le jeton voyage avec chaque appel (`_entetes`), jamais dans le client partagé. Une instance
    ne détient donc rien à libérer : le pool est fermé au `lifespan` (`fermer_clients_partages`).

    Chaque appel est borné par un **budget de rejeu** (`BUDGET_APPEL_INTERACTIF_SECONDES`, comme
    ETIC Members) : ces lectures bloquent une requête de la carte, qui abandonne au bout de 15 s.
    Sans budget, timeout et rejeux pouvaient dépasser 30 s, et le backend écrivait après que
    l'utilisateur avait vu une erreur.

    **Une instance par action, qui garde ses lectures** : une transaction (`transaction`) et les
    associations d'une transaction (`_associations`) ne sont lues qu'une fois par instance. Une
    action enchaîne la resynchronisation (MET-10), puis son contrôle ou son contexte, sur la même
    donnée : chacun redemande ce dont il a besoin sans relire HubSpot. La mémoire vit et meurt
    avec l'instance — jamais de cache global, qui servirait une donnée périmée à l'action
    suivante. Ce client n'écrit jamais : aucune lecture mémorisée ne peut être rendue fausse par
    l'instance elle-même. Les propriétés de contact, elles, sont relues à chaque appel : chaque
    lecteur en demande un jeu différent (`PROPRIETES_CONTACT`, `_GENERATION`, ou aucune).
    """

    def __init__(self, *, token: str | None = None, base_url: str | None = None) -> None:
        settings = get_settings()
        self._token = token or settings.HUBSPOT_PRIVATE_APP_TOKEN
        self._base_url = base_url or settings.HUBSPOT_API_BASE
        self._transactions: dict[tuple[str, tuple[str, ...]], dict[str, Any]] = {}
        self._associations_lues: dict[tuple[str, str], list[dict[str, Any]]] = {}

    @property
    def _client(self) -> httpx.AsyncClient:
        return client_http_partage(self._base_url)

    def _entetes(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
        }

    async def _appeler(
        self,
        methode: str,
        chemin: str,
        *,
        budget_secondes: float | None = BUDGET_APPEL_INTERACTIF_SECONDES,
        **kw: Any,
    ) -> Any:
        """Appel HubSpot authentifié, borné par le budget de rejeu.

        Le budget se surcharge par appel ; `None` ne borne plus les rejeux que par
        `EXTERNAL_MAX_RETRIES`, pour un traitement de fond qu'aucun utilisateur n'attend.
        """
        return await appeler_json(
            self._client,
            methode,
            chemin,
            service=SERVICE_HUBSPOT,
            budget_secondes=budget_secondes,
            headers=self._entetes(),
            **kw,
        )

    # ------------------------------------------------------------------ transaction

    async def transaction(
        self, deal_id: str, *, proprietes: tuple[str, ...] = PROPRIETES_TRANSACTION
    ) -> dict[str, Any]:
        """Lit une transaction et ses propriétés (dont `dealname` — MET-13).

        Renvoie l'objet HubSpot brut (`{"id": …, "properties": {…}}`). La dérivation du numéro
        d'étude à partir de `dealname` appartient à `app/services/numero_etude.py` (MET-13/14) :
        ce client ne valide ni ne réécrit le nom de la transaction.

        Lue une fois par instance et par jeu de propriétés ; une erreur n'est pas mémorisée.
        """
        cle = (deal_id, proprietes)
        if cle not in self._transactions:
            self._transactions[cle] = await self._appeler(
                "GET",
                f"/crm/v3/objects/deals/{deal_id}",
                params={"properties": ",".join(proprietes), "archived": "false"},
            )
        return self._transactions[cle]

    async def transactions_presentes(self, deal_ids: list[str]) -> set[str]:
        """Identifiants, parmi `deal_ids`, que HubSpot rend **sous ce même identifiant**.

        Lecture groupée (un appel par lot de 100), sans autre propriété que l'identifiant. Une
        transaction absente du résultat peut être supprimée, fusionnée (HubSpot rend alors la
        survivante, sous un autre identifiant) — ou simplement omise d'une réponse partielle
        (`207`) : ce client ne conclut rien, l'appelant confirme chaque absente à l'unité.
        Un lot refusé en `404` est rendu vide pour la même raison ; toute autre erreur est levée.
        """
        presentes: set[str] = set()
        for debut in range(0, len(deal_ids), _TAILLE_LOT_TRANSACTIONS):
            lot = deal_ids[debut : debut + _TAILLE_LOT_TRANSACTIONS]
            try:
                reponse = await self._appeler(
                    "POST",
                    "/crm/v3/objects/deals/batch/read",
                    json={
                        "properties": ["hs_object_id"],
                        "inputs": [{"id": identifiant} for identifiant in lot],
                    },
                )
            except IntegrationError as erreur:
                if erreur.status == 404:
                    continue
                raise
            presentes.update(str(objet.get("id")) for objet in (reponse or {}).get("results") or [])
        return presentes & set(deal_ids)

    async def chercher_transactions(
        self,
        *,
        jeton_nom: str,
        type_contrat: str,
        proprietes: tuple[str, ...] = PROPRIETES_TRANSACTION,
    ) -> list[dict[str, Any]]:
        """Transactions dont le nom **contient le jeton** `jeton_nom` et du type donné (§5.1.1).

        Sert à retrouver la convention cadre d'un bon de commande : « 3938 - BC 2 » cherche les
        transactions de type `CC` dont le nom contient le jeton `3938`. L'API de recherche ne
        propose pas d'opérateur « commence par » : `CONTAINS_TOKEN` ratisse large, et
        **l'appelant filtre** sur la forme exacte du nom. Ce client ne décide rien.

        `POST /crm/v3/objects/deals/search` est une **lecture** malgré le verbe (le corps porte
        les filtres) : couverte par `crm.objects.deals.read`, sans scope supplémentaire (INT-02).
        Rejouée comme un `GET` par `appeler_json` (timeout, `429`, `5xx`) : c'est une lecture,
        donc idempotente, et le rejeu est sans risque. Seul un appel qui consomme quelque chose
        côté serveur doit passer `rejouable=False` — ce client n'en émet aucun.
        """
        reponse = await self._appeler(
            "POST",
            "/crm/v3/objects/deals/search",
            json={
                "filterGroups": [
                    {
                        "filters": [
                            {
                                "propertyName": "dealname",
                                "operator": "CONTAINS_TOKEN",
                                "value": jeton_nom,
                            },
                            {
                                "propertyName": "type_de_contrat",
                                "operator": "EQ",
                                "value": type_contrat,
                            },
                        ]
                    }
                ],
                "properties": list(proprietes),
                "limit": _LIMITE_RECHERCHE,
            },
        )
        return list((reponse or {}).get("results") or [])

    # ------------------------------------------------------------------ associations

    async def contacts_associes(
        self, deal_id: str, *, proprietes: tuple[str, ...] = PROPRIETES_CONTACT
    ) -> list[ContactAssocie]:
        """Contacts associés à la transaction **avec leurs libellés d'association** (§5.2).

        C'est le cœur de §5.2 : les rôles métier ne sont pas des propriétés de contact, ce sont
        des **libellés portés par l'association** contact ↔ transaction. L'API v4 les sert en
        ligne (`associationTypes[].label`), ce qui évite tout appel au schéma d'associations —
        donc tout scope supplémentaire.

        Les libellés sont renvoyés **bruts**, sans normalisation ni interprétation (MET-03).
        Avec `proprietes=()`, un seul appel : les contacts rendus n'ont alors aucune propriété.
        """
        associations = await self._associations(deal_id, "contacts")
        if not associations:
            return []

        ids = [str(assoc["toObjectId"]) for assoc in associations]
        # `proprietes=()` : l'appelant ne veut que les identifiants et les libellés. La lecture
        # groupée serait un appel de plus, et des données personnelles lues pour rien (NFR-05).
        proprietes_par_id = await self._lire_contacts(ids, proprietes) if proprietes else {}

        contacts: list[ContactAssocie] = []
        for assoc in associations:
            contact_id = str(assoc["toObjectId"])
            types = tuple(assoc.get("associationTypes") or ())
            libelles = tuple(
                str(t["label"]) for t in types if isinstance(t, dict) and t.get("label")
            )
            contacts.append(
                ContactAssocie(
                    contact_id=contact_id,
                    libelles=libelles,
                    proprietes=proprietes_par_id.get(contact_id, {}),
                )
            )
        return contacts

    async def entreprise_associee(
        self, deal_id: str, *, proprietes: tuple[str, ...] = PROPRIETES_ENTREPRISE
    ) -> EntrepriseAssociee | None:
        """Entreprise associée à la transaction, ou `None` s'il n'y en a aucune (INT-01).

        Une transaction sans entreprise est un cas **normal** (HUB-06) : on renvoie `None`, pas
        une erreur. Si plusieurs entreprises sont associées, la première est retenue — HubSpot
        n'en désigne qu'une comme entreprise principale de la transaction.
        """
        associations = await self._associations(deal_id, "companies")
        if not associations:
            return None
        entreprise_id = str(associations[0]["toObjectId"])
        objet = await self._appeler(
            "GET",
            f"/crm/v3/objects/companies/{entreprise_id}",
            params={"properties": ",".join(proprietes), "archived": "false"},
        )
        return EntrepriseAssociee(
            entreprise_id=str(objet.get("id", entreprise_id)),
            proprietes=dict(objet.get("properties") or {}),
        )

    async def contacts(
        self, ids: list[str], *, proprietes: tuple[str, ...] = PROPRIETES_CONTACT
    ) -> dict[str, dict[str, Any]]:
        """Propriétés de contacts désignés par leur identifiant, indexées par identifiant.

        Un contact inconnu de HubSpot (supprimé, fusionné) est simplement absent du résultat.
        """
        return await self._lire_contacts(ids, proprietes) if ids else {}

    # ------------------------------------------------------------------ interne

    async def _associations(self, deal_id: str, vers: str) -> list[dict[str, Any]]:
        """Associations sortantes d'une transaction (API v4, libellés inclus), paginées.

        Lues une fois par instance (docstring de la classe) : la resynchronisation lit les
        associations de contacts sans propriétés, le contrôle ou le contexte qui la suit ne
        relit que les propriétés des contacts.
        """
        cle = (deal_id, vers)
        if cle in self._associations_lues:
            return self._associations_lues[cle]
        resultats: list[dict[str, Any]] = []
        params: dict[str, Any] = {"limit": _LIMITE_ASSOCIATIONS}
        while True:
            page = await self._appeler(
                "GET",
                f"/crm/v4/objects/deals/{deal_id}/associations/{vers}",
                params=params,
            )
            resultats.extend(page.get("results") or [])
            apres = ((page.get("paging") or {}).get("next") or {}).get("after")
            if not apres:
                self._associations_lues[cle] = resultats
                return resultats
            params = {"limit": _LIMITE_ASSOCIATIONS, "after": apres}

    async def _lire_contacts(
        self, ids: list[str], proprietes: tuple[str, ...]
    ) -> dict[str, dict[str, Any]]:
        """Lecture groupée des contacts (un appel par lot de 100, quotas HubSpot obligent).

        `POST /crm/v3/objects/contacts/batch/read` est une **lecture** malgré le verbe POST (le
        corps porte la liste d'identifiants) : elle est couverte par `crm.objects.contacts.read`
        et ne modifie rien — la contrainte « lecture seule » d'INT-02 est respectée.
        """
        par_id: dict[str, dict[str, Any]] = {}
        for debut in range(0, len(ids), _TAILLE_LOT_CONTACTS):
            lot = ids[debut : debut + _TAILLE_LOT_CONTACTS]
            reponse = await self._appeler(
                "POST",
                "/crm/v3/objects/contacts/batch/read",
                json={
                    "properties": list(proprietes),
                    "inputs": [{"id": identifiant} for identifiant in lot],
                },
            )
            for objet in reponse.get("results") or []:
                par_id[str(objet.get("id"))] = dict(objet.get("properties") or {})
        return par_id
