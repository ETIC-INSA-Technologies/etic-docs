"""Fenêtre de correction des phases et des livrables à la génération — GEN-17, GEN-16, MET-20.

Critère d'acceptation de GEN-17 : « PVF avec un livrable renommé et un ajouté → document et JSON
portent les deux changements, l'écriture est journalisée ; PC avec une phase passée à 5 JEH →
correction enregistrée, incohérence annoncée, génération refusée jusqu'à ce que JSON et
transaction concordent, JSON recalculé. » S'y ajoutent les listes que fixe la nature (§5.7), les
identifiants de livrable conservés (MET-20), l'aperçu ouvert sur un contenu incohérent (MET-10)
et les refus.

Même dispositif que `test_generation.py` : HubSpot mocké au niveau HTTP, vrais clients Drive et
Docs/Slides sur les services Google simulés. La transaction vend 30 JEH à 410 €, soit 12 300 €
signés sans frais : une phase qui change de JEH la contredit.
"""

from __future__ import annotations

import copy
import logging
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from app.core import natures
from app.integrations.base import IntegrationError
from app.integrations.drive import MIME_DOCUMENT
from app.services import audit, etudes_json, incoherences, montants_hubspot, parametres
from tests import HOTE_HUBSPOT
from tests.aides import (
    erreur,
    evenements_audit,
    lectures_associations_contacts,
    lectures_etudes_json,
    lectures_transaction,
    rattacher_balise,
    requetes_sql,
)
from tests.aides_generation import RACINE_DRIVE, simulation_reussie, type_pc_simple
from tests.conftest import CHEMIN_CARTE_CONTENU, CHEMIN_CARTE_CONTEXTE, CHEMIN_LIGNES
from tests.test_generation_composee import _template_pvf

CORRECTION = "/api/v1/generation/correction"
SIMULATION = "/api/v1/generation/simulation"
GENERATION = "/api/v1/generation"
CHEMIN_CARTE_CORRECTION = "/api/v1/carte/generation/correction"
CHEMIN_CARTE_SIMULATION = "/api/v1/carte/generation/simulation"
DEAL = "DEAL-0421"
INTERVENANT = "C-INTERVENANT"

TRANSACTION = {
    "amount": "13790",
    "montant_total_sans_frais": "12300",
    "nombre_de_jeh": "30",
    "frais_de_gestion": "1360",
    "eco_participation": "130",
    "date_signature": "2026-01-07",
    "date_de_fin": "2026-04-29",
}
CONTACTS = (
    (INTERVENANT, ("Intervenant.e",), {"firstname": "Jeanne", "lastname": "Martin"}),
    ("C-SIGNATAIRE", ("Signataire",), {"firstname": "Paul", "lastname": "Durand"}),
)
PHASES = [
    {
        "numero": 1,
        "titre": "Réalisation",
        "description": "Développement du site.",
        "nb_jeh": 30,
        "prix_jeh": 410.0,
        "semaine_debut": 1,
        "semaine_fin": 6,
        "intervenants": [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 30}],
    }
]
LIVRABLES = [
    {"nom": "Maquettes", "phase": 1, "format": "Figma"},
    {"nom": "Site", "phase": 1, "format": "Web"},
]
#: La phase que l'aperçu d'une PC sert à la fenêtre pour l'étude de la fixture `etude` —
#: `test_gen17_l_apercu_d_une_pc_sert_les_phases_et_les_livrables_pre_remplis` la compare à
#: l'aperçu réel. Les tests de correction la renvoient corrigée sans rouvrir l'aperçu.
PHASE_SERVIE: dict[str, Any] = {
    "numero": 1,
    "titre": "Réalisation",
    "description": "Développement du site.",
    "offerte": False,
    "optionnelle": False,
    "nb_jeh": 30,
    "semaine_debut": 1,
    "semaine_fin": 6,
    "intervenants": [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 30}],
}


@pytest.fixture(autouse=True)
def _sources(
    transaction_hubspot_modifiable,
    contacts_hubspot,
    entreprise_hubspot,
    officiers_annuaire,
    docs_slides_simule,
) -> None:
    # Une correction des phases écrit les lignes et les montants dans la transaction (§15.41).
    transaction_hubspot_modifiable(TRANSACTION)
    contacts_hubspot(CONTACTS)
    entreprise_hubspot("E-1", proprietes={"name": "Cliente SA"})
    officiers_annuaire()


@pytest.fixture
def type_pc(db: Session, type_reference, drive_simule):
    """La proposition commerciale de référence : elle corrige phases et livrables."""
    return type_pc_simple(db, type_reference, drive_simule)


@pytest.fixture
def type_pvf(db: Session, type_reference, drive_simule):
    """Le PVF de référence, dont le template Docs porte le tableau des livrables (GEN-10)."""
    type_document = type_reference(
        "PVF",
        template_drive_file_id=drive_simule.deposer_template(
            "Modèle PVF", racine=RACINE_DRIVE, mime_type=MIME_DOCUMENT, structure=_template_pvf()
        ),
    )
    rattacher_balise(db, type_document, "numero", "etude.numero")
    return type_document


def _lire(client, entetes, etude_id: int) -> dict[str, Any]:
    reponse = client.get(f"/api/v1/etudes/{etude_id}/json", headers=entetes)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["payload"]


@pytest.fixture
def etude(client, entetes_manage, make_etude):
    """Une étude synchronisée, dont le phasage appliqué concorde avec la transaction."""
    etude = make_etude(numero="0421", hubspot_deal_id=DEAL)
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text
    # La resynchronisation rend le JSON d'étude comme sa lecture : pas de `GET` de plus.
    lu = reponse.json()
    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={
            "payload": {**lu["payload"], "phases": PHASES, "livrables": LIVRABLES},
            "confirmation": True,
            "updated_at_lu": lu["updated_at"],
        },
        headers=entetes_manage,
    )
    assert reponse.status_code == 200, reponse.text
    return etude


def _demande(apercu: dict[str, Any], sorte: str) -> dict[str, Any]:
    (demande,) = [d for d in apercu["demandes"] if d["sorte"] == sorte]
    return demande


def _corriger(client, entetes, etude, type_document, **corps: Any):
    return client.post(
        CORRECTION,
        headers=entetes,
        json={
            "etude_id": etude.id,
            "type_document_id": type_document.id,
            "confirmation": True,
            **corps,
        },
    )


