"""Abstraction « fournisseur de signature » — INT-06 (`ARCHITECTURE.md` §6).

Ce que ces tests prouvent : l'interface neutre du socle se laisse **implémenter entièrement**
sans être tordue. C'est la garantie qu'elle n'a pas été taillée pour un prestataire
particulier (risque §14.6) et que brancher LiveConsent au Lot 3 ne demandera pas de refonte.

Aucun appel réseau n'intervient : le double est en mémoire, et le `respx` autouse du
`conftest` le confirme.
"""

from __future__ import annotations

import io
from dataclasses import replace

import pytest

from app.core.config import get_settings
from app.core.constants import STATUTS_DOCUMENT
from app.integrations.base import IntegrationError
from app.integrations.signature import SignatureDesactiveeError, fournisseur_signature
from app.integrations.signature.base import (
    DemandeSignature,
    DossierSignature,
    EmplacementSignature,
    FournisseurSignature,
    SignataireSignature,
    StatutSignataire,
    StatutSignature,
)
from app.integrations.signature.factice import FournisseurSignatureFactice
from app.integrations.signature.liveconsent import FournisseurSignatureLiveConsent
from tests.aides import RACINE_APP, modules_applicatifs, source

SIGNATAIRE = SignataireSignature(
    nom_complet="Clara Dupont", email="clara@exemple.test", role="signataire"
)


def test_int06_la_fabrique_sert_le_double_partage_en_dev(fournisseur) -> None:
    """INT-06 : en dev, `fournisseur_signature()` rend le double partagé — sans réseau."""
    assert fournisseur_signature() is fournisseur


def test_int06_la_fabrique_refuse_le_double_hors_dev(monkeypatch: pytest.MonkeyPatch) -> None:
    """INT-06 : hors dev, un document dit « envoyé » que personne n'a reçu serait pire qu'un
    échec — la fabrique refuse le double, même si la garde de démarrage a été contournée."""
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("SIGNATURE_FOURNISSEUR", "factice")
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match="SIGNATURE_FOURNISSEUR=factice"):
        fournisseur_signature()


def test_int06_hors_dev_sans_configuration_l_envoi_est_desactive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INT-06 : hors dev, `SIGNATURE_FOURNISSEUR` absent vaut `aucun` — l'application démarre
    sans proposer l'envoi, et la fabrique le dit plutôt que de servir le double."""
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.delenv("SIGNATURE_FOURNISSEUR", raising=False)
    get_settings.cache_clear()

    assert get_settings().signature_disponible is False
    with pytest.raises(SignatureDesactiveeError):
        fournisseur_signature()


def test_int06_la_fabrique_sert_liveconsent_quand_il_est_configure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """INT-06 : `SIGNATURE_FOURNISSEUR=liveconsent` câble le prestataire réel."""
    monkeypatch.setenv("SIGNATURE_FOURNISSEUR", "LiveConsent")
    get_settings.cache_clear()

    fournisseur = fournisseur_signature()

    assert isinstance(fournisseur, FournisseurSignatureLiveConsent)
    assert isinstance(fournisseur, FournisseurSignature)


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
    """INT-06 : six opérations — ce qu'un prestataire a de plus reste sur sa classe (§14.6)."""
    operations = {
        nom
        for nom in dir(FournisseurSignature)
        if not nom.startswith("_") and callable(getattr(FournisseurSignature, nom, None))
    }

    assert operations == {
        "envoyer",
        "retrouver",
        "statut",
        "annuler",
        "relancer",
        "telecharger_signe",
    }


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


async def test_int06_retrouver_par_la_reference(fournisseur) -> None:
    """INT-06 : un envoi au sort incertain se retrouve par sa référence ; une référence inconnue
    rend `None`."""
    cree = await fournisseur.envoyer(replace(_demande(), reference="7"))

    trouve = await fournisseur.retrouver("7")

    assert trouve is not None
    assert trouve.dossier_id == cree.dossier_id
    assert await fournisseur.retrouver("8") is None


