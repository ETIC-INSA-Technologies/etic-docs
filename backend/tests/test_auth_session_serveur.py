"""Session serveur de l'admin, rafraîchissement et sobriété réseau — AUTH-01.

`AUTHENTICATION.md` v2.0 : jetons « côté serveur uniquement » (§3.3, §6), PKCE S256 et `state`
à durée de vie courte (§3.2, §6), rafraîchissement proactif sous verrou (§3.8), révocation à la
déconnexion (§3.9), introspection à chaque requête avec cache court et coalescence (§3.4).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import threading
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import update
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request

from app.auth import deps
from app.auth import session as session_satellite
from app.auth.deps import get_principal
from app.auth.etic_members import (
    CHEMIN_REVOKE,
    EticMembersClient,
    JetonSSO,
    vider_cache_introspection,
)
from app.core.config import Settings, check_startup_configuration, get_settings
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.integrations import base
from app.integrations.base import CacheCourt
from app.models import SessionAdmin
from tests import HOTE_ETIC_MEMBERS
from tests.aides import erreur

MEMBRE = "M-1"
JETON_ACCES = "jwt-acces-initial"
JETON_RAFRAICHISSEMENT = "refresh-initial"


def _reponse_jeton(acces: str, rafraichissement: str, *, expires_in: int = 3600) -> dict:
    return {
        "access_token": acces,
        "token_type": "Bearer",
        "expires_in": expires_in,
        "refresh_token": rafraichissement,
        "refresh_expires_in": 2_592_000,
        "member": {"id": MEMBRE, "email": "camille@etic-insa.com", "display_name": "Camille"},
    }


def _introspection(statut: str = "active") -> dict:
    return {
        "active": True,
        "member_id": MEMBRE,
        "email": "camille@etic-insa.com",
        "display_name": "Camille",
        "status": statut,
        "permissions": ["eticdocs.read"],
        "is_superadmin": False,
        "app_code": "eticdocs",
    }


@pytest.fixture
def route_revoke(respx_router: respx.MockRouter) -> respx.Route:
    return respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_REVOKE).mock(
        return_value=httpx.Response(200)
    )


def _connecter(client, route_token, *, expires_in: int = 3600) -> None:
    depart = client.get("/api/v1/auth/login", follow_redirects=False)
    state = httpx.URL(depart.headers["location"]).params["state"]
    route_token.mock(
        return_value=httpx.Response(
            200, json=_reponse_jeton(JETON_ACCES, JETON_RAFRAICHISSEMENT, expires_in=expires_in)
        )
    )
    retour = client.get(
        "/api/v1/auth/callback", params={"code": "c", "state": state}, follow_redirects=False
    )
    assert retour.status_code == 302, retour.text


def _contenu_cookie(client) -> str:
    valeur = client.cookies.get("eticdocs_session")
    charge = valeur.split(".")[0]
    return base64.b64decode(charge + "=" * (-len(charge) % 4)).decode("utf-8")


def _echoir_jeton_acces() -> None:
    with SessionLocal.begin() as db:
        db.execute(
            update(SessionAdmin).values(acces_expire_at=datetime.now(UTC) - timedelta(minutes=1))
        )


# --- Stockage ---------------------------------------------------------------------------


def test_aucun_jeton_dans_le_cookie_ni_en_clair_en_base(client, route_token) -> None:
    """Le cookie est signé, pas chiffré : il ne doit porter aucun jeton ETIC Members."""
    _connecter(client, route_token)

    contenu = _contenu_cookie(client)
    assert JETON_ACCES not in contenu
    assert JETON_RAFRAICHISSEMENT not in contenu
    assert set(json.loads(contenu)) == {session_satellite.CLE_SESSION}

    with SessionLocal() as db:
        ligne = db.query(SessionAdmin).one()
    assert JETON_ACCES not in ligne.jeton_acces_chiffre
    assert JETON_RAFRAICHISSEMENT not in (ligne.jeton_rafraichissement_chiffre or "")
    assert ligne.cle_hash not in contenu  # seule l'empreinte est en base


def test_les_jetons_sont_chiffres_par_encryption_key_et_non_par_session_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NFR-02 (audit S4) : la clé de chiffrement au repos est dédiée, comme chez ETIC Members.

    Faire tourner `SESSION_SECRET` ne rend aucune session illisible ; changer `ENCRYPTION_KEY`,
    si — sans lecture de l'ancienne clé : on se reconnecte. Chaque chiffré reste lié à son
    empreinte : recopié dans la ligne d'une autre session, il ne vaut rien.
    """
    chiffre = session_satellite._CHIFFREUR.chiffrer("jeton-de-reference", lie_a="empreinte")
    assert session_satellite._CHIFFREUR.dechiffrer(chiffre, lie_a="autre") is None

    monkeypatch.setenv("SESSION_SECRET", "un-tout-autre-secret-de-signature-0421")
    get_settings.cache_clear()
    assert session_satellite._CHIFFREUR.dechiffrer(chiffre, lie_a="empreinte") == (
        "jeton-de-reference"
    )

    monkeypatch.setenv("ENCRYPTION_KEY", "ab" * 32)
    get_settings.cache_clear()
    assert session_satellite._CHIFFREUR.dechiffrer(chiffre, lie_a="empreinte") is None


