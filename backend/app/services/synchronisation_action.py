"""Synchronisation à l'action — MET-10 (cahier §5.4.4).

**Avant toute action ETIC Docs qui lit ou écrit le JSON d'étude** — génération d'un document
(GEN-03), dépôt, revérification, complément ou application d'une analyse de phasage (§5.6),
lecture ou confirmation de la rétribution (GEN-08), lecture ou fixation des frais, import d'un
document —, le JSON est resynchronisé avec HubSpot. Si HubSpot est indisponible, ou si l'étude
est incohérente avec sa transaction
(§5.1.1), **l'action est refusée** : rien n'est écrit, et l'erreur dit quoi corriger — sauf
l'exception du phasage, plus bas.

*Justification* : ces actions produisent des documents contractuels. Un devis imprimé depuis un
JSON périmé, ou depuis une étude dont la transaction dit autre chose, est une erreur qui sort du
système — elle part chez le client. Mieux vaut refuser l'action que produire le mauvais document.

Deux refus, deux natures :

- la resynchronisation elle-même refuse une transaction **renommée**, d'un **type
  contradictoire** ou **introuvable** (MET-15, §5.1.1), et consigne l'incohérence avant de lever
  (`etudes_json.resynchroniser`) ; un CRM indisponible sort en `502` (NFR-06) ;
- une incohérence qui **survit** à la resynchronisation — en pratique un phasage incohérent avec
  la transaction (§5.6), que la resynchronisation ne réécrit pas — fait refuser l'action ici.

**Exception : le phasage face à sa propre incohérence** (MET-10, 2026-10-04). Une incohérence
`phasage_incoherent` **seule** ne refuse pas les actions de phasage (`ACTION_PHASAGE` : dépôt,
revérification, complément, application). Elle s'ouvre dès que HubSpot change sous un phasage
appliqué — un avenant qui modifie le nombre de JEH, un intervenant remplacé —, et c'est en
reprenant le phasage qu'on la corrige. La refuser enfermerait l'étude : plus de dépôt, plus
d'application, et seule une réécriture des phases à la main dans l'éditeur JSON en sortirait.
Le risque que couvre la règle générale n'existe pas ici : une analyse est recontrôlée contre
HubSpot avant toute écriture (PHA-04), et l'application d'une analyse cohérente lève
l'incohérence. Le dépôt d'un phasage passe par l'import d'un document (`documents.importer`),
qui se resynchronise au nom du phasage pour le seul type phasage technique. La génération, la
rétribution et l'import de tout autre document restent refusés : ils produiraient ou
classeraient un document sur un phasage faux. Toute autre nature ouverte refuse tout, phasage
compris — elle dit que l'étude elle-même ne désigne plus la bonne transaction.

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
from app.core.constants import INCOHERENCE_PHASAGE_INCOHERENT
from app.core.errors import AppError, conflict
from app.integrations.hubspot import HubSpotClient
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
ACTION_RETRIBUTION: Final[str] = "retribution"
ACTION_IMPORT: Final[str] = "import_document"
ACTION_FRAIS: Final[str] = "frais_etude"

#: Exception de MET-10 (2026-10-04) : natures d'incohérence qui, **ouvertes seules**, ne refusent
#: pas l'action. Le phasage tolère sa propre incohérence, puisque c'est en le reprenant qu'on la
#: corrige ; une nature hors de cet ensemble, ouverte en même temps, refuse l'action quand même.
NATURES_TOLEREES: Final[dict[str, frozenset[str]]] = {
    ACTION_PHASAGE: frozenset({INCOHERENCE_PHASAGE_INCOHERENT}),
}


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
    tolerees = NATURES_TOLEREES.get(action, frozenset())
    if set(natures) <= tolerees:
        # Exception de MET-10 : l'action est celle qui corrige l'incohérence (docstring du
        # module). Rien à valider en avance : l'action continue dans la même transaction.
        logger.info(
            "action admise malgré une incohérence qu'elle peut corriger",
            extra={"etude_id": etude_id, "action": action, "natures": natures},
        )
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
) -> etudes_json.Resynchronisation:
    """Resynchronise le JSON d'étude, ou refuse l'action — **à appeler avant toute écriture**.

    Rend la ligne fraîchement synchronisée et son modèle validé
    (`etudes_json.Resynchronisation`) : l'appelant travaille sur la donnée à jour sans relire le
    JSON. Qu'il passe le client `hubspot` de son action à ses lectures suivantes, et la
    transaction et les associations lues ici ne seront pas relues (`HubSpotClient`). Lève, sans
    que l'action ait rien écrit :

    - `502 external_service_unavailable` — HubSpot indisponible (NFR-06) ;
    - `409 study_number_mismatch` / `409 contract_type_mismatch` / `404 not_found` — la
      transaction a été renommée, son type contredit l'étude, ou elle a disparu (§5.1.1) ;
    - `409 conflict` (`details.raison = "etude_incoherente"`) — une incohérence survit à la
      resynchronisation, hors de celles que l'action tolère (`NATURES_TOLEREES`).

    `action` nomme l'action refusée dans les journaux (`ACTION_*`).
    """
    resynchronisation = await etudes_json.resynchroniser(
        db, etude_id=etude_id, principal=principal, hubspot=hubspot, request=request
    )
    etude = resynchronisation.modele.etude
    await run_in_threadpool(
        _refuser_si_incoherente,
        db,
        etude_id=etude_id,
        hubspot_deal_id=etude.hubspot_deal_id,
        numero=etude.numero,
        action=action,
    )
    logger.info(
        "JSON d'étude resynchronisé avant une action",
        extra={"etude_id": etude_id, "action": action},
    )
    return resynchronisation
