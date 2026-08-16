"""Contrat public de la carte HubSpot (HUB-01 à HUB-06, cahier §7).

Règle structurante de ce module : **une transaction sans étude n'est pas une erreur**
(HUB-06). Tous les champs métier sont donc optionnels et le contrat porte un `message`
d'état vide explicite — la carte affiche une invitation, pas une erreur rouge.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.document import DocumentOut
from app.schemas.etude import EtudeJsonOut, EtudeOut


class CarteContexteOut(BaseModel):
    """Contexte affiché par la carte pour une transaction (HUB-01, HUB-03 à HUB-06)."""

    hubspot_deal_id: str

    #: `null` si la transaction n'est associée à aucune étude ETIC Docs (HUB-06).
    etude: EtudeOut | None = None
    #: `null` si l'étude n'a pas encore de JSON, ou s'il n'y a pas d'étude.
    json_etude: EtudeJsonOut | None = None

    #: Lien profond vers la vue de l'étude dans l'admin (HUB-05), `null` sans étude.
    lien_admin: str | None = None

    #: Message d'état vide à afficher tel quel quand `etude` est `null` (HUB-06).
    message: str | None = None


class CarteDocumentsOut(BaseModel):
    """Documents d'une transaction, prêts pour les sections de la carte (§7.1).

    Répartis par famille pour que la carte n'ait aucune règle métier à appliquer :
    « Documents d'étude » lit `contractuels` + `autres` (HUB-01), « Gestion trésorerie »
    lit `tresorerie` (HUB-02). La famille vient du référentiel des types (`DATABASE.md`
    §4.3), pas d'une heuristique sur le nom de fichier.
    """

    hubspot_deal_id: str
    etude_id: int | None = None
    contractuels: list[DocumentOut] = Field(default_factory=list)
    tresorerie: list[DocumentOut] = Field(default_factory=list)
    autres: list[DocumentOut] = Field(default_factory=list)
    total: int = 0
    message: str | None = None


class CarteResynchronisationIn(BaseModel):
    """Déclenchement de « Rafraîchir la synchro » depuis la carte (HUB-04)."""

    hubspot_deal_id: str = Field(min_length=1, max_length=128)


class CarteLiaisonIn(BaseModel):
    """Finalisation du liage de compte après la popup SSO (AUTH-05)."""

    hubspot_deal_id: str | None = Field(default=None, max_length=128)
