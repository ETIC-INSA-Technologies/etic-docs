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

from app.integrations.base import IntegrationError
from app.models import EtudeJson, Incoherence
from app.schemas.etude_json import RegleFrais, valider_payload
from app.services import audit, coherence_json, montants_hubspot, redaction_incoherences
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
        "schema_version": 7,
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
    return EtudeJson(payload=_payload(transaction, phases, regles), schema_version=7)


REGLES_EN_POURCENTAGE = {
    "frais_gestion": {"mode": "pourcentage", "valeur": 15},
    "eco_participation": {"mode": "pourcentage", "valeur": 3},
}
REGLES_EN_MONTANT = {
    "frais_gestion": {"mode": "montant"},
    "eco_participation": {"mode": "montant"},
}


def _detail(db: Session, ligne: EtudeJson, *ouvertes: Incoherence) -> str | None:
    """Le détail que `proposer_correction` rédige : sur les incohérences réparées seules."""
    reparees = montants_hubspot.incoherences_reparees(ouvertes)
    return montants_hubspot.detail_alignement(db, ligne, reparees)


def test_le_detail_dit_tout_ce_qui_part_dans_hubspot(db: Session) -> None:
    phasage = _incoherence(
        "contenu_incoherent",
        {
            "total_jeh": {"etic_docs": 35, "hubspot": 30.0},
            "prix_total": {"etic_docs": 14350.0, "hubspot": 12300.0},
        },
    )
    ligne = _ligne(TRANSACTION_CONCORDANTE, _phases(10, 20, 5), REGLES_EN_POURCENTAGE)

    detail = _detail(db, ligne, phasage)

    assert _espaces(detail) == (
        "Sera écrit dans HubSpot : montant total sans frais 12 300 € → 14 350 €, "
        "nombre de JEH 30 → 35, frais de gestion 1 360 € → 2 625 €, "
        "éco-participation 130 € → 525 €, montant total 13 790 € → 17 500 € ; "
        "lignes de la transaction : 5 créées."
    )


def test_le_detail_ne_cite_pas_des_jeh_inchanges(db: Session) -> None:
    """Le JSON reflète les JEH de HubSpot : égaux à ceux du phasage, ils ne sont pas cités."""
    montant = _incoherence("montant_incoherent", {"montant_transaction": {}})
    ligne = _ligne(
        {**TRANSACTION_CONCORDANTE, "montant_total_sans_frais": 12300.0, "montant": 14000.0},
        _phases(10, 20),
        REGLES_EN_MONTANT,
    )

    detail = _detail(db, ligne, montant)

    assert _espaces(detail) == (
        "Sera écrit dans HubSpot : montant total 14 000 € → 13 790 € ; "
        "lignes de la transaction : 4 créées."
    )


def test_le_detail_cite_les_jeh_qui_partiront_sans_ecart_consigne(db: Session) -> None:
    """Un `montant_incoherent` seul ne consigne pas les JEH : le reflet les donne, et des JEH
    différents du phasage, que l'alignement écrira, sont annoncés."""
    montant = _incoherence("montant_incoherent", {"montant_transaction": {}})
    ligne = _ligne(
        {**TRANSACTION_CONCORDANTE, "montant": 14000.0, "nombre_de_jeh": 28.0},
        _phases(10, 20),
        REGLES_EN_MONTANT,
    )

    detail = _detail(db, ligne, montant)

    assert _espaces(detail) == (
        "Sera écrit dans HubSpot : nombre de JEH 28 → 30, montant total 14 000 € → 13 790 € ; "
        "lignes de la transaction : 4 créées."
    )


def test_un_json_sans_reflet_des_jeh_les_annonce(db: Session) -> None:
    """Un JSON écrit avant que le reflet ne porte les JEH : ils sont annoncés — au pire à tort,
    jamais tus —, jusqu'à la resynchronisation suivante."""
    montant = _incoherence("montant_incoherent", {"montant_transaction": {}})
    sans_jeh = {k: v for k, v in TRANSACTION_CONCORDANTE.items() if k != "nombre_de_jeh"}
    ligne = _ligne({**sans_jeh, "montant": 14000.0}, _phases(10, 20), REGLES_EN_MONTANT)

    detail = _detail(db, ligne, montant)

    assert _espaces(detail) == (
        "Sera écrit dans HubSpot : nombre de JEH non renseigné → 30, "
        "montant total 14 000 € → 13 790 € ; lignes de la transaction : 4 créées."
    )


