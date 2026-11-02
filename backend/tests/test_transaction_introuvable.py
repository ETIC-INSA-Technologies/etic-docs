"""Étude dont la transaction a disparu de HubSpot — cahier §5.1.1, NFR-04, NFR-06.

Une transaction supprimée, ou fusionnée dans une autre, sans qu'aucune transaction ne reprenne
l'identifiant de son étude, laissait une étude **fantôme** : sa carte a disparu avec elle, et
rien d'autre ne la relit. Décisions vérifiées ici :

- la resynchronisation d'une telle étude consigne `transaction_introuvable` et la refuse, sans
  rien écrire d'autre ;
- « Vérifier les transactions » (admin) passe **toutes** les études en revue : une lecture
  groupée, puis une lecture unitaire pour confirmer chaque absente ;
- l'incohérence se lève quand la transaction revient (restaurée depuis la corbeille) ou quand
  l'étude est rattachée à une autre transaction ;
- une lecture qui n'aboutit pas ne lève ni n'ouvre rien.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest
import respx
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import Incoherence
from app.services import alignement_hubspot, etudes
from tests.aides import erreur, evenements_audit
from tests.conftest import HOTE_HUBSPOT, MOTIF_ASSOCIATIONS_LIGNES, MOTIF_TRANSACTION_HUBSPOT

CHEMIN_VERIFIER = "/api/v1/incoherences/verifier"
CHEMIN_BATCH_TRANSACTIONS = "/crm/objects/2026-09/deals/batch/read"


@pytest.fixture(autouse=True)
def _contacts(contacts_hubspot) -> None:
    contacts_hubspot()


def _ouvertes(db: Session, nature: str = "transaction_introuvable") -> list[Incoherence]:
    db.expire_all()
    return (
        db.query(Incoherence)
        .filter(Incoherence.nature == nature, Incoherence.levee_at.is_(None))
        .order_by(Incoherence.id)
        .all()
    )


def _hubspot(
    respx_router: respx.MockRouter,
    *,
    presentes: set[str] = frozenset(),
    fusions: dict[str, str] | None = None,
    indisponibles: set[str] = frozenset(),
    statut_batch: int | None = None,
) -> tuple[respx.Route, respx.Route]:
    """HubSpot dont seules `presentes` existent ; `fusions` : identifiant mort → survivante."""
    fusions = fusions or {}

    def _lire(requete: httpx.Request) -> httpx.Response:
        deal_id = requete.url.path.rsplit("/", 1)[-1]
        if deal_id in indisponibles:
            return httpx.Response(400, json={"message": "refus"})
        identifiant = fusions.get(deal_id, deal_id if deal_id in presentes else None)
        if identifiant is None:
            return httpx.Response(404, json={"status": "error"})
        chiffres = "".join(c for c in deal_id if c.isdigit())[-4:]
        return httpx.Response(
            200,
            json={
                "id": identifiant,
                "properties": {"dealname": f"{chiffres} - Transaction", "type_de_contrat": "CE"},
            },
        )

    def _lot(requete: httpx.Request) -> httpx.Response:
        demandes = [entree["id"] for entree in json.loads(requete.content)["inputs"]]
        return httpx.Response(
            207,
            json={"results": [{"id": d, "properties": {}} for d in demandes if d in presentes]},
        )

    unitaire = respx_router.route(
        method="GET", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(side_effect=_lire)
    lot = respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_BATCH_TRANSACTIONS)
    if statut_batch is not None:
        lot.mock(return_value=httpx.Response(statut_batch))
    else:
        lot.mock(side_effect=_lot)
    return unitaire, lot


# --- Resynchronisation --------------------------------------------------------------------


def test_une_transaction_supprimee_est_consignee_a_la_resynchronisation(
    client, entetes_manage, make_etude, respx_router, db: Session
):
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _hubspot(respx_router)

    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reponse.status_code == 404, reponse.text
    (incoherence,) = _ouvertes(db)
    assert (incoherence.etude_id, incoherence.details["raison"]) == (etude.id, "supprimee")
    (ligne,) = client.get("/api/v1/incoherences", headers=entetes_manage).json()["items"]
    assert ligne["nature_libelle"] == "Transaction supprimée de HubSpot"
    assert "corbeille" in ligne["message"]
    assert [e.action for e in evenements_audit(db)] == ["incoherence.detection"]


def test_une_transaction_fusionnee_bloque_la_resynchronisation(
    client, entetes_manage, make_etude, respx_router, db: Session
):
    """HubSpot rend la survivante : ses données ne sont pas celles de l'étude."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _hubspot(respx_router, fusions={"DEAL-0421": "DEAL-9421"})

    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reponse.status_code == 404, reponse.text
    assert "DEAL-9421" in erreur(reponse)["message"]
    (incoherence,) = _ouvertes(db)
    assert incoherence.details["hubspot_deal_id_survivant"] == "DEAL-9421"
    assert evenements_audit(db, action="json.resynchronisation") == []


