"""Études — consultation et vérification de cohérence avec HubSpot (cahier §5.1, §5.1.1).

La **création** vit dans `services/creation_etude.py` : elle orchestre HubSpot, la convention
cadre d'un bon de commande et la première resynchronisation, ce qui ferait de ce module un
nœud d'imports circulaires avec `services/etudes_json.py`.

Quelle que soit l'opération, l'identifiant reste **dérivé** du nom et du type de contrat de la
transaction par `services/numero_etude.py`, jamais saisi (MET-13), jamais modifié (MET-15).
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Any, Final

import sqlalchemy as sa
from sqlalchemy import ColumnElement, Select, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.constants import (
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_TRANSACTION_INTROUVABLE,
    PROPRIETE_TYPE_CONTACT,
    TYPE_CONTACT_INTERVENANT_ALUMNI,
    TYPE_CONTACT_INTERVENANT_VALIDE,
    VALIDITE_ALUMNI,
    VALIDITE_INVALIDE,
    VALIDITE_VALIDE,
    ValiditeIntervenant,
)
from app.core.errors import CODE_NOT_FOUND, AppError, not_found
from app.core.logging import HORS_JOURNAL_ERREURS
from app.integrations.base import SERVICE_HUBSPOT, IntegrationError
from app.integrations.hubspot import (
    CLE_TYPE_CONTRAT_PORTAIL,
    PROPRIETES_TRANSACTION,
    HubSpotClient,
    TypeContratPortail,
)
from app.models import Etude, EtudeJson, Incoherence
from app.schemas.etude import (
    ClientConnu,
    ClientsConnus,
    EtudeOut,
    IntervenantConnu,
    IntervenantsConnus,
)
from app.services import incoherences

# Import nominatif et minimal : une recherche « qui dérive un identifiant d'étude ? » doit
# continuer de ne désigner qu'un seul module (critère d'acceptation MET-13).
from app.services.numero_etude import (
    PROPRIETE_TYPE_CONTRAT,
    Ecart,
    IdentifiantEtude,
    constater_ecarts,
    deriver_identifiant,
)
from app.services.tri import motif_recherche, ordonner, paginer

logger = logging.getLogger(__name__)

#: Temps maximal accordé à la relecture de la transaction à l'ouverture de la carte, rejeux
#: compris. La vérification de cohérence est **non levante** : passé ce délai, la carte est
#: rendue avec les incohérences déjà connues plutôt que d'attendre un HubSpot lent — sans cette
#: borne, un CRM en difficulté (timeouts de 10 s rejoués deux fois) immobilisait la carte
#: au-delà de son propre délai d'abandon (15 s), et elle finissait en écran d'erreur.
DELAI_VERIFICATION_CARTE_SECONDES: Final[float] = 4.0

#: Temps maximal accordé à la lecture des noms de contacts (intervenants du filtre, clients de
#: la fiche) : au-delà, ils sont servis par identifiant plutôt que de faire attendre la page.
DELAI_NOMS_CONTACTS_SECONDES: Final[float] = 5.0

#: Propriétés de contact lues pour nommer un intervenant — rien de plus (minimisation).
PROPRIETES_NOM_CONTACT: Final[tuple[str, ...]] = ("firstname", "lastname")


def lien_admin(etude_id: int) -> str:
    """Lien profond vers la vue d'une étude dans l'admin (HUB-05).

    Construit à partir d'`ADMIN_BASE_URL` : la carte HubSpot n'a pas à connaître le domaine
    de l'admin, qui diffère entre dev, recette et production.
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}/etudes/{etude_id}"


def lien_hubspot(hubspot_deal_id: str) -> str | None:
    """Fiche de la transaction dans HubSpot (`0-3` : type d'objet Transaction) ; `None` tant
    que `HUBSPOT_PORTAL_ID` est vide (poste de développement) — sans portail, nulle part."""
    portail = get_settings().HUBSPOT_PORTAL_ID
    if not portail:
        return None
    return f"https://app.hubspot.com/contacts/{portail}/record/0-3/{hubspot_deal_id}"


def sortie(etude: Etude) -> EtudeOut:
    """Une étude telle que l'API la sert, avec son lien HubSpot."""
    return EtudeOut.model_validate(etude).model_copy(
        update={"lien_hubspot": lien_hubspot(etude.hubspot_deal_id)}
    )