def _phase_corrigee(phase: dict[str, Any], **champs: Any) -> dict[str, Any]:
    """Une phase de l'aperçu, renvoyée telle que l'éditeur la renvoie — corrigée de `champs`.

    Copie profonde : `PHASE_SERVIE` est partagée par tous les tests du module, et un test qui
    retoucherait la phase rendue (ses intervenants) ne doit pas changer celle des suivants."""
    corrigee = {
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
    return copy.deepcopy({**corrigee, **champs})


# --- Les listes que fixe la nature (§5.7) --------------------------------------------------


@pytest.mark.parametrize(
    ("nature", "listes"),
    [
        ("PC", ("phases", "livrables", "elements_client")),
        ("CE", ("phases", "livrables", "elements_client")),
        ("BC", ("phases", "livrables", "elements_client")),
        ("PVF", ("livrables",)),
        ("PVFR", ()),
        ("RM", ()),
        (None, ()),
    ],
)
def test_gen17_les_listes_corrigees_suivent_la_nature(nature, listes) -> None:
    """Tableau des natures de §5.7 : le registre le dit, aucun code n'est comparé ailleurs."""
    assert natures.listes_corrigees(nature) == listes


def test_gen17_l_apercu_d_une_pc_sert_les_phases_et_les_livrables_pre_remplis(
    client, entetes_manage, etude, type_pc
):
    apercu = simulation_reussie(client, entetes_manage, etude, type_pc)

    # L'acompte d'abord (GEN-18, §15.25), puis les listes corrigées.
    assert [d["sorte"] for d in apercu["demandes"]] == [
        "acompte",
        "phases",
        "livrables",
        "elements_client",
    ]
    phases = _demande(apercu, "phases")
    assert phases["intervenants"] == [INTERVENANT]
    assert phases["phases"] == [PHASE_SERVIE]
    livrables = _demande(apercu, "livrables")
    assert [(liv["nom"], liv["phase"], liv["format"]) for liv in livrables["livrables"]] == [
        ("Maquettes", 1, "Figma"),
        ("Site", 1, "Web"),
    ]
    assert all(liv["id"] for liv in livrables["livrables"])
    assert livrables["phases"] == [{"numero": 1, "titre": "Réalisation"}]
    elements = _demande(apercu, "elements_client")
    assert elements == {
        "sorte": "elements_client",
        "elements_client": [],
        "phases": [{"numero": 1, "titre": "Réalisation"}],
    }


def test_gen17_un_pvf_ne_fait_corriger_que_les_livrables(client, entetes_manage, etude, type_pvf):
    apercu = simulation_reussie(client, entetes_manage, etude, type_pvf)

    assert [d["sorte"] for d in apercu["demandes"]] == ["livrables"]


def test_gen17_sans_phasage_une_pc_n_a_rien_a_corriger(client, entetes_manage, make_etude, type_pc):
    """Les phases viennent du phasage (PHA-06) : la fenêtre ne les crée pas."""
    nue = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")

    apercu = simulation_reussie(client, entetes_manage, nue, type_pc)

    # Reste la fenêtre d'acompte, que la PC pose toujours (GEN-18, §15.25).
    assert [d["sorte"] for d in apercu["demandes"]] == ["acompte"]


def test_gen17_une_liste_que_l_apercu_ne_demande_pas_est_refusee_avant_hubspot(
    client, entetes_manage, make_etude, type_pc, respx_router, db: Session
):
    """La PC corrige les livrables, mais pas sur une étude sans phase : l'aperçu ne les demande
    pas, la correction les refuse — sans lire HubSpot ni rien écrire."""
    nue = make_etude(numero="0422", hubspot_deal_id="DEAL-0422")
    lectures_avant = lectures_transaction(respx_router, "DEAL-0422")

    reponse = _corriger(
        client, entetes_manage, nue, type_pc, livrables=[{"nom": "Maquettes", "phase": 1}]
    )

    assert reponse.status_code == 422, reponse.text
    corps = erreur(reponse)
    motif = corps["details"]["errors"][0]
    assert (motif["loc"], motif["type"]) == (["body", "livrables"], "liste_non_corrigee")
    assert "aucune phase" in corps["message"]
    assert lectures_transaction(respx_router, "DEAL-0422") == lectures_avant
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []


# --- CA de GEN-17 ---------------------------------------------------------------------------


def test_gen17_ca_un_pvf_au_livrable_renomme_et_ajoute_les_porte_dans_le_json_et_le_document(
    client, entetes_manage, etude, type_pvf, docs_slides_simule, db: Session
):
    type_document = type_pvf
    avant = _demande(simulation_reussie(client, entetes_manage, etude, type_document), "livrables")
    maquettes, site = avant["livrables"]

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_document,
        livrables=[
            maquettes,
            {**site, "nom": "Site responsive"},
            {"nom": "Guide d'utilisation", "format": "PDF", "phase": 1},
        ],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["incoherences_creees"] == []
    # L'aperçu recalculé : la fenêtre reste ouverte dessus, pré-remplie de la correction.
    apres = _demande(corps["apercu"], "livrables")
    assert [liv["nom"] for liv in apres["livrables"]] == [
        "Maquettes",
        "Site responsive",
        "Guide d'utilisation",
    ]
    assert corps["apercu"]["generation_possible"] is True

    livrables = _lire(client, entetes_manage, etude.id)["livrables"]
    assert [liv["nom"] for liv in livrables] == [
        "Maquettes",
        "Site responsive",
        "Guide d'utilisation",
    ]
    # MET-20 : le renommé garde son identifiant, l'ajouté en reçoit un neuf.
    assert [liv["id"] for liv in livrables[:2]] == [maquettes["id"], site["id"]]
    assert livrables[2]["id"] not in {maquettes["id"], site["id"], None}

    (entree,) = evenements_audit(db, action=audit.ACTION_JSON_CORRECTION)
    assert entree.details["type_code"] == "PVF"
    assert entree.details["listes"] == ["livrables"]
    assert entree.details["nb_livrables"] == 3

    generation = client.post(
        GENERATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_document.id},
    )
    assert generation.status_code == 201, generation.text
    texte = docs_slides_simule.texte(generation.json()["drive_file_id"])
    assert "Site responsive" in texte
    assert "Guide d'utilisation" in texte
    assert "PDF — étude 0421" in texte


def _generer(client, entetes, etude, type_document):
    return client.post(
        GENERATION,
        headers=entetes,
        json={"etude_id": etude.id, "type_document_id": type_document.id},
    )


def _discordance(apercu: dict[str, Any]) -> dict[str, Any]:
    """L'incohérence ouverte par laquelle l'aperçu dit un contenu incohérent (MET-10, GEN-17) —
    jamais déguisée en donnée manquante."""
    (ouverte,) = apercu["incoherences_ouvertes"]
    assert ouverte["nature"] == "contenu_incoherent"
    assert not [m for m in apercu["donnees_manquantes"] if m["cle"].startswith("phasage.")]
    return ouverte


def _texte(incoherence: dict[str, Any]) -> str:
    """L'écart et la consigne d'une incohérence rédigée, en un texte."""
    lignes = [
        f"{ligne['libelle']} : {ligne['etic_docs']} / {ligne['hubspot']}"
        for ligne in incoherence["comparaison"]
    ]
    return " ".join([*lignes, incoherence["message"]])


def test_gen17_la_correction_ne_resynchronise_qu_une_fois(
    client, entetes_manage, etude, type_pc, respx_router
):
    """L'aperçu recalculé reprend la ligne écrite et le client HubSpot de la resynchronisation,
    et ne rejoue que le contrôle d'incohérence : une lecture de la transaction, une des contacts
    associés, quatre lectures du JSON d'étude — le contrôle des listes envoyées, avant HubSpot, la
    resynchronisation, la ligne que la correction écrit, relue sous verrou, puis la
    resynchronisation qui suit l'écriture de la ligne de la phase dans HubSpot (§15.41), sur la
    transaction déjà lue."""
    phase = PHASE_SERVIE
    transaction_avant = lectures_transaction(respx_router, DEAL)
    contacts_avant = lectures_associations_contacts(respx_router, DEAL)

    with requetes_sql() as requetes:
        reponse = _corriger(
            client, entetes_manage, etude, type_pc, phases=[_phase_corrigee(phase, titre="Dev")]
        )

    assert reponse.status_code == 200, reponse.text
    assert lectures_transaction(respx_router, DEAL) == transaction_avant + 1
    assert lectures_associations_contacts(respx_router, DEAL) == contacts_avant + 1
    assert len(lectures_etudes_json(requetes)) == 4


