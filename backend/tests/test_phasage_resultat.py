"""Complément, manques et blocs de phasage — PHA-02, PHA-04, PHA-06 (cahier §5.6).

Tests **unitaires** du module pur : ce sont les règles que le reste du parcours suppose
acquises. Depuis l'amendement du 2026-10-05, un phasage ne dit ni le prix du JEH ni qui fait
quoi : l'analyse les complète. Trois règles décident du sort d'un phasage entier, et sont
fixées ici :

- le **prix du JEH** d'une phase qui n'en écrit pas est le prix par défaut des paramètres —
  jamais un écart, toujours signalé ;
- les **intervenants** sont les contacts « Intervenant.e » : un seul réalise tous les JEH,
  plusieurs exigent une répartition saisie, juste à la phase près ;
- ce que l'analyse complète elle-même n'est **pas un manque** du document.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.constants import ECART_AUCUN_INTERVENANT, ECART_REPARTITION_A_SAISIR
from app.core.errors import AppError
from app.integrations.hubspot import ContactAssocie
from app.schemas.corrections import PhaseCorrigeeIn
from app.schemas.etude_json import IntervenantPhase
from app.schemas.etude_json.v7 import intervenants_ecrits
from app.schemas.extraction_phasage import ExtractionPhasage, Manque
from app.services import etudes_json, phasage_resultat
from tests.phasage_exemples import (
    REPARTITION_JEANNE_PAUL,
    extraction_complete,
    extraction_lacunaire,
)


def _jeh(contact_id: str, nb_jeh: int) -> IntervenantPhase:
    return IntervenantPhase(hubspot_contact_id=contact_id, nb_jeh=nb_jeh)


def _contact(contact_id: str, libelle: str = "Intervenant.e") -> ContactAssocie:
    return ContactAssocie(contact_id=contact_id, libelles=(libelle,), proprietes={})


JEANNE = _contact("C-1")
PAUL = _contact("C-2")


def _extraction(fiche=None) -> ExtractionPhasage:
    return ExtractionPhasage.model_validate(fiche or extraction_complete())


def _manques(extraction: ExtractionPhasage) -> list[Manque]:
    """Tous les manques classés d'un résultat : les bloquants, puis les facultatifs."""
    return [classe.manque for classe in phasage_resultat.manques_classes(extraction)]


def _saisie(brut=None) -> phasage_resultat.Repartition:
    repartition = phasage_resultat.lire_repartition(brut or REPARTITION_JEANNE_PAUL)
    assert repartition is not None
    return repartition


def _codes(ecarts) -> list[str]:
    return [ecart["ecart"] for ecart in ecarts]


#: Prix du JEH par défaut des paramètres, tel que le contrôle le lit (ADM-04).
PRIX_DEFAUT = 450.0


def _completer(extraction, contacts, saisie):
    return phasage_resultat.completer(extraction, contacts, saisie, prix_jeh_defaut=PRIX_DEFAUT)


# --- Prix du JEH par défaut -----------------------------------------------------------------


def test_pha04_une_phase_sans_prix_prend_le_prix_par_defaut_sans_ecart():
    """Le phasage ne donne pas le prix : le prix par défaut le remplace, jamais un écart — et
    l'avertissement nomme les phases qui l'ont reçu."""
    extraction = _extraction()

    complement, ecarts = _completer(extraction, [JEANNE], None)

    assert ecarts == []
    assert complement.prix_jeh == PRIX_DEFAUT
    blocs = phasage_resultat.blocs_phasage(extraction, complement)
    assert [phase["prix_jeh"] for phase in blocs["phases"]] == [PRIX_DEFAUT, PRIX_DEFAUT]
    assert phasage_resultat.prix_par_defaut(extraction, complement) == (
        phasage_resultat.PrixParDefaut(PRIX_DEFAUT, [1, 2])
    )


def test_pha04_le_prix_ecrit_par_le_document_n_est_pas_signale():
    """Une phase qui écrit son prix le garde, et sort de l'avertissement ; toutes chiffrées, il
    n'y a rien à signaler."""
    fiche = extraction_complete()
    fiche["phases"][0]["prix_jeh"] = 400.0
    extraction = _extraction(fiche)
    complement, _ = _completer(extraction, [JEANNE], None)

    assert phasage_resultat.prix_par_defaut(extraction, complement) == (
        phasage_resultat.PrixParDefaut(PRIX_DEFAUT, [2])
    )

    fiche["phases"][1]["prix_jeh"] = 380.0
    assert phasage_resultat.prix_par_defaut(_extraction(fiche), complement) is None


