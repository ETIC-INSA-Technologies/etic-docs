"""Frais de l'étude fixés depuis la carte — frais de gestion et éco-participation (§5.4.4).

Décision §15.8, amendée le 2026-10-04 : le JSON d'étude porte des **montants** en euros. Le
commercial saisit chaque frais en **% du prix total signé** (frais compris) ou en **euros** ; le
serveur traduit et fige le montant dans `frais_saisis`, qui prime sur la propriété HubSpot et sur
le pourcentage par défaut des Paramètres.
"""

from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from app.models import Incoherence
from app.services import audit, coherence_json
from tests.aides import erreur, evenements_audit

CHEMIN_LECTURE = "/api/v1/carte/frais/lecture"
CHEMIN_FIXATION = "/api/v1/carte/frais"


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def hubspot(transaction_hubspot, contacts_hubspot):
    """Transaction de 1000 € sans frais, sans frais renseignés : le défaut s'applique."""

    def _hubspot(**proprietes: str) -> None:
        transaction_hubspot(
            proprietes={"amount": "", "total_signe_sans_frais": "1000", **proprietes}
        )
        contacts_hubspot()

    return _hubspot


def _fixer(requete_carte, entetes, etude, frais_gestion, eco_participation):
    return requete_carte(
        CHEMIN_FIXATION,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "frais_gestion": frais_gestion,
            "eco_participation": eco_participation,
        },
        entetes_droits=entetes,
    )


# --- Calcul ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("fixes", "pourcentages", "attendu"),
    [
        # 1000 / 0,82 = 1219,51 € de total : 15 % et 3 % de ce total.
        ({}, {"f": 15, "e": 3}, {"f": 182.93, "e": 36.59}),
        # Un frais fixe entre dans le total sur lequel porte l'autre : 3200 / 0,85 × 15 %.
        ({"e": 2200}, {"f": 15}, {"f": 564.71, "e": 2200.0}),
        ({"f": 200, "e": 5}, {}, {"f": 200.0, "e": 5.0}),
        ({}, {"f": 0}, {"f": 0.0}),
    ],
)
def test_le_pourcentage_porte_sur_le_prix_total_signe_frais_compris(fixes, pourcentages, attendu):
    montants = coherence_json.montants_frais(1000, fixes=fixes, pourcentages=pourcentages)

    assert montants == attendu
    total = 1000 + sum(montants.values())
    for champ, pourcentage in pourcentages.items():
        assert montants[champ] == pytest.approx(total * pourcentage / 100, abs=0.01)


@pytest.mark.parametrize(("base", "pourcentages"), [(None, {"f": 15}), (1000, {"f": 60, "e": 40})])
def test_sans_solution_le_frais_en_pourcentage_reste_vide(base, pourcentages):
    """Sans prix, ou à 100 % ensemble, aucun montant ne se calcule : rien n'est inventé."""
    montants = coherence_json.montants_frais(base, fixes={"x": 10}, pourcentages=pourcentages)

    assert montants == {"x": 10.0, **dict.fromkeys(pourcentages)}


# --- Lecture ---------------------------------------------------------------------------


