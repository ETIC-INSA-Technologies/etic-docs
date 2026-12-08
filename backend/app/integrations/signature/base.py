"""Interface neutre de « fournisseur de signature » (INT-06).

Le vocabulaire ci-dessous est celui du **métier**, pas celui d'un prestataire : « dossier de
signature », « signataire », « statut », « emplacement ». Aucun champ n'est repris d'une
documentation fournisseur : c'est ce qui protège du risque §14.6 — changer de prestataire reste
une affaire d'*une* classe, sans toucher aux services ni au modèle de données.

Implémentations : `factice.py` (développement et tests, aucun réseau) et `liveconsent.py`
(LiveConsent, prestataire retenu au Lot 3, `INTEGRATIONS.md` §4). Le choix se fait par
`SIGNATURE_FOURNISSEUR`, via la fabrique `app.integrations.signature.fournisseur_signature`.

Contrat d'erreur : une implémentation signale toute défaillance du prestataire par une
`IntegrationError` — `service=SERVICE_SIGNATURE` pour un prestataire réel, `"factice"` pour le
double — traduite au bord en `502` `external_service_unavailable` comme n'importe quelle
intégration (NFR-06). Les codes métier propres à la signature (`credits_insuffisants`,
`statut_incompatible`…) sont documentés dans `INTEGRATIONS.md` §4.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any, BinaryIO, Final, Protocol, runtime_checkable

#: Rôle du premier signataire de tout envoi (SIG-02) : le président d'ETIC signe d'abord ; la
#: contrepartie a le rôle de sa nature (`DefinitionNature.role_destinataire` : « Signataire » ou
#: intervenant). Le président signe sur la première directive d'emplacement
#: (`rendus.marqueurs.ROLES_SIGNATURE`), la contrepartie — quel que soit son rôle — sur la seconde.
ROLE_PRESIDENT: Final[str] = "president"

#: Codes d'un refus net de la création (rien n'est créé) : crédits épuisés, **seulement** quand
#: le prestataire le dit ; tout autre refus, avec son motif (`INTEGRATIONS.md` §4.6).
CODE_CREDITS_INSUFFISANTS: Final[str] = "credits_insuffisants"
CODE_DEMANDE_REFUSEE: Final[str] = "demande_refusee"

#: Les rôles métier d'un signataire (`SignataireSignature.role`), **seuls** admis dans un suivi :
#: le président d'ETIC, le contact « Signataire » de la transaction, l'intervenant.
ROLES_SIGNATAIRE: Final[frozenset[str]] = frozenset({ROLE_PRESIDENT, "signataire", "intervenant"})


class StatutSignature(StrEnum):
    """Statut d'un dossier chez le fournisseur — **valeurs ASCII sans accent** (`DATABASE.md` §2).

    Les trois premières valeurs sont **alignées sur les statuts de document** de DATA-03
    (`core.constants.STATUTS_DOCUMENT` : `brouillon`, `envoye`, `signe`), ce qui rend la
    projection statut fournisseur → statut document triviale et vérifiable.

    Les trois dernières sont des **états terminaux propres au prestataire** : tout fournisseur
    sérieux les distingue, et les ignorer condamnerait à afficher « envoyé » pour un dossier
    refusé. Elles ne sont pas des statuts de document : leur projection relève de la machine à
    états (DATA-03).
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


class StatutSignataire(StrEnum):
    """Où en est **un** signataire d'un dossier — valeurs ASCII sans accent.

    `en_attente` : pas encore sollicité (son tour n'est pas venu, signature dans l'ordre) ;
    `envoye` : la demande lui est parvenue ; `ouvert` : il l'a ouverte ; `signe` ; `refuse`.
    """

    EN_ATTENTE = "en_attente"
    ENVOYE = "envoye"
    OUVERT = "ouvert"
    SIGNE = "signe"
    REFUSE = "refuse"


@dataclass(frozen=True, slots=True)
class EmplacementSignature:
    """Où apposer une signature : page (à partir de 1) et position en **points PDF**.

    Les coordonnées sont celles du PDF exporté (origine et sens des axes : ceux du PDF, que le
    lecteur des balises d'emplacement relève tels quels) ; une implémentation les transmet sans
    les recalculer.
    """

    page: int
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class SignataireSignature:
    """Une personne appelée à signer.

    `role` porte le **rôle métier** d'ETIC Docs, jamais un nom interne HubSpot ni un rôle maison
    du prestataire : `president` pour le président d'ETIC, `signataire` pour le contact de rôle
    métier « Signataire » (libellé HubSpot « Signataire », que seul
    `app/services/roles_hubspot.py` épelle — MET-03), `intervenant` pour l'intervenant d'un
    récapitulatif de mission. ⚠️ Le **nom interne** HubSpot `signataire` désigne, lui, le
    *client* (§5.2) : ne jamais le recopier ici. Le rôle est unique dans un dossier : il sert
    d'identifiant du signataire chez le prestataire, à la place de son e-mail.

    `ordre` fixe l'ordre de signature (1 d'abord) ; `emplacements` les endroits où signer.
    `prenom` et `nom`, quand ils sont connus, évitent au prestataire de redécouper
    `nom_complet`.
    """

    nom_complet: str
    email: str
    role: str | None = None
    telephone: str | None = None
    ordre: int = 1
    emplacements: tuple[EmplacementSignature, ...] = ()
    prenom: str | None = None
    nom: str | None = None


