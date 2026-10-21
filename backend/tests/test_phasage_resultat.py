"""Complément, manques et blocs de phasage — PHA-02, PHA-04, PHA-06 (cahier §5.6).

Tests **unitaires** du module pur : ce sont les règles que le reste du parcours suppose
acquises. Depuis l'amendement du 2026-10-05, un phasage ne dit ni le prix du JEH ni qui fait
quoi : l'analyse les complète depuis la transaction. Trois règles décident du sort d'un phasage
entier, et sont fixées ici :

- le **prix du JEH** se déduit de la transaction, et seulement d'elle — indéterminable, c'est un
  écart, jamais un zéro ;
- les **intervenants** sont les contacts « Intervenant.e » : un seul réalise tous les JEH,
  plusieurs exigent une répartition saisie, juste à la phase près ;
- ce que l'analyse complète elle-même n'est **pas un manque** du document.
"""

from __future__ import annotations

import pytest

from app.core.constants import (
    ECART_AUCUN_INTERVENANT,
    ECART_PRIX_JEH_INDETERMINE,
    ECART_REPARTITION_A_SAISIR,
)
from app.core.errors import AppError
from app.integrations.hubspot import ContactAssocie
from app.schemas.etude_json import IntervenantPhase
from app.schemas.etude_json.v4 import intervenants_ecrits
from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import coherence_json, phasage_resultat
from tests.phasage_exemples import (
    PROPRIETES_CONCORDANTES,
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


def _saisie(brut=None) -> phasage_resultat.Repartition:
    repartition = phasage_resultat.lire_repartition(brut or REPARTITION_JEANNE_PAUL)
    assert repartition is not None
    return repartition


def _codes(ecarts) -> list[str]:
    return [ecart["ecart"] for ecart in ecarts]


# --- Prix du JEH de la transaction ---------------------------------------------------------


@pytest.mark.parametrize(
    ("proprietes", "attendu"),
    [
        pytest.param({"nombre_de_jeh": "20", "total_signe_sans_frais": "6400"}, 320.0, id="total"),
        pytest.param(
            {
                "nombre_de_jeh": "14",
                "amount": "7140",
                "frais_de_gestion": "700",
                "eco_participation": "140",
            },
            450.0,
            id="montant_moins_frais",
        ),
        pytest.param(
            {
                "nombre_de_jeh": "9.0",
                "amount": "4050",
                "frais_de_gestion": "0",
                "eco_participation": "0",
            },
            450.0,
            id="frais_negocies_a_zero",
        ),
        pytest.param({"nombre_de_jeh": "4", "total_signe_sans_frais": "1350"}, 337.5, id="cents"),
    ],
)
def test_pha04_le_prix_du_jeh_se_deduit_de_la_transaction(proprietes, attendu):
    """PHA-04 : prix des phases (total signé, à défaut montant moins frais) / nombre de JEH."""
    assert coherence_json.prix_jeh_transaction(proprietes) == attendu


@pytest.mark.parametrize(
    "proprietes",
    [
        pytest.param({"total_signe_sans_frais": "6400"}, id="sans_nombre_de_jeh"),
        pytest.param({"nombre_de_jeh": "0", "total_signe_sans_frais": "6400"}, id="zero_jeh"),
        pytest.param(
            {"nombre_de_jeh": "14", "amount": "7140", "frais_de_gestion": "700"},
            id="eco_participation_absente",
        ),
        pytest.param({"nombre_de_jeh": "14", "amount": "abc"}, id="montant_illisible"),
    ],
)
def test_pha04_un_prix_du_jeh_indeductible_n_est_pas_invente(proprietes):
    """Une propriété absente n'est pas un zéro : rien ne se déduit, rien n'est inventé."""
    assert coherence_json.prix_jeh_transaction(proprietes) is None


@pytest.mark.parametrize(
    ("proprietes", "manquantes"),
    [
        pytest.param({"total_signe_sans_frais": "6400"}, ["nombre_de_jeh"], id="jeh"),
        pytest.param(
            {"nombre_de_jeh": "0", "amount": "abc"},
            ["nombre_de_jeh", "total_signe_sans_frais"],
            id="les_deux",
        ),
        pytest.param(
            {"nombre_de_jeh": "14", "amount": "7140", "frais_de_gestion": "700"},
            ["total_signe_sans_frais"],
            id="eco_participation_absente",
        ),
        pytest.param({"nombre_de_jeh": "20", "total_signe_sans_frais": "6400"}, [], id="aucune"),
    ],
)
def test_pha04_l_ecart_de_prix_nomme_les_proprietes_a_renseigner(proprietes, manquantes):
    """La consigne de l'écart cite ce qu'il faut renseigner, pas « JEH, montant ou frais »."""
    assert coherence_json.proprietes_prix_jeh_manquantes(proprietes) == manquantes


# --- Complément : intervenants et répartition ----------------------------------------------


def test_pha04_un_seul_intervenant_realise_tous_les_jeh_sans_saisie():
    """CA de PHA-04 : un seul contact « Intervenant.e » → prête, tous les JEH à lui."""
    complement, ecarts = phasage_resultat.completer(
        _extraction(), PROPRIETES_CONCORDANTES, [JEANNE], None
    )

    assert ecarts == []
    assert complement.prix_jeh == 320.0
    assert complement.repartition == [[_jeh("C-1", 8)], [_jeh("C-1", 12)]]


def test_pha04_une_transaction_sans_intervenant_est_un_ecart():
    """CA de PHA-04 : aucun contact « Intervenant.e » → en attente, écart nommé."""
    complement, ecarts = phasage_resultat.completer(
        _extraction(), PROPRIETES_CONCORDANTES, [], None
    )

    assert _codes(ecarts) == [ECART_AUCUN_INTERVENANT]
    assert complement.repartition is None


def test_met03_un_contact_client_n_est_pas_un_intervenant():
    """MET-03, §5.2 : `signataire` désigne le **client** — le compter serait un bug de rôle."""
    client = _contact("C-9", libelle="Client.e")

    _, ecarts = phasage_resultat.completer(_extraction(), PROPRIETES_CONCORDANTES, [client], None)

    assert _codes(ecarts) == [ECART_AUCUN_INTERVENANT]


def test_pha04_plusieurs_intervenants_attendent_la_repartition():
    """CA de PHA-04 : deux intervenants associés → en attente de la répartition."""
    complement, ecarts = phasage_resultat.completer(
        _extraction(), PROPRIETES_CONCORDANTES, [JEANNE, PAUL], None
    )

    assert _codes(ecarts) == [ECART_REPARTITION_A_SAISIR]
    assert complement.intervenants == ("C-1", "C-2")
    assert complement.repartition is None


def test_pha05_une_repartition_saisie_juste_s_applique_sans_les_zeros():
    """PHA-05 : la saisie s'applique telle que saisie ; un intervenant à zéro JEH ne figure pas
    sur la phase écrite — le schéma du JSON d'étude, seul juge, l'en retire."""
    extraction = _extraction()
    complement, ecarts = phasage_resultat.completer(
        extraction, PROPRIETES_CONCORDANTES, [JEANNE, PAUL], _saisie()
    )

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

    complement, ecarts = phasage_resultat.completer(
        _extraction(), PROPRIETES_CONCORDANTES, [JEANNE, autre], _saisie()
    )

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

    complement, ecarts = phasage_resultat.completer(
        _extraction(), PROPRIETES_CONCORDANTES, [JEANNE, PAUL], saisie
    )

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

    complement, ecarts = phasage_resultat.completer(
        _extraction(), PROPRIETES_CONCORDANTES, [JEANNE, PAUL], saisie
    )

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

    _, ecarts = phasage_resultat.completer(
        _extraction(fiche), PROPRIETES_CONCORDANTES, [JEANNE, PAUL], _saisie()
    )

    assert ecarts[0]["valeurs"]["etic_docs"] == phasage_resultat.REPARTITION_PHASES


def test_pha04_un_prix_absent_partout_est_un_ecart():
    """Ni le document ni la transaction ne donnent le prix : écart, pas un devis à 0 €."""
    _, ecarts = phasage_resultat.completer(_extraction(), {"nombre_de_jeh": "20"}, [JEANNE], None)

    assert _codes(ecarts) == [ECART_PRIX_JEH_INDETERMINE]
    assert ecarts[0]["valeurs"]["hubspot"] == ["total_signe_sans_frais"]


def test_pha04_le_prix_ecrit_par_le_document_suffit():
    """Un document qui écrit son prix n'a pas besoin de celui de la transaction."""
    fiche = extraction_complete()
    for phase in fiche["phases"]:
        phase["prix_jeh"] = 320.0

    _, ecarts = phasage_resultat.completer(_extraction(fiche), {}, [JEANNE], None)

    assert ecarts == []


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
    complement, _ = phasage_resultat.completer(
        _extraction(), PROPRIETES_CONCORDANTES, [JEANNE, PAUL], _saisie()
    )

    relu = phasage_resultat.Complement.depuis_persiste(complement.persiste())

    assert relu == complement


# --- Manques ------------------------------------------------------------------------------


def test_pha02_une_phase_sans_nombre_de_jeh_est_un_manque_pas_un_zero():
    """MET-06 : le prix de phase se calcule ; sans JEH, rien ne s'applique."""
    fiche = extraction_complete()
    fiche["phases"][0]["nb_jeh"] = None

    champs = {manque.champ for manque in phasage_resultat.manques(_extraction(fiche))}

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

    champs = {manque.champ for manque in phasage_resultat.manques(_extraction(fiche))}

    assert champs == {"phases"}


def test_pha02_un_phasage_complet_ne_produit_aucun_manque():
    """CA de PHA-02 : un phasage qui dit ce qu'un phasage réel dit ne réclame rien."""
    assert phasage_resultat.manques(_extraction()) == []


def test_pha02_un_phasage_lacunaire_produit_les_manques_correspondants():
    """CA de PHA-02 : une phase ni située ni datée est nommée, et rien n'est inventé."""
    champs = {
        manque.champ for manque in phasage_resultat.manques(_extraction(extraction_lacunaire()))
    }

    assert champs == {"phases[0].semaine_debut", "phases[1].semaine_debut"}


def test_pha02_ce_que_l_analyse_complete_n_est_pas_un_manque_du_document():
    """Le fournisseur peut signaler un prix absent ou des intervenants non nommés, ou des
    dates absentes d'une phase située en semaines : ce ne sont pas des manques."""
    fiche = extraction_complete()
    fiche["manques"] = [
        {"champ": "phases[0].prix_jeh", "raison": "Le prix du JEH n'est pas indiqué."},
        {"champ": "phases[1].intervenants", "raison": "Personne n'est affecté."},
        {"champ": "phases[0].date_debut", "raison": "Aucune date."},
        {"champ": "livrables[0].format", "raison": "Le format n'est pas précisé."},
    ]

    champs = [manque.champ for manque in phasage_resultat.manques(_extraction(fiche))]

    assert champs == ["livrables[0].format"]


# --- Blocs de provenance phasage ------------------------------------------------------------


def test_pha06_les_blocs_recopient_le_resultat_complete():
    """PHA-06 : le document, complété du prix de la transaction et des intervenants."""
    extraction = _extraction()
    complement, _ = phasage_resultat.completer(
        extraction, PROPRIETES_CONCORDANTES, [JEANNE, PAUL], _saisie()
    )

    blocs = phasage_resultat.blocs_phasage(extraction, complement)

    assert set(blocs) == {"synthese", "phases", "livrables", "elements_client"}
    premiere = blocs["phases"][0]
    assert premiere["prix_jeh"] == 320.0
    assert (premiere["semaine_debut"], premiere["semaine_fin"]) == (1, 4)
    assert premiere["intervenants"] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 5},
        {"hubspot_contact_id": "C-2", "nb_jeh": 3},
    ]
    assert blocs["synthese"]["objectifs"].startswith("Moderniser")
    assert blocs["livrables"][0]["nom"] == "Site vitrine"


