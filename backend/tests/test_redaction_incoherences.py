"""Rédaction des incohérences et des écarts d'analyse : côte à côte seulement ce qui se compare
(ETIC Docs / HubSpot), le reste en phrases, puis quoi faire."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.typographie import INSECABLE, montant_ecran
from app.integrations.hubspot import ContactAssocie
from app.services import montants_hubspot
from app.services.coherence_json import constat_montant, controles_phasage_en_echec
from app.services.redaction_incoherences import (
    CorrectionContenu,
    RedactionEcart,
    issues_analyse,
    rediger,
    rediger_ecart,
    rediger_prix_jeh_defaut,
    type_ecrivable,
)


@pytest.mark.parametrize(
    ("phases", "cible"),
    [([2], "à la phase 2"), ([2, 3], "aux phases 2 et 3"), ([1, 2, 4], "aux phases 1, 2 et 4")],
)
def test_le_prix_par_defaut_se_dit_avec_son_montant_et_ses_phases(phases, cible) -> None:
    """PHA-04 : l'avertissement nomme le prix appliqué et les phases qui l'ont reçu."""
    assert rediger_prix_jeh_defaut(450.0, phases) == (
        f"Prix du JEH par défaut ({montant_ecran(450)}) appliqué {cible}, dont le phasage ne "
        "donne pas le prix."
    )


def correction_contenu(nature: str, details: dict[str, Any]) -> CorrectionContenu | None:
    """Le bouton de la correction du contenu que la rédaction sert avec son message."""
    return rediger(nature, details).correction


def _lignes(nature: str, details: dict[str, Any], **kwargs: Any) -> list[tuple[str, str, str]]:
    return [
        (ligne.libelle, ligne.etic_docs, ligne.hubspot)
        for ligne in rediger(nature, details, **kwargs).comparaison
    ]


def test_type_contradictoire_montre_les_deux_types() -> None:
    details = {"type_en_base": "CE", "type_hubspot": "CC", "dealname": "4117 - Leobotics"}

    assert _lignes("type_contradictoire", details) == [
        ("Type de contrat", "Convention d'étude", "Convention cadre")
    ]
    assert rediger("type_contradictoire", details).message == (
        "Si HubSpot est juste, alignez l'étude depuis la carte HubSpot ; sinon, corrigez le "
        "type de contrat dans HubSpot."
    )


@pytest.mark.parametrize(
    ("nature", "details", "attendu"),
    [
        (
            "type_contradictoire",
            {"type_en_base": "CE", "type_hubspot": None, "raison": "invalid_contract_type"},
            [("Type de contrat", "Convention d'étude", "Non renseigné")],
        ),
        (
            "type_contradictoire",
            {
                "type_en_base": "CE",
                "type_hubspot": "BC",
                "raison": "contract_type_mismatch",
                "dealname": "4117 - Leobotics",
            },
            [("Type de contrat", "Convention d'étude", "Bon de commande")],
        ),
        (
            "numero_divergent",
            {"numero_en_base": "4117", "numero_derive": "4118", "dealname": "4118 - X"},
            [("Identifiant", "4117", "4118")],
        ),
        (
            "numero_divergent",
            {"numero_en_base": "4117", "raison": "invalid_deal_name", "dealname": "Leobotics"},
            [("Identifiant", "4117", "Illisible dans le nom")],
        ),
        (
            "identifiant_en_double",
            {"numero": "4117", "dealname": "4117 - Y", "hubspot_deal_id_detenteur": "123"},
            [("Identifiant 4117", "Étude de la transaction 123", "Revendiqué par « 4117 - Y »")],
        ),
        (
            "transaction_introuvable",
            {"numero": "4117", "raison": "fusionnee", "hubspot_deal_id_survivant": "789"},
            [("Transaction", "DEAL-1", "Fusionnée dans 789")],
        ),
        (
            "json_divergent",
            {
                "champs": ["dates.signature", "personnes.clients"],
                "valeurs": {
                    "dates.signature": {"etic_docs": "2026-02-02", "hubspot": None},
                    "personnes.clients": {"etic_docs": ["1"], "hubspot": ["2"]},
                },
            },
            [
                ("Date de signature", "02/02/2026", "Non renseigné"),
                ("Clients", "1 contact", "1 contact (pas les mêmes)"),
            ],
        ),
        (
            "contenu_incoherent",
            {
                "controles": ["total_jeh", "intervenant_non_associe"],
                "valeurs": {
                    "total_jeh": {"etic_docs": 12, "hubspot": 13.0},
                    "intervenant_non_associe": {"etic_docs": ["7", "8"], "hubspot": None},
                },
            },
            [("Nombre total de JEH", "12", "13")],
        ),
    ],
)
def test_chaque_nature_se_lit_cote_a_cote(
    nature: str, details: dict[str, Any], attendu: list[tuple[str, str, str]]
) -> None:
    """Seules les vraies paires se mettent côte à côte : aucune ligne n'a un tiret d'un côté."""
    assert _lignes(nature, details, hubspot_deal_id="DEAL-1") == attendu
    assert rediger(nature, details).message


def test_le_nom_de_la_transaction_se_cite_dans_la_consigne() -> None:
    """Le nom n'a pas de contrepartie dans ETIC Docs : il se lit dans la phrase, pas dans une
    ligne avec un tiret en face."""
    illisible = {"numero_en_base": "4117", "raison": "invalid_deal_name", "dealname": "Leobotics"}
    contradictoire = {
        "type_en_base": "CE",
        "type_hubspot": "BC",
        "raison": "contract_type_mismatch",
        "dealname": "4117 - Leobotics",
    }

    assert rediger("numero_divergent", illisible).message.startswith(
        "Le nom de la transaction « Leobotics » doit commencer par l'identifiant"
    )
    assert rediger("type_contradictoire", contradictoire).message == (
        "Le type de contrat de la transaction ne correspond pas à la forme de son nom "
        "« 4117 - Leobotics » : corrigez l'un ou l'autre dans HubSpot."
    )


def test_un_type_que_le_nom_permet_propose_aussi_de_l_ecrire_dans_hubspot() -> None:
    """« 4117 - EDF » en CE dérive l'étude 4117 : HubSpot peut recevoir son type."""
    details = {
        "type_en_base": "CE",
        "type_hubspot": "CC",
        "dealname": "4117 - EDF",
        "numero_en_base": "4117",
    }

    assert rediger("type_contradictoire", details).message == (
        "Si HubSpot est juste, alignez l'étude depuis la carte HubSpot. Si c'est ETIC Docs qui "
        "est juste, écrivez « Convention d'étude » dans HubSpot : « Écrire dans HubSpot »."
    )
    # Même nom, mais l'étude est un BC : « 4117 - EDF » n'est pas un nom de BC.
    bon_de_commande = {**details, "type_en_base": "BC", "numero_en_base": "41171"}
    assert "Écrire dans HubSpot" not in rediger("type_contradictoire", bon_de_commande).message


