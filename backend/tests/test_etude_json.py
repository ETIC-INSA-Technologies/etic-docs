"""JSON d'étude — validation, recalcul, versionnement (MET-06, MET-07, MET-11, ADM-05).

Les tests passent par l'API (`PUT /api/v1/etudes/{id}/json`) chaque fois que c'est possible :
c'est la surface que le front consomme, et c'est elle qui doit rejeter, recalculer et
journaliser. Le schéma est sollicité directement là où l'API ne permet pas d'atteindre le
cas (relecture d'une version, payload non-objet).

L'édition confirmée relit la transaction pour contrôler la cohérence (MET-17) : HubSpot est
donc déclaré pour tout le fichier, dans un état **cohérent avec un JSON vide** (aucun montant,
aucune date, aucun contact associé). Un test qui veut une divergence la provoque lui-même ;
le contrôle d'incohérence, lui, a son fichier (`test_edition_json.py`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.core.errors import AppError
from app.models import EtudeJson
from app.schemas.etude_json import (
    SCHEMA_VERSION_COURANTE,
    payload_normalise,
    valider_payload,
)
from tests.aides import erreur, evenements_audit

#: Bloc `etude` complet, pour les tests qui valident le schéma directement (sans le serveur, qui
#: le réécrit depuis la base).
ETUDE: dict[str, Any] = {
    "numero": "0421",
    "hubspot_deal_id": "DEAL-0421",
    "type_contrat": "CE",
    "titre": "Refonte",
}


@pytest.fixture(autouse=True)
def _hubspot_coherent(transaction_hubspot, contacts_hubspot) -> None:
    """Transaction sans montant ni date, sans contact associé : cohérente avec un JSON vide."""
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot()


def _version_lue(client: TestClient, entetes: dict[str, str], etude_id: int) -> str | None:
    """`updated_at` servi par `GET /etudes/{id}/json`, `None` sans JSON : le verrou optimiste de
    l'édition, renvoyé tel quel comme le fait l'admin."""
    lu = client.get(f"/api/v1/etudes/{etude_id}/json", headers=entetes)
    return lu.json()["updated_at"] if lu.status_code == 200 else None


def _mettre(
    client: TestClient,
    entetes: dict[str, str],
    etude_id: int,
    payload: dict[str, Any],
    *,
    confirmation: bool = True,
) -> Any:
    """`PUT` d'une édition — confirmée par défaut, l'absence de confirmation ayant son test."""
    return client.put(
        f"/api/v1/etudes/{etude_id}/json",
        json={
            "payload": payload,
            "confirmation": confirmation,
            "updated_at_lu": _version_lue(client, entetes, etude_id),
        },
        headers=entetes,
    )


def _ligne(db: Session, etude_id: int) -> EtudeJson:
    db.expire_all()
    ligne = db.query(EtudeJson).filter(EtudeJson.etude_id == etude_id).one()
    return ligne


# --- MET-06 : champs calculés recalculés, valeurs fournies ignorées ----------------------


def test_met06_champs_calcules_recalcules(client, entetes_manage, make_etude, db) -> None:
    """MET-06 : `prix_phase`, `prix_total` et `nb_jeh_total` sont recalculés, pas repris."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {
            "phases": [
                {
                    "numero": 1,
                    "titre": "Cadrage",
                    "nb_jeh": 10,
                    "prix_jeh": 100.0,
                    "prix_phase": 999999.0,
                },
                {
                    "numero": 2,
                    "titre": "Réalisation",
                    "nb_jeh": 5,
                    "prix_jeh": 120.0,
                    "prix_phase": 0.01,
                },
            ],
            "totaux": {"prix_total": 1.0, "nb_jeh_total": 3},
        },
    )

    assert reponse.status_code == 200, reponse.text
    payload = reponse.json()["payload"]
    assert [phase["prix_phase"] for phase in payload["phases"]] == [1000.0, 600.0]
    assert payload["totaux"]["prix_total"] == 1600.0
    assert payload["totaux"]["nb_jeh_total"] == 15

    persiste = _ligne(db, etude.id).payload
    assert persiste["totaux"] == {
        "prix_total": 1600.0,
        "nb_jeh_total": 15,
        "nb_jeh_factures": 15,
        "jeh_par_intervenant": [],
    }


