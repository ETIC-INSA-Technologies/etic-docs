"""Édition libre du JSON d'étude et contrôle d'incohérence — MET-17, ADM-05 (§5.4.3, §8.5).

Les critères d'acceptation de MET-17, un par test :

- un administrateur corrige un livrable, confirme, et la correction est persistée et journalisée ;
- sans confirmation, rien n'est enregistré ;
- une édition invalide est rejetée avec un message explicite — **avant** la confirmation ;
- un utilisateur `read` ou `write` reçoit 403 sur la route d'édition ;
- un montant modifié à une valeur différente de la transaction est annoncé comme incohérence
  avant confirmation, puis figure dans la liste des incohérences de l'admin et sur la carte ;
- une resynchronisation ultérieure réécrit les blocs HubSpot corrigés, **et eux seuls**, et lève
  l'incohérence.

La transaction de référence porte un montant et des dates : c'est elle qui rend une correction
divergente. Un JSON vide lui est donc déjà divergent — les tests qui ne portent pas sur la
divergence partent d'une transaction vide (`_transaction_vide`).
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session
from starlette.testclient import TestClient

from app.auth.deps import Principal
from app.models import EtudeJson
from app.services import etudes_json
from tests.aides import erreur, evenements_audit
from tests.conftest import CHEMIN_CARTE_CONTEXTE

#: Propriétés de la transaction de référence — montant, total signé sans frais, frais et dates
#: renseignés. `amount = montant_total_sans_frais + frais_de_gestion + eco_participation`, comme
#: sur le portail : c'est le **total signé sans frais** qui porte le prix des phases (§5.6).
TRANSACTION = {
    "amount": "13790",
    "montant_total_sans_frais": "12300",
    "frais_de_gestion": "1360",
    "eco_participation": "130",
    "date_signature": "2026-01-07",
    "date_de_fin": "2026-04-29",
}

CONTACTS = (("C-1", ("Client.e",), {}), ("C-2", ("Intervenant.e",), {}))


def _version_lue(client: TestClient, entetes: dict[str, str], etude_id: int) -> str | None:
    """`updated_at` servi par `GET /etudes/{id}/json`, `None` sans JSON : le verrou optimiste de
    l'édition, renvoyé tel quel comme le fait l'admin."""
    lu = client.get(f"/api/v1/etudes/{etude_id}/json", headers=entetes)
    return lu.json()["updated_at"] if lu.status_code == 200 else None


def _simuler(client: TestClient, entetes: dict[str, str], etude_id: int, payload: dict[str, Any]):
    return client.post(
        f"/api/v1/etudes/{etude_id}/json/simulation",
        json={"payload": payload, "updated_at_lu": _version_lue(client, entetes, etude_id)},
        headers=entetes,
    )


def _editer(
    client: TestClient,
    entetes: dict[str, str],
    etude_id: int,
    payload: dict[str, Any],
    *,
    confirmation: bool = True,
):
    return client.put(
        f"/api/v1/etudes/{etude_id}/json",
        json={
            "payload": payload,
            "confirmation": confirmation,
            "updated_at_lu": _version_lue(client, entetes, etude_id),
        },
        headers=entetes,
    )


@pytest.fixture
def etude_synchronisee(client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot):
    """Étude dont le JSON vient d'être resynchronisé depuis `TRANSACTION` et `CONTACTS`."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes=TRANSACTION)
    contacts_hubspot(CONTACTS)
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text
    return etude


@pytest.fixture
def _transaction_vide(transaction_hubspot, contacts_hubspot) -> None:
    """Transaction sans montant ni date, sans contact : cohérente avec un JSON vide."""
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot()


