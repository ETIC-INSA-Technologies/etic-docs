"""Contexte d'étude agrégé — GEN-01 (cahier §5.5).

**Ces types sont réels et définitifs ; seule leur alimentation est stubbée**
(`services/contexte_etude.py`). C'est volontaire : le Lot 2 génèrera les documents en
remplaçant les balises d'un template par des valeurs issues de ce contexte, et le
référentiel de balises (ADM-03) se définit contre cette structure. Le contrat devait donc
exister avant l'agrégation.

Les propriétés HubSpot sont exposées en dictionnaires libres (`proprietes`) plutôt qu'en
champs nommés : les propriétés réellement disponibles sur le portail ETIC ne sont pas
documentées à ce stade (`INTEGRATIONS.md` en fait foi) et inventer une liste de champs
créerait un contrat faux, plus coûteux à corriger qu'un dictionnaire à resserrer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.etude import EtudeJsonOut, EtudeOut


class TransactionHubSpot(BaseModel):
    """Transaction HubSpot rattachée à l'étude (INT-01)."""

    hubspot_deal_id: str
    #: Propriété `dealname` : source de dérivation du numéro d'étude (MET-13).
    dealname: str | None = None
    proprietes: dict[str, Any] = Field(default_factory=dict)


class ContactHubSpot(BaseModel):
    """Contact associé à la transaction, avec son rôle métier (§5.2)."""

    hubspot_contact_id: str
    #: Clé de rôle **métier** (`client`, `intervenant`, `signataire`, `payeur`), résolue par
    #: `services/roles_hubspot.py` depuis le nom interne du libellé d'association HubSpot.
    #: Le nom interne n'apparaît jamais dans ce contrat (MET-03).
    role_metier: str | None = None
    proprietes: dict[str, Any] = Field(default_factory=dict)


class EntrepriseHubSpot(BaseModel):
    """Entreprise associée à la transaction (INT-01)."""

    hubspot_company_id: str
    nom: str | None = None
    proprietes: dict[str, Any] = Field(default_factory=dict)


class Officier(BaseModel):
    """Titulaire d'un siège de l'annuaire ETIC Members (AUTH-07)."""

    membre_id: str | None = None
    prenom: str | None = None
    nom: str | None = None
    poste: str | None = None


class OfficiersAnnuaire(BaseModel):
    """Les trois sièges exigés par AUTH-07. Un siège vacant vaut `null`."""

    president: Officier | None = None
    secretaire_general: Officier | None = None
    tresorier: Officier | None = None


class ContexteEtude(BaseModel):
    """Tout ce qu'il faut pour générer un document d'étude (GEN-01).

    `sources_indisponibles` porte l'état dégradé exigé par NFR-06 : si HubSpot ou l'annuaire
    ne répond pas, le contexte est servi **partiel et explicitement marqué comme tel**,
    plutôt qu'échoué en bloc ou — pire — complété par des valeurs par défaut qui
    finiraient imprimées dans une convention signée.
    """

    etude: EtudeOut
    json_etude: EtudeJsonOut | None = None
    transaction: TransactionHubSpot | None = None
    contacts: list[ContactHubSpot] = Field(default_factory=list)
    entreprise: EntrepriseHubSpot | None = None
    officiers: OfficiersAnnuaire = Field(default_factory=OfficiersAnnuaire)

    genere_le: datetime
    sources_indisponibles: list[str] = Field(default_factory=list)