def test_pha04_sans_complement_aucun_avertissement():
    """Pas de complément (contrôle pas encore fait) : rien à dire du prix."""
    assert phasage_resultat.prix_par_defaut(_extraction(), None) is None


# --- Complément : intervenants et répartition ----------------------------------------------


def test_pha04_un_seul_intervenant_realise_tous_les_jeh_sans_saisie():
    """CA de PHA-04 : un seul contact « Intervenant.e » → prête, tous les JEH à lui."""
    complement, ecarts = _completer(_extraction(), [JEANNE], None)

    assert ecarts == []
    assert complement.prix_jeh == PRIX_DEFAUT
    assert complement.repartition == [[_jeh("C-1", 8)], [_jeh("C-1", 12)]]


def test_pha04_une_transaction_sans_intervenant_est_un_ecart():
    """CA de PHA-04 : aucun contact « Intervenant.e » → en attente, écart nommé."""
    complement, ecarts = _completer(_extraction(), [], None)

    assert _codes(ecarts) == [ECART_AUCUN_INTERVENANT]
    assert complement.repartition is None


def test_met03_un_contact_client_n_est_pas_un_intervenant():
    """MET-03, §5.2 : `signataire` désigne le **client** — le compter serait un bug de rôle."""
    client = _contact("C-9", libelle="Client.e")

    _, ecarts = _completer(_extraction(), [client], None)

    assert _codes(ecarts) == [ECART_AUCUN_INTERVENANT]


def test_pha04_plusieurs_intervenants_attendent_la_repartition():
    """CA de PHA-04 : deux intervenants associés → en attente de la répartition."""
    complement, ecarts = _completer(_extraction(), [JEANNE, PAUL], None)

    assert _codes(ecarts) == [ECART_REPARTITION_A_SAISIR]
    assert complement.intervenants == ("C-1", "C-2")
    assert complement.repartition is None


def test_pha05_une_repartition_saisie_juste_s_applique_sans_les_zeros():
    """PHA-05 : la saisie s'applique telle que saisie ; un intervenant à zéro JEH ne figure pas
    sur la phase écrite — le schéma du JSON d'étude, seul juge, l'en retire."""
    extraction = _extraction()
    complement, ecarts = _completer(extraction, [JEANNE, PAUL], _saisie())

    assert ecarts == []
    assert complement.repartition == _saisie()
    ecrites = [
        intervenants_ecrits(phase.nb_jeh or 0, entrees)
        for phase, entrees in zip(extraction.phases, complement.repartition, strict=True)
    ]
    assert ecrites == [[_jeh("C-1", 5), _jeh("C-2", 3)], [_jeh("C-2", 12)]]


def test_pha04_une_saisie_citant_un_contact_desassocie_est_a_revoir():
    """Paul n'est plus intervenant depuis la saisie : elle ne vaut plus, sans rien inventer."""
    autre = _contact("C-3")

    complement, ecarts = _completer(_extraction(), [JEANNE, autre], _saisie())

    assert _codes(ecarts) == [ECART_REPARTITION_A_SAISIR]
    assert complement.repartition is None


def test_pha04_un_contact_desassocie_a_zero_jeh_ne_remet_pas_la_saisie_en_cause():
    """Les formulaires envoient une colonne par intervenant, zéros compris : un contact à 0
    partout, désassocié depuis, ne travaillait sur rien — la répartition tient."""
    saisie = _saisie(
        [
            [
                {"hubspot_contact_id": "C-1", "nb_jeh": 8},
                {"hubspot_contact_id": "C-2", "nb_jeh": 0},
                {"hubspot_contact_id": "C-3", "nb_jeh": 0},
            ],
            [
                {"hubspot_contact_id": "C-1", "nb_jeh": 12},
                {"hubspot_contact_id": "C-2", "nb_jeh": 0},
                {"hubspot_contact_id": "C-3", "nb_jeh": 0},
            ],
        ]
    )

    complement, ecarts = _completer(_extraction(), [JEANNE, PAUL], saisie)

    assert ecarts == []
    assert complement.repartition == saisie


