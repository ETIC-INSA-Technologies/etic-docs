"""Aperçu de l'analyse de phasage corrigeable avant confirmation — PHA-06, GEN-17.

Le même éditeur que la fenêtre de génération (GEN-17) corrige le **résultat** d'une analyse
prête : l'aperçu servi en retour est recalculé, rien n'est écrit au JSON d'étude tant que la
confirmation n'a pas eu lieu, et la confirmation applique ce que l'aperçu corrigé montre.
Contrairement à la fenêtre de génération, une correction que la transaction contredit est
refusée sans rien enregistrer : c'est le garde-fou de l'analyse (PHA-04).

Mêmes doubles que `test_analyse_phasage.py` : fournisseur d'IA factice, Drive simulé, HubSpot au
niveau HTTP. La transaction vend 20 JEH (8 + 12) pour 9 000 €, au prix du JEH par défaut.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import Parametre
from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import audit, incoherences, parametres
from tests.aides import analyse_de, erreur, evenements_audit, json_etude_de
from tests.phasage_exemples import (
    JEANNE,
    PAUL,
    PDF_PHASAGE,
    REPARTITION_JEANNE_PAUL,
    extraction_complete,
)

RACINE = "/api/v1/phasage"
CHEMIN_CARTE_CORRIGER = "/api/v1/carte/phasage/corriger"
LOU = ("C-3", ("Intervenant.e",), {"firstname": "Lou", "lastname": "Garnier"})


def _deposer(client, entetes, etude):
    return client.post(
        RACINE,
        headers=entetes,
        files={"fichier": ("phasage.pdf", PDF_PHASAGE, "application/pdf")},
        data={"etude_id": etude.id, "nature": "phasage"},
    )


@pytest.fixture
def prete(client, entetes_manage, etude, hubspot, drive_simule, ia_factice):
    """Une analyse prête, Jeanne seule intervenante : elle réalise tous les JEH."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude).status_code == 200
    return etude


def _apercu(client, entetes, etude) -> dict[str, Any]:
    reponse = client.get(f"{RACINE}/{etude.id}", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["analyse"]["apercu"]["json_etude"]


def _phase(phase: dict[str, Any], **champs: Any) -> dict[str, Any]:
    """Une phase de l'aperçu, telle que l'éditeur la renvoie — corrigée de `champs`."""
    renvoyee = {
        champ: phase[champ]
        for champ in (
            "titre",
            "description",
            "offerte",
            "optionnelle",
            "nb_jeh",
            "semaine_debut",
            "semaine_fin",
            "intervenants",
        )
    }
    return {**renvoyee, **champs}


def _livrable(livrable: dict[str, Any], **champs: Any) -> dict[str, Any]:
    renvoye = {
        champ: livrable[champ]
        for champ in ("id", "nom", "format", "fonctionnalites", "utilisation", "ressources")
    }
    return {**renvoye, "phase": livrable["phase"], **champs}


def _corriger(client, entetes, etude, **corps: Any):
    return client.post(f"{RACINE}/{etude.id}/corriger", headers=entetes, json=corps)


def test_pha04_le_prix_du_jeh_se_corrige_dans_l_apercu(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice
):
    """PHA-04, PHA-06 : le prix d'une phase se corrige sans réimporter le document — saisi, la
    phase sort de l'avertissement ; vide (`null`), elle reprend le prix par défaut ; omis, elle
    garde le sien. Transaction sans montant : rien ne s'y compare."""
    hubspot(proprietes={"montant_total_sans_frais": "", "amount": ""})
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    _deposer(client, entetes_manage, etude)
    cadrage, integration = _apercu(client, entetes_manage, etude)["phases"]

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        phases=[_phase(cadrage, prix_jeh=500), _phase(integration)],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [p["prix_jeh"] for p in corps["apercu"]["json_etude"]["phases"]] == [500.0, 450.0]
    assert corps["prix_jeh_defaut"]["phases"] == [2]

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        phases=[_phase(cadrage, prix_jeh=None), _phase(integration, prix_jeh=480.5)],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [p["prix_jeh"] for p in corps["apercu"]["json_etude"]["phases"]] == [450.0, 480.5]
    assert corps["prix_jeh_defaut"]["phases"] == [1]


@pytest.mark.parametrize("prix", [-1, 450.001, 5000.01])
def test_pha04_un_prix_du_jeh_corrige_hors_bornes_est_refuse(client, entetes_manage, prete, prix):
    """Un prix négatif, au-delà du maximum ou au millième est refusé au bord (422). Un prix
    nul, lui, est admis : 0 = offert (GEN-16)."""
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[_phase(cadrage, prix_jeh=prix), _phase(integration)],
    )

    assert reponse.status_code == 422, reponse.text