#: Clés de tri acceptées par `lister()` — miroir de `schemas.etude.TriEtudes`.
TRIS: Final[dict[str, tuple[Any, ...]]] = {
    "numero": (Etude.numero,),
    "type_contrat": (Etude.type_contrat, Etude.numero),
    "hubspot_deal_id": (Etude.hubspot_deal_id,),
    "created_at": (Etude.created_at,),
    "updated_at": (Etude.updated_at,),
}


# --- Filtres adossés aux index du JSON d'étude ----------------------------------------------


def _date_json(cle: str) -> ColumnElement[str]:
    """`(payload -> 'dates') ->> '<cle>'` — **l'expression même** des index de la migration 0026.

    PostgreSQL n'utilise un index d'expression que si la requête porte la même expression :
    les clés sont donc écrites en littéraux SQL (`literal_column`) et non en paramètres liés.
    Un `payload -> $1 ->> $2` ne correspondrait plus à l'index dès qu'un plan générique serait
    retenu. SQLite (≥ 3.38) connaît les mêmes opérateurs : les tests exécutent l'expression
    indexée elle-même, pas une imitation.
    """
    return EtudeJson.payload.op("->")(sa.literal_column("'dates'")).op("->>", return_type=sa.Text)(
        sa.literal_column(f"'{cle}'")
    )


#: Date de signature et date de fin d'étude, **détenues par HubSpot** (bloc `dates`), servies
#: par `ix_etudes_json_date_signature` et `ix_etudes_json_date_fin`. Chaînes ISO `AAAA-MM-JJ` :
#: l'ordre lexicographique est l'ordre chronologique, les bornes se comparent en texte.
DATE_SIGNATURE: Final[ColumnElement[str]] = _date_json("signature")
DATE_FIN_ETUDE: Final[ColumnElement[str]] = _date_json("fin_etude")


def contient_intervenant(hubspot_contact_id: str) -> ColumnElement[bool]:
    """`payload @> '{"personnes":{"intervenants":[{"hubspot_contact_id":"…"}]}}'::jsonb`.

    Le containment `@>` est l'opérateur que sert l'index GIN `jsonb_path_ops`
    (`ix_etudes_json_payload`), sur un identifiant de contact **exact**.
    """
    motif = {"personnes": {"intervenants": [{"hubspot_contact_id": hubspot_contact_id}]}}
    return EtudeJson.payload.op("@>", return_type=sa.Boolean)(
        sa.cast(sa.literal(json.dumps(motif)), JSONB)
    )


def _intervenant_sqlite(hubspot_contact_id: str) -> ColumnElement[bool]:
    """Équivalent SQLite de `contient_intervenant` (tests) : `@>` n'y existe pas."""
    return sa.text(
        "EXISTS (SELECT 1 FROM json_each(etudes_json.payload, '$.personnes.intervenants') "
        "AS intervenant WHERE json_extract(intervenant.value, '$.hubspot_contact_id') "
        "= :hubspot_contact_id)"
    ).bindparams(hubspot_contact_id=hubspot_contact_id)


@dataclass(frozen=True, slots=True)
class FiltresJson:
    """Filtres de la liste des études qui portent sur le JSON d'étude (bornes incluses)."""

    signature_du: date | None = None
    signature_au: date | None = None
    fin_etude_du: date | None = None
    fin_etude_au: date | None = None
    intervenant: str | None = None

    def conditions(self, dialecte: str) -> list[ColumnElement[bool]]:
        conditions: list[ColumnElement[bool]] = []
        for expression, du, au in (
            (DATE_SIGNATURE, self.signature_du, self.signature_au),
            (DATE_FIN_ETUDE, self.fin_etude_du, self.fin_etude_au),
        ):
            if du is not None:
                conditions.append(expression >= du.isoformat())
            if au is not None:
                conditions.append(expression <= au.isoformat())
        if self.intervenant:
            conditions.append(
                contient_intervenant(self.intervenant)
                if dialecte == "postgresql"
                else _intervenant_sqlite(self.intervenant)
            )
        return conditions


