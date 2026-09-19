"""JSON d'étude — validation, recalcul, versionnement (MET-06, MET-07, MET-11, ADM-05).

Les tests passent par l'API (`PUT /api/v1/etudes/{id}/json`) chaque fois que c'est possible :
c'est la surface que le front consomme, et c'est elle qui doit rejeter, recalculer et
journaliser. Le schéma est sollicité directement là où l'API ne permet pas d'atteindre le
cas (relecture d'une version, payload non-objet).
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
    version_du_payload,
)
from tests.aides import erreur, evenements_audit


def _mettre(
    client: TestClient, entetes: dict[str, str], etude_id: int, payload: dict[str, Any]
) -> Any:
    return client.put(f"/api/v1/etudes/{etude_id}/json", json={"payload": payload}, headers=entetes)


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
    assert persiste["totaux"] == {"prix_total": 1600.0, "nb_jeh_total": 15}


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
            "etude": {"numero": "0421", "hubspot_deal_id": "DEAL-0421"},
            "sync": {"updated_at": "2026-01-01T00:00:00+00:00", "source": "admin"},
            "phases": [{"numero": 1, "titre": "P", "nb_jeh": 2, "prix_jeh": 50.0}],
            "totaux": {"prix_total": 7.0, "nb_jeh_total": 99},
        }
    )

    assert modele.phases[0].prix_phase == 100.0
    assert modele.totaux.prix_total == 100.0
    assert modele.totaux.nb_jeh_total == 2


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
    client, entetes_manage, make_etude
) -> None:
    """MET-08 : une provenance déclarée par le client ne prouverait rien — le serveur la pose."""
    etude = make_etude()

    reponse = _mettre(
        client,
        entetes_manage,
        etude.id,
        {"sync": {"updated_at": "2000-01-01T00:00:00+00:00", "source": "hubspot"}},
    )

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["payload"]["sync"]["source"] == "admin"
    assert charge["fraicheur"]["sync_source"] == "admin"
    assert charge["fraicheur"]["perimee"] is False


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
        ("taux-hors-bornes", {"taux": {"frais_gestion": 1.5}}),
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
                "etude": {"numero": "0421", "hubspot_deal_id": "DEAL-0421"},
                "dates": dates,
                "sync": {"updated_at": "2026-01-01T00:00:00+00:00", "source": "hubspot"},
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
        {"hubspot_contact_id": "C-42"}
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


def test_met07_version_du_payload_par_defaut() -> None:
    """MET-07 : un payload sans `schema_version` est relu avec la version courante."""
    assert version_du_payload({}) == SCHEMA_VERSION_COURANTE
    assert version_du_payload({"schema_version": 1}) == 1
    # `True` est un `int` en Python : ne pas le confondre avec la version 1.
    assert version_du_payload({"schema_version": True}) == SCHEMA_VERSION_COURANTE


def test_met07_dates_persistees_en_iso_lexicographique() -> None:
    """MET-07 : les dates sortent en `AAAA-MM-JJ` — les index d'expression en dépendent."""
    modele = valider_payload(
        {
            "etude": {"numero": "0421", "hubspot_deal_id": "DEAL-0421"},
            "dates": {"signature": "2026-09-01", "fin_etude": "2026-12-31"},
            "sync": {"updated_at": "2026-01-01T00:00:00+00:00", "source": "hubspot"},
        }
    )

    assert payload_normalise(modele)["dates"] == {
        "signature": "2026-09-01",
        "fin_etude": "2026-12-31",
    }


def test_les_blocs_detenus_par_hubspot_ne_s_editent_pas(client, entetes_manage, make_etude) -> None:
    """§5.4 : `transaction` et `dates` viennent de HubSpot. Une édition les laisse en place
    (vides tant qu'aucune synchronisation n'a eu lieu) — sinon la resynchronisation suivante
    effacerait la saisie sans prévenir. TODO(Lot 2 — MET-17, §5.4) : édition libre."""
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
    assert payload["transaction"]["montant"] is None
    assert payload["dates"]["signature"] is None


def test_met07_payload_normalise_est_json_pur() -> None:
    """MET-07 : `payload_normalise` produit du JSON, pas des objets Python."""
    modele = valider_payload(
        {
            "etude": {"numero": "0421", "hubspot_deal_id": "DEAL-0421"},
            "sync": {"updated_at": "2026-01-01T00:00:00+00:00", "source": "admin"},
            "dates": {"signature": "2026-09-01"},
        }
    )

    normalise = payload_normalise(modele)

    assert normalise["dates"]["signature"] == "2026-09-01"
    assert isinstance(normalise["sync"]["updated_at"], str)


# --- ADM-05 : lecture ----------------------------------------------------------------------


