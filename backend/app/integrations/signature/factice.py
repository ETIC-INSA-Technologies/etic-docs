"""Fournisseur de signature **factice**, en mémoire (INT-06).

Deux rôles, tous deux exigés par le cahier :

1. **Prouver que l'abstraction tient** — si une implémentation complète du `Protocol` s'écrit sans
   tordre l'interface, l'interface n'est pas taillée pour un prestataire particulier (§14.6).
2. **Servir de double aux tests** — aucun test ne sort sur le réseau (`ARCHITECTURE.md` §11).

Ce module ne contient **aucun** appel réseau et n'est jamais câblé hors développement
(`SIGNATURE_FOURNISSEUR=factice` y est refusé au démarrage) : il vit dans
`integrations/` parce qu'il implémente un contrat d'intégration, pas parce qu'il en est une.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import BinaryIO

from app.integrations.base import IntegrationError
from app.integrations.signature.base import (
    ROLES_SIGNATAIRE,
    DemandeSignature,
    DossierSignature,
    SignataireSignature,
    StatutSignataire,
    StatutSignature,
    SuiviSignataire,
)

NOM_FOURNISSEUR = "factice"

#: Validité d'une demande, à l'envoi puis à chaque relance (`DossierSignature.expire_le`).
DUREE_VALIDITE = timedelta(days=30)

#: Transitions autorisées côté fournisseur. Un dossier signé ne redevient pas brouillon : la
#: machine à états du document (DATA-03) n'aurait aucun sens si le double la contredisait.
_TRANSITIONS: dict[StatutSignature, frozenset[StatutSignature]] = {
    StatutSignature.BROUILLON: frozenset({StatutSignature.ENVOYE, StatutSignature.ANNULE}),
    StatutSignature.ENVOYE: frozenset(
        {
            StatutSignature.SIGNE,
            StatutSignature.REFUSE,
            StatutSignature.EXPIRE,
            StatutSignature.ANNULE,
        }
    ),
}


@dataclass(slots=True)
class _Dossier:
    """État interne d'un dossier factice (jamais exposé tel quel)."""

    dossier_id: str
    document_id: str
    nom_document: str
    signataires: tuple[SignataireSignature, ...]
    statut: StatutSignature
    contenu: bytes
    horodatage: datetime
    expire_le: datetime
    metadonnees: dict[str, str] = field(default_factory=dict)
    url_retour: str | None = None
    reference: str | None = None
    relances: int = 0


