"""Sources de balises que demandent les templates — décisions du 2026-10-20.

Phases de l'intervenant composables et sa rétribution, durée et livrables d'une phase, semaine
de livraison, durée de recette et pièce de validation d'un livrable, TVA et TTC de l'étude, date
de validité d'une proposition, acompte actif, avenants (précédent, dernier signé), coordonnées du
président. Chaque source est résolue dans chacun des formats qu'elle admet ; les contextes sont
construits comme dans `test_resolution_balises.py`, sans base ni réseau, sauf pour ce que la
génération lit en base (paramètres, dernier avenant signé) et dans l'annuaire.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.constants import (
    FORMAT_BALISE_DATE,
    FORMAT_BALISE_LISTE,
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_LETTRES,
    FORMAT_BALISE_TEXTE,
    ORIGINE_DONNEE_ACOMPTE,
    ORIGINE_DONNEE_ANNUAIRE,
    ORIGINE_DONNEE_CONFIGURATION,
    ORIGINE_DONNEE_HUBSPOT,
    ORIGINE_DONNEE_PHASAGE,
    ORIGINE_DONNEE_RETRIBUTION,
)
from app.core.typographie import INSECABLE, montant_document
from app.integrations.annuaire import AnnuaireClient
from app.integrations.base import SERVICE_ANNUAIRE
from app.integrations.hubspot import PROPRIETE_CIVILITE_CONTACT
from app.models import Parametre
from app.schemas.contexte import ContactHubSpot, ContexteEtude, OfficiersAnnuaire
from app.services import avenants, contexte_etude, parametres, resolution_balises
from app.services.rendus.conditions import (
    Condition,
    NatureCondition,
    ValeursResolues,
    evaluer,
)
from app.services.resolution_balises import (
    CONTACT_ETIC_CHEF_PROJET,
    CONTACT_ETIC_RESPONSABLE_SUIVI,
    COORDONNEES_PRESIDENT,
    MOTIF_ANNUAIRE_REFUSE,
    MOTIF_POSTE_VACANT,
    ContactsEtic,
    ContexteAvenant,
    ContexteGeneration,
    DonneeManquante,
    MembreEtic,
    ModificationSignee,
    livrables_numerotes,
    texte_element,
)
from tests.reglages_generation import contexte_generation
from tests.test_resolution_balises import (
    INTERVENANT,
    Balise,
    _officier,
    _payload,
    contexte,
    intervenant,
    manque,
    valeur,
)

AUTRE = "C-AUTRE"


def _phases_rm() -> list[dict[str, Any]]:
    """Trois phases planifiées : la 2e partagée entre deux intervenants, la 3e optionnelle."""
    return [
        {
            "numero": 1,
            "titre": "Étude de l'existant",
            "description": "Audit",
            "nb_jeh": 4,
            "prix_jeh": 400.0,
            "semaine_debut": 1,
            "semaine_fin": 3,
            "intervenants": [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 4}],
        },
        {
            "numero": 2,
            "titre": "Développement",
            "description": "Code",
            "nb_jeh": 6,
            "prix_jeh": 333.33,
            "semaine_debut": 4,
            "semaine_fin": 7,
            "intervenants": [
                {"hubspot_contact_id": INTERVENANT, "nb_jeh": 1},
                {"hubspot_contact_id": AUTRE, "nb_jeh": 5},
            ],
        },
        {
            "numero": 3,
            "titre": "Option mobile",
            "nb_jeh": 2,
            "prix_jeh": 400.0,
            "semaine_debut": 8,
            "semaine_fin": 9,
            "optionnelle": True,
            "intervenants": [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 2}],
        },
    ]


def _etude(**remplacements: object) -> ContexteEtude:
    """Étude 0421 aux phases de `_phases_rm` et à trois livrables : L1 (phase 1), L2 (phase 2,
    la dernière non optionnelle : le livrable final), L3 (phase optionnelle)."""
    champs: dict[str, object] = {
        "phases": _phases_rm(),
        "livrables": [
            {"nom": "Rapport d'audit", "format": "PDF", "phase": 1},
            {"nom": "Code source", "phase": 2},
            {"nom": "Maquettes mobiles", "format": "Figma", "phase": 3},
        ],
        "personnes": {
            "intervenants": [
                {"hubspot_contact_id": INTERVENANT, "taux_retribution": 0.55},
                {"hubspot_contact_id": AUTRE, "taux_retribution": 0.5},
            ],
            "clients": [{"hubspot_contact_id": "C-1"}],
        },
    }
    champs.update(remplacements)
    return contexte(payload=_payload(**champs))


def _vue(etude: ContexteEtude | None = None, **kw: Any) -> Any:
    kw.setdefault("generation", contexte_generation())
    return resolution_balises._Vue(contexte=etude or _etude(), **kw)


# --------------------------------------------------------------------------------------
# Phases de l'intervenant désigné (RM, ARM) : une liste que composent les rendus
# --------------------------------------------------------------------------------------


def test_les_phases_de_l_intervenant_sont_celles_du_json_ou_il_figure() -> None:
    """Calculées depuis le JSON à chaque résolution : ni la phase optionnelle, ni une phase où il
    ne figure pas ; ses JEH sur chacune, pas ceux de la phase."""
    etude, sien = _etude(), intervenant()
    assert valeur("intervenant.phases", FORMAT_BALISE_LISTE, contexte=etude, intervenant=sien) == (
        "Phase 1 - Étude de l'existant : 4 JEH\nPhase 2 - Développement : 1 JEH"
    )
    vue = _vue(etude, intervenant=sien)
    assert resolution_balises.elements("intervenant.phases", vue) == 2
    lus = {
        champ: [texte_element("intervenant.phases", i, champ, vue) for i in range(2)]
        for champ in ("titre", "description", "nb_jeh", "jeh_intervenant", "duree_semaines")
    }
    assert lus == {
        "titre": ["Étude de l'existant", "Développement"],
        "description": ["Audit", "Code"],
        "nb_jeh": ["4", "6"],  # la phase, tous intervenants
        "jeh_intervenant": ["4", "1"],
        "duree_semaines": ["3", "4"],
    }


def test_les_phases_de_l_intervenant_hors_document_intervenant_sont_manquantes() -> None:
    manquante = resolution_balises.elements("intervenant.phases", _vue())
    assert isinstance(manquante, DonneeManquante)
    assert manquante.origine == ORIGINE_DONNEE_CONFIGURATION


def test_la_balise_d_element_phase_intervenant_appartient_a_sa_liste() -> None:
    assert resolution_balises.analyser_balise_element("phase_intervenant.jeh_intervenant") == (
        "intervenant.phases",
        "jeh_intervenant",
    )
    assert resolution_balises.analyser_balise_element("phase.jeh_intervenant") is None


# --------------------------------------------------------------------------------------
# Rétribution brute de l'intervenant (GEN-08)
# --------------------------------------------------------------------------------------


def test_la_retribution_se_calcule_par_phase_et_au_total_en_chiffres_et_en_lettres() -> None:
    """Taux × prix du JEH × ses JEH : 0,55 × 400 × 4 = 880 € ; 0,55 × 333,33 × 1 = 183,3315 →
    183,33 € ; total 1 063,33 €, la somme des lignes."""
    etude, sien = _etude(), intervenant()
    vue = _vue(etude, intervenant=sien)
    assert [texte_element("intervenant.phases", i, "retribution", vue) for i in range(2)] == [
        "880,00 €",
        "183,33 €",
    ]
    total = {"contexte": etude, "intervenant": sien}
    assert valeur("intervenant.retribution", FORMAT_BALISE_MONTANT, **total) == "1 063,33 €"
    assert valeur("intervenant.retribution", FORMAT_BALISE_MONTANT_LETTRES, **total) == (
        "mille soixante-trois euros et trente-trois centimes"
    )
    assert valeur("intervenant.phases[1].retribution", FORMAT_BALISE_MONTANT_LETTRES, **total) == (
        "huit cent quatre-vingts euros"
    )


def test_la_retribution_s_arrondit_au_centime_la_moitie_vers_le_haut() -> None:
    """0,5 × 100,01 × 1 = 50,005 → 50,01 €, comme `core/typographie` : l'arrondi binaire d'un
    flottant donnerait 50,00."""
    phases = [
        {
            "numero": 1,
            "titre": "Seule",
            "nb_jeh": 1,
            "prix_jeh": 100.01,
            "intervenants": [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 1}],
        }
    ]
    etude = contexte(payload=_payload(phases=phases))
    assert valeur(
        "intervenant.retribution",
        FORMAT_BALISE_MONTANT,
        contexte=etude,
        intervenant=intervenant(taux_retribution=0.5),
    ) == ("50,01 €")


def test_sans_taux_la_retribution_renvoie_a_la_fenetre_retribution() -> None:
    etude, sien = _etude(), intervenant(taux_retribution=None)
    for source in ("intervenant.retribution", "intervenant.phases[1].retribution"):
        manquante = manque(source, FORMAT_BALISE_MONTANT, contexte=etude, intervenant=sien)
        assert manquante.origine == ORIGINE_DONNEE_RETRIBUTION


def test_sans_prix_du_jeh_la_retribution_renvoie_au_phasage() -> None:
    phases = _phases_rm()
    phases[1]["prix_jeh"] = None
    manquante = manque(
        "intervenant.retribution",
        FORMAT_BALISE_MONTANT,
        contexte=_etude(phases=phases),
        intervenant=intervenant(),
    )
    assert manquante.origine == ORIGINE_DONNEE_PHASAGE
    assert "phase 2" in manquante.message


# --------------------------------------------------------------------------------------
# Phases : durée et livrables
# --------------------------------------------------------------------------------------


def test_la_duree_d_une_phase_compte_ses_semaines_bornes_comprises() -> None:
    etude = _etude()
    assert valeur("phases[].duree_semaines", FORMAT_BALISE_LISTE, contexte=etude) == "3\n4\n2"
    assert valeur("phases[2].duree_semaines", FORMAT_BALISE_TEXTE, contexte=etude) == "4"
    # Une phase sans semaines n'a pas de durée : le phasage la renseigne.
    assert manque("phases[1].duree_semaines", FORMAT_BALISE_TEXTE).origine == (
        ORIGINE_DONNEE_PHASAGE
    )


def test_les_livrables_d_une_phase_se_listent_dans_l_element() -> None:
    etude = _etude()
    vue = _vue(etude)
    assert texte_element("phases", 0, "livrables", vue) == "Rapport d'audit (PDF)"
    assert valeur("phases[3].livrables", FORMAT_BALISE_LISTE, contexte=etude) == (
        "Maquettes mobiles (Figma)"
    )


def test_une_phase_sans_livrable_a_une_liste_vide_et_non_manquante() -> None:
    """Décision du 2026-10-20 (§15.28) : la plupart des phases ne livrent rien. Leur liste de
    livrables est vide — imprimée vide, comptée 0 —, et ce qui en dépend s'écrit dans un bloc
    `{{#if phase.livrables not empty}}`."""
    etude = _etude(livrables=[{"nom": "Rapport", "phase": 2}])
    vue = _vue(etude)
    assert texte_element("phases", 0, "livrables", vue) == ""
    assert resolution_balises.nombre_dans_element("phases", 0, "livrables", vue) == 0
    assert resolution_balises.nombre_dans_element("phases", 1, "livrables", vue) == 1
    assert resolution_balises.champs_liste_element("phases") == {"livrables"}


def test_les_noms_et_reperes_des_livrables_d_une_phase_font_la_phrase_de_recette() -> None:
    """« …destinée à valider les livrables "A" et "B", nommés par la suite "Livrable L2" et
    "Livrable L3" respectivement » : le repère est le numéro L<n> du livrable dans la liste
    de l'étude, pas son rang dans la phase."""
    etude = _etude(
        livrables=[
            {"nom": "Spécifications", "phase": 1},
            {"nom": "Code source", "phase": 2},
            {"nom": "Documentation", "phase": 2},
            {"nom": "Guide", "phase": 2},
        ]
    )
    vue = _vue(etude)

    def g(texte: str) -> str:
        """Guillemets droits, ceux que tape un rédacteur."""
        return f'"{texte}"'

    assert texte_element("phases", 0, "livrables_noms", vue) == g("Spécifications")
    assert texte_element("phases", 0, "livrables_reperes", vue) == g("Livrable L1")
    assert texte_element("phases", 1, "livrables_noms", vue) == (
        f"{g('Code source')}, {g('Documentation')} et {g('Guide')}"
    )
    assert texte_element("phases", 1, "livrables_reperes", vue) == (
        f"{g('Livrable L2')}, {g('Livrable L3')} et {g('Livrable L4')}"
    )


