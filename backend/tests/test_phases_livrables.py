"""Phases offertes et optionnelles, livrables rattachés et identifiés — GEN-16, MET-20, §15.17.

Ce que le JSON d'étude porte de plus pour la génération composée (§5.7) et le PVFR :

- une phase **offerte** compte dans les JEH et les JEH par intervenant, pas dans le prix total ;
  une phase **optionnelle** n'entre dans aucun total ; la cohérence avec HubSpot (PHA-04) ne
  porte que sur les phases facturées ;
- chaque **livrable** porte la phase qui le produit, chaque **élément à fournir par le client**
  les phases où il est nécessaire ; sans elles, l'incohérence de phasage refuse la génération
  (contrôles `livrable_sans_phase`, `element_client_sans_phase` : 2026-10-20), et seul le
  document dont le livrable a disparu (`livrables_a_rattacher`) ne refuse aucune action ;
- chaque livrable porte un **identifiant** attribué à l'écriture, conservé au renommage et au
  déplacement, repris à la réapplication d'un phasage quand le nom le désigne sans ambiguïté.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core import libelles
from app.core.errors import AppError
from app.models import EtudeJson
from app.schemas.carte import apercu_carte_out
from app.schemas.etude_json import valider_payload
from app.schemas.extraction_phasage import RAISON_NUMERO_EN_DOUBLE, ExtractionPhasage
from app.services import (
    analyse_phasage,
    coherence_json,
    etudes_json,
    incoherences,
    phasage_resultat,
    redaction_incoherences,
    synchronisation_action,
)
from app.services.incoherences import Constat
from tests.aides import charger_module, erreur
from tests.conftest import CHEMIN_CARTE_CONTEXTE
from tests.phasage_exemples import extraction_complete

ETUDE = {"numero": "0421", "hubspot_deal_id": "DEAL-0421", "type_contrat": "CE", "titre": None}

#: Transaction cohérente avec 30 JEH facturés à 410 € — sans nombre de JEH, le contrôle du
#: total de JEH est sauté ; le prix total, lui, est confronté au total signé sans frais.
TRANSACTION = {
    "amount": "13790",
    "montant_total_sans_frais": "12300",
    "frais_de_gestion": "1360",
    "eco_participation": "130",
    "date_signature": "2026-01-07",
    "date_de_fin": "2026-04-29",
}
CONTACTS = (("C-1", ("Client.e",), {}), ("C-2", ("Intervenant.e",), {}))


def _phase(numero: int, nb_jeh: int, **champs: Any) -> dict[str, Any]:
    return {
        "numero": numero,
        "titre": f"Phase {numero}",
        "nb_jeh": nb_jeh,
        "prix_jeh": 100.0,
        **champs,
    }


def _modele(**blocs: Any):
    return valider_payload({"etude": ETUDE, **blocs})


def _refus(payload: dict[str, Any]) -> list[dict[str, str]]:
    with pytest.raises(AppError) as capture:
        valider_payload({"etude": ETUDE, **payload})
    assert capture.value.code == "json_schema_invalid"
    return capture.value.details["erreurs"]


# --- Calculs (MET-06, GEN-16, §15.17) -------------------------------------------------------


def test_gen16_une_phase_offerte_est_a_0_jeh_sans_intervenant() -> None:
    """Une phase offerte est à 0 JEH : ses JEH et ses intervenants sont retirés, elle n'entre
    ni dans le prix ni dans les JEH par intervenant (GEN-16)."""
    modele = _modele(
        phases=[
            _phase(1, 10, intervenants=[{"hubspot_contact_id": "C-2", "nb_jeh": 10}]),
            _phase(2, 5, offerte=True, intervenants=[{"hubspot_contact_id": "C-2", "nb_jeh": 5}]),
        ]
    )

    assert [phase.prix_phase for phase in modele.phases] == [1000.0, 0.0]
    assert (modele.phases[1].nb_jeh, modele.phases[1].intervenants) == (0, [])
    assert modele.totaux.prix_total == 1000.0
    assert modele.totaux.nb_jeh_total == 10
    assert modele.totaux.nb_jeh_factures == 10
    assert [(j.hubspot_contact_id, j.nb_jeh) for j in modele.totaux.jeh_par_intervenant] == [
        ("C-2", 10)
    ]


def test_gen16_une_phase_optionnelle_n_entre_dans_aucun_total() -> None:
    modele = _modele(
        phases=[
            _phase(1, 10),
            _phase(
                2, 4, optionnelle=True, intervenants=[{"hubspot_contact_id": "C-3", "nb_jeh": 4}]
            ),
        ]
    )

    assert modele.phases[1].prix_phase == 400.0
    assert modele.totaux.prix_total == 1000.0
    assert modele.totaux.nb_jeh_total == 10
    assert modele.totaux.nb_jeh_factures == 10
    assert modele.totaux.jeh_par_intervenant == []


def test_gen16_phases_facturee_offerte_et_optionnelle_ensemble() -> None:
    modele = _modele(
        phases=[
            _phase(1, 10, intervenants=[{"hubspot_contact_id": "C-2", "nb_jeh": 10}]),
            _phase(2, 3, offerte=True, intervenants=[{"hubspot_contact_id": "C-3", "nb_jeh": 3}]),
            _phase(
                3, 6, optionnelle=True, intervenants=[{"hubspot_contact_id": "C-2", "nb_jeh": 6}]
            ),
        ]
    )

    assert (modele.totaux.prix_total, modele.totaux.nb_jeh_total) == (1000.0, 10)
    assert modele.totaux.nb_jeh_factures == 10
    assert {j.hubspot_contact_id: j.nb_jeh for j in modele.totaux.jeh_par_intervenant} == {
        "C-2": 10,
    }


# --- Validation (MET-07) --------------------------------------------------------------------


def test_gen16_une_phase_ne_peut_etre_offerte_et_optionnelle() -> None:
    erreurs = _refus({"phases": [_phase(1, 2, offerte=True, optionnelle=True)]})

    assert "offerte et optionnelle" in erreurs[0]["message"]


def test_gen16_deux_phases_ne_portent_pas_le_meme_numero() -> None:
    erreurs = _refus({"phases": [_phase(1, 2), _phase(1, 3)]})

    assert "même numéro" in erreurs[0]["message"]


def test_met20_deux_livrables_ne_portent_pas_le_meme_identifiant() -> None:
    erreurs = _refus(
        {"livrables": [{"nom": "A", "id": "0a1b2c3d"}, {"nom": "B", "id": "0a1b2c3d"}]}
    )

    assert "même identifiant" in erreurs[0]["message"]


@pytest.mark.parametrize("champ", [{"id": "0a1b2c3d"}, {"phase": 1}])
def test_met20_un_element_client_n_a_ni_identifiant_ni_phase(champ: dict[str, Any]) -> None:
    erreurs = _refus({"elements_client": [{"nom": "Charte", **champ}]})

    assert erreurs[0]["type"] == "extra_forbidden"


def test_met20_la_lecture_n_attribue_aucun_identifiant() -> None:
    """La validation tourne à chaque lecture : elle ne fabrique rien."""
    modele = _modele(livrables=[{"nom": "Site"}])

    assert modele.livrables[0].id is None
    assert modele.acompte is None


def test_gen18_le_bloc_acompte_se_stocke_et_se_valide() -> None:
    modele = _modele(acompte={"actif": False, "pourcentage": 30})

    assert (modele.acompte.actif, modele.acompte.pourcentage) == (False, 30.0)
    assert _refus({"acompte": {"actif": True, "pourcentage": 100}})[0]["champ"] == (
        "acompte.pourcentage"
    )


# --- Identifiant à l'écriture, à l'édition et à la réapplication (MET-20) -------------------


@pytest.fixture
def etude_synchronisee(client, entetes_manage, make_etude, transaction_hubspot, contacts_hubspot):
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    transaction_hubspot(proprietes=TRANSACTION)
    contacts_hubspot(CONTACTS)
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text
    return etude


def _lire(client, entetes, etude_id: int) -> dict[str, Any]:
    reponse = client.get(f"/api/v1/etudes/{etude_id}/json", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _editer(client, entetes, etude_id: int, modifier) -> Any:
    lu = _lire(client, entetes, etude_id)
    return client.put(
        f"/api/v1/etudes/{etude_id}/json",
        json={
            "payload": modifier(lu["payload"]),
            "confirmation": True,
            "updated_at_lu": lu["updated_at"],
        },
        headers=entetes,
    )


def _phases_coherentes() -> list[dict[str, Any]]:
    """30 JEH facturés à 410 € (12 300 €, le total signé), une phase offerte, une en option."""
    return [
        {"numero": 1, "titre": "Réalisation", "nb_jeh": 30, "prix_jeh": 410.0},
        {"numero": 2, "titre": "Formation", "nb_jeh": 2, "prix_jeh": 410.0, "offerte": True},
        {"numero": 3, "titre": "Maintenance", "nb_jeh": 5, "prix_jeh": 410.0, "optionnelle": True},
    ]


def test_met20_l_ecriture_attribue_un_identifiant_que_l_edition_conserve(
    client, entetes_manage, etude_synchronisee
) -> None:
    etude = etude_synchronisee
    livrables = [{"nom": "Maquettes", "phase": 1}, {"nom": "Site", "phase": 1}]
    reponse = _editer(
        client,
        entetes_manage,
        etude.id,
        lambda p: {**p, "phases": _phases_coherentes(), "livrables": livrables},
    )
    assert reponse.status_code == 200, reponse.text
    ids = [livrable["id"] for livrable in reponse.json()["payload"]["livrables"]]
    assert len(set(ids)) == 2
    assert all(len(i) == 8 for i in ids)

    # Renommé et déplacé : chacun garde le sien.
    def renommer_et_permuter(payload: dict[str, Any]) -> dict[str, Any]:
        maquettes, site = payload["livrables"]
        return {**payload, "livrables": [{**site, "nom": "Site en ligne"}, maquettes]}

    reponse = _editer(client, entetes_manage, etude.id, renommer_et_permuter)
    assert reponse.status_code == 200, reponse.text
    relus = _lire(client, entetes_manage, etude.id)["payload"]["livrables"]
    assert [(livrable["nom"], livrable["id"]) for livrable in relus] == [
        ("Site en ligne", ids[1]),
        ("Maquettes", ids[0]),
    ]


def test_met20_un_identifiant_invente_est_refuse(client, entetes_manage, etude_synchronisee):
    reponse = _editer(
        client,
        entetes_manage,
        etude_synchronisee.id,
        lambda p: {**p, "livrables": [{"nom": "Site", "id": "deadbeef"}]},
    )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    assert corps["code"] == "json_schema_invalid"
    assert corps["details"]["erreurs"][0] == {
        "champ": "livrables.0.id",
        "type": etudes_json.TYPE_IDENTIFIANT_INCONNU,
        "message": "identifiant de livrable inconnu : retirez-le, ETIC Docs l'attribue",
    }


def test_met20_la_reapplication_reprend_l_identifiant_d_un_nom_unique() -> None:
    anciens = [
        {"nom": "Site vitrine", "id": "00000001"},
        {"nom": "Maquettes", "id": "00000002"},
        {"nom": "Rapport", "id": "00000003"},
        {"nom": "Rapport", "id": "00000004"},
        {"nom": "Formation", "id": "00000005"},
    ]
    nouveaux = [
        {"nom": "  site  VITRINE "},  # casse et espaces ignorés → repris
        {"nom": "Maquettes graphiques"},  # reformulé → neuf
        {"nom": "Rapport"},  # homonymes de l'ancien côté → neuf
        {"nom": "Formation"},  # homonymes du nouveau côté → neufs
        {"nom": "Formation"},
    ]

    repris = etudes_json.reprendre_identifiants(anciens, nouveaux)

    assert [livrable["id"] for livrable in repris] == ["00000001", None, None, None, None]
    assert [livrable["nom"] for livrable in repris] == [liv["nom"] for liv in nouveaux]


def test_met20_appliquer_un_phasage_garde_l_identifiant_et_en_attribue_un_neuf() -> None:
    """Le chemin de l'aperçu et de l'application (`payload_avec_phasage`, `_preparer`)."""
    ligne = EtudeJson(
        payload={
            "etude": ETUDE,
            "livrables": [
                {"nom": "Site vitrine", "id": "00000001"},
                {"nom": "Logo", "id": "00000002"},
            ],
        }
    )
    blocs = {
        "synthese": {},
        "phases": [_phase(1, 2)],
        "livrables": [{"nom": "Site Vitrine", "phase": 1}, {"nom": "Charte", "phase": 1}],
        "elements_client": [],
    }

    charge = etudes_json.payload_avec_phasage(ligne, blocs, phasage={})
    modele = valider_payload(charge)
    etudes_json._attribuer_identifiants(modele, connus=etudes_json.identifiants_livrables(ligne))

    assert modele.livrables[0].id == "00000001"
    assert modele.livrables[1].id not in (None, "00000001", "00000002")


# --- Rattachement à une phase : incohérence de phasage, bloquante (GEN-16, 2026-10-20) -------


def test_gen16_les_rattachements_absents_sont_nommes_avec_leur_position() -> None:
    """Sans phase, ou citant une phase que l'étude n'a pas : un livrable par sa phase, un
    élément client par chacune des siennes (2026-10-20)."""
    payload = {
        "phases": [_phase(1, 2)],
        "livrables": [{"nom": "A", "phase": 1}, {"nom": "B"}, {"nom": "C", "phase": 9}],
        "elements_client": [
            {"nom": "Logo", "phases": [1]},
            {"nom": "Charte", "phases": []},
            {"nom": "Accès", "phases": [1, 7]},
            {"nom": "Photos"},
        ],
    }

    assert coherence_json.controles_rattachement_en_echec(payload) == {
        "livrable_sans_phase": {
            "livrables": [{"position": 2, "nom": "B"}, {"position": 3, "nom": "C"}]
        },
        "element_client_sans_phase": {
            "elements_client": [
                {"position": 2, "nom": "Charte"},
                {"position": 3, "nom": "Accès"},
                {"position": 4, "nom": "Photos"},
            ]
        },
    }


def test_gen16_sans_phase_ou_tout_rattache_rien_n_est_controle() -> None:
    etude = SimpleNamespace(id=1, numero="0421")
    sans_phase = {"livrables": [{"nom": "A"}], "elements_client": [{"nom": "Logo"}]}
    rattaches = {
        "phases": [_phase(1, 2)],
        "livrables": [{"nom": "A", "phase": 1}],
        "elements_client": [{"nom": "Logo", "phases": [1]}],
    }

    assert coherence_json.controles_rattachement_en_echec(sans_phase) == {}
    assert coherence_json.controles_rattachement_en_echec(rattaches) == {}
    # Le livrable sans phase n'est plus un livrable à rattacher : seul l'orphelin l'est.
    a_rattacher = {"phases": [_phase(1, 2)], "livrables": [{"nom": "A"}]}
    assert coherence_json.constats_livrables(a_rattacher, etude=etude) == []


def test_gen16_le_rattachement_absent_est_un_contenu_incoherent_redige() -> None:
    """Une incohérence de phasage (bloquante), sans comparaison : les éléments en cause en
    phrase, puis le bouton de la carte qui les rattache — jamais HubSpot. Son titre dit le
    rattachement, et elle sert à la carte ce que ce bouton ouvre."""
    controles = coherence_json.controles_rattachement_en_echec(
        {
            "phases": [_phase(1, 2)],
            "livrables": [{"nom": "A"}, {"nom": "B", "phase": 1}],
            "elements_client": [{"nom": "Charte"}],
        }
    )
    details = {"controles": list(controles), "valeurs": controles}

    redaction = redaction_incoherences.rediger("contenu_incoherent", details)

    assert redaction.comparaison == []
    assert redaction.message == (
        "Le livrable L1 « A » n'est rattaché à aucune phase de l'étude. L'élément à fournir par "
        "le client « Charte » n'est rattaché à aucune phase de l'étude. Rattachez-les à leurs "
        "phases : « Rattacher aux phases » sur la carte ou dans l'admin, « Corriger » dans la "
        "fenêtre de génération."
    )
    assert "HubSpot" not in redaction.message
    assert libelles.libelle_incoherence("contenu_incoherent", details) == (
        "Rattachement aux phases incomplet"
    )
    reparation = redaction.correction
    assert reparation is not None
    assert (reparation.libelle, reparation.elements) == (
        "Rattacher aux phases",
        [("livrable", 0), ("element_client", 0)],
    )


def test_gen16_un_seul_element_a_rattacher_se_dit_au_singulier() -> None:
    """Un seul élément : la consigne le dit au singulier. Avec un autre contrôle en échec, le
    titre redevient le général."""
    controles = coherence_json.controles_rattachement_en_echec(
        {"phases": [_phase(1, 2)], "elements_client": [{"nom": "Charte", "phases": [4]}]}
    )
    details = {"controles": list(controles), "valeurs": controles}

    redaction = redaction_incoherences.rediger("contenu_incoherent", details)

    assert redaction.message.endswith(
        "Rattachez-le à une phase : « Rattacher aux phases » sur la carte ou dans l'admin, "
        "« Corriger » dans la fenêtre de génération."
    )
    avec_jeh = {**details, "controles": [*details["controles"], "total_jeh"]}
    assert libelles.libelle_incoherence("contenu_incoherent", avec_jeh) == (
        "Contenu de l'étude incohérent"
    )
    assert redaction_incoherences.rediger("montant_incoherent", details).correction is None


def _repartition(*phases: tuple[int, int, list[str]]) -> dict[str, Any]:
    """Détails d'un contenu incohérent dont seule la répartition des JEH est en échec ; une
    phase : (JEH de la phase, JEH répartis, intervenants cités deux fois)."""
    fautives = [
        {"numero": numero, "nb_jeh": nb_jeh, "nb_jeh_repartis": repartis, "doublons": doublons}
        for numero, (nb_jeh, repartis, doublons) in enumerate(phases, start=1)
    ]
    controle = "repartition_jeh_phase"
    return {"controles": [controle], "valeurs": {controle: {"phases": fautives}}}


@pytest.mark.parametrize(
    ("valeurs", "attendu"),
    [
        ({"total_jeh": {}}, "Nombre de JEH des phases différent de HubSpot"),
        ({"prix_total": {}}, "Prix des phases différent de HubSpot"),
        (
            {"total_jeh": {}, "prix_total": {}},
            "Nombre de JEH et prix des phases différents de HubSpot",
        ),
        (
            {"intervenant_non_associe": {"etic_docs": ["7"]}},
            "Intervenant des phases non associé à la transaction",
        ),
        (
            {"intervenant_non_associe": {"etic_docs": ["7", "8"]}},
            "Intervenants des phases non associés à la transaction",
        ),
        ({"lignes_phases": {}}, "Lignes de la transaction différentes des phases"),
        ({"prix_total": {}, "lignes_phases": {}}, "Contenu de l'étude incohérent"),
        ({}, "Contenu de l'étude incohérent"),
    ],
)
def test_un_seul_controle_en_cause_titre_l_incoherence(
    valeurs: dict[str, Any], attendu: str
) -> None:
    """Le titre nomme ce qui est en cause, quelle que soit la source des phases ; plusieurs
    causes mêlées, ou aucune consignée : le titre général, sans parler de phasage."""
    details = {"controles": list(valeurs), "valeurs": valeurs}

    assert libelles.libelle_incoherence("contenu_incoherent", details) == attendu


def test_aucun_jeh_reparti_se_titre_jeh_a_repartir() -> None:
    """Aucun JEH réparti, la saisie attendue des commerciaux : le titre et le message le disent.
    Des JEH déjà répartis, ou un autre contrôle en échec, ont un autre titre."""
    titre = libelles.libelle_incoherence
    message = redaction_incoherences.rediger("contenu_incoherent", _repartition((5, 0, []))).message
    assert message.startswith(
        "Les JEH des phases ne sont pas encore répartis entre les intervenants"
    )
    assert "Saisissez la répartition des JEH" in message

    assert titre("contenu_incoherent", _repartition((5, 0, []), (3, 0, []))) == (
        "JEH à répartir entre les intervenants"
    )
    assert titre("contenu_incoherent", _repartition((5, 0, []), (3, 2, []))) == (
        "JEH mal répartis entre les intervenants"
    )
    assert titre("contenu_incoherent", _repartition((5, 0, ["7"]))) == (
        "JEH mal répartis entre les intervenants"
    )
    avec_total = _repartition((5, 0, []))
    avec_total["controles"].append("total_jeh")
    assert titre("contenu_incoherent", avec_total) == "Contenu de l'étude incohérent"


def test_gen16_le_rattachement_n_est_pas_un_ecart_d_analyse() -> None:
    """PHA-04 ne le compte pas parmi les écarts avec HubSpot : c'est un manque bloquant de
    l'analyse (PHA-10, `test_phasage_resultat.py`), pas un écart."""
    charge = _modele(phases=[_phase(1, 2)], livrables=[{"nom": "A"}]).model_dump(mode="json")

    assert coherence_json.controles_phasage_en_echec(charge, {}, []) == {}