def test_adm05_lecture_du_json(client, entetes_manage, make_etude) -> None:
    """ADM-05 : le JSON écrit est relu tel quel, avec sa fraîcheur (MET-08)."""
    etude = make_etude()
    _mettre(client, entetes_manage, etude.id, {"synthese": {"description": "Refonte"}})

    reponse = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    charge = reponse.json()
    assert charge["payload"]["synthese"]["description"] == "Refonte"
    assert charge["fraicheur"]["age_secondes"] >= 0
    assert charge["fraicheur"]["perimee"] is False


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
    assert charge["totaux"] == {"prix_total": 1600.0, "nb_jeh_total": 4}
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


# --- MET-07 : versionnement — un ajout optionnel reste en v1 -------------------------------

#: JSON d'étude v1 **tel que l'écrivait la première version publiée** (`28170fb`) : ni
#: `etude.type_contrat`, ni `etude.titre`, ni bloc `transaction`. Des lignes de cette forme
#: existent en base ; la v1 actuelle doit les relire sans migration de données.
PAYLOAD_V1_INITIAL: dict[str, Any] = {
    "schema_version": 1,
    "etude": {"numero": "0421", "hubspot_deal_id": "DEAL-0421"},
    "synthese": {"description": "Refonte", "objectifs": None, "limites": None},
    "dates": {"signature": "2026-01-07", "fin_etude": "2026-03-31"},
    "taux": {"frais_gestion": None, "eco_participation": None},
    "phases": [
        {
            "numero": 1,
            "titre": "Cadrage",
            "description": None,
            "nb_jeh": 4,
            "prix_jeh": 400.0,
            "prix_phase": 1600.0,
            "date_debut": None,
            "date_fin": None,
        }
    ],
    "livrables": [],
    "elements_client": [],
    "totaux": {"prix_total": 1600.0, "nb_jeh_total": 4},
    "personnes": {"intervenants": [{"hubspot_contact_id": "C-2"}], "clients": []},
    "sync": {"updated_at": "2026-08-20T10:00:00+00:00", "source": "hubspot"},
}

#: Forme de `e015023` : `type_contrat` ajouté, pas encore `titre` ni `transaction`.
PAYLOAD_V1_AVEC_TYPE: dict[str, Any] = {
    **PAYLOAD_V1_INITIAL,
    "etude": {"numero": "0421", "hubspot_deal_id": "DEAL-0421", "type_contrat": "CE"},
}


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(PAYLOAD_V1_INITIAL, id="v1_initiale"),
        pytest.param(PAYLOAD_V1_AVEC_TYPE, id="v1_avec_type_contrat"),
    ],
)
def test_met07_un_json_v1_d_avant_les_ajouts_reste_lisible(payload: dict[str, Any]) -> None:
    """Procédure amendée (`schemas/etude_json/__init__.py`) : un ajout **optionnel avec valeur
    par défaut** reste dans la même version. Preuve : les payloads v1 écrits avant `titre` et
    `transaction` se relisent, les nouveaux champs prenant leur défaut."""
    modele = valider_payload(payload, version=1)

    assert modele.etude.titre is None
    assert modele.transaction.montant is None
    assert modele.totaux.prix_total == 1600.0
    assert payload_normalise(modele)["transaction"] == {
        "montant": None,
        "montant_frais_gestion": None,
        "montant_eco_participation": None,
    }


def test_met07_un_json_v1_d_avant_les_ajouts_est_servi_et_editable(
    client, entetes_manage, make_etude, db
) -> None:
    """De bout en bout : une ligne ancienne est relue par l'API, puis réécrite sans migration."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    db.add(
        EtudeJson(
            etude_id=etude.id,
            payload=PAYLOAD_V1_INITIAL,
            schema_version=1,
            sync_source="hubspot",
            sync_at=datetime(2026, 8, 20, 10, tzinfo=UTC),
        )
    )
    db.commit()

    lecture = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage)
    edition = _mettre(
        client, entetes_manage, etude.id, {**lecture.json()["payload"], "livrables": []}
    )

    assert lecture.status_code == 200, lecture.text
    assert lecture.json()["payload"]["transaction"]["montant"] is None
    assert edition.status_code == 200, edition.text
    assert _ligne(db, etude.id).payload["etude"]["type_contrat"] == "CE"


def test_met07_les_champs_requis_de_la_v1_publiee_sont_figes() -> None:
    """Garde-fou de la procédure : rendre un champ **requis** dans une version publiée casse
    la relecture des payloads déjà écrits — c'est un changement cassant, qui impose une
    nouvelle version. Ce test échoue si quelqu'un le fait en place."""
    from app.schemas.etude_json import EtudeJsonV1, EtudeRef, Personne, Phase, SyncMeta

    requis = {
        modele.__name__: {nom for nom, champ in modele.model_fields.items() if champ.is_required()}
        for modele in (EtudeJsonV1, EtudeRef, Phase, Personne, SyncMeta)
    }

    assert requis == {
        "EtudeJsonV1": {"etude", "sync"},
        "EtudeRef": {"numero", "hubspot_deal_id"},
        "Phase": {"numero", "titre", "nb_jeh"},
        "Personne": {"hubspot_contact_id"},
        "SyncMeta": {"updated_at", "source"},
    }
