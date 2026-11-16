"""Rétribution des intervenants fixée depuis la carte ou l'admin — GEN-08, HUB-12, ADM-06 (§5.5).

L'onglet « Intervenants » de la carte d'étude règle le taux de chaque intervenant, sur le
modèle des frais (`test_frais.py`) : lecture à l'ouverture, confirmation, chacune précédée d'une
resynchronisation (MET-10). C'est la seule voie d'écriture du taux hors de l'édition libre du
JSON (MET-17). Un document qui imprime le taux le lit : son refus sans taux est éprouvé dans
`test_generation.py`.

L'admin dispose de la même action, sur l'étude (`/etudes/{id}/retribution`) : les tests de
lecture, d'effet et de refus sont joués sur les deux surfaces (`lire`, `fixer`).
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.logging import HORS_JOURNAL_ERREURS
from app.services import audit, parametres
from tests.aides import erreur, evenements_audit

CHEMIN_LECTURE = "/api/v1/carte/retribution/lecture"
CHEMIN_CONFIRMATION = "/api/v1/carte/retribution"
CHEMIN_ADMIN_LECTURE = "/api/v1/etudes/{}/retribution/lecture"
CHEMIN_ADMIN_CONFIRMATION = "/api/v1/etudes/{}/retribution"

INTERVENANT = "C-INTERVENANT"
AUTRE = "C-AUTRE"
SIGNATAIRE = "C-SIGNATAIRE"

CONTACTS: tuple[tuple[str, tuple[str, ...], dict[str, Any]], ...] = (
    (INTERVENANT, ("Intervenant.e",), {"firstname": "Jeanne", "lastname": "Martin"}),
    (AUTRE, ("Intervenant.e",), {"firstname": "Paul", "lastname": "Second"}),
    (SIGNATAIRE, ("Signataire",), {"firstname": "Paul", "lastname": "Durand"}),
)

SURFACES = ("carte", "admin")


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture(autouse=True)
def _hubspot(transaction_hubspot, contacts_hubspot) -> None:
    """Deux intervenants et un signataire associés à la transaction : la resynchronisation qui
    précède chaque action les porte dans le bloc Personnes."""
    transaction_hubspot()
    contacts_hubspot(CONTACTS)


def _corps_taux(taux_pourcent: int, contact: str, corps: dict[str, Any]) -> dict[str, Any]:
    return {
        "taux": [{"hubspot_contact_id": contact, "taux_pourcent": taux_pourcent}],
        "confirmation": True,
        **corps,
    }


@pytest.fixture(params=SURFACES)
def lire(request, client, entetes_manage, requete_carte, liaison_carte, entetes_write, etude):
    """Ouverture de la fenêtre, depuis la carte ou depuis l'admin (ADM-06)."""
    if request.param == "carte":
        return lambda: requete_carte(
            CHEMIN_LECTURE,
            corps={"hubspot_deal_id": etude.hubspot_deal_id},
            entetes_droits=entetes_write,
        )
    return lambda: client.post(CHEMIN_ADMIN_LECTURE.format(etude.id), headers=entetes_manage)


@pytest.fixture(params=SURFACES)
def fixer(request, client, entetes_manage, requete_carte, liaison_carte, entetes_write, etude):
    """Confirmation d'un taux, depuis la carte ou depuis l'admin (ADM-06) : même effet, mêmes
    refus. `corps` complète ou remplace les champs envoyés (`confirmation=False`)."""

    def _par_la_carte(taux_pourcent: int, contact: str = INTERVENANT, **corps: Any):
        return requete_carte(
            CHEMIN_CONFIRMATION,
            corps={
                "hubspot_deal_id": etude.hubspot_deal_id,
                **_corps_taux(taux_pourcent, contact, corps),
            },
            entetes_droits=entetes_write,
        )

    def _par_l_admin(taux_pourcent: int, contact: str = INTERVENANT, **corps: Any):
        return client.put(
            CHEMIN_ADMIN_CONFIRMATION.format(etude.id),
            json=_corps_taux(taux_pourcent, contact, corps),
            headers=entetes_manage,
        )

    return _par_la_carte if request.param == "carte" else _par_l_admin


def _taux_du_json(client, entetes_manage, etude) -> dict[str, float | None]:
    payload = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()[
        "payload"
    ]
    return {
        ligne["hubspot_contact_id"]: ligne["taux_retribution"]
        for ligne in payload["personnes"]["intervenants"]
    }


def _refus(reponse, statut: int) -> str:
    assert reponse.status_code == statut, reponse.text
    return erreur(reponse)["details"]["errors"][0]["type"]


# --- Lecture ----------------------------------------------------------------------------


def test_la_fenetre_sert_un_taux_par_intervenant_de_l_etude(lire, etude):
    """« fenêtre « Rétribution » → un contrôle par intervenant de l'étude », seuils servis."""
    reponse = lire()

    assert reponse.status_code == 200, reponse.text
    fenetre = reponse.json()
    assert fenetre["etude_id"] == etude.id
    assert {ligne["hubspot_contact_id"] for ligne in fenetre["taux"]} == {INTERVENANT, AUTRE}
    assert all(ligne["taux_pourcent"] is None for ligne in fenetre["taux"])
    assert (fenetre["seuil_usuel_min_pourcent"], fenetre["seuil_usuel_max_pourcent"]) == (50, 60)


