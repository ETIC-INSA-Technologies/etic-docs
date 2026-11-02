"""Montants de l'étude écrits dans HubSpot — seul stockage des montants (§15.39).

Trois gestes écrivent dans la transaction, par un seul calcul : l'application du phasage
(`test_analyse_phasage.py`), la fixation des frais (`test_frais.py`) et l'**alignement des
montants**, correction proposée par la carte quand le phasage ou le montant ne concordent plus
avec HubSpot. Ce module couvre le calcul, les règles effectives des frais et l'alignement.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import EtudeJson, Incoherence
from app.schemas.etude_json import RegleFrais, valider_payload
from app.services import audit, montants_hubspot
from tests.aides import evenements_audit
from tests.conftest import CHEMIN_CARTE_CONTEXTE, CHEMIN_CARTE_CORRIGER
from tests.phasage_exemples import MONTANTS_CONCORDANTS

DEFAUTS = {"frais_gestion": 15.0, "eco_participation": 3.0}
EN_MONTANT = {
    "frais_gestion": RegleFrais(mode="montant"),
    "eco_participation": RegleFrais(mode="montant"),
}
EN_POURCENTAGE = {
    "frais_gestion": RegleFrais(mode="pourcentage", valeur=15),
    "eco_participation": RegleFrais(mode="pourcentage", valeur=3),
}
TRANSACTION_CONCORDANTE = {
    "montant": 13790.0,
    "montant_total_sans_frais": 12300.0,
    "montant_frais_gestion": 1360.0,
    "montant_eco_participation": 130.0,
    "nombre_de_jeh": 30.0,
}


def _payload(
    transaction: dict[str, Any],
    phases: list[dict[str, Any]] | None = None,
    regles: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "schema_version": 6,
        "etude": {
            "numero": "0421",
            "hubspot_deal_id": "DEAL-0421",
            "type_contrat": "CE",
            "titre": "Site",
        },
        "transaction": transaction,
        "phases": phases or [],
    }
    if regles is not None:
        payload["regles_frais"] = regles
    return payload


def _modele(
    transaction: dict[str, Any],
    phases: list[dict[str, Any]] | None = None,
    regles: dict[str, Any] | None = None,
):
    return valider_payload(_payload(transaction, phases, regles))


def _ecriture(modele, regles, *, fixes=None) -> dict[str, float]:
    """Ce que le calcul unique fait écrire."""
    cibles = montants_hubspot.montants_cibles(modele, regles, fixes=fixes)
    return montants_hubspot.proprietes_cibles(cibles)


def _espaces(texte: str | None) -> str | None:
    """Le texte, ses espaces insécables (milliers, devant €) rendus ordinaires."""
    return None if texte is None else texte.replace(" ", " ").replace("\xa0", " ")


def _phases(*jeh: int, prix: float = 410.0) -> list[dict[str, Any]]:
    return [
        {"numero": i + 1, "titre": f"Phase {i + 1}", "nb_jeh": n, "prix_jeh": prix}
        for i, n in enumerate(jeh)
    ]


# --- Règle effective -------------------------------------------------------------------------


def test_sans_regle_une_etude_ancienne_garde_les_frais_de_hubspot() -> None:
    """Un frais que la transaction porte, 0 compris, garde son montant : rien ne change en
    silence ; un frais absent prend le pourcentage par défaut."""
    modele = _modele({"montant_total_sans_frais": 1000.0, "montant_frais_gestion": 0.0})

    regles = montants_hubspot.regles_effectives(modele, DEFAUTS)

    assert regles == {
        "frais_gestion": montants_hubspot.RegleEffective(RegleFrais(mode="montant"), "hubspot"),
        "eco_participation": montants_hubspot.RegleEffective(
            RegleFrais(mode="pourcentage", valeur=3.0), "defaut"
        ),
    }


def test_une_regle_enregistree_l_emporte_sur_la_transaction() -> None:
    modele = _modele(
        {"montant_frais_gestion": 500.0, "montant_eco_participation": 130.0},
        regles={
            "frais_gestion": {"mode": "pourcentage", "valeur": 10},
            "eco_participation": {"mode": "montant"},
        },
    )

    regles = montants_hubspot.regles_effectives(modele, DEFAUTS)

    assert regles["frais_gestion"] == montants_hubspot.RegleEffective(
        RegleFrais(mode="pourcentage", valeur=10), "enregistree"
    )
    assert regles["eco_participation"] == montants_hubspot.RegleEffective(
        RegleFrais(mode="montant"), "enregistree"
    )


def test_une_regle_en_montant_sans_frais_dans_hubspot_prend_le_defaut() -> None:
    """Le frais vidé à la main dans HubSpot : la règle « montant » n'a rien à écrire, le frais
    retombe sur le pourcentage par défaut — sinon le montant total ne serait plus réécrit, et
    le `montant_incoherent` ouvert, irréparable par l'alignement."""
    modele = _modele(
        {"montant_total_sans_frais": 1000.0, "montant_frais_gestion": 100.0},
        regles={"frais_gestion": {"mode": "montant"}, "eco_participation": {"mode": "montant"}},
    )

    regles = montants_hubspot.regles_effectives(modele, DEFAUTS)

    assert regles["frais_gestion"].provenance == "enregistree"
    assert regles["eco_participation"] == montants_hubspot.RegleEffective(
        RegleFrais(mode="pourcentage", valeur=3.0), "defaut"
    )
    ecriture = _ecriture(modele, {cle: effective.regle for cle, effective in regles.items()})
    # (1 000 + 100) / 0,97 = 1 134,02 € : 34,02 € d'éco-participation.
    assert ecriture == {"frais_de_gestion": 100.0, "eco_participation": 34.02, "amount": 1134.02}