def test_pha05_une_saisie_qui_omet_un_intervenant_ajoute_est_a_revoir():
    """Paul est ajouté dans HubSpot après une saisie « tout à Jeanne » qui ne le citait pas :
    elle ne lui donne pas 0 en silence (décision du 2026-10-21) — même verdict que la
    correction de l'aperçu."""
    saisie = _saisie(
        [
            [{"hubspot_contact_id": "C-1", "nb_jeh": 8}],
            [{"hubspot_contact_id": "C-1", "nb_jeh": 12}],
        ]
    )

    complement, ecarts = _completer(_extraction(), [JEANNE, PAUL], saisie)

    assert _codes(ecarts) == [ECART_REPARTITION_A_SAISIR]
    assert ecarts[0]["valeurs"]["etic_docs"] == phasage_resultat.REPARTITION_INTERVENANT_OMIS
    assert complement.repartition is None


def test_pha05_le_motif_d_une_repartition_a_revoir_suit_l_ordre_du_controle():
    """Phases d'abord, puis contact retiré qui réalise des JEH, puis intervenant omis : une
    seule fonction pour `completer`, la correction de l'aperçu et la fenêtre de génération."""
    phases = _extraction().phases

    def motif(saisie, intervenants):
        return phasage_resultat.repartition_a_revoir(phases, saisie, intervenants).motif

    fausse_et_hors = _saisie(
        [
            [{"hubspot_contact_id": "C-3", "nb_jeh": 1}],
            [{"hubspot_contact_id": "C-1", "nb_jeh": 12}],
        ]
    )
    hors = _saisie(
        [
            [
                {"hubspot_contact_id": "C-3", "nb_jeh": 8},
                {"hubspot_contact_id": "C-2", "nb_jeh": 0},
            ],
            [{"hubspot_contact_id": "C-1", "nb_jeh": 12}],
        ]
    )
    omis = _saisie(
        [
            [{"hubspot_contact_id": "C-1", "nb_jeh": 8}],
            [{"hubspot_contact_id": "C-1", "nb_jeh": 12}],
        ]
    )

    assert motif(fausse_et_hors, {"C-1", "C-2"}) == phasage_resultat.REPARTITION_PHASES
    assert motif(hors, {"C-1", "C-2"}) == phasage_resultat.REPARTITION_CONTACT
    assert motif(omis, {"C-1", "C-2"}) == phasage_resultat.REPARTITION_INTERVENANT_OMIS
    assert motif(_saisie(), {"C-1", "C-2"}) is None


def test_pha05_le_verdict_porte_tous_ses_constats():
    """Une somme fausse ne masque ni le contact hors transaction ni l'intervenant omis : la
    fenêtre de génération, qui enregistre une somme fausse, refuse quand même les deux autres."""
    saisie = _saisie(
        [
            [{"hubspot_contact_id": "C-3", "nb_jeh": 1}],
            [{"hubspot_contact_id": "C-1", "nb_jeh": 12}],
        ]
    )

    verdict = phasage_resultat.repartition_a_revoir(_extraction().phases, saisie, {"C-1", "C-2"})

    assert verdict.erreurs == ("Phase 1 : 1 JEH répartis sur 8.",)
    assert verdict.hors_transaction == {"C-3"}
    assert verdict.omis == {"C-2"}
    assert phasage_resultat.couverture_refusee(verdict, {"C-1", "C-2"})


def test_pha05_seul_intervenant_son_omission_ne_refuse_rien():
    """Avec un seul intervenant, il n'y a pas de saisie : seul un contact hors transaction qui
    réalise des JEH refuse la correction."""
    vide = phasage_resultat.repartition_a_revoir(_extraction().phases, [[], []], {"C-1"})
    hors = phasage_resultat.repartition_a_revoir(
        _extraction().phases, _saisie([[], [{"hubspot_contact_id": "C-3", "nb_jeh": 2}]]), {"C-1"}
    )

    assert vide.omis == {"C-1"}
    assert not phasage_resultat.couverture_refusee(vide, {"C-1"})
    assert phasage_resultat.couverture_refusee(hors, {"C-1"})