@pytest.mark.parametrize(
    ("details", "ecrivable"),
    [
        ({"dealname": "4117 - EDF", "type_en_base": "CE", "numero_en_base": "4117"}, True),
        ({"dealname": "4117 - BC 1 - X", "type_en_base": "BC", "numero_en_base": "41171"}, True),
        # Le nom avec ce type dérive un autre identifiant.
        ({"dealname": "4118 - EDF", "type_en_base": "CE", "numero_en_base": "4117"}, False),
        ({"dealname": "4117 - EDF", "type_en_base": "BC", "numero_en_base": "41171"}, False),
        ({"dealname": None, "type_en_base": "CE", "numero_en_base": "4117"}, False),
    ],
)
def test_le_type_n_est_ecrivable_que_si_le_nom_derive_l_etude(
    details: dict[str, Any], ecrivable: bool
) -> None:
    assert type_ecrivable(details) is ecrivable


def test_des_dates_corrigees_dans_le_json_se_reportent_dans_hubspot() -> None:
    details = {
        "champs": ["dates.signature", "transaction.garantie_mois"],
        "valeurs": {
            "dates.signature": {"etic_docs": "2027-01-20", "hubspot": "2027-01-15"},
            "transaction.garantie_mois": {"etic_docs": 6, "hubspot": 3},
        },
    }

    assert rediger("json_divergent", details).message == (
        "Si HubSpot est juste, reprenez ses valeurs : « Rafraîchir la synchro » sur la carte, "
        "« Synchroniser » dans l'admin. Si c'est ETIC Docs qui est juste (date de signature et "
        "durée de la garantie), écrivez ses valeurs dans HubSpot : « Écrire dans HubSpot »."
    )