def test_gen16_la_coherence_ne_porte_que_sur_les_phases_facturees() -> None:
    """PHA-04 : 10 JEH facturés à 100 € face à 10 JEH et 1 000 € vendus — l'offerte et
    l'optionnelle n'ouvrent ni écart de JEH ni écart de prix."""
    modele = _modele(
        phases=[_phase(1, 10), _phase(2, 3, offerte=True), _phase(3, 6, optionnelle=True)]
    )
    charge = modele.model_dump(mode="json")
    proprietes = {"nombre_de_jeh": "10", "montant_total_sans_frais": "1000"}

    assert coherence_json.controles_phasage_en_echec(charge, proprietes, []) == {}

    proprietes["nombre_de_jeh"] = "13"
    assert list(coherence_json.controles_phasage_en_echec(charge, proprietes, [])) == ["total_jeh"]


def test_gen16_une_phase_a_0_est_offerte_et_un_prix_vide_n_est_pas_connu() -> None:
    """Une phase à 0 — 0 JEH, ou un prix du JEH nul — est offerte, à 0 JEH ; un prix vide n'est
    pas connu : la phase et le prix total ne le sont pas non plus (GEN-16)."""
    modele = _modele(
        phases=[
            _phase(1, 10),
            _phase(2, 0, prix_jeh=None),
            _phase(3, 2, prix_jeh=0.0),
            _phase(4, 0, offerte=True),
        ]
    )

    assert [phase.prix_phase for phase in modele.phases] == [1000.0, 0.0, 0.0, 0.0]
    assert modele.totaux.prix_total == 1000.0
    assert [phase.offerte for phase in modele.phases] == [False, True, True, True]
    assert [phase.nb_jeh for phase in modele.phases] == [10, 0, 0, 0]

    sans_prix = _modele(phases=[_phase(1, 3, prix_jeh=None)])
    assert (sans_prix.phases[0].prix_phase, sans_prix.totaux.prix_total) == (None, None)

    # Une optionnelle se chiffre : à 0 JEH, elle est refusée.
    erreurs = _refus({"phases": [_phase(1, 0, optionnelle=True)]})
    assert "optionnelle" in erreurs[0]["message"]

    # 0 = offert : une phase à 0 € n'est pas rétribuée, comme une offerte.
    a_zero = _modele(
        phases=[
            _phase(1, 10, intervenants=[{"hubspot_contact_id": "C-2", "nb_jeh": 10}]),
            _phase(2, 4, prix_jeh=0.0, intervenants=[{"hubspot_contact_id": "C-2", "nb_jeh": 4}]),
        ]
    )
    assert [(j.hubspot_contact_id, j.nb_jeh) for j in a_zero.totaux.jeh_par_intervenant] == [
        ("C-2", 10)
    ]

    sans_prix = _modele(phases=[_phase(1, 10), _phase(2, 3, prix_jeh=None)])
    assert sans_prix.phases[1].prix_phase is None
    assert sans_prix.totaux.prix_total is None


