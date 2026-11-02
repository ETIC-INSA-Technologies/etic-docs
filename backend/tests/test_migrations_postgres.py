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

from app.core.constants import (
    ETATS_ANALYSE,
    FAMILLES_DOCUMENT,
    FORMATS_BALISE,
    NATURES_INCOHERENCE,
    ORIGINES_DOCUMENT,
    STATUTS_DOCUMENT,
    TYPES_CONTRAT,
)
from app.core.natures import CODES_NATURE
from app.models import Base
from app.models.dossier_signature import STATUTS_DOSSIER_SIGNATURE
from app.schemas.etude_json import SCHEMA_VERSION_COURANTE, valider_payload
from tests.aides import charger_module

SCRIPT = Path(__file__).resolve().parents[2] / ".github" / "scripts" / "migrations_postgres.py"
#: Dernière migration de version du JSON d'étude.
MIGRATION_JSON = (
    Path(__file__).resolve().parents[1]
    / "alembic"
    / "versions"
    / "0043_montant_total_sans_frais.py"
)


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
    assert listes["ck_dossiers_signature_statut"] == set(STATUTS_DOSSIER_SIGNATURE)


def test_une_contrainte_composee_n_est_pas_une_liste(controles: ModuleType) -> None:
    """`ck_etudes_numero_format` contient un `IN`, mais combine plusieurs conditions."""
    listes = controles.listes_check_du_modele(Base.metadata)

    assert "ck_etudes_numero_format" not in listes
    assert "ck_balises_source" not in listes
    assert "ck_types_document_nature_code" not in listes


def test_le_predicat_de_l_index_partiel_est_compare(controles: ModuleType) -> None:
    predicats = controles.predicats_partiels_du_modele(Base.metadata)

    assert predicats["uq_incoherences_ouverte"] == frozenset()
    assert predicats["uq_dossiers_signature_ouvert"] == {"envoye"}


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


def test_chaque_cle_etrangere_des_modeles_dit_sa_suppression(controles: ModuleType) -> None:
    """Le `ON DELETE` des modèles est comparé au catalogue, `NO ACTION` par défaut."""
    contraintes = controles.contraintes_du_modele(Base.metadata)

    assert contraintes["fk_documents_type_document_id"] == ("f", "r")
    assert contraintes["fk_documents_document_parent_id"] == ("f", "a")
    assert contraintes["fk_types_document_balises_balise_id"] == ("f", "c")
    assert contraintes["fk_types_document_balises_type_document_id"] == ("f", "c")
    assert contraintes["fk_analyses_phasage_etude_id_etudes"] == ("f", "c")
    assert contraintes["fk_dossiers_signature_document_id"] == ("f", "c")
    assert contraintes["pk_etudes"] == ("p", None)
    assert contraintes["ck_etudes_convention_cadre"] == ("c", None)


def test_un_ecart_de_contrainte_est_signale(controles: ModuleType) -> None:
    """Absente, d'une autre sorte, d'une autre suppression, ou en trop ; ni les `NOT NULL` de
    PostgreSQL 18 (`contype = 'n'`) ni la clé d'`alembic_version` ne sont en trop."""
    attendues = {"fk_x": ("f", "r"), "uq_y": ("u", None), "ck_z": ("c", None)}
    en_base = {
        "fk_x": ("f", "c"),
        "uq_y": ("c", " "),
        "ck_orpheline": ("c", " "),
        "t_a_not_null": ("n", " "),
        "alembic_version_pkc": ("p", " "),
    }

    echecs = controles.comparer_contraintes(attendues, en_base)

    assert echecs == [
        "contrainte ck_z des modèles absente de la base",
        "clé fk_x : confdeltype='c' en base, 'r' dans les modèles",
        "contrainte uq_y : contype='c' en base, 'u' attendu",
        "contrainte ck_orpheline en base, absente des modèles",
    ]


def test_un_ecart_de_colonne_est_signale(controles: ModuleType) -> None:
    """Table en trop, colonne absente, en trop, ou de nullabilité différente ; `alembic_version`
    n'est pas comparée."""
    attendues = {("t", "a"): False, ("t", "b"): True, ("t", "c"): True}
    en_base = {
        ("t", "a"): True,
        ("t", "b"): True,
        ("t", "d"): True,
        ("orpheline", "x"): True,
        ("alembic_version", "v"): False,
    }

    assert controles.comparer_colonnes(attendues, en_base) == [
        "table orpheline en base, absente des modèles",
        "colonne t.c absente de la base",
        "colonne t.d en base, absente des modèles",
        "colonne t.a : attendue NOT NULL comme dans les modèles",
    ]


def test_la_nullabilite_vient_des_modeles(controles: ModuleType) -> None:
    colonnes = controles.colonnes_du_modele(Base.metadata)

    assert colonnes[("analyses_phasage", "drive_file_id")] is False
    assert colonnes[("documents", "document_parent_id")] is True
    assert colonnes[("etudes", "id")] is False