def test_pha05_un_contact_a_zero_partout_ne_realise_rien():
    """`realisants_hors_transaction` ne compte que les contacts qui réalisent des JEH."""
    saisie = _saisie(
        [
            [
                {"hubspot_contact_id": "C-1", "nb_jeh": 8},
                {"hubspot_contact_id": "C-3", "nb_jeh": 0},
            ],
            [{"hubspot_contact_id": "C-4", "nb_jeh": 12}],
        ]
    )

    assert phasage_resultat.realisants_hors_transaction(saisie, {"C-1", "C-2"}) == {"C-4"}
    assert phasage_resultat.realisants_hors_transaction(saisie, frozenset({"C-1", "C-4"})) == set()


def test_pha04_une_saisie_qui_ne_tombe_plus_juste_le_dit():
    """Les JEH d'une phase ont changé depuis la saisie : le motif le dit, sans accuser de
    contact."""
    fiche = extraction_complete()
    fiche["phases"][0]["nb_jeh"] = 9

    _, ecarts = _completer(_extraction(fiche), [JEANNE, PAUL], _saisie())

    assert ecarts[0]["valeurs"]["etic_docs"] == phasage_resultat.REPARTITION_PHASES


@pytest.mark.parametrize(
    ("saisie", "attendu"),
    [
        pytest.param(
            [
                [{"hubspot_contact_id": "C-1", "nb_jeh": 7}],
                [{"hubspot_contact_id": "C-2", "nb_jeh": 12}],
            ],
            ["Phase 1 : 7 JEH répartis sur 8."],
            id="somme_fausse",
        ),
        pytest.param(
            [
                [
                    {"hubspot_contact_id": "C-1", "nb_jeh": 4},
                    {"hubspot_contact_id": "C-1", "nb_jeh": 4},
                ],
                [{"hubspot_contact_id": "C-2", "nb_jeh": 12}],
            ],
            ["Phase 1 : intervenant cité plusieurs fois."],
            id="doublon",
        ),
        pytest.param(
            [[{"hubspot_contact_id": "C-1", "nb_jeh": 8}]],
            ["La répartition décrit 1 phase(s), l'analyse en compte 2."],
            id="phases_manquantes",
        ),
    ],
)
def test_pha05_une_repartition_fausse_est_refusee_en_nommant_la_phase(saisie, attendu):
    """CA de PHA-05 : une phase qui ne somme pas à ses JEH est refusée, la phase nommée — dans
    les mots mêmes de l'incohérence que la saisie aurait ouverte."""
    assert phasage_resultat.erreurs_repartition(_extraction().phases, _saisie(saisie)) == attendu


def test_pha05_la_phase_fautive_est_nommee_par_son_numero():
    """Le refus désigne la phase comme les écrans l'affichent : par son numéro, pas son rang."""
    fiche = extraction_complete()
    fiche["phases"][0]["numero"], fiche["phases"][1]["numero"] = 3, 7
    saisie = _saisie([[{"hubspot_contact_id": "C-1", "nb_jeh": 8}], []])

    assert phasage_resultat.erreurs_repartition(_extraction(fiche).phases, saisie) == [
        "Phase 7 : 0 JEH répartis sur 12."
    ]


def test_le_complement_se_relit_tel_qu_il_a_ete_range():
    """Le complément conservé sert l'aperçu sans HubSpot (NFR-10) : il doit se relire à
    l'identique."""
    complement, _ = _completer(_extraction(), [JEANNE, PAUL], _saisie())

    relu = phasage_resultat.Complement.depuis_persiste(complement.persiste())

    assert relu == complement


# --- Manques ------------------------------------------------------------------------------


def test_pha02_une_phase_sans_nombre_de_jeh_est_un_manque_pas_un_zero():
    """MET-06 : le prix de phase se calcule ; sans JEH, rien ne s'applique."""
    fiche = extraction_complete()
    fiche["phases"][0]["nb_jeh"] = None

    champs = {manque.champ for manque in _manques(_extraction(fiche))}

    assert champs == {"phases[0].nb_jeh"}


def test_pha06_un_document_sans_aucune_phase_est_un_manque_pas_un_resultat_applicable():
    """Le garde-fou de PHA-06 : sans phases, rien ne se complète et rien ne se compare.

    Un tel résultat passerait tous les contrôles de PHA-04 — aucun total à comparer — et serait
    déclaré prêt ; l'appliquer **effacerait** les phases déjà présentes, puisque l'application
    remplace intégralement. C'est le cas d'un PDF qui n'est pas un phasage et dont le
    fournisseur ne déclare aucun manque.
    """
    fiche = extraction_complete()
    fiche["phases"] = []

    champs = {manque.champ for manque in _manques(_extraction(fiche))}

    assert champs == {"phases"}