def test_les_noms_des_livrables_d_une_phase_qui_n_en_a_pas_sont_manquants() -> None:
    """Hors du bloc qui la garde, la phrase de recette d'une phase sans livrable n'a pas de
    sens : la balise refuse, et dit où rattacher un livrable."""
    etude = _etude(livrables=[{"nom": "Rapport", "phase": 2}])
    for champ in ("livrables_noms", "livrables_reperes"):
        manquante = texte_element("phases", 0, champ, _vue(etude))
        assert isinstance(manquante, DonneeManquante)
        assert manquante.origine == ORIGINE_DONNEE_PHASAGE
        assert "phase 1" in manquante.message


# --------------------------------------------------------------------------------------
# Livrables : livraison, recette, pièce de validation
# --------------------------------------------------------------------------------------


def test_un_livrable_est_livre_a_la_fin_de_sa_phase() -> None:
    etude = _etude()
    assert valeur("livrables[].semaine_livraison", FORMAT_BALISE_LISTE, contexte=etude) == (
        "3\n7\n9"
    )
    sans_phase = _etude(livrables=[{"nom": "Rapport"}])
    assert manque("livrables[1].semaine_livraison", FORMAT_BALISE_TEXTE, contexte=sans_phase)


def test_le_repere_court_d_un_livrable_et_ceux_d_une_phase() -> None:
    """« L3 » pour un livrable ; « L2, L3 » pour une phase, vide pour une phase sans livrable,
    qui ne refuse rien (une case de tableau)."""
    etude = _etude(
        livrables=[
            {"nom": "Rapport d'audit", "phase": 1},
            {"nom": "Code source", "phase": 2},
            {"nom": "Documentation", "phase": 2},
        ]
    )
    assert valeur("livrables[].repere", FORMAT_BALISE_LISTE, contexte=etude) == "L1\nL2\nL3"
    vue = _vue(etude)
    assert texte_element("livrables", 2, "repere", vue) == "L3"
    assert texte_element("phases", 0, "livrables_reperes_courts", vue) == "L1"
    assert texte_element("phases", 1, "livrables_reperes_courts", vue) == "L2, L3"
    assert texte_element("phases", 2, "livrables_reperes_courts", vue) == ""


