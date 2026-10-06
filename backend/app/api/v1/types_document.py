"""Référentiel des types de documents et de leurs balises — ADM-03.

Consultation et écriture réservées à un `manage`, comme toute l'admin (AUTH-08). Un type
s'archive (`PATCH … {"archive": true}`) ou se supprime (`DELETE`) ; la suppression est refusée
tant qu'un document l'utilise — ses documents continuent de désigner leur type
(`DATABASE.md` §4.3).

Trois routes attendent Drive, qui fait autorité sur les templates (ADM-03) : la liste des
templates proposables, la création et la modification (vérification du template associé). Elles
restent `async`, et la réponse des deux écritures — dont les horodatages posés par la base se
relisent — est construite hors de la boucle d'événements, comme le reste de leurs accès base.
Les autres routes sont `def`.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, status
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.type_document import (
    BaliseOut,
    BalisesRemplacementIn,
    SourceBaliseOut,
    TemplateDriveOut,
    TypeDocumentCreationIn,
    TypeDocumentMajIn,
    TypeDocumentOut,
    TypesParentsIn,
)
from app.services import avenants, resolution_balises, types_document

router = APIRouter(prefix="/types-document", tags=["types-document"])

IdType = Annotated[int, Path(ge=1, description="Identifiant du type de document.")]


@router.get("", summary="Liste les types de documents")
def lister_types(
    db: SessionDb,
    principal: Gestion,
    archive: Annotated[
        bool | None,
        Query(description="Filtre sur l'archivage ; `false` pour les écrans de saisie."),
    ] = None,
) -> list[TypeDocumentOut]:
    """Référentiel complet (MET-04), trié par code ; `archive=false` sert la saisie."""
    lignes = types_document.lister(db, archive=archive)
    return [TypeDocumentOut.model_validate(ligne) for ligne in lignes]


@router.get("/sources-balises", summary="Sources proposables pour une balise")
def lister_sources_balises(principal: Gestion) -> list[SourceBaliseOut]:
    """Catalogue des données qu'une balise peut afficher (ADM-03, GEN-02).

    Déclarée **avant** `/{type_document_id}` : ce segment n'est pas un identifiant, et la
    route paramétrée le refuserait en 422. Aucun accès base — le catalogue vit dans le code.
    """
    return [
        SourceBaliseOut(
            chemin=source.chemin,
            libelle=source.libelle,
            origine=source.origine,
            origine_libelle=source.origine_libelle,
            format_defaut=source.format_defaut,  # type: ignore[arg-type]
            formats_admis=list(source.formats_admis),  # type: ignore[arg-type]
            liste=source.liste,
            intervenant=source.intervenant,
            indexable=source.indexable,
            formats_admis_element=list(source.formats_admis_element),  # type: ignore[arg-type]
            format_defaut_element=source.format_defaut_element,  # type: ignore[arg-type]
        )
        for source in resolution_balises.catalogue()
    ]


@router.get("/templates", summary="Templates du Drive proposables pour un type")
async def lister_templates(principal: Gestion) -> list[TemplateDriveOut]:
    """Templates de `ETIC Docs/Templates` parmi lesquels associer celui d'un type (ADM-03).

    Déclarée **avant** `/{type_document_id}`, comme `/sources-balises` : ce segment n'est pas
    un identifiant. Aucun accès base : c'est le **Drive** qui fait autorité sur cette liste, et
    lui seul sait ce que les membres y ont déposé. Drive indisponible → `502 service=drive`
    (NFR-06) : l'écran le signale sans perdre le reste du formulaire, un libellé se modifiant
    sans Drive.
    """
    return [
        TemplateDriveOut(drive_file_id=fichier.id, nom=fichier.nom, mime_type=fichier.mime_type)
        for fichier in await types_document.lister_templates()
    ]


@router.get("/{type_document_id}", summary="Détail d'un type de document")
def obtenir_type(db: SessionDb, principal: Gestion, type_document_id: IdType) -> TypeDocumentOut:
    """Type de document, ou 404 ; ses balises se lisent par `GET …/balises`."""
    return TypeDocumentOut.model_validate(types_document.obtenir(db, type_document_id))


@router.post("", status_code=status.HTTP_201_CREATED, summary="Crée un type de document")
async def creer_type(
    db: SessionDb, principal: Gestion, request: Request, donnees: TypeDocumentCreationIn
) -> TypeDocumentOut:
    """Crée un type (MET-04) et journalise l'opération (NFR-04). Code déjà pris : 409.

    Un template fourni est vérifié dans `ETIC Docs/Templates` (ADM-03) : inutilisable → 422,
    Drive indisponible → 502."""
    ligne = await types_document.creer(db, donnees=donnees, principal=principal, request=request)
    return await run_in_threadpool(TypeDocumentOut.model_validate, ligne)


@router.patch("/{type_document_id}", summary="Modifie un type de document")
async def modifier_type(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    type_document_id: IdType,
    donnees: TypeDocumentMajIn,
) -> TypeDocumentOut:
    """Modification partielle (MET-05), archivage compris (`archive=true`). Un nouveau template
    est vérifié comme à la création."""
    ligne = await types_document.modifier(
        db,
        type_document_id=type_document_id,
        donnees=donnees,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(TypeDocumentOut.model_validate, ligne)


@router.delete(
    "/{type_document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Supprime un type de document",
)
def supprimer_type(
    db: SessionDb, principal: Gestion, request: Request, type_document_id: IdType
) -> None:
    """Supprime le type et ses balises, journalisé (`type.suppression`). Un type qu'un document
    utilise encore : `409` (`details.raison = "type_utilise"`), à archiver plutôt. Le template
    reste sur le Drive."""
    types_document.supprimer(
        db, type_document_id=type_document_id, principal=principal, request=request
    )


@router.put("/{type_document_id}/parents", summary="Types qu'un type d'avenant complète")
def remplacer_parents(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    type_document_id: IdType,
    donnees: TypesParentsIn,
) -> TypeDocumentOut:
    """Remplace la liste des types que ce type complète (§5.3, §15.14) — vide : il n'est plus
    un avenant. Rend le type, `types_parents_ids` à jour.

    Refus : `404` type inconnu ; `422` sur `type_parent_ids` (type inconnu, lui-même, un type
    qui est lui-même un avenant, famille incompatible) ; `409` (`details.raison`) si ce type
    reçoit déjà des avenants (`lien_type_deja_parent`) ou si un lien retiré est employé par un
    document rattaché (`lien_utilise`). Journalisé en `type.modification`."""
    ligne = avenants.remplacer_parents(
        db,
        type_document_id=type_document_id,
        type_parent_ids=donnees.type_parent_ids,
        principal=principal,
        request=request,
    )
    return TypeDocumentOut.model_validate(ligne)


@router.get("/{type_document_id}/balises", summary="Balises d'un type")
def lister_balises(db: SessionDb, principal: Gestion, type_document_id: IdType) -> list[BaliseOut]:
    """Balises définies pour ce type, dans leur ordre d'affichage (§8.3)."""
    lignes = types_document.lister_balises(db, type_document_id=type_document_id)
    return [BaliseOut.model_validate(ligne) for ligne in lignes]


@router.put("/{type_document_id}/balises", summary="Remplace les balises d'un type")
def remplacer_balises(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    type_document_id: IdType,
    donnees: BalisesRemplacementIn,
) -> list[BaliseOut]:
    """Remplacement intégral de la liste : ce référentiel porte la **définition** des balises,
    et `services/resolution_balises.py` leur résolution contre le contexte GEN-01 (GEN-02, §5.5)."""
    lignes = types_document.remplacer_balises(
        db,
        type_document_id=type_document_id,
        balises=donnees.balises,
        principal=principal,
        request=request,
    )
    return [BaliseOut.model_validate(ligne) for ligne in lignes]