def _filtrer(
    requete: Select[Any],
    *,
    numero: str | None,
    hubspot_deal_id: str | None,
    types_contrat: Sequence[str] | None,
    recherche: str | None,
    conditions_json: Sequence[ColumnElement[bool]] = (),
) -> Select[Any]:
    if numero:
        requete = requete.where(Etude.numero == numero)
    if hubspot_deal_id:
        requete = requete.where(Etude.hubspot_deal_id == hubspot_deal_id)
    if types_contrat:
        # Tri et exclusion par type de contrat (§5.1.1) : « CE et BC » exclut les CC.
        requete = requete.where(Etude.type_contrat.in_(list(types_contrat)))
    if recherche:
        # Saisie libre : un début d'identifiant (`41` trouve 4117 et 41171) ou un fragment
        # de l'identifiant de transaction — les deux façons dont un membre désigne une étude.
        saisie = recherche.strip()
        requete = requete.where(
            Etude.numero.ilike(motif_recherche(saisie, prefixe=True), escape="\\")
            | Etude.hubspot_deal_id.ilike(motif_recherche(saisie), escape="\\")
        )
    if conditions_json:
        # Jointure 1 ↔ 1 : une étude sans JSON n'a ni date ni intervenant, elle est écartée
        # dès qu'un de ces filtres est posé.
        requete = requete.join(EtudeJson, EtudeJson.etude_id == Etude.id).where(*conditions_json)
    return requete


def lister(
    db: Session,
    *,
    numero: str | None = None,
    hubspot_deal_id: str | None = None,
    types_contrat: Sequence[str] | None = None,
    recherche: str | None = None,
    filtres_json: FiltresJson | None = None,
    tri: str = "numero",
    sens: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[Etude], int]:
    """Études filtrées et total avant pagination.

    Tri par défaut par identifiant décroissant, **lexicographique** : les 4 chiffres de tête
    (zéros compris) ordonnent les études récentes en premier, et un bon de commande (`41171`)
    se range juste à côté de sa convention cadre (`4117`) plutôt qu'en tête des identifiants
    les plus longs.
    """
    dialecte = db.get_bind().dialect.name
    requete = _filtrer(
        select(Etude),
        numero=numero,
        hubspot_deal_id=hubspot_deal_id,
        types_contrat=types_contrat,
        recherche=recherche,
        conditions_json=[] if filtres_json is None else filtres_json.conditions(dialecte),
    )
    return paginer(
        db,
        requete,
        ordre=ordonner(TRIS, tri=tri, sens=sens, departage=Etude.id),
        limit=limit,
        offset=offset,
    )


#: Intervenants cités et nombre d'études qui les citent, agrégés par la base : seuls les couples
#: `(identifiant, nombre)` quittent PostgreSQL, pas les listes de chaque JSON d'étude. Le `CASE`
#: garde `jsonb_array_elements`, qui lève sur autre chose qu'un tableau ; un élément qui n'est
#: pas un objet n'a pas d'identifiant (`->>` rend `NULL`). `DISTINCT` : un contact cité deux
#: fois dans la même étude compte pour une.
_IDS_INTERVENANTS_POSTGRESQL: Final[sa.TextClause] = sa.text(
    "SELECT intervenant.valeur ->> 'hubspot_contact_id' AS contact_id, "
    "count(DISTINCT etudes_json.id) AS nb_etudes "
    "FROM etudes_json CROSS JOIN LATERAL jsonb_array_elements(CASE "
    "WHEN jsonb_typeof(etudes_json.payload -> 'personnes' -> 'intervenants') = 'array' "
    "THEN etudes_json.payload -> 'personnes' -> 'intervenants' ELSE '[]'::jsonb END) "
    "AS intervenant(valeur) "
    "WHERE coalesce(intervenant.valeur ->> 'hubspot_contact_id', '') <> '' "
    "GROUP BY 1"
)

#: Équivalent SQLite (tests) : `json_each` à la place de `jsonb_array_elements`. L'identifiant est
#: relu dans le payload par le chemin de l'élément (`fullkey`), jamais dans l'élément lui-même :
#: `json_extract` lève sur un élément qui n'est pas du JSON, rend `NULL` sur un chemin absent.
_IDS_INTERVENANTS_SQLITE: Final[sa.TextClause] = sa.text(
    "SELECT CAST(json_extract(etudes_json.payload, intervenant.fullkey || '.hubspot_contact_id') "
    "AS TEXT) AS contact_id, count(DISTINCT etudes_json.id) AS nb_etudes "
    "FROM etudes_json, json_each(etudes_json.payload, '$.personnes.intervenants') AS intervenant "
    "WHERE json_type(etudes_json.payload, '$.personnes.intervenants') = 'array' "
    "AND intervenant.type = 'object' "
    "AND coalesce(json_extract(etudes_json.payload, intervenant.fullkey || '.hubspot_contact_id'), "
    "'') <> '' "
    "GROUP BY 1"
)


