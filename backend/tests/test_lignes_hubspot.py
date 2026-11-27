"""Lignes de la transaction HubSpot, stockage des phases vendues (§15.41).

Le module `services/lignes_hubspot.py` est pur : reflet, adoption, cible et plan d'écriture,
contrôles. Les parcours, eux, passent par l'API sur le HubSpot simulé (`lignes_hubspot` de
`conftest.py`) : la resynchronisation adopte ce qu'on modifie à la main, l'alignement écrit les
lignes, et une ligne héritée de l'ancien outil est remplacée.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy.orm import Session

from app.core.constants import (
    CONTROLE_FRAIS_LIGNES,
    CONTROLE_LIGNES_PHASES,
    CONTROLE_MONTANT_LIGNES,
)
from app.integrations.base import SERVICE_HUBSPOT, IntegrationError
from app.integrations.hubspot import PROPRIETES_LIGNE, HubSpotClient
from app.models import Incoherence
from app.schemas.etude_json import valider_payload
from app.services import audit, coherence_json, lignes_hubspot, redaction_incoherences
from tests import HOTE_HUBSPOT
from tests.aides import evenements_audit
from tests.conftest import CHEMIN_CARTE_CORRIGER, CHEMIN_LIGNES, MOTIF_TRANSACTION_HUBSPOT
from tests.phasage_exemples import MONTANTS_CONCORDANTS

DEAL = "DEAL-0421"
APPLIQUE_LE = "2026-10-01T10:00:00Z"


def _ligne(identifiant: str, **valeurs: Any) -> dict[str, Any]:
    """Une ligne sous la forme du reflet, champs absents à `None`."""
    return {
        "id": identifiant,
        **dict.fromkeys(lignes_hubspot.PROPRIETES_REFLET, None),
        **valeurs,
    }


def _phase(numero: int, nb_jeh: int, **valeurs: Any) -> dict[str, Any]:
    return {
        "numero": numero,
        "titre": f"Phase {numero}",
        "nb_jeh": nb_jeh,
        "prix_jeh": 400.0,
        "intervenants": [],
        **valeurs,
    }


def _payload(**blocs: Any) -> dict[str, Any]:
    return {
        "schema_version": 7,
        "etude": {"numero": "0421", "hubspot_deal_id": DEAL, "type_contrat": "CE", "titre": "Site"},
        **blocs,
    }


# --- Reflet et nature ---------------------------------------------------------------------


def test_le_reflet_lit_les_nombres_de_hubspot_et_range_les_lignes_par_rang() -> None:
    lignes = lignes_hubspot.reflet(
        [
            {
                "id": "2",
                "properties": {
                    "name": "Recette",
                    "numero_de_phase": "2.0",
                    "quantity": "3",
                    "price": "450",
                    "hs_position_on_quote": "2",
                },
            },
            {
                "id": "1",
                "properties": {
                    "name": " Cadrage ",
                    "numero_de_phase": "1",
                    "quantity": "2.0",
                    "price": "450.00",
                    "amount": "900.00",
                    "semaine_de_debut": "1",
                    "semaines": "",
                    "hs_position_on_quote": "1",
                },
            },
        ]
    )

    assert [ligne["id"] for ligne in lignes] == ["1", "2"]
    assert lignes[0]["nom"] == "Cadrage"
    assert (lignes[0]["quantite"], lignes[0]["prix"], lignes[0]["montant"]) == (2.0, 450.0, 900.0)
    assert (lignes[0]["numero_phase"], lignes[0]["semaine_debut"]) == (1, 1)
    assert lignes[0]["semaines"] is None
    assert lignes[1]["numero_phase"] == 2


@pytest.mark.parametrize(
    ("nom", "numero", "nature"),
    [
        ("Audit SEO", 1, "phase"),
        ("Frais de gestion", 0, "frais_gestion"),
        ("frais gestion", None, "frais_gestion"),
        ("Éco-participation", 0, "eco_participation"),
        ("eco part", 0, "eco_participation"),
        ("Frais matériel", 0, "autre"),
        ("Frais de gestion", 3, "phase"),
    ],
)
def test_la_nature_d_une_ligne(nom: str, numero: int | None, nature: str) -> None:
    assert lignes_hubspot.nature(_ligne("L", nom=nom, numero_phase=numero)) == nature


# --- Adoption -------------------------------------------------------------------------------


def test_une_phase_suit_sa_ligne_modifiee_a_la_main() -> None:
    """Titre, JEH, prix, remise et semaines : la ligne fait foi. Les intervenants, eux, restent
    ceux du JSON."""
    intervenants = [{"hubspot_contact_id": "C-1", "nb_jeh": 4}]
    payload = _payload(
        phases=[_phase(1, 4, hubspot_line_item_id="L1", intervenants=intervenants)],
        lignes=[
            _ligne(
                "L1",
                nom="Cadrage revu",
                numero_phase=1,
                quantite=6.0,
                prix=450.0,
                remise=0.0,
                semaine_debut=2,
                semaines=3,
            ),
        ],
    )

    (phase,) = lignes_hubspot.phases_suivant_lignes(payload)

    assert phase["titre"] == "Cadrage revu"
    assert (phase["nb_jeh"], phase["prix_jeh"], phase["offerte"]) == (6, 450.0, False)
    assert (phase["semaine_debut"], phase["semaine_fin"]) == (2, 4)
    assert phase["intervenants"] == intervenants
    assert phase["hubspot_line_item_id"] == "L1"


@pytest.mark.parametrize(
    ("quantite", "prix", "remise"),
    [(3.0, 450.0, 100.0), (0.0, 450.0, 0.0), (3.0, 0.0, 0.0)],
    ids=["remise de 100 %", "0 JEH", "prix nul"],
)
def test_une_ligne_gratuite_fait_une_phase_offerte_a_0_jeh(quantite, prix, remise) -> None:
    """La remise fait foi : une ligne remisée à 100 % est une phase offerte, à 0 JEH ; une ligne
    à 0 JEH ou à un prix nul l'est aussi (GEN-16)."""
    ligne = _ligne("L1", nom="Cadrage", numero_phase=1, quantite=quantite, prix=prix, remise=remise)

    valeurs = lignes_hubspot.valeurs_de_la_ligne(ligne)

    assert valeurs is not None
    assert (valeurs["nb_jeh"], valeurs["offerte"]) == (0, True)