def test_gen17_ca_une_pc_a_5_jeh_enregistre_la_correction_puis_refuse_la_generation(
    client, entetes_manage, etude, type_pc, db: Session, lignes_hubspot
):
    """Enregistrer, puis bloquer : la phase passée à 5 JEH part dans HubSpot — sa ligne, le
    montant total sans frais et les JEH (§15.41, MET-19) —, mais sa répartition, restée à 30,
    ne tombe plus juste : la génération est refusée tant qu'elle ne l'est pas."""
    phase = PHASE_SERVIE

    reponse = _corriger(
        client, entetes_manage, etude, type_pc, phases=[_phase_corrigee(phase, nb_jeh=5)]
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    # Correction enregistrée, incohérence annoncée, rédigée comme celle de l'édition (MET-17)…
    (annoncee,) = corps["incoherences_creees"]
    assert annoncee["nature_libelle"]
    assert annoncee["message"]
    ouvertes = [i.nature for i in incoherences.ouvertes_pour_transaction(db, DEAL)]
    assert ouvertes == ["contenu_incoherent"]
    # … et l'aperçu recalculé la dit : génération impossible, avec le motif, et la fenêtre de
    # correction toujours servie pour la réparer.
    apercu = corps["apercu"]
    assert apercu["generation_possible"] is False
    discordance = _discordance(apercu)
    # Rédigée comme l'écran des incohérences, et comme celle que la correction annonce.
    assert discordance["message"] == annoncee["message"]
    assert "Phase 1 : 30 JEH répartis sur 5." in _texte(discordance)
    assert _demande(apercu, "phases")["phases"][0]["nb_jeh"] == 5

    # JSON recalculé (MET-06), et HubSpot écrit : la ligne de la phase et les montants.
    payload = _lire(client, entetes_manage, etude.id)
    assert payload["phases"][0]["prix_phase"] == 2050.0
    assert payload["totaux"]["prix_total"] == 2050.0
    assert payload["totaux"]["nb_jeh_total"] == 5
    # Ce que la fenêtre ne corrige pas reste celui du JSON.
    assert payload["phases"][0]["prix_jeh"] == 410.0
    (ligne_phase,) = [
        ligne for ligne in lignes_hubspot[DEAL].values() if ligne["numero_de_phase"] == "1"
    ]
    assert (ligne_phase["quantity"], ligne_phase["price"]) == ("5", "410")
    assert payload["phases"][0]["hubspot_line_item_id"] in lignes_hubspot[DEAL]
    assert payload["transaction"]["montant_total_sans_frais"] == 2050.0
    assert payload["transaction"]["nombre_de_jeh"] == 5
    (entree,) = evenements_audit(db, action=audit.ACTION_JSON_CORRECTION)
    assert entree.details["incoherences"] == ["contenu_incoherent"]

    # La génération est refusée comme toute action sur une étude incohérente (MET-10) : rien
    # n'est créé.
    refus = _generer(client, entetes_manage, etude, type_pc)
    assert refus.status_code == 409, refus.text
    assert erreur(refus)["details"]["raison"] == "etude_incoherente"
    assert erreur(refus)["details"]["natures"] == ["contenu_incoherent"]
    # L'aperçu, lui, se rouvre sur l'incohérence : la page ouverte ne change rien à la règle.
    rouvert = simulation_reussie(client, entetes_manage, etude, type_pc)
    assert rouvert["generation_possible"] is False
    assert _discordance(rouvert) == discordance


def test_gen17_un_refus_de_hubspot_refuse_la_correction_des_phases(
    client, entetes_manage, etude, type_pc, db: Session, lignes_hubspot, respx_router
):
    """HubSpot refuse d'écrire la ligne de la phase corrigée : la correction est refusée
    (`502`), rien n'est écrit dans le JSON ni audité (§15.39) — une correction que la ligne ne
    porte pas serait défaite par la resynchronisation suivante."""
    avant = _lire(client, entetes_manage, etude.id)["phases"]
    respx_router.route(method="POST", host=HOTE_HUBSPOT, path=CHEMIN_LIGNES).mock(
        return_value=httpx.Response(403, json={"message": "scope", "category": "MISSING_SCOPES"})
    )

    reponse = _corriger(
        client, entetes_manage, etude, type_pc, phases=[_phase_corrigee(PHASE_SERVIE, nb_jeh=5)]
    )

    assert reponse.status_code == 502, reponse.text
    assert "(statut 403) : « scope »" in erreur(reponse)["message"]
    assert _lire(client, entetes_manage, etude.id)["phases"] == avant
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []


def test_gen17_une_resynchronisation_en_echec_apres_l_ecriture_garde_la_correction(
    client, entetes_manage, etude, type_pc, db: Session, lignes_hubspot, monkeypatch, caplog
):
    """HubSpot a accepté l'écriture, la resynchronisation qui suit tombe : la correction reste,
    HubSpot la porte, et le journal ne la dit pas « non écrite »."""

    async def _en_panne(*_args, **_kwargs):
        raise IntegrationError("hubspot", "http_503", "Indisponible.", 503)

    monkeypatch.setattr(montants_hubspot, "resynchroniser_apres", _en_panne)

    with caplog.at_level(logging.WARNING, logger="app.services.montants_hubspot"):
        reponse = _corriger(
            client, entetes_manage, etude, type_pc, phases=[_phase_corrigee(PHASE_SERVIE, nb_jeh=5)]
        )

    assert reponse.status_code == 200, reponse.text
    assert _lire(client, entetes_manage, etude.id)["phases"][0]["nb_jeh"] == 5
    (ligne_phase,) = [
        ligne for ligne in lignes_hubspot[DEAL].values() if ligne["numero_de_phase"] == "1"
    ]
    assert ligne_phase["quantity"] == "5"
    assert "resynchronisation en échec" in caplog.text
    assert "non écrite" not in caplog.text


def test_gen17_seules_les_incoherences_de_l_etude_sont_annoncees() -> None:
    """Une incohérence de la transaction rattachée à une autre étude (ou à aucune) n'est pas
    celle de la correction ; des `details` vides se lisent comme un dictionnaire vide."""
    from app.services.generation import correction

    ouvertes = [
        SimpleNamespace(nature="contenu_incoherent", etude_id=None, details={"x": 1}),
        SimpleNamespace(nature="contenu_incoherent", etude_id=7, details=None),
        SimpleNamespace(nature="montant_incoherent", etude_id=7, details={}),
    ]
    creees = [incoherences.Constat(nature="contenu_incoherent", etude_id=7, details={})]

    restees = correction._restees(ouvertes, etude_id=7, creees=creees)  # type: ignore[arg-type]

    assert restees == [incoherences.Constat(nature="contenu_incoherent", etude_id=7, details={})]


def test_gen17_une_phase_offerte_change_les_totaux(client, entetes_manage, etude, type_pc):
    """GEN-16 : corrigée dans la fenêtre, une phase offerte passe à 0 JEH et sort du prix."""
    phase = PHASE_SERVIE

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(phase, offerte=True, titre="Réalisation offerte")],
    )

    assert reponse.status_code == 200, reponse.text
    payload = _lire(client, entetes_manage, etude.id)
    assert payload["phases"][0]["titre"] == "Réalisation offerte"
    assert payload["phases"][0]["offerte"] is True
    assert (payload["phases"][0]["nb_jeh"], payload["phases"][0]["intervenants"]) == (0, [])
    assert payload["totaux"]["prix_total"] == 0.0
    assert payload["totaux"]["nb_jeh_total"] == 0


def test_gen17_un_champ_de_jeh_vide_est_refuse_et_0_jeh_admis(
    client, entetes_manage, etude, type_pc
):
    """GEN-17 : un nombre de JEH vidé n'est pas connu, refusé sans rien écrire ; 0 JEH fait une
    phase offerte (GEN-16)."""
    avant = _lire(client, entetes_manage, etude.id)["phases"]

    vide = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(PHASE_SERVIE, nb_jeh=None, intervenants=[])],
    )
    assert vide.status_code == 422, vide.text
    assert "phase 1" in vide.text.lower()
    assert _lire(client, entetes_manage, etude.id)["phases"] == avant

    a_zero = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(PHASE_SERVIE, nb_jeh=0, intervenants=[])],
    )
    assert a_zero.status_code == 200, a_zero.text
    phase = _lire(client, entetes_manage, etude.id)["phases"][0]
    assert (phase["nb_jeh"], phase["offerte"]) == (0, True)


def test_pha05_un_seul_intervenant_recoit_tous_les_jeh_d_une_phase_sans_repartition(
    client, entetes_manage, etude, type_pc
):
    """L'éditeur ne saisit la répartition qu'à plusieurs : seul, l'intervenant de l'étude
    reçoit du serveur tous les JEH de la phase corrigée, comme à l'application d'une analyse."""
    phase = PHASE_SERVIE

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(phase, nb_jeh=5, intervenants=[])],
    )

    assert reponse.status_code == 200, reponse.text
    payload = _lire(client, entetes_manage, etude.id)
    assert payload["phases"][0]["intervenants"] == [
        {"hubspot_contact_id": INTERVENANT, "nb_jeh": 5}
    ]


def test_pha05_un_intervenant_a_zero_jeh_ne_s_ecrit_pas_dans_le_json(
    client, entetes_manage, etude, type_pc
):
    """L'éditeur envoie les intervenants à 0 JEH (décision du 2026-10-21) : le JSON ne les
    écrit pas, comme l'application d'une analyse — un contact qui n'est plus intervenant, remis
    à 0, n'ouvre pas d'incohérence « intervenant non associé »."""
    phase = PHASE_SERVIE
    realisee = {"hubspot_contact_id": INTERVENANT, "nb_jeh": phase["nb_jeh"]}

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[
            _phase_corrigee(
                phase, intervenants=[realisee, {"hubspot_contact_id": "C-RETIRE", "nb_jeh": 0}]
            )
        ],
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["incoherences_creees"] == []
    assert _lire(client, entetes_manage, etude.id)["phases"][0]["intervenants"] == [realisee]


@pytest.mark.parametrize(
    "intervenants",
    [
        # Un doublon, l'une des deux entrées à 0 : retirer le zéro le masquerait.
        pytest.param(
            lambda nb_jeh: [
                {"hubspot_contact_id": INTERVENANT, "nb_jeh": nb_jeh},
                {"hubspot_contact_id": INTERVENANT, "nb_jeh": 0},
            ],
            id="doublon_a_zero",
        ),
        # L'unique intervenant à 0 : ni liste vidée, ni attribution automatique de tous les JEH.
        pytest.param(
            lambda _nb_jeh: [{"hubspot_contact_id": INTERVENANT, "nb_jeh": 0}],
            id="seul_a_zero",
        ),
    ],
)
def test_met17_une_repartition_fausse_garde_ses_zeros_et_reste_signalee(
    client, entetes_manage, etude, type_pc, db: Session, intervenants
):
    """Les intervenants à 0 ne quittent le JSON que d'une répartition juste : une répartition
    fausse s'écrit telle qu'envoyée, et le contrôle `repartition_jeh_phase` la signale."""
    phase = PHASE_SERVIE
    envoyes = intervenants(phase["nb_jeh"])

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(phase, intervenants=envoyes)],
    )

    assert reponse.status_code == 200, reponse.text
    (annoncee,) = reponse.json()["incoherences_creees"]
    assert annoncee["nature"] == "contenu_incoherent"
    assert _lire(client, entetes_manage, etude.id)["phases"][0]["intervenants"] == envoyes
    (ouverte,) = incoherences.ouvertes_pour_transaction(db, DEAL)
    assert "repartition_jeh_phase" in ouverte.details["controles"]


PAUL = "C-PAUL"
CONTACTS_AVEC_PAUL = (
    *CONTACTS,
    (PAUL, ("Intervenant.e",), {"firstname": "Paul", "lastname": "Leroy"}),
)


def test_gen17_un_intervenant_ajoute_pendant_la_fenetre_et_omis_est_refuse_sans_rien_ecrire(
    client, entetes_manage, etude, type_pc, contacts_hubspot, db: Session
):
    """Décision du 2026-10-21 : Paul devient intervenant dans HubSpot pendant que la fenêtre est
    ouverte. La répartition renvoyée ne le cite pas : écrite, elle lui donnerait 0 JEH en
    silence. Refusée en 409 avant d'écrire — la raison de l'aperçu d'une analyse —, le JSON et
    le journal restent tels quels. La phase renvoyée est celle que l'aperçu servait avant Paul
    (`PHASE_SERVIE`) : le serveur ne garde rien de l'aperçu, c'est la resynchronisation de la
    correction qui voit Paul."""
    phase = PHASE_SERVIE
    contacts_hubspot(CONTACTS_AVEC_PAUL)
    avant = _lire(client, entetes_manage, etude.id)

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(phase, titre="Réalisation du site")],
    )

    assert reponse.status_code == 409, reponse.text
    details = erreur(reponse)["details"]
    assert details["raison"] == "correction_incoherente"
    assert details["ecarts"] == ["repartition_a_saisir"]
    apres = _lire(client, entetes_manage, etude.id)
    assert apres["phases"] == avant["phases"]
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []


