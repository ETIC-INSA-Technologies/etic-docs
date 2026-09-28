"""Fournisseur d'IA Claude — INT-08, INT-09, PHA-02, PHA-07, NFR-05, NFR-07.

**Aucun octet ne sort.** Le SDK Anthropic n'utilise pas le `httpx` qu'intercepte le `respx`
du `conftest` : la simulation se place donc au niveau le plus bas possible, le transport du
client du SDK (`FournisseurIAClaude._client`, remplacé par la fixture `claude_simule`), pour
que **tout le code du module** soit réellement exercé — schéma dérivé du modèle Pydantic,
corps de la requête, retries, traduction des erreurs, validation de la réponse.

C'est cette même simulation qui fait de la revue d'INT-09 (« revue du contenu des requêtes au
fournisseur ») un test exécutable : le corps réellement émis est relu ici.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2
import pytest

from app.integrations.base import IntegrationError
from app.integrations.ia.base import DemandeAnalyse, DocumentAAnalyser
from app.integrations.ia.claude import (
    MAX_JETONS_REPONSE,
    TAILLE_MAX_PDF_OCTETS,
    TIMEOUT_ANALYSE_SECONDES,
    FournisseurIAClaude,
)
from app.integrations.ia.prompt import CONSIGNE_ANALYSE, PROMPT_SYSTEME
from app.schemas.extraction_phasage import ExtractionPhasage
from tests.phasage_exemples import PDF_PHASAGE, extraction_complete

CLE_API = "sk-ant-test-0123456789abcdef"
MODELE = "claude-opus-5"


class _Fournisseur:
    """Le transport simulé : ce qu'il a reçu, et ce qu'il répond."""

    def __init__(self) -> None:
        self.requetes: list[dict[str, Any]] = []
        self.reponses: list[Callable[[], httpx2.Response]] = []

    def repondre(self, charge: dict[str, Any], status: int = 200) -> None:
        self.reponses.append(lambda: httpx2.Response(status, json=charge))

    def repondre_extraction(self, fiche: dict[str, Any], **entete: Any) -> None:
        self.repondre(_message(json.dumps(fiche, ensure_ascii=False), **entete))

    def echouer(self, status: int, code: str = "server_error") -> None:
        self.reponses.append(
            lambda: httpx2.Response(status, json={"type": "error", "error": {"type": code}})
        )

    def expirer(self) -> None:
        def _lever() -> httpx2.Response:
            raise httpx2.ReadTimeout("délai dépassé")

        self.reponses.append(_lever)

    def _traiter(self, requete: httpx2.Request) -> httpx2.Response:
        self.requetes.append(json.loads(requete.content))
        if not self.reponses:
            raise AssertionError("requête non prévue par le test")
        return self.reponses.pop(0)()

    @property
    def corps(self) -> dict[str, Any]:
        assert len(self.requetes) == 1, f"{len(self.requetes)} requête(s) émise(s)"
        return self.requetes[0]


def _message(texte: str, *, stop_reason: str = "end_turn", modele: str = MODELE) -> dict[str, Any]:
    """Réponse de l'API Messages, dans la forme que le SDK sait relire."""
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": modele,
        "content": [{"type": "text", "text": texte}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 12_345, "output_tokens": 678, "cache_read_input_tokens": 0},
    }


@pytest.fixture
def claude_simule(monkeypatch: pytest.MonkeyPatch) -> _Fournisseur:
    """Remplace le client du SDK par un client à transport simulé (`ARCHITECTURE.md` §11)."""
    faux = _Fournisseur()

    def _client(self: FournisseurIAClaude) -> anthropic.AsyncAnthropic:
        return anthropic.AsyncAnthropic(
            api_key=CLE_API,
            max_retries=self._max_retries,
            timeout=self._timeout,
            http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(faux._traiter)),
        )

    monkeypatch.setattr(FournisseurIAClaude, "_client", _client)
    return faux