def test_un_contenu_incoherent_pour_un_intervenant_ne_propose_rien(db: Session) -> None:
    """Réécrire un montant ne règle ni un intervenant non associé ni une répartition."""
    phasage = _incoherence(
        "contenu_incoherent", {"intervenant_non_associe": {"etic_docs": ["7"], "hubspot": None}}
    )
    ligne = _ligne(TRANSACTION_CONCORDANTE, _phases(10, 20, 5), REGLES_EN_MONTANT)

    assert _detail(db, ligne, phasage) is None


def test_l_apercu_du_phasage_annonce_ce_qui_change_dans_hubspot() -> None:
    """Les frais en montant, inchangés, ne sont pas annoncés."""
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20, 5))

    message = montants_hubspot.message_montants(_annoncer(modele, EN_MONTANT))

    assert _espaces(message) == (
        "Écrit aussi dans HubSpot : montant total sans frais 14 350 €, nombre de JEH 35, "
        "montant total 15 840 € ; lignes de la transaction : 5 créées."
    )


def test_l_apercu_du_phasage_n_annonce_pas_des_jeh_inchanges() -> None:
    """30 JEH dans le phasage comme dans HubSpot : seuls le prix et le montant changent, et le
    texte est exactement l'écart que l'écriture enverra."""
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20, prix=420.0))

    message = montants_hubspot.message_montants(_annoncer(modele, EN_MONTANT))

    assert _espaces(message) == (
        "Écrit aussi dans HubSpot : montant total sans frais 12 600 €, "
        "montant total 14 090 € ; lignes de la transaction : 4 créées."
    )
    ecrites = montants_hubspot.ecart(_ecriture(modele, EN_MONTANT), PROPRIETES_CONCORDANTES)
    assert set(ecrites) == {"montant_total_sans_frais", "amount"}


def test_pha09_la_garantie_du_document_s_annonce_a_part_des_montants() -> None:
    """La garantie qu'un document écrit fait partie de l'écart, contre son reflet dans le JSON,
    mais pas du message des montants : l'aperçu la marque seule d'un « ! »."""
    modele = _modele({**TRANSACTION_CONCORDANTE, "garantie_mois": 1.0}, _phases(10, 20))

    annonce = _annoncer(modele, EN_MONTANT, document={"garantie": 3})

    assert annonce.changees["garantie"] == 3
    assert "garantie" not in (montants_hubspot.message_montants(annonce) or "")
    assert montants_hubspot.rediger_valeur("garantie", 1.0) == "1 mois"
    assert montants_hubspot.rediger_valeur("garantie", 1.5) == "1,5 mois"
    inchangee = _annoncer(modele, EN_MONTANT, document={"garantie": 1})
    assert "garantie" not in inchangee.changees


def _annoncer(modele, regles, *, document=None) -> montants_hubspot.Annonce:
    """L'annonce de la cible que l'application écrirait (`cible`, puis `annoncer`)."""
    return montants_hubspot.annoncer(
        modele, montants_hubspot.cible(modele, regles, document=document)
    )


def test_une_cible_sans_montant_n_annonce_que_ses_proprietes() -> None:
    """La cible d'un document sans montant — une convention cadre (§5.6) — n'annonce que ses
    propriétés : ni montant, ni ligne, même quand le JSON en porte que le phasage écrirait."""
    modele = _modele(TRANSACTION_CONCORDANTE, _phases(10, 20, 5))

    annonce = montants_hubspot.annoncer(
        modele, montants_hubspot.cible_du_document({"date_signature": "2027-01-15"})
    )

    assert annonce.montants is None
    assert annonce.changees == {"date_signature": "2027-01-15"}
    assert annonce.plan.vide
    assert montants_hubspot.message_montants(annonce) is None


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