def _ouvertes(client, entetes_manage, etude_id: int) -> list[dict[str, Any]]:
    reponse = client.get(f"/api/v1/incoherences?etude={etude_id}", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["items"]


# --- Édition confirmée, persistée et journalisée ------------------------------------------


@pytest.mark.usefixtures("_transaction_vide")
def test_met17_une_correction_confirmee_est_persistee_et_journalisee(
    client, entetes_manage, make_etude, db: Session
) -> None:
    """CA : « un administrateur corrige un livrable, confirme, et la correction est persistée
    et journalisée »."""
    etude = make_etude()

    reponse = _editer(
        client, entetes_manage, etude.id, {"livrables": [{"nom": "Maquettes corrigées"}]}
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["payload"]["livrables"][0]["nom"] == "Maquettes corrigées"
    relecture = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert relecture["payload"]["livrables"][0]["nom"] == "Maquettes corrigées"
    (entree,) = evenements_audit(db, action="json.edition")
    assert entree.acteur_id == "membre-gestionnaire"
    assert entree.details["nb_livrables"] == 1


@pytest.mark.usefixtures("_transaction_vide")
def test_met17_sans_confirmation_rien_n_est_enregistre(
    client, entetes_manage, make_etude, db: Session
) -> None:
    """CA : « sans confirmation, rien n'est enregistré »."""
    etude = make_etude()

    reponse = _editer(
        client,
        entetes_manage,
        etude.id,
        {"synthese": {"description": "Refonte"}},
        confirmation=False,
    )

    assert reponse.status_code == 422
    corps = erreur(reponse)
    assert corps["details"]["errors"][0]["loc"] == ["body", "confirmation"]
    assert corps["details"]["errors"][0]["type"] == "confirmation_requise"
    assert client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).status_code == 404
    assert list(evenements_audit(db)) == []


def test_met17_un_refus_de_confirmation_n_appelle_pas_hubspot(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
) -> None:
    """Le refus précède toute lecture : une confirmation manquante ne coûte pas un appel au CRM."""
    etude = make_etude()
    route = transaction_hubspot(proprietes=TRANSACTION)
    contacts_hubspot(CONTACTS)

    reponse = _editer(client, entetes_manage, etude.id, {}, confirmation=False)

    assert reponse.status_code == 422
    assert not route.called


@pytest.mark.usefixtures("_transaction_vide")
def test_met17_une_edition_invalide_est_rejetee_avant_et_apres_confirmation(
    client, entetes_manage, make_etude
) -> None:
    """CA : « une édition invalide est rejetée avec un message explicite ».

    Le même rejet, au même code, que la simulation soit appelée ou non : une saisie invalide est
    refusée **avant** la confirmation, jamais après. La règle violée importe peu ici : chaque
    règle du schéma a son cas dans `test_etude_json.py::test_met07_json_invalide…` ; celle-ci,
    un intervenant de phase sans JEH, n'y figure pas.
    """
    etude = make_etude()
    payload = {
        "phases": [
            {"numero": 1, "titre": "P", "nb_jeh": 1, "intervenants": [{"hubspot_contact_id": "C"}]}
        ]
    }

    simulation = _simuler(client, entetes_manage, etude.id, payload)
    ecriture = _editer(client, entetes_manage, etude.id, payload)

    assert simulation.status_code == 422, simulation.text
    assert ecriture.status_code == 422, ecriture.text
    assert erreur(simulation)["code"] == "json_schema_invalid"
    assert erreur(simulation)["details"]["erreurs"]
    assert erreur(ecriture)["code"] == "json_schema_invalid"


@pytest.mark.parametrize("nom_entetes", ["entetes_read", "entetes_write"])
def test_met17_read_et_write_recoivent_403_sur_l_edition(
    client, make_etude, request: pytest.FixtureRequest, nom_entetes: str
) -> None:
    """CA : « un utilisateur `read` ou `write` reçoit 403 sur la route d'édition »."""
    etude = make_etude()
    en_tetes = request.getfixturevalue(nom_entetes)

    edition = _editer(client, en_tetes, etude.id, {})
    simulation = _simuler(client, en_tetes, etude.id, {})

    assert edition.status_code == 403
    assert simulation.status_code == 403
    assert erreur(edition)["code"] == "forbidden"


# --- Contrôle d'incohérence : annonce, consignation, levée ---------------------------------


def test_met17_un_montant_modifie_est_annonce_puis_liste_puis_leve(
    client, entetes_manage, etude_synchronisee, db: Session
) -> None:
    """CA : « un montant modifié à une valeur différente de la transaction est annoncé comme
    incohérence avant confirmation, puis, une fois la modification confirmée, figure dans la
    liste des incohérences de l'admin » — et une resynchronisation la lève."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    corrige = {**lu, "transaction": {**lu["transaction"], "montant": 9000.0}}

    annonce = _simuler(client, entetes_manage, etude.id, corrige)
    assert annonce.status_code == 200, annonce.text
    prevues = annonce.json()["incoherences_prevues"]
    # Le montant ne vaut plus non plus le total signé plus les frais (§15.37).
    assert [p["nature"] for p in prevues] == ["json_divergent", "montant_incoherent"]
    assert prevues[0]["details"]["champs"] == ["transaction.montant"]
    assert prevues[1]["comparaison"] == [
        {
            "libelle": "Montant de la transaction",
            "etic_docs": "13 790,00 €",
            "hubspot": "9 000,00 €",
        }
    ]
    # L'écart se montre valeur contre valeur, pas seulement par le nom du champ.
    assert prevues[0]["comparaison"] == [
        {
            "libelle": "Montant de la transaction",
            "etic_docs": "9\u202f000,00\u00a0€",
            "hubspot": "13\u202f790,00\u00a0€",
        }
    ]
    assert prevues[0]["message"]
    assert annonce.json()["sources_indisponibles"] == []
    # Rien n'est écrit par une simulation : ni incohérence, ni JSON, ni journal.
    assert _ouvertes(client, entetes_manage, etude.id) == []

    assert _editer(client, entetes_manage, etude.id, corrige).status_code == 200
    ouvertes = {inc["nature"]: inc for inc in _ouvertes(client, entetes_manage, etude.id)}
    assert ouvertes.keys() == {"json_divergent", "montant_incoherent"}
    assert ouvertes["json_divergent"]["etude_numero"] == "0421"
    # Ce qui a été annoncé avant confirmation est mot pour mot ce qui est listé.
    for prevue in prevues:
        assert ouvertes[prevue["nature"]]["comparaison"] == prevue["comparaison"]
        assert ouvertes[prevue["nature"]]["message"] == prevue["message"]

    reprise = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reprise.status_code == 200, reprise.text
    assert reprise.json()["payload"]["transaction"]["montant"] == 13790.0
    assert _ouvertes(client, entetes_manage, etude.id) == []
    assert {e.action for e in evenements_audit(db)} >= {
        "incoherence.detection",
        "incoherence.levee",
    }


def test_met17_la_simulation_n_annonce_pas_une_divergence_qui_existait_deja(
    client, entetes_manage, etude_synchronisee, transaction_hubspot
) -> None:
    """MET-17 n'annonce que ce que la modification « créerait » : un montant changé dans
    HubSpot depuis la dernière synchronisation n'est pas le fait de l'administrateur, qui
    corrige un livrable. Seule la date qu'il modifie lui-même est annoncée."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    transaction_hubspot(proprietes={**TRANSACTION, "amount": "14000"})
    livrable = {**lu, "livrables": [{"nom": "Maquettes corrigées"}]}

    annonce = _simuler(client, entetes_manage, etude.id, livrable)

    assert annonce.status_code == 200, annonce.text
    assert annonce.json()["incoherences_prevues"] == []

    date = {**livrable, "dates": {**lu["dates"], "signature": "2026-02-02"}}
    (prevue,) = _simuler(client, entetes_manage, etude.id, date).json()["incoherences_prevues"]
    assert prevue["details"]["champs"] == ["dates.signature"]
    assert list(prevue["details"]["valeurs"]) == ["dates.signature"]
    assert [ligne["libelle"] for ligne in prevue["comparaison"]] == ["Date de signature"]


def test_l_audit_de_l_edition_ne_cite_que_les_incoherences_qu_elle_cree(
    client, entetes_manage, etude_synchronisee, transaction_hubspot, db: Session
) -> None:
    """L'entrée `json.edition` cite ce que la simulation a annoncé, pas un écart préexistant :
    un montant changé dans HubSpot depuis la synchronisation n'est pas le fait de l'édition."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    transaction_hubspot(proprietes={**TRANSACTION, "amount": "14000"})

    livrable = {**lu, "livrables": [{"nom": "Maquettes corrigées"}]}
    assert _editer(client, entetes_manage, etude.id, livrable).status_code == 200
    # L'écart préexistant est bien consigné en incohérence, mais l'édition ne l'a pas créé.
    assert [o["nature"] for o in _ouvertes(client, entetes_manage, etude.id)] == ["json_divergent"]
    (entree,) = evenements_audit(db, action="json.edition")
    assert entree.details["incoherences"] == []

    date = {**livrable, "dates": {**lu["dates"], "signature": "2026-02-02"}}
    assert _editer(client, entetes_manage, etude.id, date).status_code == 200
    natures = [e.details["incoherences"] for e in evenements_audit(db, action="json.edition")]
    assert ["json_divergent"] in natures


def test_met17_une_incoherence_creee_est_signalee_sur_la_carte(
    client,
    entetes_manage,
    entetes_read,
    etude_synchronisee,
    requete_carte,
    liaison_carte,
) -> None:
    """CA : l'incohérence créée « figure dans la liste des incohérences de l'admin **et sur la
    carte** » — la carte la sert avec son libellé et son message."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    corrige = {**lu, "dates": {**lu["dates"], "signature": "2026-02-02"}}
    assert _editer(client, entetes_manage, etude.id, corrige).status_code == 200

    reponse = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_read
    )

    assert reponse.status_code == 200, reponse.text
    incoherences_carte = reponse.json()["incoherences"]
    assert [inc["nature_libelle"] for inc in incoherences_carte] == [
        "JSON d'étude corrigé, divergent de HubSpot"
    ]
    (ligne,) = incoherences_carte[0]["comparaison"]
    assert ligne["libelle"] == "Date de signature"
    assert ligne["etic_docs"] == "02/02/2026"
    assert ligne["hubspot"] != ligne["etic_docs"]