def test_pha04_corriger_un_titre_garde_le_prix_par_defaut_de_l_apercu(
    client, entetes_manage, prete, db: Session
):
    """Le prix du JEH par défaut change dans les Paramètres après l'analyse : corriger un titre,
    prix vides comme les renvoie la carte, garde le prix montré par l'aperçu — la transaction,
    vendue à ce prix, ne contredit pas la correction (PHA-04, PHA-06)."""
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]
    db.add(Parametre(cle=parametres.CLE_PRIX_JEH_DEFAUT, valeur=500))
    db.commit()

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[
            _phase(cadrage, titre="Cadrage", prix_jeh=None),
            _phase(integration, prix_jeh=None),
        ],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert [p["prix_jeh"] for p in corps["apercu"]["json_etude"]["phases"]] == [450.0, 450.0]
    assert corps["prix_jeh_defaut"]["prix_jeh"] == 450.0


def test_pha06_les_limites_d_un_livrable_se_corrigent_dans_l_apercu(
    client, entetes_manage, prete, db: Session
):
    """Saisies sur l'aperçu d'une analyse, les limites d'un livrable sont resservies avec lui,
    puis portées par le JSON à l'application."""
    (site,) = _apercu(client, entetes_manage, prete)["livrables"]
    assert site["limites"] is None
    limites = "Hébergement\nMaintenance"

    reponse = _corriger(client, entetes_manage, prete, livrables=[_livrable(site, limites=limites)])

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["apercu"]["json_etude"]["livrables"][0]["limites"] == limites
    assert _apercu(client, entetes_manage, prete)["livrables"][0]["limites"] == limites
    applique = client.post(f"{RACINE}/{prete.id}/appliquer", headers=entetes_manage)
    assert applique.status_code == 200, applique.text
    assert json_etude_de(db, prete)["livrables"][0]["limites"] == limites


def test_pha06_l_apercu_corrige_puis_confirme_ecrit_la_correction(
    client, entetes_manage, prete, db: Session
):
    """PHA-06 corrigeable (GEN-17) : l'aperçu reflète la correction, le JSON reste inchangé
    jusqu'à la confirmation, qui écrit exactement l'aperçu corrigé."""
    apercu = _apercu(client, entetes_manage, prete)
    cadrage, integration = apercu["phases"]
    (site,) = apercu["livrables"]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[
            _phase(cadrage, titre="Cadrage", nb_jeh=10, optionnelle=False),
            _phase(integration, nb_jeh=10),
        ],
        livrables=[
            _livrable(site, nom="Site vitrine responsive"),
            {"nom": "Documentation", "format": "PDF", "phase": 2},
        ],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "prete"
    corrige = corps["apercu"]["json_etude"]
    assert [(p["titre"], p["nb_jeh"]) for p in corrige["phases"]] == [
        ("Cadrage", 10),
        ("Intégration et recette", 10),
    ]
    assert [liv["nom"] for liv in corrige["livrables"]] == [
        "Site vitrine responsive",
        "Documentation",
    ]
    assert corrige["totaux"]["nb_jeh_total"] == 20
    # Rien n'est écrit au JSON avant la confirmation.
    assert json_etude_de(db, prete)["phases"] == []
    (entree,) = evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION)
    assert entree.details["listes"] == ["phases", "livrables"]

    applique = client.post(f"{RACINE}/{prete.id}/appliquer", headers=entetes_manage)

    assert applique.status_code == 200, applique.text
    payload = json_etude_de(db, prete)
    assert [(p["titre"], p["nb_jeh"]) for p in payload["phases"]] == [
        ("Cadrage", 10),
        ("Intégration et recette", 10),
    ]
    assert [(liv["nom"], liv["phase"]) for liv in payload["livrables"]] == [
        ("Site vitrine responsive", 2),
        ("Documentation", 2),
    ]
    assert all(liv["id"] for liv in payload["livrables"])
    assert payload["totaux"]["jeh_par_intervenant"] == [{"hubspot_contact_id": "C-1", "nb_jeh": 20}]