def _restaurer(respx_router: respx.MockRouter, contacts_hubspot, deal_id: str) -> None:
    """La transaction revient de la corbeille : HubSpot la rend à nouveau."""
    respx_router.routes.clear()
    contacts_hubspot()
    _hubspot(respx_router, presentes={deal_id})
    # Sans ligne (§15.41) : la resynchronisation lit ses associations de lignes.
    respx_router.route(method="GET", host=HOTE_HUBSPOT, path__regex=MOTIF_ASSOCIATIONS_LIGNES).mock(
        return_value=httpx.Response(200, json={"results": []})
    )


def test_la_transaction_restauree_leve_l_incoherence(
    client, entetes_manage, make_etude, respx_router, contacts_hubspot, db: Session
):
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _hubspot(respx_router)
    client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert len(_ouvertes(db)) == 1

    _restaurer(respx_router, contacts_hubspot, "DEAL-0421")
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert _ouvertes(db) == []
    assert len(evenements_audit(db, action="incoherence.levee")) == 1


def test_l_alignement_refuse_une_transaction_fusionnee_sans_rien_ecrire(
    make_etude, respx_router, principal_write, db: Session
):
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _hubspot(respx_router, fusions={"DEAL-0421": "DEAL-9999"})

    with pytest.raises(AppError) as refus:
        asyncio.run(
            alignement_hubspot.aligner_etude(db, etude_id=etude.id, principal=principal_write)
        )

    assert refus.value.code == "not_found"
    db.rollback()
    db.expire_all()
    assert (etude.numero, etude.hubspot_deal_id) == ("0421", "DEAL-0421")


# --- Vérification de toutes les transactions ------------------------------------------


def test_la_verification_detecte_les_etudes_fantomes(
    client, entetes_manage, make_etude, respx_router, db: Session
):
    presente = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    supprimee = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")
    fusionnee = make_etude(numero="0423", hubspot_deal_id="DEAL-0423")
    illisible = make_etude(numero="0424", hubspot_deal_id="DEAL-0424")
    unitaire, lot = _hubspot(
        respx_router,
        presentes={"DEAL-0421"},
        fusions={"DEAL-0423": "DEAL-7777"},
        indisponibles={"DEAL-0424"},
    )

    reponse = client.post(CHEMIN_VERIFIER, headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {
        "etudes_verifiees": 3,
        "transactions_introuvables": 2,
        "etudes_non_verifiees": 1,
    }
    assert lot.call_count == 1
    # La présente n'est pas relue à l'unité ; les absentes le sont, chacune une fois.
    relues = {appel.request.url.path.rsplit("/", 1)[-1] for appel in unitaire.calls}
    assert relues == {"DEAL-0422", "DEAL-0423", "DEAL-0424"}
    assert {inc.etude_id for inc in _ouvertes(db)} == {supprimee.id, fusionnee.id}
    assert not {presente.id, illisible.id} & {inc.etude_id for inc in _ouvertes(db)}

    # Idempotente : une seconde vérification ne rouvre ni ne journalise rien de plus.
    client.post(CHEMIN_VERIFIER, headers=entetes_manage)
    assert len(_ouvertes(db)) == 2
    assert len(evenements_audit(db, action="incoherence.detection")) == 2


def test_la_verification_leve_une_transaction_revenue(
    client, entetes_manage, make_etude, respx_router, contacts_hubspot, db: Session
):
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _hubspot(respx_router)
    client.post(CHEMIN_VERIFIER, headers=entetes_manage)
    assert len(_ouvertes(db)) == 1

    _restaurer(respx_router, contacts_hubspot, "DEAL-0421")
    reponse = client.post(CHEMIN_VERIFIER, headers=entetes_manage)

    assert reponse.json()["transactions_introuvables"] == 0
    assert _ouvertes(db) == []


def test_hubspot_indisponible_n_ecrit_rien(
    client, entetes_manage, make_etude, respx_router, db: Session
):
    """NFR-06 : `502` explicite ; « je ne sais pas » ne lève ni n'ouvre rien."""
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _hubspot(respx_router, statut_batch=503)

    reponse = client.post(CHEMIN_VERIFIER, headers=entetes_manage)

    assert reponse.status_code == 502, reponse.text
    assert _ouvertes(db) == []
    assert evenements_audit(db) == []


def test_la_verification_est_reservee_a_manage(client, entetes_write):
    assert client.post(CHEMIN_VERIFIER, headers=entetes_write).status_code == 403


# --- Rattachement ------------------------------------------------------------------------


def test_le_rattachement_a_une_autre_transaction_leve_l_incoherence(
    make_etude, respx_router, principal_write, db: Session
):
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    # « NOUVEAU-0421 » : même identifiant d'étude dérivé, « 0421 - Transaction ».
    _hubspot(respx_router, presentes={"NOUVEAU-0421"})
    asyncio.run(etudes.verifier_transactions(db))
    assert len(_ouvertes(db)) == 1

    asyncio.run(
        alignement_hubspot.rattacher_etude(
            db, hubspot_deal_id="NOUVEAU-0421", principal=principal_write
        )
    )

    assert _ouvertes(db) == []
    db.expire_all()
    assert etude.hubspot_deal_id == "NOUVEAU-0421"