def test_pha02_un_phasage_complet_ne_produit_aucun_manque():
    """CA de PHA-02 : un phasage qui dit ce qu'un phasage réel dit ne réclame rien."""
    assert _manques(_extraction()) == []


def test_pha02_un_phasage_lacunaire_produit_les_manques_correspondants():
    """CA de PHA-02 : une phase ni située ni datée est nommée, et rien n'est inventé."""
    champs = {manque.champ for manque in _manques(_extraction(extraction_lacunaire()))}

    assert champs == {"phases[0].semaine_debut", "phases[1].semaine_debut"}


def test_pha02_ce_que_l_analyse_complete_n_est_pas_un_manque_du_document():
    """Le fournisseur peut signaler un prix absent ou des intervenants non nommés, ou des
    dates absentes d'une phase située en semaines : ce ne sont pas des manques."""
    fiche = extraction_complete()
    fiche["livrables"][0]["format"] = None
    fiche["manques"] = [
        {"champ": "phases[0].prix_jeh", "raison": "Le prix du JEH n'est pas indiqué."},
        {"champ": "phases[1].intervenants", "raison": "Personne n'est affecté."},
        {"champ": "phases[0].date_debut", "raison": "Aucune date."},
        {"champ": "livrables[0].format", "raison": "Le format n'est pas précisé."},
    ]

    champs = [manque.champ for manque in _manques(_extraction(fiche))]

    assert champs == ["livrables[0].format"]


def test_pha10_un_livrable_ou_un_element_client_sans_phase_est_un_manque_bloquant():
    """GEN-16, §15.23 : appliqué, un rattachement absent refuserait toute génération. C'est
    donc un bloquant, nommé par l'élément, qui ouvre cet élément seul ; un rattachement à une
    phase que le résultat n'a pas en est un aussi. Le manque que le fournisseur déclarerait au
    même chemin n'est pas servi une seconde fois en facultatif."""
    fiche = extraction_complete()
    fiche["livrables"][0]["phase"] = None
    fiche["elements_client"][0]["phases"] = [3]
    fiche["manques"] = [{"champ": "livrables[0].phase", "raison": "Non précisé."}]

    classes = phasage_resultat.manques_classes(_extraction(fiche))

    assert [(c.manque.champ, c.manque.raison, c.bloquant, c.cible, c.rang) for c in classes] == [
        (
            "livrables[0].phase",
            "L1 « Site vitrine » : choisissez la phase qui le produit.",
            True,
            "livrable",
            0,
        ),
        (
            "elements_client[0].phases",
            "« Chartre graphique » : choisissez les phases pendant lesquelles le client doit le "
            "fournir.",
            True,
            "element_client",
            0,
        ),
    ]
    assert phasage_resultat.manques_bloquants(_extraction(fiche))


# --- Blocs de provenance phasage ------------------------------------------------------------


def test_pha06_les_blocs_recopient_le_resultat_complete():
    """PHA-06 : le document, complété du prix par défaut et des intervenants."""
    extraction = _extraction()
    complement, _ = _completer(extraction, [JEANNE, PAUL], _saisie())

    blocs = phasage_resultat.blocs_phasage(extraction, complement)

    assert set(blocs) == {"synthese", "phases", "livrables", "elements_client"}
    premiere = blocs["phases"][0]
    assert premiere["prix_jeh"] == PRIX_DEFAUT
    assert (premiere["semaine_debut"], premiere["semaine_fin"]) == (1, 4)
    assert premiere["intervenants"] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 5},
        {"hubspot_contact_id": "C-2", "nb_jeh": 3},
    ]
    assert blocs["synthese"]["objectifs"].startswith("Moderniser")
    assert blocs["livrables"][0]["nom"] == "Site vitrine"


def test_pha06_le_prix_ecrit_par_le_document_prime_sur_le_prix_par_defaut():
    """Le document fait foi sur ce qu'il écrit ; le prix par défaut ne comble que les vides."""
    fiche = extraction_complete()
    fiche["phases"][0]["prix_jeh"] = 400.0
    extraction = _extraction(fiche)
    complement, _ = _completer(extraction, [JEANNE], None)

    blocs = phasage_resultat.blocs_phasage(extraction, complement)

    assert [phase["prix_jeh"] for phase in blocs["phases"]] == [400.0, PRIX_DEFAUT]


