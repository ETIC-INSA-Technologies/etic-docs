"""Auteur d'un document : le membre ETIC Members qui l'a importé ou généré (`documents.cree_par`).

Le `membre_id` est posé à l'écriture et repris du journal d'audit pour les documents antérieurs
(migration `0049`) ; le nom est lu dans l'annuaire au moment de servir le document — liste de
l'admin, aperçu de la carte —, jamais stocké, et son absence ne fait échouer aucune lecture.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import respx
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Document, EvenementAudit
from app.services import noms_membres
from tests.aides import charger_module
from tests.conftest import CHEMIN_CARTE_RESUME, MOTIF_MEMBRE_ANNUAIRE

DOCUMENTS = "/api/v1/documents"

#: Identifiants de l'annuaire : des UUID, seuls servis par `GET /directory/members/{id}`.
ADA = "00000000-0000-4000-8000-00000000000a"
PARTI = "00000000-0000-4000-8000-00000000000b"
LENT = "00000000-0000-4000-8000-00000000000c"

M0049 = charger_module(
    Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0049_auteur_documents.py"
)


@pytest.fixture(autouse=True)
def _hubspot(sources_externes) -> None:
    """L'import resynchronise d'abord le JSON d'étude (§5.1.1) : HubSpot doit répondre."""
    sources_externes()


