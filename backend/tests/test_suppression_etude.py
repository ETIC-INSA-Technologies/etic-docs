"""Suppression d'une étude d'ETIC Docs — cahier §5.1.1 (décision du 2026-10-05).

Trois propriétés : la suppression emporte ce que la base rattache à l'étude, mais ni le journal
d'audit ni les autres études ; une convention cadre qui encadre des BC est refusée sans recours ;
des documents référencés exigent une confirmation, comme dans ETIC Members.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import TYPE_CONFIRMATION_REQUISE
from app.models import Document, Etude, EtudeJson, Incoherence
from app.services import audit
from tests import PORTAIL_HUBSPOT
from tests.aides import erreur, evenements_audit

RACINE = "/api/v1/etudes"


def _compter(db: Session, modele: type) -> int:
    db.expire_all()
    return db.scalar(select(func.count()).select_from(modele)) or 0


def _avec_json_et_incoherence(db: Session, etude: Etude) -> None:
    db.add_all(
        [
            EtudeJson(
                etude_id=etude.id,
                payload={},
                schema_version=1,
                sync_source="admin",
                sync_at=datetime(2026, 9, 1, tzinfo=UTC),
            ),
            Incoherence(
                nature="numero_divergent", hubspot_deal_id=etude.hubspot_deal_id, etude_id=etude.id
            ),
        ]
    )
    db.commit()


def test_suppression_emporte_json_et_incoherences_et_journalise(
    client, entetes_manage, db: Session, make_etude
) -> None:
    etude = make_etude(numero="3732")
    make_etude(numero="3733")
    _avec_json_et_incoherence(db, etude)
    etude_id = etude.id

    reponse = client.delete(f"{RACINE}/{etude_id}", headers=entetes_manage)

    assert reponse.status_code == 204, reponse.text
    db.expire_all()
    assert [e.numero for e in db.scalars(select(Etude))] == ["3733"]
    assert _compter(db, EtudeJson) == 0
    assert _compter(db, Incoherence) == 0
    (evenement,) = evenements_audit(db, action=audit.ACTION_ETUDE_SUPPRESSION)
    assert evenement.cible_id == str(etude_id)
    assert evenement.acteur_id == "membre-gestionnaire"
    assert evenement.details["numero"] == "3732"
    assert client.get(f"{RACINE}/{etude_id}", headers=entetes_manage).status_code == 404


def test_documents_references_exigent_une_confirmation(
    client, entetes_manage, db: Session, make_document
) -> None:
    document = make_document()
    make_document()
    etude_id = document.etude_id

    refus = client.delete(f"{RACINE}/{etude_id}", headers=entetes_manage)

    assert refus.status_code == 422
    details = erreur(refus)["details"]
    assert details["errors"][0]["loc"] == ["query", "confirmation"]
    assert details["errors"][0]["type"] == TYPE_CONFIRMATION_REQUISE
    assert details["documents"] == 2
    assert _compter(db, Document) == 2
    assert evenements_audit(db, action=audit.ACTION_ETUDE_SUPPRESSION) == []

    confirmee = client.delete(
        f"{RACINE}/{etude_id}", headers=entetes_manage, params={"confirmation": "true"}
    )

    assert confirmee.status_code == 204, confirmee.text
    assert _compter(db, Document) == 0
    assert _compter(db, Etude) == 0


def test_convention_cadre_avec_bons_de_commande_refusee_meme_confirmee(
    client, entetes_manage, db: Session, make_etude
) -> None:
    cc = make_etude(numero="4117", type_contrat="CC")
    make_etude(numero="41171", type_contrat="BC", convention_cadre=cc)

    reponse = client.delete(
        f"{RACINE}/{cc.id}", headers=entetes_manage, params={"confirmation": "true"}
    )

    assert reponse.status_code == 409
    details = erreur(reponse)["details"]
    assert details["bons_de_commande"] == ["41171"]
    assert _compter(db, Etude) == 2


def test_bon_de_commande_supprime_sans_toucher_sa_convention_cadre(
    client, entetes_manage, db: Session, make_etude
) -> None:
    cc = make_etude(numero="4117", type_contrat="CC")
    bc = make_etude(numero="41171", type_contrat="BC", convention_cadre=cc)

    assert client.delete(f"{RACINE}/{bc.id}", headers=entetes_manage).status_code == 204
    assert client.delete(f"{RACINE}/{cc.id}", headers=entetes_manage).status_code == 204


def test_suppression_reservee_a_manage(client, entetes_write, db: Session, make_etude) -> None:
    etude = make_etude()

    assert client.delete(f"{RACINE}/{etude.id}", headers=entetes_write).status_code == 403
    assert _compter(db, Etude) == 1


def test_etude_inconnue_404(client, entetes_manage) -> None:
    assert client.delete(f"{RACINE}/999", headers=entetes_manage).status_code == 404


def test_lien_hubspot_vers_la_fiche_transaction(client, entetes_manage, make_etude) -> None:
    etude = make_etude(hubspot_deal_id="123456")

    corps = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()

    assert corps["lien_hubspot"] == (
        f"https://app.hubspot.com/contacts/{PORTAIL_HUBSPOT}/record/0-3/123456"
    )