def test_pha06_les_elements_client_se_corrigent_avec_leurs_phases(
    client, entetes_manage, prete, db: Session
):
    """GEN-16 : l'aperçu corrige les éléments client et leurs phases. Un élément rattaché à
    aucune phase est un manque bloquant (PHA-10) : la correction qui en ajoute un à une
    analyse prête est refusée, sans rien écrire ; rattaché, il s'applique sans incohérence."""
    (charte,) = _apercu(client, entetes_manage, prete)["elements_client"]
    assert charte["phases"] == [1]
    hebergement = {"nom": "Accès à l'hébergement"}

    refus = _corriger(
        client,
        entetes_manage,
        prete,
        elements_client=[{**charte, "phases": [1, 2]}, hebergement],
    )

    assert refus.status_code == 422, refus.text
    assert refus.json()["error"]["message"] == (
        "Rattachez l'élément « Accès à l'hébergement » à au moins une phase."
    )
    assert _apercu(client, entetes_manage, prete)["elements_client"] == [charte]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        elements_client=[{**charte, "phases": [1, 2]}, {**hebergement, "phases": [2]}],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "prete"
    corrige = corps["apercu"]["json_etude"]["elements_client"]
    assert [(e["nom"], e["phases"]) for e in corrige] == [
        ("Chartre graphique", [1, 2]),
        ("Accès à l'hébergement", [2]),
    ]
    (entree,) = evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION)
    assert entree.details["listes"] == ["elements_client"]

    applique = client.post(f"{RACINE}/{prete.id}/appliquer", headers=entetes_manage)

    assert applique.status_code == 200, applique.text
    elements = json_etude_de(db, prete)["elements_client"]
    assert [e["phases"] for e in elements] == [[1, 2], [2]]
    assert incoherences.ouvertes_pour_transaction(db, prete.hubspot_deal_id) == []


def test_pha10_rattacher_un_element_ne_permet_pas_d_en_detacher_un_autre(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice
):
    """Les éléments se reconnaissent à leur nom : en rattacher un et détacher l'autre ajoute un
    bloquant, refusé en le nommant, même si leur nombre ne change pas."""
    fiche = extraction_complete()
    charte = fiche["elements_client"][0]
    fiche["elements_client"] = [
        {**charte, "nom": "A", "phases": []},
        {**charte, "nom": "B", "phases": [1]},
    ]
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))
    _deposer(client, entetes_manage, etude)

    refus = _corriger(
        client,
        entetes_manage,
        etude,
        elements_client=[
            {**charte, "nom": "A", "phases": [1]},
            {**charte, "nom": "B", "phases": []},
        ],
    )

    assert refus.status_code == 422, refus.text
    assert refus.json()["error"]["message"] == "Rattachez l'élément « B » à au moins une phase."


def test_pha10_donner_ses_premieres_phases_n_oblige_pas_a_tout_rattacher(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice
):
    """Un résultat sans phase n'avait rien à quoi rattacher : la correction qui lui en donne
    s'enregistre, ses éléments restent à rattacher un à un."""
    fiche = extraction_complete()
    fiche["phases"] = []
    fiche["livrables"][0]["phase"] = None
    fiche["elements_client"][0]["phases"] = []
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))
    _deposer(client, entetes_manage, etude)
    resultat = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"][
        "resultat"
    ]

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        phases=[
            {"origine": None, "titre": "Cadrage", "nb_jeh": 8, "semaine_debut": 1, "semaine_fin": 2}
        ],
        livrables=resultat["livrables"],
        elements_client=resultat["elements_client"],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "incomplete"
    assert [manque["champ"] for manque in corps["manques"]] == [
        "livrables[0].phase",
        "elements_client[0].phases",
    ]


