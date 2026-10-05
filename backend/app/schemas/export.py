"""Contrat public de l'export en masse des JSON d'étude — MET-12 (cahier §5.4.6).

Format **stable** : il alimentera à terme une base vectorisée et des recherches par domaine,
phase ou livrable (vectorisation : Lot 3, §3.4). Trois propriétés le rendent stable :

- `format` et `format_version` identifient l'enveloppe indépendamment du schéma des JSON ;
- chaque étude porte **sa** `schema_version` — un export peut donc mélanger des versions
  pendant une fenêtre de migration sans devenir ambigu (MET-07) ;
- les études dont le JSON est invalide sont **listées** dans `ignorees`, jamais tues : un
  export silencieusement incomplet corromprait l'index construit à partir de lui.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ExportEtudeJson(BaseModel):
    """Une étude exportée, avec son JSON et sa version de schéma."""

    etude_id: int
    numero: str
    hubspot_deal_id: str
    schema_version: int
    #: Dernière synchronisation HubSpot du JSON ; `null` s'il n'a jamais été synchronisé.
    sync_at: datetime | None
    #: Payload validé puis recalculé : ce qui sort de l'export est toujours conforme à sa
    #: version de schéma et cohérent sur ses champs calculés (MET-06).
    payload: dict[str, Any]


class ExportEtudeIgnoree(BaseModel):
    """Étude écartée de l'export, avec la raison — jamais silencieuse."""

    etude_id: int
    numero: str
    raison: str


class ExportEtudesJson(BaseModel):
    """Enveloppe de l'export en masse (MET-12)."""

    #: Identifiant du format d'enveloppe — permet à un consommateur de refuser un fichier
    #: qu'il ne sait pas lire au lieu de l'interpréter de travers.
    format: str
    format_version: int
    genere_le: datetime
    schema_version_courante: int

    nombre: int
    etudes: list[ExportEtudeJson] = Field(default_factory=list)
    ignorees: list[ExportEtudeIgnoree] = Field(default_factory=list)