def test_une_ligne_supprimee_dans_hubspot_retire_sa_phase() -> None:
    payload = _payload(
        phases=[_phase(1, 4, hubspot_line_item_id="L1"), _phase(2, 2, hubspot_line_item_id="L2")],
        lignes=[_ligne("L1", nom="Phase 1", numero_phase=1, quantite=4.0, prix=400.0)],
    )

    assert [p["numero"] for p in lignes_hubspot.phases_suivant_lignes(payload)] == [1]


def test_une_ligne_ajoutee_apres_le_phasage_devient_une_phase_sans_intervenant() -> None:
    payload = _payload(
        phasage={"applique_le": APPLIQUE_LE},
        phases=[_phase(1, 4, hubspot_line_item_id="L1")],
        lignes=[
            _ligne("L1", nom="Phase 1", numero_phase=1, quantite=4.0, prix=400.0),
            _ligne(
                "L9",
                nom="Ajout",
                numero_phase=2,
                quantite=1.0,
                prix=500.0,
                cree_le="2026-10-02T09:00:00Z",
            ),
        ],
    )

    phases = lignes_hubspot.phases_suivant_lignes(payload)

    assert [(p["numero"], p.get("hubspot_line_item_id")) for p in phases] == [(1, "L1"), (2, "L9")]
    assert phases[1]["intervenants"] == []


def test_une_ligne_anterieure_au_phasage_n_est_pas_adoptee_et_se_signale() -> None:
    """Une ligne de l'ancien outil, créée avant l'application du phasage : ni phase, ni lien —
    le contrôle la cite, l'alignement la remplacera."""
    payload = _payload(
        phasage={"applique_le": APPLIQUE_LE},
        phases=[_phase(1, 4)],
        lignes=[
            _ligne(
                "B1",
                nom="Phase 1",
                numero_phase=1,
                quantite=4.0,
                prix=400.0,
                cree_le="2026-06-04T19:17:20Z",
            )
        ],
    )

    phases = lignes_hubspot.phases_suivant_lignes(payload)

    assert "hubspot_line_item_id" not in phases[0]
    controle = lignes_hubspot.controles_phasage({**payload, "phases": phases})
    assert controle[CONTROLE_LIGNES_PHASES]["phases_sans_ligne"] == [1]
    assert [ligne["id"] for ligne in controle[CONTROLE_LIGNES_PHASES]["lignes_non_reliees"]] == [
        "B1"
    ]


def test_une_etude_sans_phase_tire_les_siennes_de_ses_lignes() -> None:
    """Une étude ancienne : ses lignes de phase deviennent ses phases, ses lignes de frais
    restent des frais. Une ligne en double, ou d'une quantité qui n'est pas un nombre entier de
    JEH, n'est pas adoptée."""
    payload = _payload(
        lignes=[
            _ligne("A", nom="Scraping", numero_phase=1, quantite=3.0, prix=433.0),
            _ligne("B", nom="Scraping", numero_phase=1, quantite=3.0, prix=433.0),
            _ligne("C", nom="Rapport", numero_phase=2, quantite=2.5, prix=400.0),
            _ligne("F", nom="Frais de gestion", numero_phase=0, quantite=1.0, prix=150.0),
        ],
    )

    phases = lignes_hubspot.phases_suivant_lignes(payload)

    assert [(p["numero"], p["titre"], p["hubspot_line_item_id"]) for p in phases] == [
        (1, "Scraping", "A")
    ]
    non_reliees = lignes_hubspot.controles_phasage({**payload, "phases": phases})[
        CONTROLE_LIGNES_PHASES
    ]["lignes_non_reliees"]
    assert [ligne["id"] for ligne in non_reliees] == ["B", "C"]


