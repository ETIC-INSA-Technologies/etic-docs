"""Filtres de la liste des études adossés aux index du JSON d'étude (DATA-02).

Trois filtres : période de signature, période de fin d'étude, intervenant. Les deux premiers
exécutent **l'expression même** des index d'expression de la migration 0001 — SQLite connaît
`->` et `->>` —, le troisième le containment `@>` servi par l'index GIN sous PostgreSQL et son
équivalent `json_each` sous SQLite. Les tests de compilation relisent les index **dans la
migration** : une dérive d'un côté ou de l'autre les fait échouer, là où une copie codée en dur
dériverait avec le code.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Session

from app.models import Etude, EtudeJson
from app.services import etudes, etudes_json
from tests import HOTE_HUBSPOT
from tests.aides import requetes_sql
from tests.conftest import CHEMIN_BATCH_CONTACTS

MIGRATION_0001 = Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0001_initial.py"


def _ecrire_json(
    db: Session,
    etude: Etude,
    *,
    signature: str | None = None,
    fin_etude: str | None = None,
    intervenants: tuple[str, ...] = (),
) -> None:
    """Écrit le JSON d'une étude par le chemin d'écriture unique, comme une resynchronisation."""
    etudes_json._persister(
        db,
        etude=etude,
        ligne=etudes_json.chercher(db, etude.id),
        payload={
            "dates": {"signature": signature, "fin_etude": fin_etude},
            "personnes": {
                "intervenants": [{"hubspot_contact_id": ident} for ident in intervenants],
                "clients": [{"hubspot_contact_id": "CLIENT-1"}],
            },
        },
        source=etudes_json.SOURCE_HUBSPOT,
    )
    db.commit()


@pytest.fixture
def jeu(db: Session, make_etude: Callable[..., Etude]) -> dict[str, Etude]:
    """Quatre études aux dates et intervenants choisis, plus une étude sans JSON."""
    etudes_crees = {
        "0421": make_etude(numero="0421"),
        "0422": make_etude(numero="0422"),
        "4117": make_etude(numero="4117", type_contrat="CC"),
        "0423": make_etude(numero="0423"),
        "0424": make_etude(numero="0424"),  # sans JSON
    }
    _ecrire_json(
        db,
        etudes_crees["0421"],
        signature="2026-01-15",
        fin_etude="2026-03-31",
        intervenants=("101", "102"),
    )
    _ecrire_json(
        db,
        etudes_crees["0422"],
        signature="2026-02-01",
        fin_etude="2026-06-30",
        intervenants=("102",),
    )
    _ecrire_json(
        db,
        etudes_crees["4117"],
        signature="2025-12-31",
        fin_etude="2026-12-31",
        intervenants=("101",),
    )
    _ecrire_json(db, etudes_crees["0423"], intervenants=("103",))  # sans dates
    return etudes_crees


def _numeros(client, entetes: dict[str, str], **params: Any) -> list[str]:
    reponse = client.get("/api/v1/etudes", params={"sens": "asc", **params}, headers=entetes)
    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    numeros = [item["numero"] for item in corps["items"]]
    assert corps["total"] == len(numeros)
    return numeros


# --- Résultats, sous SQLite ------------------------------------------------------------


def test_periode_de_signature_bornes_incluses(client, entetes_manage, jeu) -> None:
    assert _numeros(
        client, entetes_manage, signature_du="2026-01-15", signature_au="2026-02-01"
    ) == ["0421", "0422"]
    assert _numeros(client, entetes_manage, signature_au="2025-12-31") == ["4117"]
    # Une étude sans date de signature, ou sans JSON, ne tombe dans aucune période.
    assert _numeros(client, entetes_manage, signature_du="2000-01-01") == ["0421", "0422", "4117"]


def test_periode_de_fin_d_etude(client, entetes_manage, jeu) -> None:
    assert _numeros(client, entetes_manage, fin_etude_du="2026-06-30") == ["0422", "4117"]
    assert _numeros(
        client, entetes_manage, fin_etude_du="2026-04-01", fin_etude_au="2026-12-30"
    ) == ["0422"]


def test_intervenant_par_identifiant_exact(client, entetes_manage, jeu) -> None:
    assert _numeros(client, entetes_manage, intervenant="101") == ["0421", "4117"]
    assert _numeros(client, entetes_manage, intervenant="102") == ["0421", "0422"]
    # Identifiant exact : ni préfixe, ni client pris pour un intervenant.
    assert _numeros(client, entetes_manage, intervenant="10") == []
    assert _numeros(client, entetes_manage, intervenant="CLIENT-1") == []


def test_filtres_combines_entre_eux_et_avec_les_filtres_existants(
    client, entetes_manage, jeu
) -> None:
    assert _numeros(client, entetes_manage, intervenant="101", signature_du="2026-01-01") == [
        "0421"
    ]
    assert _numeros(
        client, entetes_manage, intervenant="101", fin_etude_du="2026-12-01", type_contrat="CC"
    ) == ["4117"]
    assert _numeros(
        client,
        entetes_manage,
        intervenant="102",
        signature_du="2026-01-01",
        fin_etude_au="2026-04-30",
        recherche="042",
    ) == ["0421"]
    assert _numeros(client, entetes_manage, intervenant="101", type_contrat="BC") == []


def test_pagination_et_total_suivent_les_filtres(client, entetes_manage, jeu) -> None:
    reponse = client.get(
        "/api/v1/etudes",
        params={"signature_du": "2000-01-01", "limit": 1, "offset": 1, "sens": "asc"},
        headers=entetes_manage,
    )

    corps = reponse.json()
    assert corps["total"] == 3
    assert [item["numero"] for item in corps["items"]] == ["0422"]


def test_date_mal_formee_refusee(client, entetes_manage) -> None:
    reponse = client.get(
        "/api/v1/etudes", params={"signature_du": "15/01/2026"}, headers=entetes_manage
    )

    assert reponse.status_code == 422


def test_sans_filtre_json_les_etudes_sans_json_restent_listees(client, entetes_manage, jeu) -> None:
    assert "0424" in _numeros(client, entetes_manage)


# --- Correspondance aux index PostgreSQL -----------------------------------------------


def _expressions_indexees() -> dict[str, str]:
    """`{nom d'index: expression}` des index d'expression, lus dans la migration 0001."""
    source = MIGRATION_0001.read_text(encoding="utf-8")
    # Les instructions sont découpées en chaînes adjacentes : on les recolle.
    sql = re.sub(r'"\s*\n\s*"', "", source)
    return dict(
        re.findall(r"CREATE INDEX (ix_etudes_json_date_\w+) ON etudes_json \((.+?)\)\"", sql)
    )


