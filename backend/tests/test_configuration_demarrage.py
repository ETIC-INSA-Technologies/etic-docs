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
    "ENCRYPTION_KEY": "e1" * 32,
    "ETIC_APP_CODE": "eticdocs",
    "ETIC_APP_SECRET": "secret-application-reel",
    "HUBSPOT_APP_SECRET": "secret-hubspot-reel",
    "HUBSPOT_PRIVATE_APP_TOKEN": "pat-reel",
    "HUBSPOT_PORTAL_ID": "8632125",
    "GOOGLE_SERVICE_ACCOUNT_JSON": '{"type": "service_account"}',
    "GOOGLE_SHARED_DRIVE_ID": "DRIVE-ETIC",
    "ADMIN_BASE_URL": "https://docs.etic-insa.com",
    "CORS_ORIGINS": "https://docs.etic-insa.com",
    "SIGNATURE_FOURNISSEUR": "liveconsent",
    "LIVECONSENT_USERNAME": "signature@etic-insa.com",
    "LIVECONSENT_DEVELOPER_KEY": "cle-developpeur-reelle",
    "LIVECONSENT_SECRET_KEY": "cle-secrete-reelle",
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
        pytest.param({"ENCRYPTION_KEY": ""}, "ENCRYPTION_KEY", id="cle_chiffrement_absente"),
        pytest.param(
            {"ENCRYPTION_KEY": "CHANGEME_ENCRYPTION_KEY"},
            "ENCRYPTION_KEY",
            id="cle_chiffrement_placeholder",
        ),
        pytest.param(
            {"ENCRYPTION_KEY": "z" * 64}, "ENCRYPTION_KEY", id="cle_chiffrement_non_hexadecimale"
        ),
        pytest.param(
            {"ENCRYPTION_KEY": "ab" * 16}, "ENCRYPTION_KEY", id="cle_chiffrement_trop_courte"
        ),
        pytest.param(
            {"SIGNATURE_FOURNISSEUR": "factice"},
            "SIGNATURE_FOURNISSEUR",
            id="signature_factice_hors_dev",
        ),
        pytest.param(
            {"LIVECONSENT_SECRET_KEY": ""}, "LIVECONSENT_SECRET_KEY", id="signature_sans_secret"
        ),
        pytest.param(
            {"LIVECONSENT_DEVELOPER_KEY": "CHANGEME_LIVECONSENT_DEVELOPER_KEY"},
            "LIVECONSENT_DEVELOPER_KEY",
            id="signature_cle_placeholder",
        ),
        pytest.param(
            {"LIVECONSENT_USERNAME": ""}, "LIVECONSENT_USERNAME", id="signature_sans_compte"
        ),
        pytest.param(
            {"LIVECONSENT_API_BASE": "http://api.liveconsent.com/LCSWS"},
            "LIVECONSENT_API_BASE",
            id="signature_en_clair",
        ),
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