def test_une_phase_optionnelle_n_a_pas_de_ligne() -> None:
    payload = _payload(
        phases=[_phase(1, 2, optionnelle=True, hubspot_line_item_id="L1")],
        lignes=[_ligne("L1", nom="Option", numero_phase=1, quantite=5.0, prix=400.0)],
    )

    (phase,) = lignes_hubspot.phases_suivant_lignes(payload)

    assert phase["nb_jeh"] == 2
    assert "hubspot_line_item_id" not in phase


def test_les_lignes_creees_se_relient_a_leur_phase_par_le_numero() -> None:
    payload = _payload(
        phasage={"applique_le": "2099-01-01T00:00:00Z"},
        phases=[_phase(1, 4)],
        lignes=[
            _ligne(
                "N1",
                nom="Phase 1",
                numero_phase=1,
                quantite=4.0,
                prix=400.0,
                cree_le="2026-11-01T00:00:00Z",
            )
        ],
    )

    (phase,) = lignes_hubspot.phases_suivant_lignes(payload, liaisons={1: "N1"})

    assert phase["hubspot_line_item_id"] == "N1"


def test_une_phase_deliee_ne_retrouve_pas_son_ancienne_ligne_par_le_numero() -> None:
    """Une correction (GEN-17) dont l'écriture a échoué : la phase, déliée, ne revient pas à son
    ancienne ligne de même numéro — la correction serait défaite en silence. L'ancienne ligne
    n'est pas non plus adoptée comme phase nouvelle (son numéro est pris) : le contrôle signale
    l'une et l'autre, l'alignement répare."""
    payload = _payload(
        phasage={"applique_le": APPLIQUE_LE},
        phases=[_phase(1, 5)],
        lignes=[
            _ligne(
                "L1",
                nom="Phase 1",
                numero_phase=1,
                quantite=4.0,
                prix=400.0,
                cree_le="2026-10-02T09:00:00Z",
            )
        ],
    )

    (phase,) = lignes_hubspot.phases_suivant_lignes(payload)

    assert phase["nb_jeh"] == 5
    assert "hubspot_line_item_id" not in phase
    controle = lignes_hubspot.controles_phasage({**payload, "phases": [phase]})
    assert controle[CONTROLE_LIGNES_PHASES]["phases_sans_ligne"] == [1]
    assert [ligne["id"] for ligne in controle[CONTROLE_LIGNES_PHASES]["lignes_non_reliees"]] == [
        "L1"
    ]


def test_une_liaison_ne_prend_pas_la_ligne_qu_une_autre_phase_designe() -> None:
    """La ligne `L2` est celle de la phase 2 : la phase 1, sans ligne, ne la prend pas, même si
    `liaisons` la lui donne."""
    payload = _payload(
        phases=[_phase(1, 4), _phase(2, 2, hubspot_line_item_id="L2")],
        lignes=[_ligne("L2", nom="Phase 2", numero_phase=2, quantite=2.0, prix=400.0)],
    )

    phases = lignes_hubspot.phases_suivant_lignes(payload, liaisons={1: "L2"})

    assert [(p["numero"], p.get("hubspot_line_item_id")) for p in phases] == [(1, None), (2, "L2")]


@pytest.mark.parametrize(
    "illisible",
    [
        {"numero_phase": None},
        {"numero_phase": 0},
        {"numero_phase": 0, "nom": "Frais de gestion"},
        {"nom": None},
    ],
    ids=["numero_vide", "numero_zero", "devenue_frais", "nom_vide"],
)
def test_une_ligne_qui_n_est_plus_lisible_comme_phase_ne_retire_pas_sa_phase(
    illisible: dict[str, Any],
) -> None:
    """Le numéro de la ligne vidé ou mis à 0, son nom vidé : la ligne est toujours dans la
    transaction. La phase garde ses champs et ses intervenants, perd seulement son lien, et le
    contrôle la signale sans ligne. Seule une ligne absente retire sa phase."""
    intervenants = [{"hubspot_contact_id": "C-1", "nb_jeh": 4}]
    ligne = _ligne("L1", nom="Phase 1", numero_phase=1, quantite=9.0, prix=400.0) | illisible
    payload = _payload(
        phases=[_phase(1, 4, hubspot_line_item_id="L1", intervenants=intervenants)],
        lignes=[ligne],
    )

    (phase,) = lignes_hubspot.phases_suivant_lignes(payload)

    assert (phase["numero"], phase["nb_jeh"], phase["intervenants"]) == (1, 4, intervenants)
    assert "hubspot_line_item_id" not in phase
    controle = lignes_hubspot.controles_phasage({**payload, "phases": [phase]})
    assert controle[CONTROLE_LIGNES_PHASES]["phases_sans_ligne"] == [1]


