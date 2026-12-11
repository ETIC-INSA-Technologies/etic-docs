"""Synchronisation à l'action — MET-10 (cahier §5.4.4).

**Avant toute action ETIC Docs qui lit ou écrit le JSON d'étude** — génération d'un document
(GEN-03), dépôt, revérification, complément ou application d'une analyse de phasage (§5.6),
lecture ou confirmation de la rétribution (GEN-08), lecture ou fixation des frais, import d'un
document, canal Slack des intervenants (HUB-14) —, le JSON est resynchronisé avec HubSpot. Si
HubSpot est indisponible, ou si l'étude est incohérente avec sa transaction (§5.1.1), **l'action
est refusée** : rien n'est écrit, et l'erreur dit quoi corriger — sauf les exceptions du phasage
et de la fenêtre de génération, plus bas.

*Justification* : ces actions produisent des documents contractuels. Un devis imprimé depuis un
JSON périmé, ou depuis une étude dont la transaction dit autre chose, est une erreur qui sort du
système — elle part chez le client. Mieux vaut refuser l'action que produire le mauvais document.

Deux refus, deux natures :

- la resynchronisation elle-même refuse une transaction **renommée**, d'un **type
  contradictoire** ou **introuvable** (MET-15, §5.1.1), et consigne l'incohérence avant de lever
  (`etudes_json.resynchroniser`) ; un CRM indisponible sort en `502` (NFR-06) ;
- une incohérence qui **survit** à la resynchronisation — en pratique un contenu incohérent avec
  la transaction (§5.6), que la resynchronisation ne réécrit pas — fait refuser l'action ici.

**Exception : le phasage face à sa propre incohérence** (MET-10, 2026-10-04). Une incohérence
`contenu_incoherent` **seule** ne refuse pas les actions de phasage (`ACTION_PHASAGE` : dépôt,
revérification, complément, application). Elle s'ouvre dès que HubSpot change sous un phasage
appliqué — un avenant qui modifie le nombre de JEH, un intervenant remplacé —, et c'est en
reprenant le phasage qu'on la corrige. La refuser enfermerait l'étude : plus de dépôt, plus
d'application, et seule une réécriture des phases à la main dans l'éditeur JSON en sortirait.
Le risque que couvre la règle générale n'existe pas ici : une analyse est recontrôlée contre
HubSpot avant toute écriture (PHA-04), et l'application d'une analyse cohérente lève
l'incohérence. Le dépôt d'un phasage passe par l'import d'un document (`documents.importer`),
qui se resynchronise au nom du phasage pour le seul type phasage technique. La rétribution et
l'import de tout autre document restent refusés : ils produiraient ou classeraient un document
sur un phasage faux. Toute autre nature ouverte refuse tout, phasage compris — elle dit que
l'étude elle-même ne désigne plus la bonne transaction —, sauf les deux natures portées par le
JSON seul : `livrables_a_rattacher` (ci-dessous) et `montant_incoherent` (§15.37), qui laisse
ouverts la fixation des frais, le phasage et les fenêtres de la génération.

**Exception de la fenêtre de génération** (GEN-17, décision du 2026-10-19). Le JSON
fait foi ; un JSON qui ne concorde pas avec HubSpot — total des JEH facturés, prix total,
intervenant non associé — ou avec lui-même — la répartition des JEH d'une phase — refuse la
**génération** (`ACTION_GENERATION`), comme toute action. Mais la fenêtre de correction écrit ces
phases : refuser de l'ouvrir enfermerait l'étude dans l'incohérence qu'elle vient d'enregistrer.
Une incohérence `contenu_incoherent` seule ne refuse donc ni **l'enregistrement d'une
correction** (`ACTION_CORRECTION`, la fenêtre comme l'onglet « Contenu » de la carte : le
commercial ne perd jamais son travail, et une correction qui rétablit la concordance la lève),
ni celui de **l'acompte** (`ACTION_ACOMPTE`) ou du **type
de client** (`ACTION_TYPE_CLIENT`), autres fenêtres de la génération qui écrivent le JSON, ou
des **recettes de l'échéancier** (`ACTION_RECETTES`), qui écrit l'étude, ni
**l'aperçu** (`ACTION_APERCU`) : il sert les
demandes de la fenêtre, mais annonce la génération impossible, avec l'incohérence rédigée
(`generation.preparation`, `incoherences_ouvertes`). On génère ou non selon l'état du JSON face
à HubSpot, jamais selon l'écran ouvert : admin et carte appliquent la même règle.

**Contrôles internes** (décision du 2026-10-20, GEN-16 : « tous les contrôles internes
sont bloquants »). Un livrable sans phase, un élément à fournir par le client sans aucune, ou un
rattachement à une phase que l'étude n'a pas, sont des contrôles de `contenu_incoherent`
(`coherence_json.controles_rattachement_en_echec`) : ils refusent toute génération, et la
fenêtre de correction, qui les répare, reste ouverte avec son aperçu, comme pour la
répartition des JEH.

**Nature non bloquante** (2026-10-19, MET-20). Un document dont le livrable a disparu
(`livrables_a_rattacher`) est signalé avec les autres incohérences, mais ne refuse **aucune**
action d'ici : seule la régénération de ce document est refusée
(`documents.verifier_livrable`), en le nommant.

Ces exceptions tiennent dans une seule table, `ACTIONS_TOLERANTES` (nature → actions qu'elle ne
refuse pas), que lisent `refuse` et `actions_fermees` — cette dernière servie à la carte.

**L'import d'un document passe ici comme les autres** (§5.1.1, 2026-09-24). Il en était
dispensé — l'import était maintenu, la resynchronisation sautée — au motif que le dossier Drive
était désigné par l'identifiant **en base**, que rien ne modifie. Ce motif est tombé avec les
documents intervenants : leur dossier s'appelle « Prénom Nom », lu dans HubSpot et jamais
stocké (MET-18, INT-03). Sans le CRM, il n'y a pas de dossier où déposer. Une règle unique vaut
mieux qu'une exception dont la justification ne tient plus.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace
from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.constants import (
    INCOHERENCE_CONTENU_INCOHERENT,
    INCOHERENCE_LIVRABLES_A_RATTACHER,
    INCOHERENCE_MONTANT_INCOHERENT,
)
from app.core.errors import AppError, conflict
from app.core.logging import HORS_JOURNAL_ERREURS
from app.integrations.hubspot import HubSpotClient
from app.models import Incoherence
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
ACTION_ACOMPTE: Final[str] = "acompte_generation"
ACTION_CORRECTION: Final[str] = "correction_generation"
ACTION_APERCU: Final[str] = "apercu_generation"
ACTION_TYPE_CLIENT: Final[str] = "type_client_generation"
ACTION_SYNTHESE_CC: Final[str] = "synthese_cc_generation"
ACTION_RECETTES: Final[str] = "recettes_generation"
#: Canal Slack des intervenants (HUB-14) : il invite les intervenants du bloc Personnes, que
#: seule une étude cohérente avec sa transaction désigne sûrement. Aucune exception.
ACTION_CANAL_SLACK: Final[str] = "canal_slack"
ACTIONS: Final[tuple[str, ...]] = (
    ACTION_GENERATION,
    ACTION_PHASAGE,
    ACTION_RETRIBUTION,
    ACTION_IMPORT,
    ACTION_FRAIS,
    ACTION_ACOMPTE,
    ACTION_CORRECTION,
    ACTION_APERCU,
    ACTION_TYPE_CLIENT,
    ACTION_SYNTHESE_CC,
    ACTION_RECETTES,
    ACTION_CANAL_SLACK,
)

#: Fenêtres de la génération qui écrivent ou servent le JSON ou l'étude sans générer (GEN-17,
#: GEN-18, GEN-14, GEN-20, GEN-13) : elles réparent une incohérence, ou disent pourquoi la
#: génération est refusée.
ACTIONS_FENETRE_GENERATION: Final[frozenset[str]] = frozenset(
    {
        ACTION_CORRECTION,
        ACTION_ACOMPTE,
        ACTION_APERCU,
        ACTION_TYPE_CLIENT,
        ACTION_SYNTHESE_CC,
        ACTION_RECETTES,
    }
)

#: **La** règle de MET-10 : nature d'incohérence → actions qu'elle, ouverte, ne refuse pas. Une
#: nature absente refuse toutes les actions. Le phasage tolère sa propre incohérence, puisque
#: c'est en le reprenant qu'on la corrige (2026-10-04) ; les fenêtres de la génération aussi
#: (GEN-17, 2026-10-19) — sa correction la répare, son aperçu dit pourquoi la génération est
#: refusée — un livrable ou un élément client sans phase compris (GEN-16, 2026-10-20). Un
#: document dont le livrable a disparu ne refuse rien d'ici (MET-20) : seule sa régénération
#: est refusée, en le nommant. Un montant qui ne vaut pas le total signé plus les frais
#: (§15.37) refuse la génération, la rétribution et l'import, mais pas la fixation des frais :
#: des frais mal fixés la causent, et c'est en les refixant qu'on la corrige.
ACTIONS_TOLERANTES: Final[dict[str, frozenset[str]]] = {
    INCOHERENCE_CONTENU_INCOHERENT: frozenset({ACTION_PHASAGE, *ACTIONS_FENETRE_GENERATION}),
    INCOHERENCE_LIVRABLES_A_RATTACHER: frozenset(ACTIONS),
    INCOHERENCE_MONTANT_INCOHERENT: frozenset(
        {ACTION_FRAIS, ACTION_PHASAGE, *ACTIONS_FENETRE_GENERATION}
    ),
}


def refuse(nature: str, action: str) -> bool:
    """Vrai si une incohérence de cette nature, ouverte, refuse l'action (MET-10)."""
    return action not in ACTIONS_TOLERANTES.get(nature, frozenset())