@pytest.mark.parametrize("surface", ["carte", "admin"])
def test_la_correction_reporte_le_phasage_dans_hubspot_et_leve_l_incoherence(
    client, entetes_manage, requete_carte, entetes_write, etude_en_ecart, surface, db: Session
) -> None:
    """Une étude ancienne : ses frais, portés par HubSpot, ne bougent pas.

    Proposée et appliquée depuis la carte ou depuis l'admin (ADM-06) : même libellé, mêmes
    écritures dans HubSpot, même audit."""
    etude, ecritures = etude_en_ecart
    assert _ouvertes(db) == {"contenu_incoherent"}
    detail_attendu = (
        "Sera écrit dans HubSpot : montant total sans frais 12 300 € → 14 350 €, "
        "nombre de JEH 30 → 35, montant total 13 790 € → 15 840 € ; "
        "lignes de la transaction : 5 créées."
    )
    chemin_admin = f"/api/v1/etudes/{etude.id}"
    if surface == "carte":
        contexte = requete_carte(
            CHEMIN_CARTE_CONTEXTE,
            hubspot_deal_id=etude.hubspot_deal_id,
            entetes_droits=entetes_write,
        ).json()
        (proposee,) = contexte["corrections"]
        assert proposee["action"] == "aligner_montants"
        assert proposee["libelle"] == "Écrire dans HubSpot"
        assert _espaces(proposee["detail"]) == detail_attendu
        reponse = requete_carte(
            CHEMIN_CARTE_CORRIGER,
            corps={"hubspot_deal_id": etude.hubspot_deal_id, "action": "aligner_montants"},
            entetes_droits=entetes_write,
        )
    else:
        (proposee,) = client.get(f"{chemin_admin}/corrections", headers=entetes_manage).json()
        assert proposee["hubspot_deal_id"] == etude.hubspot_deal_id
        assert proposee["libelle"] == "Écrire dans HubSpot"
        assert _espaces(proposee["detail"]) == detail_attendu
        (phasage,) = db.query(Incoherence.id).filter(Incoherence.levee_at.is_(None)).all()
        assert proposee["action"] == "aligner_montants"
        assert proposee["action_libelle"] == "Aligner les montants"
        assert proposee["incoherences_levees"] == [phasage.id]
        reponse = client.post(
            f"{chemin_admin}/corriger",
            json={"hubspot_deal_id": etude.hubspot_deal_id, "action": "aligner_montants"},
            headers=entetes_manage,
        )

    assert reponse.status_code == 200, reponse.text
    assert ecritures == [
        {"montant_total_sans_frais": "14350", "nombre_de_jeh": "35", "amount": "15840"}
    ]
    assert _ouvertes(db) == set()
    if surface == "carte":
        assert reponse.json()["corrections"] == []
    assert client.get(f"{chemin_admin}/corrections", headers=entetes_manage).json() == []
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
    (proposee,) = contexte["corrections"]
    assert (proposee["action"], proposee["libelle"]) == ("aligner_montants", "Écrire dans HubSpot")
    assert _espaces(proposee["detail"]) == (
        "Sera écrit dans HubSpot : montant total 14 000 € → 13 790 €."
    )

    reponse = requete_carte(
        CHEMIN_CARTE_CORRIGER,
        corps={"hubspot_deal_id": etude.hubspot_deal_id, "action": "aligner_montants"},
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert ecritures == [{"amount": "13790"}]
    assert _ouvertes(db) == set()


def test_un_ecart_de_totaux_se_corrige_dans_un_sens_ou_dans_l_autre(
    requete_carte, entetes_write, etude_en_ecart
) -> None:
    """Phases à 35 JEH et 14 350 €, HubSpot à 30 JEH et 12 300 € : les phases partent dans
    HubSpot (« Écrire dans HubSpot »), ou HubSpot se reprend dans les phases — le bouton du
    contenu ouvre les phases avec les totaux de HubSpot à atteindre."""
    etude, ecritures = etude_en_ecart

    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=etude.hubspot_deal_id, entetes_droits=entetes_write
    ).json()

    (phasage,) = contexte["incoherences"]
    assert phasage["nature_libelle"] == "Nombre de JEH et prix des phases différents de HubSpot"
    reparation = phasage["reparation_contenu"]
    assert _espaces(reparation.pop("cible")) == (
        "HubSpot : 30 JEH facturés et 12 300 € sans frais."
    )
    assert reparation == {
        "libelle": "Reprendre HubSpot dans les phases",
        "elements": [{"type": "phase", "rang": None}],
        "phases": [],
    }
    assert _espaces(phasage["message"]) == (
        "Le nombre de JEH facturés des phases diffère de la propriété « Nombre de JEH » de la "
        "transaction. Le prix des phases facturées diffère de la propriété « Montant total sans "
        "frais » de la transaction. "
        "Si les phases sont justes, réécrivez « Nombre de JEH » et « Montant total sans frais » "
        "de la transaction depuis la carte (« Écrire dans HubSpot »). Si HubSpot est juste, "
        "reprenez ses totaux dans les phases : « Reprendre HubSpot dans les phases » sur la "
        "carte ou dans l'admin."
    )
    # L'identité concorde : l'autre sens reste proposé.
    assert [(c["action"], c["libelle"]) for c in contexte["corrections"]] == [
        ("aligner_montants", "Écrire dans HubSpot")
    ]
    assert ecritures == []


