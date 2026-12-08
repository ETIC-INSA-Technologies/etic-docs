"""Fournisseur d'IA Claude — INT-08, INT-09, PHA-02, PHA-07, NFR-05, NFR-07.

**Aucun octet ne sort.** Le SDK Anthropic n'utilise pas le `httpx` qu'intercepte le `respx`
du `conftest` : la simulation se place donc au niveau le plus bas possible, le **transport**
HTTP du client du SDK (`FournisseurIAClaude(transport=…)`), pour que **tout le code du module**
soit réellement exercé — construction du client (délais, rejeux, middleware), schéma dérivé du
modèle Pydantic, corps de la requête, flux de réponse, traduction des erreurs, validation.

Les réponses simulées sont des **flux SSE**, comme ceux de l'API : l'appel est streamé, et la
réponse commence par le bloc `thinking` de la réflexion adaptative.

C'est cette même simulation qui fait de la revue d'INT-09 (« revue du contenu des requêtes au
fournisseur ») un test exécutable : le corps réellement émis est relu ici.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import re
from collections.abc import AsyncIterator, Callable
from typing import Any

import anthropic
import httpx2
import pytest

from app.integrations.base import IntegrationError
from app.integrations.ia import claude
from app.integrations.ia.base import (
    ECHEANCE_ANALYSE_SECONDES,
    Consignes,
    DemandeAnalyse,
    DocumentAAnalyser,
    ReponseRejeteeError,
)
from app.integrations.ia.claude import (
    CIBLE_ANALYSE_SECONDES,
    MAX_JETONS_REPONSE,
    FournisseurIAClaude,
)
from app.integrations.ia.prompt import (
    CONSIGNE_ANALYSE,
    CONSIGNES_ANALYSE,
    CONSIGNES_PHASAGE,
    INTRODUCTION_CONTEXTE,
    INTRODUCTION_FICHE_DE_BASE,
    INTRODUCTION_FICHE_ETUDE,
    PROMPT_SYSTEME,
    consigne_fiche_etude,
)
from app.schemas.extraction_convention_cadre import ExtractionConventionCadre
from app.schemas.extraction_phasage import ExtractionPhasage, FicheEtude, ResultatExtraction
from tests.phasage_exemples import PDF_PHASAGE, extraction_complete

CLE_API = "sk-ant-test-0123456789abcdef"
MODELE = "claude-opus-5"
#: Volontairement distinct du défaut des paramètres : le test prouve que l'effort reçu part tel
#: quel, pas qu'une valeur par défaut coïncide.
EFFORT = "high"


class _Fournisseur:
    """Le transport simulé : ce qu'il a reçu, et ce qu'il répond."""

    def __init__(self) -> None:
        self.requetes: list[dict[str, Any]] = []
        self.reponses: list[Callable[[], httpx2.Response]] = []

    def repondre(self, texte: str, *, stop_reason: str = "end_turn", modele: str = MODELE) -> None:
        """Répond par un flux SSE complet : réflexion, puis le texte, puis la fin."""
        flux = _sse(_evenements(texte, stop_reason=stop_reason, modele=modele))
        self.reponses.append(
            lambda: httpx2.Response(
                200, headers={"content-type": "text/event-stream"}, content=flux
            )
        )

    def repondre_extraction(self, fiche: dict[str, Any], **options: Any) -> None:
        self.repondre(json.dumps(fiche, ensure_ascii=False), **options)

    def repondre_flux(self, flux: httpx2.AsyncByteStream) -> None:
        """Répond par un flux arbitraire — coupé, lent, interrompu."""
        self.reponses.append(
            lambda: httpx2.Response(200, headers={"content-type": "text/event-stream"}, stream=flux)
        )

    def echouer(
        self,
        status: int,
        code: str = "server_error",
        message: str | None = None,
        details: dict[str, str] | None = None,
    ) -> None:
        erreur: dict[str, object] = {"type": code}
        if message is not None:
            erreur["message"] = message
        if details is not None:
            erreur["details"] = details
        self.reponses.append(
            lambda: httpx2.Response(
                status,
                json={"type": "error", "error": erreur},
                headers={"request-id": "req_test"},
            )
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


def _evenements(texte: str, *, stop_reason: str, modele: str) -> list[dict[str, Any]]:
    """Événements SSE de l'API Messages, dans la forme que le SDK sait accumuler.

    Le bloc `thinking` vient en tête, vide comme le rend la réflexion adaptative par défaut :
    c'est le bloc `text` qui suit qui porte la fiche.
    """
    return [
        {
            "type": "message_start",
            "message": {
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": modele,
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 12_345, "output_tokens": 1, "cache_read_input_tokens": 0},
            },
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "thinking", "thinking": "", "signature": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "signature_delta", "signature": "sig"},
        },
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": texte}},
        {"type": "content_block_stop", "index": 1},
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, "stop_sequence": None},
            "usage": {"output_tokens": 678},
        },
        {"type": "message_stop"},
    ]


def _sse(evenements: list[dict[str, Any]]) -> bytes:
    return b"".join(
        f"event: {evenement['type']}\ndata: {json.dumps(evenement)}\n\n".encode()
        for evenement in evenements
    )


class _FluxCoupe(httpx2.AsyncByteStream):
    """Flux qui commence, puis lève : silence trop long ou erreur réseau en cours de route."""

    def __init__(self, erreur: Exception) -> None:
        self._erreur = erreur

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield _sse(_evenements("", stop_reason="end_turn", modele=MODELE)[:3])
        raise self._erreur


class _FluxLent(httpx2.AsyncByteStream):
    """Flux qui commence, puis ne finit jamais — ce que l'échéance globale doit couper."""

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield _sse(_evenements("", stop_reason="end_turn", modele=MODELE)[:3])
        await asyncio.sleep(60)
        yield b""


