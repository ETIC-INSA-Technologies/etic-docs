"""Abstraction « fournisseur de signature » — INT-06 (`ARCHITECTURE.md` §6).

Ce que ces tests prouvent : l'interface neutre du Lot 1 se laisse **implémenter entièrement**
sans être tordue. C'est la garantie qu'elle n'a pas été taillée pour un prestataire
particulier (risque §14.6) et que brancher LiveConsent au Lot 2 ne demandera pas de refonte.

Aucun appel réseau n'intervient : le double est en mémoire, et le `respx` autouse du
`conftest` le confirme.
"""

from __future__ import annotations

import io

import pytest

from app.core.constants import STATUTS_DOCUMENT
from app.integrations.base import IntegrationError
from app.integrations.signature.base import (
    DemandeSignature,
    DossierSignature,
    FournisseurSignature,
    SignataireSignature,
    StatutSignature,
)
from app.integrations.signature.factice import FournisseurSignatureFactice
from tests.aides import RACINE_APP, modules_applicatifs

SIGNATAIRE = SignataireSignature(
    nom_complet="Clara Dupont", email="clara@exemple.test", role="signataire"
)


@pytest.fixture
def fournisseur(fournisseur_signature: FournisseurSignatureFactice):
    """Alias local du fournisseur factice fourni par le `conftest`."""
    return fournisseur_signature


def _demande(*, contenu: bytes = b"%PDF-1.7 convention", signataires=(SIGNATAIRE,)):
    return DemandeSignature(
        document_id="doc-1",
        nom_document="Convention d'étude 0421",
        contenu=io.BytesIO(contenu),
        signataires=signataires,
        metadonnees={"etude": "0421"},
    )


# --- L'abstraction tient -------------------------------------------------------------------


def test_int06_le_factice_satisfait_le_protocole(fournisseur) -> None:
    """INT-06 : l'implémentation factice satisfait `FournisseurSignature` intégralement."""
    assert isinstance(fournisseur, FournisseurSignature)
    assert fournisseur.nom == "factice"


def test_int06_le_protocole_n_expose_que_le_necessaire() -> None:
    """INT-06 : quatre opérations — toute méthode de plus serait une supposition (§14.6)."""
    operations = {
        nom
        for nom in dir(FournisseurSignature)
        if not nom.startswith("_") and callable(getattr(FournisseurSignature, nom, None))
    }

    assert operations == {"envoyer", "statut", "annuler", "telecharger_signe"}


def test_int06_statuts_alignes_sur_la_machine_a_etats_du_document() -> None:
    """INT-06/DATA-03 : les trois premiers statuts sont ceux de `documents.statut`."""
    valeurs = {statut.value for statut in StatutSignature}

    assert set(STATUTS_DOCUMENT) <= valeurs
    assert {"refuse", "expire", "annule"} <= valeurs
    assert not StatutSignature.BROUILLON.est_terminal
    assert not StatutSignature.ENVOYE.est_terminal
    assert all(
        statut.est_terminal
        for statut in (
            StatutSignature.SIGNE,
            StatutSignature.REFUSE,
            StatutSignature.EXPIRE,
            StatutSignature.ANNULE,
        )
    )


# --- Cycle de vie complet ---------------------------------------------------------------------


async def test_int06_cycle_de_vie_complet(fournisseur) -> None:
    """INT-06 : envoyer → suivre → signer → récupérer le document, sans toucher au domaine."""
    dossier = await fournisseur.envoyer(_demande())

    assert isinstance(dossier, DossierSignature)
    assert dossier.fournisseur == "factice"
    assert dossier.statut is StatutSignature.ENVOYE
    assert dossier.document_id == "doc-1"
    assert dossier.url_signature
    assert dossier.details["nom_document"] == "Convention d'étude 0421"
    assert dossier.details["etude"] == "0421"

    suivi = await fournisseur.statut(dossier.dossier_id)
    assert suivi.statut is StatutSignature.ENVOYE

    signe = fournisseur.avancer(dossier.dossier_id, StatutSignature.SIGNE)
    assert signe.statut is StatutSignature.SIGNE
    assert signe.statut.est_terminal

    destination = io.BytesIO()
    octets = await fournisseur.telecharger_signe(dossier.dossier_id, destination)

    assert octets == len(b"%PDF-1.7 convention")
    assert destination.getvalue() == b"%PDF-1.7 convention"