# --- Remise en état d'une écriture interrompue ----------------------------------------------


def _annulation(appels: list[str], reste: str, *, echoue: bool = False) -> Any:
    """Une annulation qui note son passage — et échoue, si `echoue`."""

    async def defaire() -> None:
        appels.append(reste)
        if echoue:
            raise IntegrationError("hubspot", "forbidden", "Refusé.", 403)

    return montants_hubspot._Annulation(reste, [reste], defaire)


async def test_une_ecriture_interrompue_se_defait_de_la_derniere_a_la_premiere() -> None:
    appels: list[str] = []
    pile = [
        _annulation(appels, "lignes_creees"),
        _annulation(appels, "lignes_modifiees"),
        _annulation(appels, "proprietes"),
    ]

    restes = await montants_hubspot._defaire(pile)

    assert restes == {}
    assert appels == ["proprietes", "lignes_modifiees", "lignes_creees"]


async def test_une_annulation_refusee_n_empeche_pas_les_suivantes() -> None:
    """Chaque annulation est tentée : celles que HubSpot refuse restent, nommées."""
    appels: list[str] = []
    pile = [
        _annulation(appels, "lignes_creees", echoue=True),
        _annulation(appels, "proprietes", echoue=True),
        _annulation(appels, "lignes_modifiees"),
    ]

    restes = await montants_hubspot._defaire(pile)

    assert appels == ["lignes_modifiees", "proprietes", "lignes_creees"]
    assert restes == {"proprietes": ["proprietes"], "lignes_creees": ["lignes_creees"]}


DELAI = IntegrationError("hubspot", "timeout", "Délai dépassé.")
REFUS_400 = IntegrationError("hubspot", "bad_request", "Refusé.", 400)


