"""Explorateur de documents, import, statuts, suppression et export PDF (ADM-01, ADM-02, DATA-03,
GEN-05).

L'export PDF est ici, et non dans `api/v1/generation.py` : il agit sur un document qui existe
déjà, désigné par son identifiant, et se lit à côté du changement de statut plutôt qu'à côté
d'une création.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Form, Path, Query, Request, UploadFile, status
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.common import Paginated, SensTri
from app.schemas.document import (
    DocumentGestionOut,
    DocumentLivrableIn,
    DocumentNomIn,
    DocumentStatutIn,
    StatutDocument,
    TriDocuments,
)
from app.schemas.signature import ApercuSignatureOut
from app.services import (
    documents,
    generation,
    noms_membres,
    renommage_document,
    suppression_document,
)
from app.services.signature import envoi as envoi_signature
from app.services.signature.sortie import apercu_signature_out

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("", summary="Explorateur de documents (ADM-01)")
async def lister_documents(
    db: SessionDb,
    principal: Gestion,
    etude_id: Annotated[
        int | None, Query(alias="etude", ge=1, description="Filtre par étude (clé technique).")
    ] = None,
    etude_numero: Annotated[
        str | None,
        Query(
            alias="etude_numero",
            pattern=r"^[0-9]{4}(?:[1-9][0-9]*)?$",
            description="Filtre par identifiant d'étude (§5.1.1), ex. `3732` ou `41171`.",
        ),
    ] = None,
    type_code: Annotated[
        str | None,
        Query(alias="type", max_length=20, description="Filtre par code de type (`CE`, `FA`…)."),
    ] = None,
    statut: Annotated[StatutDocument | None, Query(description="Filtre par statut.")] = None,
    intervenant: Annotated[
        str | None,
        Query(
            max_length=128,
            description="Identifiant de contact HubSpot exact d'un intervenant "
            "(voir `GET /etudes/intervenants`) : les documents intervenants qui le désignent.",
        ),
    ] = None,
    recherche: Annotated[
        str | None, Query(max_length=255, description="Saisie libre sur le nom de fichier.")
    ] = None,
    tri: Annotated[TriDocuments, Query(description="Colonne de tri.")] = "created_at",
    sens: Annotated[SensTri, Query(description="Sens du tri.")] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Paginated[DocumentGestionOut]:
    """Les quatre filtres sont **combinables** (critère d'acceptation ADM-01).

    `intervenant` porte sur l'identifiant de contact que désigne un document intervenant
    (MET-16) : seuls les documents d'un type qui a l'intervenant pour cible en portent un, les
    autres sont donc écartés dès que ce filtre est posé.

    Chaque document porte le nom de son auteur, lu dans l'annuaire ETIC Members entre la lecture
    de la page et sa sortie (`noms_membres`, jamais levant).
    """
    lignes, total = await run_in_threadpool(
        documents.lister,
        db,
        etude_id=etude_id,
        etude_numero=etude_numero,
        type_code=type_code,
        statut=statut,
        intervenant=intervenant,
        recherche=recherche,
        tri=tri,
        sens=sens,
        limit=limit,
        offset=offset,
    )
    auteurs = await noms_membres.lire(ligne.cree_par for ligne in lignes)
    return Paginated[DocumentGestionOut](
        items=await run_in_threadpool(documents.documents_gestion_out, db, lignes, auteurs=auteurs),
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Importe un document et le rattache à une étude (ADM-02, multipart)",
)
async def importer_document(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    fichier: Annotated[UploadFile, File(description="Fichier à déposer sur le Drive.")],
    etude_id: Annotated[int, Form(ge=1)],
    type_document_id: Annotated[int, Form(ge=1)],
    statut: Annotated[
        StatutDocument,
        Form(description="Statut du document importé, choisi par l'utilisateur."),
    ],
    signe_le: Annotated[
        date | None,
        Form(
            description="Date de signature portée par le document (AAAA-MM-JJ). Obligatoire "
            "pour un document importé `signe`, refusée pour les autres ; pas après aujourd'hui.",
        ),
    ] = None,
    hubspot_contact_id: Annotated[
        str | None,
        Form(
            max_length=128,
            description="Intervenant désigné par le document, par son identifiant de contact "
            "HubSpot. Obligatoire pour un type qui désigne un intervenant (RM, RMAV, RMRU), "
            "refusé pour les autres.",
        ),
    ] = None,
    document_parent_id: Annotated[
        int | None,
        Form(
            ge=1,
            description="Document signé de la même étude que cet avenant complète. Obligatoire "
            "pour un type d'avenant (CEAV, RMAV…), refusé pour les autres. Un avenant qui "
            "désigne un intervenant reprend celui de ce document.",
        ),
    ] = None,
    livrable_id: Annotated[
        str | None,
        Form(
            max_length=64,
            description="Livrable désigné par le document, par son identifiant dans le JSON "
            "d'étude (`livrables[].id`). Obligatoire pour un type qui désigne un livrable "
            "(PVFR), refusé pour les autres.",
        ),
    ] = None,
    nom: Annotated[
        str | None,
        Form(
            max_length=255,
            description="Nom du fichier dans le Drive, sans extension (celle du fichier déposé "
            "est ajoutée). Absent ou vide : le nom d'un document généré du même type "
            "(`3732 - RM2 - Récapitulatif de mission`), sauf pour un type hors catégorie "
            "(`hors_categorie`), qui l'exige.",
        ),
    ] = None,
) -> DocumentGestionOut:
    """Dépose le fichier dans `Etudes/<identifiant> - <type>` (INT-03, cahier §5.1.1) — `0421 - CE`,
    `41171 - BC1` — et le référence (INT-04).

    Un document intervenant part dans `…/Intervenants/<Prénom Nom>` (INT-03, MET-16), le nom
    étant lu dans HubSpot le temps de créer le dossier — jamais persisté.

    Le `statut` est **obligatoire** et sans présélection (ADM-02, décision §15.3) : un import
    qui n'en porte pas est refusé (422), avant tout dépôt sur le Drive. Il en va de même de
    l'intervenant : absent d'un RM, posé sur une facture, ou étranger à l'étude, l'import est
    refusé sans que rien ne soit déposé. Un document importé signé porte sa date de signature
    (`signe_le`, §15.16) : absente, posée sur un autre statut ou postérieure au jour, l'import
    est refusé (`422` sur ce champ).

    Un **avenant** (§5.3, §15.14) désigne son document d'origine par `document_parent_id`,
    contrôlé comme à la génération : `422` sur ce champ (absent, non attendu, avenant d'un
    avenant, type non lié), `404` s'il n'est pas un document de l'étude, `409`
    (`details.raison = "document_parent_non_signe"`) s'il n'est pas signé.

    L'import **resynchronise** d'abord le JSON d'étude et suit MET-10 comme toute autre action
    (cahier §5.1.1) : HubSpot indisponible (`502`, `details.service = "hubspot"`), transaction
    renommée, de type contradictoire ou disparue (`409 study_number_mismatch`,
    `409 contract_type_mismatch`, `404`), ou étude restée incohérente
    (`409`, `details.raison = "etude_incoherente"`) — l'import est **refusé**, sans rien
    déposer sur le Drive ni écrire en base.

    `fichier.file` est passé tel quel : le téléversement est **en flux**, le contenu ne
    devient jamais un `bytes` en mémoire et n'atteint jamais PostgreSQL.
    """
    document = await documents.importer(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        nom_fichier=fichier.filename,
        flux=fichier.file,
        statut=statut,
        signe_le=signe_le,
        hubspot_contact_id=hubspot_contact_id,
        document_parent_id=document_parent_id,
        livrable_id=livrable_id,
        nom=nom,
        principal=principal,
        request=request,
    )
    # Colonnes posées par la base et relations se relisent : hors de la boucle d'événements.
    return await run_in_threadpool(documents.document_gestion_out, document)


@router.patch("/{document_id}/statut", summary="Change le statut d'un document (DATA-03)")
def changer_statut(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    document_id: Annotated[int, Path(ge=1)],
    donnees: DocumentStatutIn,
) -> DocumentGestionOut:
    """Transitions contrôlées par la machine à états ; refus → `invalid_status_transition`."""
    document = documents.changer_statut(
        db,
        document_id=document_id,
        statut=donnees.statut,
        principal=principal,
        request=request,
    )
    return documents.document_gestion_out(document)


@router.patch("/{document_id}/nom", summary="Renomme un document et son fichier Drive")
async def renommer_document(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    document_id: Annotated[int, Path(ge=1)],
    donnees: DocumentNomIn,
) -> DocumentGestionOut:
    """Renomme le fichier sur le Drive, son PDF exporté s'il en a un, puis le document ;
    journalisé `document.renommage`. Réservé à l'admin : la carte ne renomme pas.

    Le nom est assaini comme à l'import ; l'extension d'un fichier importé est ajoutée s'il ne
    la porte pas. `nom_standard`, servi avec chaque document, est le nom que lui donnerait ETIC
    Docs aujourd'hui (§15.29) ; `null` pour l'autre document (§15.59), qui n'en a pas.

    Refus : `404` document introuvable ; `422` sur `nom` s'il ne reste rien du nom saisi ;
    `409` (`details.raison`) si le fichier n'est plus dans le Drive partagé
    (`document_absent_du_drive`) ou si le document a été régénéré pendant l'appel Drive
    (`document_modifie`) ; `502` si le Drive est indisponible, sans rien écrire.
    """
    document = await renommage_document.renommer(
        db, document_id=document_id, nom=donnees.nom, principal=principal, request=request
    )
    return await run_in_threadpool(documents.document_gestion_out, document)


@router.patch(
    "/{document_id}/livrable", summary="Rattache un document à un autre livrable (MET-20)"
)
def rattacher_livrable(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    document_id: Annotated[int, Path(ge=1)],
    donnees: DocumentLivrableIn,
) -> DocumentGestionOut:
    """Le document désigne désormais ce livrable de son étude, journalisé `document.livrable`.

    Sert surtout à un document **orphelin**, dont le livrable a quitté le JSON d'étude : son
    signalement se lève, et il redevient régénérable. Refus : `404` document introuvable ;
    `422` sur `livrable_id` — document d'une autre cible (`livrable_non_attendu`), livrable
    absent du JSON (`livrable_inconnu`, `livrable_disparu`) ; `409` (`details.raison =
    "livrable_deja_documente"`) si le livrable a déjà un autre document du même type.
    """
    document = documents.rattacher_livrable(
        db,
        document_id=document_id,
        livrable_id=donnees.livrable_id,
        principal=principal,
        request=request,
    )
    return documents.document_gestion_out(document)


@router.delete(
    "/{document_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Supprime un document"
)
async def supprimer_document(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    document_id: Annotated[int, Path(ge=1)],
    confirmation: Annotated[
        bool, Query(description="Supprime aussi un avenant ou un RM envoyé (§15.38).")
    ] = False,
) -> None:
    """Supprime un document **non signé** : sa référence disparaît, son fichier et son PDF
    partent à la corbeille du Drive (récupérables 30 jours), journalisé `document.suppression`.

    Un document dont un numéro est en jeu — avenant ou RM envoyé, avenant qui n'est pas le
    dernier de son type (`documents.numero_en_jeu`, §15.38) — répond d'abord `422` sur
    `confirmation` (type `confirmation_requise`, message qui dit ce que la suppression ferait) ;
    la même demande, rejouée avec `confirmation=true`, le supprime.

    Refus : `404` document introuvable ; `409` (`details.raison`) sur un document signé
    (`document_signe`), en cours de signature électronique (`signature_en_cours` — annuler
    l'envoi d'abord), ou changé pendant l'appel Drive (`document_modifie`) ; `502` si le Drive
    est indisponible, sans rien supprimer (NFR-06).
    """
    await suppression_document.supprimer(
        db,
        document_id=document_id,
        principal=principal,
        request=request,
        admin=True,
        confirmation=confirmation,
    )


@router.post("/{document_id}/pdf", summary="Exporte un document généré en PDF (GEN-05, ADM-06)")
async def exporter_pdf(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    document_id: Annotated[int, Path(ge=1, description="Document généré à exporter.")],
) -> DocumentGestionOut:
    """Produit le PDF **à côté** du document, dans le même dossier, et le rattache à lui.

    À la demande, et autant de fois que nécessaire — un document corrigé à la main dans Google
    Docs se réexporte. Un second export met le PDF précédent à la **corbeille** du Drive plutôt
    que d'en laisser deux homonymes dans le dossier de l'étude, dont un seul serait référencé.

    Refus : `404` document introuvable ; `409` (`details.raison`) sur un document **importé**
    (`export_impossible` — un `.docx` ou un PDF déposé par un membre n'est pas un document natif
    Google), dont le fichier a disparu du Drive partagé (`document_absent_du_drive`), ou qui a
    changé pendant l'export — régénéré, ou exporté en même temps (`pdf_concurrent`, le PDF
    produit mis à la corbeille : relancer l'export suffit) ; `502` si le Drive est indisponible
    (NFR-06).

    Pas de resynchronisation (MET-10) : un export ne lit ni n'écrit le JSON d'étude.
    """
    exporte = await generation.exporter_pdf(
        db, document_id=document_id, principal=principal, request=request
    )
    return await run_in_threadpool(documents.document_gestion_out, exporte.document)


# --- Signature électronique (Lot 3, SIG-01 à SIG-10) ---------------------------------------

IdDocument = Annotated[int, Path(ge=1, description="Document à envoyer en signature.")]


@router.get(
    "/{document_id}/signature/apercu",
    summary="Signataires d'un envoi en signature, avant confirmation (SIG-02, SIG-04)",
)
async def apercu_signature(
    db: SessionDb, principal: Gestion, document_id: IdDocument
) -> ApercuSignatureOut:
    """Le président d'ETIC, puis la contrepartie, avec nom et e-mail lus à l'instant (jamais
    persistés, MET-18), ou ce qui empêche l'envoi pour chacun (`refus`). Rien n'est écrit.

    Refus : `409 signature_desactivee` ; `404` ; `409 document_non_signable` (nature, origine,
    statut) ; `409 signature_en_cours` ; `502` si HubSpot ou l'annuaire est indisponible.
    """
    document, prevus = await envoi_signature.apercu(db, document_id=document_id)
    return apercu_signature_out(document.id, prevus)


@router.post("/{document_id}/signature", summary="Envoie un document en signature (SIG-04)")
async def envoyer_en_signature(
    db: SessionDb, principal: Gestion, request: Request, document_id: IdDocument
) -> DocumentGestionOut:
    """Resynchronise l'étude (MET-10), exporte le PDF à jour, y place les signatures, crée la
    demande chez le prestataire et passe le document à `envoye` — ou ne change rien.

    Refus : ceux de l'aperçu ; ceux de la resynchronisation ; `409 signataire_manquant`
    (`details.refus`) ; ceux de l'export PDF ; `409 emplacement_signature_absent` ;
    `409 credits_insuffisants` ou `demande_refusee` (refus du prestataire, son motif en
    `details`) ; `502` si un service est indisponible.
    """
    document = await envoi_signature.envoyer(
        db, document_id=document_id, principal=principal, request=request
    )
    return await run_in_threadpool(documents.document_gestion_out, document)


@router.post(
    "/{document_id}/signature/annulation", summary="Annule l'envoi en signature en cours (SIG-08)"
)
async def annuler_signature(
    db: SessionDb, principal: Gestion, request: Request, document_id: IdDocument
) -> DocumentGestionOut:
    """La demande est abandonnée chez le prestataire, le document revient en `brouillon`.

    Refus : `409 signature_desactivee` ; `404` ; `409 aucun_envoi_en_cours` ;
    `409 signature_terminee` (le prestataire l'a déjà close : son issue est appliquée) ; `502`.
    """
    document = await envoi_signature.annuler(
        db, document_id=document_id, principal=principal, request=request
    )
    return await run_in_threadpool(documents.document_gestion_out, document)


@router.post(
    "/{document_id}/signature/relance", summary="Relance les signataires d'un envoi (SIG-08)"
)
async def relancer_signature(
    db: SessionDb, principal: Gestion, request: Request, document_id: IdDocument
) -> DocumentGestionOut:
    """Nouvelle notification aux signataires, validité prolongée. Refus : ceux de l'annulation."""
    document = await envoi_signature.relancer(
        db, document_id=document_id, principal=principal, request=request
    )
    return await run_in_threadpool(documents.document_gestion_out, document)
