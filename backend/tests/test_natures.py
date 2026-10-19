"""Registre des natures et cible des types — MET-04 amendée, MET-16, décision §15.19.

Le registre (`core/natures.py`) est le seul endroit du code qui connaît une nature ; les
migrations en recopient la liste (un `CHECK` est un instantané, `DATABASE.md` §8). Ces tests
figent le tableau de MET-04, la règle de la cible, et vérifient que les copies des migrations
`0026` (tables remises à zéro) et `0027` (natures, types de contrat) suivent le code.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core import natures
from app.core.constants import FAMILLES_DOCUMENT, TYPES_CONTRAT
from app.models import Base
from tests.aides import charger_module

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def test_met04_les_quinze_natures_du_cahier() -> None:
    assert natures.CODES_NATURE == (
        "PC",
        "NDA",
        "CE",
        "CC",
        "BC",
        "AVCE",
        "AVCC",
        "AVBC",
        "CER",
        "BCR",
        "PVFR",
        "PVF",
        "RM",
        "ARM",
        "RMR",
    )
    assert {code for code, d in natures.NATURES.items() if d.accepte_avenants} == {
        "CE",
        "CC",
        "BC",
        "RM",
    }
    assert {code: d.avenant_de for code, d in natures.NATURES.items() if d.avenant_de} == {
        "AVCE": ("CE",),
        "AVCC": ("CC",),
        "AVBC": ("BC",),
        "CER": ("CE",),
        "BCR": ("BC",),
        "ARM": ("RM",),
        "RMR": ("RM",),
    }
    assert {code: d.cible for code, d in natures.NATURES.items() if d.cible != "etude"} == {
        "PVFR": natures.CIBLE_LIVRABLE,
        "RM": natures.CIBLE_INTERVENANT,
        "ARM": natures.CIBLE_INTERVENANT,
        "RMR": natures.CIBLE_INTERVENANT,
    }
    # Les factures restent des types libres : Pennylane les produit (§3.3).
    assert not {"FA", "FI", "FS", "AV"} & set(natures.NATURES)


def test_met04_une_nature_est_coherente_avec_ses_liens() -> None:
    """Un avenant complète une nature qui reçoit des avenants, de même cible ; il n'en reçoit
    pas lui-même. Les familles sont celles du référentiel."""
    for definition in natures.NATURES.values():
        assert definition.famille in FAMILLES_DOCUMENT
        if definition.avenant_de:
            assert not definition.accepte_avenants
        for parent in definition.avenant_de:
            assert natures.NATURES[parent].accepte_avenants
            assert natures.NATURES[parent].cible == definition.cible


@pytest.mark.parametrize(
    ("nature", "famille", "cible"),
    [
        ("RM", "intervenant", natures.CIBLE_INTERVENANT),
        ("PVFR", "contractuel", natures.CIBLE_LIVRABLE),
        ("CE", "contractuel", natures.CIBLE_ETUDE),
        (None, "intervenant", natures.CIBLE_INTERVENANT),
        (None, "contractuel", natures.CIBLE_ETUDE),
        (None, "tresorerie", natures.CIBLE_ETUDE),
    ],
)
def test_met04_la_cible_vient_de_la_nature_sinon_de_la_famille(
    nature: str | None, famille: str, cible: str
) -> None:
    assert natures.cible(nature=nature, famille=famille) == cible


def test_0027_recopie_les_natures_et_les_types_de_contrat() -> None:
    (chemin,) = VERSIONS.glob("0027_*.py")
    migration = charger_module(chemin)

    assert migration.CODES_NATURE == natures.CODES_NATURE
    assert migration.TYPES_CONTRAT == TYPES_CONTRAT


def test_0026_efface_toutes_les_tables_sauf_les_parametres() -> None:
    """§15.19 : tout est effacé sauf les paramètres. Une table ajoutée aux modèles **avant**
    `0026` sans y être recopiée y échapperait ; celles créées après (`0027`) sont vides."""
    (chemin,) = VERSIONS.glob("0026_*.py")
    migration = charger_module(chemin)
    posterieures = {"types_document_templates"}

    assert set(migration.TABLES_EFFACEES) == set(Base.metadata.tables) - {
        "parametres",
        *posterieures,
    }