def test_les_limites_d_un_livrable_sont_une_liste_vide_sans_refus() -> None:
    """Les limites d'un livrable s'impriment une par ligne, lignes blanches écartées ; un
    livrable qui n'en a pas a une liste vide — imprimée vide, comptée 0, jamais manquante —,
    ce que `{{#if livrable.limites not empty}}` interroge pour retirer la puce « Limites »."""
    etude = _etude(
        livrables=[
            {"nom": "Site", "phase": 1, "limites": "Hébergement\n\n  Maintenance  \n"},
            {"nom": "Guide", "phase": 1},
            {"nom": "Code", "phase": 1, "limites": "   "},
        ]
    )
    vue = _vue(etude)
    assert texte_element("livrables", 0, "limites", vue) == "Hébergement\nMaintenance"
    assert [texte_element("livrables", i, "limites", vue) for i in (1, 2)] == ["", ""]
    assert [
        resolution_balises.nombre_dans_element("livrables", i, "limites", vue) for i in range(3)
    ] == [
        2,
        0,
        0,
    ]
    assert resolution_balises.champs_liste_element("livrables") == {"limites"}
    # Un élément à fournir par le client n'a pas de limites.
    assert "limites" not in resolution_balises.COLLECTIONS["elements_client"].champs


def test_un_element_client_donne_le_numero_de_sa_premiere_phase() -> None:
    """La première dans l'ordre des phases, pas dans l'ordre où l'élément les cite."""
    etude = _etude(elements_client=[{"nom": "Accès au serveur", "phases": [3, 2]}])
    assert valeur("elements_client[1].premiere_phase", FORMAT_BALISE_TEXTE, contexte=etude) == "2"
    assert texte_element("elements_client", 0, "premiere_phase", _vue(etude)) == "2"


def _avec_phase_offerte() -> ContexteEtude:
    """Les phases de `_phases_rm`, précédées d'une phase offerte."""
    offerte = {"numero": 1, "titre": "Cadrage", "nb_jeh": 0, "offerte": True}
    phases = [offerte] + [{**phase, "numero": phase["numero"] + 1} for phase in _phases_rm()]
    return _etude(
        phases=phases,
        livrables=[
            {"nom": "Note de cadrage", "phase": 1},
            {"nom": "Rapport d'audit", "phase": 2},
            {"nom": "Code source", "phase": 3},
            {"nom": "Maquettes mobiles", "phase": 4},
        ],
    )


def test_le_recapitulatif_compte_phases_et_livrables_hors_options() -> None:
    """Une phase optionnelle n'entre dans aucun total (GEN-16), ni ses livrables ; une phase
    offerte est réalisée et compte."""
    assert valeur("etude.nb_phases", FORMAT_BALISE_TEXTE, contexte=_etude()) == "2"
    assert valeur("etude.nb_livrables", FORMAT_BALISE_TEXTE, contexte=_etude()) == "2"
    etude = _avec_phase_offerte()
    assert valeur("etude.nb_phases", FORMAT_BALISE_TEXTE, contexte=etude) == "3"
    assert valeur("etude.nb_livrables", FORMAT_BALISE_TEXTE, contexte=etude) == "3"


def test_sans_phase_realisee_le_recapitulatif_est_manquant() -> None:
    options = [{**phase, "optionnelle": True} for phase in _phases_rm() if phase["numero"] == 3]
    for etude in (_etude(phases=[], livrables=[]), _etude(phases=options, livrables=[])):
        for source in ("etude.nb_phases", "etude.nb_livrables"):
            manquante = manque(source, FORMAT_BALISE_TEXTE, contexte=etude)
            assert manquante.origine == ORIGINE_DONNEE_PHASAGE


def test_le_livrable_final_est_remis_a_la_fin_de_la_derniere_phase_non_optionnelle() -> None:
    """Phase 2 (semaines 4 à 7) : la phase optionnelle qui suit ne compte pas, et la semaine
    est la même qu'un livrable y soit rattaché ou non."""
    source = "etude.semaine_livraison_finale"
    assert valeur(source, FORMAT_BALISE_TEXTE, contexte=_etude()) == "7"
    sans_livrable = _etude(livrables=[{"nom": "Rapport d'audit", "phase": 1}])
    assert valeur(source, FORMAT_BALISE_TEXTE, contexte=sans_livrable) == "7"
    phases = _phases_rm()
    del phases[1]["semaine_debut"], phases[1]["semaine_fin"]
    manquante = manque(source, FORMAT_BALISE_TEXTE, contexte=_etude(phases=phases))
    assert manquante.origine == ORIGINE_DONNEE_PHASAGE
    assert manque(source, FORMAT_BALISE_TEXTE, contexte=_etude(phases=[], livrables=[]))


def test_le_total_des_jeh_au_budget_porte_son_unite() -> None:
    """4 + 6 JEH, l'option hors total."""
    rendu = valeur("totaux.nb_jeh_total_budget", FORMAT_BALISE_TEXTE, contexte=_etude())
    assert rendu == f"10{INSECABLE}JEH"
    vide = _etude(phases=[], livrables=[])
    assert manque("totaux.nb_jeh_total_budget", FORMAT_BALISE_TEXTE, contexte=vide)