def _importer(client, entetes, etude, type_document):
    reponse = client.post(
        DOCUMENTS,
        headers=entetes,
        files={"fichier": ("convention.pdf", b"%PDF-1.7", "application/pdf")},
        data={"etude_id": etude.id, "type_document_id": type_document.id, "statut": "brouillon"},
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def _appels_annuaire(routeur: respx.MockRouter) -> int:
    chemins = (appel.request.url.path for appel in routeur.calls)
    return sum(1 for chemin in chemins if re.match(MOTIF_MEMBRE_ANNUAIRE, chemin))


def test_l_import_garde_son_auteur_nomme_par_sa_session(
    client, entetes_manage, make_etude, type_reference, drive_simule, respx_router, db: Session
):
    """Le nom de l'auteur est celui de sa session (`nom_affichage`) : ni la réponse ni la liste
    qui suit n'appellent l'annuaire."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    corps = _importer(client, entetes_manage, etude, type_reference("CE"))

    assert db.get(Document, corps["id"]).cree_par == "membre-gestionnaire", "en base : l'id seul"
    assert (corps["cree_par"], corps["cree_par_nom"]) == ("membre-gestionnaire", "Camille Gestion")
    (ligne,) = client.get(DOCUMENTS, params={"etude": etude.id}, headers=entetes_manage).json()[
        "items"
    ]
    assert ligne["cree_par_nom"] == "Camille Gestion"
    assert _appels_annuaire(respx_router) == 0


def test_une_ecriture_reprend_le_nom_que_le_cache_connait(
    client, entetes_manage, make_document, noms_annuaire, respx_router
):
    document = make_document(cree_par=ADA)
    noms_annuaire[ADA] = "Ada Lovelace"
    client.get(DOCUMENTS, headers=entetes_manage)

    reponse = client.patch(
        f"{DOCUMENTS}/{document.id}/statut", json={"statut": "envoye"}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["cree_par_nom"] == "Ada Lovelace"
    assert _appels_annuaire(respx_router) == 1, "le nom vient du cache"


def test_l_apercu_de_la_carte_nomme_l_auteur(
    requete_carte, entetes_read, liaison_carte, make_etude, make_document, noms_annuaire
):
    etude = make_etude(hubspot_deal_id="DEAL-AUTEUR")
    make_document(etude=etude, cree_par=ADA)
    make_document(etude=etude)
    noms_annuaire[ADA] = "Ada Lovelace"

    reponse = requete_carte(
        CHEMIN_CARTE_RESUME, hubspot_deal_id="DEAL-AUTEUR", entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    documents = reponse.json()["documents"]
    assert sorted(document["cree_par_nom"] or "" for document in documents) == ["", "Ada Lovelace"]
    assert all("cree_par" not in document for document in documents), "le nom seul est servi"


def test_un_annuaire_en_panne_laisse_la_liste_sans_nom(
    client, entetes_manage, make_document, noms_annuaire, caplog
):
    make_document(cree_par=ADA)
    noms_annuaire[ADA] = 503

    with caplog.at_level(logging.WARNING, logger="app.services.noms_membres"):
        reponse = client.get(DOCUMENTS, headers=entetes_manage)

    assert reponse.status_code == 200, "un nom n'est qu'un confort de lecture (NFR-06)"
    (ligne,) = reponse.json()["items"]
    assert (ligne["cree_par"], ligne["cree_par_nom"]) == (ADA, None)
    assert "noms de membres non lus" in caplog.text
    assert ADA not in caplog.text, "aucun identifiant dans le journal"


def test_un_identifiant_hors_annuaire_n_est_pas_demande(
    client, entetes_manage, make_document, respx_router, caplog
):
    """Un `membre_id` qui n'est pas un UUID ferait répondre `422` à l'annuaire, journalisé comme
    un défaut de configuration : il n'est pas demandé, et reste sans nom."""
    make_document(cree_par="membre-local")

    with caplog.at_level(logging.WARNING):
        (ligne,) = client.get(DOCUMENTS, headers=entetes_manage).json()["items"]

    assert ligne["cree_par_nom"] is None
    assert _appels_annuaire(respx_router) == 0
    assert "refus_de_configuration" not in caplog.text


def test_un_nom_lu_ou_un_membre_inconnu_ne_sont_pas_relus(
    client, entetes_manage, make_document, noms_annuaire, respx_router
):
    make_document(cree_par=ADA)
    make_document(cree_par=ADA)
    make_document(cree_par=PARTI)
    noms_annuaire[ADA] = "Ada Lovelace"

    for _ in range(2):
        items = client.get(DOCUMENTS, headers=entetes_manage).json()["items"]

    assert sorted(ligne["cree_par_nom"] or "" for ligne in items) == [
        "",
        "Ada Lovelace",
        "Ada Lovelace",
    ]
    assert _appels_annuaire(respx_router) == 2, "un appel par membre, puis le cache"


def test_un_echec_de_lecture_est_retenu_une_minute(
    client, entetes_manage, make_document, noms_annuaire, respx_router
):
    """Une panne de l'annuaire ne coûte pas le délai de lecture à chaque affichage ; passé le
    délai de l'échec, le membre est relu."""
    make_document(cree_par=ADA)
    noms_annuaire[ADA] = 503
    client.get(DOCUMENTS, headers=entetes_manage)
    noms_annuaire[ADA] = "Ada Lovelace"

    (ligne,) = client.get(DOCUMENTS, headers=entetes_manage).json()["items"]
    assert ligne["cree_par_nom"] is None
    appels_pendant_l_echec = _appels_annuaire(respx_router)

    noms_membres.vider_cache_noms()  # l'échec a expiré
    (ligne,) = client.get(DOCUMENTS, headers=entetes_manage).json()["items"]

    assert ligne["cree_par_nom"] == "Ada Lovelace"
    assert _appels_annuaire(respx_router) == appels_pendant_l_echec + 1


async def test_un_membre_trop_lent_ne_fait_pas_perdre_les_autres(monkeypatch) -> None:
    class Annuaire:
        async def nom_membre(self, membre_id: str) -> str | None:
            if membre_id == LENT:
                await asyncio.sleep(10)
            return "Ada Lovelace"

    monkeypatch.setattr(noms_membres, "DELAI_LECTURE_SECONDES", 0.05)

    noms = await noms_membres.lire([ADA, LENT], annuaire=Annuaire())  # type: ignore[arg-type]

    assert noms == {ADA: "Ada Lovelace"}
    assert noms_membres.connus([ADA, LENT]) == {ADA: "Ada Lovelace"}, (
        "le nom lu à temps est gardé, le membre en retard n'est pas relu tout de suite"
    )


def test_le_motif_de_l_annuaire_ne_capte_pas_la_liste_des_membres() -> None:
    """La route par défaut des tests ne doit pas masquer `GET /directory/members`."""
    assert re.match(MOTIF_MEMBRE_ANNUAIRE, "/api/ext/v1/directory/members") is None


# --- Migration 0049 : reprise des auteurs depuis le journal d'audit --------------------------


def _evenement(db: Session, document: Document, action: str, acteur: str | None, heure: int):
    db.add(
        EvenementAudit(
            horodatage=datetime(2026, 10, 1, heure, tzinfo=UTC),
            acteur_type="membre" if acteur else "systeme",
            acteur_id=acteur,
            action=action,
            cible_type="document",
            cible_id=str(document.id),
        )
    )


def test_0049_chaque_document_recoit_l_auteur_de_son_dernier_import_ou_generation(
    db: Session, make_document
):
    regenere, importe, sans_trace = make_document(), make_document(), make_document()
    _evenement(db, regenere, "document.generation", "M-PREMIER", 9)
    _evenement(db, regenere, "document.generation", "M-SECOND", 10)
    _evenement(db, regenere, "document.statut", "M-STATUT", 11)
    _evenement(db, importe, "document.import", "M-IMPORT", 9)
    _evenement(db, sans_trace, "document.statut", "M-STATUT", 9)
    _evenement(db, sans_trace, "document.generation", None, 10)
    db.commit()

    db.execute(text(M0049.REPRISE_AUTEURS))
    db.commit()
    db.expire_all()

    assert [db.get(Document, d.id).cree_par for d in (regenere, importe, sans_trace)] == [
        "M-SECOND",
        "M-IMPORT",
        None,
    ]
