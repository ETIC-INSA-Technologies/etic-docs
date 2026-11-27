"""Génération composée d'un Google Slides, de bout en bout — GEN-09, GEN-10, GEN-12, GEN-14,
NFR-06.

Même dispositif que `test_generation_composee.py` (le volet Docs) : la route de génération, le
vrai client Drive et le vrai client Docs/Slides sur les services Google simulés, et les éléments
des listes posés par un faux `FournisseurElements` (fixture `elements`). Le template est une
proposition commerciale réduite : une page de garde, le budget (tableau à lignes répétées), une
diapositive par phase et la diapositive « Livrables clients », conditionnelle.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.core.typographie import montant_document
from app.integrations.docs_slides_structure import StructurePresentation, lire_presentation
from app.integrations.drive import MIME_PRESENTATION
from app.models import Document
from app.services.resolution_balises import Resolution
from tests.aides import rattacher_balise
from tests.aides_generation import (
    RACINE_DRIVE,
    _a_la_corbeille,
    _erreur,
    _generer,
    _sources,  # noqa: F401 - sources de la génération (autouse)
)
from tests.faux_docs_slides_structure import diapositive, forme, groupe, presentation, tableau
from tests.faux_drive import lecture_de_contenu, requete_en_panne
from tests.faux_elements import FauxElements
from tests.test_generation_composee import _ecrire_json

NOM_COPIE = "0421 - PC - Proposition commerciale"

H = 300_000


def _template_pc(*, notes_phase: str = "{{#repeat phases}}") -> dict[str, Any]:
    budget = tableau(
        "budget_tableau",
        [["Phase", "Prix"], ["{{phase.titre}}", "{{phase.prix_phase}}"], ["Total", "{{numero}}"]],
        hauteur_ligne=H,
    )
    budget["transform"]["translateY"] = 1_000_000
    clients = tableau("clients_tableau", [["Élément"], ["{{element_client.nom}}"]])
    return presentation(
        diapositive("garde", forme("garde_titre", "Proposition {{numero}}")),
        diapositive(
            "budget",
            forme("budget_zone", titre="zone", y=1_000_000, hauteur=12 * H),
            budget,
        ),
        diapositive(
            "phase",
            forme("phase_titre", "Phase {{phase.numero}} — {{phase.titre}}", taille_pt=24),
            forme("phase_description", "{{phase.description}}", taille_pt=14, y=1_200_000),
            notes=notes_phase,
        ),
        diapositive(
            "clients",
            forme("clients_titre", "Livrables clients"),
            forme("clients_zone", titre="zone", hauteur=4_000_000),
            clients,
            notes="{{#if elements_client not empty}}",
        ),
    )


@pytest.fixture
def type_pc(db: Session, type_reference, drive_simule):
    def _type(structure: dict[str, Any] | None = None):
        type_document = type_reference(
            "PC",
            template_drive_file_id=drive_simule.deposer_template(
                "Modèle PC",
                racine=RACINE_DRIVE,
                mime_type=MIME_PRESENTATION,
                structure=structure or _template_pc(),
            ),
        )
        rattacher_balise(db, type_document, "numero", "etude.numero")
        return type_document

    return _type


@pytest.fixture
def elements(monkeypatch: pytest.MonkeyPatch):
    def _poser(listes: dict[str, list[dict[str, str]]]) -> FauxElements:
        faux = FauxElements(listes)
        monkeypatch.setattr(Resolution, "fournisseur", lambda _resolution: faux)
        return faux

    return _poser


def _phases(nombre: int) -> list[dict[str, str]]:
    return [
        {
            "numero": str(rang),
            "titre": f"Étape {rang}",
            "prix_phase": f"{rang} 000 €",
            "description": f"Ce que fait l'étape {rang}.",
        }
        for rang in range(1, nombre + 1)
    ]


def _composee(drive_simule, file_id: str) -> StructurePresentation:
    return lire_presentation(drive_simule.structures[file_id])


def _lectures(drive_simule) -> list[tuple[str, bool]]:
    """Chaque `presentations.get` : le fichier lu, et s'il l'a été sous un masque (structuré)."""
    return [
        (kw["presentationId"], bool(kw.get("fields")))
        for nom, kw in drive_simule.appels
        if nom == "get.presentationId" and lecture_de_contenu(kw)
    ]


def _copie(drive_simule) -> str:
    copies = [f for f in drive_simule.fichiers if f["name"] == NOM_COPIE]
    assert copies, "aucune copie du template : l'échec est survenu avant la copie"
    return str(copies[-1]["id"])


def _textes(diapo) -> list[str]:
    textes: list[str] = []
    for element in diapo.elements:
        if element.texte is not None and element.texte.texte:
            textes.append(element.texte.texte.removesuffix("\n"))
        if element.tableau is not None:
            textes.extend(
                c.texte.texte.removesuffix("\n")
                for ligne in element.tableau.lignes
                for c in ligne.cellules
            )
    return textes


def test_gen09_une_pc_se_compose_puis_se_remplit(
    client, entetes_manage, etude, type_pc, elements, drive_simule
):
    """Deux phases, aucun élément à fournir : le budget tient sur sa diapositive, une diapositive
    par phase, « Livrables clients » retirée ; les balises ordinaires remplies partout, les
    directives retirées des notes, aucun avertissement."""
    type_document = type_pc()
    elements({"phases": _phases(2), "elements_client": []})

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert corps["avertissements"] == []
    composee = _composee(drive_simule, corps["drive_file_id"])
    assert [_textes(d) for d in composee.diapositives] == [
        ["Proposition 0421"],
        ["Phase", "Prix", "Étape 1", "1 000 €", "Étape 2", "2 000 €", "Total", "0421"],
        ["Phase 1 — Étape 1", "Ce que fait l'étape 1."],
        ["Phase 2 — Étape 2", "Ce que fait l'étape 2."],
    ]
    assert all("{{" not in d.notes for d in composee.diapositives)
    # Le template reste intact.
    template = lire_presentation(drive_simule.structures[type_document.template_drive_file_id])
    assert len(template.diapositives) == 4


def test_sig_les_directives_de_signature_restent_sur_leur_diapositive(
    client, entetes_manage, etude, type_pc, elements, drive_simule
):
    """Comme en Docs : ni balise à remplacer, ni rendu — la génération aboutit et la copie garde
    les directives, ancres du PDF envoyé en signature."""
    structure = _template_pc()
    structure["slides"].append(
        diapositive(
            "signatures",
            forme("signature_etic", "Pour ETIC {{#signature president}}"),
            tableau("signature_client", [["Le client {{numero}}"], ["{{#signature recipient}}"]]),
        )
    )
    elements({"phases": _phases(1), "elements_client": []})

    reponse = _generer(client, entetes_manage, etude, type_pc(presentation(*structure["slides"])))

    assert reponse.status_code == 201, reponse.text
    derniere = _composee(drive_simule, reponse.json()["drive_file_id"]).diapositives[-1]
    assert _textes(derniere) == [
        "Pour ETIC {{#signature president}}",
        "Le client 0421",
        "{{#signature recipient}}",
    ]


def test_gen10_quinze_phases_paginent_le_budget_total_sur_la_derniere(
    client, entetes_manage, etude, type_pc, elements, drive_simule
):
    elements({"phases": _phases(15), "elements_client": [{"nom": "Charte graphique"}]})

    reponse = _generer(client, entetes_manage, etude, type_pc())

    assert reponse.status_code == 201, reponse.text
    composee = _composee(drive_simule, reponse.json()["drive_file_id"])
    budget, suite = composee.diapositives[1:3]
    assert _textes(budget)[:2] == _textes(suite)[:2] == ["Phase", "Prix"]
    assert "Total" not in _textes(budget)
    assert _textes(suite)[-2:] == ["Total", "0421"]
    assert len(_textes(budget)) == 2 + 2 * 8
    assert len(_textes(suite)) == 2 + 2 * 7 + 2
    # 2 garde/budget + 1 suite + 15 phases + « Livrables clients », gardée.
    assert len(composee.diapositives) == 1 + 2 + 15 + 1
    assert _textes(composee.diapositives[-1]) == [
        "Livrables clients",
        "Élément",
        "Charte graphique",
    ]


def test_gen12_une_description_qui_ne_tient_pas_est_signalee_et_la_generation_aboutit(
    client, entetes_manage, etude, type_pc, elements, drive_simule, db: Session
):
    phases = _phases(2)
    phases[1]["description"] = "Une description bien trop longue pour son cadre. " * 12
    elements({"phases": phases, "elements_client": []})

    reponse = _generer(client, entetes_manage, etude, type_pc())

    assert reponse.status_code == 201, reponse.text
    (avertissement,) = reponse.json()["avertissements"]
    assert avertissement["code"] == "texte_deborde"
    assert avertissement["message"].startswith("Diapositive 4 (phase 2)")
    composee = _composee(drive_simule, reponse.json()["drive_file_id"])
    assert _textes(composee.diapositives[3])[1] == phases[1]["description"].removesuffix("\n")
    assert db.query(Document).count() == 1


def test_gen04_une_liste_obligatoire_vide_refuse_avant_toute_copie(
    client, entetes_manage, etude, type_pc, elements, drive_simule, db: Session
):
    """Aucune phase : le budget et la diapositive répétée, qu'aucune condition n'encadre,
    refusent (GEN-04) — dès la préparation, qui rejoue la composition à blanc : aucun
    fichier créé."""
    elements({"phases": [], "elements_client": []})

    corps = _erreur(_generer(client, entetes_manage, etude, type_pc()), 409)

    assert corps["details"]["raison"] == "donnees_manquantes"
    assert [d["cle"] for d in corps["details"]["donnees_manquantes"]] == ["phases"]
    assert drive_simule.parametres("copy") == []
    assert db.query(Document).count() == 0


def test_gen16_le_budget_imprime_offert_sur_la_phase_offerte(
    client, entetes_manage, etude, type_pc, drive_simule
):
    """De bout en bout, phases réelles écrites par la route d'édition et vraie résolution : la
    phase offerte porte « OFFERT », l'optionnelle son prix ; la facturée fait les 1 600 € de la
    transaction (MET-10)."""
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {
            "phases": [
                {"numero": 1, "titre": "Réalisation", "nb_jeh": 4, "prix_jeh": 400.0},
                {
                    "numero": 2,
                    "titre": "Formation",
                    "nb_jeh": 2,
                    "prix_jeh": 400.0,
                    "offerte": True,
                },
                {
                    "numero": 3,
                    "titre": "Suivi",
                    "nb_jeh": 1,
                    "prix_jeh": 300.0,
                    "optionnelle": True,
                },
            ]
        },
    )
    budget = tableau(
        "budget_tableau",
        [["Phase", "Prix"], ["{{phase.titre}}", "{{phase.prix_phase}}"]],
        hauteur_ligne=H,
    )
    budget["transform"]["translateY"] = 1_000_000
    structure = presentation(
        diapositive(
            "budget",
            forme("budget_zone", titre="zone", y=1_000_000, hauteur=12 * H),
            budget,
        )
    )

    reponse = _generer(client, entetes_manage, etude, type_pc(structure))

    assert reponse.status_code == 201, reponse.text
    (diapo,) = _composee(drive_simule, reponse.json()["drive_file_id"]).diapositives
    assert _textes(diapo) == [
        "Phase",
        "Prix",
        "Réalisation",
        montant_document(1600.0),
        "Formation",
        "OFFERT",
        "Suivi",
        montant_document(300.0),
    ]


def test_gen21_une_diapositive_repetee_garde_la_balise_d_un_element_manquant(
    client, entetes_manage, etude, type_pc, drive_simule, db: Session
):
    """Génération forcée d'un Slides, de bout en bout : la phase sans description garde
    `{{phase.description}}` sur sa diapositive répétée, l'autre est remplie, et la balise laissée
    ne passe pas pour une balise d'élément perdue."""
    _ecrire_json(
        client,
        entetes_manage,
        etude,
        {
            "phases": [
                {
                    "numero": 1,
                    "titre": "Réalisation",
                    "description": "Le cœur du projet.",
                    "nb_jeh": 4,
                    "prix_jeh": 400.0,
                },
                {"numero": 2, "titre": "Formation", "nb_jeh": 2, "prix_jeh": 400.0},
            ]
        },
    )
    structure = presentation(
        diapositive(
            "phase",
            forme("phase_titre", "Phase {{phase.numero}} — {{phase.titre}}", taille_pt=24),
            forme("phase_description", "{{phase.description}}", taille_pt=14, y=1_200_000),
            notes="{{#repeat phases}}",
        )
    )

    reponse = _generer(client, entetes_manage, etude, type_pc(structure), forcer=True)

    assert reponse.status_code == 201, reponse.text
    corps = reponse.json()
    assert [d["cle"] for d in corps["balises_non_remplacees"]] == ["phase.description"]
    composee = _composee(drive_simule, corps["drive_file_id"])
    assert [_textes(d) for d in composee.diapositives] == [
        ["Phase 1 — Réalisation", "Le cœur du projet."],
        ["Phase 2 — Formation", "{{phase.description}}"],
    ]