class FournisseurSignatureFactice:
    """Implémentation en mémoire de `FournisseurSignature` (INT-06).

    Le contenu du document est conservé en mémoire **dans ce double uniquement** : c'est ce qui
    permet à `telecharger_signe` de restituer un flux réaliste en test. Aucune implémentation
    réelle ne doit copier ce raccourci (INT-04).
    """

    nom = NOM_FOURNISSEUR

    def __init__(self) -> None:
        self._dossiers: dict[str, _Dossier] = {}

    # ------------------------------------------------------------------ contrat

    async def envoyer(self, demande: DemandeSignature) -> DossierSignature:
        contenu = demande.contenu.read()
        instant = datetime.now(UTC)
        dossier = _Dossier(
            dossier_id=uuid.uuid4().hex,
            document_id=demande.document_id,
            nom_document=demande.nom_document,
            signataires=tuple(sorted(demande.signataires, key=lambda s: s.ordre)),
            statut=StatutSignature.ENVOYE,
            contenu=contenu,
            horodatage=instant,
            expire_le=instant + DUREE_VALIDITE,
            metadonnees=dict(demande.metadonnees),
            url_retour=demande.url_retour,
            reference=demande.reference,
        )
        if not dossier.signataires:
            raise IntegrationError(
                NOM_FOURNISSEUR,
                "invalid_request",
                "Un dossier de signature exige au moins un signataire.",
                400,
            )
        self._dossiers[dossier.dossier_id] = dossier
        return self._exposer(dossier)

    async def retrouver(self, reference: str) -> DossierSignature | None:
        dossier = next((d for d in self._dossiers.values() if d.reference == reference), None)
        return None if dossier is None else self._exposer(dossier)

    async def statut(self, dossier_id: str) -> DossierSignature:
        return self._exposer(self._recuperer(dossier_id))

    async def annuler(self, dossier_id: str, *, motif: str | None = None) -> DossierSignature:
        dossier = self._recuperer(dossier_id)
        if dossier.statut.est_terminal:
            raise self._plus_en_cours(dossier)
        dossier.statut = StatutSignature.ANNULE
        dossier.horodatage = datetime.now(UTC)
        if motif:
            dossier.metadonnees["motif_annulation"] = motif
        return self._exposer(dossier)

    async def relancer(self, dossier_id: str) -> DossierSignature:
        dossier = self._recuperer(dossier_id)
        if dossier.statut is not StatutSignature.ENVOYE:
            raise self._plus_en_cours(dossier)
        dossier.relances += 1
        dossier.expire_le = datetime.now(UTC) + DUREE_VALIDITE
        return self._exposer(dossier)

    async def telecharger_signe(self, dossier_id: str, destination: BinaryIO) -> int:
        dossier = self._recuperer(dossier_id)
        if dossier.statut is not StatutSignature.SIGNE:
            raise IntegrationError(
                NOM_FOURNISSEUR,
                "conflict",
                f"Le dossier {dossier_id} n'est pas signé (statut : {dossier.statut}).",
                409,
            )
        destination.write(dossier.contenu)
        return len(dossier.contenu)

    # ------------------------------------------------------------------ pilotage des tests

    def avancer(self, dossier_id: str, statut: StatutSignature) -> DossierSignature:
        """Simule l'action des signataires — **réservé aux tests**, hors du `Protocol`.

        Sans ce point d'entrée, un test ne pourrait jamais atteindre l'état « signé » : c'est
        l'équivalent du webhook qu'enverra le vrai prestataire.
        """
        dossier = self._recuperer(dossier_id)
        self._verifier_transition(dossier.statut, statut)
        dossier.statut = statut
        dossier.horodatage = datetime.now(UTC)
        return self._exposer(dossier)

    def reinitialiser(self) -> None:
        """Vide l'état en mémoire entre deux tests (`ARCHITECTURE.md` §11)."""
        self._dossiers.clear()

    # ------------------------------------------------------------------ interne

    def _recuperer(self, dossier_id: str) -> _Dossier:
        dossier = self._dossiers.get(dossier_id)
        if dossier is None:
            raise IntegrationError(
                NOM_FOURNISSEUR, "not_found", f"Dossier de signature inconnu : {dossier_id}.", 404
            )
        return dossier

    @staticmethod
    def _plus_en_cours(dossier: _Dossier) -> IntegrationError:
        """`statut_incompatible` (412), le code du contrat (`INTEGRATIONS.md` §4) : le dossier
        n'est plus en cours."""
        return IntegrationError(
            NOM_FOURNISSEUR,
            "statut_incompatible",
            f"Le dossier {dossier.dossier_id} n'est plus en cours (statut : {dossier.statut}).",
            412,
        )

    @staticmethod
    def _verifier_transition(depuis: StatutSignature, vers: StatutSignature) -> None:
        if vers not in _TRANSITIONS.get(depuis, frozenset()):
            raise IntegrationError(
                NOM_FOURNISSEUR,
                "invalid_status_transition",
                f"Transition de signature invalide : {depuis} → {vers}.",
                409,
            )

    def _exposer(self, dossier: _Dossier) -> DossierSignature:
        return DossierSignature(
            fournisseur=NOM_FOURNISSEUR,
            dossier_id=dossier.dossier_id,
            statut=dossier.statut,
            document_id=dossier.document_id,
            url_signature=f"https://signature.factice.local/{dossier.dossier_id}",
            horodatage=dossier.horodatage,
            details={
                "nom_document": dossier.nom_document,
                "relances": dossier.relances,
                **dossier.metadonnees,
            },
            signataires=self._suivi(dossier),
            expire_le=dossier.expire_le,
        )

    @staticmethod
    def _suivi(dossier: _Dossier) -> tuple[SuiviSignataire, ...]:
        """Suivi par signataire déduit du statut du dossier, signature dans l'ordre.

        Envoyé : le premier est sollicité, les suivants attendent ; signé : tous ont signé ;
        refusé : le premier refuse ; expiré ou annulé : personne n'a signé.
        """
        statut = dossier.statut
        suivi = []
        for rang, signataire in enumerate(dossier.signataires):
            if statut is StatutSignature.SIGNE:
                etat = StatutSignataire.SIGNE
            elif rang == 0 and statut is StatutSignature.ENVOYE:
                etat = StatutSignataire.ENVOYE
            elif rang == 0 and statut is StatutSignature.REFUSE:
                etat = StatutSignataire.REFUSE
            else:
                etat = StatutSignataire.EN_ATTENTE
            suivi.append(
                SuiviSignataire(
                    ordre=signataire.ordre,
                    role=signataire.role if signataire.role in ROLES_SIGNATAIRE else None,
                    statut=etat,
                    horodatage=(
                        None if etat is StatutSignataire.EN_ATTENTE else dossier.horodatage
                    ),
                )
            )
        return tuple(suivi)
