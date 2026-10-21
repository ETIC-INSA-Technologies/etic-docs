"""Registre des natures et cible des types — MET-04 amendée, MET-16, décision §15.19.

Le registre (`core/natures.py`) est le seul endroit du code qui connaît une nature ; les
migrations en recopient la liste (un `CHECK` est un instantané, `DATABASE.md` §8). Ces tests
figent le tableau de MET-04, la règle de la cible, et vérifient que les copies des migrations
`0026` (tables remises à zéro) et `0027` (natures, types de contrat) suivent le code.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from app.core import natures, references
from app.core.constants import FAMILLES_DOCUMENT, TYPES_CONTRAT
from app.models import Base
from tests.aides import charger_module

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"


def test_met04_les_seize_natures_du_cahier() -> None:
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
    )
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


def test_0027_recopie_les_types_de_contrat_et_0033_les_natures() -> None:
    """Le dernier instantané de la liste des natures (`0033`) suit le code ; ceux qu'il
    remplace sont ceux de `0032` puis de `0027`."""
    (chemin_0027,) = VERSIONS.glob("0027_*.py")
    (chemin_0032,) = VERSIONS.glob("0032_*.py")
    (chemin_0033,) = VERSIONS.glob("0033_*.py")
    m0027, m0032 = charger_module(chemin_0027), charger_module(chemin_0032)
    m0033 = charger_module(chemin_0033)

    assert m0033.CODES_NATURE == natures.CODES_NATURE
    assert m0033._AVANT == m0032.CODES_NATURE
    assert m0032._AVANT == m0027.CODES_NATURE
    assert m0027.TYPES_CONTRAT == TYPES_CONTRAT
    # Chaque renommage va d'un code de `0032` à celui de la même nature dans le code.
    assert {nouveau for _, (nouveau, _) in m0033.RENOMMAGES} == set(natures.CODES_NATURE) - set(
        m0032.CODES_NATURE
    )
    for _, (code, libelle) in m0033.RENOMMAGES:
        assert natures.NATURES[code].libelle == libelle


def _types_0027(connexion: sa.Connection, *lignes: tuple[str, str, str | None]) -> None:
    """La table `types_document` réduite à ce que `0032` touche, avec les contraintes de
    `0027`, garnie de (code, libellé, nature)."""
    (chemin,) = VERSIONS.glob("0027_*.py")
    codes = ", ".join(f"'{code}'" for code in charger_module(chemin).CODES_NATURE)
    connexion.exec_driver_sql(
        "CREATE TABLE types_document (id INTEGER PRIMARY KEY, code TEXT NOT NULL UNIQUE, "
        "libelle TEXT NOT NULL, nature TEXT, "
        f"CONSTRAINT ck_types_document_nature CHECK (nature IN ({codes})), "
        "CONSTRAINT ck_types_document_nature_code CHECK (nature IS NULL OR nature = code))"
    )
    for code, libelle, nature in lignes:
        connexion.execute(
            sa.text("INSERT INTO types_document (code, libelle, nature) VALUES (:c, :l, :n)"),
            {"c": code, "l": libelle, "n": nature},
        )


def _migrer_0032(connexion: sa.Connection, sens: str) -> dict[str, tuple[str, str | None]]:
    (chemin,) = VERSIONS.glob("0032_*.py")
    with Operations.context(MigrationContext.configure(connexion)):
        getattr(charger_module(chemin), sens)()
    return {
        code: (libelle, nature)
        for code, libelle, nature in connexion.execute(
            sa.text("SELECT code, libelle, nature FROM types_document")
        )
    }


def test_0032_renomme_la_rupture_du_bc_et_y_revient() -> None:
    """`BCR` devient `BC-RUPT`, libellé de départ compris ; rejouée, la migration ne change
    rien ; le retour arrière rend `BCR` et laisse `BC-RECT`, que le seed a créé, en type libre."""
    with sa.create_engine("sqlite://").begin() as connexion:
        _types_0027(connexion, ("BCR", "Bon de commande de rupture", "BCR"), ("BC", "BC", "BC"))

        apres = _migrer_0032(connexion, "upgrade")
        assert apres == {"BC-RUPT": ("BC Rupture", "BC-RUPT"), "BC": ("BC", "BC")}
        assert _migrer_0032(connexion, "upgrade") == apres

        connexion.execute(
            sa.text("INSERT INTO types_document (code, libelle, nature) VALUES (:c, :l, :c)"),
            {"c": "BC-RECT", "l": "BC Rectificatif"},
        )
        avant = _migrer_0032(connexion, "downgrade")
        assert avant == {
            "BCR": ("Bon de commande de rupture", "BCR"),
            "BC": ("BC", "BC"),
            "BC-RECT": ("BC Rectificatif", None),
        }


def test_0032_garde_un_libelle_regle_par_l_admin() -> None:
    with sa.create_engine("sqlite://").begin() as connexion:
        _types_0027(connexion, ("BCR", "Rupture du BC", "BCR"))

        assert _migrer_0032(connexion, "upgrade") == {"BC-RUPT": ("Rupture du BC", "BC-RUPT")}


def _migrer(numero: str, connexion: sa.Connection, sens: str) -> dict[str, tuple[str, str | None]]:
    (chemin,) = VERSIONS.glob(f"{numero}_*.py")
    with Operations.context(MigrationContext.configure(connexion)):
        getattr(charger_module(chemin), sens)()
    return {
        code: (libelle, nature)
        for code, libelle, nature in connexion.execute(
            sa.text("SELECT code, libelle, nature FROM types_document")
        )
    }


def test_0033_renomme_les_codes_et_y_revient() -> None:
    """§15.29 : les huit codes d'avenant prennent la forme `<origine><sorte>`, libellé de départ
    compris ; un libellé réglé par l'admin est gardé ; rejouée, la migration ne change rien ; le
    retour arrière rend les anciens codes et les anciens libellés de départ."""
    (chemin_0032,) = VERSIONS.glob("0032_*.py")
    m0032 = charger_module(chemin_0032)
    (chemin_0033,) = VERSIONS.glob("0033_*.py")
    renommages = charger_module(chemin_0033).RENOMMAGES
    with sa.create_engine("sqlite://").begin() as connexion:
        _types_0027(connexion)
        _migrer_0032(connexion, "upgrade")
        anciens = [ancien for ancien, _ in renommages]
        for code, libelle in anciens:
            libelle_seme = "Rupture maison" if code == "BC-RUPT" else libelle
            connexion.execute(
                sa.text("INSERT INTO types_document (code, libelle, nature) VALUES (:c, :l, :c)"),
                {"c": code, "l": libelle_seme},
            )
        assert set(m0032.CODES_NATURE) >= {code for code, _ in anciens}

        apres = _migrer("0033", connexion, "upgrade")
        assert apres == {
            "CEAV": ("Avenant à la convention d'étude", "CEAV"),
            "CCAV": ("Avenant à la convention-cadre", "CCAV"),
            "BCAV": ("Avenant au bon de commande", "BCAV"),
            "CERU": ("Avenant de rupture de la convention d'étude", "CERU"),
            "BCRE": ("Bon de commande rectificatif", "BCRE"),
            "BCRU": ("Rupture maison", "BCRU"),
            "RMAV": ("Avenant au récapitulatif de mission", "RMAV"),
            "RMRU": ("Avenant de rupture du récapitulatif de mission", "RMRU"),
        }
        assert _migrer("0033", connexion, "upgrade") == apres

        avant = _migrer("0033", connexion, "downgrade")
        assert avant == {
            code: ("Rupture maison" if code == "BC-RUPT" else libelle, code)
            for code, libelle in anciens
        }


def test_0033_un_code_deja_pris_laisse_l_ancien_type_sans_nature() -> None:
    with sa.create_engine("sqlite://").begin() as connexion:
        _types_0027(connexion, ("ARM", "Avenant au récapitulatif de mission", "ARM"))
        _migrer_0032(connexion, "upgrade")
        connexion.execute(
            sa.text("INSERT INTO types_document (code, libelle, nature) VALUES ('RMAV', 'X', NULL)")
        )

        assert _migrer("0033", connexion, "upgrade") == {
            "ARM": ("Avenant au récapitulatif de mission", None),
            "RMAV": ("X", None),
        }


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