def test_la_recette_du_livrable_final_dure_la_duree_finale() -> None:
    """L2 est rattaché à la phase 2, la dernière non optionnelle : il est final. L1 et L3
    (phase optionnelle) sont intermédiaires."""
    etude = _etude()
    assert valeur("livrables[].duree_recette", FORMAT_BALISE_LISTE, contexte=etude) == "1\n2\n1"
    reglee = contexte_generation(
        duree_recette_intermediaire_semaines=3, duree_recette_finale_semaines=4
    )
    assert (
        valeur("livrables[].duree_recette", FORMAT_BALISE_LISTE, contexte=etude, generation=reglee)
        == "3\n4\n3"
    )


def _identifiee() -> ContexteEtude:
    """`_etude`, ses trois livrables identifiés (MET-20) : `0000000a`, `0000000b`, `0000000c`."""
    livrables = [
        {"nom": "Rapport d'audit", "phase": 1, "id": "0000000a"},
        {"nom": "Code source", "phase": 2, "id": "0000000b"},
        {"nom": "Maquettes mobiles", "phase": 3, "id": "0000000c"},
    ]
    return _etude(livrables=livrables)


def _avec_pvfr(*identifiants: str) -> Any:
    """Contexte de génération où ces livrables ont un PVFR envoyé ou signé."""
    return contexte_generation(livrables_avec_pvfr=frozenset(identifiants))


def test_sans_pvfr_tous_les_livrables_sont_valides_par_le_pvf() -> None:
    """§15.29 : la plupart des études n'ont aucun PVFR. Livrable final ou intermédiaire, chacun
    a le PVF pour pièce."""
    etude = _etude()
    assert valeur("livrables[].piece_validation", FORMAT_BALISE_LISTE, contexte=etude) == (
        "0421/PVF\n0421/PVF\n0421/PVF"
    )


def test_un_livrable_valide_par_un_pvfr_a_ce_pvfr_pour_piece() -> None:
    """L1 et L3 ont un PVFR envoyé ou signé, L2 non : seul L2 est validé par le PVF. La phase
    n'y est pour rien — elle ne fixe que la durée de la recette."""
    etude = _identifiee()
    generation = _avec_pvfr("0000000a", "0000000c")
    assert (
        valeur(
            "livrables[].piece_validation",
            FORMAT_BALISE_LISTE,
            contexte=etude,
            generation=generation,
        )
        == "0421/PVFR1\n0421/PVF\n0421/PVFR3"
    )


def test_sous_un_bc_la_piece_de_validation_descend_du_bc() -> None:
    """§15.29 : sous le BC n° 1 de la CC 3985, l'étude est `3985/BC1`."""
    etude = _sous_bc(_identifiee())
    assert (
        valeur(
            "livrables[].piece_validation",
            FORMAT_BALISE_LISTE,
            contexte=etude,
            generation=_avec_pvfr("0000000a"),
        )
        == "3985/BC1/PVFR1\n3985/BC1/PVF\n3985/BC1/PVF"
    )


def test_le_livrable_designe_d_un_pvfr_porte_les_memes_champs() -> None:
    """Le livrable que désigne le PVFR généré a ce PVFR pour pièce, même avant son envoi."""
    etude = _etude()
    premier, deuxieme, _ = livrables_numerotes(etude.json_etude.payload)
    lu = {"contexte": etude, "livrable": premier}
    assert valeur("livrable.piece_validation", FORMAT_BALISE_TEXTE, **lu) == "0421/PVFR1"
    assert valeur("livrable.semaine_livraison", FORMAT_BALISE_TEXTE, **lu) == "3"
    assert valeur("livrable.duree_recette", FORMAT_BALISE_TEXTE, **lu) == "1"
    final = {"contexte": etude, "livrable": deuxieme}
    assert valeur("livrable.piece_validation", FORMAT_BALISE_TEXTE, **final) == "0421/PVFR2"
    assert valeur("livrable.semaine_livraison", FORMAT_BALISE_TEXTE, **final) == "7"
    assert valeur("livrable.duree_recette", FORMAT_BALISE_TEXTE, **final) == "2"


# --------------------------------------------------------------------------------------
# Durée de l'étude : celle de l'échéancier (décision du 2026-10-22)
# --------------------------------------------------------------------------------------


def test_la_duree_de_l_etude_compte_la_recette_finale_et_ecarte_l_option() -> None:
    """La phase 2, dernière non optionnelle, finit en semaine 7 et livre le livrable final :
    7 + 2 semaines de recette. La phase optionnelle (semaines 8-9) n'allonge rien."""
    etude = _etude()
    assert valeur("etude.duree_semaines", FORMAT_BALISE_TEXTE, contexte=etude) == "9"
    reglee = contexte_generation(
        duree_recette_intermediaire_semaines=3, duree_recette_finale_semaines=4
    )
    duree = valeur("etude.duree_semaines", FORMAT_BALISE_TEXTE, contexte=etude, generation=reglee)
    assert duree == "11"


def test_sans_recettes_la_duree_s_arrete_a_la_derniere_phase_et_la_balise_dit_non() -> None:
    """Échéancier sans recettes (GEN-13) : la phase 2, dernière non optionnelle, finit en
    semaine 7 ; la donnée « Oui / Non » le dit à la condition du template."""
    etude = _etude()
    sans = {"contexte": etude, "generation": contexte_generation(recettes_echeancier=False)}
    assert valeur("etude.duree_semaines", FORMAT_BALISE_TEXTE, **sans) == "7"
    assert valeur("etude.recettes_echeancier", FORMAT_BALISE_TEXTE, **sans) == "Non"
    assert valeur("etude.recettes_echeancier", FORMAT_BALISE_TEXTE, contexte=etude) == "Oui"


def test_une_derniere_phase_sans_livrable_n_a_pas_de_recette() -> None:
    """Seule la phase 1 livre : sa recette intermédiaire finit en semaine 4, la phase 2 en 7."""
    etude = _etude(livrables=[{"nom": "Rapport d'audit", "phase": 1}])
    assert valeur("etude.duree_semaines", FORMAT_BALISE_TEXTE, contexte=etude) == "7"


def test_une_option_sans_semaines_ne_rend_pas_la_duree_manquante() -> None:
    phases = _phases_rm()
    del phases[2]["semaine_debut"], phases[2]["semaine_fin"]
    etude = _etude(phases=phases, livrables=[{"nom": "Code source", "phase": 2}])
    assert valeur("etude.duree_semaines", FORMAT_BALISE_TEXTE, contexte=etude) == "9"


