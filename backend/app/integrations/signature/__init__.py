"""Signature électronique (INT-06, Lot 3) : interface neutre, double factice, LiveConsent.

Le domaine ne connaît que `FournisseurSignature` (`base.py`) ; le prestataire, LiveConsent
(`liveconsent.py`, `INTEGRATIONS.md` §4), n'est nommé qu'ici, dans son module et dans la
configuration. C'est ce qui permet de changer de prestataire sans toucher au domaine.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.integrations.signature.base import FournisseurSignature
from app.integrations.signature.factice import FournisseurSignatureFactice

#: Double partagé par tout le processus de développement : un dossier envoyé par une requête
#: doit pouvoir être suivi, annulé ou relancé par la suivante. La suite de tests le purge entre
#: deux tests (`conftest._purger_etats_globaux`).
FACTICE_PARTAGE = FournisseurSignatureFactice()


class SignatureDesactiveeError(RuntimeError):
    """Aucun fournisseur configuré (`SIGNATURE_FOURNISSEUR=aucun`) : l'envoi n'est pas proposé."""


def fournisseur_signature() -> FournisseurSignature:
    """Le fournisseur de signature câblé, selon `Settings.fournisseur_signature`.

    Point d'entrée **unique**, comme `analyse_phasage.fournisseur_ia` : c'est lui qu'un test
    remplace, et lui qui garantit qu'aucun appel réseau ne part d'un test (le défaut en dev est
    le double). Le double est refusé hors dev par la garde de démarrage ; il l'est encore ici, au
    cas où une configuration aurait échappé à la garde : mieux vaut un échec qu'un document dit
    « envoyé » que personne n'a reçu. `aucun` lève `SignatureDesactiveeError`.
    """
    settings = get_settings()
    choix = settings.fournisseur_signature
    if choix == "liveconsent":
        from app.integrations.signature.liveconsent import FournisseurSignatureLiveConsent

        return FournisseurSignatureLiveConsent()
    if choix == "aucun":
        raise SignatureDesactiveeError(
            "Envoi en signature désactivé : SIGNATURE_FOURNISSEUR n'est pas configuré."
        )
    if not settings.est_dev:
        raise RuntimeError(
            f"SIGNATURE_FOURNISSEUR=factice est interdit avec APP_ENV={settings.APP_ENV} : "
            "le fournisseur factice n'envoie rien."
        )
    return FACTICE_PARTAGE
