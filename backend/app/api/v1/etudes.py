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
from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ
from app.core.db import get_db
from app.models import EtudeJson
from app.schemas.common import Paginated
from app.schemas.contexte import ContexteEtude
from app.schemas.etude import EtudeCreationIn, EtudeJsonIn, EtudeJsonOut, EtudeOut
from app.schemas.export import ExportEtudesJson
from app.services import contexte_etude, etudes, etudes_json, export_json

router = APIRouter(prefix="/etudes", tags=["etudes"])

Lecture = Annotated[Principal, Depends(require_permission(PERMISSION_READ))]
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
    principal: Lecture,
    numero: Annotated[str | None, Query(description="Numéro d'étude exact (4 chiffres).")] = None,
    hubspot_deal_id: Annotated[str | None, Query(description="Transaction HubSpot.")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Paginated[EtudeOut]:
    lignes, total = etudes.lister(
        db, numero=numero, hubspot_deal_id=hubspot_deal_id, limit=limit, offset=offset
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
async def obtenir_etude(db: Db, principal: Lecture, etude_id: IdEtude) -> EtudeOut:
    return EtudeOut.model_validate(etudes.obtenir(db, etude_id))


@router.post("", status_code=status.HTTP_201_CREATED, summary="Crée une étude (stub §15.6)")
async def creer_etude(
    db: Db, principal: Gestion, request: Request, donnees: EtudeCreationIn
) -> EtudeOut:
    """TODO(Lot 1 — §15.6) : procédure de création et de rattachement non tranchée ;
    voir CAHIER_DES_CHARGES.md §15. Répond 501, jamais une étude inventée."""
    etude = etudes.creer(
        db,
        hubspot_deal_id=donnees.hubspot_deal_id,
        dealname=donnees.dealname,
        principal=principal,
    )
    return EtudeOut.model_validate(etude)


@router.get("/{etude_id}/json", summary="JSON d'étude (ADM-05)")
async def obtenir_json(db: Db, principal: Lecture, etude_id: IdEtude) -> EtudeJsonOut:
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


@router.post("/{etude_id}/resynchroniser", summary="Resynchronise avec HubSpot (stub §15.5)")
async def resynchroniser(
    db: Db, principal: Gestion, request: Request, etude_id: IdEtude
) -> EtudeJsonOut:
    """TODO(Lot 1 — MET-09, §15.5) : répartition champ par champ non tranchée ;
    voir CAHIER_DES_CHARGES.md §15. Répond 501, jamais un JSON partiellement synchronisé."""
    ligne = etudes_json.resynchroniser(db, etude_id=etude_id, principal=principal, request=request)
    return _json_out(ligne)


@router.get("/{etude_id}/contexte", summary="Contexte d'étude agrégé (stub GEN-01)")
async def contexte(db: Db, principal: Lecture, etude_id: IdEtude) -> ContexteEtude:
    """TODO(Lot 1 — GEN-01) : agrégation non écrite ; les types sont réels
    (`schemas/contexte.py`). Voir CAHIER_DES_CHARGES.md §5.5."""
    return await contexte_etude.agreger(db, etude_id=etude_id)