def test_pha10_un_element_client_que_le_document_ne_rattache_pas_se_complete_avant_d_appliquer(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """GEN-16, PHA-10 : une CE qui liste ses prérequis pour toute l'étude laisse leurs phases
    vides. L'analyse est incomplète — elle ne s'applique pas, l'incohérence n'a pas lieu —, sa
    ligne « À compléter » ouvre l'élément, et l'élément rattaché la rend prête."""
    fiche = extraction_complete()
    fiche["elements_client"][0]["phases"] = []
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(fiche))
    _deposer(client, entetes_manage, etude)

    analyse = client.get(f"{RACINE}/{etude.id}", headers=entetes_manage).json()["analyse"]
    assert analyse["etat"] == "incomplete"
    (manque,) = analyse["manques"]
    assert (manque["champ"], manque["bloquant"], manque["cible"]) == (
        "elements_client[0].phases",
        True,
        {"type": "element_client", "rang": 0},
    )
    applique = client.post(f"{RACINE}/{etude.id}/appliquer", headers=entetes_manage)
    assert applique.status_code == 409, applique.text

    (element,) = analyse["resultat"]["elements_client"]
    reponse = _corriger(client, entetes_manage, etude, elements_client=[{**element, "phases": [1]}])

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "prete"
    assert reponse.json()["manques"] == []


def test_pha06_une_phase_s_ajoute_a_l_apercu_et_s_applique(
    client, entetes_manage, prete, db: Session
):
    """Décision du 2026-10-27 : l'aperçu ajoute une phase. Elle n'a ni prix ni dates du
    document, les phases en place gardent les leurs, et un livrable la désigne par son numéro."""
    apercu = _apercu(client, entetes_manage, prete)
    cadrage, integration = apercu["phases"]
    (site,) = apercu["livrables"]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[
            _phase(cadrage, origine=1),
            _phase(integration, origine=2, nb_jeh=9, semaine_fin=9),
            {
                "origine": None,
                "titre": "Formation",
                "nb_jeh": 3,
                "semaine_debut": 10,
                "semaine_fin": 11,
            },
        ],
        livrables=[_livrable(site), {"nom": "Guide d'administration", "phase": 3}],
        elements_client=apercu["elements_client"],
    )

    assert reponse.status_code == 200, reponse.text
    corrige = reponse.json()["apercu"]["json_etude"]
    assert [(p["numero"], p["titre"], p["nb_jeh"]) for p in corrige["phases"]] == [
        (1, "Cadrage et maquettes", 8),
        (2, "Intégration et recette", 9),
        (3, "Formation", 3),
    ]
    assert corrige["totaux"]["nb_jeh_total"] == 20

    applique = client.post(f"{RACINE}/{prete.id}/appliquer", headers=entetes_manage)

    assert applique.status_code == 200, applique.text
    payload = json_etude_de(db, prete)
    assert [(p["numero"], p["semaine_debut"]) for p in payload["phases"]] == [
        (1, 1),
        (2, 5),
        (3, 10),
    ]
    assert [(liv["nom"], liv["phase"]) for liv in payload["livrables"]] == [
        ("Site vitrine", 2),
        ("Guide d'administration", 3),
    ]


