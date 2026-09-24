"""Synchronisation à l'action — MET-10 (§5.4.4), import de document compris (§5.1.1).

Critères d'acceptation de MET-10 :

- une génération sur une transaction modifiée dans HubSpot travaille sur un JSON à jour ;
- HubSpot simulé indisponible → action refusée, **aucune écriture** ;
- étude incohérente → action refusée.

Aucune des actions visées (génération, phasage, rétribution) n'existe encore : c'est le service
que leurs auteurs appelleront qui est éprouvé ici, directement, comme ils l'appelleront.
L'**import** d'un document passe par le même service depuis le 2026-09-24 (§5.1.1) et obtient
donc les mêmes refus ; ils sont vérifiés de bout en bout par `test_import_document.py`, qui a
les aides de l'import.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.errors import AppError
from app.integrations.base import IntegrationError
from app.models import EtudeJson
from app.services import synchronisation_action
from tests.aides import evenements_audit

CONTACTS = (("C-1", ("signataire",), {}), ("C-2", ("intervenant",), {}))


async def _preparer_action(db: Session, etude_id: int, principal: Principal):
    return await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_GENERATION,
        principal=principal,
    )


def _ligne(db: Session, etude_id: int) -> EtudeJson | None:
    db.expire_all()
    return db.query(EtudeJson).filter(EtudeJson.etude_id == etude_id).one_or_none()


async def test_met10_l_action_travaille_sur_un_json_resynchronise(
    db: Session, make_etude, principal_manage, transaction_hubspot, contacts_hubspot
) -> None:
    """CA : « une génération sur une transaction modifiée dans HubSpot produit un document à
    jour » — le service rend le JSON fraîchement relu, sans que l'appelant ait à le recharger."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": "13790", "date_signature": "2026-01-07"})
    contacts_hubspot(CONTACTS)

    ligne, modele = await _preparer_action(db, etude.id, principal_manage)

    assert modele.transaction.montant == 13790.0
    assert modele.dates.signature.isoformat() == "2026-01-07"
    assert [p.hubspot_contact_id for p in modele.personnes.intervenants] == ["C-2"]
    assert ligne.sync_source == "hubspot"
    (entree,) = evenements_audit(db, action="json.resynchronisation")
    assert entree.details["numero"] == "0421"


async def test_met10_hubspot_indisponible_refuse_l_action_sans_ecriture(
    db: Session, make_etude, principal_manage, transaction_hubspot, contacts_hubspot
) -> None:
    """CA : « HubSpot simulé indisponible → action refusée, aucune écriture »."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(statut_http=500)
    contacts_hubspot(statut_http=500)

    with pytest.raises(IntegrationError):
        await _preparer_action(db, etude.id, principal_manage)

    db.rollback()
    assert _ligne(db, etude.id) is None
    assert list(evenements_audit(db)) == []


async def test_met10_une_etude_renommee_dans_hubspot_refuse_l_action(
    db: Session, make_etude, principal_manage, transaction_hubspot, contacts_hubspot
) -> None:
    """CA : « étude incohérente → action refusée ». Une transaction renommée ne renumérote
    jamais l'étude (MET-15) : elle bloque l'action et ouvre l'incohérence."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot("9999 - Autre étude")
    contacts_hubspot(CONTACTS)

    with pytest.raises(AppError) as capture:
        await _preparer_action(db, etude.id, principal_manage)

    assert capture.value.code == "study_number_mismatch"
    assert _ligne(db, etude.id) is None
    assert [e.details["nature"] for e in evenements_audit(db, action="incoherence.detection")] == [
        "numero_divergent"
    ]


async def test_met10_une_incoherence_survivant_a_la_resynchronisation_refuse_l_action(
    db: Session,
    make_etude,
    principal_manage,
    transaction_hubspot,
    contacts_hubspot,
    client,
    entetes_manage,
) -> None:
    """Un phasage incohérent avec la transaction (§5.6) n'est pas réécrit par la
    resynchronisation : il survit, et c'est ce service qui refuse alors l'action."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    # Le prix des phases se compare au **total signé sans frais** (§5.6, décision du
    # 2026-09-23) : 4 € contre 12 300 € signés, bien au-delà de la tolérance d'arrondi.
    transaction_hubspot(proprietes={"amount": "13790", "total_signe_sans_frais": "12300"})
    contacts_hubspot(CONTACTS)
    ecriture = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={
            "payload": {
                "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 1.0}]
            },
            "confirmation": True,
        },
        headers=entetes_manage,
    )
    assert ecriture.status_code == 200, ecriture.text

    with pytest.raises(AppError) as capture:
        await _preparer_action(db, etude.id, principal_manage)

    erreur = capture.value
    assert erreur.code == "conflict"
    assert erreur.details["raison"] == synchronisation_action.RAISON_ETUDE_INCOHERENTE
    assert erreur.details["natures"] == ["phasage_incoherent"]
    # Le refus n'efface pas ce qui a eu lieu : la resynchronisation et l'incohérence restent.
    db.rollback()
    assert _ligne(db, etude.id) is not None
    assert "phasage_incoherent" in {
        e.details["nature"] for e in evenements_audit(db, action="incoherence.detection")
    }


async def test_met10_le_refus_precede_toute_ecriture_de_l_action(
    db: Session, make_etude, principal_manage, transaction_hubspot, contacts_hubspot
) -> None:
    """Le service est appelé **avant** l'action : quand il lève, l'action n'a pas commencé, donc
    n'a rien écrit. Ce test fige la seule garantie que le service peut donner à ses appelants."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(transactions={"DEAL-0421": ("0421 - Étude", "BC")})
    contacts_hubspot(CONTACTS)

    with pytest.raises(AppError) as capture:
        await _preparer_action(db, etude.id, principal_manage)

    assert capture.value.http_status == 409
    assert _ligne(db, etude.id) is None
