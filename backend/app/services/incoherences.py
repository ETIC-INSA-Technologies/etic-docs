"""Incohérences entre une étude et sa transaction HubSpot — cahier §5.1.1.

Six natures (`core/constants.py`) : un identifiant **en double** (une transaction désigne
l'identifiant déjà pris par l'étude d'une autre), un numéro **divergent** (transaction renommée,
MET-15), un type de contrat **contradictoire**, une transaction **introuvable** (supprimée ou
fusionnée dans HubSpot : l'étude ne désigne plus rien), un JSON d'étude **divergent** et un
phasage **incohérent** (les deux nés d'une correction d'administrateur, MET-17 —
`services/coherence_json.py`). Elles se corrigent **dans HubSpot** — ou, quand HubSpot est déjà
juste, en faisant **suivre l'étude** sur une action explicite de la carte
(`services/alignement_hubspot.py`) : l'étude s'aligne sur le CRM, elle ne le contredit jamais.
Les deux dernières se corrigent en outre depuis l'éditeur JSON, ou par une resynchronisation,
qui réécrit les blocs corrigés.

Cycle de vie d'une incohérence, porté par ce module seul :

- **détection** : à la création refusée, à la resynchronisation, à l'ouverture de la carte, à
  l'écriture du JSON d'étude (MET-17) et, pour une transaction introuvable, à la vérification de
  toutes les transactions (`etudes.verifier_transactions`).
  Un épisode ouvert existe au plus une fois par nature et par transaction (index unique partiel
  `uq_incoherences_ouverte`) ; une nouvelle détection du même écart ne fait que rafraîchir
  `verifiee_at` ;
- **levée** : automatique, dès qu'une vérification ne constate plus l'écart. Une vérification qui
  **n'a pas pu aboutir** (HubSpot indisponible) ne lève rien — « je ne sais pas » ne vaut pas
  « c'est réglé » ;
- **journalisation** : détection et levée produisent chacune une entrée d'audit système.

Deux façons d'écrire, selon que l'opération appelante réussit ou échoue :

- `synchroniser` rejoint la transaction de l'appelant (`flush`, pas de `commit`) — le cas d'une
  lecture de carte ou d'une écriture qui aboutit ;
- `consigner_avant_refus` **valide** la transaction : l'opération appelante va lever une erreur,
  et `get_db` annulerait sinon le constat avec elle. Précondition stricte : **aucune autre
  écriture** ne doit être en cours dans la session — l'appelant l'invoque avant la sienne.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import libelles
from app.core.constants import (
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_JSON_DIVERGENT,
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_PHASAGE_INCOHERENT,
    INCOHERENCE_TRANSACTION_INTROUVABLE,
    INCOHERENCE_TYPE_CONTRADICTOIRE,
)
from app.core.horloge import en_utc
from app.models import Etude, Incoherence
from app.schemas.incoherence import IncoherenceOut
from app.services import audit
from app.services.numero_etude import Ecart
from app.services.tri import jointure_externe, ordonner, paginer

logger = logging.getLogger(__name__)

#: Natures vérifiées pour une transaction **qui a une étude**. Toute lecture réussie de la
#: transaction, sous son identifiant, établit aussi qu'elle n'est pas introuvable.
NATURES_ETUDE_EXISTANTE: tuple[str, ...] = (
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_TYPE_CONTRADICTOIRE,
    INCOHERENCE_TRANSACTION_INTROUVABLE,
)
#: Nature vérifiée pour une transaction **sans étude** (création refusée).
NATURES_SANS_ETUDE: tuple[str, ...] = (INCOHERENCE_IDENTIFIANT_EN_DOUBLE,)


@dataclass(frozen=True, slots=True)
class Constat:
    """Écart constaté lors d'une vérification, prêt à être consigné."""

    nature: str
    etude_id: int | None
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def depuis_ecart(cls, ecart: Ecart, *, etude_id: int) -> Constat:
        return cls(nature=ecart.nature, etude_id=etude_id, details=dict(ecart.details))


# --- Lecture ----------------------------------------------------------------------------


def ouvertes_pour_transaction(db: Session, hubspot_deal_id: str) -> Sequence[Incoherence]:
    """Incohérences ouvertes d'une transaction, de la plus ancienne à la plus récente."""
    return (
        db.execute(
            select(Incoherence)
            .where(Incoherence.hubspot_deal_id == hubspot_deal_id)
            .where(Incoherence.levee_at.is_(None))
            .order_by(Incoherence.detectee_at, Incoherence.id)
        )
        .scalars()
        .all()
    )