def test_met17_corriger_la_correction_leve_l_incoherence_sans_resynchronisation(
    client, entetes_manage, etude_synchronisee
) -> None:
    """L'incohérence est **portée par la donnée**, pas par un drapeau posé une fois : remettre
    la valeur de HubSpot la lève à l'écriture suivante, sans resynchroniser."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    assert (
        _editer(
            client,
            entetes_manage,
            etude.id,
            {**lu, "transaction": {**lu["transaction"], "montant": 1}},
        ).status_code
        == 200
    )
    # Divergent de HubSpot, et différent du total signé plus les frais (§15.37).
    assert len(_ouvertes(client, entetes_manage, etude.id)) == 2

    assert _editer(client, entetes_manage, etude.id, lu).status_code == 200

    assert _ouvertes(client, entetes_manage, etude.id) == []


def test_met17_une_personne_ajoutee_a_la_main_diverge_de_la_transaction(
    client, entetes_manage, etude_synchronisee
) -> None:
    """Le bloc Personnes est comparé sur les identifiants de contact : un intervenant que la
    transaction n'associe pas est une divergence."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    corrige = {
        **lu,
        "personnes": {
            **lu["personnes"],
            "intervenants": [*lu["personnes"]["intervenants"], {"hubspot_contact_id": "C-99"}],
        },
    }

    annonce = _simuler(client, entetes_manage, etude.id, corrige)

    assert [p["details"]["champs"] for p in annonce.json()["incoherences_prevues"]] == [
        ["personnes.intervenants"]
    ]