def test_session_ouverte_resout_le_principal(client, route_token, route_introspect) -> None:
    _connecter(client, route_token)
    route_introspect.mock(return_value=httpx.Response(200, json=_introspection()))

    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["membre_id"] == MEMBRE


# --- Aller-retour SSO : PKCE et durée de vie du `state` ---------------------------------


def test_pkce_s256_du_login_a_l_echange(client, route_token) -> None:
    depart = client.get("/api/v1/auth/login", follow_redirects=False)
    parametres = httpx.URL(depart.headers["location"]).params
    challenge = parametres["code_challenge"]
    assert parametres["code_challenge_method"] == "S256"
    assert "=" not in challenge
    assert "code_verifier" not in depart.headers["location"]

    route_token.mock(return_value=httpx.Response(200, json=_reponse_jeton(JETON_ACCES, "r")))
    retour = client.get(
        "/api/v1/auth/callback",
        params={"code": "c", "state": parametres["state"]},
        follow_redirects=False,
    )
    assert retour.status_code == 302, retour.text

    verifier = json.loads(route_token.calls[0].request.content)["code_verifier"]
    assert 43 <= len(verifier) <= 128
    attendu = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
    assert challenge == attendu.decode()
    # Consommé avec le `state` : il ne reste que la clé de session dans le cookie.
    assert set(json.loads(_contenu_cookie(client))) == {session_satellite.CLE_SESSION}


def test_chaque_tentative_a_son_propre_verifier(client) -> None:
    challenges = {
        httpx.URL(
            client.get("/api/v1/auth/login", follow_redirects=False).headers["location"]
        ).params["code_challenge"]
        for _ in range(2)
    }
    assert len(challenges) == 2


def test_state_perime_refuse_sans_echange(
    client, route_token, monkeypatch: pytest.MonkeyPatch
) -> None:
    depart = client.get("/api/v1/auth/login", follow_redirects=False)
    state = httpx.URL(depart.headers["location"]).params["state"]
    plus_tard = time.time() + session_satellite.DUREE_FLUX_SSO_SECONDES + 1
    monkeypatch.setattr(session_satellite.time, "time", lambda: plus_tard)

    retour = client.get(
        "/api/v1/auth/callback", params={"code": "c", "state": state}, follow_redirects=False
    )

    assert retour.status_code == 302
    assert "error=unauthenticated" in retour.headers["location"]
    assert route_token.call_count == 0


# --- Déconnexion ------------------------------------------------------------------------


def test_logout_revoque_et_le_cookie_copie_ne_rouvre_rien(
    client, route_token, route_introspect, route_revoke
) -> None:
    _connecter(client, route_token)
    route_introspect.mock(return_value=httpx.Response(200, json=_introspection()))
    copie = client.cookies.get("eticdocs_session")

    assert client.post("/api/v1/auth/logout").status_code == 200

    assert route_revoke.call_count == 1
    assert json.loads(route_revoke.calls[0].request.content) == {"token": JETON_RAFRAICHISSEMENT}
    client.cookies.set("eticdocs_session", copie)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_logout_aboutit_meme_si_etic_members_est_indisponible(
    client, route_token, respx_router: respx.MockRouter
) -> None:
    _connecter(client, route_token)
    respx_router.route(method="POST", host=HOTE_ETIC_MEMBERS, path=CHEMIN_REVOKE).mock(
        return_value=httpx.Response(503)
    )

    assert client.post("/api/v1/auth/logout").status_code == 200
    with SessionLocal() as db:
        assert db.query(SessionAdmin).count() == 0