def _ids_intervenants(db: Session) -> dict[str, int]:
    """Identifiants de contact des intervenants, avec le nombre d'études qui les citent."""
    requete = (
        _IDS_INTERVENANTS_POSTGRESQL
        if db.get_bind().dialect.name == "postgresql"
        else _IDS_INTERVENANTS_SQLITE
    )
    return {str(contact_id): int(nb) for contact_id, nb in db.execute(requete).all()}


def nom_contact(proprietes: dict[str, Any] | None) -> str | None:
    """« Prénom Nom » d'un contact lu dans HubSpot, ou `None` s'il n'a ni l'un ni l'autre.

    Seule mise en forme d'un nom de contact : le filtre des études et les noms servis à la
    carte (`noms_intervenants`) désignent la même personne de la même façon.
    """
    if not proprietes:
        return None
    morceaux = (str(proprietes.get(cle) or "").strip() for cle in PROPRIETES_NOM_CONTACT)
    return " ".join(morceau for morceau in morceaux if morceau) or None


#: Type de contact canonique → validité ; toute autre valeur, vide comprise, est `invalide`.
_VALIDITES: Final[Mapping[str | None, ValiditeIntervenant]] = MappingProxyType(
    {
        TYPE_CONTACT_INTERVENANT_VALIDE: VALIDITE_VALIDE,
        TYPE_CONTACT_INTERVENANT_ALUMNI: VALIDITE_ALUMNI,
    }
)


def validite_intervenant(proprietes: dict[str, Any]) -> ValiditeIntervenant:
    """Validité d'un intervenant d'après son type de contact, sous sa forme canonique — la
    correspondance HubSpot a déjà traduit la valeur du portail. Seule règle : la colonne de la
    carte (HUB-03) et le refus d'envoi en signature (SIG-02) la lisent tous deux."""
    return _VALIDITES.get(proprietes.get(PROPRIETE_TYPE_CONTACT), VALIDITE_INVALIDE)


async def intervenants_connus(
    db: Session, *, hubspot: HubSpotClient | None = None
) -> IntervenantsConnus:
    """Intervenants cités par les JSON d'étude, nommés depuis HubSpot — options du filtre.

    Le filtre de la liste porte sur un identifiant de contact exact (index GIN) ; un membre ne
    connaît pas cet identifiant, il choisit donc un nom dans cette liste. Les noms sont **lus**
    à chaque appel et jamais stockés : le JSON d'étude ne conserve que l'identifiant (NFR-05).
    HubSpot indisponible ou lent, la liste est servie sans les noms et le dit (NFR-06).
    """
    compte = await run_in_threadpool(_ids_intervenants, db)
    noms, indisponibles = await _lire_noms(list(compte), hubspot=hubspot)
    items = [
        IntervenantConnu(hubspot_contact_id=contact_id, nom=noms.get(contact_id), nb_etudes=nb)
        for contact_id, nb in compte.items()
    ]
    items.sort(
        key=lambda item: (item.nom is None, (item.nom or "").casefold(), item.hubspot_contact_id)
    )
    return IntervenantsConnus(items=items, sources_indisponibles=indisponibles)


def ids_clients(payload: Mapping[str, Any]) -> list[str]:
    """Identifiants de contact des clients d'un payload de JSON d'étude, dans son ordre, sans
    doublon ni vide."""
    personnes = payload.get("personnes")
    clients = personnes.get("clients") if isinstance(personnes, Mapping) else None
    if not isinstance(clients, list):
        return []
    ids = (
        str(client.get("hubspot_contact_id") or "").strip()
        for client in clients
        if isinstance(client, Mapping)
    )
    return list(dict.fromkeys(ident for ident in ids if ident))


async def clients_connus(
    payload: Mapping[str, Any], *, hubspot: HubSpotClient | None = None
) -> ClientsConnus:
    """Clients d'un JSON d'étude, nommés depuis HubSpot — la carte « Personnes » de l'admin.

    Mêmes règles que `intervenants_connus` : noms lus à chaque appel, jamais stockés (NFR-05,
    MET-18) ; HubSpot indisponible ou lent, les clients sont servis sans nom (NFR-06).
    """
    ids = ids_clients(payload)
    noms, indisponibles = await _lire_noms(ids, hubspot=hubspot)
    return ClientsConnus(
        items=[ClientConnu(hubspot_contact_id=ident, nom=noms.get(ident)) for ident in ids],
        sources_indisponibles=indisponibles,
    )


