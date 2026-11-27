"""Clients du JSON d'une étude, nommés depuis HubSpot à l'appel (`GET /etudes/{id}/clients`).

Le nom n'est jamais stocké (NFR-05, MET-18) ; HubSpot muet, les clients sont servis sans nom
plutôt que de faire tomber la fiche (NFR-06).
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest
import respx
from sqlalchemy.orm import Session

from app.models import Etude
from app.services import etudes, etudes_json
from tests import HOTE_HUBSPOT
from tests.conftest import CHEMIN_BATCH_CONTACTS


def _ecrire_json(db: Session, etude: Etude, clients: list[object]) -> None:
    etudes_json._persister(
        db,
        etude=etude,
        ligne=etudes_json.chercher(db, etude.id),
        payload={
            "personnes": {
                "intervenants": [{"hubspot_contact_id": "900"}],
                "clients": clients,
            }
        },
        synchronisation=True,
    )
    db.commit()


def _noms_hubspot(
    respx_router: respx.MockRouter, noms: dict[str, tuple[str, str]], *, statut: int = 200
) -> respx.Route:
    return respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_BATCH_CONTACTS).mock(
        return_value=httpx.Response(
            statut,
            json={
                "results": [
                    {"id": ident, "properties": {"firstname": prenom, "lastname": nom}}
                    for ident, (prenom, nom) in noms.items()
                ]
            },
        )
    )


@pytest.fixture
def etude(db: Session, make_etude: Callable[..., Etude]) -> Etude:
    etude = make_etude(numero="0421")
    _ecrire_json(
        db,
        etude,
        [{"hubspot_contact_id": "201"}, {"hubspot_contact_id": "202"}],
    )
    return etude


def test_clients_nommes_depuis_hubspot(client, entetes_manage, etude, respx_router) -> None:
    route = _noms_hubspot(respx_router, {"201": ("Zoé", "Martin")})

    reponse = client.get(f"/api/v1/etudes/{etude.id}/clients", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    # Dans l'ordre du JSON ; un contact que HubSpot ne connaît plus est gardé, sans nom.
    assert reponse.json() == {
        "items": [
            {"hubspot_contact_id": "201", "nom": "Zoé Martin"},
            {"hubspot_contact_id": "202", "nom": None},
        ],
        "sources_indisponibles": [],
    }
    # Les intervenants ne sont pas lus ; seules les propriétés de nom le sont.
    corps_requete = json.loads(route.calls.last.request.content)
    assert sorted(entree["id"] for entree in corps_requete["inputs"]) == ["201", "202"]
    assert corps_requete["properties"] == ["firstname", "lastname"]


def test_clients_servis_sans_nom_si_hubspot_indisponible(
    client, entetes_manage, etude, respx_router
) -> None:
    _noms_hubspot(respx_router, {}, statut=503)

    reponse = client.get(f"/api/v1/etudes/{etude.id}/clients", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {
        "items": [
            {"hubspot_contact_id": "201", "nom": None},
            {"hubspot_contact_id": "202", "nom": None},
        ],
        "sources_indisponibles": ["hubspot"],
    }


def test_clients_sans_client_n_appelle_pas_hubspot(
    client, entetes_manage, db: Session, make_etude, respx_router
) -> None:
    etude = make_etude(numero="0422")
    _ecrire_json(db, etude, [])
    route = _noms_hubspot(respx_router, {})

    reponse = client.get(f"/api/v1/etudes/{etude.id}/clients", headers=entetes_manage)

    assert reponse.json() == {"items": [], "sources_indisponibles": []}
    assert not route.called


def test_clients_etude_sans_json_404(client, entetes_manage, make_etude) -> None:
    etude = make_etude(numero="0423")

    reponse = client.get(f"/api/v1/etudes/{etude.id}/clients", headers=entetes_manage)

    assert reponse.status_code == 404


def test_clients_reserves_a_la_gestion(client, entetes_write, etude) -> None:
    reponse = client.get(f"/api/v1/etudes/{etude.id}/clients", headers=entetes_write)

    assert reponse.status_code == 403


def test_ids_clients_sans_doublon_ni_vide() -> None:
    payload = {
        "personnes": {
            "clients": [
                {"hubspot_contact_id": "1"},
                {"hubspot_contact_id": ""},
                "pas un objet",
                {"hubspot_contact_id": "1"},
                {"hubspot_contact_id": 2},
            ]
        }
    }

    assert etudes.ids_clients(payload) == ["1", "2"]
    assert etudes.ids_clients({}) == []
    assert etudes.ids_clients({"personnes": {"clients": None}}) == []