def test_gen16_une_etude_toute_offerte_se_corrige_a_plusieurs_intervenants(
    client, entetes_manage, etude, type_pc, contacts_hubspot
):
    """Une phase offerte est à 0 JEH, sans intervenant : quand toutes le sont, il n'y a rien à
    répartir, et personne n'est omis."""
    contacts_hubspot(CONTACTS_AVEC_PAUL)

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(PHASE_SERVIE, offerte=True, intervenants=[])],
    )

    assert reponse.status_code == 200, reponse.text


def test_gen17_un_contact_hors_transaction_qui_realise_des_jeh_est_enregistre_puis_signale(
    client, entetes_manage, etude, type_pc, db: Session
):
    """Seule l'omission d'un intervenant refuse avant d'écrire (décision du 2026-10-21) : des
    JEH donnés à un contact qui n'est plus intervenant suivent « enregistrer, puis bloquer »."""
    phase = PHASE_SERVIE

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[
            _phase_corrigee(
                phase,
                intervenants=[
                    {"hubspot_contact_id": INTERVENANT, "nb_jeh": phase["nb_jeh"] - 2},
                    {"hubspot_contact_id": "C-RETIRE", "nb_jeh": 2},
                ],
            )
        ],
    )

    assert reponse.status_code == 200, reponse.text
    (annoncee,) = reponse.json()["incoherences_creees"]
    assert annoncee["nature"] == "contenu_incoherent"
    assert len(evenements_audit(db, action=audit.ACTION_JSON_CORRECTION)) == 1


def test_gen17_chaque_intervenant_cite_dont_un_a_zero_est_enregistre(
    client, entetes_manage, etude, type_pc, contacts_hubspot
):
    """Paul ajouté, l'aperçu relancé le sert à l'éditeur : « tout à Jeanne » s'écrit Paul cité à
    0, accepté, et le JSON n'écrit pas son zéro."""
    contacts_hubspot(CONTACTS_AVEC_PAUL)
    demande = _demande(simulation_reussie(client, entetes_manage, etude, type_pc), "phases")
    assert set(demande["intervenants"]) == {INTERVENANT, PAUL}
    phase = demande["phases"][0]
    realisee = {"hubspot_contact_id": INTERVENANT, "nb_jeh": phase["nb_jeh"]}

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[
            _phase_corrigee(
                phase, intervenants=[realisee, {"hubspot_contact_id": PAUL, "nb_jeh": 0}]
            )
        ],
    )

    assert reponse.status_code == 200, reponse.text
    assert _lire(client, entetes_manage, etude.id)["phases"][0]["intervenants"] == [realisee]


def test_gen17_une_somme_fausse_ne_masque_pas_un_intervenant_omis(
    client, entetes_manage, etude, type_pc, contacts_hubspot
):
    """Le verdict porte tous ses constats : une phase qui ne tombe pas juste reste enregistrée
    puis bloquante, mais l'omission de Paul, elle, refuse avant d'écrire. La phase renvoyée est
    celle servie avant l'arrivée de Paul (`PHASE_SERVIE`)."""
    phase = PHASE_SERVIE
    contacts_hubspot(CONTACTS_AVEC_PAUL)

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[
            _phase_corrigee(phase, intervenants=[{"hubspot_contact_id": INTERVENANT, "nb_jeh": 1}])
        ],
    )

    assert reponse.status_code == 409, reponse.text
    assert erreur(reponse)["details"]["raison"] == "correction_incoherente"


def test_met06_les_dates_suivent_les_semaines_corrigees(client, entetes_manage, etude, type_pc):
    """Les dates d'une phase planifiée en semaines se calculent depuis la signature : changées,
    les semaines les recalculent ; effacées, elles les effacent avec elles."""
    phase = PHASE_SERVIE
    avant = _lire(client, entetes_manage, etude.id)["phases"][0]
    assert avant["date_debut"] is not None

    decalee = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(phase, semaine_debut=2, semaine_fin=7)],
    )
    assert decalee.status_code == 200, decalee.text
    apres = _lire(client, entetes_manage, etude.id)["phases"][0]
    assert (apres["date_debut"], apres["date_fin"]) != (avant["date_debut"], avant["date_fin"])

    effacee = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(phase, semaine_debut=None, semaine_fin=None)],
    )
    assert effacee.status_code == 200, effacee.text
    sans_semaines = _lire(client, entetes_manage, etude.id)["phases"][0]
    assert (sans_semaines["date_debut"], sans_semaines["date_fin"]) == (None, None)


def test_gen17_une_correction_qui_retablit_la_concordance_rend_la_generation_possible(
    client, entetes_manage, etude, type_pc, db: Session
):
    """La fenêtre répare ce qu'elle a enregistré : sa correction lève l'incohérence, et l'aperçu
    qu'elle rend redevient générable, sans sortir de la fenêtre."""
    phase = PHASE_SERVIE
    # 5 JEH, répartition restée à 30 : elle ne tombe plus juste.
    a_cinq = _phase_corrigee(phase, nb_jeh=5)
    assert _corriger(client, entetes_manage, etude, type_pc, phases=[a_cinq]).status_code == 200

    reponse = _corriger(client, entetes_manage, etude, type_pc, phases=[_phase_corrigee(phase)])

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["incoherences_creees"] == []
    assert incoherences.ouvertes_pour_transaction(db, DEAL) == []
    assert corps["apercu"]["generation_possible"] is True
    assert corps["apercu"]["donnees_manquantes"] == []
    generation = _generer(client, entetes_manage, etude, type_pc)
    assert generation.status_code == 201, generation.text


# --- Rattachement à une phase : bloquant, réparé dans la fenêtre (GEN-16, 2026-10-20) --------


def _ecrire_json(client, entetes, etude, **blocs: Any) -> None:
    """Une édition du JSON (MET-17), confirmée malgré les incohérences qu'elle crée."""
    lu = client.get(f"/api/v1/etudes/{etude.id}/json", headers=entetes).json()
    reponse = client.put(
        f"/api/v1/etudes/{etude.id}/json",
        json={
            "payload": {**lu["payload"], **blocs},
            "confirmation": True,
            "updated_at_lu": lu["updated_at"],
        },
        headers=entetes,
    )
    assert reponse.status_code == 200, reponse.text


def test_gen16_un_livrable_sans_phase_refuse_toute_generation_puis_la_fenetre_le_repare(
    client, entetes_manage, etude, type_pvf, drive_simule, db: Session
):
    """Critère de GEN-16 amendé : le PVF, dont le tableau n'imprime pas la phase, est refusé
    comme tout document ; l'aperçu reste ouvert et le dit, la correction des livrables de la
    fenêtre rattache L2, et la génération aboutit. Un livrable qui cite une phase que l'étude
    n'a pas passe par la même condition (`coherence_json._non_rattaches`), éprouvée en pur par
    `test_phases_livrables.py`."""
    site = {"nom": "Site", "format": "Web", "phase": None}
    _ecrire_json(client, entetes_manage, etude, livrables=[LIVRABLES[0], site])

    apercu = simulation_reussie(client, entetes_manage, etude, type_pvf)
    assert apercu["generation_possible"] is False
    discordance = _discordance(apercu)
    assert "Le livrable L2 « Site » n'est rattaché à aucune phase de l'étude." in _texte(
        discordance
    )
    assert "« Rattacher aux phases »" in discordance["message"]
    refus = _generer(client, entetes_manage, etude, type_pvf)
    assert refus.status_code == 409, refus.text
    assert erreur(refus)["details"]["raison"] == "etude_incoherente"
    assert drive_simule.parametres("copy") == []

    maquettes, site_servi = _demande(apercu, "livrables")["livrables"]
    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pvf,
        livrables=[maquettes, {**site_servi, "phase": 1}],
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["apercu"]["generation_possible"] is True
    assert incoherences.ouvertes_pour_transaction(db, DEAL) == []
    generation = _generer(client, entetes_manage, etude, type_pvf)
    assert generation.status_code == 201, generation.text


def test_gen16_hubspot_illisible_n_empeche_pas_les_controles_de_rattachement(
    client, entetes_manage, etude, type_pvf, db: Session, monkeypatch
):
    """La transaction ne se relit pas pour la cohérence : les contrôles avec HubSpot sont sautés,
    mais un livrable détaché, contrôle interne, est annoncé et bloque comme d'habitude."""

    async def illisible(*_args: Any) -> None:
        return None

    monkeypatch.setattr(etudes_json, "_lire_pour_coherence", illisible)
    maquettes, site = _demande(
        simulation_reussie(client, entetes_manage, etude, type_pvf), "livrables"
    )["livrables"]

    reponse = _corriger(
        client, entetes_manage, etude, type_pvf, livrables=[maquettes, {**site, "phase": None}]
    )

    assert reponse.status_code == 200, reponse.text
    (annoncee,) = reponse.json()["incoherences_creees"]
    assert annoncee["nature"] == "contenu_incoherent"
    assert reponse.json()["apercu"]["generation_possible"] is False
    (ouverte,) = incoherences.ouvertes_pour_transaction(db, DEAL)
    assert ouverte.details["controles"] == ["livrable_sans_phase"]

    # Rattaché de nouveau, toujours sans HubSpot : rien n'est levé — « je ne sais pas » ne vaut
    # pas « c'est cohérent » pour la part HubSpot du contrôle.
    reponse = _corriger(
        client, entetes_manage, etude, type_pvf, livrables=[maquettes, {**site, "phase": 1}]
    )
    assert reponse.json()["incoherences_creees"] == []
    assert len(incoherences.ouvertes_pour_transaction(db, DEAL)) == 1


