"""Socle des appels sortants — NFR-06, NFR-07, INT-01, INT-02 (`ARCHITECTURE.md` §6).

Tout est mocké **au niveau HTTP** (`respx`) : ces tests couvrent donc réellement la politique
de rejeu, les timeouts et la traduction des défaillances, et non un double qui les
court-circuiterait.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from types import SimpleNamespace

import httpx
import pytest
import respx

from app.core.config import get_settings
from app.integrations import base
from app.integrations.base import (
    IntegrationError,
    appeler_json,
    client_http,
    max_retries_externe,
    timeout_externe,
    traduire_en_app_error,
)
from app.integrations.hubspot import HubSpotClient
from tests import BASE_HUBSPOT, HOTE_HUBSPOT

CHEMIN = "/essai"
SERVICE = "essai"


@pytest.fixture
def regler_rejeu(monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
    """Fixe `EXTERNAL_MAX_RETRIES` et neutralise le backoff — un test ne dort pas."""

    def _regler(nombre: int) -> None:
        monkeypatch.setenv("EXTERNAL_MAX_RETRIES", str(nombre))
        get_settings.cache_clear()
        monkeypatch.setattr(base, "_ATTENTE_BASE", lambda _etat: 0.0)

    return _regler


@pytest.fixture
def route(respx_router: respx.MockRouter):
    """Route unique interceptée, sur laquelle on compte les tentatives."""
    return respx_router.route(method="GET", host=HOTE_HUBSPOT, path=CHEMIN)


async def _appeler(service: str = SERVICE) -> object:
    async with client_http(BASE_HUBSPOT) as http:
        return await appeler_json(http, "GET", CHEMIN, service=service)


# --- NFR-07 : timeout ---------------------------------------------------------------------


def test_cache_court_evince_les_entrees_expirees(monkeypatch: pytest.MonkeyPatch) -> None:
    cache: base.CacheCourt[int] = base.CacheCourt(taille_max=2)
    cache.ecrire("vieille", 1, ttl=1)
    cache.ecrire("recente", 2, ttl=30)
    horloge = time.monotonic() + 5
    monkeypatch.setattr("app.integrations.base.time.monotonic", lambda: horloge)

    cache.ecrire("nouvelle", 3, ttl=30)

    assert cache.lire("vieille") is None
    assert cache.lire("recente") == 2


def test_cache_court_borne() -> None:
    cache: base.CacheCourt[int] = base.CacheCourt(taille_max=3)
    for i in range(10):
        cache.ecrire(str(i), i, ttl=30)
    assert len(cache) <= 3
    assert cache.lire("9") == 9


def test_les_clients_partagent_un_seul_contexte_tls() -> None:
    """Le magasin de certificats se charge une fois par processus, pas à chaque client.

    Le recharger coûte ~12 ms de CPU : à chaque requête qui ouvre un client, et, dans la suite,
    à chaque test qui ouvre une nouvelle boucle d'événements (plus d'un quart de sa durée).
    """
    premier, second = client_http(BASE_HUBSPOT), client_http("https://autre.test")

    contextes = {id(http._transport._pool._ssl_context) for http in (premier, second)}
    assert contextes == {id(base.contexte_tls())}


def test_nfr07_timeout_toujours_pose() -> None:
    """NFR-07 : aucun appel externe sans timeout — il n'est pas optionnel."""
    http = client_http(BASE_HUBSPOT)

    assert timeout_externe() == 2.0
    assert http.timeout.connect == 2.0
    assert http.timeout.read == 2.0
    assert http.timeout.write == 2.0
    assert http.timeout.pool == 2.0


def test_nfr07_timeout_lu_depuis_la_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """NFR-07 : le délai vient d'`EXTERNAL_TIMEOUT_SECONDS`, pas d'une constante enfouie."""
    monkeypatch.setenv("EXTERNAL_TIMEOUT_SECONDS", "7.5")
    get_settings.cache_clear()

    assert timeout_externe() == 7.5
    assert client_http(BASE_HUBSPOT).timeout.read == 7.5


def test_nfr07_nombre_de_tentatives_lu_depuis_la_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NFR-07 : `EXTERNAL_MAX_RETRIES` borne le rejeu ; une valeur négative ne le déborde pas."""
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "3")
    get_settings.cache_clear()

    assert max_retries_externe() == 3


# --- NFR-07 : rejeu sur 5xx et 429, jamais sur 4xx -------------------------------------------


@pytest.mark.parametrize("statut", [429, 500, 502, 503, 504, 408])
async def test_nfr07_rejeu_sur_5xx_et_429(route, regler_rejeu, statut: int) -> None:
    """NFR-07 : surcharge et panne transitoire méritent une nouvelle tentative."""
    regler_rejeu(2)
    route.mock(side_effect=[httpx.Response(statut), httpx.Response(200, json={"ok": True})])

    assert await _appeler() == {"ok": True}
    assert route.call_count == 2


async def test_nfr07_rejeu_borne_par_la_configuration(route, regler_rejeu) -> None:
    """NFR-07 : le rejeu est **borné** — 1 tentative + `EXTERNAL_MAX_RETRIES`."""
    regler_rejeu(2)
    route.mock(return_value=httpx.Response(503))

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert route.call_count == 3
    assert capture.value.code == "http_503"
    assert capture.value.service == SERVICE


async def test_nfr07_une_configuration_cassee_n_est_pas_rejouee(route, regler_rejeu) -> None:
    """Un `5xx` `server_misconfigured` d'ETIC Members ne guérit pas en le répétant : une seule
    tentative, comme le transport d'`etic_auth`, plutôt que le budget usé avant le même `502`."""
    regler_rejeu(2)
    enveloppe = {"error": {"code": "server_misconfigured", "message": "Secret absent."}}
    route.mock(return_value=httpx.Response(500, json=enveloppe))

    with pytest.raises(IntegrationError) as capture:
        await _appeler(base.SERVICE_ANNUAIRE)

    assert route.call_count == 1
    assert (capture.value.code, capture.value.status) == ("server_misconfigured", 500)

    # Ailleurs, ce code n'a pas ce sens : le `5xx` reste rejoué.
    with pytest.raises(IntegrationError):
        await _appeler()
    assert route.call_count == 4