@pytest.mark.parametrize(
    "regle", [{"mode": "pourcentage"}, {"mode": "montant", "valeur": 10}, {"mode": "taux"}]
)
def test_une_regle_porte_un_pourcentage_jamais_un_montant(regle) -> None:
    with pytest.raises(Exception, match="JSON d'étude est invalide"):
        _modele({}, regles={"frais_gestion": regle, "eco_participation": {"mode": "montant"}})


# --- Le calcul unique ------------------------------------------------------------------------


def test_une_etude_neuve_recoit_phasage_frais_par_defaut_et_montant() -> None:
    """Le montant total sans frais est le prix des phases facturées ; les frais suivent les
    défauts (15 % et 3 % du montant total, frais compris) ; le montant est la somme."""
    modele = _modele({}, _phases(10, 20))

    regles = montants_hubspot.regles_effectives(modele, DEFAUTS)

    ecriture = _ecriture(modele, {cle: effective.regle for cle, effective in regles.items()})

    # 12 300 / 0,82 = 15 000 € : 2 250 € et 450 €.
    assert ecriture == {
        "montant_total_sans_frais": 12300.0,
        "nombre_de_jeh": 30,
        "frais_de_gestion": 2250.0,
        "eco_participation": 450.0,
        "amount": 15000.0,
    }


def test_des_frais_en_montant_restent_ceux_de_hubspot() -> None:
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20, 5))

    ecriture = _ecriture(modele, EN_MONTANT)

    assert ecriture == {
        "montant_total_sans_frais": 14350.0,
        "nombre_de_jeh": 35,
        "frais_de_gestion": 1360.0,
        "eco_participation": 130.0,
        "amount": 15840.0,
    }


def test_sans_phases_le_montant_total_sans_frais_est_celui_de_hubspot() -> None:
    """Rien n'est écrit du prix ni des JEH : ils ne viennent pas du phasage."""
    modele = _modele({"montant_total_sans_frais": 1000.0})

    ecriture = _ecriture(modele, EN_POURCENTAGE)

    assert ecriture == {"frais_de_gestion": 182.93, "eco_participation": 36.59, "amount": 1219.52}


def test_les_montants_saisis_remplacent_ceux_de_hubspot() -> None:
    """La fixation des frais écrit le montant qu'elle vient de saisir."""
    modele = _modele({"montant_total_sans_frais": 1000.0, "montant_frais_gestion": 50.0})

    ecriture = _ecriture(
        modele, EN_MONTANT, fixes={"frais_gestion": 100.0, "eco_participation": 5.0}
    )

    assert ecriture == {"frais_de_gestion": 100.0, "eco_participation": 5.0, "amount": 1105.0}


