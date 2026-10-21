"""Incohérences entre une étude et sa transaction — cahier §5.1.1, MET-15, NFR-04, NFR-06.

Décisions vérifiées ici :

- une incohérence est **détectée** à l'ouverture de la carte, à la resynchronisation et à la
  création refusée ; elle est **listée** dans l'admin et **signalée** sur la carte ;
- elle se **lève d'elle-même** quand la cause disparaît — renommage corrigé dans HubSpot ;
- ETIC Docs **ne renumérote jamais d'office** : l'étude, son JSON et son dossier Drive ne
  bougent pas (l'alignement explicite est couvert par `tests/test_alignement_hubspot.py`) ;
- tant qu'elle persiste, la resynchronisation est **refusée**, mais l'import continue ;
- une vérification qui n'aboutit pas (HubSpot indisponible) **ne lève rien**.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.models import Etude, Incoherence
from app.services import incoherences, synchronisation_action
from tests.aides import erreur, evenements_audit
from tests.conftest import CHEMIN_CARTE_CONTEXTE


@pytest.fixture(autouse=True)
def _carte_liee(liaison_carte, contacts_hubspot) -> None:
    """Chaque test ouvre la carte d'un compte lié ; les associations de contacts répondent."""
    contacts_hubspot()


@pytest.fixture
def carte(requete_carte, entetes_read):
    """Ouverture de la carte sur une transaction, par un compte lié qui détient `read`."""
    return lambda deal_id: requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=deal_id, entetes_droits=entetes_read
    )


def _lignes(db: Session) -> list[Incoherence]:
    db.expire_all()
    return db.query(Incoherence).order_by(Incoherence.id).all()


# --- Détection à l'ouverture de la carte -------------------------------------------------


def test_renommage_signale_sur_la_carte_sans_renumeroter(
    carte, transaction_hubspot, make_etude, db: Session
):
    """MET-15 : bandeau sur la carte, incohérence consignée, étude intacte."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot("0999 - Transaction renommée")

    reponse = carte("DEAL-0421")

    assert reponse.status_code == 200, reponse.text
    (incoherence,) = reponse.json()["incoherences"]
    # La carte ne reçoit que ce que son bandeau affiche : un titre, l'écart côte à côte, la
    # conduite à tenir, et les actions que l'incohérence ferme — ici toutes (MET-10).
    assert set(incoherence) == {
        "id",
        "nature_libelle",
        "comparaison",
        "message",
        "actions_fermees",
    }
    assert incoherence["actions_fermees"] == list(synchronisation_action.ACTIONS)
    assert incoherence["nature_libelle"] == "Transaction renommée"
    assert incoherence["comparaison"] == [
        {"libelle": "Identifiant", "etic_docs": "0421", "hubspot": "0999"}
    ]
    assert "HubSpot" in incoherence["message"]
    # La consultation reste possible (décision : bandeau + consultation).
    assert reponse.json()["etude"]["numero"] == "0421"
    db.expire_all()
    assert db.get(Etude, etude.id).numero == "0421"
    (entree,) = evenements_audit(db, action="incoherence.detection")
    assert entree.acteur_type == "systeme"


def test_une_detection_repetee_ne_duplique_rien(
    carte, transaction_hubspot, make_etude, db: Session
):
    """Un épisode ouvert par nature et par transaction — une seule entrée d'audit."""
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot("0999 - Transaction renommée")

    for _ in range(3):
        carte("DEAL-0421")

    assert len(_lignes(db)) == 1
    assert len(evenements_audit(db, action="incoherence.detection")) == 1


def test_type_de_contrat_modifie_dans_hubspot(carte, transaction_hubspot, make_etude):
    """§5.1.1 : une CC devenue « Convention d'étude » dans HubSpot est une incohérence."""
    make_etude(numero="4117", hubspot_deal_id="DEAL-4117", type_contrat="CC")
    transaction_hubspot("4117 - EDF", type_contrat="CE")

    (incoherence,) = carte("DEAL-4117").json()["incoherences"]

    assert incoherence["nature_libelle"] == "Type de contrat incohérent"


def test_levee_automatique_quand_la_transaction_est_corrigee(
    client,
    carte,
    entetes_manage,
    transaction_hubspot,
    make_etude,
    db: Session,
):
    """Décision : l'incohérence disparaît dès que la cause disparaît — et c'est journalisé."""
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    route = transaction_hubspot("0999 - Transaction renommée")
    carte("DEAL-0421")

    route.side_effect = None
    transaction_hubspot("0421 - Nom corrigé")
    reponse = carte("DEAL-0421")

    assert reponse.json()["incoherences"] == []
    (ligne,) = _lignes(db)
    assert ligne.levee_at is not None
    assert len(evenements_audit(db, action="incoherence.levee")) == 1
    ouvertes = client.get("/api/v1/incoherences", headers=entetes_manage).json()
    toutes = client.get(
        "/api/v1/incoherences", params={"ouvertes_seulement": False}, headers=entetes_manage
    ).json()
    assert ouvertes["total"] == 0
    assert toutes["items"][0]["levee_at"] is not None


