"""Points non livrés du Lot 1 — `ARCHITECTURE.md` §1.1.

« Un stub ne ment pas sur son état » : il répond `501 not_implemented`, **jamais** `200` avec
une donnée inventée. Ces tests sont la garantie exécutable de cette convention — et le filet
qui fera échouer la CI le jour où un stub deviendra réel sans que sa ligne d'`ARCHITECTURE.md`
§1 bouge.

Ils vérifient aussi que le 501 arrive **après** les contrôles qui le précèdent : un stub ne
doit pas masquer un 401, un 403 ni un 404.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from sqlalchemy.orm import Session

from tests.aides import RACINE_APP, chemin_avec_params, erreur, evenements_audit

#: Champs qu'un stub ne doit **jamais** renvoyer : ce sont ceux d'une réponse nominale.
CHAMPS_DE_DONNEE = {"id", "items", "payload", "numero", "etude_id", "code"}

STUBS_ADMIN: list[tuple[str, str, str, dict[str, Any]]] = [
    ("POST", "/api/v1/etudes", "manage", {"json": {"hubspot_deal_id": "DEAL-NEW"}}),
    ("POST", "/api/v1/etudes/{etude}/resynchroniser", "manage", {}),
    ("GET", "/api/v1/etudes/{etude}/contexte", "read", {}),
    ("GET", "/api/v1/types-document", "read", {}),
    ("GET", "/api/v1/types-document/1", "read", {}),
    (
        "POST",
        "/api/v1/types-document",
        "manage",
        {
            "json": {
                "code": "XX",
                "libelle": "Type X",
                "famille": "contractuel",
                "role_destinataire": "signataire",
            }
        },
    ),
    ("PATCH", "/api/v1/types-document/1", "manage", {"json": {"actif": False}}),
    ("GET", "/api/v1/types-document/1/balises", "read", {}),
    ("PUT", "/api/v1/types-document/1/balises", "manage", {"json": {"balises": []}}),
]


@pytest.mark.parametrize(
    ("methode", "gabarit", "droit", "options"),
    STUBS_ADMIN,
    ids=[f"{m}-{g}" for m, g, _, _ in STUBS_ADMIN],
)
def test_stub_repond_501_et_jamais_une_donnee_inventee(
    client,
    entetes_read,
    entetes_manage,
    make_etude,
    methode: str,
    gabarit: str,
    droit: str,
    options: dict[str, Any],
) -> None:
    """§1.1 : `501 not_implemented`, avec l'exigence citée — jamais `200`."""
    etude = make_etude()
    entetes = entetes_manage if droit == "manage" else entetes_read

    reponse = client.request(methode, gabarit.format(etude=etude.id), headers=entetes, **options)

    assert reponse.status_code == 501, f"{methode} {gabarit} : {reponse.text}"
    corps = erreur(reponse)
    assert corps["code"] == "not_implemented"
    assert corps["message"]
    assert corps["details"], "un stub cite son exigence ou sa section ouverte"
    assert CHAMPS_DE_DONNEE.isdisjoint(reponse.json()), "un stub ne renvoie aucune donnée"


def test_stub_import_de_document_repond_501(client, entetes_manage, make_document) -> None:
    """ADM-02 / §15.3 : l'import répond 501 sans rien déposer sur le Drive."""
    document = make_document()

    reponse = client.post(
        "/api/v1/documents",
        headers=entetes_manage,
        files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
        data={"etude_id": document.etude_id, "type_document_id": document.type_document_id},
    )

    assert reponse.status_code == 501, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "not_implemented"
    assert corps["details"]["exigence"] == "ADM-02"
    assert corps["details"]["section_ouverte"] == "§15.3"


def test_stub_import_ne_journalise_rien(client, entetes_manage, make_document, db: Session) -> None:
    """§1.1 / NFR-04 : un stub n'écrit rien — pas même une entrée d'audit optimiste."""
    document = make_document()

    client.post(
        "/api/v1/documents",
        headers=entetes_manage,
        files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
        data={"etude_id": document.etude_id, "type_document_id": document.type_document_id},
    )

    assert list(evenements_audit(db)) == []


def test_stub_resynchronisation_carte_repond_501(
    client, entetes_carte, entetes_manage, make_liaison, make_etude, db: Session
) -> None:
    """MET-09 / §15.5 : « Rafraîchir la synchro » répond 501, jamais un JSON partiel."""
    make_liaison(hubspot_user_id="HS-1", membre_id="M-1")
    etude = make_etude(hubspot_deal_id="DEAL-0421")
    chemin = chemin_avec_params("/api/v1/carte/resynchroniser", hubspot_user_id="HS-1")
    corps = json.dumps({"hubspot_deal_id": etude.hubspot_deal_id}).encode()

    reponse = client.post(
        chemin,
        content=corps,
        headers={
            **entetes_carte(chemin, methode="POST", corps=corps),
            **entetes_manage,
            "Content-Type": "application/json",
        },
    )

    assert reponse.status_code == 501, reponse.text
    assert erreur(reponse)["details"]["exigence"] == "MET-09"
    assert list(evenements_audit(db)) == []


def test_stub_de_resynchronisation_verifie_l_existence_avant_de_lever(
    client, entetes_manage
) -> None:
    """§1.1 : « étude inexistante » (404) et « non disponible » (501) sont deux réponses."""
    reponse = client.post("/api/v1/etudes/999999/resynchroniser", headers=entetes_manage)

    assert reponse.status_code == 404
    assert erreur(reponse)["code"] == "not_found"


def test_stub_de_contexte_verifie_l_existence_avant_de_lever(client, entetes_read) -> None:
    """GEN-01 : le 501 ne masque pas un 404 — l'appelant ne part pas sur une fausse piste."""
    reponse = client.get("/api/v1/etudes/999999/contexte", headers=entetes_read)

    assert reponse.status_code == 404


def test_stub_ne_masque_pas_le_401(client, make_etude) -> None:
    """§1.1 / AUTH-01 : la garde passe avant le stub — sinon le 501 ferait fuiter l'existence."""
    etude = make_etude()

    assert client.get(f"/api/v1/etudes/{etude.id}/contexte").status_code == 401
    assert client.get("/api/v1/types-document").status_code == 401


def test_stub_ne_masque_pas_le_403(client, entetes_read, make_etude) -> None:
    """§1.1 / AUTH-02 : un `read` reçoit 403 sur un stub `manage`, pas 501."""
    etude = make_etude()

    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_read)

    assert reponse.status_code == 403


def test_les_stubs_sont_marques_dans_le_code() -> None:
    """§1.1 : chaque point non livré porte un marqueur grep-able citant son exigence."""
    marqueurs = [
        chemin
        for chemin in (RACINE_APP / "services").glob("*.py")
        if "TODO(Lot 1" in chemin.read_text(encoding="utf-8")
    ]

    noms = {chemin.name for chemin in marqueurs}
    assert {
        "etudes.py",
        "etudes_json.py",
        "documents.py",
        "types_document.py",
        "contexte_etude.py",
    } <= noms
