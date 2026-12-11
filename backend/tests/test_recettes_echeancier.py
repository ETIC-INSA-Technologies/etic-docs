"""Lignes de recette de l'échéancier, une option de la génération — GEN-13 (cahier §5.7).

Bout en bout sur le dispositif de `test_generation_composee_slides.py` (services Google
simulés, éléments des listes posés par `elements`) : une convention réduite dont une
diapositive porte `{{#timeline}}`. La question n'est posée que si le template porte un
échéancier, pré-remplie avec le dernier choix de l'étude, « avec » par défaut ; sans recettes,
l'échéancier ne dessine qu'une ligne par phase, et la légende du jalon « validé » disparaît.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.models import Etude
from app.services import audit
from app.services.generation import demandes
from tests import test_generation_composee_slides as composee
from tests.aides import erreur, evenements_audit, rattacher_balise
from tests.aides_generation import (
    SIMULATION,
    _generer,
    _sources,  # noqa: F401 - sources de la génération (autouse)
)
from tests.faux_docs_slides_structure import forme, groupe, reindexer
from tests.test_generation_composee_slides import (
    _composee,
    _phases,
    _template_ce,
    _template_pc,
    _textes,
)

#: Les fixtures du dispositif composé : le type PC sur un template donné, les éléments posés.
type_pc = composee.type_pc
elements = composee.elements

ENREGISTREMENT = "/api/v1/generation/recettes"
CHEMIN_CARTE = "/api/v1/carte/generation/recettes"


def _corps(etude, type_document, **champs: Any) -> dict[str, Any]:
    return {"etude_id": etude.id, "type_document_id": type_document.id, **champs}


def _demandes(apercu: dict[str, Any]) -> list[dict[str, Any]]:
    return [d for d in apercu["demandes"] if d["sorte"] == "recettes"]


def _template_legende_conditionnelle() -> dict[str, Any]:
    """La convention réduite, la légende des recettes — sa couleur et son libellé — dans un
    groupe que la donnée « Oui / Non » garde ou retire."""
    structure = _template_ce()
    planning = next(d for d in structure["slides"] if d["objectId"] == "planning")
    elements_page = planning["pageElements"]
    recette = next(e for e in elements_page if e.get("title") == "acceptance")
    elements_page.remove(recette)
    elements_page.append(
        groupe(
            "legende_recette",
            recette,
            forme("legende_recette_libelle", "Recette", y=4_000_000),
            titre="{{#if recettes_echeancier is Oui}}",
        )
    )
    reindexer(structure, document=False)
    return structure


def _phases_planifiees(elements, nombre: int) -> None:
    """Des phases d'une semaine chacune, dont seule la première livre."""
    phases = [
        {**phase, "semaine_debut": str(rang), "semaine_fin": str(rang)}
        for rang, phase in enumerate(_phases(nombre), start=1)
    ]
    elements({"phases": phases, "livrables": [{"nom": "Rapport", "phase": "1"}]})


def _trois_phases(elements) -> None:
    """Trois phases, la première livre : quatre lignes avec sa recette."""
    _phases_planifiees(elements, 3)


class _Rendus:
    """Un template Slides analysé, avec ou sans échéancier."""

    def __init__(self, echeancier: bool) -> None:
        self.porte_un_echeancier = echeancier


