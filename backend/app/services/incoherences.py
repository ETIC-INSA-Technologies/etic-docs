"""Incohérences entre une étude et sa transaction HubSpot — cahier §5.1.1.

Huit natures (`core/constants.py`) : un identifiant **en double** (une transaction désigne
l'identifiant déjà pris par l'étude d'une autre), un numéro **divergent** (transaction renommée,
MET-15), un type de contrat **contradictoire**, une transaction **introuvable** (supprimée ou
fusionnée dans HubSpot : l'étude ne désigne plus rien), un JSON d'étude **divergent** et un
phasage **incohérent** (les deux nés d'une correction d'administrateur, MET-17 —
`services/coherence_json.py`), plus des livrables **à rattacher** (2026-10-19, MET-20 : un
PVFR dont le livrable a disparu du JSON ; un livrable sans phase relève, lui, de
`contenu_incoherent`), seule nature non bloquante — elle ne refuse aucune action de MET-10
(`synchronisation_action`) —, et un **montant** qui ne vaut pas le total signé plus les frais
(§15.37). Elles se corrigent **dans HubSpot**, ou par une action explicite de la carte ou de
l'admin, dans le sens que l'utilisateur choisit quand les deux ont un sens
(`services/alignement_hubspot.py`) : l'étude suit HubSpot, ou HubSpot reçoit ce que porte
l'étude (montants, type de contrat, dates) ; un écart de totaux du phasage se reprend aussi
dans les phases. Les blocs du JSON se corrigent en outre depuis l'éditeur JSON, ou par une
resynchronisation, qui réécrit les blocs corrigés.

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

from sqlalchemy import Select, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import (
    INCOHERENCE_CONTENU_INCOHERENT,
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_JSON_DIVERGENT,
    INCOHERENCE_LIVRABLES_A_RATTACHER,
    INCOHERENCE_MONTANT_INCOHERENT,
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_TRANSACTION_INTROUVABLE,
    INCOHERENCE_TYPE_CONTRADICTOIRE,
)
from app.core.horloge import en_utc
from app.core.logging import HORS_JOURNAL_ERREURS
from app.models import Etude, Incoherence
from app.schemas.etude import IncoherencePrevue
from app.schemas.incoherence import ElementACorrigerOut, IncoherenceOut, ReparationContenuOut
from app.services import audit, redaction_incoherences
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


#: Ordre de traitement des incohérences ouvertes d'une même étude : d'abord celles qui
#: désignent mal la transaction — elles refusent tout, la resynchronisation et les autres
#: corrections comprises —, puis le JSON divergent, qui refuse toute action, puis ce qui ne
#: refuse que la génération, enfin le document à rattacher, qui ne refuse rien
#: (`synchronisation_action.ACTIONS_TOLERANTES`).
ORDRE_DE_TRAITEMENT: tuple[str, ...] = (
    INCOHERENCE_TRANSACTION_INTROUVABLE,
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_TYPE_CONTRADICTOIRE,
    INCOHERENCE_JSON_DIVERGENT,
    INCOHERENCE_MONTANT_INCOHERENT,
    INCOHERENCE_CONTENU_INCOHERENT,
    INCOHERENCE_LIVRABLES_A_RATTACHER,
)


_RANGS: dict[str, int] = {nature: rang for rang, nature in enumerate(ORDRE_DE_TRAITEMENT)}


def rang_de_traitement(nature: str) -> int:
    """Le rang d'une nature dans `ORDRE_DE_TRAITEMENT` ; une nature inconnue va en dernier."""
    return _RANGS.get(nature, len(_RANGS))