def test_pha06_le_prix_ecrit_par_le_document_prime_sur_celui_de_la_transaction():
    """Le document fait foi sur ce qu'il écrit ; le contrôle du prix total dira s'il diverge."""
    fiche = extraction_complete()
    fiche["phases"][0]["prix_jeh"] = 400.0
    extraction = _extraction(fiche)
    complement, _ = phasage_resultat.completer(extraction, PROPRIETES_CONCORDANTES, [JEANNE], None)

    blocs = phasage_resultat.blocs_phasage(extraction, complement)

    assert [phase["prix_jeh"] for phase in blocs["phases"]] == [400.0, 320.0]


# --- Correction des phases et des livrables (PHA-06, GEN-17) --------------------------------


def _phase_corrigee(nb_jeh: int, intervenants: list[dict[str, object]]) -> dict[str, object]:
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


def test_pha05_un_seul_intervenant_recoit_les_jeh_d_une_phase_renvoyee_sans_repartition():
    corrigees = phasage_resultat.appliquer_corrections(
        _EN_PLACE, phases=[_phase_corrigee(5, [])], livrables=None, intervenants=["C-1"]
    )

    (phase,) = corrigees["phases"]
    # Corrigée à sa place : numéro et prix du JEH restent ceux de la phase.
    assert (phase["numero"], phase["prix_jeh"], phase["nb_jeh"]) == (1, 410.0, 5)
    assert phase["intervenants"] == [{"hubspot_contact_id": "C-1", "nb_jeh": 5}]


@pytest.mark.parametrize("intervenants", [(), ("C-1", "C-2")])
def test_pha05_sans_intervenant_unique_la_repartition_renvoyee_est_gardee(intervenants):
    corrigees = phasage_resultat.appliquer_corrections(
        _EN_PLACE, phases=[_phase_corrigee(5, [])], livrables=None, intervenants=intervenants
    )

    assert corrigees["phases"][0]["intervenants"] == []