def test_met09_un_taux_de_retribution_n_est_pas_une_divergence(
    client, entetes_manage, etude_synchronisee
) -> None:
    """Le taux de rétribution vient de la fenêtre « Rétribution » (GEN-08), pas de HubSpot : le
    compter comme une divergence ouvrirait une incohérence à chaque rétribution confirmée. La
    resynchronisation le **conserve** (critère d'acceptation de MET-09)."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    corrige = {
        **lu,
        "personnes": {
            **lu["personnes"],
            "intervenants": [{"hubspot_contact_id": "C-2", "taux_retribution": 0.55}],
        },
    }

    annonce = _simuler(client, entetes_manage, etude.id, corrige)
    assert annonce.json()["incoherences_prevues"] == []
    assert _editer(client, entetes_manage, etude.id, corrige).status_code == 200

    reprise = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)

    assert reprise.json()["payload"]["personnes"]["intervenants"] == [
        {"hubspot_contact_id": "C-2", "taux_retribution": 0.55}
    ]
    assert _ouvertes(client, entetes_manage, etude.id) == []


# --- Contrôles de cohérence du phasage (§5.6) ----------------------------------------------


def test_met17_un_intervenant_de_phase_non_associe_est_une_incoherence_de_phasage(
    client, entetes_manage, etude_synchronisee
) -> None:
    """§5.6 : « un intervenant non associé à la transaction » — contrôlé sur les blocs déjà
    appliqués, en attendant l'analyse de phasage elle-même."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    corrige = {
        **lu,
        "phases": [
            {
                "numero": 1,
                "titre": "Cadrage",
                "nb_jeh": 30,
                "prix_jeh": 410.0,
                "intervenants": [{"hubspot_contact_id": "INCONNU", "nb_jeh": 30}],
            }
        ],
    }

    annonce = _simuler(client, entetes_manage, etude.id, corrige)

    prevues = annonce.json()["incoherences_prevues"]
    assert "phasage_incoherent" in [p["nature"] for p in prevues]
    phasage = next(p for p in prevues if p["nature"] == "phasage_incoherent")
    assert "intervenant_non_associe" in phasage["details"]["controles"]