# --- Correction des phases et des livrables (PHA-06, GEN-17) --------------------------------


def _phase_corrigee(nb_jeh: int | None, intervenants: list[dict[str, object]]) -> dict[str, object]:
    """Une phase telle que l'éditeur la renvoie (`PhaseCorrigeeIn`)."""
    return {
        "titre": "Réalisation",
        "description": None,
        "offerte": False,
        "optionnelle": False,
        "nb_jeh": nb_jeh,
        "semaine_debut": None,
        "semaine_fin": None,
        "intervenants": intervenants,
    }


_EN_PLACE = {"phases": [{"numero": 1, "prix_jeh": 410.0, "intervenants": []}], "livrables": []}


def test_gen17_une_correction_qui_change_le_nombre_de_phases_est_refusee():
    with pytest.raises(AppError) as refus:
        phasage_resultat.appliquer_corrections(
            _EN_PLACE, phases=[_phase_corrigee(3, []), _phase_corrigee(2, [])], livrables=None
        )

    assert refus.value.http_status == 422
    erreur = refus.value.details["errors"][0]
    assert (erreur["loc"], erreur["type"]) == (
        ["body", "phases"],
        phasage_resultat.TYPE_NOMBRE_DE_PHASES,
    )


def test_gen17_la_fenetre_de_generation_refuse_un_champ_de_jeh_vide():
    """Un champ de JEH vidé est refusé : le nombre n'est pas connu. 0 JEH, lui, est admis."""
    ligne = SimpleNamespace(payload=_EN_PLACE)
    with pytest.raises(AppError) as refus:
        etudes_json.payload_avec_correction(
            ligne,  # type: ignore[arg-type]
            phases=[_phase_corrigee(None, [])],
            livrables=None,
        )

    assert refus.value.http_status == 422
    erreur = refus.value.details["errors"][0]
    assert (erreur["loc"], erreur["msg"]) == (
        ["body", "phases"],
        phasage_resultat.MESSAGE_PHASE_SANS_JEH.format(numero=1),
    )


@pytest.mark.parametrize(
    "phase",
    [{"nb_jeh": 0}, {"nb_jeh": 4, "offerte": True}, {"nb_jeh": None, "offerte": True}],
    ids=["0 JEH", "offerte", "offerte sans JEH"],
)
def test_gen17_une_phase_offerte_est_a_0_jeh(phase):
    """Une phase à 0 JEH est offerte, et une offerte est à 0 JEH, sans intervenant (GEN-16)."""
    intervenants = [{"hubspot_contact_id": "C-1", "nb_jeh": 4}]
    corrigee = PhaseCorrigeeIn.model_validate(_phase_corrigee(None, intervenants) | phase)
    corrige = etudes_json.payload_avec_correction(
        SimpleNamespace(payload=_EN_PLACE),  # type: ignore[arg-type]
        phases=[corrigee.model_dump()],
        livrables=None,
    )

    resultat = corrige["phases"][0]
    assert (resultat["nb_jeh"], resultat["offerte"], resultat["intervenants"]) == (0, True, [])


def test_gen17_une_phase_optionnelle_a_0_jeh_est_refusee():
    """Une optionnelle se chiffre : 0 JEH en ferait une offerte, ce qu'elle ne peut pas être."""
    with pytest.raises(ValidationError, match="optionnelle compte au moins 1 JEH"):
        PhaseCorrigeeIn.model_validate(_phase_corrigee(0, []) | {"optionnelle": True})


def _modulables(phases: list[dict[str, Any]], en_place: dict[str, Any] = _EN_PLACE):
    """L'éditeur complet du Contenu : les trois listes, les phases modulables."""
    return etudes_json.payload_avec_correction(
        SimpleNamespace(payload=en_place),  # type: ignore[arg-type]
        phases=phases,
        livrables=[],
        elements_client=[],
        phases_modulables=True,
        prix_jeh_defaut=350.0,
    )