@pytest.fixture
def claude_simule() -> _Fournisseur:
    """Le transport simulé du SDK (`ARCHITECTURE.md` §11) : ce qu'il reçoit, ce qu'il rend."""
    return _Fournisseur()


def _fournisseur(faux: _Fournisseur, **options: Any) -> FournisseurIAClaude:
    """Fournisseur réel, construit comme en production — seul le transport est simulé."""
    options.setdefault("max_retries", 0)
    return FournisseurIAClaude(
        cle_api=CLE_API,
        modele=options.pop("modele", MODELE),
        effort=options.pop("effort", EFFORT),
        transport=httpx2.MockTransport(faux._traiter),
        **options,
    )


@pytest.fixture
def fournisseur(claude_simule: _Fournisseur) -> FournisseurIAClaude:
    return _fournisseur(claude_simule)


def _fiche(**blocs: Any) -> FicheEtude:
    """La fiche de l'étude d'un phasage complet appliqué (PHA-09)."""
    complete = {cle: v for cle, v in extraction_complete().items() if cle != "manques"}
    return FicheEtude.model_validate({**complete, "acompte": None, "type_client": None, **blocs})


def _demande(**options: Any) -> DemandeAnalyse[ExtractionPhasage]:
    return DemandeAnalyse(
        document=DocumentAAnalyser(nom="Phasage 0421.pdf", contenu=PDF_PHASAGE),
        schema=ExtractionPhasage,
        **{"consignes": CONSIGNES_PHASAGE, **options},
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
    assert corps["stream"] is True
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
    """PHA-05 : « compléter » ajoute exactement deux blocs — le contexte et la fiche de base."""
    claude_simule.repondre_extraction(extraction_complete())
    precedent = ExtractionPhasage.model_validate(extraction_complete())

    await fournisseur.analyser(
        _demande(
            contexte="La phase 1 va du 2026-10-05 au 2026-10-30.",
            resultat_precedent=precedent,
        )
    )

    blocs = claude_simule.corps["messages"][0]["content"]
    assert [bloc["type"] for bloc in blocs] == ["document", "text", "text", "text"]
    assert blocs[2]["text"] == (
        f"{INTRODUCTION_CONTEXTE}\n<<<\nLa phase 1 va du 2026-10-05 au 2026-10-30.\n>>>"
    )
    assert blocs[3]["text"].startswith(f"{INTRODUCTION_FICHE_DE_BASE}\n<<<\n")
    assert "Refonte du site vitrine" in blocs[3]["text"]
    assert blocs[3]["text"].endswith("\n>>>")


def test_pha05_la_fiche_de_base_est_a_modifier_pas_a_refaire() -> None:
    """La fiche jointe à « compléter » est la base que le contexte modifie : ce qu'elle porte
    sans que le document l'écrive — une correction de l'aperçu — n'est pas à retirer."""
    assert "FICHE DE BASE" in INTRODUCTION_FICHE_DE_BASE
    assert "Reprends à l'identique" in INTRODUCTION_FICHE_DE_BASE
    assert "même ce que le document n'écrit pas" in INTRODUCTION_FICHE_DE_BASE
    # Le contexte persiste d'un tour à l'autre : ce que la fiche reflète déjà n'est pas rejoué.
    assert "ne refais pas ce qui l'est déjà" in INTRODUCTION_FICHE_DE_BASE
    assert "brouillon" not in INTRODUCTION_FICHE_DE_BASE


async def test_adm04_seul_le_prompt_systeme_vient_de_la_demande(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Le prompt système réglé remplace celui du code ; le reste de la requête est du code."""
    claude_simule.repondre_extraction(extraction_complete())
    precedent = ExtractionPhasage.model_validate(extraction_complete())

    await fournisseur.analyser(
        _demande(
            contexte="La phase 1 est offerte.",
            resultat_precedent=precedent,
            consignes=Consignes(systeme="Système réglé."),
        )
    )

    corps = claude_simule.corps
    assert corps["system"] == "Système réglé."
    blocs = corps["messages"][0]["content"]
    assert blocs[1]["text"] == CONSIGNE_ANALYSE
    assert blocs[2]["text"].startswith(INTRODUCTION_CONTEXTE)
    assert blocs[3]["text"].startswith(INTRODUCTION_FICHE_DE_BASE)


async def test_pha09_une_ce_part_avec_sa_consigne_et_la_fiche_de_l_etude(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """PHA-08, PHA-09 : la consigne est celle de la nature du document, et la fiche de l'étude
    suit, encadrée, après le contexte — sans fiche de base."""
    claude_simule.repondre_extraction(extraction_complete())
    fiche = _fiche(type_client="entreprise")

    await fournisseur.analyser(
        _demande(contexte="Acompte de 40 %.", nature="CE", fiche_etude=fiche)
    )

    blocs = claude_simule.corps["messages"][0]["content"]
    assert blocs[1]["text"] == CONSIGNES_ANALYSE["CE"]
    assert blocs[2]["text"].startswith(INTRODUCTION_CONTEXTE)
    assert blocs[3]["text"] == consigne_fiche_etude(fiche.model_dump_json())
    assert blocs[3]["text"].startswith(f"{INTRODUCTION_FICHE_ETUDE}\n<<<\n")
    assert len(blocs) == 4


def test_pha09_la_fiche_de_l_etude_ne_part_pas_avec_une_fiche_de_base() -> None:
    """§15.47 : « compléter » n'envoie que sa fiche de base, qui reprend déjà la fiche."""
    fiche = _fiche()
    precedent = ExtractionPhasage.model_validate(extraction_complete())

    with pytest.raises(ValueError, match="fiche de base"):
        _demande(contexte="x", resultat_precedent=precedent, fiche_etude=fiche)


def test_adm04_une_consigne_vide_est_refusee() -> None:
    with pytest.raises(ValueError, match="systeme"):
        dataclasses.replace(CONSIGNES_PHASAGE, systeme="  ")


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
        "stream",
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

    assert claude_simule.corps["output_config"]["effort"] == EFFORT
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


@pytest.mark.parametrize(
    ("schema_extraction", "unions_max"),
    [(ExtractionPhasage, 16), (ExtractionConventionCadre, 0)],
)
def test_pha02_le_schema_reste_sous_les_limites_de_la_sortie_structuree(
    schema_extraction: type[ResultatExtraction], unions_max: int
) -> None:
    """La sortie structurée refuse en `400` un schéma de plus de 16 champs à type union ou de
    plus de 24 champs facultatifs (documentation Anthropic, « Schema complexity limits »).

    Les textes libres facultatifs partent en simples chaînes (`TexteFacultatif`) : sans eux,
    le schéma en comptait 26, et toute analyse échouait. Celui d'une convention cadre n'en a
    aucun : la limite réelle est incertaine, il n'en a pas besoin.
    """
    schema = anthropic.transform_schema(schema_extraction)
    unions = facultatifs = 0
    a_parcourir: list[Any] = [schema]
    while a_parcourir:
        noeud = a_parcourir.pop()
        if isinstance(noeud, list):
            a_parcourir.extend(noeud)
            continue
        if not isinstance(noeud, dict):
            continue
        requis = set(noeud.get("required", []))
        for nom, propriete in noeud.get("properties", {}).items():
            facultatifs += nom not in requis
            unions += "anyOf" in propriete or isinstance(propriete.get("type"), list)
        a_parcourir.extend(noeud.values())

    assert unions <= unions_max
    assert facultatifs <= 24


async def test_pha02_le_modele_ecrit_les_manques_apres_la_fiche(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """La sortie structurée suit l'ordre des propriétés : `manques` vient en **dernier**.

    Le modèle énumère ce qui manque après avoir écrit ce qui est présent, et non avant — les
    chemins indexés qu'il cite désignent alors des phases déjà écrites.
    """
    claude_simule.repondre_extraction(extraction_complete())

    await fournisseur.analyser(_demande())

    schema = claude_simule.corps["output_config"]["format"]["schema"]
    assert list(schema["properties"])[-1] == "manques"
    assert schema["required"][-1] == "manques"


# --- L'exploitation de la réponse (PHA-02) --------------------------------------------------


async def test_pha02_le_resultat_est_valide_contre_le_schema(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """La réponse devient un objet du schéma demandé, manques compris."""
    claude_simule.repondre_extraction(extraction_complete())

    analyse = await fournisseur.analyser(_demande())

    assert isinstance(analyse.resultat, ExtractionPhasage)
    assert analyse.manques == ()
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

    with pytest.raises(ReponseRejeteeError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.service == "claude"
    assert capture.value.code == "reponse_invalide"
    assert len(claude_simule.requetes) == 1


async def test_pha07_une_reponse_rejetee_porte_sa_consommation(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """L'appel a été servi et payé : l'erreur porte de quoi le compter sur l'analyse."""
    claude_simule.repondre(json.dumps(extraction_complete()), stop_reason="max_tokens")

    with pytest.raises(ReponseRejeteeError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.modele == MODELE
    assert capture.value.consommation_entree == 12_345
    assert capture.value.consommation_sortie == 678


async def test_pha02_une_reponse_structurellement_fausse_est_rejetee(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Un texte qui n'est pas la fiche attendue ne devient pas un résultat vide."""
    claude_simule.repondre("Je n'ai pas pu lire le document.")

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "reponse_invalide"


async def test_une_reponse_tronquee_est_signalee_comme_telle(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Une réponse coupée par le plafond de jetons n'est pas une réponse « invalide »."""
    claude_simule.repondre(json.dumps(extraction_complete()), stop_reason="max_tokens")

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "reponse_tronquee"


async def test_un_refus_du_fournisseur_est_signale_comme_tel(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Un refus du fournisseur se distingue d'une panne : il ne se rejoue pas à l'identique."""
    claude_simule.repondre("", stop_reason="refusal")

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
    assert ligne.duree_ms >= 0  # NFR-10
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

    assert [
        enreg.consommation_entree for enreg in caplog.records if enreg.getMessage() == "ia.analyse"
    ] == [12_345]


async def test_pha07_un_echec_sans_reponse_est_journalise_avec_le_modele_et_le_code(
    fournisseur: FournisseurIAClaude,
    claude_simule: _Fournisseur,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Un appel qui échoue laisse une ligne : modèle demandé et code, de quoi reconstituer le
    coût d'une analyse même quand aucune réponse n'est arrivée."""
    claude_simule.expirer()

    with caplog.at_level(logging.INFO, logger="app.integrations.ia.claude"):  # noqa: SIM117
        with pytest.raises(IntegrationError):
            await fournisseur.analyser(_demande())

    (ligne,) = [enreg for enreg in caplog.records if enreg.getMessage() == "ia.analyse.echec"]
    assert ligne.modele_demande == MODELE
    assert ligne.code == "timeout"
    assert ligne.duree_ms >= 0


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


async def test_un_refus_garde_l_explication_du_fournisseur(
    fournisseur: FournisseurIAClaude,
    claude_simule: _Fournisseur,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Un `400` sans son explication ne dit pas ce qu'il faut corriger : elle est journalisée
    avec l'identifiant de la requête, à retrouver dans la console du fournisseur."""
    claude_simule.echouer(400, "invalid_request_error", "The PDF specified was not valid.")

    with (
        caplog.at_level(logging.INFO, logger="app.integrations.ia.claude"),
        pytest.raises(IntegrationError) as capture,
    ):
        await fournisseur.analyser(_demande())

    assert capture.value.code == "invalid_request_error"
    assert capture.value.message_amont == "The PDF specified was not valid."
    (ligne,) = [r for r in caplog.records if r.getMessage() == "ia.analyse.echec"]
    assert ligne.motif_amont == "The PDF specified was not valid."
    assert ligne.request_id == "req_test"


@pytest.mark.parametrize(
    "explication",
    [
        "Schema is too complex for compilation.",
        "Your credit balance is too low to access the Anthropic API.",
    ],
)
async def test_un_refus_n_est_jamais_classe_par_son_texte(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur, explication: str
) -> None:
    """Ces `400` ont le même code machine (`error.type`) : la cause n'est pas devinée dans le
    message, qui est gardé tel quel pour être montré (cahier NFR-06)."""
    claude_simule.echouer(400, "invalid_request_error", explication)

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "invalid_request_error"
    assert capture.value.status == 400
    assert capture.value.motif == explication


async def test_le_code_precis_du_fournisseur_est_garde(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """`error.details.error_code` précise `error.type` (plafond de dépense) : il est gardé."""
    claude_simule.echouer(
        429,
        "rate_limit_error",
        "Spend limit reached.",
        {"error_code": "enforced_spend_limit_reached"},
    )

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "rate_limit_error"
    assert capture.value.details["code_service"] == "enforced_spend_limit_reached"
    assert capture.value.details["request_id"] == "req_test"
    assert capture.value.motif == "Spend limit reached."


async def test_un_modele_inconnu_est_nomme(claude_simule: _Fournisseur) -> None:
    """Un modèle mal saisi dans les paramètres doit se lire dans le journal, pas se deviner."""
    fournisseur = _fournisseur(claude_simule, modele="claude-inexistant")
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
    fournisseur = _fournisseur(claude_simule, max_retries=1)
    claude_simule.echouer(500)
    claude_simule.echouer(500)

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "server_error"
    assert len(claude_simule.requetes) == 2


async def test_nfr07_un_delai_depasse_sort_en_timeout_sans_etre_rejoue(
    claude_simule: _Fournisseur,
) -> None:
    """NFR-07 : un délai dépassé est nommé, et **jamais rejoué** — même quand le SDK rejouerait.

    La demande a pu être traitée, donc facturée : la rejouer referait payer la même analyse.
    Le réglage de production (`max_retries`) est conservé : seule la panne serveur se rejoue,
    le délai non.
    """
    fournisseur = _fournisseur(claude_simule, max_retries=2)
    claude_simule.expirer()

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "timeout"
    assert len(claude_simule.requetes) == 1


async def test_nfr07_un_flux_qui_se_tait_sort_en_timeout(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Un flux ouvert puis muet au-delà du délai de lecture : `timeout`, une seule requête."""
    claude_simule.repondre_flux(_FluxCoupe(httpx2.ReadTimeout("silence")))

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "timeout"
    assert len(claude_simule.requetes) == 1


async def test_nfr07_un_flux_coupe_par_le_reseau_sort_en_erreur_reseau(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Une coupure réseau en cours de flux n'est pas confondue avec une réponse invalide."""
    claude_simule.repondre_flux(_FluxCoupe(httpx2.RemoteProtocolError("coupure")))

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "network_error"


async def test_nfr07_une_erreur_dans_le_flux_est_nommee(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur
) -> None:
    """Un événement `error` dans un flux ouvert (surcharge) : pas de « http_200 » absurde."""
    erreur = {"type": "error", "error": {"type": "overloaded_error", "message": "surcharge"}}
    flux = _sse([*_evenements("", stop_reason="end_turn", modele=MODELE)[:2], erreur])
    claude_simule.reponses.append(
        lambda: httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=flux)
    )

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "flux_interrompu"


async def test_nfr07_l_echeance_globale_borne_l_appel_entier(
    fournisseur: FournisseurIAClaude,
    claude_simule: _Fournisseur,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Un flux qui avance trop lentement pour finir est coupé à l'échéance : `timeout`."""
    monkeypatch.setattr(claude, "ECHEANCE_ANALYSE_SECONDES", 0.05)
    claude_simule.repondre_flux(_FluxLent())

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(_demande())

    assert capture.value.code == "timeout"


def test_nfr10_la_cible_de_120_s_n_est_pas_un_seuil_de_coupure() -> None:
    """NFR-10 vise 120 s : c'est une cible mesurée en recette, l'échéance est au-delà.

    Le défaut commun des intégrations (10 s) couperait toute analyse : les délais de ce module
    lui sont propres.
    """
    from app.integrations.base import timeout_externe

    assert CIBLE_ANALYSE_SECONDES == 120.0
    assert ECHEANCE_ANALYSE_SECONDES > CIBLE_ANALYSE_SECONDES
    assert timeout_externe() < CIBLE_ANALYSE_SECONDES


async def test_un_document_trop_volumineux_est_refuse_avant_l_appel(
    fournisseur: FournisseurIAClaude, claude_simule: _Fournisseur, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refusé ici plutôt que chez le fournisseur : pas d'aller-retour, message lisible.

    Plafond réduit à la taille du PDF de référence : un octet de plus suffit à le dépasser,
    sans allouer les 20 Mio du plafond réel."""
    monkeypatch.setattr(claude, "TAILLE_MAX_PDF_OCTETS", len(PDF_PHASAGE))
    enorme = PDF_PHASAGE + b"0"

    with pytest.raises(IntegrationError) as capture:
        await fournisseur.analyser(
            DemandeAnalyse(
                document=DocumentAAnalyser(nom="gros.pdf", contenu=enorme),
                schema=ExtractionPhasage,
                consignes=CONSIGNES_PHASAGE,
            )
        )

    assert capture.value.code == "document_trop_volumineux"
    assert claude_simule.requetes == []


def test_int09_une_cle_vide_ne_laisse_pas_le_sdk_chercher_ailleurs() -> None:
    """Sans garde, le SDK se rabattrait sur `ANTHROPIC_API_KEY` ou un profil local."""
    with pytest.raises(ValueError, match="clé API"):
        FournisseurIAClaude(cle_api="   ", modele=MODELE, effort=EFFORT)
    with pytest.raises(ValueError, match="modèle"):
        FournisseurIAClaude(cle_api=CLE_API, modele="", effort=EFFORT)
    with pytest.raises(ValueError, match="effort"):
        FournisseurIAClaude(cle_api=CLE_API, modele=MODELE, effort=" ")


# --- Catalogue des modèles, pour le réglage `ia.modele` (ADM-04) ----------------------------


def _modele(identifiant: str, cree_le: str, *, adaptative: bool = True) -> dict[str, Any]:
    """Un modèle tel que `GET /v1/models` le décrit."""
    oui, non = {"supported": True}, {"supported": False}
    return {
        "type": "model",
        "id": identifiant,
        "display_name": identifiant.replace("-", " ").title(),
        "created_at": cree_le,
        "capabilities": {
            "batch": oui,
            "citations": oui,
            "code_execution": oui,
            "context_management": {"supported": True},
            "effort": {"supported": True},
            "image_input": oui,
            "pdf_input": oui,
            "structured_outputs": oui,
            "thinking": {
                "supported": True,
                "types": {"adaptive": oui if adaptative else non, "enabled": oui},
            },
        },
    }


def _catalogue(*pages: list[dict[str, Any]]) -> tuple[httpx2.MockTransport, list[httpx2.Request]]:
    """Transport du SDK qui sert `pages` l'une après l'autre, `has_more` entre elles."""
    recues: list[httpx2.Request] = []

    def traiter(requete: httpx2.Request) -> httpx2.Response:
        recues.append(requete)
        page = pages[len(recues) - 1]
        return httpx2.Response(
            200,
            json={
                "data": page,
                "has_more": len(recues) < len(pages),
                "first_id": page[0]["id"],
                "last_id": page[-1]["id"],
            },
        )

    return httpx2.MockTransport(traiter), recues


def test_adm04_le_catalogue_suit_toutes_les_pages_et_ecarte_les_modeles_inutilisables() -> None:
    """Toutes les pages, les plus récents d'abord ; un modèle sans réflexion adaptative
    échouerait en `http_400` à l'analyse : il n'est pas proposé."""
    transport, recues = _catalogue(
        [_modele("claude-sonnet-5", "2026-03-01T00:00:00Z")],
        [
            _modele("claude-opus-5-5", "2026-08-01T00:00:00Z"),
            _modele("claude-haiku-4-5", "2025-10-01T00:00:00Z", adaptative=False),
        ],
    )

    modeles = claude.lister_modeles(CLE_API, transport=transport)

    assert [modele.id for modele in modeles] == ["claude-opus-5-5", "claude-sonnet-5"]
    assert modeles[0].nom == "Claude Opus 5 5"
    assert len(recues) == 2
    # Seule la clé part chez le fournisseur (NFR-05) : une lecture, sans corps.
    assert all(requete.method == "GET" and not requete.content for requete in recues)
    assert recues[0].headers["authorization"] == f"Bearer {CLE_API}"
    assert "x-api-key" not in recues[0].headers
    assert recues[0].url.params["limit"] == "1000"


def test_adm04_une_cle_refusee_par_le_catalogue_le_dit() -> None:
    transport = httpx2.MockTransport(
        lambda _requete: httpx2.Response(
            401, json={"type": "error", "error": {"type": "authentication_error"}}
        )
    )

    with pytest.raises(IntegrationError) as capture:
        claude.lister_modeles(CLE_API, transport=transport)

    assert capture.value.service == "claude"
    assert capture.value.code == "cle_api_invalide"


def test_int09_le_catalogue_ne_part_pas_sans_cle() -> None:
    with pytest.raises(ValueError, match="clé API"):
        claude.lister_modeles("  ")