def test_met06_valeur_negative_fournie_pour_un_champ_calcule_devrait_etre_ignoree(
    client, entetes_manage, make_etude
) -> None:
    """MET-06 : une valeur *négative* sur un champ calculé devrait être ignorée, pas rejetée."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {
            "phases": [
                {
                    "numero": 1,
                    "titre": "Cadrage",
                    "nb_jeh": 10,
                    "prix_jeh": 100.0,
                    "prix_phase": -1.0,
                }
            ],
            "totaux": {"prix_total": -1.0, "nb_jeh_total": -1},
        },
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["payload"]["totaux"]["prix_total"] == 1000.0


def test_met06_recalcul_impossible_a_contourner_en_construisant_le_modele() -> None:
    """MET-06 : le recalcul vit dans un `model_validator` — aucun chemin ne l'évite."""
    modele = valider_payload(
        {
            "etude": ETUDE,
            "sync": {"synchronise_le": "2026-01-01T00:00:00+00:00"},
            "phases": [{"numero": 1, "titre": "P", "nb_jeh": 2, "prix_jeh": 50.0}],
            "totaux": {"prix_total": 7.0, "nb_jeh_total": 99},
        }
    )

    assert modele.phases[0].prix_phase == 100.0
    assert modele.totaux.prix_total == 100.0
    assert modele.totaux.nb_jeh_total == 2


def _phase_en_semaines(signature: str | None, **phase: Any):
    return valider_payload(
        {
            "etude": ETUDE,
            "sync": {"synchronise_le": "2026-01-01T00:00:00+00:00"},
            "dates": {"signature": signature},
            "phases": [{"numero": 1, "titre": "P", "nb_jeh": 2, **phase}],
        }
    ).phases[0]


@pytest.mark.parametrize(
    ("signature", "attendu"),
    [
        pytest.param("2026-10-07", ("2026-10-19", "2026-10-30"), id="mercredi"),
        pytest.param("2026-10-12", ("2026-10-19", "2026-10-30"), id="lundi_meme"),
        pytest.param("2026-10-18", ("2026-10-26", "2026-11-06"), id="dimanche"),
        pytest.param(None, (None, None), id="sans_signature"),
    ],
)
def test_met06_les_dates_d_une_phase_en_semaines_se_calculent_depuis_la_signature(
    signature, attendu
) -> None:
    """CA de MET-06 (amendé le 2026-10-05) : semaines 2 à 3 → du lundi de la semaine 2 au
    vendredi de la semaine 3, la semaine 1 commençant le lundi qui suit la signature."""
    phase = _phase_en_semaines(signature, semaine_debut=2, semaine_fin=3)

    dates = tuple(None if d is None else d.isoformat() for d in (phase.date_debut, phase.date_fin))
    assert dates == attendu


def test_met06_des_dates_fournies_pour_une_phase_en_semaines_sont_recalculees() -> None:
    """Les semaines font foi : une date saisie à côté est remplacée, comme tout champ calculé."""
    phase = _phase_en_semaines(
        "2026-10-07",
        semaine_debut=1,
        semaine_fin=1,
        date_debut="2026-01-01",
        date_fin="2025-01-01",
    )

    assert (phase.date_debut.isoformat(), phase.date_fin.isoformat()) == (
        "2026-10-12",
        "2026-10-16",
    )


@pytest.mark.parametrize(
    "semaines",
    [{"semaine_debut": 2}, {"semaine_debut": 3, "semaine_fin": 2}, {"semaine_debut": 0}],
    ids=["fin_absente", "fin_avant_debut", "semaine_nulle"],
)
def test_met07_des_semaines_incoherentes_sont_rejetees(semaines) -> None:
    """Une phase située en semaines porte ses deux semaines, dans l'ordre, à partir de 1."""
    with pytest.raises(AppError):
        _phase_en_semaines("2026-10-07", **semaines)


