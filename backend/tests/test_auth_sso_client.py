"""Client SSO d'ETIC Members — politique d'appel de `POST /sso/token` (`AUTHENTICATION.md` §3.3).

Le code d'autorisation est à **usage unique** : ETIC Members le brûle à la première tentative,
volontairement. Cet appel ne doit donc jamais être rejoué, quelle que soit la valeur
d'`EXTERNAL_MAX_RETRIES`.
"""

from __future__ import annotations

import httpx
import pytest
import respx

from app.auth.etic_members import CHEMIN_TOKEN, EticMembersClient
from app.core.config import get_settings
from app.core.errors import AppError
from app.integrations import base
from tests import HOTE_ETIC_MEMBERS

REDIRECT_URI = "https://docs.test/api/v1/auth/callback"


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
        await EticMembersClient().echanger_code("code-a-usage-unique", REDIRECT_URI)

    assert route_token.call_count == 1
    assert capture.value.code == "external_service_unavailable"


async def test_echange_de_code_pas_rejoue_sur_un_5xx(route_token, rejeu_actif) -> None:
    """Même règle sur un `503` : « rejouable » au sens HTTP ne veut pas dire idempotent."""
    route_token.mock(return_value=httpx.Response(503))

    with pytest.raises(AppError):
        await EticMembersClient().echanger_code("code-a-usage-unique", REDIRECT_URI)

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