@pytest.mark.parametrize("statut", [401, 403, 404])
async def test_nfr07_annuaire_4xx_sans_enveloppe_rejoue_comme_une_panne(
    route, regler_rejeu, statut: int
) -> None:
    """Un `4xx` sans l'enveloppe d'ETIC Members vient d'un intermédiaire (routeur en
    redéploiement) : rejoué, puis rendu sans statut, pour qu'aucun appelant ne le lise comme un
    membre inconnu ou un refus de configuration. Ailleurs, un `4xx` reste un refus net."""
    regler_rejeu(2)
    route.mock(return_value=httpx.Response(statut, text="Not Found"))

    with pytest.raises(IntegrationError) as capture:
        await _appeler(base.SERVICE_ANNUAIRE)

    assert route.call_count == 3
    assert (capture.value.code, capture.value.status) == (f"http_{statut}", None)

    with pytest.raises(IntegrationError) as capture:
        await _appeler()
    assert route.call_count == 4
    assert capture.value.status == statut


async def test_nfr07_annuaire_4xx_sans_enveloppe_puis_reponse(route, regler_rejeu) -> None:
    """Le routeur rend la main : la tentative suivante aboutit."""
    regler_rejeu(2)
    route.mock(side_effect=[httpx.Response(404), httpx.Response(200, json={"ok": True})])

    assert await _appeler(base.SERVICE_ANNUAIRE) == {"ok": True}
    assert route.call_count == 2


async def test_nfr07_annuaire_4xx_d_etic_members_jamais_rejoue(route, regler_rejeu) -> None:
    """Un `4xx` enveloppé est un refus d'ETIC Members : une tentative, statut conservé."""
    regler_rejeu(2)
    enveloppe = {"error": {"code": "not_found", "message": "Membre inconnu."}}
    route.mock(return_value=httpx.Response(404, json=enveloppe))

    with pytest.raises(IntegrationError) as capture:
        await _appeler(base.SERVICE_ANNUAIRE)

    assert route.call_count == 1
    assert (capture.value.code, capture.value.status) == ("not_found", 404)


async def test_nfr07_appel_non_idempotent_jamais_rejoue(route, regler_rejeu) -> None:
    """NFR-07 : `rejouable=False` ⇒ une seule tentative, même sur un `5xx` rejouable.

    Un appel qui a déjà consommé quelque chose côté serveur ne se rejoue pas : la seconde
    tentative ne pourrait qu'échouer autrement, en masquant la vraie cause.
    """
    regler_rejeu(3)
    route.mock(return_value=httpx.Response(503))

    async with client_http(BASE_HUBSPOT) as http:
        with pytest.raises(IntegrationError):
            await appeler_json(http, "GET", CHEMIN, service=SERVICE, rejouable=False)

    assert route.call_count == 1


async def test_nfr07_appel_non_idempotent_pas_rejoue_sur_timeout(route, regler_rejeu) -> None:
    """Le cas qui compte vraiment : un timeout **après** que le serveur a agi."""
    regler_rejeu(3)
    route.mock(side_effect=httpx.ReadTimeout("délai dépassé"))

    async with client_http(BASE_HUBSPOT) as http:
        with pytest.raises(IntegrationError):
            await appeler_json(http, "GET", CHEMIN, service=SERVICE, rejouable=False)

    assert route.call_count == 1


async def test_nfr07_retry_after_respecte(route, regler_rejeu) -> None:
    """NFR-07 : `Retry-After` est une instruction du tiers — elle est lue, pas ignorée."""
    regler_rejeu(1)
    route.mock(
        side_effect=[
            httpx.Response(429, headers={"Retry-After": "0"}),
            httpx.Response(200, json={"ok": True}),
        ]
    )

    assert await _appeler() == {"ok": True}
    assert route.call_count == 2


def _delais_lus(route: respx.Route) -> list[float]:
    """Délai de lecture porté par chaque tentative interceptée."""
    return [appel.request.extensions["timeout"]["read"] for appel in route.calls]


