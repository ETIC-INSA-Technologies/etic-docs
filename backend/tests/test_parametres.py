"""Paramètres applicatifs — ADM-04, NFR-02 (`DATABASE.md` §4.8).

Le critère d'acceptation d'ADM-04 est explicite : « valeur relue après redémarrage de
l'application ». Le test le simule en relisant depuis la base avec une session neuve, hors de
tout cache de processus.

Le Lot 2 y ajoute trois réglages et une exigence de plus : les **pourcentages par défaut**
des frais (§5.4.4), le **modèle** du fournisseur d'IA et sa **clé API** — celle-ci en écriture
seule, chiffrée au repos, jamais restituée en clair par l'API, l'écran, les logs ni le journal
d'audit (NFR-02).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.orm import Session

from app.core.chiffrement import apercu
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.models import Parametre
from app.services import parametres
from app.services.audit import VALEUR_REDIGEE
from tests.aides import base_contient, charger_module, erreur, evenements_audit, requetes_sql

_CLE_FRAIS = parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT
_CLE_ECO = parametres.CLE_POURCENTAGE_ECO_PARTICIPATION_DEFAUT
_CLE_ACOMPTE = parametres.CLE_POURCENTAGE_ACOMPTE_DEFAUT
_CLE_RECETTE = parametres.CLE_DUREE_RECETTE_FINALE_SEMAINES
_CLE_RECETTE_INTERMEDIAIRE = parametres.CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES


def _ecrire(client, entetes: dict[str, str], cle: str, valeur: Any):
    """`PUT` d'une valeur sérialisée telle quelle : `NaN` et l'infini passent, que le
    `json=` du client refuserait."""
    return client.put(
        f"/api/v1/parametres/{cle}",
        content=json.dumps({"valeur": valeur}),
        headers={**entetes, "Content-Type": "application/json"},
    )


def _refus(cle: str, valeur: Any) -> AppError:
    """Le refus que la route oppose à `valeur`, éprouvé sur le validateur seul.

    Chaque clé garde un cas HTTP (câblage : `422` sur `valeur`, rien d'écrit) ; les listes de
    valeurs refusées passent ici, sans requête ni session.
    """
    with pytest.raises(AppError) as capture:
        parametres._valider_valeur(cle, valeur)
    assert capture.value.http_status == 422
    assert capture.value.details["errors"][0]["loc"] == ["body", "valeur"]
    return capture.value


def test_adm04_valeur_relue_depuis_la_base(client, entetes_manage) -> None:
    """ADM-04 : la valeur vit en base, jamais dans un cache mémoire du processus."""
    reponse = client.put(
        f"/api/v1/parametres/{parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT}",
        json={"valeur": 12},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text

    # Session neuve : ce que verrait le processus après un redémarrage.
    session = SessionLocal()
    try:
        assert parametres.pourcentage_frais_gestion_defaut(session) == 12.0
    finally:
        session.close()


def test_adm04_put_idempotent(client, entetes_manage) -> None:
    """ADM-04 : `PUT` pose l'état voulu — rejouer la même valeur ne casse rien."""
    for _ in range(2):
        reponse = client.put(
            "/api/v1/parametres/seuil.fraicheur_heures", json={"valeur": 48}, headers=entetes_manage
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


def test_adm04_cle_mal_formee_refusee(client, entetes_manage) -> None:
    """ADM-04 : les clés restent utilisables comme identifiants côté front et lisibles en audit."""
    reponse = client.put("/api/v1/parametres/Essai.Cle", json={"valeur": 1}, headers=entetes_manage)

    assert reponse.status_code == 400, reponse.text
    assert erreur(reponse)["code"] == "invalid_request"


@pytest.mark.parametrize("cle", ["essai cle", "1essai", "essai..cle", "essai-cle"])
def test_adm04_les_formes_de_cle_refusees(cle: str) -> None:
    with pytest.raises(AppError) as capture:
        parametres._valider_cle(cle)

    assert (capture.value.http_status, capture.value.code) == (400, "invalid_request")


def test_adm04_consultation_reservee_a_un_manage(client, entetes_manage, entetes_read) -> None:
    """ADM-04/AUTH-08 : l'admin est réservée à `manage`, consultation des paramètres comprise."""
    client.put("/api/v1/parametres/essai.lecture", json={"valeur": 1}, headers=entetes_manage)

    assert client.get("/api/v1/parametres", headers=entetes_manage).status_code == 200
    assert client.get("/api/v1/parametres", headers=entetes_read).status_code == 403


def test_adm04_parametre_absent_vaut_le_defaut(db: Session) -> None:
    """ADM-04 : un paramètre non défini est un état **normal**, pas une panne."""
    assert parametres.valeur(db, "inexistant.cle", defaut="repli") == "repli"


def _borne_basse(db: Session) -> int:
    """Les deux bornes du taux de rétribution se lisent ensemble ; ici, la basse."""
    return parametres.intervalle_retribution_normal(db)[0]


def _borne_haute(db: Session) -> int:
    return parametres.intervalle_retribution_normal(db)[1]


#: L'accesseur typé de chaque clé du registre qui a un défaut.
_ACCESSEURS: dict[str, Callable[[Session], object]] = {
    parametres.CLE_SEUIL_FRAICHEUR_HEURES: parametres.seuil_fraicheur_heures,
    parametres.CLE_PRIX_JEH_DEFAUT: parametres.prix_jeh_defaut,
    _CLE_FRAIS: parametres.pourcentage_frais_gestion_defaut,
    _CLE_ECO: parametres.pourcentage_eco_participation_defaut,
    _CLE_ACOMPTE: parametres.pourcentage_acompte_defaut,
    _CLE_RECETTE_INTERMEDIAIRE: parametres.duree_recette_intermediaire_semaines,
    _CLE_RECETTE: parametres.duree_recette_finale_semaines,
    parametres.CLE_DELAI_VALIDITE_PROPOSITION_JOURS: parametres.delai_validite_proposition_jours,
    parametres.CLE_SIGNATURE_VALIDITE_JOURS: parametres.validite_signature_jours,
    parametres.CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS: parametres.rappel_expiration_jours,
    parametres.CLE_IA_MODELE: parametres.modele_ia,
    parametres.CLE_IA_EFFORT: parametres.effort_ia,
    parametres.CLE_TAUX_RETRIBUTION_NORMAL_MIN: _borne_basse,
    parametres.CLE_TAUX_RETRIBUTION_NORMAL_MAX: _borne_haute,
}


def test_adm04_la_route_des_reglages_rend_le_registre(client, entetes_manage, entetes_read) -> None:
    """ADM-04 : la page Paramètres lit dans le registre le défaut qu'elle propose de rétablir, les
    bornes qu'elle contrôle et le refus qu'elle affiche, sans copie qui divergerait. Les entiers
    restent entiers : l'écran les affiche tels quels."""
    reponse = client.get("/api/v1/parametres/reglages", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    servis = {reglage["cle"]: reglage for reglage in reponse.json()}
    assert list(servis) == list(parametres.REGLAGES)
    for cle, reglage in parametres.REGLAGES.items():
        servi = servis[cle]
        assert servi["defaut"] == reglage.defaut, cle
        assert type(servi["defaut"]) is type(reglage.defaut), cle
        assert servi["refus"] == reglage.refus, cle
        assert {k: v for k, v in servi["bornes"].items() if v is not None} == reglage.bornes, cle
        assert servi["entier"] is reglage.entier, cle
    assert servis[_CLE_RECETTE]["entier"] is True
    assert servis[parametres.CLE_IA_CLE_API]["defaut"] is None
    assert client.get("/api/v1/parametres/reglages", headers=entetes_read).status_code == 403


def test_adm04_les_bornes_servies_disent_ce_qu_admet_le_serveur() -> None:
    """L'écran contrôle un nombre avec `bornes` et `entier` avant de l'envoyer : ils doivent dire
    ce qu'admet `admis`, sinon l'écran laisse passer ce que le serveur refuse — ou l'inverse. Aux
    limites de chaque borne, au pas du réglage (1 pour un entier, le centime sinon)."""
    for cle, reglage in parametres.REGLAGES.items():
        if not isinstance(reglage.defaut, (int, float)):
            continue
        assert reglage.admis(reglage.defaut), cle
        assert reglage.bornes, f"{cle} : réglage chiffré sans bornes"
        pas = 1 if reglage.entier else 0.01
        bornes = reglage.bornes
        if "minimum" in bornes:
            assert reglage.admis(bornes["minimum"]), cle
            assert not reglage.admis(bornes["minimum"] - pas), cle
        if "minimum_exclu" in bornes:
            assert not reglage.admis(bornes["minimum_exclu"]), cle
            assert reglage.admis(bornes["minimum_exclu"] + pas), cle
        if "maximum" in bornes:
            assert reglage.admis(bornes["maximum"]), cle
            assert not reglage.admis(bornes["maximum"] + pas), cle
        if "maximum_exclu" in bornes:
            assert not reglage.admis(bornes["maximum_exclu"]), cle
            assert reglage.admis(bornes["maximum_exclu"] - pas), cle
        if reglage.entier:
            assert not reglage.admis(reglage.defaut + 0.5), cle


def test_adm04_le_defaut_supprime_le_reglage_plutot_que_de_le_figer(
    client, entetes_manage, db: Session
) -> None:
    """Rétablir le défaut supprime la clé (journalisé) : un défaut changé dans le code
    s'appliquera. 30 et 30.0 sont tous deux le défaut ; rien d'enregistré, rien de journalisé."""
    client.put(f"/api/v1/parametres/{_CLE_FRAIS}", json={"valeur": 12}, headers=entetes_manage)

    reponse = client.put(
        f"/api/v1/parametres/{_CLE_FRAIS}", json={"valeur": 15}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() is None
    db.expire_all()
    assert db.get(Parametre, _CLE_FRAIS) is None
    *_, evenement = evenements_audit(db, action="parametre.modification")
    assert evenement.details["valeur_avant"] == 12
    assert evenement.details["valeur_apres"] is None

    avant = len(evenements_audit(db, action="parametre.modification"))
    for valeur in (30, 30.0):
        sans_reglage = client.put(
            f"/api/v1/parametres/{parametres.CLE_POURCENTAGE_ACOMPTE_DEFAUT}",
            json={"valeur": valeur},
            headers=entetes_manage,
        )
        assert sans_reglage.json() is None
    assert db.get(Parametre, parametres.CLE_POURCENTAGE_ACOMPTE_DEFAUT) is None
    assert len(evenements_audit(db, action="parametre.modification")) == avant


def test_adm04_le_defaut_ne_se_cree_pas(client, entetes_manage, db: Session) -> None:
    """La création stricte refuse le défaut d'une clé du registre : il s'applique déjà."""
    reponse = client.post(
        "/api/v1/parametres",
        json={"cle": parametres.CLE_IA_EFFORT, "valeur": "low"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 422, reponse.text
    assert db.get(Parametre, parametres.CLE_IA_EFFORT) is None

    # Une clé déjà réglée : le conflit l'emporte, le défaut ne la remplace pas.
    db.add(Parametre(cle=parametres.CLE_IA_EFFORT, valeur="high"))
    db.commit()
    existante = client.post(
        "/api/v1/parametres",
        json={"cle": parametres.CLE_IA_EFFORT, "valeur": "low"},
        headers=entetes_manage,
    )
    assert existante.status_code == 409, existante.text


def test_adm04_chaque_defaut_du_registre_est_admis_et_applique_par_son_accesseur(
    db: Session,
) -> None:
    """Un défaut est une valeur admise, et c'est lui que l'accesseur applique à une clé absente
    comme à une valeur écrite hors API qui n'est pas admise. Une clé ajoutée au registre avec un
    défaut doit avoir son accesseur ici."""
    defauts = parametres.defauts()
    assert set(_ACCESSEURS) == set(defauts)
    for cle, defaut in defauts.items():
        assert parametres.REGLAGES[cle].admis(defaut), cle
        assert _ACCESSEURS[cle](db) == defaut, cle

    for cle in defauts:
        db.add(Parametre(cle=cle, valeur={"illisible": True}))
    db.flush()
    for cle, defaut in defauts.items():
        assert _ACCESSEURS[cle](db) == defaut, cle


# --- Paramètres aux valeurs admises connues -------------------------------------------------


_CLE_FRAICHEUR = "seuil.fraicheur_heures"


def test_adm04_un_seuil_de_fraicheur_nul_est_refuse(client, entetes_manage, db: Session) -> None:
    """MET-08 : un seuil nul ou négatif rendrait tout JSON « périmé », un texte serait ignoré."""
    reponse = _ecrire(client, entetes_manage, _CLE_FRAICHEUR, 0)

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert parametres.chercher(db, _CLE_FRAICHEUR) is None


@pytest.mark.parametrize("valeur", [-1, "24", True, None, float("inf")])
def test_adm04_un_seuil_de_fraicheur_non_positif_ou_non_numerique_est_refuse(valeur) -> None:
    _refus(_CLE_FRAICHEUR, valeur)


def test_adm04_un_seuil_de_fraicheur_positif_est_accepte(client, entetes_manage) -> None:
    reponse = client.put(
        f"/api/v1/parametres/{_CLE_FRAICHEUR}", json={"valeur": 48}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text


@pytest.mark.parametrize("valeur", [1, 0.5])
def test_adm04_les_seuils_de_fraicheur_positifs_sont_admis(valeur) -> None:
    parametres._valider_valeur(_CLE_FRAICHEUR, valeur)


# --- Pourcentages de frais par défaut (ADM-04, §5.4.4) ---------------------------------------
#
# Représentation : **pourcentage du prix total signé** (15 = 15 %), décision §15.8 amendée le
# 2026-10-04. Le JSON d'étude porte, lui, des montants en euros, calculés depuis ce réglage.


_POURCENTAGES_REFUSES = {
    "negatif": -0.01,
    "cent": 100,
    "au_dela": 150,
    "texte": "15",
    "bool": True,
    "null": None,
    "nan": float("nan"),
    "infini": float("inf"),
}


# Les deux clés partagent leurs valeurs admises (`services/parametres.py::_pourcentage`) :
# le câblage HTTP sur chacune, toutes les valeurs refusées sur le validateur.
@pytest.mark.parametrize("cle", [_CLE_FRAIS, _CLE_ECO], ids=["frais", "eco"])
def test_adm04_un_pourcentage_hors_bornes_est_refuse(
    client, entetes_manage, db: Session, cle: str
) -> None:
    """ADM-04 : des frais négatifs allégeraient le devis, et 100 % ne laisserait rien aux
    phases — le montant n'aurait pas de solution."""
    reponse = _ecrire(client, entetes_manage, cle, 100)

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "validation_error"
    assert corps["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert corps["details"]["minimum"] == 0
    assert parametres.chercher(db, cle) is None
    assert list(evenements_audit(db)) == []


@pytest.mark.parametrize("valeur", _POURCENTAGES_REFUSES.values(), ids=_POURCENTAGES_REFUSES)
def test_adm04_les_pourcentages_refuses(valeur) -> None:
    assert _refus(_CLE_FRAIS, valeur).details["minimum"] == 0


def test_adm04_le_refus_d_un_pourcentage_parle_de_pourcentage(client, entetes_manage) -> None:
    """Le message est celui que lira l'administrateur : un pourcentage, pas des euros."""
    reponse = client.put(
        f"/api/v1/parametres/{_CLE_FRAIS}", json={"valeur": -1}, headers=entetes_manage
    )

    message = erreur(reponse)["message"]
    assert "%" in message
    assert "euros" not in message


def test_adm04_un_pourcentage_admis_est_accepte(client, entetes_manage) -> None:
    """Zéro est un réglage licite — pas de frais par défaut."""
    reponse = client.put(
        f"/api/v1/parametres/{_CLE_FRAIS}", json={"valeur": 0}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["valeur"] == 0


@pytest.mark.parametrize("valeur", [3, 16, 99.5])
def test_adm04_les_pourcentages_admis(valeur) -> None:
    parametres._valider_valeur(_CLE_FRAIS, valeur)


def test_adm04_les_pourcentages_par_defaut_replient_sur_15_et_3(
    client, entetes_manage, db: Session
):
    """Sans réglage, les valeurs usuelles s'appliquent ; réglés, ils sont relus tels quels."""
    assert parametres.pourcentage_frais_gestion_defaut(db) == 15.0
    assert parametres.pourcentage_eco_participation_defaut(db) == 3.0

    client.put(f"/api/v1/parametres/{_CLE_FRAIS}", json={"valeur": 12}, headers=entetes_manage)
    client.put(f"/api/v1/parametres/{_CLE_ECO}", json={"valeur": 2.5}, headers=entetes_manage)

    db.expire_all()
    assert parametres.pourcentage_frais_gestion_defaut(db) == 12.0
    assert parametres.pourcentage_eco_participation_defaut(db) == 2.5


def test_adm04_un_pourcentage_ecrit_hors_api_est_ignore_plutot_qu_applique(db: Session) -> None:
    """Négatif, il ne peut venir que d'une écriture hors API : ignoré, le repli s'applique."""
    db.add(Parametre(cle=_CLE_FRAIS, valeur=-12))
    db.flush()

    assert parametres.pourcentage_frais_gestion_defaut(db) == 15.0


# --- Génération composée : acompte et durée de recette par défaut (ADM-04, GEN-13, GEN-18) ---


def test_adm04_acompte_et_recettes_replient_sur_30_1_et_2(client, entetes_manage, db: Session):
    """Sans réglage, 30 % d'acompte, 1 semaine de recette d'un livrable intermédiaire et 2 d'un
    livrable final ; réglés, relus tels quels."""
    assert parametres.pourcentage_acompte_defaut(db) == 30.0
    assert parametres.duree_recette_intermediaire_semaines(db) == 1
    assert parametres.duree_recette_finale_semaines(db) == 2

    for cle, valeur in ((_CLE_ACOMPTE, 40), (_CLE_RECETTE, 3), (_CLE_RECETTE_INTERMEDIAIRE, 2)):
        reponse = client.put(
            f"/api/v1/parametres/{cle}", json={"valeur": valeur}, headers=entetes_manage
        )
        assert reponse.status_code == 200, reponse.text

    db.expire_all()
    assert parametres.pourcentage_acompte_defaut(db) == 40.0
    assert parametres.duree_recette_finale_semaines(db) == 3
    assert parametres.duree_recette_intermediaire_semaines(db) == 2


def test_gen18_un_acompte_par_defaut_hors_plage_est_refuse(
    client, entetes_manage, db: Session
) -> None:
    """GEN-18 : l'acompte par défaut est toujours proposé **actif**, dans la plage unique de 1 %
    à 99 % au centième (décision du 2026-10-21) — hors d'elle, la fenêtre d'acompte refuserait
    ce qu'elle propose. Zéro n'est plus « aucun acompte ». Rien n'est écrit."""
    reponse = _ecrire(client, entetes_manage, _CLE_ACOMPTE, 0)

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert (corps["details"]["minimum"], corps["details"]["maximum"]) == (1, 99)
    assert parametres.chercher(db, _CLE_ACOMPTE) is None
    assert list(evenements_audit(db)) == []


@pytest.mark.parametrize(
    "valeur",
    [0.5, 0.99, 99.5, 100, 30.123, 30.001, "30", True, None, float("nan"), float("inf")],
)
def test_gen18_les_acomptes_par_defaut_hors_plage(valeur) -> None:
    refus = _refus(_CLE_ACOMPTE, valeur)

    assert (refus.details["minimum"], refus.details["maximum"]) == (1, 99)


def test_gen18_un_acompte_par_defaut_dans_la_plage_est_accepte(
    client, entetes_manage, db: Session
) -> None:
    """De 1 % à 99 % inclus, au centième : relu tel quel."""
    reponse = client.put(
        f"/api/v1/parametres/{_CLE_ACOMPTE}", json={"valeur": 30.25}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert parametres.pourcentage_acompte_defaut(db) == 30.25


@pytest.mark.parametrize("valeur", [1, 30, 99])
def test_gen18_les_acomptes_par_defaut_dans_la_plage(valeur) -> None:
    parametres._valider_valeur(_CLE_ACOMPTE, valeur)


@pytest.mark.parametrize("valeur", [0, 0.5, 99.5])
def test_gen18_un_acompte_par_defaut_ecrit_hors_api_hors_plage_est_ignore(
    db: Session, valeur: float
) -> None:
    """Hors de la plage, un réglage ne peut venir que d'une écriture hors API : ignoré, le repli
    de 30 % s'applique plutôt qu'un acompte que la fenêtre refuserait."""
    db.add(Parametre(cle=_CLE_ACOMPTE, valeur=valeur))
    db.flush()

    assert parametres.pourcentage_acompte_defaut(db) == parametres.defauts()[_CLE_ACOMPTE]


_CLE_TAUX_MIN = parametres.CLE_TAUX_RETRIBUTION_NORMAL_MIN
_CLE_TAUX_MAX = parametres.CLE_TAUX_RETRIBUTION_NORMAL_MAX


def test_gen08_l_intervalle_de_retribution_normal_se_regle(
    client, entetes_manage, db: Session
) -> None:
    """De 50 à 60 % sans réglage ; réglé, relu tel quel. Monter l'intervalle se fait borne haute
    d'abord : la basse ne la dépasse jamais."""
    assert parametres.intervalle_retribution_normal(db) == (50, 60)

    for cle, valeur in ((_CLE_TAUX_MAX, 80), (_CLE_TAUX_MIN, 70)):
        reponse = _ecrire(client, entetes_manage, cle, valeur)
        assert reponse.status_code == 200, reponse.text

    db.expire_all()
    assert parametres.intervalle_retribution_normal(db) == (70, 80)


@pytest.mark.parametrize(
    ("enregistres", "cle", "valeur"),
    [
        # La basse au-dessus de la haute par défaut (60).
        ({}, _CLE_TAUX_MIN, 61),
        # La haute sous la basse par défaut (50).
        ({}, _CLE_TAUX_MAX, 49),
        # La haute remise à son défaut (60), sous une basse réglée à 70.
        ({_CLE_TAUX_MIN: 70, _CLE_TAUX_MAX: 80}, _CLE_TAUX_MAX, 60),
    ],
)
def test_gen08_une_borne_qui_croise_l_autre_est_refusee(
    client, entetes_manage, db: Session, enregistres, cle, valeur
) -> None:
    """La borne en vigueur de l'autre côté, enregistrée ou par défaut, fait foi ; rien n'est
    écrit."""
    for enregistree, sa_valeur in enregistres.items():
        db.add(Parametre(cle=enregistree, valeur=sa_valeur))
    db.commit()
    avant = parametres.intervalle_retribution_normal(db)

    reponse = _ecrire(client, entetes_manage, cle, valeur)

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]
    db.expire_all()
    assert parametres.intervalle_retribution_normal(db) == avant


@pytest.mark.parametrize("valeur", [-1, 101, 55.5, "55", True, None])
def test_gen08_une_borne_hors_de_0_a_100_entier_est_refusee(valeur) -> None:
    refus = _refus(_CLE_TAUX_MIN, valeur)

    assert (refus.details["minimum"], refus.details["maximum"]) == (0, 100)


def test_gen08_des_bornes_inversees_ecrites_hors_api_ramenent_le_defaut(db: Session) -> None:
    db.add(Parametre(cle=_CLE_TAUX_MIN, valeur=70))
    db.add(Parametre(cle=_CLE_TAUX_MAX, valeur=65))
    db.flush()

    assert parametres.intervalle_retribution_normal(db) == (50, 60)


def test_adm04_les_reglages_de_la_generation_se_lisent_en_une_requete(db: Session) -> None:
    """`valeurs` lit plusieurs clés d'un coup, en base ; les accès typés reprennent ce qu'elle a
    lu (`lus=`) : une clé absente n'est pas réglée, une valeur non admise est ignorée."""
    db.add(Parametre(cle=_CLE_ACOMPTE, valeur=40))
    db.add(Parametre(cle=_CLE_RECETTE, valeur=-1))
    db.flush()

    with requetes_sql() as requetes:
        lus = parametres.valeurs(db, parametres.CLES_GENERATION)
        acompte = parametres.pourcentage_acompte_defaut(db, lus=lus)
        finale = parametres.duree_recette_finale_semaines(db, lus=lus)
        intermediaire = parametres.duree_recette_intermediaire_semaines(db, lus=lus)

    assert len(requetes) == 1
    assert lus == {_CLE_ACOMPTE: 40, _CLE_RECETTE: -1}
    assert (acompte, finale, intermediaire) == (40.0, 2, 1)


def test_adm04_une_duree_de_recette_hors_bornes_est_refusee(
    client, entetes_manage, db: Session
) -> None:
    """GEN-13 : une recette se compte en semaines entières, d'une semaine à un an."""
    reponse = _ecrire(client, entetes_manage, _CLE_RECETTE, 0)

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert "semaines" in erreur(reponse)["message"]
    assert parametres.chercher(db, _CLE_RECETTE) is None


@pytest.mark.parametrize(
    "valeur",
    [-1, 1.5, 53, "2", True, None],
    ids=["negatif", "decimal", "au_dela", "texte", "bool", "null"],
)
def test_adm04_les_durees_de_recette_refusees(valeur) -> None:
    assert "semaines" in _refus(_CLE_RECETTE, valeur).message


def test_adm04_une_duree_de_recette_ecrite_hors_api_est_ignoree(db: Session) -> None:
    db.add(Parametre(cle=_CLE_RECETTE, valeur=0))
    db.flush()

    assert parametres.duree_recette_finale_semaines(db) == (parametres.defauts()[_CLE_RECETTE])


M0031 = charger_module(
    Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0031_durees_de_recette.py"
)


M0052 = charger_module(
    Path(__file__).resolve().parents[1] / "alembic" / "versions" / "0052_parametres_au_defaut.py"
)


def _migrer(db: Session, migration: ModuleType, sens: str) -> dict[str, object]:
    """Joue `sens` (`upgrade`, `downgrade`) de `migration` et rend les paramètres qui restent."""
    with Operations.context(MigrationContext.configure(db.connection())):
        getattr(migration, sens)()
    db.expire_all()
    return {p.cle: p.valeur for p in db.query(Parametre).all()}


def test_0031_la_duree_unique_devient_la_duree_finale_reglage_compris(db: Session) -> None:
    """Un réglage d'administrateur n'est pas perdu : 3 semaines restent celles du livrable
    final ; le retour arrière rend la durée unique et retire l'intermédiaire."""
    db.add(Parametre(cle="duree_recette_semaines", valeur=3))
    db.flush()

    apres = _migrer(db, M0031, "upgrade")
    assert apres.get(_CLE_RECETTE) == 3
    assert "duree_recette_semaines" not in apres

    db.add(Parametre(cle=_CLE_RECETTE_INTERMEDIAIRE, valeur=1))
    db.flush()
    avant = _migrer(db, M0031, "downgrade")
    assert avant.get("duree_recette_semaines") == 3
    assert _CLE_RECETTE not in avant
    assert _CLE_RECETTE_INTERMEDIAIRE not in avant


def test_0031_une_duree_finale_deja_posee_l_emporte(db: Session) -> None:
    db.add(Parametre(cle="duree_recette_semaines", valeur=3))
    db.add(Parametre(cle=_CLE_RECETTE, valeur=2))
    db.flush()

    apres = _migrer(db, M0031, "upgrade")

    assert apres.get(_CLE_RECETTE) == 2
    assert "duree_recette_semaines" not in apres


def test_0052_les_reglages_au_defaut_sont_supprimes_les_autres_gardes(db: Session) -> None:
    """Un réglage enregistré à son défaut est supprimé, sans changer la valeur en vigueur ; un
    réglage écarté, une clé libre et une valeur qui n'est pas le défaut (`True`) restent. Le
    retour arrière repose chaque défaut manquant, sans toucher une valeur réglée."""
    db.add_all(
        [
            Parametre(cle=_CLE_FRAIS, valeur=15),
            Parametre(cle=parametres.CLE_SEUIL_FRAICHEUR_HEURES, valeur=24),
            Parametre(cle=parametres.CLE_IA_EFFORT, valeur="low"),
            Parametre(cle=_CLE_ECO, valeur=4),
            Parametre(cle=_CLE_RECETTE_INTERMEDIAIRE, valeur=True),
            Parametre(cle="essai.libre", valeur=15),
        ]
    )
    db.flush()

    apres = _migrer(db, M0052, "upgrade")

    assert apres == {_CLE_ECO: 4, _CLE_RECETTE_INTERMEDIAIRE: True, "essai.libre": 15}

    avant = _migrer(db, M0052, "downgrade")
    assert avant[_CLE_ECO] == 4
    assert avant[_CLE_FRAIS] == 15
    assert set(M0052.DEFAUTS) <= set(avant)


M0053 = charger_module(
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "0053_correspondance_au_defaut.py"
)


def test_0053_les_noms_hubspot_au_defaut_sont_supprimes_les_autres_gardes(db: Session) -> None:
    """Un nom de la correspondance HubSpot enregistré à son défaut est supprimé, un nom propre
    au portail reste ; le retour arrière ne fait rien (un nom absent vaut son défaut)."""
    frais = "hubspot.propriete_transaction.frais_de_gestion"
    eco = "hubspot.propriete_transaction.eco_participation"
    db.add_all(
        [
            Parametre(cle=frais, valeur="frais_de_gestion"),
            Parametre(cle=eco, valeur="eco"),
            Parametre(cle="hubspot.association.signataire", valeur="Signataire"),
        ]
    )
    db.flush()

    assert _migrer(db, M0053, "upgrade") == {eco: "eco"}
    assert _migrer(db, M0053, "downgrade") == {eco: "eco"}


# --- Délai de validité d'une proposition commerciale (ADM-04) ------------------------------

_CLE_VALIDITE = parametres.CLE_DELAI_VALIDITE_PROPOSITION_JOURS


def test_adm04_le_delai_de_validite_replie_sur_30_jours(client, entetes_manage, db: Session):
    """Sans réglage, 30 jours ; réglé, relu tel quel."""
    assert parametres.delai_validite_proposition_jours(db) == 30

    reponse = client.put(
        f"/api/v1/parametres/{_CLE_VALIDITE}", json={"valeur": 45}, headers=entetes_manage
    )
    assert reponse.status_code == 200, reponse.text

    db.expire_all()
    assert parametres.delai_validite_proposition_jours(db) == 45


def test_adm04_un_delai_de_validite_hors_bornes_est_refuse(
    client, entetes_manage, db: Session
) -> None:
    """Un délai de validité se compte en jours entiers, d'un jour à un an."""
    reponse = _ecrire(client, entetes_manage, _CLE_VALIDITE, 0)

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert "jours" in erreur(reponse)["message"]
    assert parametres.chercher(db, _CLE_VALIDITE) is None


@pytest.mark.parametrize(
    "valeur",
    [-1, 1.5, 366, "30", True, None],
    ids=["negatif", "decimal", "au_dela", "texte", "bool", "null"],
)
def test_adm04_les_delais_de_validite_refuses(valeur) -> None:
    assert "jours" in _refus(_CLE_VALIDITE, valeur).message


def test_adm04_un_delai_de_validite_ecrit_hors_api_est_ignore(db: Session) -> None:
    db.add(Parametre(cle=_CLE_VALIDITE, valeur=0))
    db.flush()

    assert (
        parametres.delai_validite_proposition_jours(db)
        == (parametres.defauts()[parametres.CLE_DELAI_VALIDITE_PROPOSITION_JOURS])
    )


# --- Signature : validité, rappel d'expiration ; canal Slack des alertes (INT-12, INT-13) ---


@pytest.mark.parametrize(
    ("cle", "lire", "defaut", "regle", "refuses"),
    [
        (
            parametres.CLE_SIGNATURE_VALIDITE_JOURS,
            parametres.validite_signature_jours,
            30,
            45,
            [0, 366, 1.5, "30", True],
        ),
        (
            parametres.CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS,
            parametres.rappel_expiration_jours,
            5,
            3,
            [0, 31, 2.5, "5", False],
        ),
    ],
    ids=["validite", "rappel"],
)
def test_int12_jours_de_signature_par_defaut_regles_et_bornes(
    client, entetes_manage, db: Session, cle, lire, defaut, regle, refuses
) -> None:
    assert lire(db) == defaut
    for valeur in refuses:
        assert "jours" in _refus(cle, valeur).message, valeur
    reponse = _ecrire(client, entetes_manage, cle, refuses[0])
    assert reponse.status_code == 422, reponse.text

    reponse = client.put(
        f"/api/v1/parametres/{cle}", json={"valeur": regle}, headers=entetes_manage
    )
    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert lire(db) == regle


@pytest.mark.parametrize(
    ("valeur", "admise", "lue"),
    [
        ("C0123ABCD", True, "C0123ABCD"),
        ("", True, None),
        ("#alertes", False, None),
    ],
)
def test_int13_canal_des_alertes(client, entetes_manage, db: Session, valeur, admise, lue) -> None:
    reponse = _ecrire(client, entetes_manage, parametres.CLE_SLACK_CANAL_ALERTES, valeur)

    assert reponse.status_code == (200 if admise else 422), reponse.text
    db.expire_all()
    assert parametres.canal_alertes_slack(db) == lue


def test_int13_formes_du_canal_des_alertes() -> None:
    cle = parametres.CLE_SLACK_CANAL_ALERTES
    parametres._valider_valeur(cle, "G01ABCDEF")
    for valeur in ("c0123abcd", "D0123ABCD", 12):
        _refus(cle, valeur)


def test_int13_un_canal_ecrit_hors_api_est_ignore(db: Session) -> None:
    db.add(Parametre(cle=parametres.CLE_SLACK_CANAL_ALERTES, valeur="#alertes"))
    db.flush()

    assert parametres.canal_alertes_slack(db) is None


# --- Prix du JEH par défaut (ADM-04, PHA-04) -----------------------------------------------

_CLE_PRIX_JEH = parametres.CLE_PRIX_JEH_DEFAUT


def test_adm04_le_prix_du_jeh_par_defaut_replie_sur_450_et_se_regle(
    client, entetes_manage, db: Session
):
    """Sans réglage, 450 € ; réglé, relu tel quel."""
    assert parametres.prix_jeh_defaut(db) == 450

    reponse = client.put(
        f"/api/v1/parametres/{_CLE_PRIX_JEH}", json={"valeur": 412}, headers=entetes_manage
    )

    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert parametres.prix_jeh_defaut(db) == 412


def test_adm04_un_prix_du_jeh_par_defaut_hors_bornes_est_refuse(
    client, entetes_manage, db: Session
) -> None:
    """Un prix nul ferait des phases gratuites sans le dire ; au-delà de 5000 €, c'est une
    faute de frappe ; le prix par défaut est un nombre entier d'euros."""
    reponse = _ecrire(client, entetes_manage, _CLE_PRIX_JEH, 0)

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert "prix du JEH" in erreur(reponse)["message"]
    assert parametres.chercher(db, _CLE_PRIX_JEH) is None


@pytest.mark.parametrize(
    "valeur",
    [-450, 412.5, 0.01, 5001, "450", True, None, float("nan")],
    ids=["negatif", "centimes", "un_centime", "au_dela", "texte", "bool", "null", "nan"],
)
def test_adm04_les_prix_du_jeh_par_defaut_refuses(valeur) -> None:
    assert "prix du JEH" in _refus(_CLE_PRIX_JEH, valeur).message


@pytest.mark.parametrize("valeur", [1, 5000])
def test_adm04_les_prix_du_jeh_par_defaut_admis(valeur) -> None:
    """412 passe par la route dans `test_adm04_le_prix_du_jeh_par_defaut_replie_sur_450…`."""
    parametres._valider_valeur(_CLE_PRIX_JEH, valeur)


def test_adm04_un_prix_du_jeh_ecrit_hors_api_est_ignore(db: Session) -> None:
    db.add(Parametre(cle=_CLE_PRIX_JEH, valeur=0))
    db.flush()

    assert parametres.prix_jeh_defaut(db) == parametres.defauts()[_CLE_PRIX_JEH]


# --- Clé API du fournisseur d'IA : écriture seule et chiffrée (ADM-04, NFR-02, INT-09) ------

_CLE_API = "sk-ant-api03-jeton-de-test-que-rien-ne-doit-restituer"
#: Son aperçu, celui de la Console du fournisseur.
_APERCU = "sk-ant-api03-jet...tuer"


def _enregistrer_cle_api(client, entetes_manage, valeur: str = _CLE_API):
    return client.put(
        f"/api/v1/parametres/{parametres.CLE_IA_CLE_API}",
        json={"valeur": valeur},
        headers=entetes_manage,
    )


def test_nfr02_la_cle_api_n_est_jamais_restituee_en_clair(
    client, entetes_manage, db: Session
) -> None:
    """ADM-04 : « après enregistrement de la clé, ni l'API ni l'écran ni le journal d'audit
    ne la restituent en clair ». NFR-02 ajoute la base : elle y est chiffrée au repos.

    La réponse de l'écriture compte autant que la lecture : c'est elle que l'écran affiche
    juste après l'enregistrement.
    """
    ecriture = _enregistrer_cle_api(client, entetes_manage)

    assert ecriture.status_code == 200, ecriture.text
    liste = client.get("/api/v1/parametres", headers=entetes_manage)
    servi = [ligne for ligne in liste.json() if ligne["cle"] == parametres.CLE_IA_CLE_API]
    assert [ecriture.json()["valeur"]] == [ligne["valeur"] for ligne in servi]
    assert ecriture.json()["valeur"] == {"secret": True, "apercu": _APERCU, "lisible": True}
    assert _CLE_API not in ecriture.text
    assert _CLE_API not in liste.text
    # Ni en clair en base, ni lisible : la colonne ne porte qu'un chiffré (NFR-02).
    assert not base_contient(_CLE_API)
    stocke = parametres.valeur(db, parametres.CLE_IA_CLE_API)
    assert set(stocke) == {"chiffre", "apercu", "cle"}
    assert stocke["chiffre"].startswith("v1.")


def test_nfr04_la_valeur_d_un_secret_n_entre_pas_au_journal(
    client, entetes_manage, db: Session
) -> None:
    """NFR-04 journalise « la modification d'un paramètre, sans la valeur d'un secret ».

    À la rotation, ni la nouvelle valeur ni l'ancienne : l'entrée dit qu'elle a changé, qui
    l'a changée et quand, ce qui suffit à diagnostiquer un incident.
    """
    remplacante = "sk-ant-api03-la-cle-qui-remplace-la-premiere"
    _enregistrer_cle_api(client, entetes_manage)
    _enregistrer_cle_api(client, entetes_manage, remplacante)

    entrees = evenements_audit(db, action="parametre.modification")
    assert [entree.details["creation"] for entree in entrees] == [True, False]
    for entree in entrees:
        assert entree.cible_id == parametres.CLE_IA_CLE_API
        assert entree.details["valeur_avant"] in (None, VALEUR_REDIGEE)
        assert entree.details["valeur_apres"] == VALEUR_REDIGEE
    # Le préfixe de type est dans l'aperçu ; la partie aléatoire, hors de ses bords, nulle part.
    assert not base_contient("on-de-test-que-rien-ne-doit-resti")
    assert not base_contient("cle-qui-remplace-la-premi")


def test_nfr02_l_apercu_est_celui_de_la_console_du_fournisseur(client, entetes_manage) -> None:
    """L'aperçu est celui que la Console du fournisseur affiche dans sa liste de clés : le
    préfixe de type, trois caractères de la partie aléatoire, des points, ses quatre derniers.
    Le préfixe étant commun à toutes les clés, c'est le reste qui les distingue."""
    apercu = _enregistrer_cle_api(client, entetes_manage).json()["valeur"]["apercu"]

    assert apercu == _APERCU


@pytest.mark.parametrize(
    ("clair", "attendu"),
    [
        ("sk-ant-admin01-1FLabcdefghijklmnopqrstuvwxZwAA", "sk-ant-admin01-1FL...ZwAA"),
        ("sk-ant-usr-1FLabcdefghijklmnopqrstuvwxZwAA", "sk-ant-usr-1FL...ZwAA"),
        ("jeton-sans-prefixe-connu-assez-long", "jet...long"),
        # Partie aléatoire trop courte, préfixe de type exclu : rien n'en est montré.
        ("sk-ant-api03-encore-trop-courte-ici", "..."),
    ],
    ids=["admin", "usr", "sans_prefixe", "aleatoire_courte"],
)
def test_nfr02_l_apercu_saute_le_seul_prefixe_de_type(
    client, entetes_manage, clair, attendu
) -> None:
    reponse = _enregistrer_cle_api(client, entetes_manage, clair)

    assert reponse.json()["valeur"]["apercu"] == attendu


def test_nfr02_un_secret_court_ne_devoile_aucun_caractere() -> None:
    """Sur une valeur courte, sept caractères en découvriraient une part appréciable : la
    règle vaut pour tout secret à venir, pas seulement pour la clé du fournisseur d'IA."""
    assert apercu("sk-court") == "..."
    assert apercu("x" * 27) == "..."
    assert apercu("x" * 28) == "xxx...xxxx"


def test_nfr02_une_cle_api_inexploitable_est_refusee(client, entetes_manage, db: Session) -> None:
    """Le champ étant en écriture seule, l'écran renvoie l'aperçu là où il afficherait une
    valeur : l'accepter effacerait la clé enregistrée par sa propre représentation."""
    reponse = _ecrire(
        client, entetes_manage, parametres.CLE_IA_CLE_API, {"secret": True, "apercu": _APERCU}
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert parametres.chercher(db, parametres.CLE_IA_CLE_API) is None


@pytest.mark.parametrize(
    "valeur",
    ["", "   ", "sk-court", 1, None, _APERCU],
    ids=["vide", "blancs", "trop_courte", "entier", "null", "apercu_saisi"],
)
def test_nfr02_les_cles_api_inexploitables(valeur) -> None:
    _refus(parametres.CLE_IA_CLE_API, valeur)


def test_nfr02_un_refus_ne_cite_jamais_la_cle_soumise(client, entetes_manage) -> None:
    """Citer la valeur refusée, ce serait renvoyer un secret dans une réponse d'API — à
    l'endroit même qui doit l'en empêcher. Ici, une clé valide mais démesurée."""
    demesuree = "sk-ant-api03-" + "z" * 600

    reponse = _enregistrer_cle_api(client, entetes_manage, demesuree)

    assert reponse.status_code == 422, reponse.text
    assert "zzzz" not in reponse.text


def test_int09_la_cle_api_se_relit_en_clair_pour_l_appel_sortant(client, entetes_manage) -> None:
    """Un secret en écriture seule reste utilisable : il se déchiffre pour l'appel, et là
    seulement. Session neuve — ce que verrait le processus après un redémarrage (ADM-04)."""
    _enregistrer_cle_api(client, entetes_manage)

    session = SessionLocal()
    try:
        assert parametres.cle_api_ia(session) == _CLE_API
    finally:
        session.close()


def test_int09_sans_cle_api_l_action_est_refusee_avec_un_message_explicite(db: Session) -> None:
    """INT-09 : « sans clé configurée, l'analyse est refusée avec un message invitant un
    administrateur à la renseigner » — jamais une clé vide passée au fournisseur."""
    with pytest.raises(AppError) as refus:
        parametres.cle_api_ia(db)

    assert refus.value.http_status == 404
    assert "administrateur" in refus.value.message
    assert "paramètres" in refus.value.message


def test_int09_une_cle_api_illisible_est_refusee_comme_une_cle_absente(
    client, entetes_manage, db: Session
) -> None:
    """Secret d'infrastructure changé, ligne altérée, chiffré recopié d'un autre paramètre :
    le remède est le même qu'une clé absente — l'enregistrer de nouveau."""
    _enregistrer_cle_api(client, entetes_manage)
    db.expire_all()
    ligne = db.get(Parametre, parametres.CLE_IA_CLE_API)
    ligne.valeur = {**ligne.valeur, "chiffre": "v1.ZmF1eC1jaGlmZnJl"}
    db.flush()

    with pytest.raises(AppError) as refus:
        parametres.cle_api_ia(db)

    assert refus.value.http_status == 404
    assert "administrateur" in refus.value.message


def test_nfr02_une_cle_api_chiffree_avec_une_autre_cle_est_a_ressaisir(
    client, entetes_manage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Audit S4 : `ENCRYPTION_KEY` changée, la clé enregistrée ne se déchiffre plus. La page
    Paramètres la montre à ressaisir — ni 500, ni « enregistrée » trompeur."""
    _enregistrer_cle_api(client, entetes_manage)

    monkeypatch.setenv("ENCRYPTION_KEY", "ab" * 32)
    get_settings.cache_clear()
    liste = client.get("/api/v1/parametres", headers=entetes_manage)

    assert liste.status_code == 200, liste.text
    [servi] = [ligne for ligne in liste.json() if ligne["cle"] == parametres.CLE_IA_CLE_API]
    assert servi["valeur"] == {"secret": True, "apercu": _APERCU, "lisible": False}


# --- Modèle du fournisseur d'IA (ADM-04, INT-09) --------------------------------------------


def test_adm04_le_modele_ia_a_un_defaut_et_se_regle(client, entetes_manage, db: Session) -> None:
    """Le modèle est un paramètre : réglable sans redéploiement, avec un défaut connu."""
    assert parametres.modele_ia(db) == "claude-sonnet-5-5"

    reponse = client.put(
        f"/api/v1/parametres/{parametres.CLE_IA_MODELE}",
        json={"valeur": "claude-opus-4-5-20251101"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert parametres.modele_ia(db) == "claude-opus-4-5-20251101"


def test_adm04_un_modele_ia_inexploitable_est_refuse(client, entetes_manage) -> None:
    """Un modèle est un identifiant, pas une phrase : refusé à la saisie, là où on le corrige."""
    reponse = _ecrire(client, entetes_manage, parametres.CLE_IA_MODELE, "le plus récent")

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]


@pytest.mark.parametrize("valeur", ["", " ", "claude opus 5", 5, None, ["claude-opus-5"]])
def test_adm04_les_modeles_ia_inexploitables(valeur) -> None:
    _refus(parametres.CLE_IA_MODELE, valeur)


def test_adm04_un_modele_ia_ecrit_hors_api_ne_bloque_pas_l_analyse(db: Session) -> None:
    """Repli sur le défaut plutôt qu'un appel au fournisseur avec un modèle inexistant."""
    db.add(Parametre(cle=parametres.CLE_IA_MODELE, valeur="modèle maison"))
    db.flush()

    assert parametres.modele_ia(db) == parametres.defauts()[parametres.CLE_IA_MODELE]


def test_adm04_l_effort_ia_a_un_defaut_et_se_regle(client, entetes_manage, db: Session) -> None:
    """L'effort est un paramètre, comme le modèle : `low` à défaut de réglage."""
    assert parametres.effort_ia(db) == "low"

    reponse = client.put(
        f"/api/v1/parametres/{parametres.CLE_IA_EFFORT}",
        json={"valeur": "high"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert parametres.effort_ia(db) == "high"


def test_adm04_un_effort_ia_hors_liste_est_refuse(client, entetes_manage) -> None:
    """Seuls les niveaux du fournisseur passent : une faute de frappe partirait en `400`."""
    reponse = _ecrire(client, entetes_manage, parametres.CLE_IA_EFFORT, "faible")

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]


@pytest.mark.parametrize("valeur", ["", "LOW", " low", "max", 1, None, ["low"]])
def test_adm04_les_efforts_ia_hors_liste(valeur) -> None:
    _refus(parametres.CLE_IA_EFFORT, valeur)


def test_adm04_un_effort_ia_ecrit_hors_api_ne_bloque_pas_l_analyse(db: Session) -> None:
    db.add(Parametre(cle=parametres.CLE_IA_EFFORT, valeur="extreme"))
    db.flush()

    assert parametres.effort_ia(db) == parametres.defauts()[parametres.CLE_IA_EFFORT]


_CLE_ADRESSE_PRESIDENT = parametres.CLE_SIGNATURE_ADRESSE_PRESIDENT


@pytest.mark.parametrize(
    ("valeur", "attendu"),
    [
        ({"active": True, "email": "signature@etic.test"}, "signature@etic.test"),
        # Décochée, l'adresse est gardée mais l'annuaire fait foi ; sans adresse aussi.
        ({"active": False, "email": "signature@etic.test"}, None),
        ({"active": False, "email": None}, None),
    ],
)
def test_sig02_l_adresse_de_signature_du_president_se_regle(
    client, entetes_manage, db: Session, valeur, attendu
) -> None:
    assert parametres.adresse_signature_president(db) is None

    reponse = client.put(
        f"/api/v1/parametres/{_CLE_ADRESSE_PRESIDENT}",
        json={"valeur": valeur},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    db.expire_all()
    assert parametres.adresse_signature_president(db) == attendu


def test_sig02_une_adresse_de_signature_inexploitable_est_refusee(
    client, entetes_manage, db: Session
) -> None:
    """Cochée sans adresse valide, chaque envoi échouerait chez le prestataire."""
    reponse = client.put(
        f"/api/v1/parametres/{_CLE_ADRESSE_PRESIDENT}",
        json={"valeur": {"active": True, "email": None}},
        headers=entetes_manage,
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"] == ["body", "valeur"]
    assert parametres.chercher(db, _CLE_ADRESSE_PRESIDENT) is None


@pytest.mark.parametrize(
    "valeur",
    [
        {"active": True, "email": ""},
        {"active": True, "email": "signature"},
        {"active": True, "email": " signature@etic.test"},
        {"active": True, "email": "signature@.etic.test"},
        {"active": True, "email": "signature@etic..test"},
        {"active": True, "email": "a,b@etic.test"},
        {"active": True, "email": "<x>@etic.test"},
        {"active": "oui", "email": "signature@etic.test"},
        {"active": True},
        {"active": True, "email": "signature@etic.test", "autre": 1},
        "signature@etic.test",
        True,
    ],
)
def test_sig02_les_adresses_de_signature_inexploitables(valeur) -> None:
    _refus(_CLE_ADRESSE_PRESIDENT, valeur)


def test_sig02_une_adresse_de_signature_ecrite_hors_api_est_ignoree(db: Session) -> None:
    db.add(Parametre(cle=_CLE_ADRESSE_PRESIDENT, valeur={"active": True, "email": None}))
    db.flush()

    assert parametres.adresse_signature_president(db) is None


def test_adm04_les_modeles_proposes_sont_lus_avec_la_cle_enregistree(
    client, entetes_manage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le catalogue part avec la clé déchiffrée, et seulement elle (`claude.lister_modeles`
    est exercé contre un transport simulé dans `test_ia_claude.py`)."""
    from app.integrations.ia import claude
    from app.integrations.ia.base import ModeleDisponible

    cles_recues: list[str] = []

    def lister(cle_api: str) -> list[ModeleDisponible]:
        cles_recues.append(cle_api)
        return [ModeleDisponible(id="claude-opus-5-5", nom="Claude Opus 5.5")]

    monkeypatch.setattr(claude, "lister_modeles", lister)
    _enregistrer_cle_api(client, entetes_manage)

    reponse = client.get("/api/v1/parametres/ia/modeles", headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == [{"id": "claude-opus-5-5", "nom": "Claude Opus 5.5"}]
    assert cles_recues == [_CLE_API]


def test_adm04_sans_cle_api_aucun_modele_n_est_propose(client, entetes_manage) -> None:
    reponse = client.get("/api/v1/parametres/ia/modeles", headers=entetes_manage)

    assert reponse.status_code == 404, reponse.text
    assert "administrateur" in erreur(reponse)["message"]


def test_adm04_les_modeles_proposes_sont_reserves_a_un_manage(client, entetes_read) -> None:
    reponse = client.get("/api/v1/parametres/ia/modeles", headers=entetes_read)

    assert reponse.status_code == 403, reponse.text


# --- Création stricte (ADM-04) --------------------------------------------------------------


def test_adm04_creation_stricte_d_un_parametre(client, entetes_manage, db: Session) -> None:
    """`POST` crée la clé et journalise `parametre.modification` avec `creation: true`."""
    reponse = client.post(
        "/api/v1/parametres",
        json={"cle": "essai.reglage", "valeur": 0.05},
        headers=entetes_manage,
    )

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["cle"] == "essai.reglage"
    assert reponse.json()["valeur"] == 0.05
    (entree,) = evenements_audit(db, action="parametre.modification")
    assert entree.cible_id == "essai.reglage"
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
        "/api/v1/parametres", json={"cle": "Frais Gestion", "valeur": 1}, headers=entetes_manage
    )
    valeur_invalide = client.post(
        "/api/v1/parametres",
        json={"cle": parametres.CLE_POURCENTAGE_FRAIS_GESTION_DEFAUT, "valeur": -5},
        headers=entetes_manage,
    )

    assert cle_invalide.status_code == 400, cle_invalide.text
    assert erreur(cle_invalide)["details"]["attendu"]
    assert valeur_invalide.status_code == 422, valeur_invalide.text
    assert erreur(valeur_invalide)["details"]["minimum"] == 0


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
    for valeur in (12, 48):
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


# --- Préfixes réservés ------------------------------------------------------------------------


def test_un_prefixe_reserve_ferme_les_routes_generiques_a_ses_cles(
    client, entetes_manage, db: Session, monkeypatch
) -> None:
    """Le registre est tenu par le module propriétaire : `parametres` ne connaît aucun préfixe.
    Le `_` d'un préfixe n'est pas un joker : `essai_x.` ne couvre pas `essaiax.`."""
    monkeypatch.setattr(parametres, "_PREFIXES_RESERVES", {})
    parametres.reserver_prefixe("essai_x.", message="Réglé ailleurs.")
    db.add_all([Parametre(cle="essai_x.a", valeur=1), Parametre(cle="essaiax.b", valeur=2)])
    db.commit()

    liste = client.get("/api/v1/parametres", headers=entetes_manage).json()
    refus = client.put("/api/v1/parametres/essai_x.a", json={"valeur": 3}, headers=entetes_manage)

    assert [ligne["cle"] for ligne in liste] == ["essaiax.b"]
    assert refus.status_code == 400
    assert erreur(refus)["message"] == "Réglé ailleurs."


def test_seul_le_proprietaire_ecrit_une_cle_reservee(db: Session, principal_manage) -> None:
    cle = "hubspot.association.client"
    parametre = parametres.definir_reservee(
        db, cle=cle, valeur="Client", defaut="Client.e", principal=principal_manage
    )
    assert parametre is not None
    assert parametre.valeur == "Client"

    # Le défaut supprime la clé plutôt que de l'enregistrer.
    assert (
        parametres.definir_reservee(
            db, cle=cle, valeur="Client.e", defaut="Client.e", principal=principal_manage
        )
        is None
    )
    assert db.get(Parametre, cle) is None

    with pytest.raises(ValueError, match="aucun préfixe réservé"):
        parametres.definir_reservee(
            db, cle="seuil.fraicheur_heures", valeur=12, defaut=24.0, principal=principal_manage
        )
