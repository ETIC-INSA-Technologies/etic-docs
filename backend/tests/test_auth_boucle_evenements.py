"""Aucun accès base sur la boucle d'événements — gardes et routes (`ARCHITECTURE.md` §3.5, §5).

SQLAlchemy est synchrone. Une garde ou une route `async` qui l'appelle directement exécute
l'aller-retour PostgreSQL **sur la boucle** : avec un seul worker uvicorn, toutes les requêtes
du processus attendent. Une route sans `await` est donc `def` — FastAPI l'exécute dans son
threadpool —, et celles qui attendent HubSpot, Drive ou ETIC Members, comme les gardes, passent
leurs accès base par `run_in_threadpool`. Ces tests le vérifient en notant chaque instruction
SQL émise depuis un thread qui fait tourner une boucle.

Première partie : les gardes, sous des routes qui ne font elles-mêmes aucun accès base
(`/auth/me` d'`etic_auth`, route de sonde de la carte). Seconde partie : un échantillon des
routes de l'admin et de la carte, gardes comprises — sous les en-têtes de test, la garde de
l'admin ne lit pas la base, et tout le SQL relevé est celui de la route.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Annotated, Any

import httpx
import pytest
from fastapi import Depends, FastAPI
from sqlalchemy import event, text
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.auth.deps import Principal, get_principal_carte
from app.auth.sso import construire_auth
from app.core.config import get_settings
from app.core.constants import PERMISSION_READ
from app.core.db import SessionDb, engine
from app.integrations.hubspot import HubSpotClient
from app.services import contexte_etude
from tests import PORTAIL_HUBSPOT
from tests.aides import chemin_avec_params, resynchronisation_de
from tests.conftest import (
    CHEMIN_CARTE_CONTEXTE,
    CHEMIN_CARTE_CORRIGER,
    CHEMIN_CARTE_ETUDES,
    CHEMIN_CARTE_RESYNC,
    USER_ID_CARTE,
    SSOSimule,
    reponse_jeton,
)
from tests.test_auth_session_serveur import _echoir_jeton_acces

CHEMIN_SONDE_CARTE = "/api/v1/carte/sonde"
CHEMIN_SQL_SUR_LA_BOUCLE = "/sql-sur-la-boucle"


@dataclass
class ReleveSql:
    """Instructions SQL émises pendant le bloc : toutes, et celles émises sur la boucle."""

    toutes: list[str] = field(default_factory=list)
    sur_la_boucle: list[str] = field(default_factory=list)


def _thread_de_boucle() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


@contextmanager
def _releve_sql() -> Iterator[ReleveSql]:
    releve = ReleveSql()

    def _noter(_connexion: Any, _curseur: Any, instruction: str, *_args: Any) -> None:
        releve.toutes.append(instruction)
        if _thread_de_boucle():
            releve.sur_la_boucle.append(instruction)

    event.listen(engine, "before_cursor_execute", _noter)
    try:
        yield releve
    finally:
        event.remove(engine, "before_cursor_execute", _noter)


def _application_de_sonde() -> FastAPI:
    """Application minimale : une route gardée par la carte, une route fautive de contrôle."""
    application = FastAPI()
    # Les droits de la carte passent par le client d'ETIC Members de l'application.
    application.state.auth = construire_auth(get_settings())

    @application.get(CHEMIN_SONDE_CARTE)
    async def sonde(principal: Annotated[Principal, Depends(get_principal_carte)]) -> dict:
        return {"membre_id": principal.membre_id}

    @application.get(CHEMIN_SQL_SUR_LA_BOUCLE)
    async def sql_sur_la_boucle(db: SessionDb) -> dict:
        db.execute(text("SELECT 1"))
        return {}

    return application


@pytest.fixture
def client_sonde() -> Iterator[TestClient]:
    with TestClient(_application_de_sonde()) as testeur:
        yield testeur


def test_le_releve_voit_un_acces_base_sur_la_boucle(client_sonde: TestClient) -> None:
    """Garde-fou des tests suivants : un accès base dans un handler `async` est bien vu."""
    with _releve_sql() as releve:
        assert client_sonde.get(CHEMIN_SQL_SUR_LA_BOUCLE).status_code == 200

    assert releve.sur_la_boucle


# --- Session admin (`get_principal`) ------------------------------------------------------


def test_session_admin_lue_hors_de_la_boucle(client, sso: SSOSimule) -> None:
    sso.connecter(client)

    with _releve_sql() as releve:
        assert client.get("/api/v1/auth/me").status_code == 200

    assert releve.toutes, "la session n'a pas été lue en base : le test ne mesure rien"
    assert releve.sur_la_boucle == []


def test_rafraichissement_hors_de_la_boucle(client, sso: SSOSimule) -> None:
    sso.connecter(client)
    _echoir_jeton_acces()
    sso.token.mock(
        return_value=httpx.Response(
            200, json=reponse_jeton("M-1", acces="a-2", rafraichissement="r-2")
        )
    )

    with _releve_sql() as releve:
        assert client.get("/api/v1/auth/me").status_code == 200

    assert sso.token.call_count == 2  # échange du code, puis rafraîchissement
    assert releve.sur_la_boucle == []


def test_session_fermee_hors_de_la_boucle(client, sso: SSOSimule) -> None:
    sso.connecter(client)
    # L'introspection faite au retour du SSO est en cache : le jeton devient inactif ensuite.
    client.app.state.auth.client.vider_caches()
    sso.introspect.mock(return_value=httpx.Response(200, json={"active": False}))
    sso.token.mock(
        return_value=httpx.Response(400, json={"error": {"code": "invalid_grant", "message": ""}})
    )

    with _releve_sql() as releve:
        assert client.get("/api/v1/auth/me").status_code == 401

    assert any(instruction.startswith("DELETE") for instruction in releve.toutes)
    assert releve.sur_la_boucle == []


# --- Carte (`get_principal_carte`) --------------------------------------------------------


def test_liaison_connue_lue_hors_de_la_boucle(
    client_sonde: TestClient, entetes_carte, make_liaison, droits_carte
) -> None:
    make_liaison(hubspot_user_id="HS-42", membre_id="M-1")
    droits_carte("M-1", permissions=(PERMISSION_READ,))
    chemin = chemin_avec_params(CHEMIN_SONDE_CARTE, userId="HS-42", portalId=PORTAIL_HUBSPOT)

    with _releve_sql() as releve:
        reponse = client_sonde.get(chemin, headers=entetes_carte(chemin))

    assert reponse.json() == {"membre_id": "M-1"}
    assert releve.toutes
    assert releve.sur_la_boucle == []


def test_rapprochement_ecrit_hors_de_la_boucle(
    client_sonde: TestClient, entetes_carte, annuaire_route, droits_carte
) -> None:
    annuaire_route(par_hubspot_id=[{"id": "M-1", "hubspot_id": "HS-42"}])
    droits_carte("M-1", permissions=(PERMISSION_READ,))
    chemin = chemin_avec_params(CHEMIN_SONDE_CARTE, userId="HS-42", portalId=PORTAIL_HUBSPOT)

    with _releve_sql() as releve:
        reponse = client_sonde.get(chemin, headers=entetes_carte(chemin))

    assert reponse.json() == {"membre_id": "M-1"}
    assert any(instruction.startswith("INSERT") for instruction in releve.toutes)
    assert releve.sur_la_boucle == []


# --- Routes de l'admin ----------------------------------------------------------------------


def _hors_de_la_boucle(appel: Callable[[], httpx.Response], statut: int) -> None:
    """Exécute `appel` et vérifie que la route a lu la base, mais jamais depuis la boucle."""
    with _releve_sql() as releve:
        reponse = appel()

    assert reponse.status_code == statut, reponse.text
    assert releve.toutes, "la route n'a rien lu en base : le test ne mesure rien"
    assert releve.sur_la_boucle == []


@pytest.mark.parametrize(
    "chemin",
    [
        "/api/v1/etudes",
        "/api/v1/etudes/{etude_id}",
        "/api/v1/etudes/export",
        "/api/v1/documents",
        "/api/v1/types-document",
        "/api/v1/incoherences",
        "/api/v1/audit",
        "/api/v1/parametres",
    ],
)
def test_lecture_admin_hors_de_la_boucle(client, entetes_manage, make_etude, chemin) -> None:
    etude = make_etude()

    _hors_de_la_boucle(
        lambda: client.get(chemin.format(etude_id=etude.id), headers=entetes_manage), 200
    )


def test_creation_d_etude_hors_de_la_boucle(
    client, entetes_manage, transaction_hubspot, contacts_hubspot
) -> None:
    transaction_hubspot()
    contacts_hubspot()

    _hors_de_la_boucle(
        lambda: client.post(
            "/api/v1/etudes", headers=entetes_manage, json={"hubspot_deal_id": "DEAL-0421"}
        ),
        201,
    )


def test_resynchronisation_admin_hors_de_la_boucle(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
) -> None:
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot()
    contacts_hubspot()

    _hors_de_la_boucle(
        lambda: client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage),
        200,
    )


def test_contexte_d_etude_hors_de_la_boucle(db: Session, make_etude, sources_externes) -> None:
    """L'agrégation du contexte (GEN-01), que la génération attend sur la boucle, lit la base
    dans le threadpool."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes()
    agregation = contexte_etude.agreger(
        db,
        etude_id=etude.id,
        hubspot=HubSpotClient(),
        resynchronisation=resynchronisation_de(db, etude),
    )
    # Sinon l'étude créée par la fixture viendrait de la session : la fraîcheur ne lisant aucun
    # paramètre, l'agrégation n'émettrait aucune requête à mesurer.
    db.expire_all()

    with _releve_sql() as releve:
        asyncio.run(agregation)

    assert releve.toutes, "l'agrégation n'a rien lu en base : le test ne mesure rien"
    assert releve.sur_la_boucle == []