def test_nfr02_sans_cle_de_chiffrement_le_refus_dit_comment_la_produire(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Audit S4 : la variable est nouvelle au déploiement — le refus dit quoi y mettre, et ce
    que coûte une clé neuve (sessions perdues, clé Claude à ressaisir)."""
    _appliquer(monkeypatch, ENCRYPTION_KEY="")

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    message = str(capture.value)
    assert "ENCRYPTION_KEY" in message
    assert "openssl rand -hex 32" in message
    assert "SESSION_SECRET" in message


@pytest.mark.parametrize("environnement", ["dev", "prod"])
def test_nfr02_cle_de_chiffrement_egale_au_secret_de_session_refusee(
    monkeypatch: pytest.MonkeyPatch, environnement: str
) -> None:
    """Audit S4 : signer et chiffrer avec le même secret, c'est ne pouvoir faire tourner l'un
    sans casser l'autre — refusé partout, comme ETIC Members refuse deux secrets de jetons
    identiques."""
    cle = "ab" * 32
    _appliquer(monkeypatch, APP_ENV=environnement, SESSION_SECRET=cle, ENCRYPTION_KEY=cle)

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    message = str(capture.value)
    assert "ENCRYPTION_KEY et SESSION_SECRET sont identiques" in message
    assert cle not in message


@pytest.mark.parametrize(
    ("remplacements", "variable"),
    [
        pytest.param({"ENCRYPTION_KEY": ""}, "ENCRYPTION_KEY", id="cle_chiffrement_absente"),
        pytest.param(
            {"ENCRYPTION_KEY": "CHANGEME_ENCRYPTION_KEY"},
            "ENCRYPTION_KEY",
            id="cle_chiffrement_placeholder",
        ),
        pytest.param({"SESSION_SECRET": ""}, "SESSION_SECRET", id="secret_absent"),
        pytest.param({"SESSION_SECRET": "court"}, "SESSION_SECRET", id="secret_trop_court"),
        pytest.param({"ETIC_APP_SECRET": ""}, "ETIC_APP_SECRET", id="identifiants_application"),
    ],
)
def test_nfr02_secrets_de_session_exiges_aussi_en_developpement(
    monkeypatch: pytest.MonkeyPatch, remplacements: dict[str, str], variable: str
) -> None:
    """La session de l'admin (`etic_auth`) ne se construit pas sans eux, mode `mock` compris :
    le poste de développement et la démo les fournissent (`.env.example`)."""
    _appliquer(
        monkeypatch,
        APP_ENV="dev",
        AUTH_MODE="mock",
        CORS_ORIGINS="http://localhost:5173",
        **remplacements,
    )

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    assert variable in str(capture.value)


def test_signature_factice_sans_identifiants_admise_en_developpement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """En `dev`, le double de signature suffit, sans aucun identifiant du prestataire."""
    _appliquer(
        monkeypatch,
        APP_ENV="dev",
        AUTH_MODE="mock",
        CORS_ORIGINS="http://localhost:5173",
        SIGNATURE_FOURNISSEUR="factice",
        LIVECONSENT_USERNAME="",
        LIVECONSENT_DEVELOPER_KEY="",
        LIVECONSENT_SECRET_KEY="",
    )

    check_startup_configuration(get_settings())


@pytest.mark.parametrize("valeur", [None, "aucun"], ids=["absente", "aucun"])
def test_signature_non_configuree_demarre_sans_envoi(
    monkeypatch: pytest.MonkeyPatch, valeur: str | None
) -> None:
    """Hors dev, sans fournisseur ni identifiants, la production démarre : l'envoi en signature
    est seulement désactivé — un push sur `main` ne doit pas attendre les variables LiveConsent."""
    _appliquer(
        monkeypatch,
        LIVECONSENT_USERNAME="",
        LIVECONSENT_DEVELOPER_KEY="",
        LIVECONSENT_SECRET_KEY="",
    )
    if valeur is None:
        monkeypatch.delenv("SIGNATURE_FOURNISSEUR")
    else:
        monkeypatch.setenv("SIGNATURE_FOURNISSEUR", valeur)
    get_settings.cache_clear()

    check_startup_configuration(get_settings())
    assert get_settings().signature_disponible is False


def test_signature_aucun_identifiant_dans_le_message_de_refus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le refus nomme la variable du prestataire, il ne cite pas la valeur des autres."""
    _appliquer(monkeypatch, LIVECONSENT_SECRET_KEY="")

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    assert "cle-developpeur-reelle" not in str(capture.value)


def test_slack_facultatif_un_jeton_de_bot_est_admis(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sans jeton, la production démarre sans canal Slack ; avec un jeton de bot, il est proposé."""
    _appliquer(monkeypatch)
    check_startup_configuration(get_settings())
    assert get_settings().slack_disponible is False

    _appliquer(monkeypatch, SLACK_BOT_TOKEN="xoxb-1-2-jeton-reel")
    check_startup_configuration(get_settings())
    assert get_settings().slack_disponible is True


@pytest.mark.parametrize(
    "jeton", ["CHANGEME_SLACK_BOT_TOKEN", "xoxp-jeton-utilisateur"], ids=["exemple", "utilisateur"]
)
def test_slack_jeton_d_exemple_ou_d_utilisateur_refuse(
    monkeypatch: pytest.MonkeyPatch, jeton: str
) -> None:
    _appliquer(monkeypatch, SLACK_BOT_TOKEN=jeton)

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    assert "SLACK_BOT_TOKEN" in str(capture.value)
    assert jeton not in str(capture.value)


def test_slack_un_jeton_d_utilisateur_pour_les_invitations_est_admis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _appliquer(
        monkeypatch, SLACK_BOT_TOKEN="xoxb-1-2-jeton-reel", SLACK_USER_TOKEN="xoxp-1-2-jeton-reel"
    )

    check_startup_configuration(get_settings())


@pytest.mark.parametrize(
    ("bot", "utilisateur"),
    [
        ("", "xoxp-1-2-jeton-reel"),
        ("xoxb-1-2-jeton-reel", "CHANGEME_SLACK_USER_TOKEN"),
        ("xoxb-1-2-jeton-reel", "xoxb-1-2-autre-bot"),
    ],
    ids=["sans-bot", "exemple", "bot"],
)
def test_slack_jeton_d_utilisateur_refuse(
    monkeypatch: pytest.MonkeyPatch, bot: str, utilisateur: str
) -> None:
    """Sans jeton de bot il ne sert à rien ; un jeton de bot n'inviterait pas les comptes
    invités."""
    _appliquer(monkeypatch, SLACK_BOT_TOKEN=bot, SLACK_USER_TOKEN=utilisateur)

    with pytest.raises(RuntimeError) as capture:
        check_startup_configuration(get_settings())

    assert "SLACK_USER_TOKEN" in str(capture.value)
    assert utilisateur not in str(capture.value)
