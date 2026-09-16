"""Études et JSON d'étude (ADM-05, MET-06/07/12, GEN-01).

Routeur mince : chemin, permission, schémas, appel de service. Toute la règle vit dans
`services/etudes.py`, `services/etudes_json.py`, `services/export_json.py` et
`services/contexte_etude.py`.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Request, status
from sqlalchemy.orm import Session

from app.auth.deps import Principal, require_permission
from app.core.constants import PERMISSION_MANAGE
from app.core.db import get_db
from app.models import EtudeJson
from app.schemas.common import Paginated, SensTri
from app.schemas.contexte import ContexteEtude
from app.schemas.etude import (
    EtudeCreationIn,
    EtudeJsonIn,
    EtudeJsonOut,
    EtudeOut,
    TriEtudes,
    TypeContrat,
)
from app.schemas.export import ExportEtudesJson
from app.services import contexte_etude, creation_etude, etudes, etudes_json, export_json

router = APIRouter(prefix="/etudes", tags=["etudes"])

Gestion = Annotated[Principal, Depends(require_permission(PERMISSION_MANAGE))]
Db = Annotated[Session, Depends(get_db)]
IdEtude = Annotated[int, Path(ge=1, description="Identifiant technique de l'étude.")]


def _json_out(ligne: EtudeJson) -> EtudeJsonOut:
    """Sérialisation du JSON d'étude — relecture typée + fraîcheur (MET-07, MET-08)."""
    return EtudeJsonOut(
        etude_id=ligne.etude_id,
        schema_version=ligne.schema_version,
        payload=etudes_json.modele_valide(ligne),
        fraicheur=etudes_json.fraicheur(ligne),
        updated_at=ligne.updated_at,
    )


@router.get("", summary="Liste les études")
async def lister_etudes(
    db: Db,
    principal: Gestion,
    numero: Annotated[
        str | None, Query(max_length=32, description="Identifiant d'étude exact.")
    ] = None,
    hubspot_deal_id: Annotated[
        str | None, Query(max_length=128, description="Transaction HubSpot.")
    ] = None,
    type_contrat: Annotated[
        list[TypeContrat] | None,
        Query(description="Types de contrat à inclure (répétable) : exclut les autres."),
    ] = None,
    recherche: Annotated[
        str | None,
        Query(
            max_length=128,
            description="Saisie libre : début d'identifiant d'étude ou fragment de transaction.",
        ),
    ] = None,
    tri: Annotated[TriEtudes, Query(description="Colonne de tri.")] = "numero",
    sens: Annotated[SensTri, Query(description="Sens du tri.")] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Paginated[EtudeOut]:
    lignes, total = etudes.lister(
        db,
        numero=numero,
        hubspot_deal_id=hubspot_deal_id,
        types_contrat=type_contrat,
        recherche=recherche,
        tri=tri,
        sens=sens,
        limit=limit,
        offset=offset,
    )
    return Paginated[EtudeOut](
        items=[EtudeOut.model_validate(ligne) for ligne in lignes],
        total=total,
        limit=limit,
        offset=offset,
    )


# Déclaré **avant** `/{etude_id}` : sans cela, « export » serait capté comme identifiant
# d'étude et la route ne serait jamais atteinte.
@router.get("/export", summary="Exporte en masse les JSON d'étude (MET-12)")
async def exporter_json(
    db: Db,
    principal: Gestion,
    limit: Annotated[int, Query(ge=1, le=export_json.LIMITE_MAX)] = export_json.LIMITE_MAX,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExportEtudesJson:
    return export_json.exporter(db, limit=limit, offset=offset)


@router.get("/{etude_id}", summary="Détail d'une étude")
async def obtenir_etude(db: Db, principal: Gestion, etude_id: IdEtude) -> EtudeOut:
    return EtudeOut.model_validate(etudes.obtenir(db, etude_id))


@router.post("", status_code=status.HTTP_201_CREATED, summary="Crée l'étude d'une transaction")
async def creer_etude(
    db: Db, principal: Gestion, request: Request, donnees: EtudeCreationIn
) -> EtudeOut:
    """Crée l'étude d'une transaction HubSpot (§5.1.1), avec sa convention cadre pour un BC.

    Nom, type de contrat et identifiant sont **lus dans HubSpot**, jamais fournis par le client.
    """
    etude = await creation_etude.creer(
        db, hubspot_deal_id=donnees.hubspot_deal_id, principal=principal, request=request
    )
    return EtudeOut.model_validate(etude)


@router.get("/{etude_id}/json", summary="JSON d'étude (ADM-05)")
async def obtenir_json(db: Db, principal: Gestion, etude_id: IdEtude) -> EtudeJsonOut:
    return _json_out(etudes_json.obtenir(db, etude_id))


@router.put("/{etude_id}/json", summary="Remplace le JSON d'étude (ADM-05, MET-06/07)")
async def remplacer_json(
    db: Db,
    principal: Gestion,
    request: Request,
    etude_id: IdEtude,
    donnees: EtudeJsonIn,
) -> EtudeJsonOut:
    """Valide (MET-07), recalcule les champs calculés (MET-06) et journalise (NFR-04)."""
    ligne = etudes_json.remplacer(
        db,
        etude_id=etude_id,
        payload=donnees.payload,
        principal=principal,
        source=etudes_json.SOURCE_ADMIN,
        request=request,
    )
    return _json_out(ligne)


@router.post("/{etude_id}/resynchroniser", summary="Resynchronise avec HubSpot (MET-09)")
async def resynchroniser(
    db: Db, principal: Gestion, request: Request, etude_id: IdEtude
) -> EtudeJsonOut:
    """Synchronise le bloc Personnes depuis HubSpot et met la fraîcheur à jour (ADM-05).

    Un renommage de la transaction répond `409 study_number_mismatch` sans renuméroter
    (MET-15) ; HubSpot indisponible répond `502` sans écriture partielle (NFR-06).
    """
    ligne = await etudes_json.resynchroniser(
        db, etude_id=etude_id, principal=principal, request=request
    )
    return _json_out(ligne)


@router.get("/{etude_id}/contexte", summary="Contexte d'étude agrégé (GEN-01)")
async def contexte(db: Db, principal: Gestion, etude_id: IdEtude) -> ContexteEtude:
    """Transaction, contacts, entreprise, JSON d'étude et officiers (AUTH-07).

    Une source externe indisponible est nommée dans `sources_indisponibles` : le contexte
    est servi partiel et explicitement marqué, jamais complété par des valeurs inventées.
    """
    return await contexte_etude.agreger(db, etude_id=etude_id)
