"""Nommage des documents — décision §15.29 (2026-10-20).

Références imprimées (`<étude>/<document>/<modification>`), noms de fichier, codes affichés
(`core/references.py`), numéro d'intervenant (`services/nommage.py`) et sa reprise par la
migration `0034`.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.references import (
    Designation,
    bloc_nom,
    code_affiche,
    reference,
    reference_convention_cadre,
)
from app.services import nommage
from tests.aides import charger_module

VERSIONS = Path(__file__).resolve().parents[1] / "alembic" / "versions"

CE = Designation("CE", "CE")
CC = Designation("CC", "CC")
BC = Designation("BC", "BC")
RM2 = Designation("RM", "RM", numero_intervenant=2)
RM1 = Designation("RM", "RM", numero_intervenant=1)


def _modification(code: str, origine: Designation, rang: int | None = 1) -> Designation:
    return Designation(code, code, rang=rang, origine=origine)


#: (désignation, référence sous la CE 3732, sous le BC 39851, bloc du nom de fichier)
CAS: list[tuple[str, Designation, str, str]] = [
    ("PC", Designation("PC", "PC"), "3732/PC", "PC"),
    ("NDA", Designation("NDA", "NDA"), "3732/NDA", "NDA"),
    ("CE", CE, "3732/CE", "CE"),
    ("CE AV1", _modification("CEAV", CE), "3732/CE/AV1", "CE AV1"),
    ("CE AV2", _modification("CEAV", CE, 2), "3732/CE/AV2", "CE AV2"),
    ("CE RU", _modification("CERU", CE, 1), "3732/CE/RU", "CE RU"),
    ("RM2", RM2, "3732/RM2", "RM2"),
    ("RM2 AV1", _modification("RMAV", RM2), "3732/RM2/AV1", "RM2 AV1"),
    ("RM2 RU", _modification("RMRU", RM2), "3732/RM2/RU", "RM2 RU"),
    ("PVFR L2", Designation("PVFR", "PVFR", numero_livrable=2), "3732/PVFR2", "PVFR L2"),
    ("PVF", Designation("PVF", "PVF"), "3732/PVF", "PVF"),
    ("type libre", Designation("CR", None), "3732/CR", "CR"),
    ("avenant libre", Designation("XY", None, rang=1, origine=CE), "3732/CE/XY1", "XY1"),
]


@pytest.mark.parametrize(
    ("numero", "type_contrat", "attendue"),
    [("39851", "BC", "3985/CC"), ("393812", "BC", "3938/CC"), ("3985", "CC", "3985/CC")],
)
def test_la_reference_de_la_convention_cadre(numero: str, type_contrat: str, attendue: str):
    assert reference_convention_cadre(numero, type_contrat) == attendue


def test_une_ce_n_a_pas_de_convention_cadre():
    assert reference_convention_cadre("3732", "CE") is None


@pytest.mark.parametrize(("designation", "attendue", "bloc"), [c[1:] for c in CAS])
def test_sous_une_ce_la_reference_descend_de_l_etude(
    designation: Designation, attendue: str, bloc: str
) -> None:
    assert reference(designation, numero="3732", type_contrat="CE") == attendue
    assert bloc_nom(designation) == bloc


@pytest.mark.parametrize(
    ("designation", "attendue"),
    [
        (CC, "3985/CC"),
        (_modification("CCAV", CC), "3985/CC/AV1"),
    ],
)
def test_sous_une_cc(designation: Designation, attendue: str) -> None:
    assert reference(designation, numero="3985", type_contrat="CC") == attendue


@pytest.mark.parametrize(
    ("designation", "attendue"),
    [
        (BC, "3985/BC1"),
        (_modification("BCAV", BC), "3985/BC1/AV1"),
        (_modification("BCRE", BC), "3985/BC1/RE1"),
        (_modification("BCRU", BC), "3985/BC1/RU"),
        (RM1, "3985/BC1/RM1"),
        (_modification("RMAV", RM1), "3985/BC1/RM1/AV1"),
        (Designation("PVFR", "PVFR", numero_livrable=1), "3985/BC1/PVFR1"),
        (Designation("PVF", "PVF"), "3985/BC1/PVF"),
        (Designation("PC", "PC"), "3985/BC1/PC"),
        (Designation("NDA", "NDA"), "3985/BC1/NDA"),
    ],
)
def test_sous_un_bc_l_etude_est_le_bc(designation: Designation, attendue: str) -> None:
    """Le BC n° 1 de la CC 3985 (identifiant `39851`) est l'étude `3985/BC1`, et son document
    de contrat porte cette même référence."""
    assert reference(designation, numero="39851", type_contrat="BC") == attendue


def test_les_noms_de_fichier_du_bc() -> None:
    assert bloc_nom(_modification("BCRE", BC)) == "BC RE1"
    assert bloc_nom(_modification("BCRU", BC)) == "BC RU"
    assert bloc_nom(_modification("CCAV", CC)) == "CC AV1"


def test_le_code_affiche_separe_l_origine_et_la_sorte() -> None:
    assert [code_affiche(code, code) for code in ("CEAV", "BCRE", "RMRU", "CE", "PVFR")] == [
        "CE AV",
        "BC RE",
        "RM RU",
        "CE",
        "PVFR",
    ]
    # Un type libre, même lié comme avenant, s'affiche tel quel.
    assert code_affiche("XY", None) == "XY"


# --- Numéro d'intervenant ---------------------------------------------------------------


def test_le_numero_d_intervenant_est_le_rang_de_son_premier_rm_et_ne_bouge_plus(
    db: Session, make_etude, make_document, type_reference
) -> None:
    """Le premier intervenant qui reçoit un RM est le n° 1 ; un second RM de la même personne
    reprend son numéro ; un autre type intervenant n'en attribue pas ; un RM importé en reçoit
    un."""
    etude = make_etude(numero="3732")
    rm, rmav = type_reference("RM"), type_reference("RMAV")

    def nouveau_rm(contact: str):
        document = make_document(etude=etude, type_document=rm, hubspot_contact_id=contact)
        nommage.attribuer(db, document, rm)
        db.commit()
        return document

    premier = nouveau_rm("C-B")
    second = nouveau_rm("C-A")
    encore = nouveau_rm("C-B")

    assert (premier.numero_intervenant, second.numero_intervenant) == (1, 2)
    assert encore.numero_intervenant == 1
    assert (
        nommage.numero_intervenant(
            db, etude_id=etude.id, type_document=rmav, hubspot_contact_id="C-A"
        )
        == 2
    )
    assert (
        nommage.numero_intervenant(
            db, etude_id=etude.id, type_document=rmav, hubspot_contact_id="C-NOUVEAU"
        )
        is None
    )
    # Le numéro est figé sur les RM : supprimer le RM de C-B n'en change pas d'autre.
    db.delete(encore)
    db.commit()
    assert nommage.numero_existant(db, etude.id, "C-A") == 2
    assert (
        nommage.numero_intervenant(
            db, etude_id=etude.id, type_document=rm, hubspot_contact_id="C-C"
        )
        == 3
    )


def test_un_numero_pris_pendant_la_generation_est_refuse(
    db: Session, make_etude, make_document, type_reference
) -> None:
    etude = make_etude(numero="3732")
    rm = type_reference("RM")
    autre = make_document(etude=etude, type_document=rm, hubspot_contact_id="C-A")
    nommage.attribuer(db, autre, rm)
    document = make_document(etude=etude, type_document=rm, hubspot_contact_id="C-B")

    with pytest.raises(AppError) as refus:
        nommage.attribuer(db, document, rm, attendu=1)

    assert refus.value.http_status == 409
    assert refus.value.details["raison"] == nommage.RAISON_NUMERO_INTERVENANT_CONCURRENT


# --- Migration 0034 ---------------------------------------------------------------------


def _schema_0033(connexion: sa.Connection) -> None:
    connexion.exec_driver_sql("CREATE TABLE types_document (id INTEGER PRIMARY KEY, nature TEXT)")
    connexion.exec_driver_sql(
        "CREATE TABLE documents (id INTEGER PRIMARY KEY, etude_id INTEGER, "
        "type_document_id INTEGER, hubspot_contact_id TEXT, created_at TIMESTAMP)"
    )
    connexion.exec_driver_sql("INSERT INTO types_document VALUES (1, 'RM'), (2, 'RMAV')")
    lignes = [
        # (id, étude, type, contact, créé le)
        (1, 10, 1, "C-B", "2026-10-01"),
        (2, 10, 1, "C-A", "2026-10-02"),
        (3, 10, 1, "C-B", "2026-10-03"),
        (4, 10, 2, "C-A", "2026-10-04"),
        (5, 20, 1, "C-A", "2026-10-01"),
    ]
    for ligne in lignes:
        connexion.execute(
            sa.text("INSERT INTO documents VALUES (:i, :e, :t, :c, :d)"),
            dict(zip(("i", "e", "t", "c", "d"), ligne, strict=True)),
        )


def _migrer_0034(connexion: sa.Connection, sens: str) -> None:
    (chemin,) = VERSIONS.glob("0034_*.py")
    with Operations.context(MigrationContext.configure(connexion)):
        getattr(charger_module(chemin), sens)()


def test_0034_numerote_les_rm_existants_par_etude_et_y_revient() -> None:
    with sa.create_engine("sqlite://").begin() as connexion:
        _schema_0033(connexion)

        _migrer_0034(connexion, "upgrade")
        numeros = dict(
            connexion.execute(sa.text("SELECT id, numero_intervenant FROM documents")).all()
        )
        # C-B a reçu le premier RM de l'étude 10 ; le RMAV n'est pas numéroté ; l'étude 20
        # numérote à part.
        assert numeros == {1: 1, 2: 2, 3: 1, 4: None, 5: 1}

        _migrer_0034(connexion, "downgrade")
        colonnes = [ligne[1] for ligne in connexion.exec_driver_sql("PRAGMA table_info(documents)")]
        assert "numero_intervenant" not in colonnes