async def test_int06_la_relance_repousse_l_echeance(fournisseur) -> None:
    """INT-06 : l'échéance est un champ neutre (`expire_le`), repoussée par une relance."""
    dossier = await fournisseur.envoyer(_demande())
    assert dossier.expire_le is not None

    relance = await fournisseur.relancer(dossier.dossier_id)

    assert relance.expire_le is not None
    assert relance.expire_le >= dossier.expire_le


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
    """INT-06/DATA-03 : le double ne contredit pas la machine à états du document — un dossier
    signé ne s'annule plus (`statut_incompatible`, le code du contrat)."""
    dossier = await fournisseur.envoyer(_demande())
    fournisseur.avancer(dossier.dossier_id, StatutSignature.SIGNE)

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.annuler(dossier.dossier_id)

    assert capture.value.code == "statut_incompatible"
    assert capture.value.status == 412
    with pytest.raises(IntegrationError) as capture:
        fournisseur.avancer(dossier.dossier_id, StatutSignature.BROUILLON)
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


async def test_int06_relance_d_un_dossier_ouvert(fournisseur) -> None:
    """INT-06 : un dossier envoyé se relance ; un dossier terminé, non (`statut_incompatible`)."""
    dossier = await fournisseur.envoyer(_demande())

    relance = await fournisseur.relancer(dossier.dossier_id)
    assert relance.statut is StatutSignature.ENVOYE
    assert relance.details["relances"] == 1

    fournisseur.avancer(dossier.dossier_id, StatutSignature.SIGNE)
    with pytest.raises(IntegrationError) as capture:
        await fournisseur.relancer(dossier.dossier_id)
    assert capture.value.code == "statut_incompatible"


async def test_int06_suivi_par_signataire_dans_l_ordre(fournisseur) -> None:
    """INT-06 : signature dans l'ordre — le premier est sollicité, le second attend ; le suivi
    ne porte ni e-mail ni téléphone (MET-18)."""
    president = SignataireSignature(
        nom_complet="Alice Martin",
        email="presidence@exemple.test",
        role="president",
        ordre=1,
        emplacements=(EmplacementSignature(page=3, x=100, y=150),),
    )
    signataire = SignataireSignature(
        nom_complet="Clara Dupont", email="clara@exemple.test", role="signataire", ordre=2
    )
    dossier = await fournisseur.envoyer(_demande(signataires=(signataire, president)))

    assert [(s.ordre, s.role, s.statut) for s in dossier.signataires] == [
        (1, "president", StatutSignataire.ENVOYE),
        (2, "signataire", StatutSignataire.EN_ATTENTE),
    ]
    assert not hasattr(dossier.signataires[0], "email")

    signe = fournisseur.avancer(dossier.dossier_id, StatutSignature.SIGNE)
    assert {s.statut for s in signe.signataires} == {StatutSignataire.SIGNE}


#: Seuls fichiers autorisés à nommer un prestataire : la documentation de l'abstraction, la
#: fabrique qui le choisit, la configuration qui porte ses identifiants, et son module. Une
#: liste nominative plutôt qu'un dossier entier : un second module de prestataire, ou un
#: service qui l'appellerait directement, doit faire échouer ce test.
FICHIERS_AUTORISES_A_CITER_LE_PRESTATAIRE: frozenset[str] = frozenset(
    {
        "core/config.py",
        "integrations/signature/__init__.py",
        "integrations/signature/base.py",
        "integrations/signature/liveconsent.py",
    }
)


def test_int06_code_prestataire_confine_a_son_module() -> None:
    """INT-06 : le prestataire n'est nommé qu'à la frontière — vérifiable par recherche."""
    fautifs = [
        chemin
        for chemin in (str(module.relative_to(RACINE_APP)) for module in modules_applicatifs())
        if chemin not in FICHIERS_AUTORISES_A_CITER_LE_PRESTATAIRE
        and "liveconsent" in source(RACINE_APP / chemin).lower()
    ]

    assert fautifs == [], f"code spécifique à un prestataire hors abstraction : {fautifs}"