def test_hubspot_indisponible_ne_leve_rien(carte, transaction_hubspot, make_etude, db: Session):
    """NFR-06 : « je ne sais pas » ne vaut pas « c'est réglé »."""
    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    route = transaction_hubspot("0999 - Transaction renommée")
    carte("DEAL-0421")

    route.side_effect = None
    transaction_hubspot(statut_http=503)
    reponse = carte("DEAL-0421")

    assert reponse.status_code == 200, reponse.text
    assert [i["nature_libelle"] for i in reponse.json()["incoherences"]] == ["Transaction renommée"]
    assert _lignes(db)[0].levee_at is None


def test_hubspot_lent_ne_retarde_pas_la_carte(
    carte, transaction_hubspot, make_etude, db: Session, monkeypatch
):
    """La relecture de la transaction est bornée : passé le délai, la carte est rendue avec
    les incohérences déjà connues, comme si HubSpot était indisponible (NFR-06)."""
    import asyncio
    import time

    from app.services import etudes

    make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot("0999 - Transaction renommée")
    carte("DEAL-0421")

    async def _lecture_interminable(*_args, **_kwargs):
        await asyncio.sleep(5)
        raise AssertionError("la lecture aurait dû être abandonnée")

    monkeypatch.setattr(etudes, "lire_transaction", _lecture_interminable)
    monkeypatch.setattr(etudes, "DELAI_VERIFICATION_CARTE_SECONDES", 0.05)
    depart = time.monotonic()
    reponse = carte("DEAL-0421")

    assert time.monotonic() - depart < 2
    assert reponse.status_code == 200, reponse.text
    assert [i["nature_libelle"] for i in reponse.json()["incoherences"]] == ["Transaction renommée"]
    assert _lignes(db)[0].levee_at is None


def test_une_carte_sans_etude_ni_incoherence_n_interroge_pas_hubspot(carte, transaction_hubspot):
    """Afficher un état vide ne mérite pas un appel au CRM."""
    route = transaction_hubspot()

    reponse = carte("DEAL-SANS-ETUDE")

    assert reponse.json()["etude"] is None
    assert route.call_count == 0


# --- Identifiant en double ---------------------------------------------------------------


def test_doublon_signale_puis_leve_a_l_ouverture_de_la_carte(
    client,
    carte,
    entetes_manage,
    transaction_hubspot,
    make_etude,
    db: Session,
):
    """La transaction refusée garde son bandeau jusqu'à ce que son nom soit corrigé."""
    make_etude(numero="3732", hubspot_deal_id="DEAL-A")
    route = transaction_hubspot(transactions={"DEAL-B": ("3732 - Autre étude", "CE")})
    client.post("/api/v1/etudes", headers=entetes_manage, json={"hubspot_deal_id": "DEAL-B"})

    signale = carte("DEAL-B").json()
    assert [i["nature_libelle"] for i in signale["incoherences"]] == [
        "Identifiant d'étude déjà attribué"
    ]

    route.side_effect = None
    transaction_hubspot(transactions={"DEAL-B": ("3733 - Autre étude", "CE")})
    corrige = carte("DEAL-B").json()

    assert corrige["incoherences"] == []
    assert corrige["etude"] is None
    assert len(evenements_audit(db, action="incoherence.levee")) == 1


# --- Écritures bloquées, import compris --------------------------------------------------