def _template_ce() -> dict[str, Any]:
    """Une convention réduite : sommaire, grille des phases à une variante de quatre cartes,
    échéancier, budget."""
    cartes = [
        groupe(
            f"carte_{rang}",
            forme(f"carte_{rang}_titre", "{{phase.numero}}. {{phase.titre}}"),
            x=200_000 + rang * 2_000_000,
            y=1_000_000,
        )
        for rang in range(4)
    ]
    table = tableau("planning_tableau", [["Phase", ""], ["{{phase.titre}}", ""]], hauteur_ligne=H)
    table["transform"]["translateY"] = 1_000_000
    return presentation(
        diapositive(
            "garde",
            forme("sommaire", "{{numero}} : planning p. {{#page Planning}} sur {{#pages}}"),
        ),
        diapositive("phases", *cartes, notes="{{#grid phases}}"),
        diapositive(
            "planning",
            forme("planning_titre", "Planning {{#continued}}"),
            forme("planning_zone", titre="zone", y=1_000_000, largeur=8_000_000, hauteur=4 * H),
            table,
            forme("p", titre="phase", fond=(0.2, 0.4, 0.8), y=4_000_000),
            forme("r", titre="acceptance", fond=(0.6, 0.8, 1.0), y=4_000_000),
            forme("o", titre="option", fond=(0.8, 0.8, 0.8), y=4_000_000),
            forme("e", titre="milestone sent", largeur=100_000, hauteur=100_000),
            forme("v", titre="milestone validated", largeur=100_000, hauteur=100_000),
            notes="{{#timeline}}\n{{#section Planning}}",
        ),
        diapositive("budget", forme("budget_titre", "Budget")),
    )