def test_sans_base_rien_n_est_invente() -> None:
    """Ni phases ni montant total sans frais : un pourcentage n'a pas de base, et le montant
    n'est pas touché ; un frais en montant que HubSpot ne porte pas ne s'écrit pas."""
    modele = _modele({"montant_frais_gestion": 100.0})

    ecriture = _ecriture(
        modele,
        {
            "frais_gestion": RegleFrais(mode="montant"),
            "eco_participation": RegleFrais(mode="pourcentage", valeur=3),
        },
    )

    assert ecriture == {"frais_de_gestion": 100.0}


# --- L'écart : ce qui change dans HubSpot ----------------------------------------------------

#: La transaction concordante, telle que HubSpot la sert.
PROPRIETES_CONCORDANTES = {
    "amount": "13790",
    "montant_total_sans_frais": "12300",
    "frais_de_gestion": "1360",
    "eco_participation": "130",
    "nombre_de_jeh": "30",
}


def test_l_ecart_reporte_prix_jeh_et_montant_du_phasage() -> None:
    """Les frais en montant, que HubSpot porte déjà, n'en font pas partie."""
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20, 5))

    ecart = montants_hubspot.ecart(_ecriture(modele, EN_MONTANT), PROPRIETES_CONCORDANTES)

    assert ecart == {"montant_total_sans_frais": 14350.0, "nombre_de_jeh": 35, "amount": 15840.0}


def test_l_ecart_recalcule_les_frais_en_pourcentage_sur_le_nouveau_total() -> None:
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20, 5))

    ecart = montants_hubspot.ecart(_ecriture(modele, EN_POURCENTAGE), PROPRIETES_CONCORDANTES)

    # 14 350 / 0,82 = 17 500 € : 2 625 € et 525 €.
    assert ecart == {
        "montant_total_sans_frais": 14350.0,
        "nombre_de_jeh": 35,
        "frais_de_gestion": 2625.0,
        "eco_participation": 525.0,
        "amount": 17500.0,
    }


def test_un_nombre_de_jeh_que_hubspot_ne_porte_pas_fait_partie_de_l_ecart() -> None:
    """L'alignement écrit ce qu'écrit l'application : les JEH absents de HubSpot compris."""
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20))
    sans_jeh = {k: v for k, v in PROPRIETES_CONCORDANTES.items() if k != "nombre_de_jeh"}

    assert montants_hubspot.ecart(_ecriture(modele, EN_MONTANT), sans_jeh) == {"nombre_de_jeh": 30}


# --- Les textes ------------------------------------------------------------------------------


def _incoherence(nature: str, controles: dict[str, Any]) -> Incoherence:
    return Incoherence(
        nature=nature,
        hubspot_deal_id="DEAL-0421",
        details={"numero": "0421", "controles": list(controles), "valeurs": controles},
    )


def _ligne(transaction, phases, regles) -> EtudeJson:
    return EtudeJson(payload=_payload(transaction, phases, regles), schema_version=6)


REGLES_EN_POURCENTAGE = {
    "frais_gestion": {"mode": "pourcentage", "valeur": 15},
    "eco_participation": {"mode": "pourcentage", "valeur": 3},
}
REGLES_EN_MONTANT = {
    "frais_gestion": {"mode": "montant"},
    "eco_participation": {"mode": "montant"},
}


def test_le_libelle_dit_tout_ce_qui_part_dans_hubspot(db: Session) -> None:
    phasage = _incoherence(
        "phasage_incoherent",
        {
            "total_jeh": {"etic_docs": 35, "hubspot": 30.0},
            "prix_total": {"etic_docs": 14350.0, "hubspot": 12300.0},
        },
    )
    ligne = _ligne(TRANSACTION_CONCORDANTE, _phases(10, 20, 5), REGLES_EN_POURCENTAGE)

    libelle = montants_hubspot.libelle_alignement(db, ligne, [phasage])

    assert _espaces(libelle) == (
        "Écrire dans HubSpot : montant total sans frais 14 350,00 €, nombre de JEH 35, "
        "frais de gestion 2 625,00 €, éco-participation 525,00 €, montant total 17 500,00 € ; "
        "lignes de la transaction : 5 créées"
    )


