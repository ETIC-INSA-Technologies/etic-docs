"""Référentiel des types de documents — ADM-03.

Consultation et écriture réservées à un `manage`, comme toute l'admin (AUTH-08). Un type
s'archive (`PATCH … {"archive": true}`) ou se supprime (`DELETE`) ; la suppression est refusée
tant qu'un document l'utilise — ses documents continuent de désigner leur type
(`DATABASE.md` §4.3) — et toujours pour un **type de référence** (MET-04 amendée), semé au
démarrage, dont la famille ne change pas non plus. Ses balises se définissent dans leur
propre référentiel (`/balises`) ; le type choisit seulement celles qu'il emploie (§15.15).

Cinq routes attendent Google, qui fait autorité sur les templates (ADM-03) : la liste des
templates proposables, la création et la modification (vérification du template associé), la
lecture des balises écrites dans le template, et le choix des balises (qui refuse d'en retirer
une qu'un template écrit). Elles restent `async`, et leurs accès base sont
faits hors de la boucle d'événements. Les autres routes sont `def`.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, status
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.balise import (
    BaliseOut,
    BalisesTemplateOut,
    BalisesTypeIn,
    CleTemplateOut,
    ConstatTemplateOut,
)
from app.schemas.type_document import (
    AvenantsTypeIn,
    DossierTemplatesOut,
    TemplateDriveOut,
    TypeContrat,
    TypeDocumentCreationIn,
    TypeDocumentMajIn,
    TypeDocumentOut,
)
from app.services import avenants, balises, types_document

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


@router.get("/templates", summary="Templates du Drive proposables pour un type")
async def lister_templates(principal: Gestion) -> list[TemplateDriveOut]:
    """Templates de `ETIC Docs/Templates` parmi lesquels associer celui d'un type (ADM-03).

    Déclarée **avant** `/{type_document_id}` : ce segment n'est pas un identifiant. Aucun accès
    base : c'est le **Drive** qui fait autorité sur cette liste, et lui seul sait ce que les
    membres y ont déposé. Drive indisponible → `502 service=drive` (NFR-06) : l'écran le signale
    sans perdre le reste du formulaire, un libellé se modifiant sans Drive.
    """
    return [
        TemplateDriveOut(drive_file_id=fichier.id, nom=fichier.nom, mime_type=fichier.mime_type)
        for fichier in await types_document.lister_templates()
    ]


@router.get("/templates/dossier", summary="Dossier Drive des templates")
async def obtenir_dossier_templates(principal: Gestion) -> DossierTemplatesOut:
    """Lien d'ouverture de `ETIC Docs/Templates`, créé s'il n'existe pas (ADM-03, INT-03).

    Drive indisponible → `502`.
    """
    return DossierTemplatesOut(drive_file_id=await types_document.dossier_templates())


@router.get("/{type_document_id}", summary="Détail d'un type de document")
def obtenir_type(db: SessionDb, principal: Gestion, type_document_id: IdType) -> TypeDocumentOut:
    """Type de document, ou 404."""
    return TypeDocumentOut.model_validate(types_document.obtenir(db, type_document_id))


@router.post("", status_code=status.HTTP_201_CREATED, summary="Crée un type de document")
async def creer_type(
    db: SessionDb, principal: Gestion, request: Request, donnees: TypeDocumentCreationIn
) -> TypeDocumentOut:
    """Crée un type libre (MET-04) et journalise l'opération (NFR-04). Code déjà pris : 409 ;
    code d'une nature, réservé à son type de référence : `409 code_reserve`.

    Un template fourni est vérifié dans `ETIC Docs/Templates` (ADM-03) : inutilisable → 422,
    Drive indisponible → 502. Des `types_parents_ids` en font un avenant de ces types, dans la
    même transaction : un lien refusé (mêmes refus que `PUT …/avenants`) ne crée rien."""
    ligne = await types_document.creer(db, donnees=donnees, principal=principal, request=request)

    def lier_et_servir() -> TypeDocumentOut:
        if donnees.types_parents_ids:
            avenants.configurer_avenants(
                db,
                type_document_id=ligne.id,
                accepte_avenants=donnees.accepte_avenants,
                types_parents_ids=donnees.types_parents_ids,
                types_avenant_ids=[],
                principal=principal,
                request=request,
            )
        return TypeDocumentOut.model_validate(ligne)

    return await run_in_threadpool(lier_et_servir)


@router.patch("/{type_document_id}", summary="Modifie un type de document")
async def modifier_type(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    type_document_id: IdType,
    donnees: TypeDocumentMajIn,
) -> TypeDocumentOut:
    """Modification partielle (MET-05), archivage compris (`archive=true`). Un nouveau template
    est vérifié comme à la création, celui du type comme un template par type de contrat
    (`templates_contrat`, MET-04 amendée). La famille d'un type de référence ne change pas :
    `409 famille_type_reference`."""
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
    """Supprime le type, journalisé (`type.suppression`) ; ses balises restent au référentiel.
    Un type de référence : `409 type_reference`, à archiver plutôt. Un type qu'un document
    utilise encore : `409` (`details.raison = "type_utilise"`), à archiver aussi ; un de ses
    avenants, sans autre type d'origine, qui cesserait d'en être un avec des balises d'avenant :
    `409 balises_hors_avenant` (`details.avenants`). Les templates restent sur le Drive."""
    types_document.supprimer(
        db, type_document_id=type_document_id, principal=principal, request=request
    )


@router.put("/{type_document_id}/avenants", summary="Place d'un type parmi les avenants")
def configurer_avenants(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    type_document_id: IdType,
    donnees: AvenantsTypeIn,
) -> TypeDocumentOut:
    """Règle en une fois si le type reçoit des avenants, lesquels le complètent, ou ce qu'il
    complète s'il en est un (§5.3, §15.14, §15.15). Rend le type à jour.

    Refus : `404` type inconnu ; `422` sur `types_parents_ids` ou `types_avenant_ids` (type
    inconnu, lui-même, les deux listes à la fois, parent qui ne reçoit pas d'avenant, avenant
    qui en reçoit, famille incompatible) ; `409 lien_utilise` si un lien retiré est employé par
    un document rattaché ; `409 balises_hors_avenant` (`details.avenants`) si le type, ou un
    avenant qu'il cesse de recevoir sans autre type d'origine, cesse d'être un avenant avec des
    balises d'avenant. Journalisé en `type.modification`."""
    ligne = avenants.configurer_avenants(
        db,
        type_document_id=type_document_id,
        accepte_avenants=donnees.accepte_avenants,
        types_parents_ids=donnees.types_parents_ids,
        types_avenant_ids=donnees.types_avenant_ids,
        principal=principal,
        request=request,
    )
    return TypeDocumentOut.model_validate(ligne)


