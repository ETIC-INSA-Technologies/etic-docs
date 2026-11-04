"""Abstraction « fournisseur d'IA » et son double — INT-08 (`ARCHITECTURE.md` §6).

Ce que ces tests prouvent :

- l'interface neutre se laisse **implémenter entièrement** sans être tordue — la garantie
  qu'elle n'a pas été taillée pour Anthropic, et qu'ajouter OpenAI au Lot 3 (§6.6) n'est
  qu'une classe de plus ;
- la suite de tests **s'exécute sur l'implémentation factice, sans appel réseau** (INT-08) ;
- la demande porte le PDF, le contexte complémentaire et le résultat précédent, **et rien
  d'autre** (NFR-05, INT-09).
"""

from __future__ import annotations

import ast

import pytest
from pydantic import model_validator

from app.integrations.base import IntegrationError
from app.integrations.ia.base import (
    TAILLE_MAX_CONTEXTE,
    Consignes,
    DemandeAnalyse,
    DocumentAAnalyser,
    FournisseurIA,
    ReponseRejeteeError,
    ResultatAnalyse,
)
from app.integrations.ia.factice import MODELE_FACTICE, FournisseurIAFactice
from app.integrations.ia.prompt import CONSIGNES_PHASAGE
from app.schemas.extraction_phasage import ExtractionPhasage
from tests.aides import RACINE_APP, arbre_ast
from tests.phasage_exemples import PDF_PHASAGE, extraction_complete, extraction_lacunaire


@pytest.fixture
def fournisseur() -> FournisseurIAFactice:
    return FournisseurIAFactice()


def _document(contenu: bytes = PDF_PHASAGE) -> DocumentAAnalyser:
    return DocumentAAnalyser(nom="Phasage technique 0421.pdf", contenu=contenu)


def _demande(**options) -> DemandeAnalyse[ExtractionPhasage]:
    return DemandeAnalyse(
        document=_document(),
        schema=ExtractionPhasage,
        **{"consignes": CONSIGNES_PHASAGE, **options},
    )


# --- L'abstraction tient --------------------------------------------------------------------


def test_int08_le_factice_satisfait_le_protocole(fournisseur: FournisseurIAFactice) -> None:
    """INT-08 : l'implémentation factice satisfait `FournisseurIA` intégralement."""
    assert isinstance(fournisseur, FournisseurIA)
    assert fournisseur.nom == "factice"


def test_int08_le_protocole_n_expose_qu_une_operation() -> None:
    """INT-08 : analyser un document, rien de plus — toute méthode de plus supposerait un
    fournisseur particulier."""
    operations = {
        noeud.name
        for noeud in ast.walk(arbre_ast(RACINE_APP / "integrations" / "ia" / "base.py"))
        if isinstance(noeud, ast.AsyncFunctionDef) and not noeud.name.startswith("_")
    }
    assert operations == {"analyser"}


def test_int08_l_implementation_claude_satisfait_le_meme_protocole() -> None:
    """INT-08 : « l'analyse ne dépend que de l'abstraction » — les deux sont substituables."""
    from app.integrations.ia.claude import FournisseurIAClaude

    fournisseur = FournisseurIAClaude(
        cle_api="sk-test-0000000000000000", modele="claude-opus-5", effort="low"
    )
    assert isinstance(fournisseur, FournisseurIA)
    assert fournisseur.nom == "claude"


def test_int08_le_factice_ne_contient_aucun_appel_reseau() -> None:
    """`ARCHITECTURE.md` §11 : aucun test ne sort sur le réseau — le double n'importe rien."""
    imports = {
        alias.name.split(".")[0]
        for noeud in ast.walk(arbre_ast(RACINE_APP / "integrations" / "ia" / "factice.py"))
        if isinstance(noeud, ast.Import)
        for alias in noeud.names
    } | {
        (noeud.module or "").split(".")[0]
        for noeud in ast.walk(arbre_ast(RACINE_APP / "integrations" / "ia" / "factice.py"))
        if isinstance(noeud, ast.ImportFrom)
    }
    assert not imports & {"httpx", "httpx2", "anthropic", "socket", "urllib", "requests"}