def ouvertes_par_etude(db: Session, etude_ids: Collection[int]) -> dict[int, int]:
    """Nombre d'incohérences ouvertes de chaque étude citée ; une étude sans écart est absente.

    Une seule requête agrégée pour une page de la liste des études, servie par
    `ix_incoherences_levee_at` et l'index de `etude_id`.
    """
    if not etude_ids:
        return {}
    lignes = db.execute(
        select(Incoherence.etude_id, func.count())
        .where(Incoherence.etude_id.in_(list(etude_ids)))
        .where(Incoherence.levee_at.is_(None))
        .group_by(Incoherence.etude_id)
    ).all()
    return dict(lignes)


#: Clés de tri acceptées par `lister()` — miroir de `schemas.incoherence.TriIncoherences`.
#: `etude_numero` trie sur l'étude rattachée (jointure externe : une incohérence peut n'en
#: avoir aucune, elle va alors en fin de liste).
TRIS: dict[str, tuple[Any, ...]] = {
    "detectee_at": (Incoherence.detectee_at,),
    "nature": (Incoherence.nature, Incoherence.detectee_at),
    "etude_numero": (jointure_externe(Etude.numero),),
    "hubspot_deal_id": (Incoherence.hubspot_deal_id,),
    "levee_at": (Incoherence.levee_at,),
}


def lister(
    db: Session,
    *,
    ouvertes_seulement: bool = True,
    etude_id: int | None = None,
    hubspot_deal_id: str | None = None,
    tri: str = "detectee_at",
    sens: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[Incoherence], int]:
    """Incohérences filtrées, les plus récentes d'abord par défaut, et total avant pagination."""
    requete = select(Incoherence)
    if ouvertes_seulement:
        requete = requete.where(Incoherence.levee_at.is_(None))
    if etude_id is not None:
        requete = requete.where(Incoherence.etude_id == etude_id)
    if hubspot_deal_id:
        requete = requete.where(Incoherence.hubspot_deal_id == hubspot_deal_id)

    return paginer(
        db,
        requete,
        ordre=ordonner(TRIS, tri=tri, sens=sens, departage=Incoherence.id),
        limit=limit,
        offset=offset,
        affichage=_joindre_etude if tri == "etude_numero" else None,
    )


def _joindre_etude(requete: Select[Any]) -> Select[Any]:
    """Jointure **externe** du tri par étude : une incohérence sans étude reste listée."""
    return requete.outerjoin(Etude, Etude.id == Incoherence.etude_id)