def test_un_nombre_de_jeh_corrige_dans_le_json_renvoie_aux_phases() -> None:
    """Le nombre de JEH ne s'écrit pas depuis le JSON : il vient des phases (§15.39)."""
    details = {
        "champs": ["transaction.nombre_de_jeh"],
        "valeurs": {"transaction.nombre_de_jeh": {"etic_docs": 12, "hubspot": 13}},
    }

    message = rediger("json_divergent", details).message

    assert "Écrire dans HubSpot" not in message
    assert "ils viennent des phases" in message


def test_le_contenu_incoherent_dit_les_contacts_et_nomme_les_proprietes() -> None:
    details = {
        "controles": ["total_jeh", "intervenant_non_associe"],
        "valeurs": {
            "total_jeh": {"etic_docs": 12, "hubspot": 13.0},
            "intervenant_non_associe": {"etic_docs": ["7", "8"], "hubspot": None},
        },
    }

    # Associer les contacts dans HubSpot ne lève l'incohérence qu'à la resynchronisation, que la
    # consigne nomme ; s'ils n'interviennent pas, la correction du contenu les retire. Le total
    # se corrige dans un sens ou dans l'autre ; un seul bouton du contenu, nommé pour les deux.
    assert rediger("contenu_incoherent", details).message == (
        "Le nombre de JEH facturés des phases diffère de la propriété « Nombre de JEH » de la "
        "transaction. 2 contacts cités dans les phases ne sont pas associés à la transaction. "
        "Si les phases sont justes, réécrivez « Nombre de JEH » de la transaction depuis la "
        "carte (« Écrire dans HubSpot »). Associez à la transaction les "
        "contacts cités dans les phases, avec le libellé « Intervenant.e », puis "
        "resynchronisez (« Rafraîchir la synchro » sur la carte, « Synchroniser » dans "
        "l'admin). S'ils n'interviennent pas, enregistrez la répartition des JEH, "
        "qui ne cite que les intervenants de la transaction : « Corriger le contenu » sur la "
        "carte ou dans l'admin, « Corriger » dans la fenêtre de génération. Si HubSpot est "
        "juste, ce bouton reprend aussi ses totaux dans les phases."
    )
    reparation = correction_contenu("contenu_incoherent", details)
    assert reparation == CorrectionContenu(
        "Corriger le contenu", [("phase", None)], [], f"HubSpot : 13{INSECABLE}JEH facturés."
    )


def test_un_contact_non_associe_seul_se_dit_au_singulier() -> None:
    details = {
        "controles": ["intervenant_non_associe"],
        "valeurs": {"intervenant_non_associe": {"etic_docs": ["7"], "hubspot": None}},
    }

    assert rediger("contenu_incoherent", details).message.endswith(
        "S'il n'intervient pas, enregistrez la répartition des JEH, qui ne cite que les "
        "intervenants de la transaction : « Corriger la répartition des JEH » sur la carte ou "
        "dans l'admin, « Corriger » dans la fenêtre de génération."
    )


def test_un_total_et_un_rattachement_ouvrent_les_phases_en_un_seul_bouton() -> None:
    """« Rattacher aux phases » n'ouvrait pas les phases : reprendre le total de HubSpot les y
    ajoute, et le bouton prend le nom de la correction du contenu tout entière."""
    details = {
        "controles": ["total_jeh", "livrable_sans_phase"],
        "valeurs": {
            "total_jeh": {"etic_docs": 12, "hubspot": 13.0},
            "livrable_sans_phase": {"livrables": [{"nom": "Site", "position": 1}]},
        },
    }

    assert rediger("contenu_incoherent", details).message == (
        "Le nombre de JEH facturés des phases diffère de la propriété « Nombre de JEH » de la "
        "transaction. Le livrable L1 « Site » n'est rattaché à aucune phase de l'étude. Si les "
        "phases sont "
        "justes, réécrivez « Nombre de JEH » de la transaction depuis la carte (« Écrire dans "
        "HubSpot »). Rattachez-le à une phase : « Corriger le contenu » sur la carte ou dans "
        "l'admin, « Corriger » dans la fenêtre de génération. Si HubSpot est juste, ce bouton "
        "reprend aussi ses totaux dans les phases."
    )
    assert correction_contenu("contenu_incoherent", details) == CorrectionContenu(
        "Corriger le contenu",
        [("phase", None), ("livrable", 0)],
        [],
        f"HubSpot : 13{INSECABLE}JEH facturés.",
    )


