"""Fenêtre de correction des phases, des livrables et des éléments client — GEN-17 (§5.7).

La génération d'une PC, d'une CE, d'un BC ou d'un PVF propose de corriger les listes que fixe la
nature du document (`core/natures.listes_corrigees`) : l'aperçu les sert, pré-remplies du JSON
d'étude (`demandes.corrections`). Confirmer la fenêtre **écrit les corrections dans le JSON**, à
part et avant la génération (décision du 2026-10-19) : un échec de la génération qui suit ne
perd jamais une correction enregistrée.

Séquence de `enregistrer` — la confirmation, puis celle des autres fenêtres
(`fenetre.enregistrer_fenetre`) :

1. la confirmation — l'avertissement bref « le JSON d'étude sera modifié » a été lu — sinon
   `422`, avant toute lecture ;
2. le type : générable pour l'étude, et sa nature fait corriger les listes envoyées — sinon
   `422` sur la liste refusée —, puis le document d'origine d'un avenant (le BC d'un BC
   rectificatif). Rien n'est encore lu dans HubSpot ;
3. la **resynchronisation** (MET-10), au nom de la correction : elle tolère un phasage
   incohérent seul, puisque c'est elle qui le répare (`ACTION_CORRECTION`) ;
4. l'écriture (`etudes_json.corriger`) : validation (MET-07), recalcul (MET-06), incohérences
   ouvertes ou levées — **annoncées, sans refuser l'écriture** (MET-17) — et journal
   (`json.correction`).
   Elle est validée aussitôt ;
5. l'**aperçu recalculé** de la même cible, sur la ligne écrite et la transaction déjà lue :
   sans seconde resynchronisation ni lecture de HubSpot, seul le contrôle d'incohérence de
   l'aperçu est rejoué (`synchronisation_action.admettre`) — la correction a pu ouvrir ou lever
   un phasage incohérent.

**Enregistrer, puis bloquer** (décision de Lino du 2026-10-19). Une incohérence de phasage que
la correction crée est enregistrée avec elle et annoncée ; l'aperçu recalculé dit alors la
génération impossible, avec le motif, et la génération la refuse (MET-10) jusqu'à ce que JSON
et transaction concordent — par une nouvelle correction, ou dans HubSpot. Une correction qui
rétablit la concordance lève l'incohérence, et l'aperçu qu'elle rend redevient générable.

**Exception, refuser avant d'écrire** (décision de Lino du 2026-10-21) : à plusieurs
intervenants, une répartition qui en omet un de la transaction relue — ajouté dans HubSpot
pendant que la fenêtre était ouverte — est refusée en `409 correction_incoherente` sans rien
écrire (`etudes_json.refuser_repartition_non_couvrante`) : écrite, elle donnerait 0 JEH en
silence à l'intervenant omis. L'admin et la carte relancent alors l'aperçu, qui ajoute
l'intervenant à l'éditeur, saisie gardée. Des JEH donnés à un contact qui n'est plus
intervenant suivent la règle commune : enregistrés, puis signalés.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles, natures
from app.core.errors import TYPE_CONFIRMATION_REQUISE, AppError, champ_refuse
from app.integrations.base import IntegrationError
from app.integrations.hubspot import HubSpotClient
from app.models import Etude, EtudeJson, Incoherence, TypeDocument
from app.schemas.corrections import ElementClientCorrigeIn, LivrableCorrigeIn, PhaseCorrigeeIn
from app.schemas.etude_json import EtudeJsonV6
from app.schemas.generation import CorrectionGenerationOut
from app.services import (
    audit,
    etudes,
    etudes_json,
    incoherences,
    montants_hubspot,
    synchronisation_action,
)
from app.services.generation.fenetre import enregistrer_fenetre
from app.services.generation.preparation import Apercu
from app.services.generation.sorties import apercu_out

logger = logging.getLogger(__name__)

#: `details.errors[0].type` d'une liste que la nature du type ne fait pas corriger.
TYPE_LISTE_NON_CORRIGEE: Final[str] = "liste_non_corrigee"


@dataclass(frozen=True, slots=True)
class Enregistrement:
    """Issue d'une correction : l'aperçu recalculé et les incohérences créées (GEN-17)."""

    apercu: Apercu
    constats_crees: list[incoherences.Constat]


def _exiger_listes(
    type_document: TypeDocument,
    *,
    phases: Sequence[PhaseCorrigeeIn] | None,
    livrables: Sequence[LivrableCorrigeIn] | None,
    elements_client: Sequence[ElementClientCorrigeIn] | None,
) -> None:
    """La nature du type fait corriger chaque liste envoyée, et une liste au moins est
    envoyée — sinon `422` sur la liste refusée."""
    corrigees = natures.listes_corrigees(type_document.nature)
    envoyees = (
        (natures.LISTE_PHASES, phases),
        (natures.LISTE_LIVRABLES, livrables),
        (natures.LISTE_ELEMENTS_CLIENT, elements_client),
    )
    for liste, valeur in envoyees:
        if valeur is not None and liste not in corrigees:
            libelle = libelles.libelle(libelles.CHAMPS_PHASAGE, liste)
            raise champ_refuse(
                liste,
                f"La génération d'un document « {type_document.code} » ne corrige pas les "
                f"{libelle}.",
                type_=TYPE_LISTE_NON_CORRIGEE,
            )
    if all(valeur is None for _, valeur in envoyees):
        raise champ_refuse(
            "phases", "Aucune correction à enregistrer.", type_=TYPE_LISTE_NON_CORRIGEE
        )


async def _porter_dans_hubspot(
    db: Session,
    hubspot: HubSpotClient,
    *,
    etude_id: int,
    correction: etudes_json.Correction,
    principal: Principal,
    request: Any,
) -> etudes_json.Correction:
    """Écrit dans HubSpot les lignes et les montants des phases corrigées (§15.41, MET-19) — la
    ligne fait foi, et une correction qu'elle ne porterait pas serait défaite par la
    resynchronisation suivante —, puis resynchronise.

    La correction est déjà validée : une panne ici ne la défait pas, et la session est remise au
    propre (`rollback`). Deux pannes, deux suites :

    - **à l'écriture** (`montants_hubspot.envoyer`) : la correction n'est pas — ou pas toute —
      dans HubSpot (des lignes écrites avant la panne sont journalisées). La phase corrigée,
      déliée de sa ligne (`lignes_hubspot.delier_modifiees`), reste signalée sans ligne jusqu'à
      l'alignement des montants ;
    - **à la resynchronisation qui suit** une écriture acceptée — et auditée, l'audit est déjà
      validé : HubSpot porte la correction ; seul le JSON a une synchronisation de retard (les
      lignes créées n'y sont pas encore reliées), que la suivante rattrape.

    Dans les deux cas, les incohérences annoncées sont celles de la correction. Écriture et
    resynchronisation faites, ce sont celles qu'elle laisse **après** l'écriture, pour cette
    étude : une phase sans ligne que l'écriture a reliée n'en est pas une.
    """
    try:
        regles = await run_in_threadpool(montants_hubspot.regles_etude, db, correction.modele)
        ecrite = await montants_hubspot.envoyer(
            db,
            hubspot,
            etude_id=etude_id,
            cible=montants_hubspot.cible(correction.modele, regles),
            action=audit.ACTION_CORRECTION_HUBSPOT,
            details={},
            principal=principal,
            request=request,
        )
    except (AppError, IntegrationError) as erreur:
        await run_in_threadpool(db.rollback)
        logger.warning(
            "correction des phases non écrite dans HubSpot",
            extra={"etude_id": etude_id, "erreur": repr(erreur)},
        )
        return correction
    if ecrite is None:
        return correction
    try:
        resynchronisee = await montants_hubspot.resynchroniser_apres(
            db, hubspot, etude_id=etude_id, ecrite=ecrite, principal=principal, request=request
        )
    except Exception as erreur:
        await run_in_threadpool(db.rollback)
        logger.warning(
            "correction des phases écrite dans HubSpot, resynchronisation en échec",
            extra={"etude_id": etude_id, "erreur": repr(erreur)},
        )
        return correction
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    ouvertes = await run_in_threadpool(
        incoherences.ouvertes_pour_transaction, db, etude.hubspot_deal_id
    )
    return etudes_json.Correction(
        ligne=resynchronisee.ligne,
        modele=resynchronisee.modele,
        constats_crees=_restees(ouvertes, etude_id=etude_id, creees=correction.constats_crees),
    )


def _restees(
    ouvertes: Iterable[Incoherence], *, etude_id: int, creees: Iterable[incoherences.Constat]
) -> list[incoherences.Constat]:
    """Les incohérences que la correction a ouvertes, telles qu'elles restent sur la transaction
    écrite — une incohérence dont l'écriture a résorbé l'écart n'est plus citée —, de cette
    étude seule. Des `details` vides se lisent comme un dictionnaire vide."""
    natures_creees = {constat.nature for constat in creees}
    return [
        incoherences.Constat(
            nature=ouverte.nature, etude_id=ouverte.etude_id, details=dict(ouverte.details or {})
        )
        for ouverte in ouvertes
        if ouverte.etude_id == etude_id and ouverte.nature in natures_creees
    ]


async def enregistrer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    phases: Sequence[PhaseCorrigeeIn] | None,
    livrables: Sequence[LivrableCorrigeIn] | None,
    confirmation: bool,
    principal: Principal,
    elements_client: Sequence[ElementClientCorrigeIn] | None = None,
    hubspot_contact_id: str | None = None,
    livrable_id: str | None = None,
    document_parent_id: int | None = None,
    request: Any = None,
) -> Enregistrement:
    """Écrit les corrections de la fenêtre dans le JSON d'étude, puis rend l'aperçu recalculé.

    `hubspot_contact_id`, `livrable_id`, `document_parent_id` : la cible de l'aperçu — ses
    désignations et le document d'origine d'un avenant qui fait corriger les listes (le BC d'un
    BC rectificatif) —, reprise par l'aperçu recalculé, comme pour l'acompte et le type de
    client.

    Refus, tous avant l'écriture, dans cet ordre : `422` sur `confirmation` ; `404` étude ou
    type ; `400` type archivé ; `409` type sans template ; `422` sur une liste que la nature du
    type ne corrige pas ; ceux du document d'origine (`avenants.verifier_parent`) ; `502` /
    `409` de MET-10 ; `422` sur `phases` si leur nombre a changé (`nombre_de_phases`) ; `409
    correction_incoherente` si, à plusieurs intervenants, la répartition en omet un de la
    transaction relue ; `json_schema_invalid` (422) pour un livrable
    à l'identifiant inconnu ou une valeur que le JSON refuse.
    """
    if not confirmation:
        raise champ_refuse(
            "confirmation",
            "Cette correction modifie le JSON d'étude : confirmez-la avant de l'enregistrer.",
            type_=TYPE_CONFIRMATION_REQUISE,
        )

    async def exiger_listes(_etude: Etude, type_document: TypeDocument) -> None:
        _exiger_listes(
            type_document, phases=phases, livrables=livrables, elements_client=elements_client
        )

    ecrites: list[etudes_json.Correction] = []

    async def ecrire(
        type_document: TypeDocument, hubspot: HubSpotClient
    ) -> tuple[EtudeJson, EtudeJsonV6]:
        correction = await etudes_json.corriger(
            db,
            etude=await run_in_threadpool(etudes.obtenir, db, etude_id),
            phases=None if phases is None else [phase.model_dump() for phase in phases],
            livrables=(
                None if livrables is None else [livrable.model_dump() for livrable in livrables]
            ),
            elements_client=(
                None if elements_client is None else [elt.model_dump() for elt in elements_client]
            ),
            principal=principal,
            hubspot=hubspot,
            contexte_audit={"type_code": type_document.code},
            request=request,
        )
        if phases is not None:
            correction = await _porter_dans_hubspot(
                db,
                hubspot,
                etude_id=etude_id,
                correction=correction,
                principal=principal,
                request=request,
            )
        ecrites.append(correction)
        return correction.ligne, correction.modele

    recalcule = await enregistrer_fenetre(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        action=synchronisation_action.ACTION_CORRECTION,
        controler=exiger_listes,
        ecrire=ecrire,
        principal=principal,
        hubspot_contact_id=hubspot_contact_id,
        livrable_id=livrable_id,
        document_parent_id=document_parent_id,
        request=request,
    )
    return Enregistrement(apercu=recalcule, constats_crees=ecrites[0].constats_crees)


def sortie(enregistrement: Enregistrement) -> CorrectionGenerationOut:
    """Forme publique, commune à l'admin et à la carte : l'aperçu recalculé et les incohérences
    créées, rédigées comme celles qu'annonce l'édition du JSON (MET-17)."""
    return CorrectionGenerationOut(
        apercu=apercu_out(enregistrement.apercu),
        incoherences_creees=[
            incoherences.annonce(constat) for constat in enregistrement.constats_crees
        ],
    )