async def test_nfr07_le_budget_borne_chaque_tentative(
    route, regler_rejeu, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Une tentative lente n'excède pas le budget : la suivante n'a que ce qu'il en reste.

    Sans cela, une tentative lancée sous budget durait encore tout `EXTERNAL_TIMEOUT_SECONDS`,
    bien après l'abandon du navigateur ou de la carte.
    """
    monkeypatch.setenv("EXTERNAL_TIMEOUT_SECONDS", "30")
    regler_rejeu(1)
    lenteur = 0.3
    delais: list[float] = []
    # Horloge factice, propre au module : la lenteur s'y ajoute sans attente réelle.
    horloge = [time.monotonic()]
    monkeypatch.setattr(base, "time", SimpleNamespace(monotonic=lambda: horloge[0]))

    def _repondre(requete: httpx.Request) -> httpx.Response:
        delais.append(requete.extensions["timeout"]["read"])
        if len(delais) == 1:
            horloge[0] += lenteur
            raise httpx.ReadTimeout("délai dépassé", request=requete)
        return httpx.Response(200, json={"ok": True})

    route.mock(side_effect=_repondre)

    async with client_http(BASE_HUBSPOT) as http:
        reponse = await appeler_json(http, "GET", CHEMIN, service=SERVICE, budget_secondes=2.0)

    assert reponse == {"ok": True}
    premier, second = delais
    assert premier == pytest.approx(2.0, abs=0.1)
    # Tolérance d'arrondi : l'horloge factice part de `time.monotonic()`, dont la grandeur (le
    # temps depuis le démarrage du poste) dégrade la précision de `horloge + lenteur - horloge`.
    assert second <= 2.0 - lenteur + 1e-9


async def test_nfr07_un_timeout_impose_par_l_appelant_echappe_au_budget(
    route, regler_rejeu
) -> None:
    """Un transfert de fichier garde le délai qu'il impose, budget ou non."""
    regler_rejeu(0)
    route.mock(return_value=httpx.Response(200, json={"ok": True}))

    async with client_http(BASE_HUBSPOT) as http:
        await appeler_json(http, "GET", CHEMIN, service=SERVICE, budget_secondes=2.0, timeout=30.0)

    assert _delais_lus(route) == [30.0]


async def test_nfr07_une_lecture_hubspot_n_attend_pas_plus_que_le_budget(
    respx_router: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La carte abandonne à 15 s : une lecture HubSpot ne vaut jamais plus que son budget."""
    monkeypatch.setenv("EXTERNAL_TIMEOUT_SECONDS", "30")
    get_settings.cache_clear()
    route = respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-1"
    ).mock(return_value=httpx.Response(200, json={"id": "DEAL-1", "properties": {}}))

    await HubSpotClient().transaction("DEAL-1")

    assert _delais_lus(route)[0] == pytest.approx(base.BUDGET_APPEL_INTERACTIF_SECONDES, abs=0.1)


@pytest.mark.parametrize(
    ("statut", "code"),
    [
        (400, "bad_request"),
        (401, "unauthorized"),
        (403, "forbidden"),
        (404, "not_found"),
        (409, "conflict"),
        (422, "unprocessable_entity"),
    ],
)
async def test_nfr07_jamais_de_rejeu_sur_4xx(route, regler_rejeu, statut: int, code: str) -> None:
    """NFR-07 : une erreur de contrat ne guérit pas en la répétant — une seule tentative."""
    regler_rejeu(2)
    route.mock(return_value=httpx.Response(statut))

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert route.call_count == 1
    assert capture.value.code == code
    assert capture.value.status == statut


async def test_code_d_erreur_amont_lu_dans_l_enveloppe(route, regler_rejeu) -> None:
    """Un `4xx` dans l'enveloppe `{"error": {code, message, details}}` porte **son** code.

    C'est sur `error.code` que les appelants décident (`invalid_grant` ≠ `invalid_request`,
    tous deux `400`) ; le message et les détails restent sur l'exception, pas dans les logs.
    """
    regler_rejeu(0)
    route.mock(
        return_value=httpx.Response(
            409,
            json={
                "error": {
                    "code": "conflict",
                    "message": "Cet identifiant HubSpot est déjà attribué à un autre membre.",
                    "details": {"reason": "hubspot_id_taken"},
                }
            },
        )
    )

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert capture.value.code == "conflict"
    assert capture.value.details == {"reason": "hubspot_id_taken"}
    assert capture.value.message_amont is not None


@pytest.mark.parametrize(
    "corps",
    [{"error": {"code": 404, "message": "Google"}}, {"status": "error"}, ["liste"]],
    ids=["code-entier", "sans-enveloppe", "pas-un-objet"],
)
async def test_code_derive_du_statut_hors_enveloppe(route, regler_rejeu, corps) -> None:
    """Hors enveloppe textuelle (Google, HubSpot…), le code reste dérivé du statut."""
    regler_rejeu(0)
    route.mock(return_value=httpx.Response(404, json=corps))

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert capture.value.code == "not_found"


async def test_le_message_et_la_categorie_d_une_erreur_hubspot_restent_sur_l_exception(
    route, regler_rejeu
) -> None:
    """L'erreur de HubSpot garde son message et sa catégorie (un scope manquant se lit), et son
    code reste dérivé du statut."""
    regler_rejeu(0)
    corps = {"status": "error", "message": "Scopes manquants.", "category": "MISSING_SCOPES"}
    route.mock(return_value=httpx.Response(403, json=corps))

    with pytest.raises(IntegrationError) as capture:
        await _appeler(base.SERVICE_HUBSPOT)

    assert capture.value.code == "forbidden"
    assert capture.value.message_amont == "Scopes manquants."
    assert capture.value.details == {"category": "MISSING_SCOPES"}


async def test_l_enveloppe_de_hubspot_n_est_lue_que_pour_hubspot(route, regler_rejeu) -> None:
    """Un autre service qui servirait le même corps garde la seule lecture de `{"error": …}` :
    ni message ni catégorie repris d'une forme qui n'est pas son contrat."""
    regler_rejeu(0)
    corps = {"status": "error", "message": "Scopes manquants.", "category": "MISSING_SCOPES"}
    route.mock(return_value=httpx.Response(403, json=corps))

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert capture.value.code == "forbidden"
    assert capture.value.message_amont is None
    assert capture.value.details == {}


async def test_nfr07_rejeu_sur_timeout(route, regler_rejeu) -> None:
    """NFR-07 : un timeout est rejoué, puis remonte en `IntegrationError(code="timeout")`."""
    regler_rejeu(2)
    route.mock(side_effect=httpx.ReadTimeout("delai depasse"))

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert route.call_count == 3
    assert capture.value.code == "timeout"


async def test_nfr07_rejeu_sur_erreur_reseau(route, regler_rejeu) -> None:
    """NFR-07 : DNS, TLS, connexion coupée — transitoires dans la majorité des cas."""
    regler_rejeu(1)
    route.mock(side_effect=httpx.ConnectError("hote injoignable"))

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert route.call_count == 2
    assert capture.value.code == "network_error"


async def test_nfr07_aucun_rejeu_quand_la_configuration_l_interdit(route, regler_rejeu) -> None:
    """NFR-07 : `EXTERNAL_MAX_RETRIES=0` signifie bien « une seule tentative »."""
    regler_rejeu(0)
    route.mock(return_value=httpx.Response(500))

    with pytest.raises(IntegrationError):
        await _appeler()

    assert route.call_count == 1


# --- NFR-06 : état dégradé lisible ----------------------------------------------------------


async def test_nfr06_defaillance_traduite_en_502_sans_fuite(route, regler_rejeu) -> None:
    """NFR-06 : ni jeton, ni URL, ni corps du tiers dans l'erreur exposée — service et code."""
    regler_rejeu(0)
    route.mock(
        return_value=httpx.Response(500, json={"trace": "secret interne", "token": "sk-123"})
    )

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    erreur_api = traduire_en_app_error(capture.value)

    assert erreur_api.code == "external_service_unavailable"
    assert erreur_api.http_status == 502
    assert erreur_api.details == {
        "service": SERVICE,
        "raison": "http_500",
        "service_libelle": SERVICE,
        "statut_service": 500,
    }
    assert "sk-123" not in erreur_api.message
    assert "secret interne" not in str(erreur_api.details)


@pytest.mark.parametrize(
    ("reponse", "motif"),
    [
        pytest.param(
            httpx.Response(422, json={"message": "Champ inconnu", "token": "sk-123"}),
            "Champ inconnu",
            id="json",
        ),
        pytest.param(
            httpx.Response(400, text="Bad recipient a.b@c.fr see /x?cle=s3cr3t"),
            "Bad recipient a.b@c.fr see /x?cle=***",
            id="texte",
        ),
        pytest.param(httpx.Response(400, text="<html>Bad Request</html>"), None, id="html"),
    ],
)
async def test_un_refus_garde_le_motif_du_service(route, reponse, motif, caplog) -> None:
    """Le motif d'un refus suit l'erreur — logs, détails exposés, message — nettoyé ; un refus
    se dit refus, jamais « ne répond pas »."""
    route.mock(return_value=reponse)

    with caplog.at_level(logging.WARNING), pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert capture.value.motif == motif
    erreur_api = traduire_en_app_error(capture.value)
    assert erreur_api.details.get("motif_service") == motif
    assert erreur_api.details["statut_service"] == reponse.status_code
    assert "a refusé la demande" in erreur_api.message
    assert "ne répond pas" not in erreur_api.message
    assert "sk-123" not in caplog.text
    assert "s3cr3t" not in caplog.text
    if motif:
        assert motif in erreur_api.message
        assert any(getattr(r, "motif_amont", None) == motif for r in caplog.records)


async def test_nfr06_reponse_non_json_est_une_defaillance(route, regler_rejeu) -> None:
    """NFR-06 : une réponse hors contrat est une défaillance du tiers, pas un 500 chez nous."""
    regler_rejeu(0)
    route.mock(return_value=httpx.Response(200, text="<html>maintenance</html>"))

    with pytest.raises(IntegrationError) as capture:
        await _appeler()

    assert capture.value.code == "invalid_response"


async def test_reponse_vide_rendue_telle_quelle(route, regler_rejeu) -> None:
    """Un `204` n'est pas une erreur : il vaut `None`, pas une exception de décodage."""
    regler_rejeu(0)
    route.mock(return_value=httpx.Response(204))

    assert await _appeler() is None


async def test_nfr08_correlation_id_propage(route, regler_rejeu) -> None:
    """NFR-08 : le `correlation_id` part avec l'appel sortant — suivi de bout en bout."""
    from app.core.logging import set_correlation_id

    regler_rejeu(0)
    set_correlation_id("corr-sortant-1")
    route.mock(return_value=httpx.Response(200, json={}))

    await _appeler()

    assert route.calls[0].request.headers["X-Request-ID"] == "corr-sortant-1"


# --- INT-01, INT-02 : client HubSpot en lecture seule -----------------------------------------


async def test_int01_lecture_de_la_transaction(respx_router: respx.MockRouter) -> None:
    """INT-01 : la transaction est lue avec `dealname`, source du numéro d'étude (MET-13)."""
    route = respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-1"
    ).mock(
        return_value=httpx.Response(
            200, json={"id": "DEAL-1", "properties": {"dealname": "0421 - Refonte"}}
        )
    )

    hubspot = HubSpotClient()
    transaction = await hubspot.transaction("DEAL-1")

    assert transaction["properties"]["dealname"] == "0421 - Refonte"
    params = route.calls[0].request.url.params
    assert "dealname" in params["properties"]
    assert params["archived"] == "false"
    assert route.calls[0].request.headers["Authorization"].startswith("Bearer ")