def test_un_episode_sans_controles_ne_renvoie_pas_a_la_repartition() -> None:
    """Rien ne dit où est l'écart : la consigne reste générale plutôt que fausse."""
    assert rediger("contenu_incoherent", {}).message == (
        "Corrigez la transaction dans HubSpot, puis resynchronisez (« Rafraîchir la synchro » "
        "sur la carte, « Synchroniser » dans l'admin), ou corrigez les phases "
        "depuis l'onglet « Contenu » de la carte."
    )
    assert correction_contenu("contenu_incoherent", {}) is None


@pytest.mark.parametrize(
    ("nature", "controles", "attendu"),
    [
        ("json_divergent", [], True),
        ("montant_incoherent", [], False),
        ("contenu_incoherent", ["intervenant_non_associe"], True),
        ("contenu_incoherent", ["total_jeh", "repartition_jeh_phase"], False),
        ("contenu_incoherent", [], True),
        ("contenu_incoherent", ["repartition_jeh_phase"], False),
        ("contenu_incoherent", ["livrable_sans_phase"], False),
        ("numero_divergent", [], False),
    ],
)
def test_seule_une_incoherence_que_hubspot_leve_propose_la_synchronisation(
    nature: str, controles: list[str], attendu: bool
) -> None:
    """Le bouton suit la consigne : proposé quand elle demande de synchroniser. Une répartition
    ou un rattachement ne se règlent pas dans HubSpot, un total ou un montant se réécrivent
    depuis la carte (« Écrire dans HubSpot ») ; l'identité se revérifie à l'ouverture."""
    assert rediger(nature, {"controles": controles}).resynchronisable is attendu


def test_un_json_divergent_nomme_les_boutons_de_la_resynchronisation() -> None:
    """Corrigé dans HubSpot ou non, l'écart ne se lève qu'en resynchronisant : la consigne
    nomme le bouton tel qu'il s'affiche."""
    assert rediger("json_divergent", {"champs": []}).message == (
        "Si HubSpot est juste, reprenez ses valeurs : « Rafraîchir la synchro » sur la carte, "
        "« Synchroniser » dans l'admin. Sinon, corrigez la transaction dans "
        "HubSpot, puis faites de même."
    )
    assert correction_contenu("json_divergent", {"champs": []}) is None


_MONTANT_FACE_AUX_LIGNES: dict[str, Any] = {
    "controles": ["montant_lignes"],
    "valeurs": {"montant_lignes": {"hubspot": 13670.0, "etic_docs": 109970.0}},
}


def test_un_montant_sur_une_etude_a_phases_propose_les_deux_sens() -> None:
    """Sur une étude à phases, rien ne dit qui a raison : des phases reprises de lignes de
    l'ancien outil (prix d'une phase entière en prix unitaire) sont fausses et le montant juste.
    La consigne fait relire les phases, puis les reporter dans HubSpot ou les corriger, avec
    leur bouton ; les frais en dernier."""
    details = {**_MONTANT_FACE_AUX_LIGNES, "avec_phases": True}

    redaction = rediger("montant_incoherent", details)

    assert redaction.message == (
        f"Le montant total ({montant_ecran(13670)}) ne vaut pas la somme de ses lignes "
        f"({montant_ecran(109970)}). Si les phases de l'onglet « Contenu » sont justes, "
        "reportez-les dans HubSpot depuis la carte (« Écrire dans HubSpot »), qui réécrit les "
        "lignes et le montant. Sinon, corrigez-les (nombre et prix des JEH) : « Corriger le "
        "contenu » sur la carte ou dans l'admin. Si ce sont les frais, refixez-les dans "
        "l'onglet « Trésorerie », qui écrit le montant avec eux."
    )
    assert redaction.correction == CorrectionContenu("Corriger le contenu", [("phase", None)], [])