def test_le_libelle_ne_cite_pas_des_jeh_inchanges(db: Session) -> None:
    """Le JSON reflète les JEH de HubSpot : égaux à ceux du phasage, ils ne sont pas cités."""
    montant = _incoherence("montant_incoherent", {"montant_transaction": {}})
    ligne = _ligne(
        {**TRANSACTION_CONCORDANTE, "montant_total_sans_frais": 12300.0, "montant": 14000.0},
        _phases(10, 20),
        REGLES_EN_MONTANT,
    )

    libelle = montants_hubspot.libelle_alignement(db, ligne, [montant])

    assert _espaces(libelle) == (
        "Écrire dans HubSpot : montant total 13 790,00 € ; lignes de la transaction : 4 créées"
    )


def test_le_libelle_cite_les_jeh_qui_partiront_sans_ecart_consigne(db: Session) -> None:
    """Un `montant_incoherent` seul ne consigne pas les JEH : le reflet les donne, et des JEH
    différents du phasage, que l'alignement écrira, sont annoncés."""
    montant = _incoherence("montant_incoherent", {"montant_transaction": {}})
    ligne = _ligne(
        {**TRANSACTION_CONCORDANTE, "montant": 14000.0, "nombre_de_jeh": 28.0},
        _phases(10, 20),
        REGLES_EN_MONTANT,
    )

    libelle = montants_hubspot.libelle_alignement(db, ligne, [montant])

    assert _espaces(libelle) == (
        "Écrire dans HubSpot : nombre de JEH 30, montant total 13 790,00 € ; "
        "lignes de la transaction : 4 créées"
    )


def test_un_json_sans_reflet_des_jeh_les_annonce(db: Session) -> None:
    """Un JSON écrit avant que le reflet ne porte les JEH : ils sont annoncés — au pire à tort,
    jamais tus —, jusqu'à la resynchronisation suivante."""
    montant = _incoherence("montant_incoherent", {"montant_transaction": {}})
    sans_jeh = {k: v for k, v in TRANSACTION_CONCORDANTE.items() if k != "nombre_de_jeh"}
    ligne = _ligne({**sans_jeh, "montant": 14000.0}, _phases(10, 20), REGLES_EN_MONTANT)

    libelle = montants_hubspot.libelle_alignement(db, ligne, [montant])

    assert _espaces(libelle) == (
        "Écrire dans HubSpot : nombre de JEH 30, montant total 13 790,00 € ; "
        "lignes de la transaction : 4 créées"
    )


def test_un_phasage_incoherent_pour_un_intervenant_ne_propose_rien(db: Session) -> None:
    """Réécrire un montant ne règle ni un intervenant non associé ni une répartition."""
    phasage = _incoherence(
        "phasage_incoherent", {"intervenant_non_associe": {"etic_docs": ["7"], "hubspot": None}}
    )
    ligne = _ligne(TRANSACTION_CONCORDANTE, _phases(10, 20, 5), REGLES_EN_MONTANT)

    assert montants_hubspot.libelle_alignement(db, ligne, [phasage]) is None


def test_l_apercu_du_phasage_annonce_ce_qui_change_dans_hubspot() -> None:
    """Les frais en montant, inchangés, ne sont pas annoncés."""
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20, 5))

    message = montants_hubspot.message_montants(modele, EN_MONTANT)

    assert _espaces(message) == (
        "Écrit aussi dans HubSpot : montant total sans frais 14 350,00 €, nombre de JEH 35, "
        "montant total 15 840,00 € ; lignes de la transaction : 5 créées."
    )


