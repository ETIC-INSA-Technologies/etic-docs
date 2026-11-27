"""Registre des natures et cible des types — MET-04 amendée, MET-16, décision §15.19.

Le registre (`core/natures.py`) est le seul endroit du code qui connaît une nature ; les
migrations en recopient la liste (un `CHECK` est un instantané, `DATABASE.md` §8). Ces tests
figent le tableau de MET-04, la règle de la cible, et vérifient que les copies des migrations
`0027` (types de contrat) et `0033` (natures) suivent le code.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core import natures, references
from app.core.constants import FAMILLES_DOCUMENT, TYPES_CONTRAT
from tests.aides import charger_module

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def test_met04_les_dix_sept_natures_du_cahier() -> None:
    assert natures.CODES_NATURE == (
        "PC",
        "NDA",
        "CE",
        "CC",
        "BC",
        "CEAV",
        "CCAV",
        "BCAV",
        "CERU",
        "BCRE",
        "BCRU",
        "PVFR",
        "PVF",
        "RM",
        "RMAV",
        "RMRU",
        "AUTRE",
    )
    # Le seul document hors catégorie (§15.59) : famille autre, ne désigne que son étude.
    assert [code for code in natures.CODES_NATURE if natures.hors_categorie(code)] == ["AUTRE"]
    assert natures.NATURES["AUTRE"].famille == "autre"
    assert not natures.hors_categorie(None)
    assert {code for code, d in natures.NATURES.items() if d.accepte_avenants} == {
        "CE",
        "CC",
        "BC",
        "RM",
    }
    assert {code: d.avenant_de for code, d in natures.NATURES.items() if d.avenant_de} == {
        "CEAV": ("CE",),
        "CCAV": ("CC",),
        "BCAV": ("BC",),
        "CERU": ("CE",),
        "BCRE": ("BC",),
        "BCRU": ("BC",),
        "RMAV": ("RM",),
        "RMRU": ("RM",),
    }
    assert {code: d.cible for code, d in natures.NATURES.items() if d.cible != "etude"} == {
        "PVFR": natures.CIBLE_LIVRABLE,
        "RM": natures.CIBLE_INTERVENANT,
        "RMAV": natures.CIBLE_INTERVENANT,
        "RMRU": natures.CIBLE_INTERVENANT,
    }
    # Le RM seul porte le numéro de son intervenant (§15.29).
    assert [code for code in natures.CODES_NATURE if natures.porte_numero_intervenant(code)] == [
        "RM"
    ]
    # Les factures restent des types libres : Pennylane les produit (§3.3).
    assert not {"FA", "FI", "FS", "AV"} & set(natures.NATURES)


def test_signature_toutes_les_natures_contractuelles_et_intervenant_pas_la_pc() -> None:
    """Décision du 2026-10-29 : les familles contractuel et intervenant s'envoient en
    signature électronique, la PC non, un type libre jamais."""
    signables = [code for code in natures.CODES_NATURE if natures.nature_signable(code)]

    assert signables == [code for code in natures.CODES_NATURE if code not in {"PC", "AUTRE"}]
    assert {natures.NATURES[code].famille for code in signables} == {
        "contractuel",
        "intervenant",
    }
    assert not natures.nature_signable(None)
    assert not natures.nature_signable("FA")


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


def test_met04_le_bc_rectificatif_porte_les_exigences_du_bc() -> None:
    """§15.27 : le BC Rectificatif réécrit tout le BC — acompte et corrections du BC —, mais,
    avenant, il ne reçoit pas d'avenant."""
    bc, rectificatif = natures.NATURES["BC"], natures.NATURES["BCRE"]

    assert rectificatif.demande_acompte == bc.demande_acompte is True
    assert rectificatif.corrections == bc.corrections
    assert (rectificatif.famille, rectificatif.cible) == (bc.famille, bc.cible)
    assert not rectificatif.accepte_avenants
    # Les avenants CEAV et BCAV, eux, ne demandent ni acompte ni correction (2026-10-20).
    for code in ("CEAV", "BCAV"):
        assert not natures.NATURES[code].demande_acompte
        assert natures.NATURES[code].corrections == ()


def test_met04_un_code_d_avenant_est_son_origine_puis_sa_sorte() -> None:
    """§15.29 : `<origine><sorte>`, quatre lettres sans tiret ; le code affiché les sépare."""
    for code, definition in natures.NATURES.items():
        if definition.modification is None:
            continue
        sigle = natures.SIGLES_MODIFICATION[definition.modification]
        assert code == definition.avenant_de[0] + sigle
        assert references.code_affiche(code, code) == f"{definition.avenant_de[0]} {sigle}"
    assert references.code_affiche("CE", "CE") == "CE"
    assert references.code_affiche("XY", None) == "XY"


def test_met04_chaque_avenant_dit_sa_sorte_de_modification() -> None:
    """§15.27 : un avenant ajoute sa mention, un BC Rectificatif remplace le BC, une rupture
    n'entre pas dans la citation du contrat. Hors avenant, et pour un type libre : rien."""
    assert {code: d.modification for code, d in natures.NATURES.items() if d.avenant_de} == {
        "CEAV": natures.MODIFICATION_AVENANT,
        "CCAV": natures.MODIFICATION_AVENANT,
        "BCAV": natures.MODIFICATION_AVENANT,
        "CERU": natures.MODIFICATION_RUPTURE,
        "BCRE": natures.MODIFICATION_RECTIFICATIF,
        "BCRU": natures.MODIFICATION_RUPTURE,
        "RMAV": natures.MODIFICATION_AVENANT,
        "RMRU": natures.MODIFICATION_RUPTURE,
    }
    assert natures.modification("BC") is None
    assert natures.modification(None) is None


def test_0027_recopie_les_types_de_contrat_et_0056_les_natures() -> None:
    """Le dernier instantané de la liste des natures (`0056`) suit le code ; ceux qu'il
    remplace sont ceux de `0033`, `0032` puis `0027`."""
    (chemin_0027,) = VERSIONS.glob("0027_*.py")
    (chemin_0032,) = VERSIONS.glob("0032_*.py")
    (chemin_0033,) = VERSIONS.glob("0033_*.py")
    (chemin_0056,) = VERSIONS.glob("0056_*.py")
    m0027, m0032 = charger_module(chemin_0027), charger_module(chemin_0032)
    m0033, m0056 = charger_module(chemin_0033), charger_module(chemin_0056)

    assert m0056.CODES_NATURE == natures.CODES_NATURE
    assert m0056._AVANT == m0033.CODES_NATURE
    assert m0033._AVANT == m0032.CODES_NATURE
    assert m0032._AVANT == m0027.CODES_NATURE
    assert m0027.TYPES_CONTRAT == TYPES_CONTRAT
    # Chaque renommage va d'un code de `0032` à celui de la même nature dans le code.
    assert {nouveau for _, (nouveau, _) in m0033.RENOMMAGES} == set(m0033.CODES_NATURE) - set(
        m0032.CODES_NATURE
    )
    for _, (code, libelle) in m0033.RENOMMAGES:
        assert natures.NATURES[code].libelle == libelle