def test_un_montant_consigne_sans_valeurs_propose_aussi_les_phases() -> None:
    """Le bouton suit l'étude, pas les valeurs consignées : un épisode sans elles le reçoit."""
    assert correction_contenu(
        "montant_incoherent", {"controles": [], "avec_phases": True}
    ) == CorrectionContenu("Corriger le contenu", [("phase", None)], [])


@pytest.mark.parametrize(("phases", "attendu"), [([{"numero": 1, "nb_jeh": 3}], True), ([], False)])
def test_le_constat_d_un_montant_dit_si_l_etude_a_des_phases(
    phases: list[dict[str, Any]], attendu: bool
) -> None:
    """Le constat consigne `avec_phases`, que la consigne lit : 14 000 € face à 13 790 €."""
    payload = {
        "etude": {"type_contrat": "CE"},
        "transaction": {
            "montant": 14000.0,
            "montant_total_sans_frais": 12300.0,
            "montant_frais_gestion": 1360.0,
            "montant_eco_participation": 130.0,
        },
        "phases": phases,
    }

    constat = constat_montant(payload, etude=SimpleNamespace(id=1, numero="0421"))

    assert constat is not None
    assert constat.details["avec_phases"] is attendu


@pytest.mark.parametrize("avec_phases", [False, None])
def test_un_montant_sans_phases_ne_propose_pas_la_correction_du_contenu(
    avec_phases: bool | None,
) -> None:
    """Sans phases — ou consigné avant que les détails ne le disent —, la correction du contenu
    n'a rien à corriger : le montant ou les frais."""
    details = dict(_MONTANT_FACE_AUX_LIGNES)
    if avec_phases is not None:
        details["avec_phases"] = avec_phases

    redaction = rediger("montant_incoherent", details)

    assert redaction.correction is None
    assert "Corriger le contenu" not in redaction.message
    assert redaction.message.endswith(
        "refixez les frais de l'étude dans l'onglet « Trésorerie », qui écrit le montant avec eux."
    )


def test_la_garantie_se_compare_en_mois_comme_l_apercu_l_annonce() -> None:
    """La durée de la garantie s'écrit comme à l'aperçu de l'analyse qui l'écrit dans HubSpot
    (`montants_hubspot.rediger_valeur`) : « 3 mois », une décimale que seul HubSpot porte
    gardée telle quelle."""
    details = {
        "champs": ["transaction.garantie_mois"],
        "valeurs": {"transaction.garantie_mois": {"etic_docs": 3, "hubspot": 1.5}},
    }

    [(_, etic_docs, hubspot)] = _lignes("json_divergent", details, hubspot_deal_id="DEAL-1")

    assert (etic_docs, hubspot) == ("3 mois", "1,5 mois")
    assert montants_hubspot.rediger_valeur("garantie", 3) == etic_docs
    assert montants_hubspot.rediger_valeur("garantie", 1.5) == hubspot


def test_un_episode_consigne_sans_valeurs_ne_les_invente_pas() -> None:
    """Un écart de JSON consigné sans ses valeurs nomme le champ, sans rien affirmer."""
    redaction = rediger("json_divergent", {"champs": ["transaction.montant"]})

    assert redaction.comparaison == []
    assert redaction.message.startswith("Diffère aussi de HubSpot : Montant total.")


# --- Répartition des JEH d'une phase (§5.6, 2026-10-04) -----------------------------------

#: Transaction sans propriété à comparer, un seul intervenant associé : seule la répartition
#: peut échouer.
INTERVENANT = [ContactAssocie(contact_id="C-2", libelles=("Intervenant.e",))]


def _phase(numero: int, nb_jeh: int, *repartition: tuple[str, int]) -> dict[str, Any]:
    return {
        "numero": numero,
        "nb_jeh": nb_jeh,
        "intervenants": [{"hubspot_contact_id": c, "nb_jeh": jeh} for c, jeh in repartition],
    }