def test_pha06_une_phase_se_retire_de_l_apercu_et_les_suivantes_sont_renumerotees(
    client, entetes_manage, prete, db: Session
):
    """La phase 1 retirée : la phase 2 devient la phase 1, avec ses semaines, et les
    rattachements envoyés désignent ce nouveau numéro."""
    apercu = _apercu(client, entetes_manage, prete)
    _, integration = apercu["phases"]
    (site,) = apercu["livrables"]
    (charte,) = apercu["elements_client"]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[_phase(integration, origine=2, nb_jeh=20)],
        livrables=[_livrable(site, phase=1)],
        elements_client=[{**charte, "phases": [1]}],
    )

    assert reponse.status_code == 200, reponse.text
    corrige = reponse.json()["apercu"]["json_etude"]
    assert [(p["numero"], p["titre"], p["semaine_debut"]) for p in corrige["phases"]] == [
        (1, "Intégration et recette", 5),
    ]
    assert [liv["phase"] for liv in corrige["livrables"]] == [1]
    assert [e["phases"] for e in corrige["elements_client"]] == [[1]]
    assert analyse_de(db, prete).etat == "prete"


def test_pha06_des_phases_toutes_ajoutees_ne_reprennent_rien_des_phases_retirees(
    client, entetes_manage, prete
):
    """Deux phases retirées, deux ajoutées : aucune origine non nulle, mais le client l'a
    écrite — les phases ajoutées sont créées, sans les dates ni le prix des phases retirées."""
    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[
            {"origine": None, "titre": "Audit", "nb_jeh": 8, "semaine_debut": 1, "semaine_fin": 3},
            {
                "origine": None,
                "titre": "Refonte",
                "nb_jeh": 12,
                "semaine_debut": 4,
                "semaine_fin": 9,
            },
        ],
        livrables=[],
        elements_client=[],
    )

    assert reponse.status_code == 200, reponse.text
    phases = reponse.json()["apercu"]["json_etude"]["phases"]
    assert [(p["titre"], p["semaine_fin"], p["description"]) for p in phases] == [
        ("Audit", 3, None),
        ("Refonte", 9, None),
    ]


@pytest.mark.parametrize(
    "origines",
    [pytest.param((1, 1), id="citee-deux-fois"), pytest.param((1, 3), id="inconnue")],
)
def test_pha06_une_origine_qui_ne_designe_pas_une_phase_en_place_est_refusee(
    client, entetes_manage, prete, db: Session, origines
):
    avant = analyse_de(db, prete).resultat
    phases = _apercu(client, entetes_manage, prete)["phases"]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[_phase(phase, origine=o) for phase, o in zip(phases, origines, strict=True)],
        livrables=[],
        elements_client=[],
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["details"]["errors"][0]["type"] == "nombre_de_phases"
    assert analyse_de(db, prete).resultat == avant


def test_pha06_une_phase_ajoutee_sans_semaines_est_refusee(
    client, entetes_manage, prete, db: Session
):
    """Enregistrée, elle laisserait l'analyse prête sans aperçu : refusée, phase nommée."""
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[
            _phase(cadrage, origine=1),
            _phase(integration, origine=2, nb_jeh=9),
            {"origine": None, "titre": "Formation", "nb_jeh": 3},
        ],
        livrables=[],
        elements_client=[],
    )

    assert reponse.status_code == 422
    assert "La phase 3" in erreur(reponse)["message"]
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION) == []


@pytest.mark.parametrize(
    ("corps", "message"),
    [
        pytest.param(
            {"phases": "aucune", "livrables": [], "elements_client": []},
            "Gardez au moins une phase.",
            id="aucune-phase",
        ),
        pytest.param(
            {"phases": "partielles", "livrables": [], "elements_client": []},
            "Chaque phase dit de quelle phase elle vient",
            id="origines-partielles",
        ),
        pytest.param(
            {"phases": "modulables"},
            "s'envoient avec les livrables et les éléments client",
            id="listes-omises",
        ),
    ],
)
def test_pha06_des_phases_modulables_mal_formees_sont_refusees(
    client, entetes_manage, prete, db: Session, corps, message
):
    """Toutes refusées sans rien écrire : aucune phase ; une origine sur une phase et pas sur
    l'autre, qui ferait prendre la seconde pour une phase ajoutée ; des rattachements omis,
    qui garderaient leurs numéros d'avant la renumérotation."""
    avant = analyse_de(db, prete).resultat
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]
    phases = {
        "aucune": [],
        "partielles": [_phase(cadrage, origine=1), _phase(integration)],
        "modulables": [_phase(integration, origine=2, nb_jeh=20)],
    }

    reponse = _corriger(
        client, entetes_manage, prete, **{**corps, "phases": phases[corps["phases"]]}
    )

    assert reponse.status_code == 422
    assert message in erreur(reponse)["message"]
    assert analyse_de(db, prete).resultat == avant