def test_met13_identite_de_l_etude_reecrite_par_le_serveur(
    client, entetes_manage, make_etude, db
) -> None:
    """MET-13 : l'éditeur JSON n'est pas une seconde voie d'attribution du numéro."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {"etude": {"numero": "9999", "hubspot_deal_id": "DEAL-PIRATE"}},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["payload"]["etude"] == {
        "numero": "0421",
        "hubspot_deal_id": "DEAL-0421",
        "type_contrat": "CE",
        "titre": None,
    }
    assert _ligne(db, etude.id).payload["etude"]["numero"] == "0421"


def test_met08_metadonnees_de_fraicheur_posees_par_le_serveur(
    client, entetes_manage, make_etude, db
) -> None:
    """MET-08 : une synchronisation déclarée par le client ne prouverait rien — le serveur
    pose la fraîcheur. Un JSON créé par l'admin n'a rien lu de HubSpot : pas de bloc `sync`,
    pas de `sync_at`, et il est périmé."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {"sync": {"synchronise_le": "2000-01-01T00:00:00+00:00"}},
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["payload"]["sync"] is None
    assert charge["fraicheur"]["sync_at"] is None
    assert charge["fraicheur"]["age_secondes"] is None
    assert charge["fraicheur"]["perimee"] is True
    ligne = _ligne(db, etude.id)
    assert "sync" not in ligne.payload
    assert ligne.sync_at is None


# --- MET-07 : rejet explicite d'un JSON invalide ------------------------------------------


@pytest.mark.parametrize(
    ("cas", "payload"),
    [
        ("cle-inconnue", {"cle_inventee": 1}),
        ("phase-sans-titre", {"phases": [{"numero": 1, "nb_jeh": 1}]}),
        ("phase-numero-zero", {"phases": [{"numero": 0, "titre": "P", "nb_jeh": 1}]}),
        ("nb-jeh-negatif", {"phases": [{"numero": 1, "titre": "P", "nb_jeh": -1}]}),
        (
            "prix-jeh-negatif",
            {"phases": [{"numero": 1, "titre": "P", "nb_jeh": 1, "prix_jeh": -5}]},
        ),
        ("montant-non-numerique", {"transaction": {"montant_frais_gestion": "deux cents"}}),
        ("livrable-sans-nom", {"livrables": [{"fonctionnalites": "x"}]}),
        ("cle-inconnue-imbriquee", {"synthese": {"description": "d", "autre": 1}}),
    ],
)
def test_met07_json_invalide_rejete_explicitement(
    client, entetes_manage, make_etude, db, cas: str, payload: dict[str, Any]
) -> None:
    """MET-07 : rejet explicite `json_schema_invalid` (422), champs fautifs signalés."""
    etude = make_etude()

    reponse = _mettre(client, entetes_manage, etude.id, payload)

    assert reponse.status_code == 422, f"{cas} : {reponse.text}"
    corps = erreur(reponse)
    assert corps["code"] == "json_schema_invalid"
    assert corps["details"]["erreurs"], f"{cas} : aucun champ fautif signalé"
    assert all({"champ", "type", "message"} <= set(e) for e in corps["details"]["erreurs"])


@pytest.mark.parametrize(
    ("cas", "dates"),
    [
        ("date-format-local", {"signature": "01/09/2026"}),
        ("date-avec-heure", {"signature": "2026-09-01T10:00:00"}),
        ("fin-avant-signature", {"signature": "2026-09-01", "fin_etude": "2026-08-01"}),
    ],
)
def test_met07_dates_invalides_rejetees_par_le_schema(cas: str, dates: dict[str, Any]) -> None:
    """MET-07 : le bloc `dates` vient de HubSpot et ne s'édite pas par l'API — son contrôle
    se vérifie donc directement sur le schéma, qui reste le garde-fou de toute écriture."""
    with pytest.raises(AppError) as exc:
        valider_payload(
            {
                "etude": ETUDE,
                "dates": dates,
                "sync": {"synchronise_le": "2026-01-01T00:00:00+00:00"},
            }
        )
    assert exc.value.code == "json_schema_invalid", cas


def test_met07_rejet_avant_toute_ecriture(client, entetes_manage, make_etude, db) -> None:
    """MET-07/NFR-04 : un rejet ne laisse ni ligne JSON ni entrée d'audit."""
    etude = make_etude()

    assert _mettre(client, entetes_manage, etude.id, {"cle_inventee": 1}).status_code == 422

    db.expire_all()
    assert db.query(EtudeJson).count() == 0
    assert list(evenements_audit(db)) == []


def test_met07_details_sans_valeur_saisie(client, entetes_manage, make_etude) -> None:
    """MET-07/NFR-05 : les détails d'erreur portent `loc`/`type`/`msg`, jamais la valeur reçue."""
    etude = make_etude()
    secret = "jeton-colle-dans-le-mauvais-champ-42"

    reponse = _mettre(client, entetes_manage, etude.id, {"cle_inventee": secret})

    assert reponse.status_code == 422
    assert secret not in reponse.text