def _normaliser(sql: str) -> str:
    sql = sql.replace("etudes_json.", "")
    while sql.startswith("(") and sql.endswith(")"):
        sql = sql[1:-1]
    return re.sub(r"\s+", " ", sql).strip()


def _compile_pg(expression: Any) -> str:
    return str(
        expression.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )


@pytest.mark.parametrize(
    ("index", "expression"),
    [
        ("ix_etudes_json_date_signature", etudes.DATE_SIGNATURE),
        ("ix_etudes_json_date_fin", etudes.DATE_FIN_ETUDE),
    ],
)
def test_expression_de_date_identique_a_l_index(index, expression) -> None:
    indexees = _expressions_indexees()
    assert index in indexees, f"index {index} introuvable dans la migration 0001"

    assert _normaliser(_compile_pg(expression)) == _normaliser(indexees[index])


def test_filtre_de_date_compile_sans_parametre_dans_l_expression_indexee() -> None:
    """Les clés JSON sont des littéraux, jamais des paramètres liés : sinon un plan générique
    verrait `payload -> $1 ->> $2`, qui ne correspond plus à l'index."""
    condition = etudes.FiltresJson(signature_du=date(2026, 1, 1))
    (clause,) = condition.conditions("postgresql")

    compile_brut = str(clause.compile(dialect=postgresql.dialect()))

    assert compile_brut.startswith("((etudes_json.payload -> 'dates') ->> 'signature') >= %(")