def test_gen16_une_phase_a_0_jeh_s_enregistre_sans_incoherence(
    client, entetes_manage, etude_synchronisee, db
) -> None:
    """Une phase à 0 JEH n'est plus interdite : l'édition l'écrit sans ouvrir d'incohérence."""

    def a_zero(payload: dict[str, Any]) -> dict[str, Any]:
        phases = _phases_coherentes()
        phases[1]["nb_jeh"] = 0
        return {**payload, "phases": phases}

    assert _editer(client, entetes_manage, etude_synchronisee.id, a_zero).status_code == 200
    assert incoherences.ouvertes_pour_transaction(db, "DEAL-0421") == []


def test_met20_un_livrable_a_rattacher_ne_refuse_aucune_action(db: Session, make_etude) -> None:
    """MET-10 : seule nature non bloquante (le document orphelin) — ni la génération, ni la
    rétribution, ni le phasage ne sont refusés. Une autre nature ouverte en même temps refuse
    seule."""
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    livrables = Constat(
        nature="livrables_a_rattacher", etude_id=etude.id, details={"controles": []}
    )
    incoherences.synchroniser(
        db,
        hubspot_deal_id="DEAL-0421",
        natures_verifiees=("livrables_a_rattacher",),
        constats=[livrables],
        request=None,
    )

    for action in (
        synchronisation_action.ACTION_GENERATION,
        synchronisation_action.ACTION_RETRIBUTION,
        synchronisation_action.ACTION_FRAIS,
        synchronisation_action.ACTION_PHASAGE,
    ):
        synchronisation_action._refuser_si_incoherente(
            db, etude_id=etude.id, hubspot_deal_id="DEAL-0421", numero="0421", action=action
        )

    phasage = Constat(nature="contenu_incoherent", etude_id=etude.id, details={})
    incoherences.synchroniser(
        db,
        hubspot_deal_id="DEAL-0421",
        natures_verifiees=("contenu_incoherent",),
        constats=[phasage],
        request=None,
    )
    with pytest.raises(AppError) as capture:
        synchronisation_action._refuser_si_incoherente(
            db,
            etude_id=etude.id,
            hubspot_deal_id="DEAL-0421",
            numero="0421",
            action=synchronisation_action.ACTION_GENERATION,
        )
    assert capture.value.details["natures"] == ["contenu_incoherent"]