@pytest.fixture
def fournisseur() -> FournisseurIAClaude:
    return FournisseurIAClaude(cle_api=CLE_API, modele=MODELE, max_retries=0)


def _demande(**options: Any) -> DemandeAnalyse[ExtractionPhasage]:
    return DemandeAnalyse(
        document=DocumentAAnalyser(nom="Phasage 0421.pdf", contenu=PDF_PHASAGE),
        schema=ExtractionPhasage,
        **options,
    )


# --- Le contenu de la requête (INT-09, NFR-05) ----------------------------------------------


async def test_int09_la_requete_ne_porte_que_le_document_et_les_consignes(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """NFR-05, INT-09 : « seuls le PDF, le contexte et le résultat précédent sont transmis ».

    Relecture du corps réellement émis : le document, la consigne, et rien de plus.
    """
    claude_simule.repondre_extraction(extraction_complete())

    await fournisseur.analyser(_demande())

    corps = claude_simule.corps
    assert corps["system"] == PROMPT_SYSTEME
    assert corps["model"] == MODELE
    assert corps["max_tokens"] == MAX_JETONS_REPONSE
    assert corps["thinking"] == {"type": "adaptive"}
    assert [message["role"] for message in corps["messages"]] == ["user"]

    blocs = corps["messages"][0]["content"]
    assert [bloc["type"] for bloc in blocs] == ["document", "text"]
    assert blocs[0]["source"]["media_type"] == "application/pdf"
    assert blocs[1]["text"] == CONSIGNE_ANALYSE


async def test_int09_le_contexte_et_le_precedent_sont_les_seuls_ajouts(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """PHA-05 : « compléter » ajoute exactement deux blocs — le contexte et le brouillon."""
    claude_simule.repondre_extraction(extraction_complete())
    precedent = ExtractionPhasage.model_validate(extraction_complete())

    await fournisseur.analyser(
        _demande(
            contexte_complementaire="Jeanne Martin assure 5 JEH sur la phase 1.",
            resultat_precedent=precedent,
        )
    )

    blocs = claude_simule.corps["messages"][0]["content"]
    assert [bloc["type"] for bloc in blocs] == ["document", "text", "text", "text"]
    assert "Jeanne Martin assure 5 JEH" in blocs[2]["text"]
    assert "Refonte du site vitrine" in blocs[3]["text"]


async def test_nfr05_aucune_donnee_hubspot_ni_annuaire_dans_la_requete(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """NFR-05 : le corps émis ne contient aucun marqueur de donnée CRM ou d'annuaire.

    Le contrôle porte sur les clés et les valeurs du corps, document exclu : celui-ci est le
    PDF déposé, et c'est précisément ce que l'exigence autorise à transmettre.
    """
    claude_simule.repondre_extraction(extraction_complete())

    await fournisseur.analyser(_demande())

    corps = claude_simule.corps
    blocs = corps["messages"][0]["content"]
    sans_document = json.dumps(
        {**corps, "messages": [{"content": blocs[1:]}]}, ensure_ascii=False
    ).lower()
    for marqueur in ("hubspot", "deal", "contact_id", "@", "eticmembers", "annuaire"):
        assert marqueur not in sans_document, marqueur
    assert set(corps) == {
        "max_tokens",
        "messages",
        "model",
        "output_config",
        "system",
        "thinking",
    }


async def test_rien_de_ce_qui_part_chez_le_modele_ne_cite_le_cahier(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Le modèle recopie le vocabulaire qu'on lui donne, et ses raisons sont **affichées**.

    Le contrôle porte sur **tout** ce qui part : prompt système, consigne, et le schéma de la
    sortie structurée — dont les descriptions, qui viendraient sinon des docstrings du module
    de schéma (`CLAUDE.md` : aucune référence au cahier dans une chaîne affichée).
    """
    claude_simule.repondre_extraction(extraction_complete())

    await fournisseur.analyser(_demande())

    corps = claude_simule.corps
    blocs = corps["messages"][0]["content"]
    emis = json.dumps({**corps, "messages": [{"content": blocs[1:]}]}, ensure_ascii=False)

    assert not re.findall(r"\b[A-Z]{2,4}-\d{2}\b|§\d", emis)


async def test_pha02_le_schema_attendu_est_impose_au_fournisseur(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """PHA-02 : le respect du schéma est d'abord garanti par la sortie structurée."""
    claude_simule.repondre_extraction(extraction_complete())

    await fournisseur.analyser(_demande())

    format_demande = claude_simule.corps["output_config"]["format"]
    assert format_demande["type"] == "json_schema"
    schema = format_demande["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {
        "manques",
        "synthese",
        "phases",
        "livrables",
        "elements_client",
    }


# --- L'exploitation de la réponse (PHA-02) --------------------------------------------------


async def test_pha02_le_resultat_est_valide_contre_le_schema(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """La réponse devient un objet du schéma demandé, manques compris."""
    claude_simule.repondre_extraction(extraction_complete())

    analyse = await fournisseur.analyser(_demande())

    assert isinstance(analyse.resultat, ExtractionPhasage)
    assert analyse.complet
    assert analyse.modele == MODELE
    assert analyse.consommation_entree == 12_345
    assert analyse.consommation_sortie == 678


async def test_pha02_une_reponse_hors_schema_est_rejetee(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """PHA-02 : « un résultat hors schéma est rejeté » — y compris hors bornes.

    Un `nb_jeh` négatif passe la sortie structurée (le SDK relègue les bornes dans la
    description du schéma) : c'est la validation Pydantic du backend qui le refuse.
    """
    fiche = extraction_complete()
    fiche["phases"][0]["nb_jeh"] = -1
    claude_simule.repondre_extraction(fiche)

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.service == "claude"
    assert capture.value.code == "reponse_invalide"
    assert len(claude_simule.requetes) == 1


async def test_pha02_une_reponse_structurellement_fausse_est_rejetee(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Un texte qui n'est pas la fiche attendue ne devient pas un résultat vide."""
    claude_simule.repondre(_message("Je n'ai pas pu lire le document."))

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "reponse_invalide"


async def test_une_reponse_tronquee_est_signalee_comme_telle(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Une réponse coupée par le plafond de jetons n'est pas une réponse « invalide »."""
    claude_simule.repondre(_message(json.dumps(extraction_complete()), stop_reason="max_tokens"))

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "reponse_tronquee"


async def test_un_refus_du_fournisseur_est_signale_comme_tel(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Un refus du fournisseur se distingue d'une panne : il ne se rejoue pas à l'identique."""
    claude_simule.repondre(_message("", stop_reason="refusal"))

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "refus_fournisseur"


# --- Traçabilité (PHA-07) --------------------------------------------------------------------


async def test_pha07_chaque_appel_journalise_le_modele_et_la_consommation(
    fournisseur: FournisseurIAClaude,
    claude_simule: _Fournisseur,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """PHA-07 : modèle et consommation de jetons, **jamais** le contenu du document."""
    claude_simule.repondre_extraction(extraction_complete())

    with caplog.at_level(logging.INFO, logger="app.integrations.ia.claude"):
        await fournisseur.analyser(_demande())

    (ligne,) = [enreg for enreg in caplog.records if enreg.getMessage() == "ia.analyse"]
    assert ligne.service == "claude"
    assert ligne.modele_servi == MODELE
    assert ligne.consommation_entree == 12_345
    assert ligne.consommation_sortie == 678
    trace = json.dumps(ligne.__dict__, default=str)
    assert "%PDF" not in trace
    assert CLE_API not in trace


async def test_pha07_une_reponse_rejetee_laisse_quand_meme_sa_trace_de_cout(
    fournisseur: FournisseurIAClaude,
    claude_simule: _Fournisseur,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """« Chaque appel » consigne sa consommation : l'appel a été payé, même rejeté."""
    fiche = extraction_complete()
    fiche["phases"][0]["nb_jeh"] = -1
    claude_simule.repondre_extraction(fiche)

    with caplog.at_level(logging.INFO, logger="app.integrations.ia.claude"):  # noqa: SIM117
        with pytest.raises(IntegrationError):
            await fournisseur.analyser(_demande())

    assert [enreg.consommation_entree for enreg in caplog.records] == [12_345]


def test_nfr02_la_cle_api_n_apparait_pas_dans_le_repr(fournisseur: FournisseurIAClaude) -> None:
    """NFR-02 : la clé ne se relit nulle part — pas même dans une trace de débogage."""
    assert CLE_API not in repr(fournisseur)
    assert MODELE in repr(fournisseur)


# --- Défaillances et NFR-07 -------------------------------------------------------------------


async def test_int09_une_cle_refusee_est_distinguee_d_une_cle_absente(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """INT-09 : « sans clé » se traite dans les paramètres ; ici, la clé existe et est refusée."""
    claude_simule.echouer(401, "authentication_error")

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "cle_api_invalide"
    assert capture.value.status == 401


async def test_un_modele_inconnu_est_nomme(claude_simule: _Fournisseur) -> None:
    """Un modèle mal saisi dans les paramètres doit se lire dans le journal, pas se deviner."""
    fournisseur = FournisseurIAClaude(cle_api=CLE_API, modele="claude-inexistant", max_retries=0)
    claude_simule.echouer(404, "not_found_error")

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "modele_inconnu"
    assert "claude-inexistant" in capture.value.message


async def test_nfr07_une_panne_serveur_est_rejouee_puis_abandonnee(
    claude_simule: _Fournisseur, monkeypatch: pytest.MonkeyPatch
) -> None:
    """NFR-07 : retries bornés — le rejeu est celui du SDK, pas un second étage maison."""
    # Le SDK attend ~0,5 s avant de rejouer : seul le nombre de tentatives compte ici. Si le
    # SDK renomme sa constante, `setattr` échoue et le signale au lieu de ralentir la suite.
    monkeypatch.setattr("anthropic._base_client.INITIAL_RETRY_DELAY", 0.0)
    fournisseur = FournisseurIAClaude(cle_api=CLE_API, modele=MODELE, max_retries=1)
    claude_simule.echouer(500)
    claude_simule.echouer(500)

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "http_500"
    assert len(claude_simule.requetes) == 2


async def test_nfr07_un_delai_depasse_sort_en_timeout(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """NFR-07 : aucun appel sans timeout ; son dépassement est nommé."""
    claude_simule.expirer()

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "timeout"


def test_nfr07_le_timeout_est_dimensionne_pour_une_analyse() -> None:
    """Le défaut commun (10 s) couperait toute analyse : celui-ci est propre au module."""
    from app.integrations.base import timeout_externe

    assert TIMEOUT_ANALYSE_SECONDES == 120.0
    assert timeout_externe() < TIMEOUT_ANALYSE_SECONDES


async def test_un_document_trop_volumineux_est_refuse_avant_l_appel(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Refusé ici plutôt que chez le fournisseur : pas d'aller-retour, message lisible."""
    enorme = PDF_PHASAGE + b"0" * TAILLE_MAX_PDF_OCTETS

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(
            DemandeAnalyse(
                document=DocumentAAnalyser(nom="gros.pdf", contenu=enorme),
                schema=ExtractionPhasage,
            )
        )

    assert capture.value.code == "document_trop_volumineux"
    assert claude_simule.requetes == []


def test_int09_une_cle_vide_ne_laisse_pas_le_sdk_chercher_ailleurs() -> None:
    """Sans garde, le SDK se rabattrait sur `ANTHROPIC_API_KEY` ou un profil local."""
    with pytest.raises(ValueError, match="clé API"):
        FournisseurIAClaude(cle_api="   ", modele=MODELE)
    with pytest.raises(ValueError, match="modèle"):
        FournisseurIAClaude(cle_api=CLE_API, modele="")