# --- Rafraîchissement -------------------------------------------------------------------


def test_jeton_proche_de_l_echeance_rafraichi_de_facon_proactive(
    client, route_token, route_introspect
) -> None:
    _connecter(client, route_token)
    _echoir_jeton_acces()
    route_token.mock(return_value=httpx.Response(200, json=_reponse_jeton("jwt-2", "refresh-2")))
    route_introspect.mock(return_value=httpx.Response(200, json=_introspection()))

    assert client.get("/api/v1/auth/me").status_code == 200

    corps = json.loads(route_token.calls[-1].request.content)
    assert corps == {"grant_type": "refresh_token", "refresh_token": JETON_RAFRAICHISSEMENT}
    assert json.loads(route_introspect.calls[-1].request.content) == {"token": "jwt-2"}
    # Les deux jetons sont remplacés : le suivant présentera le nouveau.
    _echoir_jeton_acces()
    route_token.mock(return_value=httpx.Response(200, json=_reponse_jeton("jwt-3", "refresh-3")))
    assert client.get("/api/v1/auth/me").status_code == 200
    assert json.loads(route_token.calls[-1].request.content)["refresh_token"] == "refresh-2"


def test_rafraichissement_refuse_ferme_la_session(client, route_token) -> None:
    _connecter(client, route_token)
    _echoir_jeton_acces()
    route_token.mock(return_value=httpx.Response(400, json={"error": {"code": "invalid_grant"}}))

    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 401
    assert erreur(reponse)["details"]["action"] == "relancer_authorize"
    with SessionLocal() as db:
        assert db.query(SessionAdmin).count() == 0


def test_introspection_inactive_tente_un_rafraichissement(
    client, route_token, route_introspect
) -> None:
    """§7 : `active: false` avec un jeton de rafraîchissement valable → rafraîchir d'abord."""
    _connecter(client, route_token)
    route_token.mock(return_value=httpx.Response(200, json=_reponse_jeton("jwt-2", "refresh-2")))
    route_introspect.mock(
        side_effect=[
            httpx.Response(200, json={"active": False}),
            httpx.Response(200, json=_introspection()),
        ]
    )

    assert client.get("/api/v1/auth/me").status_code == 200
    assert route_introspect.call_count == 2


async def test_requetes_concurrentes_un_seul_rafraichissement(
    route_token, route_introspect, monkeypatch: pytest.MonkeyPatch
):
    """Deux requêtes d'un même onglet au moment de l'échéance : un seul jeton consommé."""
    # La suite tourne sur **une** connexion SQLite partagée (`StaticPool`), que deux threads ne
    # peuvent pas utiliser à la fois ; PostgreSQL en donne une à chaque session. Les accès base
    # des gardes, passés en threadpool, sont donc sérialisés ici — le verrou de
    # rafraîchissement, lui, reste celui de l'application.
    verrou_sqlite = threading.Lock()

    async def en_threadpool_serialise(fonction, *args, **kwargs):
        def appel():
            with verrou_sqlite:
                return fonction(*args, **kwargs)

        return await run_in_threadpool(appel)

    monkeypatch.setattr(deps, "run_in_threadpool", en_threadpool_serialise)
    cookie: dict = {}
    requete = Request({"type": "http", "session": cookie, "headers": []})
    session_satellite.ouvrir_session(
        requete, JetonSSO.model_validate(_reponse_jeton(JETON_ACCES, JETON_RAFRAICHISSEMENT))
    )
    _echoir_jeton_acces()

    # Le jeton n'est rendu qu'une fois les deux requêtes arrivées au verrou de rafraîchissement :
    # elles se chevauchent à coup sûr, sans attente fixe. Délai de garde si la seconde n'y vient
    # jamais (verrou retiré) : l'appel échoue alors au lieu de bloquer le test.
    arrivees: list[str] = []
    deux_au_verrou = asyncio.Event()
    verrou_origine = deps._verrou_rafraichissement

    def verrou_compte(cle_hash: str) -> asyncio.Lock:
        arrivees.append(cle_hash)
        if len(arrivees) == 2:
            deux_au_verrou.set()
        return verrou_origine(cle_hash)

    monkeypatch.setattr(deps, "_verrou_rafraichissement", verrou_compte)

    async def reponse_retenue(_requete):
        await asyncio.wait_for(deux_au_verrou.wait(), timeout=5)
        return httpx.Response(200, json=_reponse_jeton("jwt-2", "refresh-2"))

    route_token.mock(side_effect=reponse_retenue)
    route_introspect.mock(return_value=httpx.Response(200, json=_introspection()))

    def nouvelle_requete() -> Request:
        return Request({"type": "http", "session": dict(cookie), "headers": []})

    with SessionLocal() as db_1, SessionLocal() as db_2:
        principaux = await asyncio.gather(
            get_principal(nouvelle_requete(), db_1), get_principal(nouvelle_requete(), db_2)
        )

    assert [p.membre_id for p in principaux] == [MEMBRE, MEMBRE]
    assert route_token.call_count == 1