# --- Une analyse ----------------------------------------------------------------------------


async def test_int08_le_resultat_porte_la_fiche_et_ses_manques(
    fournisseur: FournisseurIAFactice,
) -> None:
    """INT-08 : la sortie est « un résultat conforme au schéma **et** la liste des manques »."""
    fournisseur.programmer(ExtractionPhasage.model_validate(extraction_lacunaire()))

    analyse = await fournisseur.analyser(_demande())

    assert isinstance(analyse, ResultatAnalyse)
    assert isinstance(analyse.resultat, ExtractionPhasage)
    assert [manque.champ for manque in analyse.manques] == [
        "phases[0].semaine_debut",
        "phases[1].semaine_debut",
    ]


async def test_int08_un_phasage_complet_est_complet(fournisseur: FournisseurIAFactice) -> None:
    """PHA-02 : sans manque, l'analyse est exploitable telle quelle (`prete`, PHA-03)."""
    fournisseur.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    analyse = await fournisseur.analyser(_demande())

    assert analyse.manques == ()


async def test_pha07_le_resultat_porte_le_modele_et_la_consommation(
    fournisseur: FournisseurIAFactice,
) -> None:
    """PHA-07 : de quoi journaliser modèle et consommation, sans réseau."""
    fournisseur.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    analyse = await fournisseur.analyser(_demande())

    assert analyse.modele == MODELE_FACTICE
    assert analyse.consommation_entree > 0
    assert analyse.consommation_sortie > 0


async def test_le_factice_est_deterministe(fournisseur: FournisseurIAFactice) -> None:
    """Deux fois la même demande, deux fois le même résultat : ni horloge, ni aléa."""
    fiche = ExtractionPhasage.model_validate(extraction_complete())
    fournisseur.programmer(fiche, fiche)

    premiere = await fournisseur.analyser(_demande())
    seconde = await fournisseur.analyser(_demande())

    assert premiere == seconde


# --- Ce qui part chez le fournisseur (NFR-05) -----------------------------------------------


async def test_nfr05_la_demande_ne_porte_que_le_document_le_contexte_et_le_precedent(
    fournisseur: FournisseurIAFactice,
) -> None:
    """NFR-05, INT-09 : la structure d'entrée n'a **pas de place** pour une donnée du CRM."""
    champs = set(DemandeAnalyse.__dataclass_fields__)
    assert champs == {
        "document",
        "schema",
        "contexte",
        "resultat_precedent",
        "consignes",
        # La nature du document (PHA-08) et la fiche de l'étude (PHA-09), dont le schéma
        # interdit intervenants et identifiants (`FicheEtude`, `extra="forbid"`).
        "nature",
        "fiche_etude",
    }
    assert set(DocumentAAnalyser.__dataclass_fields__) == {"nom", "contenu", "mime_type"}
    # Les consignes ne sont que le prompt système réglé dans l'admin, sans rien de l'étude.
    assert set(Consignes.__dataclass_fields__) == {"systeme"}

    fournisseur.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    await fournisseur.analyser(_demande(contexte="Jeanne Martin fait 5 JEH."))

    (recue,) = fournisseur.appels
    assert recue.document.contenu == PDF_PHASAGE
    assert recue.contexte == "Jeanne Martin fait 5 JEH."
    assert recue.resultat_precedent is None