@dataclass(frozen=True, slots=True)
class DemandeSignature:
    """Demande d'envoi en signature d'un document déjà produit.

    `contenu` est un **flux binaire** (et non des `bytes`) : le document ne transite pas par la
    base (INT-04). `url_retour` est l'adresse que le prestataire appelle à chaque changement
    d'état (rappel) ; `reference`, l'identifiant du dossier côté ETIC Docs, transmis au
    prestataire pour qu'un même envoi ne puisse pas être créé deux fois.
    """

    document_id: str
    nom_document: str
    contenu: BinaryIO
    signataires: Sequence[SignataireSignature]
    mime_type: str = "application/pdf"
    message: str | None = None
    metadonnees: Mapping[str, str] = field(default_factory=dict)
    url_retour: str | None = None
    reference: str | None = None


@dataclass(frozen=True, slots=True)
class SuiviSignataire:
    """Où en est un signataire — **sans e-mail ni téléphone** : ce suivi est persisté (MET-18).

    `role` est l'un des `ROLES_SIGNATAIRE`, ou `None` quand le fournisseur ne rend pas un rôle
    connu : le domaine le journalise sans le persister (`services/signature/suivi.normaliser`),
    sans le rattacher par son `ordre`, non fiable.
    """

    ordre: int
    role: str | None
    statut: StatutSignataire
    horodatage: datetime | None = None


@dataclass(frozen=True, slots=True)
class DossierSignature:
    """État d'un dossier de signature chez le fournisseur.

    `signataires` est vide quand le fournisseur n'a pas rendu le détail (état relu en échec
    après une annulation ou une relance) : relire `statut` pour l'obtenir. `details` reste
    volontairement libre : c'est le seul endroit où une donnée propre à un prestataire peut
    apparaître, et elle n'est jamais interprétée par le domaine. `expire_le` : échéance de la
    demande, quand le fournisseur la donne (une relance la repousse).
    """

    fournisseur: str
    dossier_id: str
    statut: StatutSignature
    document_id: str | None = None
    url_signature: str | None = None
    horodatage: datetime | None = None
    details: Mapping[str, Any] = field(default_factory=dict)
    signataires: tuple[SuiviSignataire, ...] = ()
    expire_le: datetime | None = None


@runtime_checkable
class FournisseurSignature(Protocol):
    """Ce qu'ETIC Docs attend d'un prestataire de signature — et **rien de plus** (INT-06).

    Six opérations couvrent le cycle de vie du Lot 3 : envoyer, retrouver un envoi au sort
    incertain, suivre, annuler, relancer, récupérer le document signé. Une méthode propre à un
    prestataire (certificat de preuve de LiveConsent) vit sur sa classe, hors de ce contrat.
    """

    nom: str

    async def envoyer(self, demande: DemandeSignature) -> DossierSignature:
        """Crée le dossier chez le fournisseur et le transmet aux signataires."""
        ...

    async def retrouver(self, reference: str) -> DossierSignature | None:
        """Le dossier créé avec cette `reference` (`DemandeSignature.reference`), dans son état
        courant, ou `None` s'il n'existe pas chez le fournisseur.

        Lève le doute sur un `envoyer` au sort incertain (délai dépassé, réponse perdue) : sans
        elle, un dossier créé et facturé resterait inconnu d'ETIC Docs. Une recherche qui échoue
        elle-même lève une `IntegrationError` — l'absence n'est jamais présumée.
        """
        ...

    async def statut(self, dossier_id: str) -> DossierSignature:
        """État courant du dossier, signataire par signataire.

        C'est **lui** qui fait foi : un rappel du prestataire n'est qu'un signal pour le relire.
        """
        ...

    async def annuler(self, dossier_id: str, *, motif: str | None = None) -> DossierSignature:
        """Annule un dossier encore ouvert."""
        ...

    async def relancer(self, dossier_id: str) -> DossierSignature:
        """Relance les signataires d'un dossier encore ouvert (et prolonge sa validité)."""
        ...

    async def telecharger_signe(self, dossier_id: str, destination: BinaryIO) -> int:
        """Écrit le document signé dans `destination` **en flux** et renvoie le nombre d'octets.

        Écrire dans un flux plutôt que renvoyer des `bytes` garde la porte fermée : le document
        signé ira sur le Drive (INT-03), jamais en base (INT-04).
        """
        ...
