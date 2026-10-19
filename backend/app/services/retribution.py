"""Rétribution des intervenants fixée depuis la carte — GEN-08 (cahier §5.5).

Le taux d'un intervenant est la part du prix du JEH facturé au client qui lui revient. Il se
règle dans la fenêtre « Rétribution » de la section « Gestion intervenants », comme les frais
dans la fenêtre « Frais » (`services/frais.py`) : lecture à l'ouverture, écriture à la
confirmation, chacune précédée d'une resynchronisation (MET-10) — la liste des intervenants est
celle du CRM à l'instant, et une étude incohérente avec sa transaction est refusée.

Un document qui imprime le taux (RM, ARM) ne le règle pas : il le lit dans le JSON d'étude, et
sa génération est refusée tant qu'il n'est pas fixé (GEN-04, `resolution_balises`).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import (
    TAUX_RETRIBUTION_USUEL_MAX_POURCENT,
    TAUX_RETRIBUTION_USUEL_MIN_POURCENT,
)
from app.core.errors import TYPE_CONFIRMATION_REQUISE, champ_refuse
from app.schemas.etude_json import EtudeJsonV4
from app.schemas.retribution import FenetreRetributionOut, TauxRetributionOut
from app.services import etudes_json, synchronisation_action

logger = logging.getLogger(__name__)


def taux_inhabituel(taux_pourcent: int) -> bool:
    """Un taux hors de l'intervalle usuel : l'interface avertit, le serveur accepte (GEN-08)."""
    return not (
        TAUX_RETRIBUTION_USUEL_MIN_POURCENT <= taux_pourcent <= TAUX_RETRIBUTION_USUEL_MAX_POURCENT
    )


def pourcentage(taux: float | None) -> int | None:
    """Fraction du JSON d'étude (`0.55`) → pourcentage de la fenêtre (`55`).

    Arrondi : la fenêtre se règle par pas de 1 %, et un taux corrigé à la main dans le JSON
    (MET-17) peut porter une fraction plus fine. C'est le contrôle qui arrondit, pas le JSON —
    la valeur persistée reste celle qui a été écrite.
    """
    return None if taux is None else round(taux * 100)


def fenetre_out(etude_id: int, modele: EtudeJsonV4) -> FenetreRetributionOut:
    """La fenêtre de GEN-08 : un contrôle par intervenant, pré-rempli avec les taux enregistrés.

    L'ordre est celui du bloc Personnes, donc celui de HubSpot : la fenêtre ne réordonne rien,
    et deux ouvertures successives montrent les mêmes contrôles dans le même ordre.

    `nb_jeh` est le total calculé de l'intervenant (MET-06) — ce que le taux rétribue ; `null`
    quand aucune phase ne le cite encore. `inhabituel` ne porte que sur un taux **déjà fixé** :
    un contrôle vide n'a rien d'inhabituel, il est à remplir.
    """
    jeh = {entree.hubspot_contact_id: entree.nb_jeh for entree in modele.totaux.jeh_par_intervenant}
    return FenetreRetributionOut(
        etude_id=etude_id,
        taux=[
            TauxRetributionOut(
                hubspot_contact_id=intervenant.hubspot_contact_id,
                taux_pourcent=taux,
                nb_jeh=jeh.get(intervenant.hubspot_contact_id),
                inhabituel=taux is not None and taux_inhabituel(taux),
            )
            for intervenant in modele.personnes.intervenants
            for taux in [pourcentage(intervenant.taux_retribution)]
        ],
    )


async def lire(
    db: Session, *, etude_id: int, principal: Principal, request: Any = None
) -> EtudeJsonV4:
    """Taux de l'étude après resynchronisation (MET-10) : les intervenants sont ceux du CRM."""
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_RETRIBUTION,
        principal=principal,
        request=request,
    )
    return resynchronisation.modele


async def confirmer(
    db: Session,
    *,
    etude_id: int,
    taux: Sequence[tuple[str, int]],
    confirmation: bool,
    principal: Principal,
    request: Any = None,
) -> EtudeJsonV4:
    """Écrit dans le JSON d'étude les taux confirmés (GEN-08) et les journalise.

    C'est l'une des **quatre seules voies** d'écriture du JSON hors de l'admin (MET-17), avec la
    resynchronisation, l'application d'un phasage et la fixation des frais : elle passe donc par
    `etudes_json`, comme les trois autres, et n'écrit que le taux de chaque intervenant — aucun
    autre bloc.

    `confirmation` est exigée **ici**, avant toute lecture de HubSpot et toute écriture : un
    refus écrit dans le routeur serait une garde qu'un second appelant pourrait oublier.

    Un taux **inhabituel** (< 50 % ou > 60 %) est **accepté et journalisé** : l'avertissement
    est affaire d'interface (GEN-08), et refuser ici un taux que le cahier dit possible
    bloquerait une négociation légitime.

    Refus : `422` sur `confirmation` si elle manque ; `502` / `409` de MET-10 ; `422` sur `taux`
    si un identifiant de contact n'est pas intervenant de l'étude — fixer le taux de quelqu'un
    qui n'y intervient pas n'a pas de sens, et le bloc Personnes est la seule liste qui fasse
    foi (MET-11).

    Rend le **modèle validé** de ce qui vient d'être écrit, et lui seul : l'appelant sert la
    fenêtre à jour sans rien relire, avec l'identifiant d'étude qu'il a déjà.
    """
    if not confirmation:
        raise champ_refuse(
            "confirmation",
            "Les taux de rétribution doivent être confirmés avant d'être enregistrés.",
            type_=TYPE_CONFIRMATION_REQUISE,
        )
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_RETRIBUTION,
        principal=principal,
        request=request,
    )
    demandes = dict(taux)
    connus = {
        intervenant.hubspot_contact_id
        for intervenant in resynchronisation.modele.personnes.intervenants
    }
    if inconnus := sorted(set(demandes) - connus):
        await run_in_threadpool(db.commit)
        raise champ_refuse(
            "taux",
            "Un taux a été fourni pour un contact qui n'est pas intervenant de l'étude : "
            "rouvrez la fenêtre de rétribution, la liste vient d'être resynchronisée.",
            type_="intervenant_hors_etude",
            hubspot_contact_ids=inconnus,
        )

    return await run_in_threadpool(
        _ecrire,
        db,
        etude_id=etude_id,
        demandes=demandes,
        principal=principal,
        request=request,
    )


def _ecrire(
    db: Session,
    *,
    etude_id: int,
    demandes: Mapping[str, int],
    principal: Principal,
    request: Any,
) -> EtudeJsonV4:
    inhabituels = sorted(
        contact for contact, pourcent in demandes.items() if taux_inhabituel(pourcent)
    )
    if inhabituels:
        logger.warning(
            "taux de rétribution inhabituels confirmés",
            extra={
                "etude_id": etude_id,
                "nb_inhabituels": len(inhabituels),
                "taux_pourcent": sorted(demandes.values()),
            },
        )
    # La ligne écrite ne sert pas ici : la fenêtre de rétribution se sert du modèle validé.
    _, modele = etudes_json.appliquer_retribution(
        db,
        etude_id=etude_id,
        taux={contact: pourcent / 100 for contact, pourcent in demandes.items()},
        inhabituels=inhabituels,
        principal=principal,
        request=request,
    )
    return modele