async def test_int01_le_client_hubspot_reutilise_ses_connexions(
    respx_router: respx.MockRouter,
) -> None:
    """Deux instances partagent un pool keep-alive, qui leur survit.

    HubSpot est relu à chaque ouverture de la carte : un pool neuf par instance faisait payer
    une poignée de main TCP + TLS à chaque fois. Le jeton, lui, voyage avec chaque appel et
    ne doit pas se retrouver dans le client partagé.
    """
    route = respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-1"
    ).mock(return_value=httpx.Response(200, json={"id": "DEAL-1", "properties": {}}))

    premier = HubSpotClient(token="jeton-a")
    await premier.transaction("DEAL-1")
    pool = premier._client
    second = HubSpotClient(token="jeton-b")
    assert second._client is pool
    await second.transaction("DEAL-1")

    assert not pool.is_closed
    assert "Authorization" not in pool.headers
    assert [appel.request.headers["Authorization"] for appel in route.calls] == [
        "Bearer jeton-a",
        "Bearer jeton-b",
    ]


async def test_met03_libelles_d_association_renvoyes_bruts(respx_router: respx.MockRouter) -> None:
    """MET-03/INT-01 : le client HubSpot n'interprète **rien** — les libellés sortent bruts."""
    respx_router.route(
        method="GET",
        host=HOTE_HUBSPOT,
        path="/crm/objects/2026-09/deals/DEAL-1/associations/contacts",
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "toObjectId": 501,
                        "associationTypes": [{"label": "Signataire"}, {"label": None}],
                    }
                ]
            },
        )
    )
    respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/contacts/batch/read"
    ).mock(
        return_value=httpx.Response(
            200, json={"results": [{"id": "501", "properties": {"firstname": "Clara"}}]}
        )
    )

    hubspot = HubSpotClient()
    contacts = await hubspot.contacts_associes("DEAL-1")

    assert len(contacts) == 1
    assert contacts[0].contact_id == "501"
    # Aucun rôle métier n'est déduit ici : la traduction appartient à `services/roles_hubspot.py`.
    assert contacts[0].libelles == ("Signataire",)
    assert contacts[0].proprietes == {"firstname": "Clara"}