def test_gen16_un_element_client_sans_phase_se_rattache_dans_la_fenetre_d_une_pc(
    client, entetes_manage, etude, type_pc, db: Session
):
    """L'élément client sans phase refuse la génération ; la fenêtre de la PC le sert, avec les
    phases où le rattacher, et sa correction lève l'incohérence."""
    _ecrire_json(
        client, entetes_manage, etude, elements_client=[{"nom": "Charte", "format": "PDF"}]
    )

    apercu = simulation_reussie(client, entetes_manage, etude, type_pc)
    assert apercu["generation_possible"] is False
    assert "« Charte »" in _discordance(apercu)["message"]
    (servi,) = _demande(apercu, "elements_client")["elements_client"]
    assert servi == {
        "nom": "Charte",
        "format": "PDF",
        "fonctionnalites": None,
        "utilisation": None,
        "ressources": None,
        "phases": [],
    }
    assert _generer(client, entetes_manage, etude, type_pc).status_code == 409

    reponse = _corriger(
        client, entetes_manage, etude, type_pc, elements_client=[{**servi, "phases": [1]}]
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["incoherences_creees"] == []
    assert corps["apercu"]["generation_possible"] is True
    assert _lire(client, entetes_manage, etude.id)["elements_client"][0]["phases"] == [1]
    (entree,) = evenements_audit(db, action=audit.ACTION_JSON_CORRECTION)[-1:]
    assert entree.details["listes"] == ["elements_client"]
    assert _generer(client, entetes_manage, etude, type_pc).status_code == 201


def test_gen16_une_correction_qui_detache_un_element_client_est_enregistree_puis_bloque(
    client, entetes_manage, etude, type_pc
):
    """Enregistrer, puis bloquer : l'élément ajouté sans phase est écrit, l'incohérence
    annoncée, et l'aperçu recalculé dit la génération impossible."""
    reponse = _corriger(
        client, entetes_manage, etude, type_pc, elements_client=[{"nom": "Accès au serveur"}]
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    (annoncee,) = corps["incoherences_creees"]
    assert "« Accès au serveur »" in annoncee["message"]
    assert corps["apercu"]["generation_possible"] is False
    assert [e["nom"] for e in _lire(client, entetes_manage, etude.id)["elements_client"]] == [
        "Accès au serveur"
    ]


def test_gen17_un_pvf_ne_corrige_pas_les_elements_client(client, entetes_manage, etude, type_pvf):
    reponse = _corriger(
        client, entetes_manage, etude, type_pvf, elements_client=[{"nom": "Charte", "phases": [1]}]
    )

    assert reponse.status_code == 422
    motif = erreur(reponse)["details"]["errors"][0]
    assert (motif["loc"], motif["type"]) == (["body", "elements_client"], "liste_non_corrigee")


def test_gen17_l_apercu_s_ouvre_sur_un_contenu_incoherent_que_hubspot_a_contredit(
    client, entetes_manage, etude, type_pc, transaction_hubspot
):
    """Un avenant change le prix dans HubSpot : le JSON ne concorde plus. L'aperçu sert la
    correction et dit pourquoi la génération est refusée ; la génération le refuse."""
    transaction_hubspot(
        proprietes={**TRANSACTION, "amount": "15840", "montant_total_sans_frais": "14350"}
    )

    apercu = simulation_reussie(client, entetes_manage, etude, type_pc)

    assert [d["sorte"] for d in apercu["demandes"]] == [
        "acompte",
        "phases",
        "livrables",
        "elements_client",
    ]
    assert apercu["generation_possible"] is False
    assert "HubSpot" in _texte(_discordance(apercu))
    assert _generer(client, entetes_manage, etude, type_pc).status_code == 409


def test_met10_une_autre_incoherence_refuse_l_apercu_et_la_correction(
    client, entetes_manage, etude, type_pc, db: Session
):
    """La tolérance vaut pour un contenu incohérent **seul** : une étude qui ne désigne plus la
    bonne transaction refuse tout, aperçu et correction compris."""
    incoherences.synchroniser(
        db,
        hubspot_deal_id=DEAL,
        natures_verifiees=incoherences.NATURES_SANS_ETUDE,
        constats=[incoherences.Constat(nature="identifiant_en_double", etude_id=None)],
    )
    db.commit()

    apercu = client.post(
        SIMULATION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_pc.id},
    )
    correction = _corriger(client, entetes_manage, etude, type_pc, livrables=[])

    for refus in (apercu, correction):
        assert refus.status_code == 409, refus.text
        assert erreur(refus)["details"]["raison"] == "etude_incoherente"


def test_gen17_une_repartition_qui_ne_tombe_plus_juste_est_enregistree_puis_bloque(
    client, entetes_manage, etude, type_pc, db: Session
):
    phase = PHASE_SERVIE

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[
            _phase_corrigee(phase, intervenants=[{"hubspot_contact_id": INTERVENANT, "nb_jeh": 20}])
        ],
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert len(corps["incoherences_creees"]) == 1
    assert "Phase 1" in corps["incoherences_creees"][0]["message"] or any(
        "Phase 1" in ligne["etic_docs"] or "Phase 1" in ligne["libelle"]
        for ligne in corps["incoherences_creees"][0]["comparaison"]
    )
    # Contrôle interne au JSON, mais bloquant comme ceux qui comparent à HubSpot.
    assert corps["apercu"]["generation_possible"] is False
    assert "Phase 1" in _texte(_discordance(corps["apercu"]))


def test_met20_un_livrable_deplace_garde_son_identifiant(client, entetes_manage, etude, type_pc):
    livrables = _demande(simulation_reussie(client, entetes_manage, etude, type_pc), "livrables")
    maquettes, site = livrables["livrables"]

    reponse = _corriger(client, entetes_manage, etude, type_pc, livrables=[site, maquettes])

    assert reponse.status_code == 200, reponse.text
    apres = _lire(client, entetes_manage, etude.id)["livrables"]
    assert [(liv["nom"], liv["id"]) for liv in apres] == [
        ("Site", site["id"]),
        ("Maquettes", maquettes["id"]),
    ]


def test_gen17_les_limites_d_un_livrable_se_corrigent(client, entetes_manage, etude, type_pc):
    """Servies à l'éditeur (vides tant qu'il n'y en a pas), saisies une par ligne, écrites dans
    le JSON, resservies ; une correction qui les vide les retire."""
    livrables = _demande(simulation_reussie(client, entetes_manage, etude, type_pc), "livrables")
    maquettes, site = livrables["livrables"]
    assert site["limites"] is None

    limites = "Hébergement\nMaintenance"
    reponse = _corriger(
        client, entetes_manage, etude, type_pc, livrables=[maquettes, {**site, "limites": limites}]
    )

    assert reponse.status_code == 200, reponse.text
    assert _lire(client, entetes_manage, etude.id)["livrables"][1]["limites"] == limites
    resservi = _demande(simulation_reussie(client, entetes_manage, etude, type_pc), "livrables")
    assert resservi["livrables"][1]["limites"] == limites

    vide = {**resservi["livrables"][1], "limites": None}
    reponse = _corriger(
        client, entetes_manage, etude, type_pc, livrables=[resservi["livrables"][0], vide]
    )
    assert reponse.status_code == 200, reponse.text
    assert _lire(client, entetes_manage, etude.id)["livrables"][1]["limites"] is None


def test_gen17_un_livrable_retire_disparait_du_json(client, entetes_manage, etude, type_pvf):
    type_document = type_pvf
    livrables = _demande(
        simulation_reussie(client, entetes_manage, etude, type_document), "livrables"
    )

    reponse = _corriger(
        client, entetes_manage, etude, type_document, livrables=livrables["livrables"][1:]
    )

    assert reponse.status_code == 200, reponse.text
    assert [liv["nom"] for liv in _lire(client, entetes_manage, etude.id)["livrables"]] == ["Site"]


# --- Refus -----------------------------------------------------------------------------------


def test_gen17_sans_confirmation_rien_n_est_ecrit(client, entetes_manage, etude, type_pc, db):
    avant = _lire(client, entetes_manage, etude.id)

    reponse = client.post(
        CORRECTION,
        headers=entetes_manage,
        json={"etude_id": etude.id, "type_document_id": type_pc.id, "livrables": []},
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["details"]["errors"][0]["type"] == "confirmation_requise"
    assert _lire(client, entetes_manage, etude.id)["livrables"] == avant["livrables"]
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []


def test_gen17_une_liste_que_la_nature_ne_corrige_pas_est_refusee(
    client, entetes_manage, etude, type_pvf, db
):
    type_document = type_pvf
    phase = _lire(client, entetes_manage, etude.id)["phases"][0]

    reponse = _corriger(
        client, entetes_manage, etude, type_document, phases=[_phase_corrigee(phase)]
    )

    assert reponse.status_code == 422
    motif = erreur(reponse)["details"]["errors"][0]
    assert (motif["loc"], motif["type"]) == (["body", "phases"], "liste_non_corrigee")
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []


def test_gen17_le_type_est_controle_avant_la_resynchronisation(
    client, entetes_manage, etude, type_pvf, respx_router, db
):
    """Comme l'acompte : un type qui ne corrige pas la liste envoyée est refusé sans lire
    HubSpot ni journaliser de resynchronisation."""
    phase = _lire(client, entetes_manage, etude.id)["phases"][0]
    resynchronisations = len(evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION))
    lectures = lectures_transaction(respx_router, DEAL)

    reponse = _corriger(client, entetes_manage, etude, type_pvf, phases=[_phase_corrigee(phase)])

    assert reponse.status_code == 422
    assert lectures_transaction(respx_router, DEAL) == lectures
    assert (
        len(evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION)) == resynchronisations
    )


