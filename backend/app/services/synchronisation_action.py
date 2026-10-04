"""Synchronisation à l'action — MET-10 (cahier §5.4.4).

**Avant toute action ETIC Docs qui lit ou écrit le JSON d'étude** — génération d'un document
(GEN-03), lancement, revérification ou application d'une analyse de phasage (§5.6), confirmation
de la rétribution (GEN-08) —, le JSON est resynchronisé avec HubSpot. Si HubSpot est
indisponible, ou si l'étude est incohérente avec sa transaction (§5.1.1), **l'action est
refusée** : rien n'est écrit, et l'erreur dit quoi corriger.

*Justification* : ces actions produisent des documents contractuels. Un devis imprimé depuis un
JSON périmé, ou depuis une étude dont la transaction dit autre chose, est une erreur qui sort du
système — elle part chez le client. Mieux vaut refuser l'action que produire le mauvais document.

Deux refus, deux natures :

- la resynchronisation elle-même refuse une transaction **renommée**, d'un **type
  contradictoire** ou **introuvable** (MET-15, §5.1.1), et consigne l'incohérence avant de lever
  (`etudes_json.resynchroniser`) ; un CRM indisponible sort en `502` (NFR-06) ;
- une incohérence qui **survit** à la resynchronisation — en pratique un phasage incohérent avec
  la transaction (§5.6), que la resynchronisation ne réécrit pas — fait refuser l'action ici.

**L'import d'un document passe ici comme les autres** (§5.1.1, 2026-09-24). Il en était
dispensé — l'import était maintenu, la resynchronisation sautée — au motif que le dossier Drive
était désigné par l'identifiant **en base**, que rien ne modifie. Ce motif est tombé avec les
documents intervenants : leur dossier s'appelle « Prénom Nom », lu dans HubSpot et jamais
stocké (MET-18, INT-03). Sans le CRM, il n'y a pas de dossier où déposer. Une règle unique vaut
mieux qu'une exception dont la justification ne tient plus.
"""

from __future__ import annotations

import logging
from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.errors import AppError, conflict
from app.integrations.hubspot import HubSpotClient
from app.models import EtudeJson
from app.schemas.etude_json import EtudeJsonV2
from app.services import etudes_json, incoherences

logger = logging.getLogger(__name__)

#: `details.raison` d'une action refusée faute de cohérence (MET-10) : chaîne machine stable,
#: sur laquelle l'admin et la carte branchent leur message. Le code d'erreur reste `conflict` —
#: l'état de l'étude contredit l'action demandée.
RAISON_ETUDE_INCOHERENTE: Final[str] = "etude_incoherente"

#: Actions couvertes par MET-10, telles qu'elles se nomment dans les journaux. Chaque action du
#: Lot 2 passe la sienne : un refus doit dire **ce qui** a été refusé, pas seulement que ça l'a
#: été. La liste n'est pas une liste contrôlée en base — c'est un vocabulaire de journalisation.
ACTION_GENERATION: Final[str] = "generation_document"
ACTION_PHASAGE: Final[str] = "analyse_phasage"
ACTION_RETRIBUTION: Final[str] = "confirmation_retribution"
ACTION_IMPORT: Final[str] = "import_document"
ACTION_FRAIS: Final[str] = "frais_etude"


def _refus_incoherent(numero: str, natures: list[str]) -> AppError:
    """Refus d'agir sur une étude restée incohérente avec sa transaction (MET-10)."""
    citees = ", ".join(libelles.libelle(libelles.NATURES_INCOHERENCE, nature) for nature in natures)
    return conflict(
        f"L'étude {numero} est incohérente avec sa transaction HubSpot ({citees}) : "
        "corrigez-la avant de relancer cette action.",
        raison=RAISON_ETUDE_INCOHERENTE,
        numero=numero,
        natures=natures,
    )


def _natures_ouvertes(db: Session, hubspot_deal_id: str) -> list[str]:
    return [
        incoherence.nature
        for incoherence in incoherences.ouvertes_pour_transaction(db, hubspot_deal_id)
    ]


def _refuser_si_incoherente(
    db: Session, *, etude_id: int, hubspot_deal_id: str, numero: str, action: str
) -> None:
    """Valide la resynchronisation faite, puis refuse si une incohérence reste ouverte.

    Le `commit` avant le refus suit la règle de `incoherences.consigner_avant_refus` : la
    resynchronisation a **eu lieu**, avec son entrée d'audit (MET-09), et l'incohérence qu'elle
    a constatée doit apparaître dans l'écran de l'admin. Sans lui, le refus de l'action annulerait
    les deux, et l'utilisateur lirait « étude incohérente » sans trouver nulle part laquelle.
    C'est l'action, elle, qui n'écrit rien : elle n'a pas encore commencé.
    """
    natures = _natures_ouvertes(db, hubspot_deal_id)
    if not natures:
        return
    db.commit()
    logger.warning(
        "action refusée : étude incohérente avec sa transaction",
        extra={"etude_id": etude_id, "action": action, "natures": natures},
    )
    raise _refus_incoherent(numero, natures)


async def resynchroniser_avant(
    db: Session,
    *,
    etude_id: int,
    action: str,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> tuple[EtudeJson, EtudeJsonV2]:
    """Resynchronise le JSON d'étude, ou refuse l'action — **à appeler avant toute écriture**.

    Rend la ligne fraîchement synchronisée et son modèle validé : l'appelant travaille sur la
    donnée à jour sans la relire. Lève, sans que l'action ait rien écrit :

    - `502 external_service_unavailable` — HubSpot indisponible (NFR-06) ;
    - `409 study_number_mismatch` / `409 contract_type_mismatch` / `404 not_found` — la
      transaction a été renommée, son type contredit l'étude, ou elle a disparu (§5.1.1) ;
    - `409 conflict` (`details.raison = "etude_incoherente"`) — une incohérence survit à la
      resynchronisation.

    `action` nomme l'action refusée dans les journaux (`ACTION_*`).
    """
    ligne, modele = await etudes_json.resynchroniser(
        db, etude_id=etude_id, principal=principal, hubspot=hubspot, request=request
    )
    await run_in_threadpool(
        _refuser_si_incoherente,
        db,
        etude_id=etude_id,
        hubspot_deal_id=modele.etude.hubspot_deal_id,
        numero=modele.etude.numero,
        action=action,
    )
    logger.info(
        "JSON d'étude resynchronisé avant une action",
        extra={"etude_id": etude_id, "action": action},
    )
    return ligne, modele
