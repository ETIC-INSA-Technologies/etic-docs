"""Refus de démarrage sur configuration invalide — NFR-02 (et NFR-01).

`check_startup_configuration` collecte **tous** les problèmes et refuse de démarrer avec un
message explicite. Seul `AUTH_MODE` était couvert : le reste — secrets absents, placeholders
laissés en place, SQLite hors dev, secret de session trop court, CORS ouvert en production —
ne l'était pas, alors que c'est exactement ce qui casse un déploiement.

Chaque cas vérifie deux choses : que le démarrage est **refusé**, et que le message **nomme
la variable** à corriger. Un refus qui ne dit pas quoi corriger fait perdre autant de temps
qu'un démarrage silencieusement dégradé.
"""

from __future__ import annotations

import pytest

from app.core.config import check_startup_configuration, get_settings

#: Environnement d'un déploiement de production valide — chaque test n'en casse qu'une pièce.
PROD_VALIDE: dict[str, str] = {
    "APP_ENV": "prod",
    "AUTH_MODE": "etic_members",
    "DATABASE_URL": "postgresql+psycopg://eticdocs:motdepasse@db:5432/eticdocs",
    "SESSION_SECRET": "s" * 48,
    "ETIC_APP_CODE": "eticdocs",
    "ETIC_APP_SECRET": "secret-application-reel",
    "HUBSPOT_APP_SECRET": "secret-hubspot-reel",
    "HUBSPOT_PRIVATE_APP_TOKEN": "pat-reel",
    "HUBSPOT_PORTAL_ID": "8632125",
    "GOOGLE_SERVICE_ACCOUNT_JSON": '{"type": "service_account"}',
    "GOOGLE_SHARED_DRIVE_ID": "DRIVE-ETIC",
    "ADMIN_BASE_URL": "https://docs.etic-insa.com",
    "CORS_ORIGINS": "https://docs.etic-insa.com",
}


def _appliquer(monkeypatch: pytest.MonkeyPatch, **remplacements: str) -> None:
    for cle, valeur in {**PROD_VALIDE, **remplacements}.items():
        monkeypatch.setenv(cle, valeur)
    get_settings.cache_clear()