async def test_int01_une_instance_garde_transaction_et_associations(
    respx_router: respx.MockRouter,
) -> None:
    """Une instance ne relit ni la transaction ni ses associations ; les propriétés des
    contacts, demandées par jeux différents, sont relues. Une autre instance relit tout."""
    transaction = respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-1"
    ).mock(return_value=httpx.Response(200, json={"id": "DEAL-1", "properties": {}}))
    associations = respx_router.route(
        method="GET",
        host=HOTE_HUBSPOT,
        path="/crm/objects/2026-09/deals/DEAL-1/associations/contacts",
    ).mock(return_value=httpx.Response(200, json={"results": [{"toObjectId": 1}]}))
    lecture_groupee = respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/contacts/batch/read"
    ).mock(return_value=httpx.Response(200, json={"results": []}))

    hubspot = HubSpotClient()
    await hubspot.transaction("DEAL-1")
    await hubspot.transaction("DEAL-1")
    await hubspot.contacts_associes("DEAL-1", proprietes=())
    await hubspot.contacts_associes("DEAL-1")

    assert (transaction.call_count, associations.call_count) == (1, 1)
    assert lecture_groupee.call_count == 1

    await HubSpotClient().transaction("DEAL-1")
    assert transaction.call_count == 2


async def test_int01_transaction_sans_entreprise_vaut_none(
    respx_router: respx.MockRouter,
) -> None:
    """INT-01/HUB-06 : une transaction sans entreprise est un cas normal, pas une erreur."""
    respx_router.route(
        method="GET",
        host=HOTE_HUBSPOT,
        path="/crm/objects/2026-09/deals/DEAL-1/associations/companies",
    ).mock(return_value=httpx.Response(200, json={"results": []}))

    hubspot = HubSpotClient()
    assert await hubspot.entreprise_associee("DEAL-1") is None


async def test_int01_la_transaction_lue_rapporte_son_entreprise(
    respx_router: respx.MockRouter,
) -> None:
    """La lecture de la transaction demande ses entreprises associées : l'instance qui l'a lue
    lit l'entreprise **sans** l'association — un appel au lieu de deux, en série. Une
    entreprise citée deux fois (association principale, sans libellé) n'en fait qu'une."""
    transaction = respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-1"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "id": "DEAL-1",
                "properties": {},
                "associations": {
                    "companies": {
                        "results": [
                            {"id": "E-7", "type": "deal_to_company"},
                            {"id": "E-7", "type": "deal_to_company_unlabeled"},
                        ]
                    }
                },
            },
        )
    )
    lecture_association = respx_router.route(
        method="GET",
        host=HOTE_HUBSPOT,
        path="/crm/objects/2026-09/deals/DEAL-1/associations/companies",
    ).mock(return_value=httpx.Response(200, json={"results": []}))
    respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/companies/E-7"
    ).mock(return_value=httpx.Response(200, json={"id": "E-7", "properties": {"name": "Cliente"}}))

    hubspot = HubSpotClient()
    await hubspot.transaction("DEAL-1")
    entreprise = await hubspot.entreprise_associee("DEAL-1")

    assert transaction.calls[0].request.url.params["associations"] == "companies"
    assert entreprise is not None
    assert (entreprise.entreprise_id, entreprise.proprietes["name"]) == ("E-7", "Cliente")
    assert lecture_association.call_count == 0


async def test_int01_une_transaction_lue_sans_entreprise_n_en_a_aucune(
    respx_router: respx.MockRouter,
) -> None:
    """HubSpot omet `associations` quand la transaction n'a pas d'entreprise : c'est une
    réponse, pas une lecture manquante — rien n'est relu (HUB-06). Une transaction rendue sous
    un autre identifiant (fusionnée), elle, ne dit rien de celle demandée : l'association est
    lue."""
    respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-1"
    ).mock(return_value=httpx.Response(200, json={"id": "DEAL-1", "properties": {}}))
    respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-2"
    ).mock(return_value=httpx.Response(200, json={"id": "DEAL-9", "properties": {}}))
    lecture_association = respx_router.route(
        method="GET",
        host=HOTE_HUBSPOT,
        path__regex=r"/crm/objects/2026-09/deals/[^/]+/associations/companies",
    ).mock(return_value=httpx.Response(200, json={"results": []}))

    hubspot = HubSpotClient()
    await hubspot.transaction("DEAL-1")
    await hubspot.transaction("DEAL-2")

    assert await hubspot.entreprise_associee("DEAL-1") is None
    assert lecture_association.call_count == 0
    assert await hubspot.entreprise_associee("DEAL-2") is None
    assert lecture_association.call_count == 1


async def test_int02_aucune_ecriture_vers_hubspot(respx_router: respx.MockRouter) -> None:
    """INT-02 : le seul `POST` du client est un `batch/read` — aucune écriture dans le CRM."""
    respx_router.route(
        method="GET",
        host=HOTE_HUBSPOT,
        path="/crm/objects/2026-09/deals/DEAL-1/associations/contacts",
    ).mock(return_value=httpx.Response(200, json={"results": [{"toObjectId": 1}]}))
    lecture_groupee = respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/contacts/batch/read"
    ).mock(return_value=httpx.Response(200, json={"results": []}))

    hubspot = HubSpotClient()
    await hubspot.contacts_associes("DEAL-1")

    assert lecture_groupee.call_count == 1
    verbes = {appel.request.method for appel in respx_router.calls}
    assert verbes <= {"GET", "POST"}
    assert not any(
        appel.request.method in {"PUT", "PATCH", "DELETE"} for appel in respx_router.calls
    )