def test_met07_payload_non_objet_rejete() -> None:
    """MET-07 : un JSON d'étude qui n'est pas un objet est refusé, pas coercé."""
    with pytest.raises(AppError) as capture:
        valider_payload(["pas", "un", "objet"])

    assert capture.value.code == "json_schema_invalid"


def test_met07_version_de_schema_inconnue_rejetee() -> None:
    """MET-07 : une version non relisible est signalée, jamais devinée."""
    with pytest.raises(AppError) as capture:
        valider_payload({"schema_version": 99}, version=99)

    exc = capture.value
    assert exc.code == "json_schema_invalid"
    assert exc.details["versions_supportees"] == [SCHEMA_VERSION_COURANTE]


# --- MET-11 : pas de personne anonyme ----------------------------------------------------


@pytest.mark.parametrize("bloc", ["intervenants", "clients"])
def test_met11_personne_sans_hubspot_contact_id_rejetee(
    client, entetes_manage, make_etude, bloc: str
) -> None:
    """MET-11 : `hubspot_contact_id` est obligatoire sur chaque personne."""
    etude = make_etude()

    reponse = _mettre(client, entetes_manage, etude.id, {"personnes": {bloc: [{}]}})

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "json_schema_invalid"
    assert any("hubspot_contact_id" in e["champ"] for e in corps["details"]["erreurs"])


@pytest.mark.parametrize("bloc", ["intervenants", "clients"])
def test_met11_hubspot_contact_id_vide_rejete(client, entetes_manage, make_etude, bloc) -> None:
    """MET-11 : une chaîne vide n'est pas un identifiant — c'est une personne anonyme."""
    etude = make_etude()

    reponse = _mettre(
        client, entetes_manage, etude.id, {"personnes": {bloc: [{"hubspot_contact_id": "  "}]}}
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "json_schema_invalid"


def test_met11_aucune_autre_donnee_personnelle_acceptee(client, entetes_manage, make_etude) -> None:
    """MET-11/NFR-05 : ETIC Docs ne réplique pas les fiches CRM — `extra="forbid"` le tient."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {"personnes": {"clients": [{"hubspot_contact_id": "C-1", "email": "client@exemple.test"}]}},
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "json_schema_invalid"


def test_met11_personne_valide_acceptee(client, entetes_manage, make_etude, db) -> None:
    """MET-11 : une personne correctement identifiée passe et n'emporte rien d'autre."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {"personnes": {"intervenants": [{"hubspot_contact_id": "C-42"}]}},
    )

    assert reponse.status_code == 200, reponse.text
    assert _ligne(db, etude.id).payload["personnes"]["intervenants"] == [
        {"hubspot_contact_id": "C-42", "taux_retribution": None}
    ]


# --- MET-07 : versionnement ---------------------------------------------------------------


def test_met07_schema_version_present_dans_chaque_payload_persiste(
    client, entetes_manage, make_etude, db
) -> None:
    """MET-07 : chaque document persisté porte sa version, dans le payload **et** en colonne."""
    etude = make_etude()

    reponse = _mettre(client, entetes_manage, etude.id, {})

    assert reponse.status_code == 200, reponse.text
    ligne = _ligne(db, etude.id)
    assert ligne.schema_version == SCHEMA_VERSION_COURANTE
    assert ligne.payload["schema_version"] == SCHEMA_VERSION_COURANTE
    assert reponse.json()["schema_version"] == SCHEMA_VERSION_COURANTE


def test_met07_version_declaree_par_le_client_ignoree(
    client, entetes_manage, make_etude, db
) -> None:
    """MET-07 : la version d'écriture est celle du serveur ; le client ne la choisit pas."""
    etude = make_etude()

    reponse = _mettre(client, entetes_manage, etude.id, {"schema_version": 1})

    assert reponse.status_code == 200, reponse.text
    assert _ligne(db, etude.id).payload["schema_version"] == SCHEMA_VERSION_COURANTE