class _HubSpotFactice:
    """Un HubSpot en mémoire : ses lignes (identifiant → propriétés), les appels reçus, et des
    pannes programmées par méthode. Un refus (`4xx`) n'applique rien ; toute autre panne est
    levée **après** l'effet — la réponse perdue d'un appel qui a abouti."""

    def __init__(self, lignes: dict[str, dict[str, str]] | None = None) -> None:
        self.lignes = {i: dict(p) for i, p in (lignes or {}).items()}
        self.proprietes: dict[str, str] = {}
        self.appels: list[str] = []
        self.pannes: dict[str, list[Exception | None]] = {}
        self._creees = 0

    def _panne(self, methode: str) -> Exception | None:
        file = self.pannes.get(methode)
        return file.pop(0) if file else None

    async def _effet(self, methode: str, effet: Any) -> None:
        panne = self._panne(methode)
        if panne is not None and montants_hubspot._refusee(panne):
            raise panne
        effet()
        if panne is not None:
            raise panne

    async def transaction(self, deal_id: str, **_options: Any) -> dict[str, Any]:
        return {"id": deal_id, "properties": dict(self.proprietes)}

    async def lignes_transaction(self, _deal_id: str) -> list[dict[str, Any]]:
        if (panne := self._panne("lire")) is not None:
            raise panne
        return [{"id": i, "properties": dict(p)} for i, p in self.lignes.items()]

    async def creer_ligne(self, _deal_id: str, proprietes: dict[str, str]) -> str:
        self.appels.append(f"creer:{proprietes['name']}")
        identifiant = f"N{self._creees + 1}"

        def creer() -> None:
            self._creees += 1
            self.lignes[identifiant] = dict(proprietes)

        await self._effet("creer", creer)
        return identifiant

    async def modifier_lignes(self, _deal_id: str, modifier: dict[str, dict[str, str]]) -> None:
        self.appels.append(f"modifier:{','.join(sorted(modifier))}")

        def modifier_() -> None:
            for identifiant, proprietes in modifier.items():
                self.lignes[identifiant].update(proprietes)

        await self._effet("modifier", modifier_)

    async def modifier_transaction(self, _deal_id: str, proprietes: dict[str, str]) -> None:
        self.appels.append("transaction")
        await self._effet("transaction", lambda: self.proprietes.update(proprietes))

    async def supprimer_lignes(self, _deal_id: str, identifiants: list[str]) -> None:
        self.appels.append(f"supprimer:{','.join(sorted(identifiants))}")

        def supprimer() -> None:
            for identifiant in identifiants:
                self.lignes.pop(identifiant, None)

        await self._effet("supprimer", supprimer)


def _phase(numero: int) -> Any:
    from app.services import lignes_hubspot

    return lignes_hubspot.LigneCible(lignes_hubspot.NATURE_PHASE, numero, {"nom": f"P{numero}"})


async def _envoyer(
    monkeypatch, client: _HubSpotFactice, plan: Any, *, valider: Any = None
) -> tuple[Any, list[tuple[str, int]]]:
    """`_envoyer` sur `client`, avec `plan` pour plan des lignes ; rend son issue et le journal
    d'audit — chaque entrée avec le nombre d'appels HubSpot déjà faits."""
    from app.services import lignes_hubspot

    monkeypatch.setattr(lignes_hubspot, "planifier", lambda *_: plan)
    journal: list[tuple[str, int]] = []

    async def journaliser(ecrit: Any) -> None:
        journal.append((next(iter(ecrit)), len(client.appels)))

    async def valider_() -> None:
        client.appels.append("valider")
        if valider is not None:
            raise valider

    ecrite = await montants_hubspot._envoyer(
        client,  # type: ignore[arg-type]
        "D1",
        montants_hubspot.Cible(proprietes={}, lignes=[]),
        journaliser=journaliser,
        valider=valider_,
        journaliser_sans_changement=False,
        contexte={},
    )
    return ecrite, journal


async def _envoyer_dates(
    client: _HubSpotFactice, dates: dict[str, str], *, valider: Any = None
) -> Any:
    """`_envoyer` d'une cible sans montant ni ligne, avec des dates (PHA-09)."""

    async def journaliser(_ecrit: Any) -> None:
        return None

    async def valider_() -> None:
        client.appels.append("valider")
        if valider is not None:
            raise valider

    return await montants_hubspot._envoyer(
        client,  # type: ignore[arg-type]
        "D1",
        montants_hubspot.Cible(proprietes=dict(dates), lignes=[]),
        journaliser=journaliser,
        valider=valider_,
        journaliser_sans_changement=False,
        contexte={},
    )