async def test_nfr07_les_post_de_lecture_hubspot_sont_rejoues(
    respx_router: respx.MockRouter, regler_rejeu
) -> None:
    """`deals/search` et `contacts/batch/read` sont des **lectures** : idempotentes, donc
    rejouées comme un `GET`. Leur docstring affirmait l'inverse (« non rejouée… comme tout
    `POST` ») ; c'est le comportement réel, et voulu, qui est figé ici."""
    regler_rejeu(1)
    recherche = respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/search"
    ).mock(side_effect=[httpx.Response(503), httpx.Response(200, json={"results": []})])

    hubspot = HubSpotClient(token="jeton", base_url=BASE_HUBSPOT)
    assert await hubspot.chercher_transactions(jeton_nom="3938", type_contrat="CC") == []

    assert recherche.call_count == 2


async def test_nfr05_contacts_associes_sans_proprietes_en_un_seul_appel(
    respx_router: respx.MockRouter,
) -> None:
    """`proprietes=()` : seuls les identifiants et libellés sont voulus (resynchronisation).

    La lecture groupée coûtait un appel HubSpot de plus et lisait nom, e-mail et téléphone de
    chaque contact sans en rien faire (NFR-05).
    """
    respx_router.route(
        method="GET",
        host=HOTE_HUBSPOT,
        path="/crm/objects/2026-09/deals/DEAL-1/associations/contacts",
    ).mock(
        return_value=httpx.Response(
            200,
            json={"results": [{"toObjectId": 501, "associationTypes": [{"label": "payeur"}]}]},
        )
    )
    lecture_groupee = respx_router.route(
        method="POST", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/contacts/batch/read"
    ).mock(return_value=httpx.Response(200, json={"results": []}))

    hubspot = HubSpotClient()
    contacts = await hubspot.contacts_associes("DEAL-1", proprietes=())

    assert len(respx_router.calls) == 1
    assert lecture_groupee.call_count == 0
    assert [(c.contact_id, c.libelles, c.proprietes) for c in contacts] == [
        ("501", ("payeur",), {})
    ]


async def test_nfr07_budget_de_rejeu_hubspot(respx_router: respx.MockRouter, regler_rejeu) -> None:
    """Les lectures HubSpot bloquent une requête de la carte, qui abandonne à 15 s : leur rejeu
    est borné par le même budget qu'ETIC Members. Un `Retry-After` qui le dépasse n'est pas
    attendu — l'échec sort tout de suite, au lieu de laisser le backend écrire après que
    l'utilisateur a vu une erreur."""
    regler_rejeu(2)
    route = respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path="/crm/objects/2026-09/deals/DEAL-1"
    ).mock(return_value=httpx.Response(503, headers={"Retry-After": "30"}))

    hubspot = HubSpotClient(token="jeton", base_url=BASE_HUBSPOT)
    with pytest.raises(IntegrationError) as capture:
        await hubspot.transaction("DEAL-1")

    assert route.call_count == 1
    assert (capture.value.service, capture.value.code) == ("hubspot", "http_503")


# --- NFR-06 : une indisponibilité par service, au niveau du client -------------------------
#
# Les tests ci-dessus portent sur un service fictif (`essai`) : ils prouvent le socle d'appel,
# pas que chacun des trois clients réels traduit sa propre panne en `IntegrationError` portant
# **son** nom. Sans cette identification, l'interface ne peut pas dire « HubSpot est
# indisponible » plutôt qu'« une erreur est survenue » (NFR-06). Le client Drive, qui ne passe
# pas par `httpx`, est couvert par `tests/test_drive.py`.


@pytest.mark.parametrize("statut", [500, 503])
async def test_nfr06_panne_hubspot_identifiee_par_son_service(
    respx_router: respx.MockRouter, regler_rejeu, statut: int
) -> None:
    """Une panne HubSpot est attribuée à HubSpot, avec un code machine exploitable."""
    regler_rejeu(0)
    respx_router.route(method="GET", host=HOTE_HUBSPOT).mock(return_value=httpx.Response(statut))

    hubspot = HubSpotClient(token="jeton", base_url=BASE_HUBSPOT)
    with pytest.raises(IntegrationError) as capture:
        await hubspot.transaction("DEAL-0421")

    assert capture.value.service == "hubspot"
    assert capture.value.code == f"http_{statut}"


async def test_nfr06_panne_de_l_annuaire_identifiee_par_son_service(
    respx_router: respx.MockRouter, regler_rejeu
) -> None:
    """Idem pour l'annuaire ETIC Members (AUTH-07) : le contexte d'étude s'en sert pour
    nommer la source manquante plutôt que d'échouer en bloc."""
    from app.integrations.annuaire import AnnuaireClient
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    regler_rejeu(0)
    respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS).mock(return_value=httpx.Response(503))

    annuaire = AnnuaireClient(base_url=BASE_ETIC_MEMBERS)
    with pytest.raises(IntegrationError) as capture:
        await annuaire.officiers()

    assert capture.value.service == "annuaire"


@pytest.mark.parametrize("corps", [[], ["president"], "texte", 42, None], ids=repr)
@pytest.mark.parametrize(
    ("chemin", "appel"),
    [
        ("/officers", lambda annuaire: annuaire.officiers()),
        ("/members", lambda annuaire: annuaire.membres()),
    ],
    ids=["officiers", "membres"],
)
async def test_nfr06_une_reponse_d_annuaire_qui_n_est_pas_un_objet_est_une_defaillance(
    respx_router: respx.MockRouter, regler_rejeu, chemin, appel, corps
) -> None:
    """Un `200` dont le corps n'est pas un objet JSON : l'annuaire ne tient pas son contrat.

    Lu tel quel, il faisait lever `AttributeError` (`brut.get` sur une liste) et répondre `500`
    au lieu de la dégradation prévue pour une panne d'annuaire (NFR-06).
    """
    from app.integrations.annuaire import CHEMIN_ANNUAIRE, AnnuaireClient
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    regler_rejeu(0)
    respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS, path=CHEMIN_ANNUAIRE + chemin).mock(
        return_value=httpx.Response(200, json=corps)
    )

    annuaire = AnnuaireClient(base_url=BASE_ETIC_MEMBERS)
    with pytest.raises(IntegrationError) as capture:
        await appel(annuaire)

    assert (capture.value.service, capture.value.code) == ("annuaire", "invalid_response")