def test_gen11_gen13_gen15_une_ce_se_compose_en_un_lot_puis_se_remplit(
    client, entetes_manage, etude, type_pc, elements, drive_simule
):
    """Trois phases dont la première livre : la grille garde trois cartes, l'échéancier quatre
    lignes sur deux diapositives (zone de trois), le sommaire compte la suite. Un lot de
    composition, un lot de remplacement : NFR-10 se compte en appels."""
    phases = [
        {**phase, "semaine_debut": str(rang), "semaine_fin": str(rang)}
        for rang, phase in enumerate(_phases(3), start=1)
    ]
    elements({"phases": phases, "livrables": [{"nom": "Rapport", "phase": "1"}]})

    type_document = type_pc(_template_ce())

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    composee = _composee(drive_simule, reponse.json()["drive_file_id"])
    assert len(composee.diapositives) == 5
    assert _textes(composee.diapositives[0]) == ["0421 : planning p. 3 sur 5"]
    cartes = [e.enfants[0] for e in composee.diapositives[1].elements]
    assert [c.texte.texte.removesuffix("\n") for c in cartes if c.texte] == [
        "1. Étape 1",
        "2. Étape 2",
        "3. Étape 3",
    ]
    assert [_textes(d)[0] for d in composee.diapositives[2:4]] == [
        "Planning (1/2)",
        "Planning (2/2)",
    ]
    lots = [nom for nom, _ in drive_simule.appels if nom.startswith("batchUpdate")]
    assert len(lots) == 2
    # Trois `get` : le template une fois, entier (texte et structure) ; la copie structurée
    # avant de composer ; son texte après, la grille ayant retiré ses cartes en trop.
    copie = reponse.json()["drive_file_id"]
    assert _lectures(drive_simule) == [
        (type_document.template_drive_file_id, False),
        (copie, True),
        (copie, False),
    ]