def test_la_repartition_est_un_controle_de_phasage_que_l_analyse_lit_tel_quel() -> None:
    """La même règle sert à l'analyse (PHA-04 : l'écart la met en attente) et au JSON persisté
    (MET-17) : `controles_phasage_en_echec` est leur source commune. Les valeurs ont la forme
    des écarts que l'admin et la carte affichent : une phrase par phase côté ETIC Docs, et une
    chaîne côté HubSpot — `None` s'y lirait « aucun contact ne correspond »."""
    payload = {
        "phases": [
            _phase(1, 8, ("C-2", 8)),
            _phase(2, 10, ("C-2", 4)),
            _phase(3, 6, ("C-2", 3), ("C-2", 3)),
            _phase(4, 5),
        ]
    }

    echecs = controles_phasage_en_echec(payload, {}, INTERVENANT)

    assert list(echecs) == ["repartition_jeh_phase"]
    assert echecs["repartition_jeh_phase"]["etic_docs"] == [
        "Phase 2 : 4 JEH répartis sur 10",
        "Phase 3 : intervenant cité plusieurs fois",
    ]
    assert echecs["repartition_jeh_phase"]["hubspot"] == "—"


def test_la_repartition_se_dit_une_phrase_par_phase_sans_renvoyer_a_hubspot() -> None:
    payload = {"phases": [_phase(1, 10, ("C-2", 4)), _phase(2, 6, ("C-2", 3), ("C-2", 3))]}
    details = {
        "controles": ["repartition_jeh_phase"],
        "valeurs": controles_phasage_en_echec(payload, {}, INTERVENANT),
    }

    redaction = rediger("contenu_incoherent", details)

    assert redaction.comparaison == []
    assert redaction.message == (
        "Dans chaque phase, les JEH des intervenants doivent faire exactement les JEH de la "
        "phase, et chaque intervenant n'y figure qu'une fois. "
        "Phase 1 : 4 JEH répartis sur 10. Phase 2 : intervenant cité plusieurs fois. "
        "Reprenez la répartition des JEH : « Corriger la répartition des JEH » sur la carte ou "
        "dans l'admin, « Corriger » dans la fenêtre de génération."
    )
    reparation = correction_contenu("contenu_incoherent", details)
    assert reparation is not None
    # Les deux phases à reprendre, l'intervenant cité deux fois compris : l'éditeur ne le voit
    # pas, l'incohérence le lui dit.
    assert (reparation.libelle, reparation.elements, reparation.phases) == (
        "Corriger la répartition des JEH",
        [("phase", None)],
        [1, 2],
    )


def test_avec_un_autre_controle_la_consigne_renvoie_aussi_a_hubspot() -> None:
    """HubSpot pour le total, la correction du contenu pour la répartition : corriger l'un ne
    répare pas l'autre, la consigne dit les deux."""
    details = {
        "controles": ["total_jeh", "repartition_jeh_phase"],
        "valeurs": {"total_jeh": {"etic_docs": 12, "hubspot": 13.0}},
    }

    assert _lignes("contenu_incoherent", details) == [("Nombre total de JEH", "12", "13")]
    assert rediger("contenu_incoherent", details).message == (
        "Le nombre de JEH facturés des phases diffère de la propriété « Nombre de JEH » de la "
        "transaction. Dans chaque phase, les JEH des intervenants doivent faire exactement les "
        "JEH de la phase, et chaque intervenant n'y figure qu'une fois. "
        "Si les phases sont justes, réécrivez "
        "« Nombre de JEH » de la transaction depuis la carte (« Écrire dans HubSpot »). "
        "Reprenez la répartition des JEH : « Corriger le contenu » sur la carte ou dans "
        "l'admin, « Corriger » dans la fenêtre de génération. Si HubSpot est juste, ce bouton "
        "reprend aussi ses totaux dans les phases."
    )