def test_met17_un_prix_total_different_du_total_signe_est_une_incoherence_de_phasage(
    client, entetes_manage, etude_synchronisee
) -> None:
    """§5.6 : « le prix total doit égaler le **total signé sans frais** de la transaction quand
    il est renseigné » (décision du 2026-09-23). La comparaison ne porte pas sur le montant,
    qui ajoute au prix des phases les frais de gestion et l'éco-participation."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    corrige = {
        **lu,
        "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 400.0}],
    }

    annonce = _simuler(client, entetes_manage, etude.id, corrige)

    phasage = next(
        p for p in annonce.json()["incoherences_prevues"] if p["nature"] == "phasage_incoherent"
    )
    assert phasage["details"]["controles"] == ["prix_total"]


def test_un_prix_total_egal_au_montant_mais_pas_au_total_signe_est_incoherent(
    client, entetes_manage, etude_synchronisee
) -> None:
    """Le contrôle vise `montant_total_sans_frais`, pas `amount` : des phases qui totaliseraient
    le montant **frais compris** ne valent pas le prix signé des phases."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()["payload"]
    corrige = {
        **lu,
        "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 10, "prix_jeh": 1379.0}],
    }

    annonce = _simuler(client, entetes_manage, etude.id, corrige)

    phasage = next(
        p for p in annonce.json()["incoherences_prevues"] if p["nature"] == "phasage_incoherent"
    )
    assert "prix_total" in phasage["details"]["controles"]


# La tolérance du contrôle de prix couvre l'**arrondi du prix unitaire du JEH** : elle vaut un
# euro par JEH (§5.6). Relevé du portail : transaction 1779, 4 JEH à 338 € = 1352 € calculés
# contre 1350 € signés.