def test_gen13_une_etude_trop_longue_pour_la_zone_refuse_avant_toute_copie(
    client, entetes_manage, etude, type_pc, elements, drive_simule, db: Session
):
    """Deux cents semaines ne tiennent pas dans la zone, même au mois : le template ne laisse
    pas la place de cette étude — refus nommé dès la préparation, aucun fichier créé."""
    phases = [{**_phases(1)[0], "semaine_debut": "1", "semaine_fin": "200"}]
    elements({"phases": phases, "livrables": []})

    corps = _erreur(_generer(client, entetes_manage, etude, type_pc(_template_ce())), 409)

    assert corps["details"]["raison"] == "template_mal_forme"
    assert "200 semaines" in corps["message"]
    assert drive_simule.parametres("copy") == []
    assert db.query(Document).count() == 0


def test_nfr06_un_echec_a_mi_composition_met_la_copie_a_la_corbeille(
    client,
    entetes_manage,
    etude,
    type_pc,
    elements,
    drive_simule,
    docs_slides_simule,
    db: Session,
):
    """Une panne du lot de composition met la copie à la corbeille, sans rien référencer
    (GEN-09, NFR-06). Celle du lot de remplacement qui suit est compensée par le même `try`
    (`ecriture.generer`), quelle que soit l'étape :
    `test_generation.py::test_nfr06_un_echec_du_remplissage_des_balises_…`."""
    type_document = type_pc()
    elements({"phases": _phases(3), "elements_client": []})
    presentations_reelles = docs_slides_simule.presentations
    lots: list[int] = []

    class _PresentationsEnPanne:
        def __getattr__(self, nom: str) -> Any:
            return getattr(presentations_reelles(), nom)

        def batchUpdate(self, **kw: Any):  # noqa: N802 - nom imposé par l'API Google
            lots.append(1)
            if len(lots) == 1:
                drive_simule.appels.append(("batchUpdate.presentationId", kw))
                return requete_en_panne(drive_simule, 500)
            return presentations_reelles().batchUpdate(**kw)

    docs_slides_simule.presentations = _PresentationsEnPanne  # type: ignore[method-assign]
    try:
        reponse = _generer(client, entetes_manage, etude, type_document)
    finally:
        docs_slides_simule.presentations = presentations_reelles  # type: ignore[method-assign]

    _erreur(reponse, 502)
    assert len(lots) == 1
    assert _a_la_corbeille(drive_simule, _copie(drive_simule)) is True
    assert db.query(Document).count() == 0


def test_gen09_un_slides_sans_rendu_suit_le_chemin_de_toujours(
    client, entetes_manage, etude, type_pc, drive_simule, docs_slides_simule
):
    """Un Slides est toujours analysé structuré avant la copie — ses directives seraient dans
    les notes, que le relevé du texte ne lit pas —, sur le même `get` que son texte ; sans
    rendu, ni relecture de la copie ni lot de composition : un remplacement."""
    structure = presentation(diapositive("garde", forme("t", "Proposition {{numero}}")))
    type_document = type_pc(structure)

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    assert reponse.json()["avertissements"] == []
    assert docs_slides_simule.texte(reponse.json()["drive_file_id"]) == "Proposition 0421"
    assert _lectures(drive_simule) == [(type_document.template_drive_file_id, False)]
    assert len([nom for nom, _ in drive_simule.appels if nom.startswith("batchUpdate")]) == 1
