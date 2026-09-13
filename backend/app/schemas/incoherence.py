"""Contrat public des incohérences étude ↔ transaction (cahier §5.1.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

NatureIncoherence = Literal["identifiant_en_double", "numero_divergent", "type_contradictoire"]


class IncoherenceOut(BaseModel):
    """Incohérence constatée entre une étude et sa transaction HubSpot.

    `message` est rédigé par le serveur et dit **quoi corriger dans HubSpot** : c'est la seule
    correction possible, ETIC Docs ne renumérote jamais une étude.
    """

    id: int
    nature: NatureIncoherence
    hubspot_deal_id: str
    etude_id: int | None = None
    #: Identifiant de l'étude concernée, dénormalisé pour l'affichage.
    etude_numero: str | None = None
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    detectee_at: datetime
    verifiee_at: datetime
    #: `null` tant que l'incohérence est ouverte.
    levee_at: datetime | None = None