def test_nfr02_une_configuration_de_production_complete_demarre(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garde-fou du fichier : sans ce cas, les suivants pourraient passer pour de mauvaises
    raisons (une variable oubliée dans `PROD_VALIDE` masquerait le défaut testé)."""
    _appliquer(monkeypatch)

    check_startup_configuration(get_settings())


@pytest.mark.parametrize(
    ("remplacements", "variable"),
    [
        pytest.param({"SESSION_SECRET": ""}, "SESSION_SECRET", id="secret_absent"),
        pytest.param(
            {"SESSION_SECRET": "CHANGEME_session_secret"},
            "SESSION_SECRET",
            id="placeholder_du_depot",
        ),
        pytest.param({"SESSION_SECRET": "court"}, "SESSION_SECRET", id="secret_trop_court"),
        pytest.param({"HUBSPOT_APP_SECRET": ""}, "HUBSPOT_APP_SECRET", id="signature_carte"),
        pytest.param({"ETIC_APP_SECRET": ""}, "ETIC_APP_SECRET", id="identifiants_application"),
        pytest.param({"HUBSPOT_PORTAL_ID": ""}, "HUBSPOT_PORTAL_ID", id="portail_absent"),
        pytest.param(
            {"HUBSPOT_PORTAL_ID": "CHANGEME_HUBSPOT_PORTAL_ID"},
            "HUBSPOT_PORTAL_ID",
            id="portail_placeholder",
        ),
        pytest.param(
            {"DATABASE_URL": "sqlite:///./eticdocs.db"}, "DATABASE_URL", id="sqlite_hors_dev"
        ),
        pytest.param({"CORS_ORIGINS": ""}, "CORS_ORIGINS", id="cors_vide_en_production"),
        pytest.param(
            {"CORS_ORIGINS": "http://localhost:5173"}, "CORS_ORIGINS", id="cors_origine_locale"
        ),
        pytest.param(
            {"CORS_ORIGINS": "http://docs.etic-insa.com"}, "CORS_ORIGINS", id="cors_en_clair"
        ),
        pytest.param(
            {"ADMIN_BASE_URL": "http://docs.etic-insa.com"}, "ADMIN_BASE_URL", id="admin_en_clair"
        ),
        pytest.param({"AUTH_MODE": "mock"}, "AUTH_MODE", id="contournement_auth"),
    ],
)
def test_nfr02_le_demarrage_est_refuse_en_nommant_la_variable(
    monkeypatch: pytest.MonkeyPatch, remplacements: dict[str, str], variable: str
) -> None:
    """NFR-02 : refus explicite, citant la variable — pas un « healthy » trompeur."""
    _appliquer(monkeypatch, **remplacements)

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    assert variable in str(capture.value)


def test_nfr02_tous_les_problemes_sont_signales_en_une_fois(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Corriger un déploiement variable par variable, redémarrage après redémarrage, est une
    perte de temps évitable : le message les liste tous."""
    _appliquer(monkeypatch, SESSION_SECRET="", HUBSPOT_APP_SECRET="", CORS_ORIGINS="")

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    message = str(capture.value)
    assert "SESSION_SECRET" in message
    assert "HUBSPOT_APP_SECRET" in message
    assert "CORS_ORIGINS" in message


def test_nfr02_aucun_secret_n_apparait_dans_le_message_de_refus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le message part dans les journaux de démarrage : il nomme, il ne cite pas."""
    _appliquer(monkeypatch, SESSION_SECRET="court")

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    assert "court" not in str(capture.value).replace("trop court", "")


@pytest.mark.parametrize("environnement", ["staging", "prod"])
def test_nfr01_mode_mock_refuse_hors_developpement(
    monkeypatch: pytest.MonkeyPatch, environnement: str
) -> None:
    """NFR-01 : `AUTH_MODE=mock` n'est admis qu'en `dev` — la suite de tests tourne en `dev`.

    Une recette exposée (`staging`) en mode `mock` donnerait `manage` à quiconque envoie les
    en-têtes de simulation : le refus ne peut pas se limiter à la production.
    """
    _appliquer(monkeypatch, APP_ENV=environnement, AUTH_MODE="mock")

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    assert "AUTH_MODE" in str(capture.value)
    assert f"APP_ENV={environnement}" in str(capture.value)


def test_nfr01_mode_mock_admis_en_developpement(monkeypatch: pytest.MonkeyPatch) -> None:
    """NFR-01 : en `dev`, le mode `mock` reste disponible (tests, vérification locale)."""
    _appliquer(monkeypatch, APP_ENV="dev", AUTH_MODE="mock", CORS_ORIGINS="http://localhost:5173")

    check_startup_configuration(get_settings())


def test_auth03_portail_hubspot_exige_en_staging(monkeypatch: pytest.MonkeyPatch) -> None:
    """AUTH-03 : `staging` n'est pas `dev` — une recette sans portail attendu accepterait la
    carte de n'importe quel portail où l'app serait installée."""
    _appliquer(monkeypatch, APP_ENV="staging", HUBSPOT_PORTAL_ID="")

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    assert "HUBSPOT_PORTAL_ID" in str(capture.value)


def test_auth03_portail_hubspot_facultatif_en_developpement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """En `dev`, l'absence du portail ne bloque pas le démarrage : la carte, elle, échoue
    bruyamment à la première requête (`hubspot_signature._verifier_portail`)."""
    _appliquer(
        monkeypatch,
        APP_ENV="dev",
        AUTH_MODE="mock",
        CORS_ORIGINS="http://localhost:5173",
        HUBSPOT_PORTAL_ID="",
    )

    check_startup_configuration(get_settings())
