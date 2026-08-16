"""Sonde de vivacité et garde de démarrage — DEP-01, NFR-01, NFR-02."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from app.auth.deps import mode_mock_actif
from app.core.config import check_startup_configuration, get_settings
from tests.aides import erreur


def test_dep01_health_repond_200(client: TestClient) -> None:
    """DEP-01 : `GET /health` répond 200 sans toucher ni base ni service externe."""
    reponse = client.get("/health")

    assert reponse.status_code == 200
    charge = reponse.json()
    assert charge["status"] == "ok"
    assert charge["env"] == "dev"
    assert charge["version"]


def test_dep01_health_hors_prefixe_de_version(client: TestClient) -> None:
    """DEP-01 : la sonde vit à la racine — elle n'a pas à connaître la version de l'API."""
    assert client.get("/api/v1/health").status_code == 404


def test_entetes_de_securite_sur_chaque_reponse(client: TestClient) -> None:
    """`ARCHITECTURE.md` §7 : en-têtes de sécurité posés par le middleware le plus externe."""
    entetes = client.get("/health").headers

    assert entetes["X-Content-Type-Options"] == "nosniff"
    assert entetes["X-Frame-Options"] == "DENY"
    assert entetes["Referrer-Policy"] == "no-referrer"


def test_correlation_id_reemis(client: TestClient) -> None:
    """NFR-08 : le `X-Request-ID` fourni est réémis tel quel."""
    reponse = client.get("/health", headers={"X-Request-ID": "correlation-de-test"})

    assert reponse.headers["X-Request-ID"] == "correlation-de-test"


def test_enveloppe_erreur_uniforme_sur_404_de_routage(client: TestClient) -> None:
    """`ARCHITECTURE.md` §3.3 : même un 404 de routage sort dans l'enveloppe standard."""
    reponse = client.get("/api/v1/chemin-inexistant")

    assert reponse.status_code == 404
    assert erreur(reponse)["code"] == "not_found"


def test_nfr01_auth_mode_mock_refuse_en_production(monkeypatch: pytest.MonkeyPatch) -> None:
    """NFR-01 : `AUTH_MODE=mock` combiné à `APP_ENV=prod` est refusé au démarrage."""
    monkeypatch.setenv("APP_ENV", "prod")
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match="AUTH_MODE"):
        check_startup_configuration(get_settings())


def test_nfr01_mode_mock_actif_leve_en_production(monkeypatch: pytest.MonkeyPatch) -> None:
    """NFR-01 : second verrou — `mode_mock_actif()` refuse la production, garde ou non."""
    monkeypatch.setenv("APP_ENV", "prod")
    get_settings.cache_clear()

    with pytest.raises(RuntimeError, match="APP_ENV=prod"):
        mode_mock_actif()


def test_nfr02_configuration_de_la_suite_valide(client: TestClient) -> None:
    """NFR-02 : le `lifespan` du client a déjà validé la configuration — il a servi la requête."""
    assert client.get("/health").status_code == 200