async def test_gen16_signale_a_l_edition_refuse_la_generation_et_se_leve_au_rattachement(
    client,
    entetes_manage,
    entetes_read,
    requete_carte,
    liaison_carte,
    etude_synchronisee,
    db,
    principal_manage,
) -> None:
    """De bout en bout : l'édition ouvre l'incohérence de phasage, la carte ferme la
    génération, l'action de génération est refusée (MET-10) quand la correction passe, et le
    rattachement la lève."""
    etude = etude_synchronisee
    reponse = _editer(
        client,
        entetes_manage,
        etude.id,
        lambda p: {
            **p,
            "phases": _phases_coherentes(),
            "livrables": [{"nom": "Site"}],
            "elements_client": [{"nom": "Charte"}],
        },
    )
    assert reponse.status_code == 200, reponse.text

    (ouverte,) = incoherences.ouvertes_pour_transaction(db, "DEAL-0421")
    assert ouverte.nature == "contenu_incoherent"
    assert ouverte.details["controles"] == ["livrable_sans_phase", "element_client_sans_phase"]
    carte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id="DEAL-0421", entetes_droits=entetes_read
    )
    (signale,) = carte.json()["incoherences"]
    assert "generation_document" in signale["actions_fermees"]
    assert "correction_generation" not in signale["actions_fermees"]
    assert signale["nature_libelle"] == "Rattachement aux phases incomplet"
    assert signale["reparation_contenu"] == {
        "libelle": "Rattacher aux phases",
        "elements": [{"type": "livrable", "rang": 0}, {"type": "element_client", "rang": 0}],
        "phases": [],
        # Aucun total en écart : rien de HubSpot à reprendre dans les phases.
        "cible": None,
    }
    # La fiche de l'étude, dans l'admin, sert la même correction.
    (dans_l_admin,) = client.get(
        f"/api/v1/incoherences?etude={etude.id}", headers=entetes_manage
    ).json()["items"]
    assert dans_l_admin["reparation_contenu"] == signale["reparation_contenu"]

    with pytest.raises(AppError) as capture:
        await synchronisation_action.resynchroniser_avant(
            db,
            etude_id=etude.id,
            action=synchronisation_action.ACTION_GENERATION,
            principal=principal_manage,
        )
    assert capture.value.details["raison"] == "etude_incoherente"
    # Le refus cite l'incohérence sous le titre de son bandeau, et renvoie à sa consigne.
    assert capture.value.message == (
        f"L'étude {etude.numero} est incohérente avec sa transaction HubSpot (Rattachement aux "
        "phases incomplet) : suivez d'abord sa consigne, puis relancez cette action."
    )
    assert capture.value.details["natures"] == ["contenu_incoherent"]
    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude.id,
        action=synchronisation_action.ACTION_CORRECTION,
        principal=principal_manage,
    )

    def rattacher(payload: dict[str, Any]) -> dict[str, Any]:
        (livrable,) = payload["livrables"]
        (element,) = payload["elements_client"]
        return {
            **payload,
            "livrables": [{**livrable, "phase": 1}],
            "elements_client": [{**element, "phases": [1, 2]}],
        }

    assert _editer(client, entetes_manage, etude.id, rattacher).status_code == 200
    db.expire_all()
    assert incoherences.ouvertes_pour_transaction(db, "DEAL-0421") == []