async def _lire_noms(
    ids: Sequence[str], *, hubspot: HubSpotClient | None
) -> tuple[dict[str, str | None], list[str]]:
    """« Prénom Nom » de chaque contact que HubSpot connaît, et `["hubspot"]` si la lecture a
    échoué. Une lecture groupée, bornée par `DELAI_NOMS_CONTACTS_SECONDES` ; seuls le code et
    le service de l'échec sont journalisés — aucun identifiant, aucun nom."""
    if not ids:
        return {}, []
    client = hubspot or HubSpotClient()
    try:
        async with asyncio.timeout(DELAI_NOMS_CONTACTS_SECONDES):
            contacts = await client.contacts(list(ids), proprietes=PROPRIETES_NOM_CONTACT)
    except (IntegrationError, TimeoutError) as erreur:
        logger.warning(
            "noms des contacts non lus",
            extra={
                "code": getattr(erreur, "code", "timeout"),
                "service": getattr(erreur, "service", SERVICE_HUBSPOT),
            },
        )
        return {}, [SERVICE_HUBSPOT]
    return {ident: nom_contact(proprietes) for ident, proprietes in contacts.items()}, []


def obtenir(db: Session, etude_id: int) -> Etude:
    """Étude par identifiant, ou 404 explicite."""
    etude = db.get(Etude, etude_id)
    if etude is None:
        raise not_found("Étude introuvable.", etude_id=etude_id)
    return etude


def chercher_par_deal(db: Session, hubspot_deal_id: str) -> Etude | None:
    """Étude d'une transaction HubSpot, ou `None` — **ne lève pas** (HUB-06).

    Une transaction sans étude est un état normal côté carte : elle doit produire un état
    vide explicite, pas une erreur. La distinction entre « pas d'étude » et « erreur » se
    fait donc ici, à la source, et non par un `except` au bord.
    """
    return db.execute(
        select(Etude).where(Etude.hubspot_deal_id == hubspot_deal_id)
    ).scalar_one_or_none()


def chercher_par_numero(db: Session, numero: str) -> Etude | None:
    """Étude portant un identifiant, ou `None` — ne lève pas."""
    return db.execute(select(Etude).where(Etude.numero == numero)).scalar_one_or_none()


# --- Transaction HubSpot ----------------------------------------------------------------


async def lire_transaction(
    client: HubSpotClient,
    hubspot_deal_id: str,
    *,
    proprietes: tuple[str, ...] = PROPRIETES_TRANSACTION,
) -> dict[str, Any]:
    """Transaction HubSpot brute (`{"id", "properties"}`), ou 404 explicite.

    Une transaction que HubSpot ne connaît pas n'est pas une panne : sans cette traduction, le
    `404` du CRM sortirait en `502 external_service_unavailable`, et l'utilisateur chercherait
    une indisponibilité qui n'existe pas. Les autres échecs restent des `IntegrationError`.
    """
    try:
        objet = await client.transaction(hubspot_deal_id, proprietes=proprietes)
    except IntegrationError as erreur:
        if erreur.status == 404:
            raise not_found(
                "Cette transaction est introuvable dans HubSpot.",
                hubspot_deal_id=hubspot_deal_id,
            ) from erreur
        raise
    return objet if isinstance(objet, dict) else {}


def proprietes_transaction(objet: dict[str, Any]) -> dict[str, Any]:
    proprietes = objet.get("properties") if isinstance(objet, dict) else None
    return dict(proprietes) if isinstance(proprietes, dict) else {}


def identifiant_transaction(objet: dict[str, Any]) -> IdentifiantEtude:
    """Identifiant que dérive une transaction HubSpot brute — lève comme `deriver_identifiant`.

    Le seul pont entre une transaction lue et la fonction unique de dérivation (MET-13) : nom
    et type de contrat sont toujours lus aux mêmes propriétés, par tous les appelants.
    """
    proprietes = proprietes_transaction(objet)
    return deriver_identifiant(
        proprietes.get("dealname"),
        proprietes.get(PROPRIETE_TYPE_CONTRAT),
        portail=type_contrat_portail(objet),
    )


def type_contrat_portail(objet: dict[str, Any]) -> TypeContratPortail | None:
    """Type de contrat tel que sur le portail, quand le client HubSpot n'a pas pu le traduire."""
    return objet.get(CLE_TYPE_CONTRAT_PORTAIL) if isinstance(objet, dict) else None


