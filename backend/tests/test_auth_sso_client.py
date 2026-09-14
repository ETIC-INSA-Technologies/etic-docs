"""Client SSO d'ETIC Members — politique d'appel de `POST /sso/token` (`AUTHENTICATION.md` §3.3).

Le code d'autorisation est à **usage unique** : ETIC Members le brûle à la première tentative,
volontairement. Cet appel ne doit donc jamais être rejoué, quelle que soit la valeur
d'`EXTERNAL_MAX_RETRIES`.
"""

from __future__ import annotations

import logging

import httpx
import pytest
import respx

from app.auth.etic_members import (
    CHEMIN_INTROSPECT,
    CHEMIN_REVOKE,
    CHEMIN_TOKEN,
    EticMembersClient,
)
from app.core.config import get_settings
from app.core.errors import AppError
from app.integrations import base
from tests import HOTE_ETIC_MEMBERS

REDIRECT_URI = "https://docs.test/api/v1/auth/callback"
CODE_VERIFIER = "v" * 43


@pytest.fixture
def rejeu_actif(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rejeu **activé** : sans cela, le test passerait pour la mauvaise raison."""
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "3")
    get_settings.cache_clear()
    monkeypatch.setattr(base, "_ATTENTE_BASE", lambda _etat: 0.0)


@pytest.fixture
def route_token(respx_router: respx.MockRouter):
    return respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_TOKEN)


async def test_echange_de_code_pas_rejoue_apres_un_timeout(route_token, rejeu_actif) -> None:
    """Le cas qui compte : le code est consommé, puis la réponse se perd.

    Rejouer produirait un `invalid_grant` — ETIC Members a déjà brûlé le code — et ferait
    passer une panne de réseau pour un code invalide, en gaspillant au passage la seule
    chance qu'avait l'utilisateur. Une tentative, une seule ; c'est lui qui relance le flux.
    """
    route_token.mock(side_effect=httpx.ReadTimeout("délai dépassé"))

    with pytest.raises(AppError) as capture:
        await EticMembersClient().echanger_code(
            "code-a-usage-unique", REDIRECT_URI, code_verifier=CODE_VERIFIER
        )

    assert route_token.call_count == 1
    assert capture.value.code == "external_service_unavailable"


async def test_echange_de_code_pas_rejoue_sur_un_5xx(route_token, rejeu_actif) -> None:
    """Même règle sur un `503` : « rejouable » au sens HTTP ne veut pas dire idempotent."""
    route_token.mock(return_value=httpx.Response(503))

    with pytest.raises(AppError):
        await EticMembersClient().echanger_code(
            "code-a-usage-unique", REDIRECT_URI, code_verifier=CODE_VERIFIER
        )

    assert route_token.call_count == 1


async def test_introspection_reste_rejouee(respx_router: respx.MockRouter, rejeu_actif) -> None:
    """Contre-épreuve : l'introspection, elle, est idempotente et garde son rejeu.

    Sans cette contre-épreuve, désactiver le rejeu partout passerait les tests ci-dessus —
    au prix de déconnexions sur le moindre `503` passager, à chaque requête de chaque
    utilisateur.
    """
    route = respx_router.route(
        method="POST", host=HOTE_ETIC_MEMBERS, path="/api/ext/v1/sso/introspect"
    ).mock(
        side_effect=[
            httpx.Response(503),
            httpx.Response(200, json={"active": True, "member_id": "M-1"}),
        ]
    )

    introspection = await EticMembersClient().introspecter("jeton-de-test")

    assert introspection.active is True
    assert route.call_count == 2


# --- Traduction des erreurs amont (`AUTHENTICATION.md` §7) ----------------------------------


def _enveloppe(code: str, message: str = "…") -> dict:
    return {"error": {"code": code, "message": message}}


async def _echanger() -> None:
    await EticMembersClient().echanger_code("code", REDIRECT_URI, code_verifier=CODE_VERIFIER)


@pytest.fixture
def route_introspect(respx_router: respx.MockRouter):
    return respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_INTROSPECT)


async def test_invalid_grant_a_l_echange_relance_authorize(route_token) -> None:
    route_token.mock(return_value=httpx.Response(400, json=_enveloppe("invalid_grant")))

    with pytest.raises(AppError) as capture:
        await _echanger()

    assert capture.value.http_status == 401
    assert capture.value.details["action"] == "relancer_authorize"


async def test_invalid_request_a_l_introspection_ne_deconnecte_pas(route_introspect) -> None:
    """Jeton en query string : un bug d'ETIC Docs, pas une session à relancer."""
    route_introspect.mock(return_value=httpx.Response(400, json=_enveloppe("invalid_request")))

    with pytest.raises(AppError) as capture:
        await EticMembersClient().introspecter("jeton")

    assert capture.value.http_status == 502
    assert "action" not in capture.value.details


async def test_server_misconfigured_alerte_en_critical(route_introspect, caplog) -> None:
    route_introspect.mock(return_value=httpx.Response(500, json=_enveloppe("server_misconfigured")))

    with (
        caplog.at_level(logging.CRITICAL, logger="app.auth.etic_members"),
        pytest.raises(AppError) as capture,
    ):
        await EticMembersClient().introspecter("jeton")

    assert capture.value.http_status == 502
    assert capture.value.details["raison"] == "server_misconfigured"
    assert any(r.levelno == logging.CRITICAL for r in caplog.records)


@pytest.mark.parametrize(
    "enveloppe",
    [
        _enveloppe("member_disabled", "Compte désactivé."),
        # ETIC Members antérieur à 2.0.0 : code commun, seul le message distinguait.
        _enveloppe("forbidden", "Compte désactivé."),
    ],
    ids=["contrat-2.0", "compat-1.x"],
)
async def test_membre_desactive_a_l_echange(route_token, enveloppe) -> None:
    route_token.mock(return_value=httpx.Response(403, json=enveloppe))

    with pytest.raises(AppError) as capture:
        await _echanger()

    assert capture.value.http_status == 403
    assert capture.value.details["raison"] == "member_disabled"


@pytest.mark.parametrize(
    ("statut", "enveloppe"),
    [
        (403, _enveloppe("application_revoked", "Application révoquée.")),
        (403, _enveloppe("forbidden", "Application révoquée.")),
        (401, _enveloppe("unauthenticated", "Identifiants d'application invalides.")),
    ],
    ids=["application-revoquee", "application-revoquee-1x", "identifiants-invalides"],
)
async def test_refus_d_application_a_l_echange_est_une_configuration(
    route_token, caplog, statut, enveloppe
) -> None:
    route_token.mock(return_value=httpx.Response(statut, json=enveloppe))

    with (
        caplog.at_level(logging.CRITICAL, logger="app.auth.etic_members"),
        pytest.raises(AppError) as capture,
    ):
        await _echanger()

    assert capture.value.http_status == 502
    assert any(r.levelno == logging.CRITICAL for r in caplog.records)


@pytest.mark.parametrize(
    "enveloppe",
    [_enveloppe("member_disabled", "Compte désactivé."), _enveloppe("application_revoked")],
    ids=["member-disabled", "application-revoked"],
)
async def test_403_hors_echange_vise_toujours_l_application(route_introspect, enveloppe) -> None:
    route_introspect.mock(return_value=httpx.Response(403, json=enveloppe))

    with pytest.raises(AppError) as capture:
        await EticMembersClient().introspecter("jeton")

    assert capture.value.http_status == 502


@pytest.mark.parametrize("chemin", [CHEMIN_TOKEN, CHEMIN_REVOKE])
async def test_invalid_request_sur_token_et_revoke_ne_relance_pas(
    respx_router: respx.MockRouter, chemin: str
) -> None:
    """`invalid_request` couvre toutes les routes `/sso/*` : jamais un `relancer_authorize`."""
    respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=chemin).mock(
        return_value=httpx.Response(400, json=_enveloppe("invalid_request"))
    )
    appel = _echanger() if chemin == CHEMIN_TOKEN else EticMembersClient().revoquer("refresh")

    with pytest.raises(AppError) as capture:
        await appel

    assert capture.value.http_status == 502
    assert "action" not in capture.value.details


async def test_rate_limited_sort_en_service_indisponible(route_introspect) -> None:
    route_introspect.mock(
        return_value=httpx.Response(
            429, headers={"Retry-After": "0"}, json=_enveloppe("rate_limited")
        )
    )

    with pytest.raises(AppError) as capture:
        await EticMembersClient().introspecter("jeton")

    assert capture.value.code == "external_service_unavailable"
    assert "action" not in capture.value.details