@pytest.mark.parametrize(
    ("total_signe", "prix_jeh", "attendu"),
    [("1000", 333.33, False), ("1350", 337.5, False), ("1350", 338.0, True)],
    ids=["arrondi_au_centime_tolere", "prix_exact", "prix_arrondi_a_l_euro_signale"],
)
def test_la_tolerance_du_prix_total_est_l_arrondi_au_centime_du_prix_du_jeh(
    client,
    entetes_manage,
    make_etude,
    transaction_hubspot,
    contacts_hubspot,
    total_signe,
    prix_jeh,
    attendu,
) -> None:
    """§15.39 : 3 JEH à 333,33 € pour 1000 € signés passent — un prix au centime ne peut pas
    mieux faire —, mais 4 JEH à 338 € pour 1350 € non : le document imprimerait un budget de
    1352 € sous un total HT de 1350 €."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": "", "montant_total_sans_frais": total_signe})
    contacts_hubspot()
    nb_jeh = 3 if total_signe == "1000" else 4

    annonce = _simuler(
        client,
        entetes_manage,
        etude.id,
        {"phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": nb_jeh, "prix_jeh": prix_jeh}]},
    )

    controles = [
        controle
        for p in annonce.json()["incoherences_prevues"]
        if p["nature"] == "phasage_incoherent"
        for controle in p["details"]["controles"]
    ]
    assert ("prix_total" in controles) is attendu


@pytest.mark.parametrize(
    ("total_signe", "attendu"),
    [("0", False), ("0.01", True)],
    ids=["egal", "un_centime_signale"],
)
def test_sans_jeh_le_prix_total_se_compare_au_centime(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, total_signe, attendu
) -> None:
    """Sans JEH, aucun prix unitaire n'est arrondi : l'égalité se juge au centime."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": "", "montant_total_sans_frais": total_signe})
    contacts_hubspot()

    annonce = _simuler(
        client,
        entetes_manage,
        etude.id,
        {"phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 0, "prix_jeh": 0.0}]},
    )

    controles = [
        controle
        for p in annonce.json()["incoherences_prevues"]
        if p["nature"] == "phasage_incoherent"
        for controle in p["details"]["controles"]
    ]
    assert ("prix_total" in controles) is attendu


def test_une_etude_sans_phase_n_est_jamais_incoherente_avec_son_phasage(
    client, entetes_manage, etude_synchronisee
) -> None:
    """Sans phase, aucun contrôle : une étude qui n'a pas encore reçu d'analyse ne doit pas se
    signaler incohérente à chaque resynchronisation."""
    etude = etude_synchronisee

    ouvertes = _ouvertes(client, entetes_manage, etude.id)

    assert ouvertes == []


def test_un_total_de_jeh_different_de_la_transaction_est_une_incoherence_de_phasage(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
) -> None:
    """§5.6 : « la somme des JEH des phases doit égaler le nombre de JEH de la transaction »."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": "", "nombre_de_jeh": "10"})
    contacts_hubspot()

    annonce = _simuler(
        client,
        entetes_manage,
        etude.id,
        {"phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 400.0}]},
    )

    phasage = next(
        p for p in annonce.json()["incoherences_prevues"] if p["nature"] == "phasage_incoherent"
    )
    assert phasage["details"]["controles"] == ["total_jeh"]


#: Bloc Personnes conforme à `CONTACTS` : seul le phasage peut alors être incohérent.
PERSONNES = {
    "personnes": {
        "intervenants": [{"hubspot_contact_id": "C-2"}],
        "clients": [{"hubspot_contact_id": "C-1"}],
    }
}


def _phase(nb_jeh: int, *repartition: tuple[str, int]) -> dict[str, Any]:
    return {
        "numero": 1,
        "titre": "Cadrage",
        "nb_jeh": nb_jeh,
        "prix_jeh": 450.0,
        "intervenants": [
            {"hubspot_contact_id": contact, "nb_jeh": jeh} for contact, jeh in repartition
        ],
    }


def test_une_phase_mal_repartie_entre_ses_intervenants_est_annoncee_puis_listee(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
) -> None:
    """§5.6 (2026-10-04) : dans chaque phase, la somme des JEH des intervenants égale les JEH de
    la phase, et un intervenant n'y figure qu'une fois — sinon la CE et les RM se contredisent.
    L'écart est interne au JSON : rien côté HubSpot, et rien à corriger dans HubSpot."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot(CONTACTS)
    payload = {**PERSONNES, "phases": [_phase(10, ("C-2", 4), ("C-2", 4))]}

    annonce = _simuler(client, entetes_manage, etude.id, payload)

    (phasage,) = [
        p for p in annonce.json()["incoherences_prevues"] if p["nature"] == "phasage_incoherent"
    ]
    assert phasage["details"]["controles"] == ["repartition_jeh_phase"]
    # Interne au JSON, la répartition n'a rien en regard dans HubSpot : elle se dit en phrase.
    assert phasage["comparaison"] == []
    assert phasage["message"] == (
        "Phase 1 : 8 JEH répartis sur 10 et intervenant cité plusieurs fois. "
        "Reprenez la répartition des JEH : « Corriger la répartition des JEH » sur la carte ou "
        "dans l'admin, « Corriger » dans la fenêtre de génération."
    )

    assert _editer(client, entetes_manage, etude.id, payload).status_code == 200
    (ouverte,) = [
        o
        for o in _ouvertes(client, entetes_manage, etude.id)
        if o["nature"] == "phasage_incoherent"
    ]
    assert ouverte["message"] == phasage["message"]


@pytest.mark.parametrize(
    "phase",
    [_phase(10, ("C-2", 10)), _phase(10)],
    ids=["repartition_exacte", "phase_sans_intervenant"],
)
def test_une_repartition_exacte_ou_pas_encore_connue_n_est_pas_incoherente(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, phase
) -> None:
    """Une phase sans intervenant n'est pas contrôlée : la liste reste vide tant qu'aucune
    analyse n'a été appliquée, et une phase posée à la main ne dit pas encore qui fait quoi."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes={"amount": ""})
    contacts_hubspot(CONTACTS)

    annonce = _simuler(client, entetes_manage, etude.id, {**PERSONNES, "phases": [phase]})

    assert annonce.status_code == 200, annonce.text
    natures = [p["nature"] for p in annonce.json()["incoherences_prevues"]]
    assert "phasage_incoherent" not in natures


# --- HubSpot indisponible : l'édition reste possible ---------------------------------------


def test_met17_hubspot_indisponible_ne_bloque_pas_une_correction(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, db: Session
) -> None:
    """Corriger le JSON est précisément ce qu'on veut pouvoir faire quand le CRM est en panne.

    Le contrôle est alors **sauté** : rien n'est ouvert, rien n'est levé — « je ne sais pas » ne
    vaut ni « c'est cohérent » ni « c'est incohérent ».
    """
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(statut_http=500)
    contacts_hubspot(statut_http=500)

    simulation = _simuler(client, entetes_manage, etude.id, {"transaction": {"montant": 1.0}})
    ecriture = _editer(client, entetes_manage, etude.id, {"transaction": {"montant": 1.0}})

    assert simulation.status_code == 200, simulation.text
    assert simulation.json()["sources_indisponibles"] == ["hubspot"]
    assert simulation.json()["incoherences_prevues"] == []
    assert ecriture.status_code == 200, ecriture.text
    assert ecriture.json()["payload"]["transaction"]["montant"] == 1.0
    assert _ouvertes(client, entetes_manage, etude.id) == []
    (entree,) = evenements_audit(db, action="json.edition")
    assert entree.details["coherence_verifiee"] is False


def test_gen16_hubspot_indisponible_n_empeche_pas_les_controles_de_rattachement_de_l_edition(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot, db: Session
) -> None:
    """Comme la correction de la fenêtre de génération : les contrôles avec HubSpot sont sautés,
    mais un livrable sans phase — contrôle interne — est annoncé, ouvert et journalisé."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(statut_http=500)
    contacts_hubspot(statut_http=500)
    payload = {
        "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 400.0}],
        "livrables": [{"nom": "Maquettes"}],
    }

    simulation = _simuler(client, entetes_manage, etude.id, payload)
    ecriture = _editer(client, entetes_manage, etude.id, payload)

    assert simulation.status_code == 200, simulation.text
    assert simulation.json()["sources_indisponibles"] == ["hubspot"]
    (prevue,) = simulation.json()["incoherences_prevues"]
    assert prevue["nature"] == "phasage_incoherent"
    assert ecriture.status_code == 200, ecriture.text
    (ouverte,) = _ouvertes(client, entetes_manage, etude.id)
    assert ouverte["nature"] == "phasage_incoherent"
    (entree,) = evenements_audit(db, action="json.edition")
    assert entree.details["coherence_verifiee"] is False
    assert entree.details["incoherences"] == ["phasage_incoherent"]


def test_15_37_hubspot_indisponible_n_empeche_pas_le_controle_du_montant(
    client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot
) -> None:
    """Le montant se juge sur le seul JSON : sans HubSpot, il s'annonce, s'ouvre, et une
    correction qui le rétablit le lève."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(statut_http=500)
    contacts_hubspot(statut_http=500)
    montants = {
        "montant_total_sans_frais": 12300.0,
        "montant_frais_gestion": 1360.0,
        "montant_eco_participation": 130.0,
    }
    faux = {"transaction": {**montants, "montant": 9000.0}}

    simulation = _simuler(client, entetes_manage, etude.id, faux)

    assert [p["nature"] for p in simulation.json()["incoherences_prevues"]] == [
        "montant_incoherent"
    ]
    assert _editer(client, entetes_manage, etude.id, faux).status_code == 200
    assert [i["nature"] for i in _ouvertes(client, entetes_manage, etude.id)] == [
        "montant_incoherent"
    ]

    juste = {"transaction": {**montants, "montant": 13790.0}}
    assert _editer(client, entetes_manage, etude.id, juste).status_code == 200
    assert _ouvertes(client, entetes_manage, etude.id) == []


@pytest.mark.usefixtures("_transaction_vide")
def test_met06_la_simulation_rend_les_champs_calcules_qu_elle_produirait(
    client, entetes_manage, make_etude, db: Session
) -> None:
    """MET-06 : l'admin lit dans la simulation les champs calculés qu'il obtiendra — sans que
    la simulation écrive quoi que ce soit."""
    etude = make_etude()

    reponse = _simuler(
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
                    "prix_phase": 1.0,
                    "intervenants": [{"hubspot_contact_id": "C-2", "nb_jeh": 4}],
                }
            ]
        },
    )

    assert reponse.status_code == 200, reponse.text
    payload = reponse.json()["payload"]
    assert payload["totaux"]["prix_total"] == 1600.0
    assert payload["totaux"]["jeh_par_intervenant"] == [{"hubspot_contact_id": "C-2", "nb_jeh": 4}]
    assert client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).status_code == 404
    assert list(evenements_audit(db)) == []


# --- Verrou optimiste de l'édition (ADM-05, MET-17) ---------------------------------------


def _antidater(db: Session, etude_id: int) -> None:
    """Recule `updated_at` de la ligne : SQLite date `now()` à la seconde, et l'écriture
    concurrente du test doit produire une version **différente** de celle lue."""
    db.execute(
        update(EtudeJson)
        .where(EtudeJson.etude_id == etude_id)
        .values(updated_at=datetime(2020, 1, 1, tzinfo=UTC))
    )
    db.commit()


def _principal_carte() -> Principal:
    return Principal(
        membre_id="M-1",
        email=None,
        permissions=frozenset({"eticdocs.write"}),
        is_superadmin=False,
        origine="carte",
    )


def _ecrire_par_la_resynchronisation(client, entetes_manage, db, etude) -> None:
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text


def _ecrire_par_le_phasage(client, entetes_manage, db, etude) -> None:
    phasage = {"analyse_id": "42", "fichier": "phasage.pdf"}
    projection = etudes_json.projeter_phasage(
        db,
        etude_id=etude.id,
        blocs={
            "synthese": {"description": "Analyse 42"},
            "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 4, "prix_jeh": 400.0}],
            "livrables": [],
            "elements_client": [],
        },
        phasage=phasage,
    )
    etudes_json.appliquer_phasage(
        db, projection=projection, phasage=phasage, principal=_principal_carte()
    )
    db.commit()


def _ecrire_par_la_retribution(client, entetes_manage, db, etude) -> None:
    etudes_json.appliquer_retribution(
        db, etude_id=etude.id, taux={"C-2": 0.55}, principal=_principal_carte()
    )
    db.commit()


@pytest.mark.parametrize(
    "ecrire",
    [_ecrire_par_la_resynchronisation, _ecrire_par_le_phasage, _ecrire_par_la_retribution],
    ids=["resynchronisation", "phasage", "retribution"],
)
def test_adm05_une_ecriture_entre_la_lecture_et_l_enregistrement_est_un_conflit(
    client, entetes_manage, etude_synchronisee, db: Session, ecrire
) -> None:
    """L'enregistrement remplace tout le payload par celui que l'administrateur a chargé : une
    écriture d'une autre voie entre-temps (resynchronisation, phasage appliqué, rétribution
    confirmée) le fait refuser en 409, sans rien écrire, plutôt que d'être effacée en silence."""
    etude = etude_synchronisee
    _antidater(db, etude.id)
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    ecrire(client, entetes_manage, db, etude)
    apres_ecriture = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert apres_ecriture["updated_at"] != lu["updated_at"]

    corrige = {**lu["payload"], "livrables": [{"nom": "Maquettes corrigées"}]}
    corps = {"payload": corrige, "updated_at_lu": lu["updated_at"]}
    simulation = client.post(
        f"/api/v1/etudes/{etude.id}/json/simulation", json=corps, headers=entetes_manage
    )
    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={**corps, "confirmation": True},
        headers=entetes_manage,
    )

    for refus in (simulation, reponse):
        assert refus.status_code == 409, refus.text
        assert erreur(refus)["code"] == "conflict"
        assert erreur(refus)["details"]["raison"] == "json_modifie_entre_temps"
    relu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    assert relu["payload"] == apres_ecriture["payload"]
    assert relu["updated_at"] == apres_ecriture["updated_at"]
    assert list(evenements_audit(db, action="json.edition")) == []