def test_un_lecteur_n_ouvre_pas_la_fenetre(requete_carte, liaison_carte, entetes_read, etude):
    """Comme les frais : la fenêtre est une écriture (AUTH-06), sa lecture comprise — elle
    resynchronise (MET-10)."""
    reponse = requete_carte(
        CHEMIN_LECTURE,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403, reponse.text


@pytest.mark.parametrize(
    ("methode", "chemin", "corps"),
    [
        ("POST", CHEMIN_ADMIN_LECTURE, None),
        ("PUT", CHEMIN_ADMIN_CONFIRMATION, _corps_taux(55, INTERVENANT, {})),
    ],
)
def test_l_admin_exige_manage_et_une_etude_existante(
    client, entetes_write, entetes_manage, etude, methode, chemin, corps, db: Session
):
    """`eticdocs.write` suffit à la carte, pas à l'admin (AUTH-08) ; une étude inconnue : `404`,
    rien d'écrit."""
    refus = client.request(methode, chemin.format(etude.id), json=corps, headers=entetes_write)
    absente = client.request(methode, chemin.format(987654), json=corps, headers=entetes_manage)

    assert refus.status_code == 403, refus.text
    assert erreur(refus)["details"]["required_permission"] == "eticdocs.manage"
    assert absente.status_code == 404, absente.text
    assert evenements_audit(db) == []


# --- Confirmation -----------------------------------------------------------------------


def test_un_taux_de_45_pourcent_est_accepte_et_signale_comme_inhabituel(fixer, db: Session):
    """« 45 % → avertissement, enregistrement possible » : le serveur accepte et journalise."""
    reponse = fixer(45)

    assert reponse.status_code == 200, reponse.text
    fenetre = reponse.json()
    ligne = next(t for t in fenetre["taux"] if t["hubspot_contact_id"] == INTERVENANT)
    assert ligne["taux_pourcent"] == 45
    assert ligne["inhabituel"] is True
    assert fenetre["message_inhabituel"]
    entree = evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)[-1]
    assert entree.details["inhabituels"] == [INTERVENANT]
    assert entree.details["taux_pourcent"] == {INTERVENANT: 45}


def test_un_taux_inhabituel_confirme_entre_au_journal_des_erreurs(fixer, caplog):
    """Un avertissement à relire depuis l'admin, pas seulement une ligne du conteneur."""
    with caplog.at_level(logging.WARNING):
        assert fixer(45).status_code == 200

    (trace,) = [
        r for r in caplog.records if r.getMessage() == "taux de rétribution inhabituels confirmés"
    ]
    assert trace.levelno == logging.WARNING
    assert not getattr(trace, HORS_JOURNAL_ERREURS, False)
    assert trace.intervalle_normal == [50, 60]


def test_l_intervalle_normal_suit_les_parametres(client, entetes_manage, fixer):
    """ADM-04 : l'intervalle réglé est celui que la fenêtre sert et juge. Descendre l'intervalle
    se fait borne basse d'abord : elle ne dépasse jamais la haute."""
    for cle, valeur in (
        (parametres.CLE_TAUX_RETRIBUTION_NORMAL_MIN, 40),
        (parametres.CLE_TAUX_RETRIBUTION_NORMAL_MAX, 50),
    ):
        reponse = client.put(
            f"/api/v1/parametres/{cle}", json={"valeur": valeur}, headers=entetes_manage
        )
        assert reponse.status_code == 200, reponse.text

    fenetre = fixer(45).json()
    assert (fenetre["seuil_usuel_min_pourcent"], fenetre["seuil_usuel_max_pourcent"]) == (40, 50)
    assert "inférieur à 40 % ou supérieur à 50 %" in fenetre["message_inhabituel"]
    ligne = next(t for t in fenetre["taux"] if t["hubspot_contact_id"] == INTERVENANT)
    assert ligne["inhabituel"] is False

    fenetre = fixer(55).json()
    ligne = next(t for t in fenetre["taux"] if t["hubspot_contact_id"] == INTERVENANT)
    assert ligne["inhabituel"] is True


def test_un_taux_usuel_n_est_pas_signale(fixer, db: Session):
    fenetre = fixer(55).json()

    ligne = next(t for t in fenetre["taux"] if t["hubspot_contact_id"] == INTERVENANT)
    assert ligne["inhabituel"] is False
    entree = evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)[-1]
    assert entree.details["inhabituels"] == []


def test_les_taux_confirmes_sont_ecrits_dans_le_json_et_preremplis_ensuite(
    client, entetes_manage, fixer, lire, etude
):
    """« taux enregistrés et pré-remplis à la réouverture » (§5.4.1, bloc Personnes).

    Les deux surfaces se croisent : un taux confirmé depuis l'une se relit depuis l'autre."""
    fixer(55)

    assert _taux_du_json(client, entetes_manage, etude)[INTERVENANT] == 0.55
    fenetre = lire().json()
    ligne = next(t for t in fenetre["taux"] if t["hubspot_contact_id"] == INTERVENANT)
    assert ligne["taux_pourcent"] == 55


def test_sans_confirmation_rien_n_est_enregistre(fixer, db: Session):
    reponse = fixer(55, confirmation=False)

    assert _refus(reponse, 422) == "confirmation_requise"
    assert not evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)


def test_un_taux_pour_un_contact_qui_n_est_pas_intervenant_est_refuse(fixer, db: Session):
    reponse = fixer(55, contact=SIGNATAIRE)

    assert _refus(reponse, 422) == "intervenant_hors_etude"
    assert not evenements_audit(db, action=audit.ACTION_RETRIBUTION_CONFIRMATION)


def test_la_confirmation_n_ecrit_que_les_taux_et_ne_touche_pas_aux_autres_blocs(
    client, entetes_manage, fixer, etude
):
    """Écriture chirurgicale : un intervenant omis garde son taux, les clients restent."""
    fixer(60, contact=AUTRE)

    fixer(55, contact=INTERVENANT)

    assert _taux_du_json(client, entetes_manage, etude) == {INTERVENANT: 0.55, AUTRE: 0.6}
    payload = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()[
        "payload"
    ]
    assert payload["personnes"]["clients"] == []