# --- Extraction du phasage (PHA-02, PHA-06) -------------------------------------------------


def test_pha02_un_resultat_conserve_sans_les_nouveaux_champs_reste_lisible() -> None:
    """Les champs ajoutés ont une valeur par défaut : un résultat rangé avant leur ajout n'est pas
    écarté sans bruit par `resultat_valide`."""
    ancien = extraction_complete()
    for livrable in ancien["livrables"]:
        livrable.pop("phase", None)
    for element in ancien["elements_client"]:
        element.pop("phases", None)

    extraction = analyse_phasage.resultat_valide(
        SimpleNamespace(resultat=ancien, id=1, etude_id=1, source="phasage")
    )

    assert extraction is not None
    assert [(p.offerte, p.optionnelle) for p in extraction.phases] == [(False, False)] * 2
    assert extraction.livrables[0].phase is None
    assert extraction.elements_client[0].phases == []


def test_pha02_les_phases_d_un_element_client_sont_extraites() -> None:
    extraction = ExtractionPhasage.model_validate(extraction_complete())

    assert extraction.elements_client[0].phases == [1]
    assert extraction.manques == []


def test_pha02_offerte_optionnelle_et_phase_ne_sont_jamais_des_manques() -> None:
    fiche = extraction_complete()
    fiche["elements_client"][0]["phases"] = []
    fiche["manques"] = [
        {"champ": "phases[0].offerte", "raison": "Le document ne dit pas si elle est offerte."},
        {"champ": "phases[1].optionnelle", "raison": "Rien n'indique une option."},
        {"champ": "livrables[0].phase", "raison": "Aucune phase ne le cite."},
        {"champ": "elements_client[0].phases", "raison": "Aucune phase ne le cite."},
    ]

    assert ExtractionPhasage.model_validate(fiche).manques == []