async def test_int06_annulation_d_un_dossier_ouvert(fournisseur) -> None:
    """INT-06 : un dossier envoyé peut être annulé, motif conservé."""
    dossier = await fournisseur.envoyer(_demande())

    annule = await fournisseur.annuler(dossier.dossier_id, motif="devis revu")

    assert annule.statut is StatutSignature.ANNULE
    assert annule.details["motif_annulation"] == "devis revu"


# --- Erreurs : contrat `IntegrationError` (NFR-06) ----------------------------------------------


async def test_int06_dossier_inconnu(fournisseur) -> None:
    """INT-06/NFR-06 : toute défaillance sort en `IntegrationError` portant le fournisseur."""
    with pytest.raises(IntegrationError) as capture:
        await fournisseur.statut("dossier-inexistant")

    assert capture.value.service == "factice"
    assert capture.value.code == "not_found"
    assert capture.value.status == 404


async def test_int06_dossier_sans_signataire_refuse(fournisseur) -> None:
    """INT-06 : un dossier sans signataire n'a pas de sens — et rien n'est enregistré."""
    with pytest.raises(IntegrationError) as capture:
        await fournisseur.envoyer(_demande(signataires=()))

    assert capture.value.code == "invalid_request"
    assert fournisseur._dossiers == {}


async def test_int06_telechargement_avant_signature_refuse(fournisseur) -> None:
    """INT-06 : on ne télécharge pas un document « signé » qui ne l'est pas."""
    dossier = await fournisseur.envoyer(_demande())

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.telecharger_signe(dossier.dossier_id, io.BytesIO())

    assert capture.value.code == "conflict"
    assert capture.value.status == 409


async def test_int06_pas_de_retour_arriere_cote_fournisseur(fournisseur) -> None:
    """INT-06/DATA-03 : le double ne contredit pas la machine à états du document."""
    dossier = await fournisseur.envoyer(_demande())
    fournisseur.avancer(dossier.dossier_id, StatutSignature.SIGNE)

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.annuler(dossier.dossier_id)

    assert capture.value.code == "invalid_status_transition"


async def test_int06_reinitialisation_entre_deux_tests(fournisseur) -> None:
    """INT-06 : l'état en mémoire est purgeable — sinon l'ordre des tests deviendrait un facteur."""
    dossier = await fournisseur.envoyer(_demande())

    fournisseur.reinitialiser()

    with pytest.raises(IntegrationError):
        await fournisseur.statut(dossier.dossier_id)


async def test_int06_isolation_confirmee_par_la_fixture(fournisseur) -> None:
    """INT-06 : le singleton arrive vide dans chaque test (`conftest._purger_etats_globaux`)."""
    assert fournisseur._dossiers == {}


#: Seuls fichiers autorisés à nommer un prestataire : la **documentation** de l'abstraction,
#: qui doit bien dire de quoi elle abstrait. Une implémentation, elle, n'est pas attendue au
#: Lot 1 — d'où une liste nominative plutôt qu'un dossier entier : l'exclusion précédente
#: (« un segment `signature` dans les deux derniers ») aurait laissé passer un futur
#: `integrations/signature/liveconsent.py`, c'est-à-dire exactement ce que ce test interdit.
FICHIERS_AUTORISES_A_CITER_LE_PRESTATAIRE: frozenset[str] = frozenset(
    {
        "integrations/signature/__init__.py",
        "integrations/signature/base.py",
    }
)


def test_int06_aucun_code_prestataire_dans_le_lot_1() -> None:
    """INT-06 : « aucun code LiveConsent dans le Lot 1 » — vérifiable par recherche."""
    fautifs = [
        chemin
        for chemin in (str(module.relative_to(RACINE_APP)) for module in modules_applicatifs())
        if chemin not in FICHIERS_AUTORISES_A_CITER_LE_PRESTATAIRE
        and "liveconsent" in (RACINE_APP / chemin).read_text(encoding="utf-8").lower()
    ]

    assert fautifs == [], f"code spécifique à un prestataire hors abstraction : {fautifs}"