def test_un_total_seul_propose_de_reprendre_hubspot_dans_les_phases() -> None:
    """Les deux sens : les phases partent dans HubSpot, ou HubSpot se reprend dans les phases
    — un bouton qui les ouvre, avec les totaux de HubSpot à atteindre."""
    details = {
        "controles": ["total_jeh", "prix_total"],
        "valeurs": {
            "total_jeh": {"etic_docs": 12, "hubspot": 13.0},
            "prix_total": {"etic_docs": 4000, "hubspot": 4200.0},
        },
    }

    assert rediger("contenu_incoherent", details).message == (
        "Le nombre de JEH facturés des phases diffère de la propriété « Nombre de JEH » de la "
        "transaction. Le prix des phases facturées diffère de la propriété « Montant total sans "
        "frais » de la transaction. "
        "Si les phases sont justes, réécrivez « Nombre de JEH » et « Montant total sans "
        "frais » de la transaction depuis la carte (« Écrire dans HubSpot »). Si HubSpot est "
        "juste, reprenez ses totaux dans les phases : « Reprendre HubSpot dans les phases » "
        "sur la carte ou dans l'admin."
    )
    assert correction_contenu("contenu_incoherent", details) == CorrectionContenu(
        "Reprendre HubSpot dans les phases",
        [("phase", None)],
        [],
        f"HubSpot : 13{INSECABLE}JEH facturés et {montant_ecran(4200)} sans frais.",
    )


def test_un_total_consigne_sans_valeurs_n_invente_pas_de_cible() -> None:
    reparation = correction_contenu("contenu_incoherent", {"controles": ["total_jeh"]})

    assert reparation == CorrectionContenu(
        "Reprendre HubSpot dans les phases", [("phase", None)], [], None
    )


def test_la_repartition_et_le_rattachement_ouvrent_tout_le_contenu() -> None:
    details = {
        "controles": ["repartition_jeh_phase", "livrable_sans_phase"],
        "valeurs": {"livrable_sans_phase": {"livrables": [{"nom": "Site", "position": 2}]}},
    }

    assert rediger("contenu_incoherent", details).message.endswith(
        "Reprenez la répartition des JEH et rattachez-le à une phase : « Corriger le contenu » "
        "sur la carte ou dans l'admin, « Corriger » dans la fenêtre de génération."
    )
    reparation = correction_contenu("contenu_incoherent", details)
    assert reparation is not None
    assert (reparation.libelle, reparation.elements) == (
        "Corriger le contenu",
        [("phase", None), ("livrable", 1)],
    )


# --- Écarts d'une analyse (PHA-04) ----------------------------------------------------------


@pytest.mark.parametrize(
    ("ecart", "valeurs", "libelle", "consigne", "issues"),
    [
        (
            "aucun_intervenant",
            {"etic_docs": None, "hubspot": None},
            "Aucun intervenant sur la transaction",
            "Associez chaque intervenant à la transaction dans HubSpot avec le libellé "
            "« Intervenant.e », puis revérifiez.",
            ("reverifier",),
        ),
        (
            "repartition_a_saisir",
            {"etic_docs": "a_saisir", "hubspot": 2},
            "Répartition des JEH à saisir",
            "La transaction compte 2 intervenants : saisissez les JEH de chacun, phase par phase.",
            ("repartir",),
        ),
        (
            "repartition_a_saisir",
            {"etic_docs": "contact_desassocie", "hubspot": 3},
            "Répartition des JEH à revoir",
            "Elle donne des JEH à un contact qui n'est plus intervenant de la transaction : "
            "reprenez la répartition.",
            ("repartir",),
        ),
        (
            "repartition_a_saisir",
            {"etic_docs": "phases_modifiees", "hubspot": 2},
            "Répartition des JEH à revoir",
            "Les JEH des phases ont changé depuis la saisie : reprenez la répartition.",
            ("repartir",),
        ),
        (
            "repartition_a_saisir",
            {"etic_docs": "intervenant_omis", "hubspot": 3},
            "Répartition des JEH à revoir",
            "Elle ne cite pas un intervenant de la transaction, même à 0 JEH : reprenez la "
            "répartition.",
            ("repartir",),
        ),
        (
            "repartition_jeh_phase",
            {
                "etic_docs": ["Phase 1 : 8 JEH répartis sur 10"],
                "hubspot": "—",
                "phases": [{"numero": 1, "nb_jeh": 10, "nb_jeh_repartis": 8, "doublons": []}],
            },
            "JEH mal répartis entre les intervenants",
            "Phase 1 : 8 JEH répartis sur 10. Reprenez la répartition des JEH.",
            ("repartir",),
        ),
    ],
)
def test_un_ecart_sans_deux_valeurs_se_dit_sans_tableau(
    ecart: str, valeurs: dict[str, Any], libelle: str, consigne: str, issues: tuple[str, ...]
) -> None:
    """Ce qui manque n'a rien à mettre en regard : un titre, une consigne qui dit où le régler,
    et l'issue qui le lève — jamais deux colonnes à rapprocher."""
    redaction = rediger_ecart(ecart, valeurs)

    assert redaction.comparaison == []
    assert (redaction.libelle, redaction.consigne, redaction.issues) == (
        libelle,
        consigne,
        issues,
    )