async def test_pha09_les_dates_partent_avec_les_montants_et_sont_defaites_avec_eux() -> None:
    """PHA-09 : la date de fin que le document écrit part dans l'écriture des montants ; la
    base qui refuse ensuite le geste fait défaire HubSpot — la date y reprend sa valeur."""
    client = _HubSpotFactice()
    client.proprietes = {"date_de_fin": "2027-02-28", "date_signature": "2026-11-02"}

    with pytest.raises(montants_hubspot._Interrompue):
        await _envoyer_dates(
            client,
            {"date_de_fin": "2027-03-31", "date_signature": "2026-11-02"},
            valider=RuntimeError("base indisponible"),
        )

    assert client.appels == ["transaction", "valider", "transaction"]
    assert client.proprietes["date_de_fin"] == "2027-02-28"


async def test_pha09_une_date_que_hubspot_porte_deja_ne_part_pas() -> None:
    client = _HubSpotFactice()
    client.proprietes = {"date_de_fin": "2027-03-31"}

    ecrite = await _envoyer_dates(client, {"date_de_fin": "2027-03-31"})

    assert ecrite is None
    assert client.appels == ["valider"]


async def test_l_audit_part_avant_la_premiere_ecriture(monkeypatch) -> None:
    """L'audit est envoyé à la base avant tout appel qui écrit : une base qui le refuse n'a
    rien laissé écrire dans HubSpot."""
    from app.services.lignes_hubspot import PlanLignes

    client = _HubSpotFactice()

    ecrite, journal = await _envoyer(monkeypatch, client, PlanLignes(creer=[_phase(1)]))

    assert journal == [("lignes", 0)]
    assert client.appels == ["creer:P1", "valider"]
    assert ecrite.liaisons == {1: "N1"}


async def test_une_creation_sans_reponse_est_relue_et_defaite(monkeypatch) -> None:
    """Délai dépassé sur la deuxième création, que HubSpot a pourtant faite : la relecture la
    retrouve, et les deux lignes sont défaites — rien ne reste, et c'est vérifié."""
    from app.services.lignes_hubspot import PlanLignes

    client = _HubSpotFactice({"A1": {"name": "Ancienne"}})
    client.pannes["creer"] = [None, DELAI]

    with pytest.raises(montants_hubspot._Interrompue) as capture:
        await _envoyer(monkeypatch, client, PlanLignes(creer=[_phase(1), _phase(2)]))

    assert capture.value.restes == {}
    assert client.lignes == {"A1": {"name": "Ancienne"}}
    assert client.appels[-1] == "supprimer:N1,N2"


async def test_une_creation_que_la_relecture_ne_tranche_pas_est_dite(monkeypatch) -> None:
    """Délai dépassé sur une création, puis la relecture échoue : la ligne a pu être créée —
    les restes le disent, et le refus ne prétend pas que rien n'a été modifié."""
    from app.services.lignes_hubspot import PlanLignes

    client = _HubSpotFactice()
    client.pannes["creer"] = [DELAI]
    client.pannes["lire"] = [None, DELAI]

    with pytest.raises(montants_hubspot._Interrompue) as capture:
        await _envoyer(monkeypatch, client, PlanLignes(creer=[_phase(1)]))

    panne = capture.value
    assert panne.restes == {"lignes_peut_etre_creees": ["P1"]}
    message = montants_hubspot._refus(panne.erreur, etape=panne.etape, defaite=not panne.restes)
    assert "Rien n'a été modifié" not in message.message
    assert "défaite, ou vérifiée" in message.message


async def test_un_lot_refuse_ne_defait_que_les_lots_acceptes(monkeypatch) -> None:
    """Deux lots de modifications, le second refusé : seul le premier, accepté, est défait."""
    from app.integrations import hubspot
    from app.services.lignes_hubspot import PlanLignes

    monkeypatch.setattr(hubspot, "_TAILLE_LOT_OBJETS", 1)
    client = _HubSpotFactice({"L1": {"name": "A"}, "L2": {"name": "B"}})
    client.pannes["modifier"] = [None, REFUS_400]
    plan = PlanLignes(modifier={"L1": {"nom": "A2"}, "L2": {"nom": "B2"}})

    with pytest.raises(montants_hubspot._Interrompue) as capture:
        await _envoyer(monkeypatch, client, plan)

    assert capture.value.restes == {}
    assert client.appels == ["modifier:L1", "modifier:L2", "modifier:L1"]
    assert client.lignes == {"L1": {"name": "A"}, "L2": {"name": "B"}}