def ecarts_etude(etude: Etude, objet: dict[str, Any]) -> list[Ecart]:
    """Écarts entre une étude et l'état actuel de sa transaction (§5.1.1, MET-15)."""
    proprietes = proprietes_transaction(objet)
    return constater_ecarts(
        numero_en_base=etude.numero,
        type_en_base=etude.type_contrat,
        dealname=proprietes.get("dealname"),
        type_contrat=proprietes.get(PROPRIETE_TYPE_CONTRAT),
        portail=type_contrat_portail(objet),
    )


#: `raison` d'une transaction introuvable : HubSpot ne la connaît plus (`404`), ou la rend sous
#: l'identifiant d'une autre, dans laquelle elle a été fusionnée.
RAISON_SUPPRIMEE: Final[str] = "supprimee"
RAISON_FUSIONNEE: Final[str] = "fusionnee"


def constat_transaction_supprimee(etude: Etude) -> incoherences.Constat:
    """`transaction_introuvable` d'une étude dont la transaction est lue en `404`."""
    return incoherences.Constat(
        nature=INCOHERENCE_TRANSACTION_INTROUVABLE,
        etude_id=etude.id,
        details={"numero": etude.numero, "raison": RAISON_SUPPRIMEE},
    )


def constat_transaction_introuvable(
    etude: Etude, objet: dict[str, Any] | None
) -> incoherences.Constat | None:
    """`transaction_introuvable` si la transaction de l'étude ne la porte plus, sinon `None`.

    `objet` : la transaction lue sous `etude.hubspot_deal_id`, ou `None` si HubSpot a répondu
    `404` (supprimée, ou dans la corbeille). Une transaction fusionnée est rendue par HubSpot
    sous l'identifiant de la survivante : l'étude désigne alors un identifiant mort.
    """
    if objet is None:
        return constat_transaction_supprimee(etude)
    survivante = str(objet.get("id") or etude.hubspot_deal_id)
    if survivante == etude.hubspot_deal_id:
        return None
    return incoherences.Constat(
        nature=INCOHERENCE_TRANSACTION_INTROUVABLE,
        etude_id=etude.id,
        details={
            "numero": etude.numero,
            "raison": RAISON_FUSIONNEE,
            "hubspot_deal_id_survivant": survivante,
        },
    )


def transaction_fusionnee(etude: Etude, constat: incoherences.Constat) -> AppError:
    """Refus d'agir sur une étude dont la transaction a été fusionnée dans une autre."""
    survivante = constat.details.get("hubspot_deal_id_survivant")
    return not_found(
        f"La transaction de l'étude {etude.numero} a été fusionnée dans la transaction "
        f"{survivante} : rattachez l'étude depuis la carte HubSpot de celle-ci.",
        hubspot_deal_id=etude.hubspot_deal_id,
        hubspot_deal_id_survivant=survivante,
    )


def constats_etude(etude: Etude, objet: dict[str, Any]) -> list[incoherences.Constat]:
    """Écarts de `ecarts_etude`, prêts à consigner — ou la seule transaction introuvable : le
    nom d'une survivante ne dit rien de l'étude."""
    introuvable = constat_transaction_introuvable(etude, objet)
    if introuvable is not None:
        return [introuvable]
    return [
        incoherences.Constat.depuis_ecart(ecart, etude_id=etude.id)
        for ecart in ecarts_etude(etude, objet)
    ]


def constat_doublon(
    db: Session,
    hubspot_deal_id: str,
    objet: dict[str, Any],
    *,
    identifiant: IdentifiantEtude | None = None,
) -> incoherences.Constat | None:
    """Identifiant en double pour une transaction **sans étude**, ou `None`.

    Un nom ou un type non conforme n'est pas un doublon : il est refusé à la création avec son
    propre message, et ne constitue pas une incohérence entre deux transactions. `identifiant`
    est celui que l'appelant a déjà dérivé de `objet`, s'il l'a fait.
    """
    if identifiant is None:
        try:
            identifiant = identifiant_transaction(objet)
        except AppError:
            return None
    proprietes = proprietes_transaction(objet)
    detenteur = chercher_par_numero(db, identifiant.numero)
    if detenteur is None or detenteur.hubspot_deal_id == hubspot_deal_id:
        return None
    return incoherences.Constat(
        nature=INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
        etude_id=detenteur.id,
        details={
            "numero": identifiant.numero,
            "type_contrat": identifiant.type_contrat,
            "dealname": str(proprietes.get("dealname") or "")[:120],
            "hubspot_deal_id_detenteur": detenteur.hubspot_deal_id,
        },
    )