def test_une_phase_non_planifiee_en_semaines_rend_la_duree_manquante() -> None:
    """Une durée qui ignorerait la phase serait fausse : la donnée manque, côté phasage."""
    phases = _phases_rm()
    del phases[0]["semaine_debut"], phases[0]["semaine_fin"]
    etude = _etude(phases=phases, livrables=[{"nom": "Code source", "phase": 2}])
    manquante = manque("etude.duree_semaines", FORMAT_BALISE_TEXTE, contexte=etude)
    assert manquante.origine == ORIGINE_DONNEE_PHASAGE
    sans_phase = _etude(phases=[], livrables=[])
    assert manque("etude.duree_semaines", FORMAT_BALISE_TEXTE, contexte=sans_phase)


# --------------------------------------------------------------------------------------
# TVA, TTC et validité d'une proposition
# --------------------------------------------------------------------------------------


def test_tva_et_ttc_de_l_etude_sur_la_base_de_l_acompte() -> None:
    """Total HT frais compris : 1 800 + 200 + 5 = 2 005 € ; TVA 401 € ; TTC 2 406 €."""
    attendus = {
        "etude.montant_ht": ("2 005,00 €", "deux mille cinq euros"),
        "etude.montant_tva": ("401,00 €", "quatre cent un euros"),
        "etude.montant_ttc": ("2 406,00 €", "deux mille quatre cent six euros"),
    }
    # Avant le phasage : la base est le total signé. Avec des phases, c'est leur prix (§15.39).
    avant_phasage = contexte(payload=_payload(phases=[], livrables=[], elements_client=[]))
    for source, (chiffres, lettres) in attendus.items():
        assert valeur(source, FORMAT_BALISE_MONTANT, contexte=avant_phasage) == chiffres
        assert valeur(source, FORMAT_BALISE_MONTANT_LETTRES, contexte=avant_phasage) == lettres
    # 4 000 € de phases, 200 € de frais de gestion, 5 € d'éco-participation.
    assert valeur("etude.montant_ht", FORMAT_BALISE_MONTANT) == montant_document(4205)


def test_sans_total_connu_tva_et_ttc_sont_manquants() -> None:
    sans_total = contexte(
        payload=_payload(
            phases=[],
            transaction={"montant": None, "montant_total_sans_frais": None},
        )
    )
    manquante = manque("etude.montant_ttc", FORMAT_BALISE_MONTANT, contexte=sans_total)
    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT


def test_la_validite_d_une_proposition_court_depuis_la_generation() -> None:
    """Générée le 26 septembre 2026 : valable jusqu'au 26 octobre à 30 jours, le 10 novembre à
    45."""
    assert valeur("etude.date_validite_proposition", FORMAT_BALISE_DATE) == "26 octobre 2026"
    assert (
        valeur(
            "etude.date_validite_proposition",
            FORMAT_BALISE_DATE,
            generation=contexte_generation(delai_validite_proposition_jours=45),
        )
        == "10 novembre 2026"
    )


@pytest.mark.parametrize(
    "source",
    ["phases[1].date_debut", "phases[2].date_fin", "elements_client[1].date_livraison"],
)
def test_gen04_une_date_de_phase_sans_signature_renvoie_a_la_signature(source: str) -> None:
    """Une phase planifiée en semaines n'a de dates qu'une fois la signature connue : c'est la
    date de signature qui manque, dans HubSpot, pas le phasage (GEN-04)."""
    sans_signature = _etude(
        dates={"signature": None},
        elements_client=[{"nom": "Charte", "phases": [1]}],
    )

    manquante = manque(source, FORMAT_BALISE_DATE, contexte=sans_signature)

    assert manquante.origine == ORIGINE_DONNEE_HUBSPOT
    assert "date de signature" in manquante.message
    assert "phasage" not in manquante.message


@pytest.mark.parametrize(
    ("genere_le", "attendu"),
    [
        # 23 h 30 UTC le 31 décembre : 0 h 30 le 1er janvier à Paris (UTC+1).
        (datetime(2026, 12, 31, 23, 30, tzinfo=UTC), "31 janvier 2027"),
        (datetime(2026, 12, 31, 22, 30, tzinfo=UTC), "30 janvier 2027"),
        # 22 h 30 UTC le 31 juillet : 0 h 30 le 1er août à Paris, à l'heure d'été (UTC+2).
        (datetime(2026, 7, 31, 22, 30, tzinfo=UTC), "31 août 2026"),
        (datetime(2026, 7, 31, 21, 30, tzinfo=UTC), "30 août 2026"),
        # Bascules de 2026 : dimanche 29 mars et dimanche 25 octobre, à 1 h UTC.
        (datetime(2026, 3, 29, 0, 30, tzinfo=UTC), "28 avril 2026"),
        (datetime(2026, 10, 24, 22, 30, tzinfo=UTC), "24 novembre 2026"),
        (datetime(2026, 10, 25, 23, 30, tzinfo=UTC), "25 novembre 2026"),
    ],
)
def test_la_date_de_validite_est_celle_de_paris(genere_le: datetime, attendu: str) -> None:
    """La date de génération est celle de Paris, pas celle d'UTC : une proposition générée
    juste après minuit court depuis ce jour-là."""
    ctx = contexte().model_copy(update={"genere_le": genere_le})
    assert valeur("etude.date_validite_proposition", FORMAT_BALISE_DATE, contexte=ctx) == attendu


# --------------------------------------------------------------------------------------
# Acompte actif : une donnée « Oui / Non » qu'une condition interroge
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("actif", "attendu"), [(True, "Oui"), (False, "Non")])
def test_l_acompte_actif_se_lit_et_garde_ou_retire_son_bloc(actif: bool, attendu: str) -> None:
    etude = contexte(payload=_payload(acompte={"actif": actif, "pourcentage": 30.0}))
    lu = valeur("acompte.actif", FORMAT_BALISE_TEXTE, contexte=etude)
    assert lu == attendu
    condition = Condition(NatureCondition.VALEUR_EGALE, "acompte.actif", "Oui")
    assert evaluer(condition, ValeursResolues(donnees={"acompte.actif": lu})) is actif


def test_sans_choix_d_acompte_la_donnee_renvoie_a_la_fenetre() -> None:
    assert manque("acompte.actif", FORMAT_BALISE_TEXTE).origine == ORIGINE_DONNEE_ACOMPTE


# --------------------------------------------------------------------------------------
# Avenants : précédent et dernier signé (§15.14)
# --------------------------------------------------------------------------------------


def _avenant(numero: int) -> ContexteAvenant:
    return ContexteAvenant(
        numero=numero,
        code_origine="CE",
        type_origine="Convention d'étude",
        fichier_origine="0421 - CE - Convention d'étude",
        date_origine=None,
        reference_origine="0421/CE",
        reference_precedente=None if numero == 1 else f"0421/CE/AV{numero - 1}",
    )