async def test_une_validation_en_echec_defait_hubspot(monkeypatch) -> None:
    """La base refuse de valider le geste une fois HubSpot écrit : HubSpot est défait, et la
    panne remonte telle quelle."""
    from app.services.lignes_hubspot import PlanLignes

    client = _HubSpotFactice()
    panne_base = RuntimeError("base indisponible")

    with pytest.raises(montants_hubspot._Interrompue) as capture:
        await _envoyer(monkeypatch, client, PlanLignes(creer=[_phase(1)]), valider=panne_base)

    assert capture.value.erreur is panne_base
    assert capture.value.etape == montants_hubspot.ETAPE_VALIDATION
    assert capture.value.restes == {}
    assert client.lignes == {}


async def test_les_lignes_en_trop_sont_supprimees_apres_la_validation(monkeypatch) -> None:
    """La suppression, qui ne se défait pas, suit la validation : une panne y laisse
    l'ancienne ligne, sans défaire la nouvelle — la transaction n'est jamais vidée."""
    from app.services.lignes_hubspot import PlanLignes

    client = _HubSpotFactice({"V1": {"name": "Héritée"}})
    client.pannes["supprimer"] = [IntegrationError("hubspot", "http_503", "Panne.", 503)]
    plan = PlanLignes(creer=[_phase(1)], supprimer=["V1"])

    ecrite, _journal = await _envoyer(monkeypatch, client, plan)

    assert client.appels == ["creer:P1", "valider", "supprimer:V1"]
    assert ecrite.non_supprimees == ("V1",)
    assert set(client.lignes) == {"N1"}  # l'effet de la suppression, lui, a eu lieu


@pytest.mark.parametrize(
    ("statut", "cause"),
    [
        (401, "(statut 401), sans en donner le motif"),
        (403, "(statut 403), sans en donner le motif"),
        (404, "(statut 404), sans en donner le motif"),
        (429, "(statut 429), sans en donner le motif"),
        (400, "sans en donner le motif"),
        (503, "indisponible"),
        (None, "indisponible"),
    ],
)
def test_le_refus_dit_sa_cause(statut, cause) -> None:
    erreur = IntegrationError("hubspot", "x", "Refusé.", statut)

    refus = montants_hubspot._refus(erreur, etape=montants_hubspot.ETAPE_LIGNES, defaite=True)

    assert cause in refus.message
    assert "Rien n'a été modifié dans HubSpot" in refus.message


def test_un_refus_cite_le_detail_et_la_reference_de_hubspot() -> None:
    """Le message général d'un refus ne nomme pas le champ : ceux de `errors[]` le disent, et
    `correlationId` est la référence à donner au support de HubSpot."""
    from app.integrations.base import SERVICE_HUBSPOT, lire_enveloppe_erreur

    code, message, details = lire_enveloppe_erreur(
        {
            "status": "error",
            "message": "Batch input failed",
            "errors": [
                {"message": "Property values were not valid", "code": "INVALID_INTEGER"},
                {"message": "Batch input failed"},
            ],
            "category": "VALIDATION_ERROR",
            "correlationId": "a43683b0",
        },
        SERVICE_HUBSPOT,
    )

    assert code is None
    assert message == "Batch input failed ; Property values were not valid"
    assert details == {"category": "VALIDATION_ERROR", "correlationId": "a43683b0"}


def test_des_errors_hors_liste_n_empechent_pas_de_lire_le_message() -> None:
    from app.integrations.base import SERVICE_HUBSPOT, lire_enveloppe_erreur

    _, message, _ = lire_enveloppe_erreur(
        {"status": "error", "message": "Refusé", "errors": {"x": 1}}, SERVICE_HUBSPOT
    )

    assert message == "Refusé"