def test_l_apercu_du_phasage_n_annonce_pas_des_jeh_inchanges() -> None:
    """30 JEH dans le phasage comme dans HubSpot : seuls le prix et le montant changent, et le
    texte est exactement l'écart que l'écriture enverra."""
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20, prix=420.0))

    message = montants_hubspot.message_montants(modele, EN_MONTANT)

    assert _espaces(message) == (
        "Écrit aussi dans HubSpot : montant total sans frais 12 600,00 €, "
        "montant total 14 090,00 € ; lignes de la transaction : 4 créées."
    )
    ecrites = montants_hubspot.ecart(_ecriture(modele, EN_MONTANT), PROPRIETES_CONCORDANTES)
    assert set(ecrites) == {"montant_total_sans_frais", "amount"}


# --- De bout en bout, par la carte -----------------------------------------------------------


@pytest.fixture
def etude_en_ecart(
    client,
    entetes_manage,
    make_etude,
    transaction_hubspot_modifiable,
    contacts_hubspot,
    liaison_carte,
):
    """Une étude dont on a ajouté une phase de 5 JEH dans ETIC Docs : HubSpot vend encore
    30 JEH pour 12 300 €. Rend l'étude et les écritures reçues par HubSpot."""
    contacts_hubspot()
    ecritures = transaction_hubspot_modifiable({**MONTANTS_CONCORDANTS, "nombre_de_jeh": "30"})
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    lu = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage).json()
    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        headers=entetes_manage,
        json={
            "payload": {**lu["payload"], "phases": _phases(10, 20, 5)},
            "confirmation": True,
            "updated_at_lu": lu["updated_at"],
        },
    )
    assert reponse.status_code == 200, reponse.text
    return etude, ecritures


def _ouvertes(db: Session) -> set[str]:
    db.expire_all()
    return {i.nature for i in db.query(Incoherence).filter(Incoherence.levee_at.is_(None))}


def test_la_carte_reporte_le_phasage_dans_hubspot_et_leve_l_incoherence(
    requete_carte, entetes_write, etude_en_ecart, db: Session
) -> None:
    """Une étude ancienne : ses frais, portés par HubSpot, ne bougent pas."""
    etude, ecritures = etude_en_ecart
    assert _ouvertes(db) == {"phasage_incoherent"}
    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    assert _espaces(contexte["correction"]["libelle"]) == (
        "Écrire dans HubSpot : montant total sans frais 14 350,00 €, nombre de JEH 35, "
        "montant total 15 840,00 € ; lignes de la transaction : 5 créées"
    )

    reponse = requete_carte(
        CHEMIN_CARTE_CORRIGER,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert ecritures == [
        {"montant_total_sans_frais": "14350", "nombre_de_jeh": "35", "amount": "15840"}
    ]
    assert _ouvertes(db) == set()
    assert reponse.json()["correction"] is None
    # Deux entrées : les lignes, validées dès leur écriture, puis les montants.
    lignes, montants = evenements_audit(db, action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS)
    assert len(lignes.details["lignes"]["creees"]) == 5
    assert montants.details["hubspot_avant"] == {
        "nombre_de_jeh": 30.0,
        "montant_total_sans_frais": 12300.0,
        "amount": 13790.0,
    }


def test_un_montant_faux_dans_hubspot_se_recalcule_depuis_la_carte(
    requete_carte,
    entetes_write,
    make_etude,
    transaction_hubspot_modifiable,
    contacts_hubspot,
    liaison_carte,
    db: Session,
) -> None:
    contacts_hubspot()
    ecritures = transaction_hubspot_modifiable({**MONTANTS_CONCORDANTS, "amount": "14000"})
    etude = make_etude(numero="0421", hubspot_deal_id="DEAL-0421")
    requete_carte(
        "/api/v1/carte/resynchroniser",
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )
    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()
    # Sans phase, pas de ligne à tenir (§15.41) : seul le montant part.
    assert _espaces(contexte["correction"]["libelle"]) == (
        "Écrire dans HubSpot : montant total 13 790,00 €"
    )

    reponse = requete_carte(
        CHEMIN_CARTE_CORRIGER,
        corps={"hubspot_deal_id": etude.hubspot_deal_id},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert ecritures == [{"amount": "13790"}]
    assert _ouvertes(db) == set()