async def transaction_revendique(client: HubSpotClient, etude: Etude) -> bool:
    """Vrai si la transaction de l'étude **désigne toujours** son identifiant.

    Faux si elle a disparu de HubSpot, si elle a été fusionnée dans une autre (HubSpot rend
    alors la transaction survivante, sous un autre identifiant) ou si son nom et son type ne
    dérivent plus cet identifiant. Toute autre lecture ratée est levée : « je ne sais pas »
    ne libère pas une étude.
    """
    try:
        objet = await lire_transaction(client, etude.hubspot_deal_id)
    except AppError as erreur:
        if erreur.code == CODE_NOT_FOUND:
            return False
        raise
    if str(objet.get("id") or etude.hubspot_deal_id) != etude.hubspot_deal_id:
        return False
    try:
        return identifiant_transaction(objet).numero == etude.numero
    except AppError:
        return False


@dataclass(frozen=True, slots=True)
class BilanVerification:
    """Bilan de `verifier_transactions`."""

    etudes_verifiees: int
    transactions_introuvables: int
    #: Études dont la transaction n'a pas pu être lue (autre erreur qu'un `404`) : rien n'a été
    #: ouvert ni levé pour elles.
    etudes_non_verifiees: int


def _toutes(db: Session) -> Sequence[Etude]:
    return db.execute(select(Etude).order_by(Etude.id)).scalars().all()


async def _existence(
    client: HubSpotClient, etude: Etude
) -> tuple[bool, incoherences.Constat | None]:
    """`(vérifiée, constat)` pour une transaction absente de la lecture groupée."""
    try:
        objet: dict[str, Any] | None = await lire_transaction(client, etude.hubspot_deal_id)
    except AppError as erreur:
        if erreur.code != CODE_NOT_FOUND:
            raise
        objet = None
    except IntegrationError as erreur:
        logger.warning(
            "existence de la transaction non vérifiée : HubSpot en échec",
            extra={**erreur.contexte_journal, "etude_id": etude.id},
        )
        return False, None
    return True, constat_transaction_introuvable(etude, objet)


def _consigner_existence(
    db: Session, resultats: Sequence[tuple[str, incoherences.Constat | None]], request: Any
) -> None:
    for hubspot_deal_id, constat in resultats:
        incoherences.synchroniser(
            db,
            hubspot_deal_id=hubspot_deal_id,
            natures_verifiees=(INCOHERENCE_TRANSACTION_INTROUVABLE,),
            constats=[] if constat is None else [constat],
            request=request,
        )


async def verifier_transactions(
    db: Session, *, hubspot: HubSpotClient | None = None, request: Any = None
) -> BilanVerification:
    """Vérifie que la transaction de **chaque** étude existe encore dans HubSpot (§5.1.1).

    Une étude dont la transaction a été supprimée sans qu'aucune autre n'en reprenne
    l'identifiant ne se signalait nulle part : sa carte a disparu avec la transaction, et rien
    d'autre ne la relit. Cette vérification ouvre `transaction_introuvable` pour elle, et lève
    celles dont la transaction est revenue (restaurée depuis la corbeille HubSpot).

    Une lecture groupée écarte les transactions présentes ; chaque absente est confirmée à
    l'unité, parce qu'une absence n'est pas une preuve. Une lecture ratée autrement qu'en `404`
    laisse l'étude en l'état — « je ne sais pas » ne lève ni n'ouvre rien. Une panne de la
    lecture groupée lève avant toute écriture.
    """
    liste = await run_in_threadpool(_toutes, db)
    client = hubspot or HubSpotClient()
    presentes = await client.transactions_presentes([etude.hubspot_deal_id for etude in liste])

    resultats: list[tuple[str, incoherences.Constat | None]] = []
    non_verifiees = 0
    for etude in liste:
        if etude.hubspot_deal_id in presentes:
            resultats.append((etude.hubspot_deal_id, None))
            continue
        verifiee, constat = await _existence(client, etude)
        if verifiee:
            resultats.append((etude.hubspot_deal_id, constat))
        else:
            non_verifiees += 1

    await run_in_threadpool(_consigner_existence, db, resultats, request)
    introuvables = sum(1 for _, constat in resultats if constat is not None)
    if introuvables:
        logger.warning(
            "études dont la transaction HubSpot est introuvable",
            # Chacune est une incohérence `transaction_introuvable`, traitée depuis sa page.
            extra={"nb_etudes": introuvables, HORS_JOURNAL_ERREURS: True},
        )
    return BilanVerification(
        etudes_verifiees=len(resultats),
        transactions_introuvables=introuvables,
        etudes_non_verifiees=non_verifiees,
    )