def actions_fermees(nature: str) -> list[str]:
    """Les actions qu'une incohérence de cette nature, ouverte, refuse — ce que la carte lit pour
    fermer ou non ses fenêtres, avant même de les ouvrir. Vide : elle ne refuse rien."""
    return [action for action in ACTIONS if refuse(nature, action)]


def _refus_incoherent(numero: str, fermantes: Sequence[Incoherence]) -> AppError:
    """Refus d'agir sur une étude restée incohérente avec sa transaction (MET-10). Il cite les
    incohérences sous le titre que leur bandeau affiche, et renvoie à leur consigne."""
    titres = [
        libelles.libelle_incoherence(incoherence.nature, incoherence.details or {})
        for incoherence in fermantes
    ]
    consigne = (
        "suivez d'abord sa consigne" if len(titres) == 1 else "suivez d'abord leurs consignes"
    )
    return conflict(
        f"L'étude {numero} est incohérente avec sa transaction HubSpot ({', '.join(titres)}) : "
        f"{consigne}, puis relancez cette action.",
        raison=RAISON_ETUDE_INCOHERENTE,
        numero=numero,
        natures=[incoherence.nature for incoherence in fermantes],
    )


def _refuser_si_incoherente(
    db: Session, *, etude_id: int, hubspot_deal_id: str, numero: str, action: str
) -> tuple[Incoherence, ...]:
    """Refuse l'action si une incohérence ouverte la refuse (`refuse`) ; rend sinon les
    incohérences ouvertes, toutes tolérées par l'action.

    Le refus cite toutes les natures ouvertes qui ferment une action, tolérées comprises : il dit
    tout ce qu'il y a à corriger. Le `commit` avant le refus suit la règle de
    `incoherences.consigner_avant_refus` : la resynchronisation a **eu lieu**, avec son entrée
    d'audit (MET-09), et l'incohérence qu'elle a constatée doit apparaître dans l'écran de
    l'admin. Sans lui, le refus de l'action annulerait les deux, et l'utilisateur lirait « étude
    incohérente » sans trouver nulle part laquelle. C'est l'action, elle, qui n'écrit rien : elle
    n'a pas encore commencé.
    """
    ouvertes = tuple(incoherences.ouvertes_pour_transaction(db, hubspot_deal_id))
    if not any(refuse(incoherence.nature, action) for incoherence in ouvertes):
        if ouvertes:
            # Exception de MET-10 (docstring du module). Rien à valider en avance : l'action
            # continue dans la même transaction.
            logger.info(
                "action admise malgré une incohérence ouverte qu'elle tolère",
                extra={
                    "etude_id": etude_id,
                    "action": action,
                    "natures": [incoherence.nature for incoherence in ouvertes],
                },
            )
        return ouvertes
    fermantes = [incoherence for incoherence in ouvertes if actions_fermees(incoherence.nature)]
    # Lus avant le `commit`, qui expire les incohérences.
    natures = [incoherence.nature for incoherence in fermantes]
    refus = _refus_incoherent(numero, fermantes)
    db.commit()
    # Hors du journal des erreurs : le refus est rendu à l'utilisateur et l'incohérence se
    # traite depuis sa page.
    logger.warning(
        "action refusée : étude incohérente avec sa transaction",
        extra={
            "etude_id": etude_id,
            "action": action,
            "natures": natures,
            HORS_JOURNAL_ERREURS: True,
        },
    )
    raise refus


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
      resynchronisation, hors de celles que l'action tolère (`ACTIONS_TOLERANTES`).

    Les incohérences ouvertes que l'action a tolérées sont rendues avec la resynchronisation
    (`Resynchronisation.incoherences_tolerees`). `action` nomme l'action refusée dans les
    journaux (`ACTION_*`).
    """
    resynchronisation = await etudes_json.resynchroniser(
        db, etude_id=etude_id, principal=principal, hubspot=hubspot, request=request
    )
    admise = await admettre(db, resynchronisation, action=action)
    logger.info(
        "JSON d'étude resynchronisé avant une action",
        extra={"etude_id": etude_id, "action": action},
    )
    return admise


async def admettre(
    db: Session, resynchronisation: etudes_json.Resynchronisation, *, action: str
) -> etudes_json.Resynchronisation:
    """Le contrôle d'incohérence de MET-10 seul, sur une resynchronisation déjà faite : refuse
    l'action (`409 etude_incoherente`) ou rend la resynchronisation avec les incohérences
    ouvertes que l'action tolère.

    Pour l'action qui suit une écriture de la fenêtre de génération — l'aperçu recalculé
    (GEN-17, GEN-18) : l'écriture a pu ouvrir ou lever une incohérence, que ce contrôle relit,
    sans relire HubSpot.
    """
    etude = resynchronisation.modele.etude
    tolerees = await run_in_threadpool(
        _refuser_si_incoherente,
        db,
        etude_id=resynchronisation.ligne.etude_id,
        hubspot_deal_id=etude.hubspot_deal_id,
        numero=etude.numero,
        action=action,
    )
    return replace(resynchronisation, incoherences_tolerees=tolerees)