def test_filtre_intervenant_utilise_le_containment_de_l_index_gin() -> None:
    source = MIGRATION_0001.read_text(encoding="utf-8")
    assert "USING gin (payload jsonb_path_ops)" in source

    (clause,) = etudes.FiltresJson(intervenant="101").conditions("postgresql")
    sql = _compile_pg(clause)

    assert sql == (
        'etudes_json.payload @> CAST(\'{"personnes": {"intervenants": '
        '[{"hubspot_contact_id": "101"}]}}\' AS JSONB)'
    )


# --- Options du filtre intervenant -----------------------------------------------------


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


def test_intervenants_connus_nommes_depuis_hubspot(
    client, entetes_manage, jeu, respx_router
) -> None:
    route = _noms_hubspot(respx_router, {"101": ("Zoé", "Martin"), "102": ("Adam", "Durand")})

    reponse = client.get("/api/v1/etudes/intervenants", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["sources_indisponibles"] == []
    # Triés par nom ; un contact que HubSpot ne connaît plus est gardé, sans nom, en dernier.
    assert corps["items"] == [
        {"hubspot_contact_id": "102", "nom": "Adam Durand", "nb_etudes": 2},
        {"hubspot_contact_id": "101", "nom": "Zoé Martin", "nb_etudes": 2},
        {"hubspot_contact_id": "103", "nom": None, "nb_etudes": 1},
    ]
    # Les clients ne sont pas des intervenants ; seules les propriétés de nom sont lues.
    corps_requete = json.loads(route.calls.last.request.content)
    assert sorted(entree["id"] for entree in corps_requete["inputs"]) == ["101", "102", "103"]
    assert corps_requete["properties"] == ["firstname", "lastname"]


def test_intervenants_connus_servis_sans_noms_si_hubspot_indisponible(
    client, entetes_manage, jeu, respx_router
) -> None:
    _noms_hubspot(respx_router, {}, statut=503)

    reponse = client.get("/api/v1/etudes/intervenants", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["sources_indisponibles"] == ["hubspot"]
    assert {item["hubspot_contact_id"] for item in corps["items"]} == {"101", "102", "103"}
    assert all(item["nom"] is None for item in corps["items"])


def test_intervenants_connus_sans_json_n_appelle_pas_hubspot(
    client, entetes_manage, respx_router
) -> None:
    route = _noms_hubspot(respx_router, {})

    reponse = client.get("/api/v1/etudes/intervenants", headers=entetes_manage)

    assert reponse.json() == {"items": [], "sources_indisponibles": []}
    assert not route.called


def test_intervenants_agreges_par_la_base_une_etude_comptee_une_fois(
    make_etude: Callable[..., Etude], db: Session
) -> None:
    """Un contact cité deux fois dans la même étude compte pour une ; un élément sans
    identifiant, ou qui n'est pas un objet, et une liste qui n'en est pas une sont ignorés —
    sans faire échouer l'agrégation (payloads écrits hors API)."""
    for intervenants in (
        [{"hubspot_contact_id": "101"}, {"hubspot_contact_id": "101"}, "101", {}],
        [{"hubspot_contact_id": "101"}, {"hubspot_contact_id": ""}, 7],
        {"hubspot_contact_id": "999"},
    ):
        etude = make_etude()
        db.add(
            EtudeJson(
                etude_id=etude.id,
                payload={"personnes": {"intervenants": intervenants}},
                schema_version=1,
                sync_source="admin",
                sync_at=datetime(2026, 9, 1, tzinfo=UTC),
            )
        )
        db.commit()

    with requetes_sql() as requetes:
        compte = etudes._ids_intervenants(db)

    assert compte == {"101": 2}
    assert len(requetes) == 1


def test_intervenants_connus_reserves_a_manage(client, entetes_write) -> None:
    reponse = client.get("/api/v1/etudes/intervenants", headers=entetes_write)

    assert reponse.status_code == 403