def test_un_numero_change_dans_hubspot_n_est_pas_repris() -> None:
    """Livrables et éléments client désignent leur phase par son numéro : une ligne renumérotée
    dans HubSpot ne renumérote pas sa phase — l'écriture suivante rétablit le numéro —, et
    l'écart de numéro n'est pas une divergence. Les autres champs sont repris."""
    payload = _payload(
        phases=[_phase(1, 4, hubspot_line_item_id="L1"), _phase(2, 2, hubspot_line_item_id="L2")],
        lignes=[
            _ligne("L1", nom="Cadrage", numero_phase=2, quantite=6.0, prix=400.0),
            _ligne("L2", nom="Phase 2", numero_phase=1, quantite=2.0, prix=400.0),
        ],
    )

    phases = lignes_hubspot.phases_suivant_lignes(payload)

    assert [(p["numero"], p["titre"], p["hubspot_line_item_id"]) for p in phases] == [
        (1, "Cadrage", "L1"),
        (2, "Phase 2", "L2"),
    ]
    assert phases[0]["nb_jeh"] == 6
    assert lignes_hubspot.divergences({**payload, "phases": phases}) == {}


# --- Cible et plan d'écriture -----------------------------------------------------------------


def _modele(phases: list[dict[str, Any]]):
    return valider_payload(_payload(phases=phases))


def test_la_cible_porte_une_ligne_par_phase_vendue_puis_une_par_frais() -> None:
    modele = _modele(
        [
            _phase(1, 4, semaine_debut=1, semaine_fin=3),
            _phase(2, 2, offerte=True),
            _phase(3, 5, optionnelle=True),
        ]
    )

    cibles = lignes_hubspot.cibles(modele, {"frais_gestion": 150.0, "eco_participation": None})

    assert [(c.nature, c.numero) for c in cibles] == [
        ("phase", 1),
        ("phase", 2),
        ("frais_gestion", 0),
    ]
    assert cibles[0].valeurs == {
        "nom": "Phase 1",
        "description": None,
        "quantite": 4,
        "prix": 400.0,
        "remise": 0.0,
        "cout": None,
        "numero_phase": 1,
        "semaine_debut": 1,
        "semaines": 3,
        "rang": 1,
    }
    assert cibles[1].valeurs["remise"] == 100.0
    assert cibles[2].valeurs | {"rang": None} == {
        "nom": "Frais de gestion",
        "description": None,
        "quantite": 1,
        "prix": 150.0,
        "remise": 0.0,
        "cout": None,
        "numero_phase": 0,
        "semaine_debut": None,
        "semaines": None,
        "rang": None,
    }


def test_sans_phase_vendue_aucune_ligne_n_est_tenue() -> None:
    cibles = lignes_hubspot.cibles(_modele([]), {"frais_gestion": 150.0})

    assert cibles == []
    plan = lignes_hubspot.planifier(cibles, [_ligne("X", nom="Phase", numero_phase=1)])
    assert plan.vide


def test_le_plan_cree_modifie_et_remplace() -> None:
    """La ligne de la phase 1 change de prix ; la phase 2 n'a pas de ligne ; une ligne héritée
    et un frais en double sont supprimés ; un frais sans montant connu garde sa ligne."""
    modele = _modele([_phase(1, 4, hubspot_line_item_id="L1"), _phase(2, 2)])
    lignes = [
        _ligne("L1", nom="Phase 1", numero_phase=1, quantite=4.0, prix=380.0, rang=1),
        _ligne("B9", nom="Phase 2", numero_phase=2, quantite=2.0, prix=400.0),
        _ligne("F1", nom="Frais de gestion", numero_phase=0, quantite=1.0, prix=27.0),
        _ligne("F2", nom="frais gestion", numero_phase=0, quantite=1.0, prix=27.0),
        _ligne("E1", nom="Eco-participation", numero_phase=0, quantite=1.0, prix=30.0),
    ]

    plan = lignes_hubspot.planifier(
        lignes_hubspot.cibles(modele, {"frais_gestion": 270.0, "eco_participation": None}),
        lignes,
    )

    assert [(c.nature, c.numero) for c in plan.creer] == [("phase", 2)]
    assert plan.modifier["L1"] == {"prix": 400.0}
    assert plan.modifier["F1"] == {"prix": 270.0, "rang": 3}
    assert sorted(plan.supprimer) == ["B9", "F2"]
    assert lignes_hubspot.rediger_plan(plan) == (
        "lignes de la transaction : 1 créée, 2 modifiées, 2 supprimées"
    )