def _doublon_sans_etude(
    db: Session, hubspot_deal_id: str, objet: dict[str, Any]
) -> tuple[incoherences.Constat | None, Etude | None]:
    """`constat_doublon`, avec l'étude qui détient l'identifiant — lue ensemble, en une étape."""
    doublon = constat_doublon(db, hubspot_deal_id, objet)
    if doublon is None or doublon.etude_id is None:
        return doublon, None
    return doublon, db.get(Etude, doublon.etude_id)


async def _completer_doublon(
    client: HubSpotClient, doublon: incoherences.Constat, detenteur: Etude
) -> incoherences.Constat:
    """Précise si l'étude qui détient l'identifiant est encore revendiquée par sa transaction.

    Si elle ne l'est plus, l'étude peut être rattachée à la transaction affichée
    (`services/alignement_hubspot.py`). Une lecture ratée laisse la question ouverte.
    """
    try:
        revendique = await transaction_revendique(client, detenteur)
    except (IntegrationError, AppError) as erreur:
        logger.warning(
            "doublon d'identifiant non précisé : transaction du détenteur non lue",
            extra={
                "service": SERVICE_HUBSPOT,
                "code": erreur.code,
                "etude_id": detenteur.id,
            },
        )
        return doublon
    return incoherences.Constat(
        nature=doublon.nature,
        etude_id=doublon.etude_id,
        details={**doublon.details, "detenteur_revendique": revendique},
    )


async def verifier_pour_carte(
    db: Session,
    *,
    hubspot_deal_id: str,
    etude: Etude | None,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Sequence[Incoherence]:
    """Vérifie une transaction à l'ouverture de la carte et rend ses incohérences ouvertes.

    **Jamais levant.** Une consultation ne se transforme pas en écran d'erreur parce qu'une
    vérification n'a pas pu aboutir (NFR-06) : HubSpot indisponible, les incohérences déjà
    ouvertes sont rendues telles quelles, sans en ouvrir ni en lever aucune.

    Une transaction sans étude n'est relue dans HubSpot que si elle porte déjà une incohérence
    ouverte : afficher un état vide ne mérite pas un appel au CRM, lever un doublon corrigé si.
    Un doublon qui persiste fait aussi relire la transaction de l'étude détentrice, pour savoir
    si l'étude peut être rattachée à la transaction affichée.

    La relecture est bornée à `DELAI_VERIFICATION_CARTE_SECONDES` : au-delà, elle est
    abandonnée comme une indisponibilité — la carte ne doit jamais attendre HubSpot plus
    longtemps qu'elle n'attend le backend. Le délai ne court que sur les lectures HubSpot : les
    accès base passent par le threadpool, hors de sa portée — une annulation au milieu d'une
    étape laisserait la session de la requête à un thread encore actif.
    """
    if etude is None and not await run_in_threadpool(
        incoherences.ouvertes_pour_transaction, db, hubspot_deal_id
    ):
        return []

    client = hubspot or HubSpotClient()
    doublon: incoherences.Constat | None = None
    echeance = asyncio.get_running_loop().time() + DELAI_VERIFICATION_CARTE_SECONDES
    try:
        async with asyncio.timeout_at(echeance):
            objet = await lire_transaction(client, hubspot_deal_id)
        if etude is None:
            doublon, detenteur = await run_in_threadpool(
                _doublon_sans_etude, db, hubspot_deal_id, objet
            )
            if doublon is not None and detenteur is not None:
                async with asyncio.timeout_at(echeance):
                    doublon = await _completer_doublon(client, doublon, detenteur)
    except (IntegrationError, AppError, TimeoutError) as erreur:
        logger.warning(
            "cohérence non vérifiée : transaction illisible",
            extra={
                "hubspot_deal_id": hubspot_deal_id,
                "code": getattr(erreur, "code", "timeout"),
                "service": getattr(erreur, "service", "hubspot"),
            },
        )
        return await run_in_threadpool(incoherences.ouvertes_pour_transaction, db, hubspot_deal_id)

    if etude is not None:
        natures, constats = incoherences.NATURES_ETUDE_EXISTANTE, constats_etude(etude, objet)
    else:
        natures, constats = incoherences.NATURES_SANS_ETUDE, [] if doublon is None else [doublon]
    return await run_in_threadpool(
        incoherences.synchroniser,
        db,
        hubspot_deal_id=hubspot_deal_id,
        natures_verifiees=natures,
        constats=constats,
        request=request,
    )
