"""Relais de la carte locale (`scripts/carte_locale.py`) : ce qu'il réécrit passe la garde.

Le relais tient le rôle de HubSpot pour `hs project dev` (identité ajoutée, requête signée) ; si
la reconstruction de l'URI signée change côté backend (`auth/hubspot_signature.py::uri_signee`),
c'est ce test qui le dit, pas une carte en erreur sur le poste de développement.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from app.models import LiaisonCompte
from tests import PORTAIL_HUBSPOT, SECRET_HUBSPOT
from tests.aides import charger_module

SCRIPTS_BACKEND = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def carte_locale(
    monkeypatch: pytest.MonkeyPatch, make_liaison: Callable[..., LiaisonCompte]
) -> ModuleType:
    """Le script, et la liaison que son `init` pose (utilisateur local ↔ membre de démo)."""
    monkeypatch.syspath_prepend(str(SCRIPTS_BACKEND))
    module = charger_module(SCRIPTS_BACKEND / "carte_locale.py")
    make_liaison(hubspot_user_id=module.UTILISATEUR_LOCAL, membre_id=module.MEMBRE_DEMO)
    return module


def _relayer(
    carte_locale: ModuleType, methode: str, chemin: str, corps: bytes | None = None
) -> tuple[str, dict[str, bytes]]:
    """Ce que le proxy envoie à l'API : en-têtes reçus, `X-Mock-*`, puis le crochet du relais."""
    # `X-Forwarded-Proto` reçu : le backend le lit avant le `Host`, le relais doit le retirer.
    entetes = {"Host": "testserver", "X-Forwarded-Proto": "https"} | carte_locale.ENTETES_MOCK
    preparer = carte_locale.preparateur(PORTAIL_HUBSPOT, SECRET_HUBSPOT)
    chemin, entetes = preparer(methode, chemin, entetes, corps)
    # Valeurs en latin-1, comme le proxy les écrit (nom d'affichage non ASCII).
    return chemin, {cle: valeur.encode("latin-1") for cle, valeur in entetes.items()}


def test_une_lecture_relayee_passe_la_garde_de_la_carte(
    client: TestClient, carte_locale: ModuleType
) -> None:
    chemin, entetes = _relayer(carte_locale, "GET", "/api/v1/carte/contexte?hubspot_deal_id=123")

    reponse = client.get(chemin, headers=entetes)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etude"] is None


def test_une_ecriture_relayee_est_signee_corps_compris(
    client: TestClient, carte_locale: ModuleType
) -> None:
    corps = json.dumps({"hubspot_deal_id": "123"}).encode()
    chemin, entetes = _relayer(carte_locale, "POST", "/api/v1/carte/phasage/lien-depot", corps)

    reponse = client.post(
        chemin, content=corps, headers=entetes | {"Content-Type": b"application/json"}
    )

    # La garde est passée : le refus vient du métier (aucune étude), pas de la signature.
    assert reponse.status_code == 404, reponse.text
    assert reponse.json()["error"]["code"] == "not_found"


def test_le_relais_ne_touche_pas_aux_routes_hors_carte(carte_locale: ModuleType) -> None:
    entetes = {"Host": "testserver"}
    preparer = carte_locale.preparateur(PORTAIL_HUBSPOT, SECRET_HUBSPOT)

    assert preparer("GET", "/api/health", entetes, None) == ("/api/health", entetes)


def test_les_mesures_resument_le_journal_par_route(
    carte_locale: ModuleType, tmp_path: Path
) -> None:
    """`carte-locale.sh mesures` : les relevés `carte.chronometrage`, le reste ignoré."""
    journal = tmp_path / "api.log"
    releves = [
        {"message": "carte.chronometrage", "route": "contexte", "etapes_ms": etapes}
        for etapes in (
            {"signature": 2.0, "noms": 300.0, "total": 400.0},
            {"signature": 4.0, "noms": 500.0, "total": 600.0},
            {"signature": 3.0, "masquee": "***", "total": 900.0},
        )
    ]
    lignes = [json.dumps(r) for r in releves] + ["pas du JSON", json.dumps({"message": "autre"})]
    journal.write_text("\n".join(lignes), encoding="utf-8")

    (_entete, contexte) = carte_locale.resumer_mesures(journal).splitlines()

    assert contexte.split()[:4] == ["contexte", "3", "600", "900"]
    assert contexte.endswith("noms 400, signature 3")


def test_les_mesures_d_un_journal_sans_releve(carte_locale: ModuleType, tmp_path: Path) -> None:
    journal = tmp_path / "api.log"
    journal.write_text("", encoding="utf-8")

    assert carte_locale.resumer_mesures(journal).startswith("Aucun relevé")