def message(incoherence: Incoherence) -> str:
    """Message affiché à l'utilisateur — rédigé à la lecture, pour pouvoir évoluer.

    Le message dit **quoi corriger dans HubSpot** — ou, pour un type de contrat que HubSpot porte
    déjà correctement, que l'étude peut s'aligner dessus.
    """
    details = incoherence.details or {}
    nom = details.get("dealname")
    nom_cite = f" « {nom} »" if nom else ""

    def _enumerer(table: Mapping[str, str], cle: str) -> str:
        """Liste les éléments cités par `details[cle]`, chacun par son libellé affichable."""
        valeurs = details.get(cle)
        valeurs = valeurs if isinstance(valeurs, list) else []
        return ", ".join(libelles.libelle(table, str(valeur)) for valeur in valeurs)

    if incoherence.nature == INCOHERENCE_IDENTIFIANT_EN_DOUBLE:
        if details.get("detenteur_revendique") is False:
            return (
                f"La transaction{nom_cite} désigne l'identifiant {details.get('numero', '?')}, "
                "attribué à une étude dont la transaction ne la désigne plus (supprimée, "
                "fusionnée ou renommée dans HubSpot). Si l'étude correspond à cette transaction, "
                "rattachez-la depuis la carte HubSpot."
            )
        return (
            f"La transaction{nom_cite} désigne l'identifiant {details.get('numero', '?')}, déjà "
            "attribué à l'étude d'une autre transaction. Corrigez le nom de l'une des deux "
            "transactions dans HubSpot."
        )
    if incoherence.nature == INCOHERENCE_TRANSACTION_INTROUVABLE:
        numero = details.get("numero", "?")
        survivante = details.get("hubspot_deal_id_survivant")
        if survivante:
            return (
                f"La transaction de l'étude {numero} a été fusionnée dans la transaction "
                f"{survivante}. Rattachez l'étude depuis la carte HubSpot de celle-ci."
            )
        return (
            f"La transaction de l'étude {numero} n'existe plus dans HubSpot. Supprimée par "
            "erreur : restaurez-la depuis la corbeille HubSpot. Remplacée par une autre "
            "transaction : rattachez l'étude depuis la carte de celle-ci."
        )
    if incoherence.nature == INCOHERENCE_JSON_DIVERGENT:
        return (
            f"Le JSON de l'étude {details.get('numero', '?')} a été corrigé et ne correspond "
            f"plus à sa transaction{nom_cite} ({_enumerer(libelles.CHAMPS_JSON_ETUDE, 'champs')}). "
            "Resynchronisez l'étude pour reprendre les valeurs de HubSpot, ou corrigez d'abord "
            "la transaction dans HubSpot."
        )
    if incoherence.nature == INCOHERENCE_PHASAGE_INCOHERENT:
        return (
            f"Le phasage de l'étude {details.get('numero', '?')} ne correspond pas à sa "
            f"transaction{nom_cite} : {_enumerer(libelles.CONTROLES_PHASAGE, 'controles')}. "
            "Corrigez la transaction dans HubSpot, ou reprenez le phasage de l'étude."
        )
    if incoherence.nature == INCOHERENCE_NUMERO_DIVERGENT:
        derive = details.get("numero_derive")
        if not derive:
            return (
                f"Le nom de la transaction{nom_cite} ne permet plus de retrouver l'identifiant "
                f"de l'étude {details.get('numero_en_base', '?')}. Corrigez le nom de la "
                "transaction dans HubSpot."
            )
        return (
            f"Le nom de la transaction{nom_cite} désigne l'identifiant {derive}, alors que "
            f"l'étude enregistrée porte l'identifiant {details.get('numero_en_base', '?')}. "
            "Si HubSpot est juste, renumérotez l'étude depuis la carte HubSpot ; sinon, corrigez "
            "le nom de la transaction dans HubSpot."
        )
    type_hubspot = libelles.TYPES_CONTRAT.get(str(details.get("type_hubspot")), "non renseigné")
    type_en_base = libelles.TYPES_CONTRAT.get(str(details.get("type_en_base")), "?")
    if details.get("raison"):
        return (
            f"Le type de contrat de la transaction{nom_cite} ({type_hubspot}) est absent ou "
            "contredit la forme de son nom. Corrigez le type de contrat ou le nom de la "
            "transaction dans HubSpot."
        )
    return (
        f"Le type de contrat de la transaction{nom_cite} ({type_hubspot}) ne correspond plus à "
        f"celui de l'étude enregistrée ({type_en_base}). Si HubSpot est juste, alignez l'étude "
        "sur ce type depuis la carte HubSpot ; sinon, corrigez le type de contrat dans HubSpot."
    )


def message_constat(constat: Constat) -> str:
    """Message d'un écart **pas encore consigné** — ce qu'annonce une simulation (MET-17).

    Passe par `message` plutôt que d'en tenir une seconde version : ce qui est annoncé avant
    confirmation doit être mot pour mot ce que l'écran des incohérences affichera ensuite.
    L'objet construit ici n'est **pas ajouté à la session** : il ne sert qu'à porter la nature
    et les détails jusqu'au rédacteur.
    """
    return message(
        Incoherence(nature=constat.nature, etude_id=constat.etude_id, details=constat.details)
    )


def incoherences_out(db: Session, lignes: Sequence[Incoherence]) -> list[IncoherenceOut]:
    """Sérialisation, numéro d'étude résolu en **une** requête pour toute la liste."""
    ids = {ligne.etude_id for ligne in lignes if ligne.etude_id is not None}
    numeros = (
        dict(db.execute(select(Etude.id, Etude.numero).where(Etude.id.in_(ids))).all())
        if ids
        else {}
    )
    return [
        IncoherenceOut(
            id=ligne.id,
            nature=ligne.nature,  # type: ignore[arg-type]
            hubspot_deal_id=ligne.hubspot_deal_id,
            etude_id=ligne.etude_id,
            etude_numero=numeros.get(ligne.etude_id),
            message=message(ligne),
            details=dict(ligne.details or {}),
            detectee_at=ligne.detectee_at,
            verifiee_at=ligne.verifiee_at,
            levee_at=ligne.levee_at,
        )
        for ligne in lignes
    ]


# --- Écriture ---------------------------------------------------------------------------


def _journaliser(db: Session, incoherence: Incoherence, *, action: str, request: Any) -> None:
    audit.enregistrer_systeme(
        db,
        action=action,
        cible_type=audit.CIBLE_INCOHERENCE,
        cible_id=str(incoherence.id),
        details={
            "nature": incoherence.nature,
            "hubspot_deal_id": incoherence.hubspot_deal_id,
            "etude_id": incoherence.etude_id,
            **(incoherence.details or {}),
        },
        request=request,
    )


