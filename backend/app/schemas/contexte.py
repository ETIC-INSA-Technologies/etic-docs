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


class PosteAnnuaire(BaseModel):
    """Poste tenu sur l'année de mandat — `ExtPositionBrief` d'ETIC Members (AUTH-07).

    ETIC Members le sert en **objet** `{code, name, category, is_board}` (`DIRECTORY_API.md` §2),
    jamais en chaîne : c'est ce modèle, champ pour champ, sous les noms français du contexte.
    Les quatre champs sont requis, comme côté ETIC Members : un poste incomplet est une réponse
    hors contrat, traitée en indisponibilité de l'annuaire (NFR-06), pas complétée à l'aveugle.
    """

    #: `code` — identifiant stable du poste (`president`, `respo_dsi`…).
    code: str
    #: `name` — libellé affichable, tel que saisi dans ETIC Members.
    libelle: str
    #: `category` — `president`, `secretary_general`, `treasurer`, `board`, `member` ou `other`.
    categorie: str
    #: `is_board` — le poste siège au conseil d'administration.
    membre_du_ca: bool


class Officier(BaseModel):
    """Titulaire d'un siège de l'annuaire ETIC Members (AUTH-07).

    Traduction d'un `ExtDirectoryMember` restreint aux champs demandés par
    `integrations/annuaire.py::CHAMPS_OFFICIERS`. `genre` (`male`, `female` ou `null`) sert les
    accords de la génération (« le président » / « la présidente », Lot 2) ; `nom_affiche`
    est le libellé prêt à afficher calculé par ETIC Members, jamais vide quand il est servi.
    """

    membre_id: str | None = None
    prenom: str | None = None
    nom: str | None = None
    nom_affiche: str | None = None
    genre: str | None = None
    poste: PosteAnnuaire | None = None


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
