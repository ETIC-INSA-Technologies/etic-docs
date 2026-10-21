"""Aperçu de l'analyse de phasage corrigeable avant confirmation — PHA-06, GEN-17.

Le même éditeur que la fenêtre de génération (GEN-17) corrige le **résultat** d'une analyse
prête : l'aperçu servi en retour est recalculé, rien n'est écrit au JSON d'étude tant que la
confirmation n'a pas eu lieu, et la confirmation applique ce que l'aperçu corrigé montre.
Contrairement à la fenêtre de génération, une correction que la transaction contredit est
refusée sans rien enregistrer : c'est le garde-fou de l'analyse (PHA-04).

Mêmes doubles que `test_analyse_phasage.py` : fournisseur d'IA factice, Drive simulé, HubSpot au
niveau HTTP. La transaction vend 20 JEH (8 + 12) pour 6 400 €.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import AnalysePhasage, EtudeJson
from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import audit, incoherences
from tests.aides import erreur, evenements_audit
from tests.phasage_exemples import (
    JEANNE,
    PAUL,
    PDF_PHASAGE,
    REPARTITION_JEANNE_PAUL,
    extraction_complete,
    installateur_hubspot,
)

RACINE = "/api/v1/phasage"
CHEMIN_CARTE_CORRIGER = "/api/v1/carte/phasage/corriger"
LOU = ("C-3", ("Intervenant.e",), {"firstname": "Lou", "lastname": "Garnier"})


@pytest.fixture
def etude(make_etude):
    return make_etude(numero="0421", hubspot_deal_id="DEAL-0421")


@pytest.fixture
def hubspot(transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire):
    return installateur_hubspot(
        transaction_hubspot, contacts_hubspot, entreprise_hubspot, officiers_annuaire
    )


def _deposer(client, entetes, etude):
    return client.post(
        RACINE,
        headers=entetes,
        files={"fichier": ("phasage.pdf", PDF_PHASAGE, "application/pdf")},
        data={"etude_id": etude.id},
    )


@pytest.fixture
def prete(client, entetes_manage, etude, hubspot, drive_simule, ia_factice):
    """Une analyse prête, Jeanne seule intervenante : elle réalise tous les JEH."""
    hubspot()
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude).status_code == 200
    return etude


def _analyse(db: Session, etude) -> AnalysePhasage:
    db.expire_all()
    return db.query(AnalysePhasage).filter(AnalysePhasage.etude_id == etude.id).one()


def _json_etude(db: Session, etude) -> dict[str, Any]:
    db.expire_all()
    return dict(db.query(EtudeJson).filter(EtudeJson.etude_id == etude.id).one().payload)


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
    assert _json_etude(db, prete)["phases"] == []
    (entree,) = evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION)
    assert entree.details["listes"] == ["phases", "livrables"]

    applique = client.post(f"{RACINE}/{prete.id}/appliquer", headers=entetes_manage)

    assert applique.status_code == 200, applique.text
    payload = _json_etude(db, prete)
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
    """GEN-16, 2026-10-20 : l'aperçu corrige les éléments client et leurs phases. Un élément
    sans phase n'est pas un écart d'analyse — elle reste prête — mais, appliqué, une
    incohérence de phasage du JSON."""
    (charte,) = _apercu(client, entetes_manage, prete)["elements_client"]
    assert charte["phases"] == [1]

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        elements_client=[{**charte, "phases": [1, 2]}, {"nom": "Accès à l'hébergement"}],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["etat"] == "prete"
    corrige = corps["apercu"]["json_etude"]["elements_client"]
    assert [(e["nom"], e["phases"]) for e in corrige] == [
        ("Chartre graphique", [1, 2]),
        ("Accès à l'hébergement", []),
    ]
    (entree,) = evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION)
    assert entree.details["listes"] == ["elements_client"]

    applique = client.post(f"{RACINE}/{prete.id}/appliquer", headers=entetes_manage)

    assert applique.status_code == 200, applique.text
    elements = _json_etude(db, prete)["elements_client"]
    assert [e["phases"] for e in elements] == [[1, 2], []]
    (ouverte,) = incoherences.ouvertes_pour_transaction(db, prete.hubspot_deal_id)
    assert (ouverte.nature, ouverte.details["controles"]) == (
        "phasage_incoherent",
        ["element_client_sans_phase"],
    )


def test_pha04_une_correction_que_la_transaction_contredit_est_refusee_sans_rien_garder(
    client, entetes_manage, prete, db: Session
):
    """25 JEH contre 20 vendus : refus qui nomme l'écart, l'analyse reste prête et inchangée."""
    avant = _analyse(db, prete).resultat
    apercu = _apercu(client, entetes_manage, prete)

    reponse = _corriger(
        client,
        entetes_manage,
        prete,
        phases=[_phase(apercu["phases"][0], nb_jeh=13), _phase(apercu["phases"][1])],
    )

    assert reponse.status_code == 409
    corps = erreur(reponse)
    assert corps["details"]["raison"] == "correction_incoherente"
    assert corps["details"]["ecarts"]
    analyse = _analyse(db, prete)
    assert analyse.etat == "prete"
    assert analyse.resultat == avant
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION) == []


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
    assert _analyse(db, etude).repartition[0] == [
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
    assert _analyse(db, prete).repartition[0] == repartition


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
    avant = _analyse(db, etude).repartition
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
    assert _analyse(db, etude).repartition == avant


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
    avant = _analyse(db, prete).resultat
    cadrage, integration = _apercu(client, entetes_manage, prete)["phases"]
    hubspot(contacts=(JEANNE, PAUL))

    reponse = _corriger(
        client, entetes_manage, prete, phases=[_phase(cadrage), _phase(integration)]
    )

    _refus_repartition(reponse)
    analyse = _analyse(db, prete)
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
    assert _analyse(db, prete).repartition == repartition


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
    assert _analyse(db, prete).repartition == [
        [
            {"hubspot_contact_id": "C-1", "nb_jeh": phase["nb_jeh"]},
            {"hubspot_contact_id": "C-3", "nb_jeh": 0},
        ]
        for phase in (cadrage, integration)
    ]

    hubspot(contacts=(JEANNE, PAUL, LOU))
    reponse = client.post(f"{RACINE}/{prete.id}/appliquer", headers=entetes_manage)

    assert reponse.status_code == 409, reponse.text
    analyse = _analyse(db, prete)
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
    assert _analyse(db, prete).repartition is None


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
    avant = _analyse(db, etude).repartition
    cadrage, integration = _apercu(client, entetes_manage, etude)["phases"]
    hubspot(contacts=(JEANNE,))

    reponse = _corriger(
        client, entetes_manage, etude, phases=[_phase(cadrage), _phase(integration)]
    )

    _refus_repartition(reponse)
    assert _analyse(db, etude).repartition == avant
    assert evenements_audit(db, action=audit.ACTION_PHASAGE_CORRECTION) == []


def test_pha06_une_analyse_en_attente_ne_se_corrige_pas(
    client, entetes_manage, etude, hubspot, drive_simule, ia_factice, db: Session
):
    hubspot(contacts=())
    ia_factice.programmer(ExtractionPhasage.model_validate(extraction_complete()))
    assert _deposer(client, entetes_manage, etude).status_code == 200
    assert _analyse(db, etude).etat == "en_attente"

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
