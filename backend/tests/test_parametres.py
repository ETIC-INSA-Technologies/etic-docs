"""Paramètres applicatifs — ADM-04 (`DATABASE.md` §4.8).

Le critère d'acceptation d'ADM-04 est explicite : « valeur relue après redémarrage de
l'application ». Le test le simule en relisant depuis la base avec une session neuve, hors de
tout cache de processus.
"""

from __future__ import annotations

import json

import pytest
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.services import parametres
from tests.aides import erreur, evenements_audit, requetes_sql


def test_adm04_valeur_relue_depuis_la_base(client, entetes_manage) -> None:
    """ADM-04 : la valeur vit en base, jamais dans un cache mémoire du processus."""
    reponse = client.put(
        "/api/v1/parametres/taux.frais_gestion", json={"valeur": 0.05}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text

    # Session neuve : ce que verrait le processus après un redémarrage.
    session = SessionLocal()
    try:
        assert parametres.valeur(session, "taux.frais_gestion") == 0.05
    finally:
        session.close()


def test_adm04_put_idempotent(client, entetes_manage) -> None:
    """ADM-04 : `PUT` pose l'état voulu — rejouer la même valeur ne casse rien."""
    for _ in range(2):
        reponse = client.put(
            "/api/v1/parametres/seuil.fraicheur_heures", json={"valeur": 24}, headers=entetes_manage
        )
        assert reponse.status_code == 200

    liste = client.get("/api/v1/parametres", headers=entetes_manage).json()
    assert [p["cle"] for p in liste] == ["seuil.fraicheur_heures"]


@pytest.mark.parametrize(
    "valeur",
    [0.05, 24, "texte", True, None, {"a": 1, "b": [1, 2]}, [1, 2, 3]],
    ids=["float", "int", "texte", "bool", "null", "objet", "liste"],
)
def test_adm04_valeur_json_libre(client, entetes_manage, valeur) -> None:
    """ADM-04 : « extensible au fil du développement » — aucun type figé par clé."""
    reponse = client.put(
        "/api/v1/parametres/essai.libre", json={"valeur": valeur}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["valeur"] == valeur


@pytest.mark.parametrize("cle", ["Taux.Frais", "taux frais", "1taux", "taux..frais", "taux-frais"])
def test_adm04_cle_mal_formee_refusee(client, entetes_manage, cle: str) -> None:
    """ADM-04 : les clés restent utilisables comme identifiants côté front et lisibles en audit."""
    reponse = client.put(f"/api/v1/parametres/{cle}", json={"valeur": 1}, headers=entetes_manage)

    assert reponse.status_code == 400, reponse.text
    assert erreur(reponse)["code"] == "invalid_request"


def test_adm04_consultation_reservee_a_un_manage(client, entetes_manage, entetes_read) -> None:
    """ADM-04/AUTH-08 : l'admin est réservée à `manage`, consultation des paramètres comprise."""
    client.put("/api/v1/parametres/essai.lecture", json={"valeur": 1}, headers=entetes_manage)

    assert client.get("/api/v1/parametres", headers=entetes_manage).status_code == 200
    assert client.get("/api/v1/parametres", headers=entetes_read).status_code == 403


def test_adm04_parametre_absent_vaut_le_defaut(db: Session) -> None:
    """ADM-04 : un paramètre non défini est un état **normal**, pas une panne."""
    assert parametres.valeur(db, "inexistant.cle", defaut="repli") == "repli"


# --- Paramètres aux valeurs admises connues -------------------------------------------------


@pytest.mark.parametrize("valeur", ["signé", "archive", "", None, 1, ["brouillon"]])
def test_adm04_un_statut_d_import_hors_domaine_est_refuse_a_l_ecriture(
    client, entetes_manage, db: Session, valeur
) -> None:
    """« signé » accentué était accepté, puis ignoré à l'import au profit de « brouillon ».

    Le paramètre est lu par l'import (ADM-02) : une valeur que l'import ne sait pas
    appliquer est refusée **à la saisie**, là où l'on peut la corriger.
    """
    reponse = client.put(
        "/api/v1/parametres/documents.statut_import_defaut",
        json={"valeur": valeur},
        headers=entetes_manage,
    )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "validation_error"
    assert corps["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert corps["details"]["valeurs_admises"] == ["brouillon", "envoye", "signe"]
    assert parametres.chercher(db, "documents.statut_import_defaut") is None
    assert list(evenements_audit(db)) == []


@pytest.mark.parametrize("valeur", ["brouillon", "envoye", "signe"])
def test_adm04_un_statut_d_import_du_domaine_est_accepte(client, entetes_manage, valeur) -> None:
    reponse = client.put(
        "/api/v1/parametres/documents.statut_import_defaut",
        json={"valeur": valeur},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text


@pytest.mark.parametrize("valeur", [0, -1, "24", True, None, float("inf")])
def test_adm04_un_seuil_de_fraicheur_non_positif_ou_non_numerique_est_refuse(
    client, entetes_manage, valeur
) -> None:
    """MET-08 : un seuil nul ou négatif rendrait tout JSON « périmé », un texte serait ignoré."""
    reponse = client.put(
        "/api/v1/parametres/seuil.fraicheur_heures",
        content=json.dumps({"valeur": valeur}),
        headers={**entetes_manage, "Content-Type": "application/json"},
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]


@pytest.mark.parametrize("valeur", [1, 48, 0.5])
def test_adm04_un_seuil_de_fraicheur_positif_est_accepte(client, entetes_manage, valeur) -> None:
    reponse = client.put(
        "/api/v1/parametres/seuil.fraicheur_heures", json={"valeur": valeur}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text


# --- Création stricte (ADM-04) --------------------------------------------------------------


def test_adm04_creation_stricte_d_un_parametre(client, entetes_manage, db: Session) -> None:
    """`POST` crée la clé et journalise `parametre.modification` avec `creation: true`."""
    reponse = client.post(
        "/api/v1/parametres",
        json={"cle": "taux.frais_gestion", "valeur": 0.05},
        headers=entetes_manage,
    )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["cle"] == "taux.frais_gestion"
    assert reponse.json()["valeur"] == 0.05
    (entree,) = evenements_audit(db, action="parametre.modification")
    assert entree.cible_id == "taux.frais_gestion"
    assert entree.details["creation"] is True
    assert entree.details["valeur_apres"] == 0.05


def test_adm04_creer_une_cle_existante_repond_409_sans_l_ecraser(
    client, entetes_manage, db: Session
) -> None:
    """Deux administrateurs créant la même clé : le second ne doit pas écraser le premier."""
    client.post(
        "/api/v1/parametres", json={"cle": "essai.cle", "valeur": "premier"}, headers=entetes_manage
    )

    reponse = client.post(
        "/api/v1/parametres", json={"cle": "essai.cle", "valeur": "second"}, headers=entetes_manage
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["code"] == "conflict"
    assert erreur(reponse)["details"]["cle"] == "essai.cle"
    assert parametres.valeur(db, "essai.cle") == "premier"
    assert len(evenements_audit(db, action="parametre.modification")) == 1


def test_adm04_la_creation_stricte_applique_les_memes_regles(client, entetes_manage) -> None:
    """Clé mal formée : 400 (`details.attendu`) ; valeur non admise d'une clé connue : 422."""
    cle_invalide = client.post(
        "/api/v1/parametres", json={"cle": "Taux Frais", "valeur": 1}, headers=entetes_manage
    )
    valeur_invalide = client.post(
        "/api/v1/parametres",
        json={"cle": "documents.statut_import_defaut", "valeur": "signé"},
        headers=entetes_manage,
    )

    assert cle_invalide.status_code == 400, cle_invalide.text
    assert erreur(cle_invalide)["details"]["attendu"]
    assert valeur_invalide.status_code == 422, valeur_invalide.text
    assert erreur(valeur_invalide)["details"]["valeurs_admises"] == ["brouillon", "envoye", "signe"]


def test_adm04_la_creation_stricte_est_reservee_a_un_manage(
    client, entetes_read, entetes_write, db: Session
) -> None:
    for entetes in (entetes_read, entetes_write):
        reponse = client.post(
            "/api/v1/parametres", json={"cle": "essai.cle", "valeur": 1}, headers=entetes
        )
        assert reponse.status_code == 403, reponse.text
    assert parametres.chercher(db, "essai.cle") is None


def test_updated_at_relu_par_l_ecriture_elle_meme(client, entetes_manage) -> None:
    """Une seule horloge, celle de la base, et aucun `SELECT` après l'écriture : `updated_at`
    revient par `RETURNING` (`eager_defaults`), à la création comme à la mise à jour."""
    chemin = "/api/v1/parametres/seuil.fraicheur_heures"
    for valeur in (24, 48):
        with requetes_sql() as requetes:
            reponse = client.put(chemin, json={"valeur": valeur}, headers=entetes_manage)

        assert reponse.status_code == 200, reponse.text
        assert reponse.json()["updated_at"]
        sql = [requete.strip().upper() for requete in requetes]
        ecriture = next(
            rang
            for rang, requete in enumerate(sql)
            if requete.startswith(("INSERT INTO PARAMETRES", "UPDATE PARAMETRES"))
        )
        assert "RETURNING" in sql[ecriture]
        relectures = [
            requete
            for requete in sql[ecriture + 1 :]
            if requete.startswith("SELECT") and "FROM PARAMETRES" in requete
        ]
        assert relectures == []