def test_15_40_une_correction_des_jeh_vendus_n_est_pas_contredite_par_la_transaction(
    client, entetes_manage, prete, db: Session
):
    """25 JEH contre 20 vendus : le phasage détermine les JEH et le prix, que son application
    écrira dans HubSpot (§15.39) — la transaction ne refuse plus la correction."""
    apercu = _apercu(client, entetes_manage, prete)

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[_phase(apercu["phases"][0], nb_jeh=13), _phase(apercu["phases"][1])],
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["etat"] == "prete"
    assert reponse.json()["apercu"]["json_etude"]["totaux"]["nb_jeh_factures"] == 25
    assert len(evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION)) == 1


def test_pha05_avec_deux_intervenants_la_correction_porte_la_repartition(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """La répartition des JEH fait partie de la phase corrigée (GEN-17 amendé) : une phase qui
    ne tombe pas juste est refusée comme une saisie de répartition (PHA-05)."""
    hubspot(contacts=(JEANNE, PAUL))
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude).status_code == 200
    repartie = client.post(
        f"{RACINE}/{etude.id}/repartir",
        headers=entetes_manage,
        json={"phases": REPARTITION_JEANNE_PAUL},
    )
    assert repartie.json()["etat"] == "prete", repartie.text
    cadrage, integration = _apercu(client, entetes_manage, etude)["phases"]

    fausse = _corriger(
        client,
        entetes_manage,
        etude,
        phases=[
            _phase(cadrage, intervenants=[{"hubspot_contact_id": "C-1", "nb_jeh": 2}]),
            _phase(integration),
        ],
    )
    assert fausse.status_code == 422
    assert "Phase 1" in fausse.text

    juste = _corriger(
        client,
        entetes_manage,
        etude,
        phases=[
            _phase(
                cadrage,
                intervenants=[
                    {"hubspot_contact_id": "C-1", "nb_jeh": 2},
                    {"hubspot_contact_id": "C-2", "nb_jeh": 6},
                ],
            ),
            _phase(integration),
        ],
    )
    assert juste.status_code == 200, juste.text
    assert juste.json()["apercu"]["json_etude"]["phases"][0]["intervenants"] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 2},
        {"hubspot_contact_id": "C-2", "nb_jeh": 6},
    ]
    assert analyse_de(db, etude).repartition[0] == [
        {"hubspot_contact_id": "C-1", "nb_jeh": 2},
        {"hubspot_contact_id": "C-2", "nb_jeh": 6},
    ]


def test_pha05_un_intervenant_ajoute_dans_hubspot_apres_l_analyse_compte_a_la_correction(
    client, entetes_manage, prete, hubspot, db: Session
):
    """Jeanne seule à l'analyse, Paul associé ensuite dans HubSpot : la correction relit la
    transaction, et la répartition qu'elle porte s'applique — le complément du dernier
    contrôle, à un intervenant, ne la fait plus ignorer."""
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]
    hubspot(contacts=(JEANNE, PAUL))
    repartition = [
        {"hubspot_contact_id": "C-1", "nb_jeh": 2},
        {"hubspot_contact_id": "C-2", "nb_jeh": 6},
    ]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[_phase(cadrage, intervenants=repartition), _phase(integration)],
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["apercu"]["json_etude"]["phases"][0]["intervenants"] == repartition
    assert analyse_de(db, prete).repartition[0] == repartition