def test_un_ecart_d_index_est_signale(controles: ModuleType) -> None:
    """Index absent, d'une autre forme, ou en trop — sauf l'index d'une contrainte."""
    attendus = {
        "ix_t_a": (" ON public.t ", "a"),
        "uq_t_b": (" ON public.t ", "UNIQUE INDEX", "b"),
        "ix_t_c": (" ON public.t ", "c"),
    }
    en_base = {
        "ix_t_a": "CREATE INDEX ix_t_a ON public.t USING btree (a)",
        "uq_t_b": "CREATE INDEX uq_t_b ON public.t USING btree (b)",
        "ix_orphelin": "CREATE INDEX ix_orphelin ON public.t USING btree (d)",
        "pk_t": "CREATE UNIQUE INDEX pk_t ON public.t USING btree (id)",
    }

    assert controles.comparer_index(attendus, en_base, des_contraintes={"pk_t"}) == [
        "index ix_t_c absent de la base",
        "index uq_t_b : ['UNIQUE INDEX'] absents de « CREATE INDEX uq_t_b ON public.t USING "
        "btree (b) »",
        "index ix_orphelin en base, absent des modèles",
    ]


def test_les_index_viennent_des_modeles(controles: ModuleType) -> None:
    index = controles.index_du_modele(Base.metadata)

    assert index["ix_documents_etude_id"] == (" ON public.documents ", "etude_id")
    assert index["uq_dossiers_signature_ouvert"] == (
        " ON public.dossiers_signature ",
        "UNIQUE INDEX",
        "document_id",
    )
    assert not set(controles.INDEX_SQL_BRUT) & set(index)


def test_le_semis_du_job_5_suit_la_version_courante_du_json(controles: ModuleType) -> None:
    """`cycle-json` joue la dernière migration de version du JSON d'étude sur des données
    (`DATABASE.md` §8) : une nouvelle version reporte son semis, ou ce test le rappelle."""
    migration = charger_module(MIGRATION_JSON)

    assert controles.VERSION_JSON_PRECEDENTE + 1 == SCHEMA_VERSION_COURANTE
    assert migration.down_revision == controles.REVISION_AVANT_JSON


def test_la_conversion_v5_v6_ne_renomme_que_le_montant_total_sans_frais() -> None:
    """La conversion est pure, sa sortie se relit par le schéma courant, et l'aller-retour
    rend le payload d'origine."""
    migration = charger_module(MIGRATION_JSON)
    v5 = {
        "schema_version": 5,
        "etude": {"numero": "9001", "hubspot_deal_id": "D-1", "type_contrat": "CE", "titre": "X"},
        "transaction": {"total_signe_sans_frais": 800.0, "montant_frais_gestion": 180.0},
    }

    v6 = migration.convertir_v5_v6(v5)

    assert v6 == {
        "schema_version": 6,
        "etude": v5["etude"],
        "transaction": {"montant_total_sans_frais": 800.0, "montant_frais_gestion": 180.0},
    }
    assert valider_payload(v6).transaction.montant_total_sans_frais == 800.0
    assert migration.convertir_v6_v5(v6) == v5
    # Un JSON sans bloc `transaction` (convention cadre) ne change que de version.
    sans = {"schema_version": 5, "etude": v5["etude"]}
    assert migration.convertir_v5_v6(sans) == {**sans, "schema_version": 6}


def test_le_detail_consigne_d_une_incoherence_de_montant_est_renomme() -> None:
    """Les épisodes clos sont relus par la rédaction : leurs composantes suivent le nom."""
    migration = charger_module(MIGRATION_JSON)
    details = {
        "valeurs": {
            "montant_transaction": {
                "etic_docs": 1000.0,
                "hubspot": 1200.0,
                "composantes": {"total_signe_sans_frais": 800.0, "montant_frais_gestion": 200.0},
            }
        }
    }

    renommes = migration.renommer_cles(details, migration.ANCIEN, migration.NOUVEAU)

    composantes = renommes["valeurs"]["montant_transaction"]["composantes"]
    assert composantes == {"montant_total_sans_frais": 800.0, "montant_frais_gestion": 200.0}
    assert migration.renommer_cles(None, migration.ANCIEN, migration.NOUVEAU) is None


def test_le_chemin_consigne_par_json_divergent_est_renomme() -> None:
    """`json_divergent` consigne le chemin, en clé et dans `champs` ; un nom qui ne fait que
    le contenir ne change pas."""
    migration = charger_module(MIGRATION_JSON)
    chemin = "transaction.total_signe_sans_frais"
    details = {
        "numero": "9001",
        "champs": [chemin, "transaction.montant"],
        "valeurs": {chemin: {"etic_docs": 800.0, "hubspot": 900.0}},
        "autre": "total_signe_sans_frais_bis",
    }

    renommes = migration.renommer_cles(details, migration.ANCIEN, migration.NOUVEAU)

    assert renommes == {
        "numero": "9001",
        "champs": ["transaction.montant_total_sans_frais", "transaction.montant"],
        "valeurs": {"transaction.montant_total_sans_frais": {"etic_docs": 800.0, "hubspot": 900.0}},
        "autre": "total_signe_sans_frais_bis",
    }
