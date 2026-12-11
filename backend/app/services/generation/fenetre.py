"""Enregistrement d'une fenêtre de génération qui écrit le JSON — GEN-14, GEN-17, GEN-18, GEN-20.

Le type de client (`type_client.py`), la synthèse d'une CC (`synthese_cc.py`), l'acompte
(`acompte.py`), la correction des listes (`correction.py`) et les recettes de l'échéancier
(`recettes.py`, qui écrit l'étude et rend le JSON tel quel) s'enregistrent **à part, avant la
génération**, et leur route rend l'aperçu recalculé (décision du 2026-10-19, §5.7). Une seule
séquence pour toutes, dans cet ordre :

1. le **type** : proposable pour l'étude (`verifier_type`, mêmes refus que la génération), puis
   le contrôle propre à la fenêtre — le type la demande-t-il ? —, puis le **document
   d'origine** d'un avenant (`avenants.verifier_parent`, comme la génération), puis la
   **désignation** fournie (intervenant, livrable), sur le JSON en base, comme l'aperçu. Rien
   n'est lu dans HubSpot ni écrit : un BC rectificatif sans son BC, ou une CE envoyée avec un
   livrable, est refusé avant la resynchronisation, pas après l'écriture ;
2. la **resynchronisation** (MET-10) au nom de la fenêtre, qui tolère un contenu incohérent
   seul (`synchronisation_action.ACTIONS_TOLERANTES`) : la fenêtre reste utilisable, c'est la
   génération qui le refuse ;
3. l'**écriture** du JSON, journalisée, **validée aussitôt** : l'aperçu qui suit lit des
   sources externes, et son échec ne doit pas emporter le choix enregistré ;
4. l'**aperçu recalculé** de la même cible, document d'origine compris, sur la ligne écrite et
   le client HubSpot de la resynchronisation : il ne rejoue que son contrôle d'incohérence
   (`synchronisation_action.admettre`) — la transaction n'est lue qu'une fois.
"""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.integrations.docs_slides import DocsSlidesClient
from app.integrations.drive import DriveClient
from app.integrations.hubspot import HubSpotClient
from app.models import Etude, EtudeJson, TypeDocument
from app.schemas.etude_json import EtudeJsonV7
from app.services import avenants, documents, etudes, etudes_json, synchronisation_action
from app.services.etudes_json import Resynchronisation
from app.services.generation import demandes
from app.services.generation.preparation import Apercu, apercu, sans_blanc, verifier_type

#: Contrôle propre à la fenêtre, sur le type proposable et son étude : refuse (`422`) un type
#: qui ne la demande pas. Asynchrone : celui du type de client lit le template.
ControleFenetre = Callable[[Etude, TypeDocument], Awaitable[None]]
#: Écriture de la fenêtre dans le JSON d'étude, journalisée ; synchrone, jouée hors de la
#: boucle d'événements. Reçoit le type, dont l'audit garde le code.
EcritureFenetre = Callable[[TypeDocument], tuple[EtudeJson, EtudeJsonV7]]
#: La même, asynchrone (la correction confronte le JSON écrit à la transaction) : reçoit aussi
#: le client HubSpot de la resynchronisation, qui a gardé la transaction lue.
EcritureFenetreAsynchrone = Callable[
    [TypeDocument, HubSpotClient], Awaitable[tuple[EtudeJson, EtudeJsonV7]]
]


def _type_proposable(
    db: Session, *, etude_id: int, type_document_id: int
) -> tuple[Etude, TypeDocument]:
    etude = etudes.obtenir(db, etude_id)
    return etude, verifier_type(db, type_document_id, etude.type_contrat)