@pytest.mark.parametrize(
    ("prix_en_place", "envoye", "attendu"),
    [
        (410.0, {"prix_jeh": None}, 350.0),  # prix vidé : le prix par défaut
        (410.0, {}, 410.0),  # omis : le prix en place
        (None, {"prix_jeh": None}, None),  # inconnu, renvoyé vide : reste inconnu
        (None, {"prix_jeh": 500.0}, 500.0),
    ],
)
def test_gen17_le_contenu_corrige_le_prix_d_une_phase_en_place(prix_en_place, envoye, attendu):
    en_place = {**_EN_PLACE, "phases": [{**_EN_PLACE["phases"][0], "prix_jeh": prix_en_place}]}

    corrige = _modulables([_phase_corrigee(3, []) | {"origine": 1} | envoye], en_place)

    assert corrige["phases"][0]["prix_jeh"] == attendu


def test_gen17_le_contenu_refuse_de_retirer_toutes_les_phases():
    with pytest.raises(AppError) as refus:
        _modulables([])

    assert refus.value.details["errors"][0]["msg"] == phasage_resultat.MESSAGE_AUCUNE_PHASE


def test_gen17_le_contenu_refuse_une_phase_ajoutee_sans_semaines():
    """Une phase ajoutée n'a pas de dates en place : sans semaines, elle n'est pas située."""
    with pytest.raises(AppError) as refus:
        _modulables([_phase_corrigee(3, []) | {"origine": 1}, _phase_corrigee(2, [])])

    assert refus.value.details["errors"][0]["msg"] == (
        phasage_resultat.MESSAGE_PHASE_NON_SITUEE.format(numero=2)
    )


def test_pha10_une_phase_a_0_jeh_n_est_pas_un_manque():
    """0 JEH est une valeur, pas un manque : même déclaré absent par le fournisseur, il ne
    retient pas l'analyse (GEN-16)."""
    fiche = extraction_complete()
    fiche["phases"][1]["nb_jeh"] = 0
    fiche["manques"] = [{"champ": "phases[1].nb_jeh", "raison": "JEH absent."}]

    assert phasage_resultat.manques_bloquants(_extraction(fiche)) == []


def test_pha10_un_chemin_inconnu_n_ouvre_aucun_editeur():
    """Seul un chemin `synthese…` ouvre l'éditeur de la synthèse : un chemin qu'aucun éditeur
    ne corrige se lit, sans bouton (`autre`)."""
    fiche = extraction_complete()
    fiche["synthese"]["limites"] = None
    fiche["manques"] = [
        {"champ": "synthese.limites", "raison": "Pas de limites."},
        {"champ": "contexte.client", "raison": "Le document ne dit rien du client."},
    ]

    classes = phasage_resultat.manques_classes(_extraction(fiche))

    assert [(classe.manque.champ, classe.cible) for classe in classes] == [
        ("synthese.limites", "synthese"),
        ("contexte.client", "autre"),
    ]


def test_pha05_un_seul_intervenant_recoit_les_jeh_d_une_phase_renvoyee_sans_repartition():
    corrigees = phasage_resultat.appliquer_corrections(
        _EN_PLACE, phases=[_phase_corrigee(5, [])], livrables=None, intervenants=["C-1"]
    )

    (phase,) = corrigees["phases"]
    # Corrigée à sa place : numéro et prix du JEH restent ceux de la phase.
    assert (phase["numero"], phase["prix_jeh"], phase["nb_jeh"]) == (1, 410.0, 5)
    assert phase["intervenants"] == [{"hubspot_contact_id": "C-1", "nb_jeh": 5}]


def test_gen17_la_fenetre_de_generation_ne_corrige_pas_le_prix_du_jeh():
    """Le prix du JEH ne se corrige que dans l'aperçu d'une analyse (PHA-04) : envoyé à la
    fenêtre de génération, il est ignoré."""
    corrigees = phasage_resultat.appliquer_corrections(
        _EN_PLACE, phases=[{**_phase_corrigee(5, []), "prix_jeh": None}], livrables=None
    )

    assert corrigees["phases"][0]["prix_jeh"] == 410.0


@pytest.mark.parametrize("intervenants", [(), ("C-1", "C-2")])
def test_pha05_sans_intervenant_unique_la_repartition_renvoyee_est_gardee(intervenants):
    corrigees = phasage_resultat.appliquer_corrections(
        _EN_PLACE, phases=[_phase_corrigee(5, [])], livrables=None, intervenants=intervenants
    )

    assert corrigees["phases"][0]["intervenants"] == []