def test_pha05_un_intervenant_retire_dans_hubspot_apres_l_analyse_ne_demande_plus_de_repartition(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Jeanne et Paul à l'analyse, Paul retiré ensuite dans HubSpot : Jeanne seule réalise tous
    les JEH. Une répartition qui ne tombe plus juste n'est pas refusée tant qu'elle ne cite
    plus Paul, et n'est pas gardée."""
    hubspot(contacts=(JEANNE, PAUL))
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude).status_code == 200
    repartie = client.post(
        f"{RACINE}/{etude.id}/repartir",
        headers=entetes_manage,
        json={"phases": REPARTITION_JEANNE_PAUL},
    )
    assert repartie.json()["etat"] == "prete", repartie.text
    avant = analyse_de(db, etude).repartition
    cadrage, integration = _apercu(client, entetes_manage, etude)["phases"]
    hubspot(contacts=(JEANNE,))

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        phases=[
            _phase(cadrage, intervenants=[{"hubspot_contact_id": "C-1", "nb_jeh": 2}]),
            _phase(integration, intervenants=[]),
        ],
    )

    assert reponse.status_code == 200, reponse.text
    phases = reponse.json()["apercu"]["json_etude"]["phases"]
    assert [p["intervenants"] for p in phases] == [
        [{"hubspot_contact_id": "C-1", "nb_jeh": phase["nb_jeh"]}] for phase in phases
    ]
    assert analyse_de(db, etude).repartition == avant


def _refus_repartition(reponse) -> None:
    """Le refus d'une répartition qui ne couvre pas les intervenants de la transaction relue."""
    assert reponse.status_code == 409, reponse.text
    details = erreur(reponse)["details"]
    assert details["raison"] == "correction_incoherente"
    assert details["ecarts"] == ["repartition_a_saisir"]


def test_pha05_une_correction_qui_oublie_l_intervenant_ajoute_dans_hubspot_est_refusee(
    client, entetes_manage, prete, hubspot, db: Session
):
    """Jeanne seule à l'analyse, Paul associé ensuite : la saisie d'avant, Jeanne seule, tombe
    juste mais oublie Paul — refus `409`, sans rien garder."""
    avant = analyse_de(db, prete).resultat
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]
    hubspot(contacts=(JEANNE, PAUL))

    reponse = _corriger(
        client, entetes_manage, prete, phases=[_phase(cadrage), _phase(integration)]
    )

    _refus_repartition(reponse)
    analyse = analyse_de(db, prete)
    assert (analyse.etat, analyse.resultat, analyse.repartition) == ("prete", avant, None)
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION) == []


def test_pha05_tout_a_jeanne_avec_paul_cite_a_zero_est_accepte(
    client, entetes_manage, prete, hubspot, db: Session
):
    """Décision du 2026-10-21 : la correction cite chaque intervenant de la transaction relue,
    0 JEH compris, comme la fenêtre de répartition. « Tout à Jeanne », Paul cité à 0, est
    accepté ; la saisie gardée le cite, le JSON d'étude ne lui donne aucune phase."""
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]
    hubspot(contacts=(JEANNE, PAUL))
    repartition = [
        [
            {"hubspot_contact_id": "C-1", "nb_jeh": phase["nb_jeh"]},
            {"hubspot_contact_id": "C-2", "nb_jeh": 0},
        ]
        for phase in (cadrage, integration)
    ]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[
            _phase(cadrage, intervenants=repartition[0]),
            _phase(integration, intervenants=repartition[1]),
        ],
    )

    assert reponse.status_code == 200, reponse.text
    assert [p["intervenants"] for p in reponse.json()["apercu"]["json_etude"]["phases"]] == [
        [{"hubspot_contact_id": "C-1", "nb_jeh": phase["nb_jeh"]}]
        for phase in (cadrage, integration)
    ]
    assert analyse_de(db, prete).repartition == repartition