def test_la_carte_lit_les_frais_leur_base_et_les_defauts(
    requete_carte, liaison_carte, entetes_write, etude, hubspot
):
    hubspot()

    reponse = requete_carte(
        CHEMIN_LECTURE,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {
        "prix_sans_frais": 1000.0,
        "frais_gestion": {"montant": 182.93, "pourcentage_defaut": 15.0},
        "eco_participation": {"montant": 36.59, "pourcentage_defaut": 3.0},
    }


def test_un_lecteur_ne_lit_pas_les_frais(
    requete_carte, liaison_carte, entetes_read, etude, hubspot
):
    """La lecture resynchronise le JSON (MET-10) : c'est une écriture, réservée à `write`."""
    hubspot()

    reponse = requete_carte(
        CHEMIN_LECTURE,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403, reponse.text


# --- Fixation --------------------------------------------------------------------------


def test_un_pourcentage_et_un_montant_sont_figes_en_euros(
    client, entetes_manage, requete_carte, liaison_carte, entetes_write, etude, hubspot, db: Session
):
    hubspot()

    reponse = _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "pourcentage", "valeur": 15},
        {"mode": "montant", "valeur": 2200},
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["frais_gestion"]["montant"] == 564.71
    assert reponse.json()["eco_participation"]["montant"] == 2200.0
    payload = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()[
        "payload"
    ]
    assert payload["frais_saisis"] == {
        "montant_frais_gestion": 564.71,
        "montant_eco_participation": 2200.0,
    }
    assert payload["transaction"]["montant_frais_gestion"] == 564.71

    (entree,) = evenements_audit(db, action=audit.ACTION_FRAIS_FIXATION)
    assert entree.details["saisies"]["frais_gestion"] == {"mode": "pourcentage", "valeur": 15.0}
    assert entree.details["montants"]["montant_frais_gestion"] == 564.71


def test_le_montant_fige_ne_suit_plus_le_prix_et_prime_sur_hubspot(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, db: Session
):
    """Le pourcentage est traduit **à la saisie** : un prix revu ensuite ne le change pas, et
    une propriété renseignée depuis dans HubSpot ne l'écrase pas — sans ouvrir d'incohérence,
    puisque la référence HubSpot du contrôle tient compte de la saisie."""
    hubspot()
    _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "pourcentage", "valeur": 15},
        {"mode": "pourcentage", "valeur": 3},
    )
    hubspot(total_signe_sans_frais="5000", frais_de_gestion="999")

    reponse = requete_carte(
        CHEMIN_LECTURE,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.json()["frais_gestion"]["montant"] == 182.93
    assert reponse.json()["eco_participation"]["montant"] == 36.59
    assert reponse.json()["prix_sans_frais"] == 5000.0
    assert db.query(Incoherence).filter(Incoherence.levee_at.is_(None)).count() == 0


def test_des_pourcentages_qui_atteignent_100_sont_refuses(
    requete_carte, liaison_carte, entetes_write, etude, hubspot
):
    hubspot()

    reponse = _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "pourcentage", "valeur": 60},
        {"mode": "pourcentage", "valeur": 40},
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "pourcentages_excessifs"


def test_un_pourcentage_sur_un_prix_inconnu_est_refuse(
    requete_carte, liaison_carte, entetes_write, etude, transaction_hubspot, contacts_hubspot
):
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot()

    reponse = _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "pourcentage", "valeur": 15},
        {"mode": "montant", "valeur": 30},
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "prix_inconnu"


@pytest.mark.parametrize(
    "saisie",
    [
        {"mode": "pourcentage", "valeur": 100},
        {"mode": "montant", "valeur": -1},
        {"mode": "taux", "valeur": 15},
    ],
)
def test_une_saisie_invalide_est_refusee(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, saisie
):
    hubspot()

    reponse = _fixer(requete_carte, entetes_write, etude, saisie, {"mode": "montant", "valeur": 30})

    assert reponse.status_code == 422, reponse.text


def test_15_37_fixer_les_frais_ouvre_puis_leve_le_montant_incoherent(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, db: Session
):
    """Le montant incohérent ne ferme pas la fixation des frais, et la fixation le réévalue
    sur-le-champ : des frais qui cassent la somme l'ouvrent, des frais justes le lèvent."""
    hubspot(amount="1200", frais_de_gestion="150", eco_participation="50")

    def ouvertes() -> set[str]:
        db.expire_all()
        return {i.nature for i in db.query(Incoherence).filter(Incoherence.levee_at.is_(None))}

    faux = {"mode": "montant", "valeur": 300}
    assert _fixer(requete_carte, entetes_write, etude, faux, faux).status_code == 200
    assert ouvertes() == {"montant_incoherent"}

    juste = _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "montant", "valeur": 150},
        {"mode": "montant", "valeur": 50},
    )

    assert juste.status_code == 200, juste.text
    assert ouvertes() == set()
