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
from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import incoherences, synchronisation_action
from tests.aides import evenements_audit
from tests.phasage_exemples import PDF_PHASAGE, extraction_complete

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


# --- Exception de MET-10 : le phasage face à sa propre incohérence (2026-10-04) ------------


def _ouvrir_phasage_incoherent(client, entetes_manage, etude) -> None:
    """Édition d'une étude **sans JSON** dont la phase vend 4 JEH à 1 € contre 12 300 € signés :
    `phasage_incoherent` s'ouvre et survit à toute resynchronisation."""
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


async def _agir(db: Session, etude_id: int, principal: Principal, action: str):
    return await synchronisation_action.resynchroniser_avant(
        db, etude_id=etude_id, action=action, principal=principal
    )


async def test_met10_un_phasage_incoherent_seul_n_empeche_pas_de_reprendre_le_phasage(
    db: Session,
    make_etude,
    principal_manage,
    transaction_hubspot,
    contacts_hubspot,
    client,
    entetes_manage,
) -> None:
    """C'est en reprenant le phasage qu'on corrige son incohérence : l'action est admise, et
    l'incohérence reste ouverte jusqu'à ce qu'une analyse cohérente soit appliquée."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": "13790", "total_signe_sans_frais": "12300"})
    contacts_hubspot(CONTACTS)
    _ouvrir_phasage_incoherent(client, entetes_manage, etude)

    _, modele = await _agir(db, etude.id, principal_manage, synchronisation_action.ACTION_PHASAGE)

    assert modele.etude.numero == "0421"
    assert [i.nature for i in incoherences.ouvertes_pour_transaction(db, "DEAL-0421")] == [
        "phasage_incoherent"
    ]


@pytest.mark.parametrize(
    "action",
    [
        synchronisation_action.ACTION_GENERATION,
        synchronisation_action.ACTION_RETRIBUTION,
        synchronisation_action.ACTION_IMPORT,
    ],
)
async def test_met10_un_phasage_incoherent_refuse_toujours_les_autres_actions(
    db: Session,
    make_etude,
    principal_manage,
    transaction_hubspot,
    contacts_hubspot,
    client,
    entetes_manage,
    action: str,
) -> None:
    """La génération, la rétribution et l'import produiraient ou classeraient un document sur un
    phasage faux : l'exception ne les couvre pas."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": "13790", "total_signe_sans_frais": "12300"})
    contacts_hubspot(CONTACTS)
    _ouvrir_phasage_incoherent(client, entetes_manage, etude)

    with pytest.raises(AppError) as capture:
        await _agir(db, etude.id, principal_manage, action)

    assert capture.value.details["raison"] == synchronisation_action.RAISON_ETUDE_INCOHERENTE
    assert capture.value.details["natures"] == ["phasage_incoherent"]


async def test_met10_une_autre_nature_ouverte_refuse_aussi_le_phasage(
    db: Session,
    make_etude,
    principal_manage,
    transaction_hubspot,
    contacts_hubspot,
    client,
    entetes_manage,
) -> None:
    """L'exception vaut pour `phasage_incoherent` **seule** : un identifiant revendiqué par une
    autre transaction, ouvert en même temps et que la resynchronisation ne lève pas, refuse le
    phasage comme le reste — et le refus cite les deux natures."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": "13790", "total_signe_sans_frais": "12300"})
    contacts_hubspot(CONTACTS)
    _ouvrir_phasage_incoherent(client, entetes_manage, etude)
    incoherences.synchroniser(
        db,
        hubspot_deal_id="DEAL-0421",
        natures_verifiees=incoherences.NATURES_SANS_ETUDE,
        constats=[incoherences.Constat(nature="identifiant_en_double", etude_id=None)],
    )
    db.commit()

    with pytest.raises(AppError) as capture:
        await _agir(db, etude.id, principal_manage, synchronisation_action.ACTION_PHASAGE)

    assert capture.value.details["raison"] == synchronisation_action.RAISON_ETUDE_INCOHERENTE
    assert sorted(capture.value.details["natures"]) == [
        "identifiant_en_double",
        "phasage_incoherent",
    ]


async def test_met10_une_transaction_renommee_refuse_aussi_le_phasage(
    db: Session, make_etude, principal_manage, transaction_hubspot, contacts_hubspot
) -> None:
    """Les natures que la resynchronisation refuse elle-même ne connaissent aucune exception."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot("9999 - Autre étude")
    contacts_hubspot(CONTACTS)

    with pytest.raises(AppError) as capture:
        await _agir(db, etude.id, principal_manage, synchronisation_action.ACTION_PHASAGE)

    assert capture.value.code == "study_number_mismatch"


# --- Bout en bout : reprendre le phasage lève l'incohérence (MET-10, PHA-06) ----------------

#: Contacts et propriétés concordant avec `extraction_complete` : 20 JEH, 6400 € signés.
JEANNE = ("C-1", ("intervenant",), {"firstname": "Jeanne", "lastname": "Martin"})
PAUL = ("C-2", ("intervenant",), {"firstname": "Paul", "lastname": "Ferrand"})
PROPRIETES_CONCORDANTES = {"nombre_de_jeh": "20", "total_signe_sans_frais": "6400"}