def _verifier_cible(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    document_parent_id: int | None,
    hubspot_contact_id: str | None,
    livrable_id: str | None,
) -> None:
    """Le document d'origine, puis les refus que l'aperçu opposerait à la désignation
    **fournie**, sur le JSON en base — sans rien lire hors de la base.

    Mêmes contrôles que l'aperçu (`preparation._controles`) : une désignation non répondue se
    demande et ne refuse rien ; répondue, les invariants de MET-16 et de MET-20
    (`documents.verifier_intervenant`, `documents.verifier_livrable`) refusent un intervenant
    ou un livrable qu'un type ne désigne pas, ou que le JSON ne connaît pas. Le JSON est celui
    d'avant la resynchronisation : ses livrables ne viennent pas de HubSpot, et l'intervenant
    fourni est l'une des options de l'aperçu qui a ouvert la fenêtre. Sans JSON en base, seul
    l'aperçu recalculé contrôle la désignation : la resynchronisation va l'écrire.
    """
    parent, contact = avenants.verifier_parent(
        db,
        etude=etude,
        type_document=type_document,
        document_parent_id=document_parent_id,
        hubspot_contact_id=hubspot_contact_id,
    )
    contact, livrable_id = sans_blanc(contact), sans_blanc(livrable_id)
    if contact is None and livrable_id is None:
        # Rien de fourni, rien à refuser : la désignation attendue, l'aperçu la demandera. Le
        # JSON n'est pas relu pour autant.
        return
    ligne = etudes_json.chercher(db, etude.id)
    if ligne is None:
        return
    modele = etudes_json.modele_valide(ligne)
    designations = demandes.designations(
        type_document,
        modele=modele,
        hubspot_contact_id=contact,
        intervenant_du_parent=parent is not None,
        livrable_id=livrable_id,
    )
    if not demandes.toutes_repondues(designations):
        return
    documents.verifier_intervenant(
        db, etude=etude, type_document=type_document, hubspot_contact_id=contact, modele=modele
    )
    documents.verifier_livrable(
        db, etude=etude, type_document=type_document, livrable_id=livrable_id, modele=modele
    )


async def ecrire_apres_resynchronisation(
    db: Session,
    *,
    etude_id: int,
    action: str,
    ecrire: Callable[[HubSpotClient], Awaitable[tuple[EtudeJson, EtudeJsonV7]]],
    principal: Principal,
    request: Any = None,
) -> tuple[HubSpotClient, EtudeJson, EtudeJsonV7]:
    """La séquence d'un réglage qui écrit le JSON d'étude : resynchronisation (MET-10, au nom
    de `action` — refus `502` / `409`), écriture, validation aussitôt. Partagée par les
    fenêtres de la génération et l'onglet Trésorerie de la carte (`acompte_client`).

    Rend le client HubSpot de la resynchronisation, qui a gardé la transaction et ses
    associations : ce qui suit ne les relit pas. `ecrire` le reçoit aussi."""
    hubspot = HubSpotClient()
    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=action,
        principal=principal,
        hubspot=hubspot,
        request=request,
    )
    ligne, modele = await ecrire(hubspot)
    await run_in_threadpool(db.commit)
    return hubspot, ligne, modele


async def enregistrer_fenetre(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    action: str,
    controler: ControleFenetre,
    ecrire: EcritureFenetre | EcritureFenetreAsynchrone,
    principal: Principal,
    hubspot_contact_id: str | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Apercu:
    """Contrôle le type et la cible, resynchronise, écrit, valide, et rend l'aperçu recalculé.

    Refus, tous **avant** la resynchronisation et l'écriture, dans cet ordre : `404` étude ou
    type, `400` type archivé, `409` type non générable ou sans template, ceux de `controler`,
    ceux du document d'origine (`avenants.verifier_parent` : `422`, `404`, `409
    document_parent_non_signe`, `409 rupture_deja_engagee`), ceux de la désignation fournie
    (`_verifier_cible` : `422` sur `hubspot_contact_id` ou `livrable_id`, comme l'aperçu) ;
    puis `502` / `409` de MET-10 au nom de `action`. L'aperçu qui suit a les refus de la
    simulation.
    """
    etude, type_document = await run_in_threadpool(
        _type_proposable, db, etude_id=etude_id, type_document_id=type_document_id
    )
    await controler(etude, type_document)
    await run_in_threadpool(
        _verifier_cible,
        db,
        etude=etude,
        type_document=type_document,
        document_parent_id=document_parent_id,
        hubspot_contact_id=hubspot_contact_id,
        livrable_id=livrable_id,
    )

    async def ecrire_le_type(hubspot: HubSpotClient) -> tuple[EtudeJson, EtudeJsonV7]:
        if inspect.iscoroutinefunction(ecrire):
            return await ecrire(type_document, hubspot)
        return await run_in_threadpool(ecrire, type_document)  # type: ignore[arg-type]

    hubspot, ligne, modele = await ecrire_apres_resynchronisation(
        db,
        etude_id=etude_id,
        action=action,
        ecrire=ecrire_le_type,
        principal=principal,
        request=request,
    )
    return await apercu(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        hubspot_contact_id=hubspot_contact_id,
        livrable_id=livrable_id,
        signataire_contact_id=signataire_contact_id,
        document_parent_id=document_parent_id,
        principal=principal,
        drive=drive,
        docs_slides=docs_slides,
        hubspot=hubspot,
        resynchronisation=Resynchronisation(ligne=ligne, modele=modele),
        request=request,
    )