def test_gen13_sans_echeancier_le_document_garde_la_duree_avec_recettes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Le choix « sans » de l'étude ne vaut que pour un document dont le template porte un
    échéancier : un PVF, un RM ou un Docs gardent la durée recettes comprises."""
    monkeypatch.setattr(demandes, "AnalysePresentation", _Rendus)
    sans = Etude(recettes_echeancier=False)
    assert demandes.recettes_retenues(sans, None) is True
    assert demandes.recettes_retenues(sans, _Rendus(echeancier=False)) is True
    assert demandes.recettes_retenues(sans, _Rendus(echeancier=True)) is False
    assert demandes.recettes_retenues(Etude(), _Rendus(echeancier=True)) is True
    assert demandes.demande_recettes(sans, rendus=None) == ()


def test_gen13_la_question_n_est_posee_que_si_le_template_porte_un_echeancier(
    client, entetes_manage, etude, type_pc, elements
):
    _trois_phases(elements)

    avec = client.post(
        SIMULATION, headers=entetes_manage, json=_corps(etude, type_pc(_template_ce()))
    )
    sans = client.post(
        SIMULATION, headers=entetes_manage, json=_corps(etude, type_pc(_template_pc()))
    )

    assert avec.status_code == 200, avec.text
    assert _demandes(avec.json()) == [{"sorte": "recettes", "recettes": True, "enregistre": False}]
    assert sans.status_code == 200, sans.text
    assert _demandes(sans.json()) == []


def test_gen13_sans_recettes_enregistre_journalise_et_pre_remplit(
    client, entetes_manage, etude, type_pc, elements, db: Session
):
    _trois_phases(elements)
    type_document = type_pc(_template_ce())

    reponse = client.post(
        ENREGISTREMENT, headers=entetes_manage, json=_corps(etude, type_document, recettes=False)
    )

    assert reponse.status_code == 200, reponse.text
    attendue = [{"sorte": "recettes", "recettes": False, "enregistre": True}]
    assert _demandes(reponse.json()) == attendue
    db.expire_all()
    assert db.get(Etude, etude.id).recettes_echeancier is False
    (entree,) = evenements_audit(db, action=audit.ACTION_RECETTES_CONFIRMATION)
    assert (entree.details["type_code"], entree.details["recettes"]) == ("PC", False)
    # Le choix vaut pour l'étude : l'aperçu suivant le reprend.
    suivant = client.post(SIMULATION, headers=entetes_manage, json=_corps(etude, type_document))
    assert _demandes(suivant.json()) == attendue


@pytest.mark.parametrize(
    ("recettes", "nombre", "pages"), [(True, 3, 2), (False, 3, 1), (False, 4, 2)]
)
def test_gen13_les_recettes_et_leur_legende_suivent_l_option(
    client,
    entetes_manage,
    etude,
    type_pc,
    elements,
    drive_simule,
    db: Session,
    recettes: bool,
    nombre: int,
    pages: int,
):
    """Zone de trois lignes, la première phase livre. Avec recettes, trois phases font quatre
    lignes sur deux diapositives. Sans : une ligne par phase, la légende des recettes retirée
    par sa condition et la forme du jalon « validé » par la génération, sur chaque diapositive ;
    celle du jalon « envoyé » reste."""
    _phases_planifiees(elements, nombre)
    type_document = type_pc(_template_legende_conditionnelle())
    rattacher_balise(db, type_document, "recettes_echeancier", "etude.recettes_echeancier")
    etude.recettes_echeancier = recettes
    db.flush()

    reponse = _generer(client, entetes_manage, etude, type_document)

    assert reponse.status_code == 201, reponse.text
    document = _composee(drive_simule, reponse.json()["drive_file_id"])
    plannings = [
        d
        for d in document.diapositives
        if _textes(d)[:1] in (["Planning "], ["Planning (1/2)"], ["Planning (2/2)"])
    ]
    assert len(plannings) == pages
    for planning in plannings:
        titres = {element.titre for element in planning.elements}
        assert ("milestone validated" in titres) is recettes
        assert "milestone sent" in titres
        assert any(e.enfants for e in planning.elements) is recettes


def test_gen13_un_type_sans_echeancier_est_refuse_avant_hubspot(
    client, entetes_manage, etude, type_pc, db: Session
):
    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_manage,
        json=_corps(etude, type_pc(_template_pc()), recettes=False),
    )

    assert reponse.status_code == 422, reponse.text
    (motif,) = erreur(reponse)["details"]["errors"]
    assert (motif["loc"], motif["type"]) == (["body", "type_document_id"], "recettes_non_attendues")
    db.expire_all()
    assert db.get(Etude, etude.id).recettes_echeancier is None
    assert evenements_audit(db, action=audit.ACTION_JSON_RESYNCHRONISATION) == []


@pytest.mark.usefixtures("liaison_carte")
def test_gen13_la_carte_enregistre_et_recoit_l_apercu_recalcule(
    requete_carte, entetes_write, etude, type_pc, elements
):
    _trois_phases(elements)
    type_document = type_pc(_template_ce())

    reponse = requete_carte(
        CHEMIN_CARTE,
        corps={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "type_document_id": type_document.id,
            "recettes": False,
        },
        entetes_droits=entetes_write,
    )

    assert reponse.status_code == 200, reponse.text
    assert _demandes(reponse.json()) == [
        {"sorte": "recettes", "recettes": False, "enregistre": True}
    ]


def test_gen13_un_write_n_enregistre_rien_depuis_l_admin(
    client, entetes_write, etude, type_pc, db: Session
):
    reponse = client.post(
        ENREGISTREMENT,
        headers=entetes_write,
        json=_corps(etude, type_pc(_template_ce()), recettes=False),
    )

    assert reponse.status_code == 403, reponse.text
    db.expire_all()
    assert db.get(Etude, etude.id).recettes_echeancier is None