def _sous_bc(etude: ContexteEtude) -> ContexteEtude:
    """La même étude, devenue le BC n° 1 de la CC 3985 (identifiant `39851`)."""
    return etude.model_copy(
        update={"etude": etude.etude.model_copy(update={"numero": "39851", "type_contrat": "BC"})}
    )


def test_la_reference_de_la_convention_cadre() -> None:
    """`etude.reference_cc` : `3985/CC` pour un BC et pour la CC, absente sous une CE — un
    template CE qui la porterait est à corriger, et le message le dit."""
    assert valeur("etude.reference_cc", FORMAT_BALISE_TEXTE, contexte=_sous_bc(contexte())) == (
        "3985/CC"
    )
    cc = contexte()
    cc = cc.model_copy(
        update={"etude": cc.etude.model_copy(update={"numero": "3985", "type_contrat": "CC"})}
    )
    assert valeur("etude.reference_cc", FORMAT_BALISE_TEXTE, contexte=cc) == "3985/CC"
    absente = manque("etude.reference_cc", FORMAT_BALISE_TEXTE)
    assert absente.origine == ORIGINE_DONNEE_CONFIGURATION
    assert "convention-cadre" in absente.message
    assert "Retirez cette balise du template" in absente.message


def test_les_references_de_l_etude_du_document_et_de_l_avenant() -> None:
    """§15.29 : `<étude>/<document>/<modification>` — le contrat de l'étude, le document généré,
    le document complété et l'avenant précédent de la même nature."""
    generation = contexte_generation(reference_document="0421/CE/AV2")
    deuxieme = {"avenant": _avenant(2), "generation": generation}
    assert valeur("etude.reference", FORMAT_BALISE_TEXTE) == "0421/CE"
    assert valeur("etude.reference", FORMAT_BALISE_TEXTE, contexte=_sous_bc(contexte())) == (
        "3985/BC1"
    )
    assert valeur("document.reference", FORMAT_BALISE_TEXTE, **deuxieme) == "0421/CE/AV2"
    assert valeur("avenant.reference_origine", FORMAT_BALISE_TEXTE, **deuxieme) == "0421/CE"
    assert valeur("avenant.reference_precedente", FORMAT_BALISE_TEXTE, **deuxieme) == (
        "0421/CE/AV1"
    )
    # Sans objet pour un premier avenant : vide, comme son numéro.
    assert valeur("avenant.reference_precedente", FORMAT_BALISE_TEXTE, avenant=_avenant(1)) == ""
    # Hors d'une génération, la référence du document n'existe pas.
    assert manque("document.reference", FORMAT_BALISE_TEXTE).origine == (
        ORIGINE_DONNEE_CONFIGURATION
    )


def test_le_numero_d_intervenant_et_la_reference_de_son_rm() -> None:
    """§15.29 : `{NUMINTER}` des anciens templates ; manquant tant que la personne n'a pas de
    RM, et seulement sur un document intervenant."""
    numerote = {
        "intervenant": intervenant(),
        "generation": contexte_generation(numero_intervenant=2),
    }
    assert valeur("intervenant.numero", FORMAT_BALISE_TEXTE, **numerote) == "2"
    assert valeur("intervenant.reference_rm", FORMAT_BALISE_TEXTE, **numerote) == "0421/RM2"
    sous_bc = {**numerote, "contexte": _sous_bc(contexte())}
    assert valeur("intervenant.reference_rm", FORMAT_BALISE_TEXTE, **sous_bc) == "3985/BC1/RM2"
    sans_rm = manque("intervenant.numero", FORMAT_BALISE_TEXTE, intervenant=intervenant())
    assert "récapitulatif de mission" in sans_rm.message
    assert manque("intervenant.numero", FORMAT_BALISE_TEXTE).origine == (
        ORIGINE_DONNEE_CONFIGURATION
    )


def test_le_numero_de_l_avenant_precedent_et_sa_condition() -> None:
    troisieme = {"avenant": _avenant(3)}
    assert valeur("avenant.numero_precedent", FORMAT_BALISE_TEXTE, **troisieme) == "2"
    assert valeur("avenant.a_un_precedent", FORMAT_BALISE_TEXTE, **troisieme) == "Oui"
    premier = {"avenant": _avenant(1)}
    # Sans objet pour un premier avenant : vide, jamais manquant — son bloc est retiré.
    assert valeur("avenant.numero_precedent", FORMAT_BALISE_TEXTE, **premier) == ""
    assert valeur("avenant.a_un_precedent", FORMAT_BALISE_TEXTE, **premier) == "Non"
    assert manque("avenant.numero_precedent", FORMAT_BALISE_TEXTE).origine == (
        ORIGINE_DONNEE_CONFIGURATION
    )


def test_le_dernier_avenant_signe_et_sa_reference() -> None:
    """Après un CEAV signé, la mention s'ajoute : « 0421/CE modifiée par l'avenant
    0421/CE/AV2 » (§15.27, §15.29). Sans avenant signé, la référence est vide, pas
    manquante."""
    signe = {
        "generation": contexte_generation(
            dernier_avenant=ModificationSignee(numero=2, reference="0421/CE/AV2")
        )
    }
    assert valeur("etude.avenant_signe", FORMAT_BALISE_TEXTE, **signe) == "Oui"
    assert valeur("etude.dernier_avenant.numero", FORMAT_BALISE_TEXTE, **signe) == "2"
    assert valeur("etude.dernier_avenant.reference", FORMAT_BALISE_TEXTE, **signe) == (
        "0421/CE/AV2"
    )
    assert valeur("etude.contrat_en_vigueur.reference", FORMAT_BALISE_TEXTE, **signe) == ("0421/CE")
    assert valeur("etude.rectificatif_signe", FORMAT_BALISE_TEXTE, **signe) == "Non"
    assert valeur("etude.avenant_signe", FORMAT_BALISE_TEXTE) == "Non"
    assert valeur("etude.dernier_avenant.reference", FORMAT_BALISE_TEXTE) == ""