@pytest.fixture
def phasage_pret(
    make_etude,
    make_type_document,
    transaction_hubspot,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    drive_simule,
    ia_factice,
):
    """Une étude prête à recevoir un phasage complet (même chemin que `test_analyse_phasage`)."""
    make_type_document(
        code="PT", libelle="Phasage technique", famille="autre", role_destinataire="intervenant"
    )
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes=PROPRIETES_CONCORDANTES)
    contacts_hubspot((JEANNE, PAUL))
    entreprise_hubspot()
    officiers_annuaire()
    return etude


def _deposer_phasage(client, entetes_manage, etude, ia_factice, extraction=None):
    """Dépôt depuis l'admin ; l'IA factice rend `extraction` (le phasage complet par défaut)."""
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction or extraction_complete()))
    return client.post(
        "/api/v1/phasage",
        headers=entetes_manage,
        files={"fichier": ("phasage.pdf", PDF_PHASAGE, "application/pdf")},
        data={"etude_id": etude.id},
    )


def _poser_phases_incoherentes(db: Session, etude) -> None:
    """Phases d'un phasage précédent qui ne valent plus la transaction (4 JEH contre 20) —
    l'état où laisse un avenant passé dans HubSpot. Écrites hors API, directement en base."""
    db.expire_all()
    ligne = db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one()
    ligne.payload = {
        **ligne.payload,
        "phases": [
            {
                "numero": 1,
                "titre": "Ancien phasage",
                "nb_jeh": 4,
                "prix_jeh": 320.0,
                "intervenants": [{"hubspot_contact_id": "C-1", "nb_jeh": 4}],
            }
        ],
    }
    db.commit()


@pytest.mark.xfail(
    strict=True,
    reason="analyse_phasage._ecrire_application ne rejoue pas le contrôle d'incohérence après "
    "l'écriture : phasage_incoherent reste ouverte jusqu'à la resynchronisation suivante",
)
def test_met10_appliquer_une_analyse_coherente_leve_le_phasage_incoherent(
    db: Session, phasage_pret, client, entetes_manage, ia_factice
) -> None:
    etude = phasage_pret
    assert _deposer_phasage(client, entetes_manage, etude, ia_factice).status_code == 200
    _poser_phases_incoherentes(db, etude)

    reponse = client.post(f"/api/v1/phasage/{etude.id}/appliquer", headers=entetes_manage)

    # L'exception de MET-10 admet l'application malgré l'incohérence ouverte…
    assert reponse.status_code == 200, reponse.text
    assert "phasage_incoherent" in {
        e.details["nature"] for e in evenements_audit(db, action="incoherence.detection")
    }
    # … et l'analyse cohérente, une fois appliquée, la lève.
    db.expire_all()
    assert incoherences.ouvertes_pour_transaction(db, "DEAL-0421") == []


@pytest.mark.xfail(
    strict=True,
    reason="le dépôt passe par documents.importer, qui se resynchronise avec ACTION_IMPORT et "
    "non ACTION_PHASAGE : l'exception de MET-10 ne le couvre pas encore",
)
def test_met10_deposer_un_phasage_reste_possible_malgre_un_phasage_incoherent(
    db: Session, phasage_pret, client, entetes_manage, ia_factice
) -> None:
    etude = phasage_pret
    resynchronisation = client.post(
        f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage
    )
    assert resynchronisation.status_code == 200, resynchronisation.text
    _poser_phases_incoherentes(db, etude)

    reponse = _deposer_phasage(client, entetes_manage, etude, ia_factice)

    assert reponse.status_code == 200, reponse.text


def test_pha04_une_phase_mal_repartie_met_l_analyse_en_attente_avec_l_ecart_nomme(
    db: Session, phasage_pret, client, entetes_manage, ia_factice
) -> None:
    """Même règle que l'incohérence du JSON (MET-17) : Paul passe de 3 à 2 JEH sur la phase 1,
    qui en vend 8. Les totaux restent concordants (le total vient des phases), donc seul ce
    contrôle échoue. Ce test irait plus naturellement dans `test_analyse_phasage.py`."""
    etude = phasage_pret
    extraction = extraction_complete()
    extraction["phases"][0]["intervenants"][1]["nb_jeh"] = 2

    assert (
        _deposer_phasage(client, entetes_manage, etude, ia_factice, extraction).status_code == 200
    )

    analyse = client.get(f"/api/v1/phasage/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert analyse["etat"] == "en_attente"
    assert analyse["ecarts"] == [
        {
            "ecart": "repartition_jeh_phase",
            "ecart_libelle": "Répartition des JEH d'une phase",
            "valeurs": {
                "etic_docs": ["Phase 1 : 7 JEH répartis sur 8"],
                "hubspot": "—",
                "phases": [{"numero": 1, "nb_jeh": 8, "nb_jeh_repartis": 7, "doublons": []}],
            },
        }
    ]