def test_met07_dates_persistees_en_iso_lexicographique() -> None:
    """MET-07 : les dates sortent en `AAAA-MM-JJ` — les index d'expression en dépendent."""
    modele = valider_payload(
        {
            "etude": ETUDE,
            "dates": {"signature": "2026-09-01", "fin_etude": "2026-12-31"},
            "sync": {"synchronise_le": "2026-01-01T00:00:00+00:00"},
        }
    )

    assert payload_normalise(modele)["dates"] == {
        "signature": "2026-09-01",
        "fin_etude": "2026-12-31",
    }


def test_met17_les_blocs_detenus_par_hubspot_s_editent_librement(
    client, entetes_manage, make_etude, db
) -> None:
    """MET-17 : un administrateur corrige **tout bloc**, y compris ceux dont HubSpot fait foi.

    La correction vaut jusqu'à la prochaine écriture du bloc par sa provenance, et l'écart
    qu'elle crée est annoncé puis listé en incohérence (`test_edition_json.py`)."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {
            "synthese": {"description": "Refonte"},
            "transaction": {"montant": 99999.0},
            "dates": {"signature": "2026-09-01"},
        },
    )

    assert reponse.status_code == 200, reponse.text
    payload = reponse.json()["payload"]
    assert payload["synthese"]["description"] == "Refonte"
    assert payload["transaction"]["montant"] == 99999.0
    assert payload["dates"]["signature"] == "2026-09-01"
    assert _ligne(db, etude.id).payload["transaction"]["montant"] == 99999.0


def test_met07_payload_normalise_est_json_pur() -> None:
    """MET-07 : `payload_normalise` produit du JSON, pas des objets Python."""
    modele = valider_payload(
        {
            "etude": ETUDE,
            "sync": {"synchronise_le": "2026-01-01T00:00:00+00:00"},
            "dates": {"signature": "2026-09-01"},
        }
    )

    normalise = payload_normalise(modele)

    assert normalise["dates"]["signature"] == "2026-09-01"
    assert isinstance(normalise["sync"]["synchronise_le"], str)


# --- ADM-05 : lecture ----------------------------------------------------------------------


def test_adm05_lecture_du_json(client, entetes_manage, make_etude) -> None:
    """ADM-05 : le JSON écrit est relu tel quel, avec sa fraîcheur (MET-08) — jamais
    synchronisé, il n'a pas d'âge et il est périmé."""
    etude = make_etude()
    _mettre(client, entetes_manage, etude.id, {"synthese": {"description": "Refonte"}})

    reponse = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["payload"]["synthese"]["description"] == "Refonte"
    assert charge["fraicheur"]["sync_at"] is None
    assert charge["fraicheur"]["age_secondes"] is None
    assert charge["fraicheur"]["perimee"] is True


def test_adm05_etude_sans_json_et_etude_inexistante_sont_distinctes(
    client, entetes_manage, make_etude
) -> None:
    """ADM-05 : deux 404 différents — l'utilisateur ne doit pas chercher au mauvais endroit."""
    etude = make_etude()

    sans_json = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage)
    inexistante = client.get("/api/v1/etudes/999999/json", headers=entetes_manage)

    assert sans_json.status_code == 404
    assert inexistante.status_code == 404
    assert erreur(sans_json)["details"] == {"etude_id": etude.id}
    assert erreur(inexistante)["details"] == {"etude_id": 999999}
    assert erreur(sans_json)["message"] != erreur(inexistante)["message"]