def test_import_de_document_hors_de_la_boucle(
    client, entetes_manage, make_etude, make_type_document, sources_externes, drive_simule
) -> None:
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    type_document = make_type_document(code="CX")
    sources_externes()

    _hors_de_la_boucle(
        lambda: client.post(
            "/api/v1/documents",
            headers=entetes_manage,
            files={"fichier": ("convention.pdf", b"%PDF-1.7 convention", "application/pdf")},
            data={
                "etude_id": etude.id,
                "type_document_id": type_document.id,
                "statut": "brouillon",
            },
        ),
        201,
    )


def test_modification_d_un_type_hors_de_la_boucle(
    client, entetes_manage, make_type_document
) -> None:
    type_document = make_type_document()

    _hors_de_la_boucle(
        lambda: client.patch(
            f"/api/v1/types-document/{type_document.id}",
            headers=entetes_manage,
            json={"libelle": "Convention d'étude"},
        ),
        200,
    )


def test_deconnexion_hors_de_la_boucle(client, sso: SSOSimule) -> None:
    sso.connecter(client)

    _hors_de_la_boucle(lambda: client.post("/api/v1/auth/logout"), 200)


# --- Routes de la carte ---------------------------------------------------------------------


@pytest.fixture
def carte_liee(make_liaison, make_etude):
    """Utilisateur HubSpot lié, étude `0421` rattachée à `DEAL-0421`."""
    make_liaison(hubspot_user_id=USER_ID_CARTE, membre_id="M-1")
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