@router.get("/{type_document_id}/balises", summary="Balises qu'un type emploie")
def lister_balises(db: SessionDb, principal: Gestion, type_document_id: IdType) -> list[BaliseOut]:
    """Balises que les documents de ce type remplissent, triées par clé (§15.15)."""
    lignes = types_document.lister_balises(db, type_document_id=type_document_id)
    return [BaliseOut.model_validate(ligne) for ligne in lignes]


@router.put("/{type_document_id}/balises", summary="Choisit les balises qu'un type emploie")
async def remplacer_balises(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    type_document_id: IdType,
    donnees: BalisesTypeIn,
) -> list[BaliseOut]:
    """Remplacement intégral de la sélection, journalisé (`type.modification`,
    `details.operation = "balises"`). Refus `422` sur `balise_ids` : balise inconnue, balise
    d'intervenant sur un type qui n'a pas l'intervenant pour cible, ou balise d'avenant
    (`avenant.*`) sur un type qui n'est pas un avenant.

    Une balise retirée encore écrite dans un template du type est refusée : `409
    balises_ecrites_dans_template`, `details.balises` (clé → templates qui l'écrivent). Ce
    contrôle lit les templates, seulement quand la sélection perd une balise ; Google
    indisponible : `502 service=drive`, rien n'est retiré."""
    lignes = await types_document.choisir_balises(
        db,
        type_document_id=type_document_id,
        balise_ids=donnees.balise_ids,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(lambda: [BaliseOut.model_validate(ligne) for ligne in lignes])


@router.get(
    "/{type_document_id}/balises-template", summary="Balises écrites dans le template du type"
)
async def lire_balises_template(
    db: SessionDb,
    principal: Gestion,
    type_document_id: IdType,
    type_contrat: Annotated[
        TypeContrat | None,
        Query(
            description=(
                "Lire le template retenu pour une étude de ce type de contrat : le sien s'il en "
                "a un, sinon celui du type. Absent : le template du type."
            )
        ),
    ] = None,
) -> BalisesTemplateOut:
    """Clés `{{…}}` du texte du template, chacune avec la balise du référentiel qui la porte :
    ce qui sert à ajouter d'un geste celles que le type n'emploie pas encore. Les balises d'un
    type valent pour tous ses templates : l'écran lit chacun, par `type_contrat`.

    Rien n'est écrit. Refus `409` : pas de template (`template_absent`), template disparu
    (`template_introuvable`) ou non remplissable ; Google indisponible : `502 service=drive`.
    Une balise ordinaire qui ne figure que dans les notes du présentateur d'un Slides n'est pas
    relevée ; les directives de rendu qui y sont écrites, elles, sont contrôlées.

    `constats` : ce qui manque ou est mal formé dans les marqueurs de rendu du template (GEN-09)
    — ligne modèle ambiguë, bloc non fermé, condition ou liste inconnue, zone ou légende
    absente. Rien n'est refusé : la génération, elle, refusera ce template tant qu'ils
    restent.

    `constats_signature` : les directives de signature (`{{#signature president}}`,
    `{{#signature recipient}}`) qui manquent au template d'un type signable (SIG-03). Non
    bloquants : la génération passe, l'envoi en signature sera refusé."""
    type_document = await run_in_threadpool(types_document.obtenir, db, type_document_id)
    cles, constats, signatures = await types_document.controler_template(
        type_document, type_contrat=type_contrat
    )
    par_cle = await run_in_threadpool(balises.identifiants_par_cle, db, cles)
    return BalisesTemplateOut(
        cles=[CleTemplateOut(cle=cle, balise_id=par_cle.get(cle)) for cle in cles],
        constats=[ConstatTemplateOut(code=c.code.value, message=c.message) for c in constats],
        constats_signature=[
            ConstatTemplateOut(code=c.code.value, message=c.message) for c in signatures
        ],
    )