# --- Un avenant qui fait corriger les listes : le BC rectificatif (§15.27) -------------------

DEAL_BC = "DEAL-39851"


@pytest.fixture
def etude_bc(
    client,
    entetes_manage,
    make_etude,
    make_document,
    transaction_hubspot,
    type_reference,
    drive_simule,
    db: Session,
):
    """Un BC signé, sous sa convention-cadre, dont le JSON porte le phasage ; et le type BCRE,
    qui le complète et fait corriger phases, livrables et éléments client."""
    transaction_hubspot("3985 - BC 1 - Site", type_contrat="BC", proprietes=TRANSACTION)
    cadre = make_etude(numero="3985", hubspot_deal_id="DEAL-CC", type_contrat="CC")
    etude = make_etude(
        numero="39851", hubspot_deal_id=DEAL_BC, type_contrat="BC", convention_cadre=cadre
    )
    reponse = client.post(f"/api/v1/etudes/{etude.id}/resynchroniser", headers=entetes_manage)
    assert reponse.status_code == 200, reponse.text
    _ecrire_json(client, entetes_manage, etude, phases=PHASES, livrables=LIVRABLES)
    types = {}
    for code in ("BC", "BCRE"):
        types[code] = type_reference(
            code,
            template_drive_file_id=drive_simule.deposer_template(
                f"Modèle {code}", racine=RACINE_DRIVE, texte="Document {{numero}}"
            ),
        )
        rattacher_balise(db, types[code], "numero", "etude.numero")
    parent = make_document(etude=etude, type_document=types["BC"], statut="signe")
    return etude, types["BCRE"], parent


def test_gen17_la_correction_d_un_bc_rectificatif_rend_l_apercu_de_son_bc(
    client, entetes_manage, etude_bc, db: Session
):
    """Le BCRE est un avenant : son aperçu recalculé porte sur le même BC d'origine. Sans lui,
    la correction était écrite, puis l'aperçu refusé faute de document d'origine."""
    etude, type_bcre, parent = etude_bc
    cible = {"etude_id": etude.id, "type_document_id": type_bcre.id}
    apercu = client.post(
        SIMULATION, headers=entetes_manage, json={**cible, "document_parent_id": parent.id}
    )
    assert apercu.status_code == 200, apercu.text
    phase = _demande(apercu.json(), "phases")["phases"][0]

    reponse = client.post(
        CORRECTION,
        headers=entetes_manage,
        json={
            **cible,
            "document_parent_id": parent.id,
            "confirmation": True,
            "phases": [_phase_corrigee(phase, titre="Titre corrigé")],
        },
    )

    assert reponse.status_code == 200, reponse.text
    recalcule = reponse.json()["apercu"]
    assert recalcule["cible"]["document_parent_id"] == parent.id
    assert _demande(recalcule, "phases")["phases"][0]["titre"] == "Titre corrigé"
    assert _lire(client, entetes_manage, etude.id)["phases"][0]["titre"] == "Titre corrigé"


def test_gen17_un_bc_rectificatif_sans_document_d_origine_est_refuse_sans_rien_ecrire(
    client, entetes_manage, etude_bc, respx_router, db: Session
):
    """Le document d'origine est contrôlé avec le type : avant la resynchronisation et
    l'écriture, comme un type qui ne corrige pas la liste envoyée."""
    etude, type_bcre, _parent = etude_bc
    avant = _lire(client, entetes_manage, etude.id)
    resynchronisations = len(evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION))
    lectures = lectures_transaction(respx_router, DEAL_BC)

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_bcre,
        phases=[_phase_corrigee(avant["phases"][0], titre="Titre corrigé")],
    )

    assert reponse.status_code == 422, reponse.text
    motif = erreur(reponse)["details"]["errors"][0]
    assert (motif["loc"], motif["type"]) == (
        ["body", "document_parent_id"],
        "document_parent_obligatoire",
    )
    assert _lire(client, entetes_manage, etude.id)["phases"] == avant["phases"]
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []
    assert lectures_transaction(respx_router, DEAL_BC) == lectures
    assert (
        len(evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION)) == resynchronisations
    )


def test_gen17_le_nombre_de_phases_ne_se_corrige_pas(client, entetes_manage, etude, type_pc):
    phase = _lire(client, entetes_manage, etude.id)["phases"][0]

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(phase), _phase_corrigee(phase, titre="Phase en plus")],
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["details"]["errors"][0]["type"] == "nombre_de_phases"


def test_met20_un_identifiant_de_livrable_inconnu_est_refuse(
    client, entetes_manage, etude, type_pc
):
    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        livrables=[{"id": "deadbeef", "nom": "Inventé", "phase": 1}],
    )

    assert reponse.status_code == 422
    assert erreur(reponse)["code"] == "json_schema_invalid"


def test_gen16_une_phase_offerte_et_optionnelle_est_refusee_au_bord(
    client, entetes_manage, etude, type_pc
):
    phase = _lire(client, entetes_manage, etude.id)["phases"][0]

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        phases=[_phase_corrigee(phase, offerte=True, optionnelle=True)],
    )

    assert reponse.status_code == 422


# --- Carte ------------------------------------------------------------------------------------