def test_le_reflet_couvre_les_proprietes_lues() -> None:
    """Chaque propriété lue dans HubSpot a son champ au reflet, et réciproquement : une propriété
    oubliée d'un côté ne serait ni lue ni comparée, en silence."""
    assert set(lignes_hubspot.PROPRIETES_REFLET.values()) == set(PROPRIETES_LIGNE)


def test_le_cout_des_lignes_ecrites_est_vide() -> None:
    """ETIC Docs ne connaît aucun coût : celui d'une ligne qu'il garde est vidé ; un coût de 0
    vaut vide et n'est pas réécrit."""
    modele = _modele([_phase(1, 4, hubspot_line_item_id="L1")])
    lignes = [
        _ligne("L1", nom="Phase 1", numero_phase=1, quantite=4.0, prix=400.0, cout=400.0, rang=1),
        _ligne("F1", nom="Frais de gestion", numero_phase=0, quantite=1.0, prix=270.0, cout=0.0),
    ]

    plan = lignes_hubspot.planifier(
        lignes_hubspot.cibles(modele, {"frais_gestion": 270.0, "eco_participation": None}),
        lignes,
    )

    assert plan.modifier == {"L1": {"cout": None}, "F1": {"rang": 2}}
    assert lignes_hubspot.proprietes_hubspot(plan.modifier["L1"]) == {"hs_cost_of_goods_sold": ""}
    creee = lignes_hubspot.cibles(modele, {"frais_gestion": None, "eco_participation": 30.0})[1]
    assert lignes_hubspot.proprietes_hubspot(creee.valeurs)["hs_cost_of_goods_sold"] == ""


def test_les_proprietes_ecrites_sont_du_texte_et_vident_ce_qui_est_vide() -> None:
    assert lignes_hubspot.proprietes_hubspot(
        {"nom": "Phase 1", "quantite": 4, "prix": 400.0, "remise": 0.0, "semaines": None}
    ) == {
        "name": "Phase 1",
        "quantity": "4",
        "price": "400",
        "hs_discount_percentage": "0",
        "semaines": "",
    }


# --- Contrôles ------------------------------------------------------------------------------


def test_une_transaction_sans_ligne_n_est_pas_controlee() -> None:
    """Les lignes ne sont pas obligatoires : une étude dont la transaction n'en a aucune garde
    ses phases dans le JSON."""
    payload = _payload(phases=[_phase(1, 4)], transaction={"montant": 1000.0})

    assert lignes_hubspot.controles_phasage(payload) == {}
    assert lignes_hubspot.controles_montant(payload, coherence_json.FRAIS) == {}


def test_le_montant_et_les_frais_valent_leurs_lignes() -> None:
    payload = _payload(
        transaction={
            "montant": 2997.0,
            "montant_frais_gestion": 270.0,
            "montant_eco_participation": 27.0,
        },
        lignes=[
            _ligne("P", nom="Audit", numero_phase=1, montant=2700.0),
            _ligne("F", nom="Frais de gestion", numero_phase=0, montant=27.0),
            _ligne("E", nom="Eco-participation", numero_phase=0, montant=270.0),
        ],
    )

    echecs = lignes_hubspot.controles_montant(payload, coherence_json.FRAIS)

    assert CONTROLE_MONTANT_LIGNES not in echecs  # 2 700 + 27 + 270 = 2 997
    assert echecs[CONTROLE_FRAIS_LIGNES]["frais"] == {
        "montant_frais_gestion": {"lignes": 27.0, "transaction": 270.0},
        "montant_eco_participation": {"lignes": 270.0, "transaction": 27.0},
    }


def test_le_montant_qui_ne_vaut_pas_la_somme_des_lignes_est_incoherent() -> None:
    payload = _payload(
        transaction={"montant": 1312.0},
        lignes=[
            _ligne("A", nom="Scraping", numero_phase=1, montant=1299.0),
            _ligne("B", nom="Scraping", numero_phase=1, montant=1299.0),
        ],
    )

    echecs = lignes_hubspot.controles_montant(payload, coherence_json.FRAIS)

    assert echecs[CONTROLE_MONTANT_LIGNES] == {"etic_docs": 2598.0, "hubspot": 1312.0}


def test_une_phase_corrigee_dans_l_admin_diverge_de_sa_ligne() -> None:
    payload = _payload(
        phases=[_phase(1, 4, titre="Titre de l'admin", hubspot_line_item_id="L1")],
        lignes=[_ligne("L1", nom="Phase 1", numero_phase=1, quantite=4.0, prix=400.0)],
    )

    assert lignes_hubspot.divergences(payload) == {
        "phases.1.titre": {"etic_docs": "Titre de l'admin", "hubspot": "Phase 1"}
    }
    (phase,) = lignes_hubspot.delier_modifiees(payload)
    assert "hubspot_line_item_id" not in phase