# --- Statut du membre -------------------------------------------------------------------


def test_alumni_refuse_cote_admin_comme_cote_carte(client, route_token, route_introspect) -> None:
    _connecter(client, route_token)
    route_introspect.mock(return_value=httpx.Response(200, json=_introspection("alumni")))

    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 403
    assert erreur(reponse)["code"] == "account_alumni"


async def test_jeton_d_une_autre_application_traite_comme_inactif(route_introspect) -> None:
    route_introspect.mock(
        return_value=httpx.Response(200, json={**_introspection(), "app_code": "voisine"})
    )

    assert (await EticMembersClient().introspecter("jeton")).active is False


# --- Sobriété réseau --------------------------------------------------------------------


async def _concurrents(appel: Callable[[], Awaitable[Any]], nombre: int, liberer: asyncio.Event):
    """Lance `nombre` appels concurrents, ne rend la réponse amont qu'une fois tous partis.

    `asyncio.sleep(0)` laisse chaque tâche aller jusqu'à sa première attente — l'appel partagé
    est déjà en vol, retenu par `liberer` : tous les appelants le trouvent en cours.
    """
    taches = [asyncio.create_task(appel()) for _ in range(nombre)]
    await asyncio.sleep(0)
    liberer.set()
    return await asyncio.gather(*taches, return_exceptions=True)


async def test_introspections_concurrentes_partagent_un_appel(route_introspect) -> None:
    liberer = asyncio.Event()

    async def reponse_retenue(_requete):
        await liberer.wait()
        return httpx.Response(200, json=_introspection())

    route_introspect.mock(side_effect=reponse_retenue)
    client = EticMembersClient()

    resultats = await _concurrents(lambda: client.introspecter("meme-jeton"), 5, liberer)

    assert all(r.active for r in resultats)
    assert route_introspect.call_count == 1


async def test_annulation_de_l_initiateur_n_echoue_pas_les_autres(route_introspect) -> None:
    """L'appel partagé survit à l'abandon de la requête qui l'a lancé (audit S8)."""
    liberer = asyncio.Event()

    async def reponse_retenue(_requete):
        await liberer.wait()
        return httpx.Response(200, json=_introspection())

    route_introspect.mock(side_effect=reponse_retenue)
    client = EticMembersClient()

    initiateur = asyncio.create_task(client.introspecter("meme-jeton"))
    await asyncio.sleep(0.01)  # l'appel amont est parti, porté par l'initiateur
    second = asyncio.create_task(client.introspecter("meme-jeton"))
    await asyncio.sleep(0.01)

    initiateur.cancel()
    with pytest.raises(asyncio.CancelledError):
        await initiateur
    liberer.set()

    assert (await asyncio.wait_for(second, timeout=5)).active is True
    assert route_introspect.call_count == 1