@pytest.mark.parametrize(
    ("ecart", "valeurs", "cotes", "consigne"),
    [
        (
            "total_jeh",
            {"etic_docs": 12, "hubspot": 10.0},
            ("12", "10"),
            # Insécable entre le nombre et « JEH » : la carte est étroite.
            f"Le phasage compte 2{INSECABLE}JEH de plus que la transaction : corrigez « Nombre "
            "de JEH » dans HubSpot puis revérifiez, ou complétez l'analyse si le document a été "
            "mal lu.",
        ),
        (
            "prix_total",
            {"etic_docs": 4000, "hubspot": 4800.0},
            (montant_ecran(4000), montant_ecran(4800)),
            f"Les phases totalisent {montant_ecran(800)} de moins que la transaction : "
            "corrigez « Montant total sans frais » dans HubSpot puis revérifiez, ou complétez "
            "l'analyse si le document a été mal lu.",
        ),
        (
            "prix_total",
            {"etic_docs": 4000, "hubspot": None},
            (montant_ecran(4000), "Non renseigné"),
            "Corrigez « Montant total sans frais » dans HubSpot puis revérifiez, ou complétez "
            "l'analyse si le document a été mal lu.",
        ),
    ],
)
def test_un_ecart_de_total_se_compare_comme_l_incoherence(
    ecart: str, valeurs: dict[str, Any], cotes: tuple[str, str], consigne: str
) -> None:
    """Un total se lit comme dans l'incohérence qu'il ouvrirait, avec la différence et la
    propriété de la transaction à corriger."""
    redaction = rediger_ecart(ecart, valeurs)

    (ligne,) = redaction.comparaison
    assert (ligne.libelle, ligne.etic_docs, ligne.hubspot) == (redaction.libelle, *cotes)
    assert redaction.consigne == consigne
    assert redaction.issues == ("reverifier", "completer")


def _redaction(*issues: str) -> RedactionEcart:
    return RedactionEcart("Écart", [], "Consigne.", issues)


@pytest.mark.parametrize(
    ("etat", "ecarts", "repartition_possible", "attendu"),
    [
        pytest.param(
            "en_attente",
            [_redaction("reverifier", "completer"), _redaction("repartir")],
            True,
            ["repartir", "reverifier", "completer"],
            id="la_repartition_d_abord",
        ),
        pytest.param(
            "en_attente",
            [_redaction("reverifier")],
            True,
            ["reverifier"],
            id="deux_intervenants_ne_font_pas_repartir",
        ),
        pytest.param(
            "en_attente",
            [_redaction("repartir")],
            False,
            ["reverifier"],
            id="sans_saisie_proposee_pas_de_repartition",
        ),
        pytest.param("en_attente", [], False, ["reverifier"], id="hubspot_injoignable"),
        pytest.param("incomplete", [], False, ["completer"], id="des_manques"),
        pytest.param("prete", [], True, [], id="rien_a_lever"),
    ],
)
def test_l_issue_principale_est_celle_qui_leve_un_ecart(
    etat: str, ecarts: list[RedactionEcart], repartition_possible: bool, attendu: list[str]
) -> None:
    """La carte et l'admin mettent en avant la première issue : celle des écarts, pas une règle
    à eux — deux intervenants ne font pas de la répartition l'issue d'un total faux, et une
    issue sans formulaire à l'écran n'est pas mise en avant."""
    assert (
        issues_analyse(etat, ecarts, repartition_possible=repartition_possible, bloquants=True)
        == attendu
    )