def test_met12_export_porte_la_version_de_chaque_etude(client, entetes_manage, make_etude) -> None:
    """MET-12 : l'export sert les JSON valides, chacun avec **sa** version de schéma."""
    premiere = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    seconde = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")
    _mettre(client, entetes_manage, premiere.id, {})
    _mettre(client, entetes_manage, seconde.id, {})

    reponse = client.get("/api/v1/etudes/export", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["nombre"] == 2
    assert charge["ignorees"] == []
    assert {e["numero"] for e in charge["etudes"]} == {"0421", "0422"}
    assert {e["schema_version"] for e in charge["etudes"]} == {SCHEMA_VERSION_COURANTE}


# --- MET-08 : fraîcheur périmée, MET-06 : champ calculé de type invalide -----------------


def test_met10_un_json_perime_est_signale(client, entetes_manage, make_etude, db) -> None:
    """MET-08 : le contrôle de fraîcheur doit savoir dire « périmé », pas seulement « à jour ».

    Toutes les assertions existantes portaient sur `perimee is False` : un seuil inversé, ou un
    calcul d'âge toujours nul, aurait passé la suite sans être vu.
    """
    from datetime import UTC, datetime, timedelta

    from app.models import EtudeJson
    from app.services import etudes_json

    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _mettre(client, entetes_manage, etude.id, {})

    db.expire_all()
    ligne = db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one()
    vieillie = datetime.now(UTC) - timedelta(seconds=etudes_json.SEUIL_FRAICHEUR_SECONDES + 60)
    ligne.sync_at = vieillie
    db.commit()

    charge = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()

    assert charge["fraicheur"]["perimee"] is True
    assert charge["fraicheur"]["age_secondes"] > etudes_json.SEUIL_FRAICHEUR_SECONDES


def test_met12_un_json_illisible_est_signale_sans_interrompre_l_export(
    client, entetes_manage, make_etude, db
) -> None:
    """MET-12 : la branche `ignorees` existe pour être empruntée — elle ne l'était jamais.

    Un payload devenu non conforme (migration de schéma inachevée, écriture hors application)
    ne doit ni faire échouer l'export en bloc, ni disparaître silencieusement de son résultat.
    """
    from app.models import EtudeJson

    valide = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    corrompue = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")
    _mettre(client, entetes_manage, valide.id, {})
    _mettre(client, entetes_manage, corrompue.id, {})

    db.expire_all()
    ligne = db.query(EtudeJson).filter(EtudeJson.etude_id == corrompue.id).one()
    ligne.payload = {"schema_version": 1, "champ_inconnu": True}
    db.commit()

    charge = client.get("/api/v1/etudes/export", headers=entetes_manage).json()

    assert charge["nombre"] == 1
    assert [e["numero"] for e in charge["etudes"]] == ["0421"]
    assert [i["numero"] for i in charge["ignorees"]] == ["0422"]
    assert charge["ignorees"][0]["raison"]


def test_met06_une_valeur_calculee_de_type_invalide_est_ignoree_et_non_rejetee(
    client, entetes_manage, make_etude
) -> None:
    """MET-06 : « toute valeur fournie pour un champ calculé est ignorée et remplacée ».

    Y compris quand elle n'a pas le bon type : un `prix_total` collé depuis un tableur
    (« 1 600 € ») produisait un `422`, alors que l'exigence demande de l'écraser sans rien
    dire. Le rejet aurait été un comportement différent de celui qu'elle décrit.
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {
            "phases": [
                {
                    "numero": 1,
                    "titre": "Cadrage",
                    "nb_jeh": 4,
                    "prix_jeh": 400.0,
                    "prix_phase": "mille six cents",
                },
            ],
            "totaux": {"prix_total": "1 600 €", "nb_jeh_total": "quatre"},
        },
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()["payload"]
    assert charge["totaux"] == {
        "prix_total": 1600.0,
        "nb_jeh_total": 4,
        "nb_jeh_factures": 4,
        "jeh_par_intervenant": [],
    }
    assert charge["phases"][0]["prix_phase"] == 1600.0


def test_met10_le_seuil_de_fraicheur_vient_des_parametres(
    client, entetes_manage, make_etude, db
) -> None:
    """`seuil.fraicheur_heures` (ADM-04) règle le seuil : il n'était lu nulle part, figé à 24 h."""
    from datetime import UTC, datetime, timedelta

    reglage = client.put(
        "/api/v1/parametres/seuil.fraicheur_heures", json={"valeur": 1}, headers=entetes_manage
    )
    assert reglage.status_code == 200, reglage.text
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    _mettre(client, entetes_manage, etude.id, {})
    db.expire_all()
    ligne = _ligne(db, etude.id)
    ligne.sync_at = datetime.now(UTC) - timedelta(hours=2)
    db.commit()

    fraicheur = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()[
        "fraicheur"
    ]

    assert fraicheur["seuil_secondes"] == 3600
    assert fraicheur["perimee"] is True


def test_met10_sans_parametre_le_seuil_est_de_24_heures(client, entetes_manage, make_etude) -> None:
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    fraicheur = _mettre(client, entetes_manage, etude.id, {}).json()["fraicheur"]

    assert fraicheur["seuil_secondes"] == 24 * 3600


def test_met10_un_seuil_illisible_en_base_retombe_sur_24_heures(
    client, entetes_manage, make_etude, db
) -> None:
    """Refusé à l'écriture par l'API ; une valeur écrite hors API ne doit rien casser."""
    from app.models import Parametre

    db.add(Parametre(cle="seuil.fraicheur_heures", valeur="vingt-quatre"))
    db.commit()
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")

    fraicheur = _mettre(client, entetes_manage, etude.id, {}).json()["fraicheur"]

    assert fraicheur["seuil_secondes"] == 24 * 3600


# --- MET-07 : versionnement — la version courante est la seule relisible ------------------


def test_met07_une_version_remplacee_n_est_plus_relue(
    make_etude, client, entetes_manage, db
) -> None:
    """MET-07 : une version remplacée est migrée une fois ; aucun code ne la lit ensuite.

    Une ligne dans une version remplacée (ici la v3) est refusée **explicitement** plutôt
    que relue par un schéma qui n'est plus le sien. C'est ce qui fait de la migration un
    prérequis de mise en service, et non une opération de fond différable."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    db.add(
        EtudeJson(
            etude_id=etude.id,
            payload={"schema_version": 3, "etude": {"numero": "0421"}},
            schema_version=3,
            sync_at=datetime(2026, 8, 20, 10, tzinfo=UTC),
        )
    )
    db.commit()

    reponse = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage)

    assert reponse.status_code == 422
    corps = erreur(reponse)
    assert corps["code"] == "json_schema_invalid"
    assert corps["details"]["versions_supportees"] == [SCHEMA_VERSION_COURANTE]


def test_met07_les_champs_requis_de_la_version_publiee_sont_figes() -> None:
    """Garde-fou de la procédure : rendre un champ **requis** dans une version publiée casse
    la relecture des payloads déjà écrits — c'est un changement cassant, qui impose une
    nouvelle version. Ce test échoue si quelqu'un le fait en place."""
    from app.schemas.etude_json import (
        EtudeJsonV6,
        EtudeRef,
        Intervenant,
        IntervenantPhase,
        Personne,
        Phasage,
        Phase,
        SyncMeta,
    )

    requis = {
        modele.__name__: {nom for nom, champ in modele.model_fields.items() if champ.is_required()}
        for modele in (
            EtudeJsonV6,
            EtudeRef,
            Phase,
            IntervenantPhase,
            Personne,
            Intervenant,
            Phasage,
            SyncMeta,
        )
    }

    assert requis == {
        "EtudeJsonV6": {"etude"},
        "EtudeRef": {"numero", "hubspot_deal_id", "type_contrat", "titre"},
        "Phase": {"numero", "titre", "nb_jeh"},
        "IntervenantPhase": {"hubspot_contact_id", "nb_jeh"},
        "Personne": {"hubspot_contact_id"},
        "Intervenant": {"hubspot_contact_id"},
        "Phasage": set(),
        "SyncMeta": {"synchronise_le"},
    }


# --- MET-06 : JEH par intervenant ----------------------------------------------------------


def test_met06_les_jeh_par_intervenant_somment_toutes_les_phases(
    client, entetes_manage, make_etude, db
) -> None:
    """MET-06, §5.4.1 : « JEH par intervenant (somme de ses JEH sur toutes les phases) »."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {
            "phases": [
                {
                    "numero": 1,
                    "titre": "Cadrage",
                    "nb_jeh": 4,
                    "prix_jeh": 400.0,
                    "intervenants": [
                        {"hubspot_contact_id": "C-1", "nb_jeh": 3},
                        {"hubspot_contact_id": "C-2", "nb_jeh": 1},
                    ],
                },
                {
                    "numero": 2,
                    "titre": "Réalisation",
                    "nb_jeh": 2,
                    "prix_jeh": 400.0,
                    "intervenants": [{"hubspot_contact_id": "C-1", "nb_jeh": 2}],
                },
            ],
            "totaux": {"jeh_par_intervenant": [{"hubspot_contact_id": "C-9", "nb_jeh": 99}]},
        },
    )

    assert reponse.status_code == 200, reponse.text
    totaux = reponse.json()["payload"]["totaux"]
    assert totaux["jeh_par_intervenant"] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 5},
        {"hubspot_contact_id": "C-2", "nb_jeh": 1},
    ]
    assert _ligne(db, etude.id).payload["totaux"]["jeh_par_intervenant"][0]["nb_jeh"] == 5


def test_met17_l_edition_n_ecrit_pas_un_intervenant_a_zero_d_une_repartition_juste(
    client, entetes_manage, make_etude
) -> None:
    """Décision du 2026-10-21 : un intervenant à 0 JEH ne s'écrit pas dans le JSON, édition
    comprise — sauf dans une répartition fausse, gardée telle quelle pour que le contrôle
    `repartition_jeh_phase` la signale (phase 2 : somme 0 sur 2 JEH). Ce zéro gardé ne compte
    pas dans les JEH par intervenant (MET-06) : C-2 n'en a aucun, il n'y figure pas."""
    etude = make_etude()
    a_zero = {"hubspot_contact_id": "C-2", "nb_jeh": 0}

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {
            "phases": [
                {
                    "numero": 1,
                    "titre": "Cadrage",
                    "nb_jeh": 4,
                    "prix_jeh": 400.0,
                    "intervenants": [{"hubspot_contact_id": "C-1", "nb_jeh": 4}, a_zero],
                },
                {
                    "numero": 2,
                    "titre": "Réalisation",
                    "nb_jeh": 2,
                    "prix_jeh": 400.0,
                    "intervenants": [a_zero],
                },
            ],
        },
    )

    assert reponse.status_code == 200, reponse.text
    phases = reponse.json()["payload"]["phases"]
    assert phases[0]["intervenants"] == [{"hubspot_contact_id": "C-1", "nb_jeh": 4}]
    assert phases[1]["intervenants"] == [a_zero]
    assert reponse.json()["payload"]["totaux"]["jeh_par_intervenant"] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 4}
    ]


def test_met06_une_liste_calculee_de_type_invalide_est_ignoree_et_non_rejetee(
    client, entetes_manage, make_etude
) -> None:
    """MET-06 : « toute valeur fournie pour un champ calculé est ignorée » — la liste aussi."""
    etude = make_etude()

    reponse = _mettre(
        client, entetes_manage, etude.id, {"totaux": {"jeh_par_intervenant": "quatre"}}
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["payload"]["totaux"]["jeh_par_intervenant"] == []


def test_met18_le_taux_de_retribution_est_la_seule_donnee_en_plus_d_un_intervenant(
    client, entetes_manage, make_etude
) -> None:
    """MET-18 : le bloc Personnes ne porte que l'identifiant de contact et la rétribution."""
    etude = make_etude()

    accepte = _mettre(
        client,
        entetes_manage,
        etude.id,
        {"personnes": {"intervenants": [{"hubspot_contact_id": "C-1", "taux_retribution": 0.55}]}},
    )
    refuse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {"personnes": {"intervenants": [{"hubspot_contact_id": "C-1", "nom": "Camille"}]}},
    )

    assert accepte.status_code == 200, accepte.text
    assert accepte.json()["payload"]["personnes"]["intervenants"][0]["taux_retribution"] == 0.55
    assert refuse.status_code == 422
    assert erreur(refuse)["code"] == "json_schema_invalid"