# --- Rédaction ------------------------------------------------------------------------------


def test_les_ecarts_de_lignes_se_disent_en_clair() -> None:
    phasage = redaction_incoherences.rediger(
        "contenu_incoherent",
        {
            "controles": [CONTROLE_LIGNES_PHASES],
            "valeurs": {
                CONTROLE_LIGNES_PHASES: {
                    "phases_sans_ligne": [1, 2],
                    "lignes_non_reliees": [{"id": "B1", "nom": "Phase 1", "numero": 1}],
                }
            },
        },
    )
    montant = redaction_incoherences.rediger(
        "montant_incoherent",
        {
            "controles": [CONTROLE_MONTANT_LIGNES, CONTROLE_FRAIS_LIGNES],
            "valeurs": {
                CONTROLE_MONTANT_LIGNES: {"etic_docs": 2598.0, "hubspot": 1312.0},
                CONTROLE_FRAIS_LIGNES: {
                    "frais": {
                        "montant_frais_gestion": {"lignes": 150.0, "transaction": 0.0},
                        "montant_eco_participation": {"lignes": None, "transaction": 13.0},
                    }
                },
            },
        },
    )

    assert phasage.message.startswith(
        "Les lignes de la transaction doivent reprendre les phases vendues, une ligne par phase. "
        "Les phases 1 et 2 n'ont pas de ligne dans la transaction. La ligne « Phase 1 » "
        "(phase 1) n'est reliée à aucune phase"
    )
    assert "Réécrivez les lignes de la transaction depuis la carte" in phasage.message
    texte = montant.message.replace(" ", " ").replace("\xa0", " ")
    assert "Le montant total (1 312 €) ne vaut pas la somme de ses lignes" in texte
    assert "Les frais de gestion de la transaction (0 €) ne valent pas leur ligne" in texte
    assert "L'éco-participation de la transaction (13 €) ne vaut pas sa ligne (aucune)." in texte


# --- Parcours sur le HubSpot simulé -----------------------------------------------------------


@pytest.fixture
def etude_phasee(
    client,
    entetes_manage,
    make_etude,
    transaction_hubspot_modifiable,
    contacts_hubspot,
    liaison_carte,
):
    """Une étude de deux phases (10 et 20 JEH à 410 €), phasée le 1er octobre, concordante avec
    sa transaction, dont la transaction n'a encore aucune ligne. Rend l'étude et les écritures
    de la transaction."""
    contacts_hubspot()
    ecritures = transaction_hubspot_modifiable({**MONTANTS_CONCORDANTS, "nombre_de_jeh": "30"})
    etude = make_etude(numero="0421", hubspot_deal_id=DEAL)
    lu = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage).json()
    phases = [
        {**_phase(1, 10), "titre": "Cadrage", "prix_jeh": 410.0},
        {**_phase(2, 20), "titre": "Réalisation", "prix_jeh": 410.0},
    ]
    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        headers=entetes_manage,
        json={
            "payload": {**lu["payload"], "phases": phases, "phasage": {"applique_le": APPLIQUE_LE}},
            "confirmation": True,
            "updated_at_lu": lu["updated_at"],
        },
    )
    assert reponse.status_code == 200, reponse.text
    return etude, ecritures


def _ouvertes(db: Session) -> dict[str, dict[str, Any]]:
    db.expire_all()
    return {
        i.nature: i.details or {}
        for i in db.query(Incoherence).filter(Incoherence.levee_at.is_(None))
    }


def _json(client, entetes, etude) -> dict[str, Any]:
    return client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes).json()["payload"]


def _aligner(requete_carte, entetes_write) -> Any:
    return requete_carte(
        CHEMIN_CARTE_CORRIGER,
        corps={"hubspot_deal_id": DEAL, "action": "aligner_montants"},
        entetes_droits=entetes_write,
    )


def _resynchroniser(client, entetes, etude) -> None:
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes)
    assert reponse.status_code == 200, reponse.text


def _poser_lignes(lignes_hubspot, lignes: dict[str, dict[str, str]]) -> None:
    lignes_hubspot.setdefault(DEAL, {}).update(
        {
            identifiant: {"createdate": "2026-06-04T19:17:20.000Z", **p}
            for identifiant, p in lignes.items()
        }
    )