def test_contexte_de_carte_hors_de_la_boucle(
    requete_carte, entetes_read, carte_liee, transaction_hubspot
) -> None:
    transaction_hubspot()

    _hors_de_la_boucle(
        lambda: requete_carte(
            CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-0421", entetes_droits=entetes_read
        ),
        200,
    )


def test_resynchronisation_de_carte_hors_de_la_boucle(
    requete_carte, entetes_write, carte_liee, transaction_hubspot, contacts_hubspot
) -> None:
    transaction_hubspot()
    contacts_hubspot()

    _hors_de_la_boucle(
        lambda: requete_carte(
            CHEMIN_CARTE_RESYNC,
            corps={"hubspot_deal_id": "DEAL-0421"},
            entetes_droits=entetes_write,
        ),
        200,
    )


def test_creation_depuis_la_carte_hors_de_la_boucle(
    requete_carte, entetes_write, make_liaison, transaction_hubspot, contacts_hubspot
) -> None:
    make_liaison(hubspot_user_id=USER_ID_CARTE, membre_id="M-1")
    transaction_hubspot()
    contacts_hubspot()

    _hors_de_la_boucle(
        lambda: requete_carte(
            CHEMIN_CARTE_ETUDES,
            corps={"hubspot_deal_id": "DEAL-0421"},
            entetes_droits=entetes_write,
        ),
        201,
    )


def test_correction_depuis_la_carte_hors_de_la_boucle(
    requete_carte, entetes_write, carte_liee, transaction_hubspot, contacts_hubspot
) -> None:
    """Transaction renommée : l'ouverture de la carte consigne l'écart, la correction aligne
    l'étude sur sa transaction."""
    transaction_hubspot("0422 - Transaction renommée")
    contacts_hubspot()
    requete_carte(CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-0421", entetes_droits=entetes_write)

    _hors_de_la_boucle(
        lambda: requete_carte(
            CHEMIN_CARTE_CORRIGER,
            corps={"hubspot_deal_id": "DEAL-0421", "action": "aligner_etude"},
            entetes_droits=entetes_write,
        ),
        200,
    )