async def test_erreur_amont_rendue_a_tous_les_appelants(route_introspect) -> None:
    liberer = asyncio.Event()

    async def panne_retenue(_requete):
        await liberer.wait()
        return httpx.Response(
            400, json={"error": {"code": "invalid_request", "message": "requête invalide"}}
        )

    route_introspect.mock(side_effect=panne_retenue)
    client = EticMembersClient()

    resultats = await _concurrents(lambda: client.introspecter("meme-jeton"), 3, liberer)

    assert all(isinstance(r, AppError) for r in resultats)
    assert route_introspect.call_count == 1


async def test_client_http_partage_reutilise() -> None:
    assert base.client_http_partage("https://members.test") is base.client_http_partage(
        "https://members.test"
    )
    await base.fermer_clients_partages()


async def test_retry_after_long_ne_bloque_pas_la_requete(
    route_introspect, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un `429 Retry-After: 60` rend un 502 tout de suite, pas après une minute d'attente."""
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "3")
    get_settings.cache_clear()
    route_introspect.mock(return_value=httpx.Response(429, headers={"Retry-After": "60"}))

    with pytest.raises(AppError) as capture:
        await asyncio.wait_for(EticMembersClient().introspecter("jeton"), timeout=5)

    assert capture.value.http_status == 502
    assert route_introspect.call_count == 1


def test_429_a_l_introspection_rejoue_puis_502_sans_purger_la_session(
    client, route_token, route_introspect, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Un plafond de débit atteint n'est pas une session révoquée : l'utilisateur reste connecté."""
    _connecter(client, route_token)
    monkeypatch.setenv("EXTERNAL_MAX_RETRIES", "1")
    get_settings.cache_clear()
    limite = httpx.Response(
        429,
        headers={"Retry-After": "0"},
        json={"error": {"code": "rate_limited", "details": {"retry_after_seconds": 0}}},
    )
    route_introspect.mock(side_effect=[limite, limite])

    reponse = client.get("/api/v1/auth/me")

    assert reponse.status_code == 502
    assert route_introspect.call_count == 2
    with SessionLocal() as db:
        assert db.query(SessionAdmin).count() == 1

    route_introspect.mock(side_effect=None, return_value=httpx.Response(200, json=_introspection()))
    assert client.get("/api/v1/auth/me").status_code == 200


async def test_introspection_inactive_en_cache_quelques_secondes_seulement(
    route_introspect, monkeypatch: pytest.MonkeyPatch
) -> None:
    route_introspect.mock(return_value=httpx.Response(200, json={"active": False}))
    client = EticMembersClient()

    await client.introspecter("jeton-mort")
    await client.introspecter("jeton-mort")
    assert route_introspect.call_count == 1

    vider_cache_introspection()
    horloge = time.monotonic() + 6
    monkeypatch.setattr("app.auth.etic_members.time.monotonic", lambda: horloge)
    await client.introspecter("jeton-mort")
    await client.introspecter("jeton-mort")
    assert route_introspect.call_count == 2


def test_cache_evince_les_entrees_expirees(monkeypatch: pytest.MonkeyPatch) -> None:
    cache: CacheCourt[int] = CacheCourt(taille_max=2)
    cache.ecrire("vieille", 1, ttl=1)
    cache.ecrire("recente", 2, ttl=30)
    horloge = time.monotonic() + 5
    monkeypatch.setattr("app.auth.etic_members.time.monotonic", lambda: horloge)

    cache.ecrire("nouvelle", 3, ttl=30)

    assert cache.lire("vieille") is None
    assert cache.lire("recente") == 2


def test_cache_borne() -> None:
    cache: CacheCourt[int] = CacheCourt(taille_max=3)
    for i in range(10):
        cache.ecrire(str(i), i, ttl=30)
    assert len(cache) <= 3
    assert cache.lire("9") == 9


# --- Configuration ----------------------------------------------------------------------


def test_etic_members_en_clair_refuse_hors_dev() -> None:
    reglages = Settings(APP_ENV="staging", ETIC_MEMBERS_API="http://members.test")
    with pytest.raises(RuntimeError, match="ETIC_MEMBERS_API"):
        check_startup_configuration(reglages)