def test_pha05_une_correction_qui_cite_a_zero_un_contact_hors_transaction_est_acceptee(
    client, entetes_manage, prete, hubspot, db: Session
):
    """Transaction relue : Jeanne et Lou. Paul, qui n'en est pas, encore cité à 0 partout ne
    réalise rien — il ne compte pas, comme pour `repartir` ; Lou, cité à 0, couvre la
    transaction. La saisie gardée ne cite plus Paul : s'il revient dans HubSpot, elle l'omet
    et la répartition est redemandée, au lieu de le reprendre à 0."""
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]
    hubspot(contacts=(JEANNE, LOU))

    def repartition(phase: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            {"hubspot_contact_id": "C-1", "nb_jeh": phase["nb_jeh"]},
            {"hubspot_contact_id": "C-2", "nb_jeh": 0},
            {"hubspot_contact_id": "C-3", "nb_jeh": 0},
        ]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[
            _phase(cadrage, intervenants=repartition(cadrage)),
            _phase(integration, intervenants=repartition(integration)),
        ],
    )

    assert reponse.status_code == 200, reponse.text
    assert analyse_de(db, prete).repartition == [
        [
            {"hubspot_contact_id": "C-1", "nb_jeh": phase["nb_jeh"]},
            {"hubspot_contact_id": "C-3", "nb_jeh": 0},
        ]
        for phase in (cadrage, integration)
    ]

    hubspot(contacts=(JEANNE, PAUL, LOU))
    reponse = client.post(f"{RACINE}/{prete.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    analyse = analyse_de(db, prete)
    assert analyse.etat == "en_attente"
    assert [ecart["valeurs"]["etic_docs"] for ecart in analyse.ecarts] == ["intervenant_omis"]


def test_pha05_une_phase_fausse_est_refusee_sur_le_champ_avant_la_couverture(
    client, entetes_manage, prete, hubspot, db: Session
):
    """Une phase qui ne tombe pas juste ET un contact retiré qui réalise des JEH : le refus
    est celui du champ `phases` (`422`), qui nomme la phase, avant le `409` de la
    couverture."""
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]
    hubspot(contacts=(JEANNE, PAUL))

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[
            _phase(
                cadrage,
                intervenants=[
                    {"hubspot_contact_id": "C-1", "nb_jeh": cadrage["nb_jeh"] + 1},
                    {"hubspot_contact_id": "C-2", "nb_jeh": 0},
                ],
            ),
            _phase(
                integration,
                intervenants=[{"hubspot_contact_id": "C-9", "nb_jeh": integration["nb_jeh"]}],
            ),
        ],
    )

    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["loc"][-1] == "phases"
    assert analyse_de(db, prete).repartition is None


def test_pha05_une_correction_qui_cite_l_intervenant_retire_dans_hubspot_est_refusee(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    """Jeanne et Paul à l'analyse, Paul retiré ensuite : la saisie qui lui donne encore des
    JEH est refusée, même si Jeanne reste seule intervenante — rien n'est gardé."""
    hubspot(contacts=(JEANNE, PAUL))
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude).status_code == 200
    repartie = client.post(
        f"{RACINE}/{etude.id}/repartir",
        headers=entetes_manage,
        json={"phases": REPARTITION_JEANNE_PAUL},
    )
    assert repartie.json()["etat"] == "prete", repartie.text
    avant = analyse_de(db, etude).repartition
    cadrage, integration = _apercu(client, entetes_manage, etude)["phases"]
    hubspot(contacts=(JEANNE,))

    reponse = _corriger(
        client, entetes_manage, etude, phases=[_phase(cadrage), _phase(integration)]
    )

    _refus_repartition(reponse)
    assert analyse_de(db, etude).repartition == avant
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION) == []


def test_pha06_une_analyse_en_attente_ne_se_corrige_pas(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude).status_code == 200
    assert analyse_de(db, etude).etat == "en_attente"

    reponse = _corriger(client, entetes_manage, etude, livrables=[])

    assert reponse.status_code == 409
    assert erreur(reponse)["details"]["raison"] == "analyse_non_prete"


def test_pha06_la_carte_corrige_l_apercu(
    requete_carte, liaison_carte, entetes_write, client, entetes_manage, prete
):
    (site,) = _apercu(client, entetes_manage, prete)["livrables"]

    reponse = requete_carte(
        CHEMIN_CARTE_CORRIGER,
        corps={
            "hubspot_deal_id": prete.hubspot_deal_id,
            "livrables": [_livrable(site, id=None, nom="Site")],
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert [liv["nom"] for liv in reponse.json()["apercu"]["livrables"]] == ["Site"]
