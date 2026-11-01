"""Frais de l'étude fixés depuis la carte — frais de gestion et éco-participation (HUB-11).

Décision §15.39 : HubSpot est le seul stockage des montants. Le commercial saisit chaque frais en
**% du prix total signé** (frais compris) ou en **euros** ; le serveur traduit en euros, écrit
les deux frais **et le montant recalculé** dans la transaction, puis resynchronise. Les
pourcentages par défaut des Paramètres ne font que pré-remplir la saisie d'un frais absent.
"""

from __future__ import annotations

import httpx
import pytest
from sqlalchemy.orm import Session

from app.models import Incoherence
from app.services import audit, coherence_json
from tests import HOTE_HUBSPOT
from tests.aides import erreur, evenements_audit
from tests.conftest import MOTIF_TRANSACTION_HUBSPOT

CHEMIN_LECTURE = "/api/v1/carte/frais/lecture"
CHEMIN_FIXATION = "/api/v1/carte/frais"


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def hubspot(transaction_hubspot_modifiable, contacts_hubspot):
    """Transaction de 1000 € sans frais, sans frais renseignés. Rend les écritures reçues."""

    def _hubspot(**proprietes: str) -> list[dict[str, str]]:
        contacts_hubspot()
        return transaction_hubspot_modifiable(
            {"amount": "", "total_signe_sans_frais": "1000", **proprietes}
        )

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
    """Sans frais dans la transaction, aucun montant n'est inventé : les défauts ne sont servis
    que pour pré-remplir la saisie."""
    hubspot()

    reponse = requete_carte(
        CHEMIN_LECTURE,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {
        "prix_sans_frais": 1000.0,
        "montant_transaction": None,
        "frais_gestion": {"montant": None, "pourcentage_defaut": 15.0},
        "eco_participation": {"montant": None, "pourcentage_defaut": 3.0},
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


def test_les_frais_et_le_montant_sont_ecrits_dans_hubspot(
    client, entetes_manage, requete_carte, liaison_carte, entetes_write, etude, hubspot, db: Session
):
    """Un pourcentage est traduit en euros à la saisie ; les deux frais et le montant recalculé
    partent dans la transaction, et le JSON les relit — il n'en garde aucune copie à lui."""
    ecritures = hubspot()

    reponse = _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "pourcentage", "valeur": 15},
        {"mode": "montant", "valeur": 2200},
    )

    assert reponse.status_code == 200, reponse.text
    assert ecritures == [
        {"frais_de_gestion": "564.71", "eco_participation": "2200", "amount": "3764.71"}
    ]
    assert reponse.json()["frais_gestion"]["montant"] == 564.71
    assert reponse.json()["eco_participation"]["montant"] == 2200.0
    assert reponse.json()["montant_transaction"] == 3764.71
    payload = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()[
        "payload"
    ]
    assert "frais_saisis" not in payload
    assert payload["transaction"] == {
        "montant": 3764.71,
        "total_signe_sans_frais": 1000.0,
        "montant_frais_gestion": 564.71,
        "montant_eco_participation": 2200.0,
    }

    (entree,) = evenements_audit(db, action=audit.ACTION_FRAIS_FIXATION)
    assert entree.details["saisies"]["frais_gestion"] == {"mode": "pourcentage", "valeur": 15.0}
    assert entree.details["hubspot_avant"] == {
        "frais_de_gestion": None,
        "eco_participation": None,
        "amount": None,
    }
    assert entree.details["hubspot_apres"]["frais_de_gestion"] == 564.71


def test_seules_les_proprietes_qui_changent_partent_dans_hubspot(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, db: Session
):
    """Refixer la seule éco-participation n'écrit qu'elle et le montant ; refixer à l'identique
    n'écrit rien, et n'est pas journalisé."""
    ecritures = hubspot()
    gestion = {"mode": "montant", "valeur": 100}
    _fixer(requete_carte, entetes_write, etude, gestion, {"mode": "montant", "valeur": 10})

    _fixer(requete_carte, entetes_write, etude, gestion, {"mode": "montant", "valeur": 20})
    reponse = _fixer(
        requete_carte, entetes_write, etude, gestion, {"mode": "montant", "valeur": 20}
    )

    assert reponse.status_code == 200, reponse.text
    assert ecritures[1:] == [{"eco_participation": "20", "amount": "1120"}]
    entrees = evenements_audit(db, action=audit.ACTION_FRAIS_FIXATION)
    assert len(entrees) == 2
    assert entrees[-1].details["hubspot_avant"] == {"eco_participation": 10.0, "amount": 1110.0}