async def test_pha07_une_reponse_hors_schema_porte_sa_consommation(
    fournisseur: FournisseurIAFactice,
) -> None:
    """Comme chez Claude : un résultat rejeté a été servi, l'erreur dit ce qu'il a coûté."""

    class Stricte(ExtractionPhasage):
        @model_validator(mode="after")
        def _refuser(self) -> Stricte:
            raise ValueError("fiche refusée par le schéma demandé")

    fournisseur.programmer(ExtractionPhasage.model_validate(extraction_complete()))

    with pytest.raises(ReponseRejeteeError) as capture:
        await fournisseur.analyser(
            DemandeAnalyse(document=_document(), schema=Stricte, consignes=CONSIGNES_PHASAGE)
        )

    assert capture.value.code == "reponse_invalide"
    assert capture.value.modele == MODELE_FACTICE
    assert capture.value.consommation_entree > 0


def test_nfr08_le_document_reste_hors_des_traces(fournisseur: FournisseurIAFactice) -> None:
    """NFR-08 : le contenu du PDF n'apparaît pas dans un `repr`, donc pas dans une trace."""
    assert PDF_PHASAGE.decode("latin-1") not in repr(_document())


# --- Demandes refusées avant tout appel -----------------------------------------------------


def test_pha01_un_fichier_qui_n_est_pas_un_pdf_est_refuse() -> None:
    """PHA-01 : seul un PDF s'analyse — refusé ici, sans payer d'aller-retour."""
    with pytest.raises(ValueError, match="PDF"):
        DocumentAAnalyser(nom="phasage.docx", contenu=b"PK\x03\x04")


def test_pha05_un_contexte_de_4001_caracteres_est_refuse() -> None:
    """PHA-05 : le contexte complémentaire est borné à 4000 caractères, et jamais vide."""
    _demande(contexte="a" * TAILLE_MAX_CONTEXTE)
    with pytest.raises(ValueError, match="contexte"):
        _demande(contexte="a" * (TAILLE_MAX_CONTEXTE + 1))
    with pytest.raises(ValueError, match="contexte"):
        _demande(contexte="  ")


def test_un_resultat_precedent_d_un_autre_schema_est_refuse() -> None:
    """Un brouillon d'un autre schéma repartirait chez le fournisseur sans être relisible."""

    class AutreSchema(ExtractionPhasage):
        pass

    with pytest.raises(ValueError, match="schéma"):
        DemandeAnalyse(
            document=_document(),
            schema=AutreSchema,
            resultat_precedent=ExtractionPhasage.model_validate(extraction_complete()),
            consignes=CONSIGNES_PHASAGE,
        )


# --- Défaillances -----------------------------------------------------------------------------


async def test_pha03_une_indisponibilite_sort_en_erreur_d_integration(
    fournisseur: FournisseurIAFactice,
) -> None:
    """NFR-06, PHA-03 : le fournisseur indisponible mène à `echouee`, relançable."""
    fournisseur.programmer_panne()

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.service == "factice"
    assert capture.value.code == "indisponible"


async def test_pha02_un_resultat_hors_schema_est_rejete_par_le_double(
    fournisseur: FournisseurIAFactice,
) -> None:
    """PHA-02 : le double rejette comme le fournisseur réel — même code d'erreur.

    La fiche est construite valide puis **abîmée après coup** : c'est le seul moyen de
    simuler une réponse aberrante sans contourner le schéma, et cela prouve que le double
    revalide bien ce qu'on lui a programmé au lieu de le rendre tel quel.
    """
    fiche = ExtractionPhasage.model_validate(extraction_complete())
    fiche.phases[0].nb_jeh = -1
    fournisseur.programmer(fiche)

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "reponse_invalide"


async def test_une_file_vide_est_une_erreur_de_test(fournisseur: FournisseurIAFactice) -> None:
    """Le double n'invente jamais d'extraction : il dit que le test ne l'a pas programmée."""
    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "reponse_non_programmee"


async def test_la_reinitialisation_vide_file_et_historique(
    fournisseur: FournisseurIAFactice,
) -> None:
    """`ARCHITECTURE.md` §11 : aucun état ne traverse deux tests."""
    fournisseur.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    await fournisseur.analyser(_demande())

    fournisseur.reinitialiser()

    assert fournisseur.appels == ()
    with pytest.raises(IntegrationError):
        await fournisseur.analyser(_demande())