#: Clés de tri acceptées par `lister()` — miroir de `schemas.incoherence.TriIncoherences`.
#: `etude_numero` trie sur l'étude rattachée (jointure externe : une incohérence peut n'en
#: avoir aucune, elle va alors en fin de liste).
TRIS: dict[str, tuple[Any, ...]] = {
    "detectee_at": (Incoherence.detectee_at,),
    # L'ordre où les traiter (« À traiter » de la fiche) : en ordre croissant, la première à
    # corriger d'abord.
    "priorite": (
        case(_RANGS, value=Incoherence.nature, else_=len(_RANGS)),
        Incoherence.detectee_at,
    ),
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


def redaction(incoherence: Incoherence) -> redaction_incoherences.Redaction:
    """Comparaison « ETIC Docs / HubSpot » et consigne d'une incohérence consignée."""
    return redaction_incoherences.rediger(
        incoherence.nature,
        incoherence.details or {},
        hubspot_deal_id=incoherence.hubspot_deal_id,
    )


def reparation_contenu(
    texte: redaction_incoherences.Redaction,
) -> ReparationContenuOut | None:
    """La correction du contenu qu'une incohérence rédigée propose (répartition des JEH,
    rattachement aux phases, GEN-16) : son bouton, sur la carte comme dans l'admin."""
    correction = texte.correction
    if correction is None:
        return None
    return ReparationContenuOut(
        libelle=correction.libelle,
        elements=[
            ElementACorrigerOut(type=type_, rang=rang)  # type: ignore[arg-type]
            for type_, rang in correction.elements
        ],
        phases=correction.phases,
        cible=correction.cible,
    )


def redaction_constat(constat: Constat) -> redaction_incoherences.Redaction:
    """Rédaction d'un écart **pas encore consigné** — ce qu'annonce une simulation (MET-17).

    Même rédacteur que `redaction` : ce qui est annoncé avant confirmation doit être mot pour
    mot ce que l'écran des incohérences affichera ensuite.
    """
    return redaction_incoherences.rediger(constat.nature, constat.details)


def _annonce(
    nature: str, details: Mapping[str, Any], texte: redaction_incoherences.Redaction
) -> IncoherencePrevue:
    return IncoherencePrevue(
        nature=nature,  # type: ignore[arg-type]
        comparaison=texte.comparaison,
        message=texte.message,
        details=dict(details),
    )


def annonce(constat: Constat) -> IncoherencePrevue:
    """Un écart pas encore consigné, tel qu'il s'annonce : ce qu'une édition du JSON créerait
    (MET-17), ce qu'une correction de la fenêtre de génération vient de créer (GEN-17)."""
    return _annonce(constat.nature, constat.details, redaction_constat(constat))


def annonce_ouverte(incoherence: Incoherence) -> IncoherencePrevue:
    """Une incohérence consignée, dans la même forme et rédigée comme l'écran des incohérences
    la rédige : celle qu'un aperçu de génération a tolérée, et qui refuse la génération."""
    return _annonce(incoherence.nature, incoherence.details or {}, redaction(incoherence))


def incoherences_out(db: Session, lignes: Sequence[Incoherence]) -> list[IncoherenceOut]:
    """Sérialisation, numéro d'étude résolu en **une** requête pour toute la liste."""
    ids = {ligne.etude_id for ligne in lignes if ligne.etude_id is not None}
    numeros = (
        dict(db.execute(select(Etude.id, Etude.numero).where(Etude.id.in_(ids))).all())
        if ids
        else {}
    )
    sorties = []
    for ligne in lignes:
        texte = redaction(ligne)
        sorties.append(
            IncoherenceOut(
                id=ligne.id,
                nature=ligne.nature,  # type: ignore[arg-type]
                hubspot_deal_id=ligne.hubspot_deal_id,
                etude_id=ligne.etude_id,
                etude_numero=numeros.get(ligne.etude_id),
                comparaison=texte.comparaison,
                message=texte.message,
                details=dict(ligne.details or {}),
                reparation_contenu=reparation_contenu(texte),
                destination=texte.destination,
                resynchronisable=texte.resynchronisable,
                contacts_a_associer=redaction_incoherences.contacts_a_associer(
                    ligne.nature, ligne.details or {}
                ),
                detectee_at=ligne.detectee_at,
                verifiee_at=ligne.verifiee_at,
                levee_at=ligne.levee_at,
            )
        )
    return sorties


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
            # Un état des données, traité et levé depuis sa page, pas un incident à marquer
            # traité une seconde fois dans le journal des erreurs.
            HORS_JOURNAL_ERREURS: True,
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
