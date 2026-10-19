"""Contrôle des listes fermées à la tête des migrations — `.github/scripts/migrations_postgres.py`.

Le job « 5 · Migrations PostgreSQL » compare chaque `CHECK … IN (…)` et chaque prédicat d'index
partiel des modèles à leur définition dans le catalogue. Ce contrôle ne tourne qu'avec Docker ;
ces tests vérifient sans base qu'il **voit** bien les listes qu'il doit garder — un motif qui
cesserait de reconnaître `check_in` rendrait le contrôle vacant, et vert.
"""

from __future__ import annotations

from pathlib import Path
from types import ModuleType

import pytest
import sqlalchemy as sa

from app.core.constants import (
    ETATS_ANALYSE,
    ETATS_ANALYSE_OUVERTS,
    FAMILLES_DOCUMENT,
    FORMATS_BALISE,
    NATURES_INCOHERENCE,
    ORIGINES_DOCUMENT,
    STATUTS_DOCUMENT,
    TYPES_CONTRAT,
)
from app.core.natures import CODES_NATURE
from app.models import Base
from app.schemas.etude_json import SCHEMA_VERSION_COURANTE
from tests.aides import charger_module

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "migrations_postgres.py"


@pytest.fixture(scope="module")
def controles() -> ModuleType:
    return charger_module(SCRIPT)


def test_chaque_liste_fermee_des_modeles_est_reconnue(controles: ModuleType) -> None:
    """Les listes du Lot 2, et celles d'avant, sont toutes comparées à la base."""
    listes = controles.listes_check_du_modele(Base.metadata)

    assert listes["ck_incoherences_nature"] == set(NATURES_INCOHERENCE)
    assert listes["ck_types_document_famille"] == set(FAMILLES_DOCUMENT)
    assert listes["ck_analyses_phasage_etat"] == set(ETATS_ANALYSE)
    assert listes["ck_balises_format"] == set(FORMATS_BALISE)
    assert listes["ck_documents_origine"] == set(ORIGINES_DOCUMENT)
    assert listes["ck_documents_statut"] == set(STATUTS_DOCUMENT)
    assert listes["ck_types_document_nature"] == set(CODES_NATURE)
    assert listes["ck_types_document_templates_type_contrat"] == set(TYPES_CONTRAT)


def test_une_contrainte_composee_n_est_pas_une_liste(controles: ModuleType) -> None:
    """`ck_etudes_numero_format` contient un `IN`, mais combine plusieurs conditions."""
    listes = controles.listes_check_du_modele(Base.metadata)

    assert "ck_etudes_numero_format" not in listes
    assert "ck_balises_source" not in listes
    assert "ck_types_document_nature_code" not in listes


def test_les_contraintes_du_referentiel_des_balises_sont_controlees(controles: ModuleType) -> None:
    """`0024` recrée `balises` et crée `types_document_balises` : chaque clé primaire, unique et
    étrangère que les modèles leur donnent est cherchée à la tête, et l'ancienne unicité par type
    (`uq_balises_type_cle`) ne doit pas revenir."""
    noms = {
        str(contrainte.name)
        for table in ("balises", "types_document_balises")
        for contrainte in Base.metadata.tables[table].constraints
        if not isinstance(contrainte, sa.CheckConstraint)
    }
    attendues = {**controles.CONTRAINTES_0001, **controles.CONTRAINTES_0024}

    assert noms <= set(attendues)
    assert "uq_balises_type_cle" in controles.CONTRAINTES_SUPPRIMEES
    assert "uq_balises_type_cle" not in attendues
    fk = {nom for nom in noms if nom.startswith("fk_")}
    assert {controles.SUPPRESSIONS_LOT2[nom] for nom in fk} == {"c"}


def test_le_predicat_de_l_index_partiel_est_compare(controles: ModuleType) -> None:
    predicats = controles.predicats_partiels_du_modele(Base.metadata)

    assert predicats["uq_analyses_phasage_ouverte"] == set(ETATS_ANALYSE_OUVERTS)
    assert predicats["uq_incoherences_ouverte"] == frozenset()


def test_une_valeur_sans_migration_est_signalee(controles: ModuleType) -> None:
    """Forme réelle de `pg_get_constraintdef` : littéraux typés, dans un `ANY (ARRAY[…])`."""
    en_base = {"ck_x": "CHECK ((format = ANY (ARRAY['texte'::text, 'date'::text])))"}

    assert not controles.comparer_listes(
        {"ck_x": frozenset({"texte", "date"})}, en_base, objet="CHECK"
    )
    (echec,) = controles.comparer_listes(
        {"ck_x": frozenset({"texte", "date", "liste"})}, en_base, objet="CHECK"
    )
    assert "['liste']" in echec
    (absent,) = controles.comparer_listes({"ck_y": frozenset({"a"})}, en_base, objet="CHECK")
    assert "absent" in absent


def test_un_litteral_a_apostrophe_est_relu_entier(controles: ModuleType) -> None:
    assert controles.valeurs_litterales("x IN ('l''étude', 'b')") == {"l'étude", "b"}


def test_le_semis_du_json_suit_la_derniere_version(controles: ModuleType) -> None:
    """Une nouvelle version du JSON d'étude doit reporter le semis du job 5 : révision de semis,
    version semée et payloads. Ce test le rappelle avant que le job ne sème une version que plus
    aucune migration ne convertit."""
    assert controles.VERSION_JSON_PRECEDENTE == SCHEMA_VERSION_COURANTE - 1
    migrations = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    (suivante,) = [
        chemin
        for chemin in migrations.glob("*.py")
        if f'down_revision: str | None = "{controles.REVISION_AVANT_JSON}"' in chemin.read_text()
    ]
    assert "convertir_v" in suivante.read_text(), suivante.name