def test_la_resynchronisation_est_refusee_et_l_incoherence_consignee(
    client, entetes_manage, sources_externes, make_etude, db: Session
):
    """Décision : écritures bloquées tant que l'écart persiste — mais le constat survit au 409."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    sources_externes("0999 - Transaction renommée")

    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reponse.status_code == 409
    assert erreur(reponse)["code"] == "study_number_mismatch"
    assert [ligne.nature for ligne in _lignes(db)] == ["numero_divergent"]
    assert evenements_audit(db, action="json.resynchronisation") == []


def test_la_resynchronisation_leve_une_incoherence_corrigee(
    client, entetes_manage, transaction_hubspot, make_etude, db: Session
):
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    route = transaction_hubspot("0999 - Renommée")
    client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    route.side_effect = None
    transaction_hubspot("0421 - Corrigée")
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert _lignes(db)[0].levee_at is not None


def test_l_import_est_refuse_par_une_incoherence(
    client,
    entetes_manage,
    sources_externes,
    make_etude,
    make_type_document,
    drive_simule,
    db: Session,
):
    """Décision du 2026-09-24 (cahier §5.1.1) : l'import suit MET-10 comme toute autre action.

    Il était auparavant maintenu, la resynchronisation sautée, parce que le dossier Drive était
    désigné par l'identifiant **en base** (`0421 - CE`). Les documents intervenants, dont le
    dossier est nommé depuis HubSpot (MET-18), ont périmé ce motif : une seule règle, et
    l'incohérence reste consignée pour être corrigée.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    type_document = make_type_document(code="CX")
    sources_externes("0999 - Transaction renommée")

    reponse = client.post(
        "/api/v1/documents",
        headers=entetes_manage,
        files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
        data={"etude_id": etude.id, "type_document_id": type_document.id, "statut": "brouillon"},
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["code"] == "study_number_mismatch"
    assert drive_simule.fichiers == []
    assert evenements_audit(db, action="json.resynchronisation") == []
    assert evenements_audit(db, action="document.import") == []
    assert [ligne.nature for ligne in _lignes(db)] == ["numero_divergent"]


# --- Écran d'administration --------------------------------------------------------------


def test_l_ecran_filtre_par_etude(client, entetes_manage, make_etude, db: Session):
    premiere = make_etude(numero="0421")
    seconde = make_etude(numero="0422")
    for etude in (premiere, seconde):
        incoherences.synchroniser(
            db,
            hubspot_deal_id=etude.hubspot_deal_id,
            natures_verifiees=incoherences.NATURES_ETUDE_EXISTANTE,
            constats=[
                incoherences.Constat(
                    nature="numero_divergent",
                    etude_id=etude.id,
                    details={"numero_en_base": etude.numero, "numero_derive": "0999"},
                )
            ],
        )
    db.commit()

    reponse = client.get(
        "/api/v1/incoherences", params={"etude": seconde.id}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert [i["etude_numero"] for i in reponse.json()["items"]] == ["0422"]


def test_la_liste_des_etudes_compte_les_incoherences_ouvertes(
    client, entetes_manage, make_etude, db: Session
):
    """Seules les incohérences ouvertes comptent : un épisode levé ne signale plus l'étude."""
    signalee = make_etude(numero="0421")
    corrigee = make_etude(numero="0422")
    make_etude(numero="0423")
    db.add_all(
        [
            Incoherence(
                nature="numero_divergent",
                hubspot_deal_id=signalee.hubspot_deal_id,
                etude_id=signalee.id,
            ),
            Incoherence(
                nature="type_contradictoire",
                hubspot_deal_id=signalee.hubspot_deal_id,
                etude_id=signalee.id,
            ),
            Incoherence(
                nature="numero_divergent",
                hubspot_deal_id=corrigee.hubspot_deal_id,
                etude_id=corrigee.id,
                levee_at=datetime.now(UTC),
            ),
        ]
    )
    db.commit()

    reponse = client.get("/api/v1/etudes", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert {i["numero"]: i["incoherences_ouvertes"] for i in reponse.json()["items"]} == {
        "0421": 2,
        "0422": 0,
        "0423": 0,
    }


def test_l_ecran_est_en_lecture_seule(client, entetes_manage):
    """Aucune correction dans ETIC Docs : aucune route d'écriture sur les incohérences."""
    for methode in ("POST", "PUT", "PATCH", "DELETE"):
        assert (
            client.request(methode, "/api/v1/incoherences", headers=entetes_manage).status_code
            == 405
        )


def test_l_ecran_exige_un_droit_de_lecture(client):
    assert client.get("/api/v1/incoherences").status_code == 401


def test_deux_detections_concurrentes_ne_creent_qu_un_episode(db: Session, make_etude):
    """L'index unique partiel tranche entre deux vérifications simultanées."""
    etude = make_etude(numero="0421")
    constat = incoherences.Constat(
        nature="numero_divergent", etude_id=etude.id, details={"numero_derive": "0999"}
    )
    db.add(
        Incoherence(
            nature="numero_divergent", hubspot_deal_id=etude.hubspot_deal_id, etude_id=etude.id
        )
    )
    db.commit()

    # Simule une vérification qui n'a pas encore vu l'épisode ouvert par l'autre.
    ouvert = incoherences._ouvrir(
        db,
        hubspot_deal_id=etude.hubspot_deal_id,
        constat=constat,
        maintenant=_lignes(db)[0].detectee_at,
        request=None,
    )
    db.commit()

    assert len(_lignes(db)) == 1
    assert ouvert.id == _lignes(db)[0].id
