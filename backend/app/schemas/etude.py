"""Contrat public des études et de leur JSON (cahier §5.1, §5.4 — ADM-05).

`ARCHITECTURE.md` §2.1 : `schemas/*` est le contrat public, et c'est de lui que le front
dérive ses types via l'OpenAPI (§8). Un champ renommé ici devient une erreur de compilation
côté front, pas un `undefined` au runtime — d'où le soin apporté aux noms.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.etude_json import EtudeJsonV1, SyncSource


class EtudeOut(BaseModel):
    """Une étude telle qu'exposée par l'API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    #: 4 chiffres, dérivé du `dealname` HubSpot (MET-13). Jamais saisi, jamais modifiable.
    numero: str
    hubspot_deal_id: str
    created_at: datetime
    updated_at: datetime


class EtudeCreationIn(BaseModel):
    """Création d'une étude — **le numéro n'est pas un champ d'entrée** (MET-13).

    Le numéro est dérivé du nom de la transaction par `services/numero_etude.py`. L'absence
    volontaire de champ `numero` dans ce schéma est la première ligne de défense : le front
    ne peut pas proposer de le saisir, puisqu'il n'existe pas dans le contrat.
    """

    model_config = ConfigDict(extra="forbid")

    hubspot_deal_id: str = Field(min_length=1, max_length=128)
    #: Nom de la transaction, source de la dérivation du numéro (MET-13). Optionnel : s'il
    #: est absent, le service le relit dans HubSpot plutôt que de faire confiance au client.
    dealname: str | None = Field(default=None, max_length=500)


class FraicheurOut(BaseModel):
    """Fraîcheur du JSON d'étude (MET-08, MET-10) — affichée par la carte (HUB-04)."""

    #: Horodatage de la dernière synchronisation ou édition.
    sync_at: datetime
    #: Provenance de la dernière écriture.
    sync_source: SyncSource
    #: Âge en secondes au moment de la réponse.
    age_secondes: float
    #: `True` si l'âge dépasse le seuil de fraîcheur appliqué (MET-10).
    perimee: bool
    seuil_secondes: float


class EtudeJsonOut(BaseModel):
    """JSON d'étude servi par l'API (ADM-05).

    `payload` est typé `EtudeJsonV1` — pas `dict` — pour que le front reçoive la structure
    réelle depuis l'OpenAPI. Corollaire assumé : un payload en base non conforme au schéma
    courant est signalé par un `json_schema_invalid` explicite à la lecture, plutôt que
    d'être servi silencieusement à un front qui ne saurait pas l'afficher (MET-07).
    """

    etude_id: int
    schema_version: int
    payload: EtudeJsonV1
    fraicheur: FraicheurOut
    updated_at: datetime


class EtudeJsonIn(BaseModel):
    """Édition du JSON d'étude (ADM-05).

    `payload` est délibérément un `dict` **non typé** ici : la validation est faite par
    `schemas/etude_json.valider_payload()`, qui produit `json_schema_invalid` (422) avec des
    détails métier (MET-07). Le typer en `EtudeJsonV1` ferait rejeter la requête par
    FastAPI en `validation_error` générique avant d'atteindre le service, et priverait
    l'utilisateur du message explicite exigé par MET-07.

    Les champs calculés éventuellement présents sont ignorés et recalculés (MET-06).
    """

    model_config = ConfigDict(extra="forbid")

    payload: dict[str, Any]