def test_une_ecriture_acceptee_reste_journalisee_si_la_relecture_echoue(
    requete_carte,
    liaison_carte,
    entetes_write,
    etude,
    transaction_hubspot,
    contacts_hubspot,
    respx_router,
    db: Session,
):
    """NFR-04 : HubSpot a accepté l'écriture — sa trace ne disparaît pas avec la relecture qui
    échoue ensuite."""
    transaction_hubspot(proprietes={"amount": "", "total_signe_sans_frais": "1000"})
    contacts_hubspot()

    def _ecrire(requete: httpx.Request) -> httpx.Response:
        transaction_hubspot(statut_http=400)
        return httpx.Response(200, json={"id": "DEAL-0421", "properties": {}})

    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(side_effect=_ecrire)

    reponse = _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "montant", "valeur": 100},
        {"mode": "montant", "valeur": 10},
    )

    assert reponse.status_code >= 500, reponse.text
    db.expire_all()
    (entree,) = evenements_audit(db, action=audit.ACTION_FRAIS_FIXATION)
    assert entree.details["hubspot_apres"]["amount"] == 1110.0


def test_une_modification_dans_hubspot_est_reprise_telle_quelle(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, transaction_hubspot
):
    """HubSpot est le seul stockage : des frais modifiés dans la transaction après leur
    fixation sont ceux que la carte relit — aucune copie d'ETIC Docs ne les masque."""
    hubspot()
    _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "pourcentage", "valeur": 15},
        {"mode": "pourcentage", "valeur": 3},
    )
    transaction_hubspot(
        proprietes={
            "total_signe_sans_frais": "5000",
            "frais_de_gestion": "999",
            "eco_participation": "36.59",
            "amount": "6035.59",
        }
    )

    reponse = requete_carte(
        CHEMIN_LECTURE,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.json()["frais_gestion"]["montant"] == 999.0
    assert reponse.json()["prix_sans_frais"] == 5000.0


def test_les_pourcentages_par_defaut_ne_s_appliquent_jamais_d_eux_memes(
    client, entetes_manage, requete_carte, liaison_carte, entetes_write, etude, hubspot
):
    """Changer les défauts dans les Paramètres ne change aucune étude : ils pré-remplissent la
    saisie, rien de plus."""
    hubspot()
    client.put(
        "/api/v1/parametres/pourcentage.frais_gestion_defaut",
        json={"valeur": 10},
        headers=entetes_manage,
    )

    reponse = requete_carte(
        CHEMIN_LECTURE,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.json()["frais_gestion"] == {"montant": None, "pourcentage_defaut": 10.0}


def test_hubspot_qui_refuse_l_ecriture_ne_laisse_rien_dans_etic_docs(
    requete_carte,
    liaison_carte,
    entetes_write,
    etude,
    transaction_hubspot,
    contacts_hubspot,
    respx_router,
    db: Session,
):
    transaction_hubspot(proprietes={"amount": "", "total_signe_sans_frais": "1000"})
    contacts_hubspot()
    respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(return_value=httpx.Response(403, json={"message": "scope manquant"}))

    reponse = _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "montant", "valeur": 100},
        {"mode": "montant", "valeur": 10},
    )

    assert reponse.status_code == 502, reponse.text
    assert evenements_audit(db, action=audit.ACTION_FRAIS_FIXATION) == []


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


def test_15_37_fixer_les_frais_leve_le_montant_incoherent(
    requete_carte, liaison_carte, entetes_write, etude, hubspot, db: Session
):
    """Un montant faux dans HubSpot ne ferme pas la fixation des frais, et la fixation le
    répare : le montant est recalculé et écrit avec les frais."""
    hubspot(amount="9999", frais_de_gestion="150", eco_participation="50")

    def ouvertes() -> set[str]:
        db.expire_all()
        return {i.nature for i in db.query(Incoherence).filter(Incoherence.levee_at.is_(None))}

    lecture = requete_carte(
        CHEMIN_LECTURE,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )
    assert lecture.status_code == 200, lecture.text
    assert ouvertes() == {"montant_incoherent"}

    juste = _fixer(
        requete_carte,
        entetes_write,
        etude,
        {"mode": "montant", "valeur": 150},
        {"mode": "montant", "valeur": 50},
    )

    assert juste.status_code == 200, juste.text
    assert juste.json()["montant_transaction"] == 1200.0
    assert ouvertes() == set()
