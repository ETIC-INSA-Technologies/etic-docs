"""Paramètres applicatifs — ADM-04 (`DATABASE.md` §4.8).

Le critère d'acceptation d'ADM-04 est explicite : « valeur relue après redémarrage de
l'application ». Le test le simule en relisant depuis la base avec une session neuve, hors de
tout cache de processus.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.services import parametres
from tests.aides import erreur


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