def test_un_429_de_hubspot_dit_sa_limite() -> None:
    from app.integrations.base import SERVICE_HUBSPOT, lire_enveloppe_erreur

    _, message, details = lire_enveloppe_erreur(
        {
            "status": "error",
            "message": "You have reached your daily limit.",
            "errorType": "RATE_LIMIT",
            "policyName": "DAILY",
        },
        SERVICE_HUBSPOT,
    )

    assert message == "You have reached your daily limit."
    assert details == {"errorType": "RATE_LIMIT", "policyName": "DAILY"}


def test_un_refus_cite_le_motif_de_hubspot_sans_le_supposer() -> None:
    erreur = IntegrationError(
        "hubspot", "bad_request", "Refusé.", 400, motif="Property values were not valid"
    )

    refus = montants_hubspot._refus(erreur, etape=montants_hubspot.ETAPE_LIGNES, defaite=True)

    assert "« Property values were not valid »" in refus.message
    assert "valeur envoyée" not in refus.message
    assert refus.details["motif_service"] == "Property values were not valid"


# --- §15.37 : vérification des montants impossible ------------------------------------------

_TOUS_MONTANTS = {
    "montant": 1219.51,
    "montant_total_sans_frais": 1000.0,
    "montant_frais_gestion": 182.93,
    "montant_eco_participation": 36.58,
    "nombre_de_jeh": 3,
}


@pytest.mark.parametrize(
    ("payload", "manques", "message"),
    [
        (
            {"etude": {"type_contrat": "CE"}, "transaction": {}},
            [
                "montant",
                "montant_total_sans_frais",
                "montant_frais_gestion",
                "montant_eco_participation",
            ],
            "Vérification des montants impossible : montant total, montant total sans frais, "
            "frais de gestion et éco-participation non renseignés dans HubSpot.",
        ),
        ({"etude": {"type_contrat": "CC"}, "transaction": {}}, [], None),
        (
            {
                "etude": {"type_contrat": "BC"},
                "transaction": {**_TOUS_MONTANTS, "montant_eco_participation": None},
            },
            ["montant_eco_participation"],
            "Vérification des montants impossible : éco-participation non renseignée dans HubSpot.",
        ),
        (
            {
                "etude": {"type_contrat": "CE"},
                "transaction": {**_TOUS_MONTANTS, "nombre_de_jeh": None},
                "phases": [{"numero": 1}, {"numero": 2, "optionnelle": True}],
                "lignes": [],
            },
            ["nombre_de_jeh", "lignes"],
            "Vérification des montants impossible : nombre de JEH et lignes de la transaction non "
            "renseignés dans HubSpot.",
        ),
        (
            # Des phases, toutes optionnelles : le total des JEH leur est comparé, pas de ligne.
            {
                "etude": {"type_contrat": "CE"},
                "transaction": {**_TOUS_MONTANTS, "nombre_de_jeh": None},
                "phases": [{"numero": 1, "optionnelle": True}],
            },
            ["nombre_de_jeh"],
            "Vérification des montants impossible : nombre de JEH non renseigné dans HubSpot.",
        ),
        (
            {
                "etude": {"type_contrat": "CE"},
                "transaction": _TOUS_MONTANTS,
                "phases": [{"numero": 1}],
                "lignes": [{"id": "L1"}],
            },
            [],
            None,
        ),
    ],
    ids=[
        "ce-sans-montant",
        "cc",
        "bc-sans-eco",
        "phases-sans-jeh-ni-ligne",
        "phases-optionnelles-sans-jeh",
        "complet",
    ],
)
def test_15_37_ce_qui_manque_aux_controles_des_montants(payload, manques, message) -> None:
    """Ce que HubSpot ne renseigne pas et qu'un contrôle compare : les quatre montants, pour une
    étude à phases le nombre de JEH, et à phases vendues les lignes. Rien pour une convention
    cadre."""
    assert coherence_json.montants_non_renseignes(payload) == manques
    verification = redaction_incoherences.verification_montants(manques)
    assert (verification and verification.message) == message