def test_l_alignement_ecrit_les_lignes_d_une_etude_qui_n_en_a_pas(
    client, entetes_manage, entetes_write, requete_carte, etude_phasee, lignes_hubspot, db
) -> None:
    """Sans ligne, rien n'est incohérent ; une écriture d'ETIC Docs les crée — une par phase et
    une par frais —, et relie chaque phase à la sienne. Le montant en est la somme."""
    etude, _ = etude_phasee
    assert _ouvertes(db) == {}
    # Une ligne héritée : la transaction a maintenant des lignes, l'étude en est incohérente.
    _poser_lignes(
        lignes_hubspot,
        {
            "B1": {
                "name": "Phase 1",
                "numero_de_phase": "1",
                "quantity": "10",
                "price": "400",
                "amount": "4000",
            }
        },
    )
    _resynchroniser(client, entetes_manage, etude)
    assert set(_ouvertes(db)) == {"contenu_incoherent", "montant_incoherent"}

    reponse = _aligner(requete_carte, entetes_write)

    assert reponse.status_code == 200, reponse.text
    lignes = lignes_hubspot[DEAL]
    assert "B1" not in lignes
    par_nom = {p["name"]: p for p in lignes.values()}
    assert set(par_nom) == {"Cadrage", "Réalisation", "Frais de gestion", "Éco-participation"}
    assert (par_nom["Réalisation"]["quantity"], par_nom["Réalisation"]["price"]) == ("20", "410")
    assert par_nom["Frais de gestion"]["price"] == "1360"
    payload = _json(client, entetes_manage, etude)
    assert {p["hubspot_line_item_id"] for p in payload["phases"]} <= set(lignes)
    assert sum(float(p["amount"]) for p in lignes.values()) == payload["transaction"]["montant"]
    assert _ouvertes(db) == {}


def test_une_modification_a_la_main_est_adoptee_et_ce_qu_elle_rompt_se_signale(
    client, entetes_manage, entetes_write, requete_carte, etude_phasee, lignes_hubspot, db
) -> None:
    etude, _ = etude_phasee
    _poser_lignes(lignes_hubspot, {"B1": {"name": "x", "numero_de_phase": "1", "quantity": "1"}})
    _resynchroniser(client, entetes_manage, etude)
    assert _aligner(requete_carte, entetes_write).status_code == 200
    (cadrage,) = [p for p in lignes_hubspot[DEAL].values() if p["name"] == "Cadrage"]

    # Dans HubSpot : le titre change, et la phase passe de 10 à 12 JEH.
    cadrage.update({"name": "Cadrage et audit", "quantity": "12"})
    cadrage["amount"] = "4920.00"
    _resynchroniser(client, entetes_manage, etude)

    phase = _json(client, entetes_manage, etude)["phases"][0]
    assert (phase["titre"], phase["nb_jeh"]) == ("Cadrage et audit", 12)
    # Le montant ne vaut plus la somme des lignes, ni les JEH ceux de la transaction.
    ouvertes = _ouvertes(db)
    assert CONTROLE_MONTANT_LIGNES in ouvertes["montant_incoherent"]["controles"]
    assert "total_jeh" in ouvertes["contenu_incoherent"]["controles"]
    # L'alignement reporte ce que portent maintenant les phases.
    assert _aligner(requete_carte, entetes_write).status_code == 200
    assert _ouvertes(db) == {}


def test_une_ligne_supprimee_a_la_main_retire_sa_phase(
    client, entetes_manage, entetes_write, requete_carte, etude_phasee, lignes_hubspot
) -> None:
    etude, _ = etude_phasee
    _poser_lignes(lignes_hubspot, {"B1": {"name": "x", "numero_de_phase": "1", "quantity": "1"}})
    _resynchroniser(client, entetes_manage, etude)
    assert _aligner(requete_carte, entetes_write).status_code == 200
    (realisation,) = [i for i, p in lignes_hubspot[DEAL].items() if p["name"] == "Réalisation"]

    del lignes_hubspot[DEAL][realisation]
    _resynchroniser(client, entetes_manage, etude)

    assert [p["titre"] for p in _json(client, entetes_manage, etude)["phases"]] == ["Cadrage"]


def test_une_etude_ancienne_tire_ses_phases_de_ses_lignes(
    client,
    entetes_manage,
    make_etude,
    transaction_hubspot_modifiable,
    contacts_hubspot,
    lignes_hubspot,
    db,
) -> None:
    contacts_hubspot()
    transaction_hubspot_modifiable(
        {
            "amount": "1479",
            "montant_total_sans_frais": "1299",
            "frais_de_gestion": "150",
            "eco_participation": "30",
            "nombre_de_jeh": "3",
        }
    )
    _poser_lignes(
        lignes_hubspot,
        {
            "A": {
                "name": "Scraping",
                "numero_de_phase": "1",
                "quantity": "3",
                "price": "433",
                "amount": "1299",
                "description": "Collecte des données",
            },
            "F": {
                "name": "Frais de gestion",
                "numero_de_phase": "0",
                "quantity": "1",
                "price": "150",
                "amount": "150",
            },
            "E": {
                "name": "Éco-participation",
                "numero_de_phase": "0",
                "quantity": "1",
                "price": "30",
                "amount": "30",
            },
        },
    )
    etude = make_etude(numero="0421", hubspot_deal_id=DEAL)

    _resynchroniser(client, entetes_manage, etude)

    (phase,) = _json(client, entetes_manage, etude)["phases"]
    assert (phase["numero"], phase["titre"], phase["nb_jeh"], phase["prix_jeh"]) == (
        1,
        "Scraping",
        3,
        433.0,
    )
    assert phase["description"] == "Collecte des données"
    assert phase["hubspot_line_item_id"] == "A"
    assert phase["intervenants"] == []
    assert _ouvertes(db) == {}