def test_gen17_la_carte_enregistre_la_correction_et_recoit_l_apercu(
    requete_carte, liaison_carte, entetes_write, etude, type_pc, db: Session
):
    reponse = requete_carte(
        CHEMIN_CARTE_CORRECTION,
        corps={
            "hubspot_deal_id": DEAL,
            "type_document_id": type_pc.id,
            "livrables": [{"nom": "Rapport final", "phase": 1}],
            "confirmation": True,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    apercu = reponse.json()["apercu"]
    assert [liv["nom"] for liv in _demande(apercu, "livrables")["livrables"]] == ["Rapport final"]
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION)


def test_gen17_un_read_ne_corrige_rien_depuis_la_carte(
    requete_carte, liaison_carte, entetes_read, etude, type_pc, db: Session
):
    reponse = requete_carte(
        CHEMIN_CARTE_CORRECTION,
        corps={
            "hubspot_deal_id": DEAL,
            "type_document_id": type_pc.id,
            "livrables": [{"nom": "Rapport final", "phase": 1}],
            "confirmation": True,
        },
        entetes_droits=entetes_read,
    )

    assert reponse.status_code == 403, reponse.text
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []


def _espionner_la_cible(monkeypatch) -> dict[str, Any]:
    """Relève la cible que la correction transmet à `enregistrer_fenetre`, puis rejoue la vraie
    séquence sans les désignations : aucun type de référence ne désigne un intervenant ou un
    livrable tout en faisant corriger ses listes."""
    from app.services.generation import correction

    vraie = correction.enregistrer_fenetre
    recue: dict[str, Any] = {}

    async def _espion(db, **arguments: Any):
        recue.update(
            {cle: arguments[cle] for cle in ("hubspot_contact_id", "livrable_id")},
        )
        return await vraie(db, **{**arguments, "hubspot_contact_id": None, "livrable_id": None})

    monkeypatch.setattr(correction, "enregistrer_fenetre", _espion)
    return recue


def test_gen17_la_correction_garde_les_designations_de_l_apercu(
    client, entetes_manage, etude, type_pc, monkeypatch
):
    """Comme l'acompte et le type de client, la correction reçoit toute la cible de l'aperçu —
    intervenant et livrable compris — et la rend à l'aperçu recalculé."""
    recue = _espionner_la_cible(monkeypatch)

    reponse = _corriger(
        client,
        entetes_manage,
        etude,
        type_pc,
        livrables=LIVRABLES,
        hubspot_contact_id=INTERVENANT,
        livrable_id="0a1b2c3d",
    )

    assert reponse.status_code == 200, reponse.text
    assert recue == {"hubspot_contact_id": INTERVENANT, "livrable_id": "0a1b2c3d"}


def test_gen17_la_carte_garde_les_designations_de_l_apercu(
    requete_carte, liaison_carte, entetes_write, etude, type_pc, monkeypatch
):
    recue = _espionner_la_cible(monkeypatch)

    reponse = requete_carte(
        CHEMIN_CARTE_CORRECTION,
        corps={
            "hubspot_deal_id": DEAL,
            "type_document_id": type_pc.id,
            "hubspot_contact_id": INTERVENANT,
            "livrable_id": "0a1b2c3d",
            "livrables": [{"nom": "Rapport final", "phase": 1}],
            "confirmation": True,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert recue == {"hubspot_contact_id": INTERVENANT, "livrable_id": "0a1b2c3d"}


def test_gen17_la_carte_corrige_un_bc_rectificatif_sur_son_bc(
    requete_carte, liaison_carte, entetes_write, etude_bc, db: Session
):
    etude, type_bcre, parent = etude_bc

    reponse = requete_carte(
        CHEMIN_CARTE_CORRECTION,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_bcre.id,
            "document_parent_id": parent.id,
            "livrables": [{"nom": "Rapport final", "phase": 1}],
            "confirmation": True,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["apercu"]["cible"]["document_parent_id"] == parent.id


def test_gen17_la_carte_garde_la_fenetre_de_generation_ouverte_sur_un_contenu_incoherent(
    client, requete_carte, liaison_carte, entetes_write, entetes_manage, etude, type_pc
):
    """Même règle que l'admin : la carte ferme ses écritures (`actions_fermees`), mais pas la
    fenêtre de génération (ni aperçu, ni correction, ni acompte) — son aperçu, servi, dit la
    génération refusée, et sa correction peut lever l'incohérence."""
    phase = PHASE_SERVIE
    # 5 JEH, répartition restée à 30 : elle ne tombe plus juste.
    a_cinq = _phase_corrigee(phase, nb_jeh=5)
    assert _corriger(client, entetes_manage, etude, type_pc, phases=[a_cinq]).status_code == 200

    contexte = requete_carte(
        CHEMIN_CARTE_CONTEXTE, hubspot_deal_id=DEAL, entetes_droits=entetes_write
    )
    (signalee,) = contexte.json()["incoherences"]
    assert signalee["actions_fermees"] == [
        "generation_document",
        "retribution",
        "import_document",
        "frais_etude",
        "canal_slack",
    ]

    apercu = requete_carte(
        CHEMIN_CARTE_SIMULATION,
        corps={"hubspot_deal_id": DEAL, "type_document_id": type_pc.id},
        entetes_droits=entetes_write,
    )
    assert apercu.status_code == 200, apercu.text
    assert apercu.json()["generation_possible"] is False
    assert _discordance(apercu.json())["nature_libelle"]

    reparee = requete_carte(
        CHEMIN_CARTE_CORRECTION,
        corps={
            "hubspot_deal_id": DEAL,
            "type_document_id": type_pc.id,
            "phases": [_phase_corrigee(phase)],
            "confirmation": True,
        },
        entetes_droits=entetes_write,
    )
    assert reparee.status_code == 200, reparee.text
    assert reparee.json()["apercu"]["generation_possible"] is True


# --- Depuis l'onglet « Contenu » de la carte, sans document à générer ----------------------
# Une étude au phasage appliqué se corrige sans relancer d'analyse : `GET /carte/contenu`
# pré-remplit l'éditeur, `POST /carte/contenu/correction` écrit, aux règles de la fenêtre.

CHEMIN_CARTE_CORRECTION_CONTENU = "/api/v1/carte/contenu/correction"


def _lire_contenu(requete_carte, entetes) -> dict[str, Any]:
    reponse = requete_carte(CHEMIN_CARTE_CONTENU, hubspot_deal_id=DEAL, entetes_droits=entetes)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def _corriger_contenu(requete_carte, entetes, **corps: Any):
    return requete_carte(
        CHEMIN_CARTE_CORRECTION_CONTENU,
        corps={"hubspot_deal_id": DEAL, "confirmation": True, **corps},
        entetes_droits=entetes,
    )


def test_gen17_le_contenu_sert_les_listes_a_corriger_pre_remplies(
    requete_carte, liaison_carte, entetes_read, etude
):
    """Les formes de la fenêtre de génération : phases à leur numéro, livrables avec leur
    identifiant (MET-20, à renvoyer tel quel), intervenants entre qui répartir les JEH."""
    corrections = _lire_contenu(requete_carte, entetes_read)["corrections"]

    # Avec son prix du JEH, que l'onglet corrige, et le prix par défaut d'une phase ajoutée.
    assert corrections["phases"] == [{**PHASE_SERVIE, "prix_jeh": 410.0}]
    assert corrections["prix_jeh_defaut"] is not None
    assert [(liv["nom"], liv["phase"]) for liv in corrections["livrables"]] == [
        ("Maquettes", 1),
        ("Site", 1),
    ]
    assert all(liv["id"] for liv in corrections["livrables"])
    assert corrections["elements_client"] == []
    assert corrections["intervenants"] == [INTERVENANT]


def test_gen17_le_contenu_sans_phase_n_a_rien_a_corriger(
    requete_carte, liaison_carte, entetes_write, client, entetes_manage, make_etude, respx_router
):
    """Comme la fenêtre de génération, la correction ne crée pas de phase — refusée sur le JSON
    en base, avant toute lecture de HubSpot."""
    nue = make_etude(numero="0421", hubspot_deal_id=DEAL)
    synchronisee = client.post(f"/api/v1/etudes/{nue.id}/resynchroniser", headers=entetes_manage)
    assert synchronisee.status_code == 200, synchronisee.text
    _ecrire_json(client, entetes_manage, nue, livrables=[{"nom": "Site", "phase": None}])

    assert _lire_contenu(requete_carte, entetes_write)["corrections"] is None
    lectures_avant = lectures_transaction(respx_router, DEAL)
    reponse = _corriger_contenu(
        requete_carte, entetes_write, livrables=[{"nom": "Site", "phase": 1}]
    )
    assert reponse.status_code == 422, reponse.text
    assert erreur(reponse)["details"]["errors"][0]["type"] == "liste_non_corrigee"
    assert lectures_transaction(respx_router, DEAL) == lectures_avant


def test_gen16_ca_un_livrable_sans_phase_se_rattache_depuis_l_onglet_contenu(
    requete_carte, liaison_carte, entetes_write, client, entetes_manage, etude, db: Session
):
    """L'incohérence de rattachement se répare sans analyse ni génération : la consigne
    renvoie au bouton de la carte, qui ouvre l'onglet ; la correction lève l'incohérence et
    rend le contenu relu."""
    _ecrire_json(
        client, entetes_manage, etude, livrables=[LIVRABLES[0], {"nom": "Site", "phase": None}]
    )
    (ouverte,) = incoherences.ouvertes_pour_transaction(db, DEAL)
    assert "« Rattacher aux phases »" in incoherences.redaction(ouverte).message
    maquettes, site = _lire_contenu(requete_carte, entetes_write)["corrections"]["livrables"]

    reponse = _corriger_contenu(
        requete_carte, entetes_write, livrables=[maquettes, {**site, "phase": 1}]
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["incoherences_creees"] == []
    assert [(liv["nom"], liv["phase"]) for liv in corps["contenu"]["livrables"]] == [
        ("Maquettes", 1),
        ("Site", 1),
    ]
    # Le même livrable, identifiant gardé (MET-20).
    assert [liv["id"] for liv in corps["corrections"]["livrables"]] == [maquettes["id"], site["id"]]
    assert incoherences.ouvertes_pour_transaction(db, DEAL) == []
    (entree,) = evenements_audit(db, action=audit.ACTION_JSON_CORRECTION)
    assert entree.details["origine"] == "contenu"
    assert entree.details["listes"] == ["livrables"]


def test_gen17_la_synthese_se_corrige_depuis_l_onglet_contenu(
    requete_carte, liaison_carte, entetes_write, etude, db: Session, respx_router
):
    """La synthèse d'une PC, d'une CE ou d'un BC se corrige sans relancer l'analyse : elle
    remplace le bloc en entier — un champ vidé l'efface —, seule, sans toucher aux listes ni
    écrire dans HubSpot."""
    avant = _lire_contenu(requete_carte, entetes_write)
    ecritures_avant = [
        appel for appel in respx_router.calls if appel.request.method in ("PATCH", "POST")
    ]

    reponse = _corriger_contenu(
        requete_carte,
        entetes_write,
        synthese={"description": "Refonte du site.", "objectifs": "Gagner en visibilité."},
    )

    assert reponse.status_code == 200, reponse.text
    synthese = reponse.json()["contenu"]["synthese"]
    assert (synthese["description"], synthese["objectifs"], synthese["limites"]) == (
        "Refonte du site.",
        "Gagner en visibilité.",
        None,
    )
    assert reponse.json()["contenu"]["livrables"] == avant["contenu"]["livrables"]
    (entree,) = evenements_audit(db, action=audit.ACTION_JSON_CORRECTION)
    assert entree.details["listes"] == ["synthese"]
    ecritures = [appel for appel in respx_router.calls if appel.request.method == "PATCH"]
    assert len(ecritures) == len([a for a in ecritures_avant if a.request.method == "PATCH"])


def test_gen17_une_phase_corrigee_depuis_le_contenu_part_dans_hubspot(
    requete_carte, liaison_carte, entetes_write, client, entetes_manage, etude, lignes_hubspot
):
    """Enregistrer, puis bloquer, comme la fenêtre : la phase passée à 5 JEH écrit sa ligne
    dans HubSpot (MET-19), et sa répartition restée à 30 est annoncée."""
    reponse = _corriger_contenu(
        requete_carte, entetes_write, phases=[_phase_corrigee(PHASE_SERVIE, nb_jeh=5)]
    )

    assert reponse.status_code == 200, reponse.text
    (annoncee,) = reponse.json()["incoherences_creees"]
    assert annoncee["nature"] == "contenu_incoherent"
    assert reponse.json()["contenu"]["phases"][0]["nb_jeh"] == 5
    (ligne,) = [ligne for ligne in lignes_hubspot[DEAL].values() if ligne["numero_de_phase"] == "1"]
    assert ligne["quantity"] == "5"
    assert _lire(client, entetes_manage, etude.id)["transaction"]["nombre_de_jeh"] == 5


def test_gen17_le_contenu_ajoute_une_phase_et_corrige_un_prix_sans_analyse(
    requete_carte, liaison_carte, entetes_write, etude, lignes_hubspot, db: Session
):
    """L'éditeur complet de l'onglet « Contenu » ajoute une phase — prix par défaut des
    Paramètres, ligne créée dans HubSpot — et corrige le prix du JEH d'une phase en place."""
    corrections = _lire_contenu(requete_carte, entetes_write)["corrections"]
    ajoutee = {
        **_phase_corrigee(PHASE_SERVIE, titre="Recette", nb_jeh=4, semaine_debut=7, semaine_fin=8),
        "origine": None,
        "intervenants": [],
    }

    reponse = _corriger_contenu(
        requete_carte,
        entetes_write,
        phases=[{**_phase_corrigee(PHASE_SERVIE), "origine": 1, "prix_jeh": 500}, ajoutee],
        livrables=corrections["livrables"],
        elements_client=[],
    )

    assert reponse.status_code == 200, reponse.text
    phases = reponse.json()["contenu"]["phases"]
    assert [(p["numero"], p["titre"], p["prix_jeh"]) for p in phases] == [
        (1, "Réalisation", 500.0),
        (2, "Recette", parametres.prix_jeh_defaut(db)),
    ]
    numeros = sorted(ligne["numero_de_phase"] for ligne in lignes_hubspot[DEAL].values())
    assert "2" in numeros


def test_gen17_le_contenu_retire_une_phase_et_renumerote_les_rattachements(
    requete_carte, liaison_carte, entetes_write, etude, lignes_hubspot
):
    """Retirer la première phase renumérote la suivante ; les livrables envoyés désignent les
    numéros nouveaux, et la ligne de la phase retirée quitte la transaction."""
    corrections = _lire_contenu(requete_carte, entetes_write)["corrections"]
    ajoutee = {
        **_phase_corrigee(PHASE_SERVIE, titre="Recette", nb_jeh=4, semaine_debut=7, semaine_fin=8),
        "origine": None,
        "intervenants": [],
    }
    assert (
        _corriger_contenu(
            requete_carte,
            entetes_write,
            phases=[{**_phase_corrigee(PHASE_SERVIE), "origine": 1}, ajoutee],
            livrables=corrections["livrables"],
            elements_client=[],
        ).status_code
        == 200
    )
    recette = {
        **_phase_corrigee(PHASE_SERVIE, titre="Recette", nb_jeh=4, semaine_debut=7, semaine_fin=8),
        "origine": 2,
    }

    reponse = _corriger_contenu(
        requete_carte,
        entetes_write,
        phases=[recette],
        livrables=[{**livrable, "phase": 1} for livrable in corrections["livrables"]],
        elements_client=[],
    )

    assert reponse.status_code == 200, reponse.text
    contenu = reponse.json()["contenu"]
    assert [(p["numero"], p["titre"]) for p in contenu["phases"]] == [(1, "Recette")]
    assert {livrable["phase"] for livrable in contenu["livrables"]} == {1}
    phases_en_ligne = [
        ligne
        for ligne in lignes_hubspot[DEAL].values()
        if ligne.get("numero_de_phase") not in (None, "0")
    ]
    assert [ligne["name"] for ligne in phases_en_ligne] == ["Recette"]


def test_gen17_une_liste_visee_seule_corrige_les_phases_en_place(
    requete_carte, liaison_carte, entetes_write, etude
):
    """Le bouton du bandeau n'envoie que les phases, chacune avec son origine : elles se
    corrigent en place, sans exiger les livrables."""
    reponse = _corriger_contenu(
        requete_carte,
        entetes_write,
        phases=[{**_phase_corrigee(PHASE_SERVIE, nb_jeh=30), "origine": 1}],
    )

    assert reponse.status_code == 200, reponse.text


def test_gen17_le_contenu_sans_confirmation_ni_liste_n_ecrit_rien(
    requete_carte, liaison_carte, entetes_write, etude, db: Session
):
    sans_confirmation = _corriger_contenu(
        requete_carte, entetes_write, confirmation=False, livrables=[{"nom": "Site", "phase": 1}]
    )
    sans_liste = _corriger_contenu(requete_carte, entetes_write)

    assert sans_confirmation.status_code == 422, sans_confirmation.text
    assert erreur(sans_confirmation)["details"]["errors"][0]["loc"][-1] == "confirmation"
    assert sans_liste.status_code == 422, sans_liste.text
    assert erreur(sans_liste)["details"]["errors"][0]["type"] == "liste_non_corrigee"
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []


def test_gen17_un_read_ne_corrige_pas_le_contenu(
    requete_carte, liaison_carte, entetes_read, etude, db: Session
):
    reponse = _corriger_contenu(
        requete_carte, entetes_read, livrables=[{"nom": "Site", "phase": 1}]
    )

    assert reponse.status_code == 403, reponse.text
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []


# --- Depuis la fiche de l'étude, dans l'admin (ADM-06) -------------------------------------
# Les mêmes listes et la même écriture que l'onglet « Contenu » de la carte, sous
# `/etudes/{id}/contenu/correction`, réservées à `eticdocs.manage`.


def _chemin_contenu_admin(etude_id: int) -> str:
    return f"/api/v1/etudes/{etude_id}/contenu/correction"


def test_adm06_la_fiche_sert_le_contenu_a_corriger_pre_rempli(client, entetes_manage, etude):
    reponse = client.get(_chemin_contenu_admin(etude.id), headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    corrections = reponse.json()["corrections"]
    assert corrections["phases"] == [{**PHASE_SERVIE, "prix_jeh": 410.0}]
    assert [(liv["nom"], liv["phase"]) for liv in corrections["livrables"]] == [
        ("Maquettes", 1),
        ("Site", 1),
    ]
    assert corrections["intervenants"] == [INTERVENANT]


def test_adm06_la_fiche_sans_json_n_a_rien_a_corriger(client, entetes_manage, make_etude):
    nue = make_etude(numero="0421", hubspot_deal_id=DEAL)

    reponse = client.get(_chemin_contenu_admin(nue.id), headers=entetes_manage)

    assert reponse.status_code == 200, reponse.text
    assert reponse.json() == {"corrections": None}


def test_adm06_un_livrable_se_rattache_depuis_la_fiche(client, entetes_manage, etude, db: Session):
    """La correction de la carte, depuis l'admin : incohérence levée, listes relues, audit
    d'origine « contenu »."""
    _ecrire_json(
        client, entetes_manage, etude, livrables=[LIVRABLES[0], {"nom": "Site", "phase": None}]
    )
    lues = client.get(_chemin_contenu_admin(etude.id), headers=entetes_manage).json()
    maquettes, site = lues["corrections"]["livrables"]

    reponse = client.post(
        _chemin_contenu_admin(etude.id),
        json={"confirmation": True, "livrables": [maquettes, {**site, "phase": 1}]},
        headers=entetes_manage,
    )

    assert reponse.status_code == 200, reponse.text
    corps = reponse.json()
    assert corps["incoherences_creees"] == []
    livrables = corps["corrections"]["livrables"]
    assert [(liv["id"], liv["phase"]) for liv in livrables] == [
        (maquettes["id"], 1),
        (site["id"], 1),
    ]
    assert incoherences.ouvertes_pour_transaction(db, DEAL) == []
    (entree,) = evenements_audit(db, action=audit.ACTION_JSON_CORRECTION)
    assert entree.details["origine"] == "contenu"


def test_adm06_la_fiche_refuse_une_correction_non_confirmee_ou_hors_manage(
    client, entetes_manage, entetes_write, etude, db: Session
):
    corps = {"livrables": [{"nom": "Site", "phase": 1}]}
    sans_confirmation = client.post(
        _chemin_contenu_admin(etude.id), json=corps, headers=entetes_manage
    )
    sans_droit = client.post(
        _chemin_contenu_admin(etude.id),
        json={**corps, "confirmation": True},
        headers=entetes_write,
    )

    assert sans_confirmation.status_code == 422, sans_confirmation.text
    assert erreur(sans_confirmation)["details"]["errors"][0]["loc"][-1] == "confirmation"
    assert sans_droit.status_code == 403, sans_droit.text
    assert evenements_audit(db, action=audit.ACTION_JSON_CORRECTION) == []