def test_pha02_le_schema_demande_les_phases_d_un_element_client_sans_les_exiger() -> None:
    schema = ExtractionPhasage.model_json_schema()
    element = schema["$defs"]["ElementClientExtrait"]

    assert element["properties"]["phases"]["type"] == "array"
    assert "phases" not in element.get("required", [])


def test_pha02_l_extraction_refuse_une_phase_offerte_et_optionnelle() -> None:
    fiche = extraction_complete()
    fiche["phases"][0].update({"offerte": True, "optionnelle": True})

    with pytest.raises(ValueError, match="offerte et optionnelle"):
        ExtractionPhasage.model_validate(fiche)


def test_pha02_un_numero_de_phase_en_double_est_un_manque_et_non_un_refus() -> None:
    """Une réponse facturée n'est pas perdue, ni un résultat stocké relu en échec : la seconde
    phase du numéro est déclarée, à renuméroter avant l'application (GEN-16)."""
    fiche = extraction_complete()
    fiche["phases"][1]["numero"] = fiche["phases"][0]["numero"]

    extraction = ExtractionPhasage.model_validate(fiche)

    assert [(m.champ, m.raison) for m in extraction.manques] == [
        ("phases[1].numero", RAISON_NUMERO_EN_DOUBLE)
    ]


def test_pha06_les_blocs_et_l_apercu_portent_offerte_option_et_phase() -> None:
    fiche = extraction_complete()
    fiche["phases"][0]["offerte"] = True
    extraction = ExtractionPhasage.model_validate(fiche)
    complement = phasage_resultat.Complement(prix_jeh=100.0, intervenants=(), repartition=None)

    blocs = phasage_resultat.blocs_phasage(extraction, complement)
    modele = _modele(**blocs)
    apercu = apercu_carte_out(modele)

    assert [(p["offerte"], p["optionnelle"]) for p in blocs["phases"]] == [
        (True, False),
        (False, False),
    ]
    assert blocs["livrables"][0]["phase"] == 2
    assert apercu.phases[0].offerte is True
    assert apercu.livrables[0].phase == 2
    assert "phase" not in apercu.elements_client[0].model_dump()
    assert blocs["elements_client"][0]["phases"] == [1]
    assert apercu.elements_client[0].phases == [1]
    assert modele.totaux.prix_total == 1200.0  # la phase 1 est offerte


