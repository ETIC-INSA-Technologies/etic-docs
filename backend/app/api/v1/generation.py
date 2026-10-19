"""Génération des documents depuis l'admin — GEN-03 à GEN-07, ADM-06 (cahier §5.5).

La rétribution des intervenants (GEN-08) ne se règle que depuis la carte (`api/v1/carte.py`,
`/carte/retribution`), comme les frais : l'admin l'affiche, et l'édition libre du JSON
(MET-17) reste sa voie d'écriture.

Routeur mince : chemin, permission, schémas, appel de service. Toute la règle vit dans
`services/generation.py`. Les actions de la carte, elles, sont dans `api/v1/carte.py` : leur
garde est la signature v3 et l'anti-rejeu (NFR-09), pas la session — mais elles appellent, à
l'identique, les mêmes services et rendent les mêmes formes (ADM-06 : « les mêmes actions que
la carte »).

**Chemins sans paramètre d'étude.** L'étude voyage dans le corps, comme pour les dépôts de
phasage : la génération n'est pas une sous-ressource d'une étude mais une action qui en désigne
une, et un `POST /etudes/{id}/documents` laisserait croire qu'on crée une ligne à partir du
corps. Ici, le serveur produit le document ; le corps ne dit que lequel.

L'**export PDF** (GEN-05), lui, n'est pas ici mais dans `api/v1/documents.py` : il agit sur un
document qui existe déjà, désigné par son identifiant, et il se lit à côté du changement de
statut plutôt qu'à côté d'une création. La liste des types générables n'a pas de route propre :
l'admin lit le référentiel complet (`GET /types-document`, qui porte `archive` et
`template_drive_file_id`), et la carte la reçoit avec son contexte (HUB-08).

Chaque route est `async` : ses services attendent HubSpot, le Drive et les API Docs/Slides, et
passent leurs accès base par `run_in_threadpool` — construction de la réponse comprise, les
relations d'un document se chargeant en base à la lecture.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, status
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.document import DocumentGestionOut
from app.schemas.generation import (
    ApercuGenerationOut,
    GenerationConfirmeeIn,
    GenerationIn,
)
from app.services import documents, generation

router = APIRouter(prefix="/generation", tags=["generation"])


@router.post("/simulation", summary="Aperçu d'une génération, sans rien créer (GEN-04, GEN-06)")
async def simuler_generation(
    db: SessionDb, principal: Gestion, request: Request, donnees: GenerationIn
) -> ApercuGenerationOut:
    """Ce que la génération produirait : données manquantes et régénération.

    À appeler **avant** de générer : les refus de la génération sont ceux de cette route, à
    ceci près qu'elle les **rend** au lieu de les lever. Une donnée manquante arrive avec sa
    provenance et la phrase qui dit où la corriger (GEN-04) — un taux de rétribution manquant
    renvoie à la fenêtre « Rétribution » de la carte (GEN-08) ; un document de même type déjà
    présent arrive avec l'issue qui l'attend et l'avenant suggéré (GEN-06).

    Aucun fichier n'est créé, aucun document référencé. La **resynchronisation a lieu**
    (MET-10) : l'aperçu annonce ce que la génération ferait maintenant, pas ce qu'elle aurait
    fait sur un JSON périmé — d'où les mêmes `502` et `409 etude_incoherente` qu'elle.
    """
    preparation = await generation.apercu(
        db,
        etude_id=donnees.etude_id,
        type_document_id=donnees.type_document_id,
        hubspot_contact_id=donnees.hubspot_contact_id,
        document_parent_id=donnees.document_parent_id,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, preparation)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Génère un document et le référence au statut brouillon (GEN-03)",
)
async def generer_document(
    db: SessionDb, principal: Gestion, request: Request, donnees: GenerationConfirmeeIn
) -> DocumentGestionOut:
    """Copie le template dans le dossier de l'étude — ou de l'intervenant (INT-03) —, remplace
    ses balises et référence le document (GEN-03, MET-16).

    Refus, tous **avant** la copie, donc sans qu'aucun fichier n'ait été créé : `502` HubSpot
    indisponible et `409 etude_incoherente` (MET-10) ; `404` étude ou type introuvable ; `400`
    type archivé ; `409` (`details.raison` : `type_non_generable` pour une facture,
    `template_absent`, `template_introuvable`,
    `template_non_remplissable`) ; `422` sur `hubspot_contact_id` (MET-16) ;
    `409 donnees_manquantes` avec `details.donnees_manquantes` (GEN-04) ; `422` sur
    `confirmation` (`details.errors[0].type = "confirmation_requise"`) pour la régénération d'un
    document envoyé ou signé (GEN-06).

    Un **avenant** (§5.3, §15.14) se génère avec `document_parent_id`, le document signé qu'il
    complète — l'un des `types_avenant_possibles` de ce document pour type. Son fichier porte
    son rang (`3732 - AV2 - Avenant`) ; un ARM reprend l'intervenant de son RM. Refus propres :
    `422` sur `document_parent_id`, `404` si le document n'est pas de l'étude, `409
    document_parent_non_signe`. Un avenant n'attend jamais de confirmation : seul son
    brouillon généré se remplace, sinon c'est l'avenant suivant.

    `confirmation: true` ne sert qu'à ce dernier cas : le remplacement d'un brouillon généré n'en
    demande pas, et la poser sans qu'elle soit due ne change rien.

    Après la copie, deux refus seulement — `409 balise_non_remplacee` (une balise du template
    coupée par la mise en forme, nommée dans `details.balises`) et `409 brouillon_modifie` (le
    brouillon à remplacer a changé entre-temps) — et des pannes : chacun met la copie à la
    corbeille du Drive et annule l'écriture (NFR-06).
    """
    document = await generation.generer(
        db,
        etude_id=donnees.etude_id,
        type_document_id=donnees.type_document_id,
        hubspot_contact_id=donnees.hubspot_contact_id,
        confirmation=donnees.confirmation,
        document_parent_id=donnees.document_parent_id,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(documents.document_gestion_out, document)
