"""Sonde de vivacité et garde de démarrage — DEP-01, NFR-01, NFR-02."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from app.auth.deps import mode_mock_actif
from app.core.config import check_startup_configuration, get_settings
from tests.aides import erreur


def test_dep01_sante_au_chemin_public(client: TestClient) -> None:
    """DEP-01 : `GET /api/health`, le chemin que lit la supervision (`EXPLOITATION.md` §1),
    répond 200 sans toucher ni base ni service externe.

    Sous `/api`, le seul préfixe que le proxy envoie à l'API : à un autre chemin, la sonde
    tombait sur l'admin. Sonde publique : elle ne dit rien d'autre que « vivant » — ni
    l'environnement, ni la version, qui n'aident qu'à cibler une attaque. Corps compact : la
    supervision attend le mot-clé `"status":"ok"` tel quel.
    """
    reponse = client.get("/api/health")

    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "application/json"
    assert reponse.text == '{"status":"ok"}'


def test_dep01_un_seul_chemin_de_sante(client: TestClient) -> None:
    """DEP-01 : ni `/health` à la racine, que le proxy ne route pas, ni sous `/api/v1` — la
    sonde n'a pas à connaître la version de l'API."""
    assert client.get("/health").status_code == 404
    assert client.get("/api/v1/health").status_code == 404


def test_entetes_de_securite_sur_chaque_reponse(client: TestClient) -> None:
    """`ARCHITECTURE.md` §7 : en-têtes de sécurité posés par le middleware le plus externe."""
    entetes = client.get("/api/health").headers

    assert entetes["X-Content-Type-Options"] == "nosniff"
    assert entetes["X-Frame-Options"] == "DENY"
    assert entetes["Referrer-Policy"] == "no-referrer"
    # Traefik ne pose pas HSTS : l'API le fait elle-même.
    assert entetes["Strict-Transport-Security"].startswith("max-age=31536000")


def test_correlation_id_reemis(client: TestClient) -> None:
    """NFR-08 : le `X-Request-ID` fourni est réémis tel quel."""
    reponse = client.get("/api/health", headers={"X-Request-ID": "correlation-de-test"})

    assert reponse.headers["X-Request-ID"] == "correlation-de-test"


def test_enveloppe_erreur_uniforme_sur_404_de_routage(client: TestClient) -> None:
    """`ARCHITECTURE.md` §3.3 : même un 404 de routage sort dans l'enveloppe standard."""
    reponse = client.get("/api/v1/chemin-inexistant")

    assert reponse.status_code == 404
    assert erreur(reponse)["code"] == "not_found"


def test_enveloppe_erreur_uniforme_sur_405(client: TestClient) -> None:
    """`ARCHITECTURE.md` §3.3 : une méthode non servie est une requête invalide, pas une
    erreur interne ; l'en-tête `Allow` dit les méthodes acceptées."""
    reponse = client.delete("/api/health")

    assert reponse.status_code == 405
    assert erreur(reponse)["code"] == "invalid_request"
    assert reponse.headers["Allow"] == "GET"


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
    """NFR-02 : le `lifespan` du client de session et la fixture `client` ont validé la
    configuration — l'application a servi la requête."""
    assert client.get("/api/health").status_code == 200


def test_un_corps_json_au_dela_de_1_mo_est_refuse(client: TestClient, entetes_manage) -> None:
    """Hors import de documents, le plafond est de 1 Mo : aucune route JSON n'accepte 25 Mo. Le
    refus vient d'un middleware global (admin et carte) et se lit sans jargon."""
    reponse = client.put(
        "/api/v1/parametres/documents.essai",
        content=b'{"valeur": "' + b"a" * (1024 * 1024) + b'"}',
        headers={**entetes_manage, "Content-Type": "application/json"},
    )

    assert reponse.status_code == 413
    corps = erreur(reponse)
    assert corps["code"] == "payload_too_large"
    assert corps["details"]["taille_max_octets"] == 1024 * 1024
    assert corps["message"] == "Les données envoyées dépassent la taille maximale autorisée (1 Mo)."


def test_l_import_de_documents_garde_son_plafond_de_25_mo(
    client: TestClient, entetes_manage
) -> None:
    """Un fichier de 2 Mo dépasse le plafond général mais pas celui de l'import (ADM-02)."""
    reponse = client.post(
        "/api/v1/documents",
        headers=entetes_manage,
        files={"fichier": ("gros.pdf", b"%PDF-" + b"0" * (2 * 1024 * 1024), "application/pdf")},
        data={"etude_id": "999999", "type_document_id": "1", "statut": "brouillon"},
    )

    # 404 : l'étude n'existe pas — la requête a donc passé le plafond de taille.
    assert reponse.status_code == 404, reponse.text