# --- Migration 0058 -------------------------------------------------------------------------

(_CHEMIN_0058,) = (Path(__file__).resolve().parents[1] / "alembic" / "versions").glob("0058_*.py")
M0058 = charger_module(_CHEMIN_0058)


def test_0058_les_phases_gratuites_deviennent_offertes_a_0_jeh_et_les_totaux_suivent() -> None:
    """La migration écrit ce que le schéma calcule : relu, le payload migré ne change plus."""
    repartie = [{"hubspot_contact_id": "C-2", "nb_jeh": 2}]
    ancien = _modele(
        phases=[
            _phase(1, 10, intervenants=[{"hubspot_contact_id": "C-2", "nb_jeh": 10}]),
            _phase(2, 2, intervenants=repartie),
            _phase(3, 1),
            _phase(4, 0),
            _phase(5, 3, optionnelle=True),
        ]
    ).model_dump(mode="json")
    # Écrit sous l'ancienne règle : une offerte à 2 JEH réalisés, une phase facturée à 0 €.
    ancien["phases"][1].update(offerte=True, nb_jeh=2, intervenants=repartie, prix_phase=200.0)
    ancien["phases"][2].update(prix_jeh=0.0, prix_phase=0.0)
    ancien["phases"][3].update(offerte=False)
    ancien["totaux"].update(
        prix_total=1000.0,
        nb_jeh_total=13,
        nb_jeh_factures=11,
        jeh_par_intervenant=[{"hubspot_contact_id": "C-2", "nb_jeh": 10}],
    )

    migre = M0058.normaliser(ancien)

    assert migre is not None
    assert [(p["numero"], p["offerte"], p["nb_jeh"]) for p in migre["phases"]] == [
        (1, False, 10),
        (2, True, 0),
        (3, True, 0),
        (4, True, 0),
        (5, False, 3),
    ]
    assert migre["phases"][1]["intervenants"] == []
    assert (migre["totaux"]["nb_jeh_total"], migre["totaux"]["nb_jeh_factures"]) == (10, 10)
    assert valider_payload(migre).model_dump(mode="json") == migre
    assert M0058.normaliser(migre) is None