@pytest.mark.parametrize("items", [{"id": "M-1"}, ["M-1"]], ids=["objet", "liste_de_chaines"])
async def test_une_page_de_membres_sans_liste_d_objets_est_une_defaillance(
    respx_router: respx.MockRouter, regler_rejeu, items
) -> None:
    """`items` qui n'est pas une liste d'objets : `tuple()` aurait tiré les clés d'un objet, en
    silence, comme s'il s'agissait de membres, et le rapprochement aurait fait `.get` sur une
    chaîne."""
    from app.integrations.annuaire import CHEMIN_ANNUAIRE, AnnuaireClient
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    regler_rejeu(0)
    respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path=f"{CHEMIN_ANNUAIRE}/members"
    ).mock(return_value=httpx.Response(200, json={"items": items, "total": 1}))

    annuaire = AnnuaireClient(base_url=BASE_ETIC_MEMBERS)
    with pytest.raises(IntegrationError) as capture:
        await annuaire.membres()

    assert (capture.value.service, capture.value.code) == ("annuaire", "invalid_response")


async def test_nfr05_seul_le_president_est_lu_avec_ses_coordonnees(
    respx_router: respx.MockRouter, regler_rejeu
) -> None:
    """`GET /officers` applique ses `fields` à chaque siège renvoyé : avec e-mail et téléphone,
    seul le siège du président est demandé (`seats=president`), en un appel. Aucune coordonnée
    du secrétaire général ni du trésorier n'est lue ni gardée en cache (minimisation)."""
    from app.integrations.annuaire import CHAMPS_CONTACT_ETIC, CHEMIN_ANNUAIRE, AnnuaireClient
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    regler_rejeu(0)
    officers = respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path=f"{CHEMIN_ANNUAIRE}/officers"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "president": {"id": "m-1", "first_name": "Noa", "email": "n@e.test", "phone": "06"},
                "mandate_year": "2026-2027",
            },
        )
    )
    # Toute autre route de l'annuaire (`/members/{id}` compris) : un appel de trop.
    autres = respx_router.route(method="GET", host=HOTE_ETIC_MEMBERS).mock(
        return_value=httpx.Response(500)
    )

    annuaire = AnnuaireClient(base_url=BASE_ETIC_MEMBERS)
    lus = await annuaire.officiers(champs=CHAMPS_CONTACT_ETIC)
    relus = await annuaire.officiers(champs=CHAMPS_CONTACT_ETIC)

    params = officers.calls.last.request.url.params
    assert params["seats"] == "president"
    assert set(params["fields"].split(",")) == set(CHAMPS_CONTACT_ETIC)
    assert lus.president == {"id": "m-1", "first_name": "Noa", "email": "n@e.test", "phone": "06"}
    # Absents de la réponse : non demandés, pas vacants.
    assert lus.sieges_lus == {"president"}
    assert (lus.secretary_general, lus.treasurer) == (None, None)
    assert relus is lus
    assert (officers.call_count, autres.call_count) == (1, 0)


async def test_auth07_sans_contact_les_trois_sieges_sont_lus_sans_seats(
    respx_router: respx.MockRouter, regler_rejeu
) -> None:
    """Sans champ de contact, la réponse par défaut (trois sièges) suffit : pas de `seats`, et
    un siège servi à `null` est vacant (dans `sieges_lus`), pas « non demandé »."""
    from app.integrations.annuaire import CHEMIN_ANNUAIRE, AnnuaireClient
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    regler_rejeu(0)
    officers = respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path=f"{CHEMIN_ANNUAIRE}/officers"
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "president": {"id": "m-1"},
                "secretary_general": {"id": "m-2"},
                "treasurer": None,
                "mandate_year": "2026-2027",
            },
        )
    )

    lus = await AnnuaireClient(base_url=BASE_ETIC_MEMBERS).officiers()

    assert "seats" not in officers.calls.last.request.url.params
    assert set(officers.calls.last.request.url.params["fields"].split(",")).isdisjoint(
        {"email", "phone"}
    )
    assert lus.sieges_lus == {"president", "secretary_general", "treasurer"}
    assert lus.treasurer is None


@pytest.mark.parametrize(
    ("champs", "reponse", "manquant"),
    [
        (None, {"president": {"id": "m-1"}, "secretary_general": None}, "treasurer"),
        ("contact", {"secretary_general": None, "treasurer": None}, "president"),
    ],
    ids=["sans_seats_tresorier_absent", "seats_president_absent"],
)
async def test_auth07_un_siege_demande_absent_de_la_reponse_est_hors_contrat(
    respx_router: respx.MockRouter, regler_rejeu, champs, reponse, manquant
) -> None:
    """DIRECTORY_API §3.1 : un siège demandé est servi, membre ou `null`. Absent, la réponse
    est hors contrat — jamais un siège vacant ni « non demandé » — et rien n'est mis en cache."""
    from app.integrations.annuaire import CHAMPS_CONTACT_ETIC, CHEMIN_ANNUAIRE, AnnuaireClient
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    regler_rejeu(0)
    officers = respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path=f"{CHEMIN_ANNUAIRE}/officers"
    ).mock(return_value=httpx.Response(200, json={**reponse, "mandate_year": "2026-2027"}))
    annuaire = AnnuaireClient(base_url=BASE_ETIC_MEMBERS)
    arguments = {"champs": CHAMPS_CONTACT_ETIC} if champs == "contact" else {}

    for _ in range(2):
        with pytest.raises(IntegrationError) as capture:
            await annuaire.officiers(**arguments)
        assert (capture.value.service, capture.value.code) == ("annuaire", "invalid_response")
        assert manquant in str(capture.value)

    assert officers.call_count == 2


