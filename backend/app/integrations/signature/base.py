"""Interface neutre de « fournisseur de signature » (INT-06).

**Aucun code LiveConsent dans les Lots 1 et 2** — c'est exactement ce qui protège du risque
§14.6 : les capacités de l'API du prestataire ne sont pas validées, et le socle ne doit pas se
coupler à un contrat qu'il ne connaît pas. Le vocabulaire ci-dessous est celui du **métier**, pas
celui d'un prestataire : « dossier de signature », « signataire », « statut ». Aucun champ n'est
repris d'une documentation fournisseur.

Ce que le Lot 3 aura à faire (§3.4, §6.4) : écrire *une* classe implémentant
`FournisseurSignature`, sans toucher aux services ni au modèle de données. Ce que le socle
prouve : l'abstraction tient, via `app/integrations/signature/factice.py`.

Contrat d'erreur : une implémentation signale toute défaillance du prestataire par une
`IntegrationError(service=<nom du fournisseur>, …)` — traduite au bord en `502`
`external_service_unavailable` comme n'importe quelle intégration (NFR-06).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, BinaryIO, Protocol, runtime_checkable


class StatutSignature(StrEnum):
    """Statut d'un dossier chez le fournisseur — **valeurs ASCII sans accent** (`DATABASE.md` §2).

    Les trois premières valeurs sont **alignées sur les statuts de document** de DATA-03
    (`core.constants.STATUTS_DOCUMENT` : `brouillon`, `envoye`, `signe`), ce qui rend la
    projection statut fournisseur → statut document triviale et vérifiable.

    Les trois dernières sont des **états terminaux propres au prestataire** : tout fournisseur
    sérieux les distingue, et les ignorer condamnerait à afficher « envoyé » pour un dossier
    refusé. Elles ne sont pas des statuts de document : leur projection relève de la machine à
    états (DATA-03) au moment où le Lot 3 branchera un vrai fournisseur.
    """

    BROUILLON = "brouillon"
    ENVOYE = "envoye"
    SIGNE = "signe"
    REFUSE = "refuse"
    EXPIRE = "expire"
    ANNULE = "annule"

    @property
    def est_terminal(self) -> bool:
        """Un statut terminal ne bougera plus : inutile de re-interroger le fournisseur."""
        return self in {
            StatutSignature.SIGNE,
            StatutSignature.REFUSE,
            StatutSignature.EXPIRE,
            StatutSignature.ANNULE,
        }


@dataclass(frozen=True, slots=True)
class SignataireSignature:
    """Une personne appelée à signer.

    `role` porte le **rôle métier** d'ETIC Docs (§5.2 : `signataire`, `payeur`…), résolu en amont
    par `app/services/roles_hubspot.py` — jamais un nom interne HubSpot, jamais un rôle maison du
    prestataire.
    """

    nom_complet: str
    email: str
    role: str | None = None
    telephone: str | None = None


@dataclass(frozen=True, slots=True)
class DemandeSignature:
    """Demande d'envoi en signature d'un document déjà produit.

    `contenu` est un **flux binaire** (et non des `bytes`) : le document ne transite ni par la
    base (INT-04) ni intégralement par la mémoire.
    """

    document_id: str
    nom_document: str
    contenu: BinaryIO
    signataires: Sequence[SignataireSignature]
    mime_type: str = "application/pdf"
    message: str | None = None
    metadonnees: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DossierSignature:
    """État d'un dossier de signature chez le fournisseur.

    `details` reste volontairement libre : c'est le seul endroit où une donnée propre à un
    prestataire peut apparaître, et elle n'est jamais interprétée par le domaine.
    """

    fournisseur: str
    dossier_id: str
    statut: StatutSignature
    document_id: str | None = None
    url_signature: str | None = None
    horodatage: datetime | None = None
    details: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class FournisseurSignature(Protocol):
    """Ce qu'ETIC Docs attend d'un prestataire de signature — et **rien de plus** (INT-06).

    Quatre opérations suffisent au cycle de vie visé par le Lot 3 : envoyer, suivre, annuler,
    récupérer le document signé. Toute méthode supplémentaire serait une supposition sur un
    contrat non validé (§14.6).
    """

    nom: str

    async def envoyer(self, demande: DemandeSignature) -> DossierSignature:
        """Crée le dossier chez le fournisseur et le transmet aux signataires."""
        ...

    async def statut(self, dossier_id: str) -> DossierSignature:
        """État courant du dossier (interrogation ; le Lot 3 pourra y ajouter des webhooks)."""
        ...

    async def annuler(self, dossier_id: str, *, motif: str | None = None) -> DossierSignature:
        """Annule un dossier encore ouvert."""
        ...

    async def telecharger_signe(self, dossier_id: str, destination: BinaryIO) -> int:
        """Écrit le document signé dans `destination` **en flux** et renvoie le nombre d'octets.

        Écrire dans un flux plutôt que renvoyer des `bytes` garde la porte fermée : le document
        signé ira sur le Drive (INT-03), jamais en base (INT-04), sans passer par la RAM.
        """
        ...
