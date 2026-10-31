"""Contrat public de l'envoi en signature électronique (Lot 3, cahier §6.4, SIG-01 à SIG-10).

Servi à l'admin et à la carte : le bloc `signature` d'un document (`DocumentGestionOut`,
`DocumentCarteOut`), l'aperçu des signataires avant l'envoi, et le corps des actions de la carte.
Rien de propre au prestataire n'y figure (INT-06), et aucune coordonnée de contact n'y est
persistée : l'aperçu sert le nom et l'e-mail des signataires, lus à l'instant, pour la seule
confirmation (MET-18).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, computed_field

from app.core import libelles
from app.core.libelles import libelle
from app.schemas.common import SORTIE_COMPLETE
from app.schemas.etude import DocumentCarteIn

#: Statut d'un dossier de signature — miroir de `integrations/signature/base.StatutSignature`.
StatutDossierSignature = Literal["brouillon", "envoye", "signe", "refuse", "expire", "annule"]

#: Où en est un signataire — miroir de `StatutSignataire`.
StatutSignataireSignature = Literal["en_attente", "envoye", "ouvert", "signe", "refuse"]

#: Rôle d'un signataire : le président d'ETIC, puis la contrepartie — le contact « Signataire »
#: (famille contractuelle) ou l'intervenant (RM, RMAV, RMRU) : `ROLE_PRESIDENT`
#: (`integrations/signature/base.py`), puis `DefinitionNature.role_destinataire`
#: (`roles_hubspot.ROLE_SIGNATAIRE`, `ROLE_INTERVENANT`).
RoleSignataire = Literal["president", "signataire", "intervenant"]

#: Action de signature qu'un écran peut proposer sur un document (`SignatureDocumentOut.actions`).
ActionSignature = Literal["envoyer", "annuler", "relancer"]


class SuiviSignataireOut(BaseModel):
    """Un signataire d'un envoi, dans l'ordre de signature (SIG-09) — sans coordonnées."""

    model_config = SORTIE_COMPLETE

    ordre: int
    role: RoleSignataire
    statut: StatutSignataireSignature
    #: Date du dernier changement de statut de ce signataire, quand le prestataire la donne.
    horodatage: datetime | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def role_libelle(self) -> str:
        """Rôle tel qu'il s'affiche : « Président », « Signataire », « Intervenant.e »."""
        return libelle(libelles.ROLES_SIGNATAIRE, self.role)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def statut_libelle(self) -> str:
        """Statut tel qu'il s'affiche, en minuscules : « Président : signé »."""
        return libelle(libelles.STATUTS_SIGNATAIRE, self.statut)


class SignatureDocumentOut(BaseModel):
    """Signature électronique d'un document, prête à afficher (SIG-09) : le **dernier** envoi
    et les actions possibles.

    `statut` est nul tant que le document n'a jamais été envoyé ; `signataires` est alors vide.
    `actions` ne dépend que de l'état — nature et origine du document, son statut, un envoi
    ouvert, et la signature activée sur ce déploiement —, dans l'ordre `envoyer` ; `relancer`,
    `annuler`. Les droits sont ceux de l'écran (`eticdocs.write` sur la carte, `manage` dans
    l'admin) : il ne propose que ce qu'il y lit s'il peut écrire, et le serveur revérifie à
    l'action.
    """

    model_config = SORTIE_COMPLETE

    statut: StatutDossierSignature | None = None
    signataires: list[SuiviSignataireOut] = Field(default_factory=list)
    #: Motif d'un refus, d'une expiration ou d'une annulation, rédigé pour l'utilisateur (SIG-07).
    motif_fin: str | None = None
    #: Lien d'ouverture du PDF signé déposé sur le Drive, une fois le document signé (SIG-06).
    lien_pdf_signe: str | None = None
    actions: list[ActionSignature] = Field(default_factory=list)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def statut_libelle(self) -> str | None:
        """Statut du dernier envoi tel qu'il s'affiche ; nul sans envoi."""
        return None if self.statut is None else libelle(libelles.STATUTS_SIGNATURE, self.statut)


class SignatairePrevuOut(BaseModel):
    """Un signataire tel que l'envoi le retiendrait, pour la confirmation (SIG-04).

    Nom et e-mail sont lus à l'instant (annuaire ETIC Members, HubSpot) et ne sont servis qu'ici,
    jamais persistés (MET-18). `refus` dit ce qui empêche l'envoi pour ce signataire, et quoi
    corriger ; nul s'il est prêt.
    """

    model_config = SORTIE_COMPLETE

    ordre: int
    role: RoleSignataire
    nom: str | None = None
    email: str | None = None
    refus: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def role_libelle(self) -> str:
        """Rôle tel qu'il s'affiche."""
        return libelle(libelles.ROLES_SIGNATAIRE, self.role)


class ApercuSignatureOut(BaseModel):
    """Aperçu d'un envoi en signature : les signataires, dans l'ordre (SIG-02).

    `envoyable` : aucun signataire n'est refusé. L'emplacement des signatures (SIG-03) n'est
    contrôlé qu'à l'envoi, sur le PDF exporté à ce moment-là.
    """

    model_config = SORTIE_COMPLETE

    document_id: int
    signataires: list[SignatairePrevuOut]
    envoyable: bool


class SignatureCarteIn(DocumentCarteIn):
    """Action de signature demandée depuis la carte : aperçu, envoi, annulation ou relance ;
    contrôle d'appartenance de `DocumentCarteIn`."""