# --- Pannes à l'écriture --------------------------------------------------------------------


async def test_une_ligne_creee_sans_identifiant_est_une_reponse_hors_contrat(
    respx_router: respx.MockRouter,
) -> None:
    """Sans identifiant, la ligne créée ne peut être reliée à sa phase : pas de « None »."""
    respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_LIGNES).mock(
        return_value=httpx.Response(201, json={"properties": {}})
    )

    with pytest.raises(IntegrationError) as erreur:
        await HubSpotClient().creer_ligne(DEAL, {"nom": "Phase 1"})

    assert (erreur.value.service, erreur.value.code) == (SERVICE_HUBSPOT, "invalid_response")


def test_une_creation_de_ligne_refusee_se_journalise_et_n_ecrit_rien(
    client,
    entetes_manage,
    entetes_write,
    requete_carte,
    etude_phasee,
    lignes_hubspot,
    respx_router,
    db,
    caplog,
) -> None:
    """HubSpot refuse la création d'une ligne : le refus est journalisé avec son statut, la
    ligne héritée n'est pas supprimée (la suppression vient en dernier), l'erreur remonte (502)
    et rien n'est audité comme écrit."""
    etude, _ = etude_phasee
    _poser_lignes(lignes_hubspot, {"B1": {"name": "x", "numero_de_phase": "1", "quantity": "1"}})
    _resynchroniser(client, entetes_manage, etude)
    respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_LIGNES).mock(
        return_value=httpx.Response(400, json={"message": "refusée"})
    )

    with caplog.at_level(logging.WARNING, logger="app.services.montants_hubspot"):
        reponse = _aligner(requete_carte, entetes_write)

    assert reponse.status_code == 502, reponse.text
    assert "statut 400" in reponse.json()["error"]["message"]
    (refus,) = [e for e in caplog.records if e.getMessage() == "écriture refusée par HubSpot"]
    assert (refus.statut, refus.etape) == (400, "lignes")
    assert "B1" in lignes_hubspot[DEAL]
    assert evenements_audit(db, action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS) == []


def test_des_lignes_ecrites_sont_defaites_si_les_montants_echouent(
    client,
    entetes_manage,
    entetes_write,
    requete_carte,
    etude_phasee,
    lignes_hubspot,
    respx_router,
    db,
) -> None:
    """Les lignes modifiées passent, puis HubSpot refuse les propriétés : les lignes reprennent
    leur valeur lue, la ligne héritée n'est pas supprimée (la suppression vient après les
    propriétés), et rien n'est audité — l'alignement n'a rien écrit (§15.39)."""
    etude, _ = etude_phasee
    _poser_lignes(lignes_hubspot, {"B1": {"name": "x", "numero_de_phase": "1", "quantity": "1"}})
    _resynchroniser(client, entetes_manage, etude)
    assert _aligner(requete_carte, entetes_write).status_code == 200
    # Dans HubSpot : la phase 1 passe à 12 JEH (les montants changent), et une ligne héritée
    # revient (les lignes changent).
    (cadrage,) = [p for p in lignes_hubspot[DEAL].values() if p["name"] == "Cadrage"]
    cadrage.update({"quantity": "12", "amount": "4920.00"})
    _poser_lignes(lignes_hubspot, {"B2": {"name": "x", "numero_de_phase": "1", "quantity": "1"}})
    _resynchroniser(client, entetes_manage, etude)
    avant = len(evenements_audit(db, action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS))
    proprietes = respx_router.route(
        method="PATCH", host=HOTE_HUBSPOT, path__regex=MOTIF_TRANSACTION_HUBSPOT
    ).mock(return_value=httpx.Response(403, json={"message": "scope manquant"}))

    reponse = _aligner(requete_carte, entetes_write)

    assert reponse.status_code == 502, reponse.text
    # Refusées (4xx), les propriétés n'ont rien reçu : rien à y défaire.
    assert proprietes.call_count == 1
    assert "les montants de la transaction" in reponse.json()["error"]["message"]
    assert "B2" in lignes_hubspot[DEAL]
    assert cadrage["quantity"] == "12"
    db.expire_all()
    entrees = evenements_audit(db, action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS)
    assert entrees[avant:] == []