def test_le_bc_rectificatif_signe_remplace_le_bc_dans_la_citation() -> None:
    """§15.27, §15.29 : « telles que décrites dans le bon de commande rectificatif
    3985/BC1/RE1 ». Sans rectificatif, le contrat en vigueur est le BC lui-même."""
    bc = _sous_bc(contexte())
    rectifie = contexte_generation(
        dernier_rectificatif=ModificationSignee(numero=1, reference="3985/BC1/RE1"),
    )

    def lu(source: str, generation: ContexteGeneration) -> str:
        return valeur(source, FORMAT_BALISE_TEXTE, contexte=bc, generation=generation)

    assert lu("etude.rectificatif_signe", rectifie) == "Oui"
    assert lu("etude.dernier_rectificatif.numero", rectifie) == "1"
    assert lu("etude.dernier_rectificatif.reference", rectifie) == "3985/BC1/RE1"
    assert lu("etude.contrat_en_vigueur.reference", rectifie) == "3985/BC1/RE1"
    assert lu("etude.contrat_en_vigueur.designation", rectifie) == (
        "bon de commande rectificatif 3985/BC1/RE1"
    )
    sans = contexte_generation()
    assert lu("etude.rectificatif_signe", sans) == "Non"
    assert lu("etude.dernier_rectificatif.reference", sans) == ""
    assert lu("etude.contrat_en_vigueur.reference", sans) == "3985/BC1"
    assert lu("etude.contrat_en_vigueur.designation", sans) == "bon de commande 3985/BC1"


def test_le_contrat_en_vigueur_se_derive_sous_toute_convention() -> None:
    """§15.29 : la référence d'une CE ou d'une CC se dérive aussi (« convention d'étude
    0421/CE »)."""
    assert valeur("etude.contrat_en_vigueur.reference", FORMAT_BALISE_TEXTE) == "0421/CE"
    assert valeur("etude.contrat_en_vigueur.designation", FORMAT_BALISE_TEXTE) == (
        "convention d'étude 0421/CE"
    )
    base = contexte()
    cc = base.model_copy(update={"etude": base.etude.model_copy(update={"type_contrat": "CC"})})
    assert valeur("etude.contrat_en_vigueur.designation", FORMAT_BALISE_TEXTE, contexte=cc) == (
        "convention-cadre 0421/CC"
    )


def _signer_avenants(db: Session, origine, make_document, *types_et_statuts) -> list:
    documents = []
    for type_document, statut in types_et_statuts:
        document = make_document(etude=origine.etude, type_document=type_document, statut=statut)
        document.document_parent_id = origine.id
        db.commit()
        documents.append(document)
    db.expire_all()
    return documents


def test_le_dernier_avenant_signe_se_lit_sur_le_document_du_contrat(
    db: Session, make_etude, make_document, type_reference
) -> None:
    """Le numéro compte les avenants de sa nature au document d'origine, dans l'ordre de leur
    création : le CEAV n° 2 signé après un n° 1 resté brouillon est le n° 2. Une rupture, et un
    document d'une autre nature (le RM et son RMAV signé), ne comptent pas (§15.27)."""
    etude = make_etude(numero="3732")
    ce = make_document(etude=etude, type_document=type_reference("CE"), statut="signe")
    assert avenants.modifications_signees(db, etude) == (None, None)
    rm = make_document(etude=etude, type_document=type_reference("RM"), statut="signe")
    _signer_avenants(
        db,
        ce,
        make_document,
        (type_reference("CEAV"), "brouillon"),
        (type_reference("CEAV"), "signe"),
        (type_reference("CERU"), "signe"),
    )
    _signer_avenants(db, rm, make_document, (type_reference("RMAV"), "signe"))

    assert avenants.modifications_signees(db, etude) == (
        ModificationSignee(numero=2, reference="3732/CE/AV2"),
        None,
    )


def test_sous_un_bc_le_rectificatif_remplace_les_avenants_qui_le_precedent(
    db: Session, make_etude, make_document, type_reference
) -> None:
    """§15.27 : BCRE et BCAV se numérotent à part ; un BCAV créé avant le dernier BC
    rectificatif signé ne compte plus — le rectificatif a réécrit tout le BC —, celui créé
    après s'ajoute (« 3985/BC1/RE1 modifié par l'avenant 3985/BC1/AV2 », §15.29)."""
    cc = make_etude(numero="3985", type_contrat="CC")
    etude = make_etude(numero="39851", type_contrat="BC", convention_cadre=cc)
    bc = make_document(etude=etude, type_document=type_reference("BC"), statut="signe")
    avbc, rect, rupt = type_reference("BCAV"), type_reference("BCRE"), type_reference("BCRU")

    _signer_avenants(db, bc, make_document, (avbc, "signe"), (rect, "signe"))
    assert avenants.modifications_signees(db, etude) == (
        None,
        ModificationSignee(numero=1, reference="3985/BC1/RE1"),
    )

    _signer_avenants(db, bc, make_document, (avbc, "signe"), (rupt, "signe"))
    assert avenants.modifications_signees(db, etude) == (
        ModificationSignee(numero=2, reference="3985/BC1/AV2"),
        ModificationSignee(numero=1, reference="3985/BC1/RE1"),
    )


def test_la_generation_lit_ses_parametres_et_le_dernier_avenant(db: Session, make_etude) -> None:
    db.add(Parametre(cle=parametres.CLE_DUREE_RECETTE_INTERMEDIAIRE_SEMAINES, valeur=2))
    db.add(Parametre(cle=parametres.CLE_DELAI_VALIDITE_PROPOSITION_JOURS, valeur=15))
    db.commit()

    lu = contexte_etude.lire_contexte_generation(db, make_etude())

    # La recette finale, non enregistrée, prend le défaut du registre.
    assert lu == contexte_generation(
        duree_recette_intermediaire_semaines=2, delai_validite_proposition_jours=15
    )


# --------------------------------------------------------------------------------------
# Coordonnées du président (annuaire, scope contact)
# --------------------------------------------------------------------------------------

PRESIDENT = MembreEtic(
    prenom="Noa", nom="Petit", email="noa.petit@temoin.test", telephone="+33 6 00 00 00 01"
)


def test_l_email_et_le_telephone_du_president_se_lisent_dans_l_annuaire() -> None:
    lu = {"contacts_etic": ContactsEtic(membres={COORDONNEES_PRESIDENT: PRESIDENT})}
    assert valeur("president.email", FORMAT_BALISE_TEXTE, **lu) == "noa.petit@temoin.test"
    assert valeur("president.telephone", FORMAT_BALISE_TEXTE, **lu) == "+33 6 00 00 00 01"


@pytest.mark.parametrize(
    ("contacts", "fragment"),
    [
        (ContactsEtic(manques={COORDONNEES_PRESIDENT: MOTIF_POSTE_VACANT}), "pas pourvu"),
        (ContactsEtic(manques={COORDONNEES_PRESIDENT: MOTIF_ANNUAIRE_REFUSE}), "refuse"),
        (ContactsEtic(), "n'a pas répondu"),
        (
            ContactsEtic(membres={COORDONNEES_PRESIDENT: MembreEtic(prenom="Noa")}),
            "fiche ETIC Members",
        ),
    ],
    ids=["vacant", "scope_refuse", "non_lu", "sans_telephone"],
)
def test_un_manque_des_coordonnees_du_president_dit_ou_corriger(
    contacts: ContactsEtic, fragment: str
) -> None:
    manquante = manque("president.telephone", FORMAT_BALISE_TEXTE, contacts_etic=contacts)
    assert manquante.origine == ORIGINE_DONNEE_ANNUAIRE
    assert fragment in manquante.message