def _ouvrir(
    db: Session, *, hubspot_deal_id: str, constat: Constat, maintenant: datetime, request: Any
) -> Incoherence:
    incoherence = Incoherence(
        nature=constat.nature,
        hubspot_deal_id=hubspot_deal_id,
        etude_id=constat.etude_id,
        details=constat.details,
        detectee_at=maintenant,
        verifiee_at=maintenant,
    )
    # Savepoint : deux vérifications concurrentes de la même transaction peuvent tenter
    # d'ouvrir le même épisode. L'index unique partiel en refuse une ; celle-ci se replie sur
    # l'épisode déjà ouvert au lieu de faire échouer la requête entière.
    try:
        with db.begin_nested():
            db.add(incoherence)
            db.flush()
    except IntegrityError:
        existante = db.execute(
            select(Incoherence)
            .where(Incoherence.hubspot_deal_id == hubspot_deal_id)
            .where(Incoherence.nature == constat.nature)
            .where(Incoherence.levee_at.is_(None))
        ).scalar_one()
        existante.verifiee_at = maintenant
        return existante

    _journaliser(db, incoherence, action=audit.ACTION_INCOHERENCE_DETECTION, request=request)
    logger.warning(
        "incohérence détectée",
        extra={
            "nature": constat.nature,
            "hubspot_deal_id": hubspot_deal_id,
            "etude_id": constat.etude_id,
        },
    )
    return incoherence


def synchroniser(
    db: Session,
    *,
    hubspot_deal_id: str,
    natures_verifiees: Iterable[str],
    constats: Iterable[Constat],
    request: Any = None,
) -> list[Incoherence]:
    """Aligne les incohérences ouvertes d'une transaction sur une vérification qui a **abouti**.

    `natures_verifiees` borne ce que la vérification a pu établir : une incohérence ouverte d'une
    nature vérifiée et non constatée est **levée** ; une nature non vérifiée n'est pas touchée.
    Rend les incohérences ouvertes après alignement. Rejoint la transaction de l'appelant.
    """
    maintenant = datetime.now(UTC)
    verifiees = set(natures_verifiees)
    constats_par_nature = {constat.nature: constat for constat in constats}
    ouvertes = {inc.nature: inc for inc in ouvertes_pour_transaction(db, hubspot_deal_id)}

    for nature in verifiees:
        constat = constats_par_nature.get(nature)
        incoherence = ouvertes.get(nature)
        if constat is not None and incoherence is None:
            ouvertes[nature] = _ouvrir(
                db,
                hubspot_deal_id=hubspot_deal_id,
                constat=constat,
                maintenant=maintenant,
                request=request,
            )
        elif constat is not None and incoherence is not None:
            incoherence.verifiee_at = maintenant
            incoherence.details = constat.details
            incoherence.etude_id = constat.etude_id
        elif constat is None and incoherence is not None:
            incoherence.levee_at = maintenant
            db.flush()
            _journaliser(db, incoherence, action=audit.ACTION_INCOHERENCE_LEVEE, request=request)
            logger.info(
                "incohérence levée",
                extra={"nature": nature, "hubspot_deal_id": hubspot_deal_id},
            )
            del ouvertes[nature]
    db.flush()
    # `en_utc` sur la clé de tri : une incohérence relue de la base peut arriver **naïve** (SQLite
    # ne porte pas de fuseau) à côté d'une autre ouverte à l'instant, elle aware. Les comparer
    # telles quelles lève dès que deux natures sont ouvertes en même temps.
    return sorted(ouvertes.values(), key=lambda inc: (en_utc(inc.detectee_at), inc.id or 0))


def consigner_avant_refus(
    db: Session,
    *,
    hubspot_deal_id: str,
    natures_verifiees: Iterable[str],
    constats: Iterable[Constat],
    request: Any = None,
) -> None:
    """Comme `synchroniser`, puis **valide** — pour une opération qui va lever une erreur.

    Sans ce `commit`, le refus annulerait la transaction et le constat avec lui : l'écran des
    incohérences ne verrait jamais les créations refusées ni les resynchronisations bloquées.
    À appeler **avant toute autre écriture** de l'opération (voir la docstring du module).
    """
    synchroniser(
        db,
        hubspot_deal_id=hubspot_deal_id,
        natures_verifiees=natures_verifiees,
        constats=constats,
        request=request,
    )
    db.commit()