def test_adm05_l_edition_sur_la_version_lue_est_enregistree(
    client, entetes_manage, etude_synchronisee, db: Session
) -> None:
    """Le jeton lu par `GET`, renvoyé tel quel, est accepté ; il ne vaut plus après
    l'enregistrement, qui fait avancer la version."""
    etude = etude_synchronisee
    _antidater(db, etude.id)
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()
    corps = {
        "payload": {**lu["payload"], "livrables": [{"nom": "Maquettes"}]},
        "updated_at_lu": lu["updated_at"],
        "confirmation": True,
    }

    premiere = client.put(f"/api/v1/etudes/{etude.id}/json", json=corps, headers=entetes_manage)
    seconde = client.put(f"/api/v1/etudes/{etude.id}/json", json=corps, headers=entetes_manage)

    assert premiere.status_code == 200, premiere.text
    assert premiere.json()["updated_at"] != lu["updated_at"]
    assert seconde.status_code == 409, seconde.text


def test_adm05_sans_version_lue_une_etude_qui_a_un_json_est_refusee(
    client, entetes_manage, etude_synchronisee, db: Session
) -> None:
    """Le jeton n'est facultatif que pour un premier JSON : l'omettre sur une étude qui en a
    déjà un écraserait sans contrôle ce qui y est."""
    etude = etude_synchronisee
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).json()

    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={"payload": lu["payload"], "confirmation": True},
        headers=entetes_manage,
    )

    assert reponse.status_code == 422, reponse.text
    (detail,) = erreur(reponse)["details"]["errors"]
    assert detail["loc"] == ["body", "updated_at_lu"]
    assert detail["type"] == "version_lue_requise"
    assert list(evenements_audit(db, action="json.edition")) == []


@pytest.mark.usefixtures("_transaction_vide")
def test_adm05_une_version_lue_sur_une_etude_sans_json_est_un_conflit(
    client, entetes_manage, make_etude
) -> None:
    """Un jeton pour une étude sans JSON : ce que l'administrateur a lu n'existe plus."""
    etude = make_etude()

    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={"payload": {}, "confirmation": True, "updated_at_lu": "2026-01-01T00:00:00Z"},
        headers=entetes_manage,
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "json_modifie_entre_temps"
    assert client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes_manage).status_code == 404