async def test_l_annuaire_reutilise_les_connexions_d_etic_members(
    respx_router: respx.MockRouter,
) -> None:
    """Le rapprochement de compte ne rouvre pas de connexion TLS : les clients de l'annuaire
    partagent un pool. Les identifiants d'application voyagent avec chaque appel, jamais dans le
    pool."""
    from app.integrations.annuaire import CHEMIN_ANNUAIRE, AnnuaireClient
    from app.integrations.base import EN_TETE_SECRET_APPLICATION, client_http_partage
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    route = respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path=f"{CHEMIN_ANNUAIRE}/members"
    ).mock(return_value=httpx.Response(200, json={"items": [], "total": 0}))

    premier = AnnuaireClient(base_url=BASE_ETIC_MEMBERS, secret_application="s-a")
    await premier.membres()
    second = AnnuaireClient(base_url=BASE_ETIC_MEMBERS, secret_application="s-b")
    await second.membres()

    pool = client_http_partage(BASE_ETIC_MEMBERS)
    assert premier._client is pool
    assert second._client is pool
    assert not pool.is_closed
    assert EN_TETE_SECRET_APPLICATION not in pool.headers
    assert [appel.request.headers[EN_TETE_SECRET_APPLICATION] for appel in route.calls] == [
        "s-a",
        "s-b",
    ]


async def test_nfr07_budget_de_rejeu_annuaire(respx_router: respx.MockRouter, regler_rejeu) -> None:
    """Le rapprochement de compte interroge l'annuaire pendant une requête de la carte : son
    rejeu est borné par le même budget que HubSpot et le SSO. Un `Retry-After` qui le dépasse
    n'est pas attendu — la carte voit l'indisponibilité avant d'abandonner d'elle-même."""
    from app.integrations.annuaire import CHEMIN_ANNUAIRE, AnnuaireClient
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    regler_rejeu(2)
    route = respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path=f"{CHEMIN_ANNUAIRE}/members"
    ).mock(return_value=httpx.Response(429, headers={"Retry-After": "30"}))

    with pytest.raises(IntegrationError) as capture:
        await AnnuaireClient(base_url=BASE_ETIC_MEMBERS).chercher_par_hubspot_id("HS-42")

    assert route.call_count == 1
    assert (capture.value.service, capture.value.code) == ("annuaire", "http_429")


async def test_un_refus_de_configuration_de_l_annuaire_est_journalise_precisement(
    respx_router: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    """Un `403` d'annuaire sort en `502` générique : le diagnostic (scope manquant) n'existe que
    dans le journal, qui ne cite ni la requête ni la réponse."""
    from app.integrations.annuaire import CHEMIN_ANNUAIRE, AnnuaireClient
    from tests import BASE_ETIC_MEMBERS, HOTE_ETIC_MEMBERS

    respx_router.route(
        method="GET", host=HOTE_ETIC_MEMBERS, path=f"{CHEMIN_ANNUAIRE}/members"
    ).mock(
        return_value=httpx.Response(
            403,
            json={
                "error": {
                    "code": "forbidden",
                    "message": "L'application ne dispose pas de la permission requise.",
                    "details": {"required_permission": "eticmembers.directory.read"},
                }
            },
        )
    )

    annuaire = AnnuaireClient(base_url=BASE_ETIC_MEMBERS)
    with (
        caplog.at_level("ERROR", logger="app.integrations.annuaire"),
        pytest.raises(IntegrationError) as capture,
    ):
        await annuaire.chercher_par_hubspot_id("98765")

    (ligne,) = [r for r in caplog.records if r.getMessage() == "annuaire.refus_de_configuration"]
    assert ligne.detail.startswith(
        "ETIC Members a refusé la demande (HTTP 403, code forbidden) : « L'application ne "
        "dispose pas de la permission requise. ». Permission requise : eticmembers.directory.read."
    )
    assert "Causes possibles" not in ligne.detail
    assert ligne.detail == capture.value.message
    assert "98765" not in ligne.detail


def test_nfr06_une_integration_error_non_traduite_sort_en_502(
    client, entetes_manage, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Filet global : tout appel sortant ajouté plus tard est `502` par défaut, pas `500`.

    Sans handler, la traduction dépendait de chaque appelant — et un seul la faisait. Le
    handler est vérifié ici sur une route réelle, en faisant échouer son appel externe : la
    liste des templates, dont ni la route ni le service ne traduisent l'erreur du Drive. Le
    message de l'erreur, tu à l'utilisateur, reste lisible dans le journal.
    """
    from app.integrations.base import SERVICE_DRIVE
    from app.services import types_document

    async def panne() -> None:
        raise IntegrationError(SERVICE_DRIVE, "http_500", "panne simulée")

    monkeypatch.setattr(types_document, "lister_templates", panne)

    with caplog.at_level(logging.ERROR, logger="app.main"):
        reponse = client.get("/api/v1/types-document/templates", headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    (ligne,) = [r for r in caplog.records if r.getMessage() == "integration_error_non_traduite"]
    assert ligne.detail == "panne simulée"
    corps = reponse.json()["error"]
    assert corps["code"] == "external_service_unavailable"
    assert corps["details"] == {
        "service": "drive",
        "raison": "http_500",
        "service_libelle": "Google Drive",
    }
    assert "panne simulée" not in corps["message"]
    # Les écrans affichent le message tel quel : il nomme le service.
    assert corps["message"] == "Google Drive ne répond pas. Réessayez dans quelques instants."


def test_une_route_inconnue_repond_un_message_redige(client, entetes_manage) -> None:
    """Pas la phrase HTTP anglaise de Starlette (« Not Found ») : la carte affiche le message,
    sous le titre « Ressource introuvable » — qu'il ne répète pas."""
    reponse = client.get("/api/v1/route-inexistante", headers=entetes_manage)

    assert reponse.status_code == 404
    assert reponse.json()["error"]["message"] == (
        "La ressource demandée n'existe pas, ou plus, dans ETIC Docs."
    )