@pytest.mark.parametrize("taux", [1.5, -0.1], ids=["au-dessus", "negatif"])
def test_met07_un_taux_de_retribution_hors_bornes_est_rejete(
    client, entetes_manage, make_etude, taux: float
) -> None:
    """MET-07 : le taux de rétribution est une fraction — 55 % s'écrit `0.55`, pas `55`."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {"personnes": {"intervenants": [{"hubspot_contact_id": "C-1", "taux_retribution": taux}]}},
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "json_schema_invalid"


def test_met07_le_bloc_phasage_porte_l_analyse_appliquee(
    client, entetes_manage, make_etude, db
) -> None:
    """§5.4.1 : bloc Phasage — identifiant de l'analyse appliquée, date, fichier source."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {
            "phasage": {
                "analyse_id": "ANA-7",
                "applique_le": "2026-09-01T09:00:00Z",
                "fichier": "phasage-0421.pdf",
                "source": "CE",
            }
        },
    )

    assert reponse.status_code == 200, reponse.text
    assert _ligne(db, etude.id).payload["phasage"] == {
        "analyse_id": "ANA-7",
        "applique_le": "2026-09-01T09:00:00Z",
        "fichier": "phasage-0421.pdf",
        # La source de l'analyse appliquée (PHA-08), ajout facultatif sans nouvelle version.
        "source": "CE",
    }