def test_annuaire_indisponible_les_coordonnees_le_disent() -> None:
    partiel = contexte(sources_indisponibles=[SERVICE_ANNUAIRE])
    assert (
        "n'a pas répondu"
        in manque("president.email", FORMAT_BALISE_TEXTE, contexte=partiel).message
    )


def test_les_coordonnees_du_president_ne_sont_lues_que_si_une_balise_les_emploie() -> None:
    requis = resolution_balises.contacts_etic_requis
    assert requis([Balise("a", "president.nom_complet")]) == set()
    assert requis([Balise("a", "president.email")]) == {COORDONNEES_PRESIDENT}


def test_la_lecture_du_president_demande_ses_coordonnees(officiers_annuaire) -> None:
    route = officiers_annuaire(
        president={
            "id": "m-1",
            "first_name": "Noa",
            "last_name": "Petit",
            "display_name": "Noa Petit",
            "position": {"code": "president", "name": "Présidente", "category": "president"},
            "email": "noa.petit@temoin.test",
            "phone": "+33 6 00 00 00 01",
        }
    )

    lus = asyncio.run(
        contexte_etude.lire_contacts_etic(
            contexte(), {COORDONNEES_PRESIDENT}, annuaire=AnnuaireClient()
        )
    )

    assert lus.membres[COORDONNEES_PRESIDENT].telephone == "+33 6 00 00 00 01"
    # Coordonnées demandées au seul siège du président (NFR-05) : sans `seats`, `/officers` les
    # servirait aussi pour le secrétaire général et le trésorier.
    params = route.calls.last.request.url.params
    assert "phone" in params["fields"].split(",")
    assert params["seats"] == "president"


@pytest.mark.parametrize(
    ("reponse", "motif"),
    [({"president": None}, MOTIF_POSTE_VACANT), ({"statut_http": 403}, MOTIF_ANNUAIRE_REFUSE)],
    ids=["vacant", "refuse"],
)
def test_la_lecture_du_president_rend_son_motif(officiers_annuaire, reponse, motif) -> None:
    officiers_annuaire(**reponse)

    lus = asyncio.run(
        contexte_etude.lire_contacts_etic(
            contexte(), {COORDONNEES_PRESIDENT}, annuaire=AnnuaireClient()
        )
    )

    assert lus.manques == {COORDONNEES_PRESIDENT: motif}


# --------------------------------------------------------------------------------------
# Guillemets des textes générés (décision du 2026-10-20)
# --------------------------------------------------------------------------------------


def _balises_de_tout_le_catalogue() -> list[Balise]:
    """Chaque source du catalogue dans chacun de ses formats, et chaque champ des trois
    premiers éléments de chaque liste dans chacun des formats d'un élément."""
    balises: list[Balise] = []

    def ajouter(chemin: str, formats: tuple[str, ...]) -> None:
        for format_ in formats:
            balises.append(Balise(f"b{len(balises)}", chemin, format_))

    for source in resolution_balises.catalogue():
        ajouter(source.chemin, source.formats_admis)
        if source.indexable:
            for rang in (1, 2, 3):
                chemin = (
                    source.chemin.replace("[]", f"[{rang}]")
                    if "[]" in source.chemin
                    else f"{source.chemin}[{rang}]"
                )
                ajouter(chemin, source.formats_admis_element)
    return balises


def test_aucun_texte_genere_n_emploie_de_guillemets_francais() -> None:
    """Un texte que la génération écrit dans un document cite entre guillemets **droits**,
    ceux que tape un commercial qui retouche le document — jamais « ». Tout le catalogue, sur
    une étude complète : livrables rattachés, acompte choisi, contacts et bureau au complet,
    document intervenant, avenant d'un BC rectifié, contacts ETIC lus."""

    def personne(identifiant: str, role: str, civilite: str) -> ContactHubSpot:
        return ContactHubSpot(
            hubspot_contact_id=identifiant,
            role_metier=role,
            proprietes={
                "firstname": "Alice",
                "lastname": "Martin",
                "email": "alice@exemple.fr",
                "phone": "+33 6 00 00 00 02",
                "jobtitle": "DSI",
                PROPRIETE_CIVILITE_CONTACT: civilite,
            },
        )

    complete = _etude(acompte={"actif": True, "pourcentage": 30})
    etude = complete.model_copy(
        update={
            "contacts": [
                personne("C-1", "client", "Mme."),
                personne("C-3", "signataire", "M."),
                personne("C-4", "payeur", "Mme."),
                personne(INTERVENANT, "intervenant", "M."),
                personne(AUTRE, "intervenant", "Mme."),
            ],
            "officiers": OfficiersAnnuaire(
                president=_officier("Noa", "Petit", "president", "Présidente", "president"),
                secretaire_general=_officier("Léo", "Roux", "sg", "Secrétaire général", "sg"),
                tresorier=_officier("Inès", "Blanc", "tresorier", "Trésorière", "tresorier"),
            ),
        }
    )
    membre = MembreEtic(
        prenom="Noa",
        nom="Petit",
        nom_affiche="Noa Petit",
        genre="female",
        poste="Présidente",
        email=PRESIDENT.email,
        telephone=PRESIDENT.telephone,
    )
    balises = _balises_de_tout_le_catalogue()

    resolution = resolution_balises.resoudre(
        etude,
        balises,
        intervenant=intervenant(),
        avenant=_avenant(2),
        livrable=livrables_numerotes(etude.json_etude.payload)[1],
        generation=contexte_generation(
            dernier_avenant=ModificationSignee(numero=1, reference="3985/BC1/AV1"),
            dernier_rectificatif=ModificationSignee(numero=1, reference="3985/BC1/RE1"),
            reference_document="0421/RM1/AV2",
            numero_intervenant=1,
        ),
        contacts_etic=ContactsEtic(
            membres={
                CONTACT_ETIC_CHEF_PROJET: membre,
                CONTACT_ETIC_RESPONSABLE_SUIVI: membre,
                COORDONNEES_PRESIDENT: membre,
            }
        ),
    )

    sources = {balise.cle: balise.source for balise in balises}
    for cle, texte in resolution.valeurs.items():
        assert not set("«»") & set(texte), (sources[cle], texte)
    # Les seules valeurs qui citent passent bien par là : sans elles, le garde ne garderait rien.
    cites = {sources[cle]: texte for cle, texte in resolution.valeurs.items()}
    assert cites["phases[2].livrables_noms"] == '"Code source"'
    assert cites["phases[2].livrables_reperes"] == '"Livrable L2"'
