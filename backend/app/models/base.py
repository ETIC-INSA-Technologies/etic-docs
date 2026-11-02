"""Socle de persistance : base déclarative, convention de nommage, types portables.

Ce module est la pièce qui rend le schéma **portable** : la base de production est
PostgreSQL (`DATABASE.md` §1), mais toute la suite de tests tourne sur **SQLite en
mémoire**, sans conteneur (`ARCHITECTURE.md` §11). Les types propres à PostgreSQL sont
donc systématiquement déclarés en `with_variant`, jamais en dur — sans quoi
`Base.metadata.create_all()` casse sur SQLite.

`models/*` ne porte **aucune logique métier** (`ARCHITECTURE.md` §2.1) : uniquement la
persistance, les contraintes d'intégrité et les relations.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

__all__ = [
    "NAMING_CONVENTION",
    "Base",
    "CreatedAtMixin",
    "JSONBType",
    "TimestampMixin",
    "bigint_pk",
    "check_in",
]


# --------------------------------------------------------------------------------------
# Convention de nommage des contraintes et index (DATABASE.md §2)
# --------------------------------------------------------------------------------------
# Déclarée dans les métadonnées et appliquée par Alembic : les noms sont stables et
# prévisibles, donc modifiables par migration sans surprise. `%(column_0_N_name)s`
# concatène toutes les colonnes de la contrainte, ce qui donne `uq_etudes_numero` pour une
# colonne unique. Là où le nom attendu par `DATABASE.md` §5 ne s'en déduit pas
# (`ix_evenements_audit_cible`), ou là où la base porte un nom antérieur à la convention
# (`fk_analyses_phasage_etude_id_etudes`, `fk_jetons_depot_etude_id_etudes`), la contrainte est
# nommée explicitement dans le modèle concerné.
#
# `ck` s'appuie sur `%(constraint_name)s` : toute `CheckConstraint` doit donc porter un nom
# court (`name="statut"`), que la convention préfixe (`ck_documents_statut`).
NAMING_CONVENTION: dict[str, str] = {
    "pk": "pk_%(table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
}


class Base(DeclarativeBase):
    """Base déclarative unique — porte les métadonnées de tout le schéma ETIC Docs.

    `eager_defaults` : les valeurs que la base calcule elle-même (`created_at`, `updated_at`,
    identifiants) sont relues **dans** l'`INSERT` ou l'`UPDATE`, par `RETURNING` (PostgreSQL,
    SQLite ≥ 3.35). Sans lui, un `updated_at` rafraîchi par `onupdate` restait expiré après le
    `flush`, et le premier accès coûtait un `SELECT` de plus — à chaque écriture sérialisée.
    """

    metadata = sa.MetaData(naming_convention=NAMING_CONVENTION)
    __mapper_args__ = {"eager_defaults": True}


# --------------------------------------------------------------------------------------
# Types portables PostgreSQL / SQLite
# --------------------------------------------------------------------------------------

#: JSON d'étude, détails d'audit, valeurs de paramètres. `jsonb` en production (indexable
#: en GIN, DATA-01/DATA-02), `JSON` générique sur SQLite pour les tests.
JSONBType = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def bigint_pk() -> Mapped[int]:
    """Clé primaire technique `bigint` (DATABASE.md §2).

    `sa.Identity()` n'est **pas** déclaré ici : SQLAlchemy émet alors une DDL invalide sur
    SQLite. Le `GENERATED ALWAYS AS IDENTITY` exigé par `DATABASE.md` §2 est déclaré
    explicitement dans la migration (`alembic/versions/0026_schema_de_depart.py`) ; côté SQLite, la
    variante `Integer` fait de la clé l'alias du `rowid`, qui **réattribue** le plus grand
    identifiant après sa suppression. Une table dont une tâche de fond peut viser une ligne
    supprimée puis remplacée déclare `sqlite_autoincrement` (`analyse_phasage.py`).
    """
    return mapped_column(
        sa.BigInteger().with_variant(sa.Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )


def check_in(colonne: str, valeurs: Sequence[str]) -> str:
    """Rend l'expression SQL `colonne IN ('a','b')` d'une liste contrôlée.

    Les listes de valeurs viennent de `app.core.constants` (`ARCHITECTURE.md` §3.6) : elles
    ne sont jamais redéclarées dans les modèles, sous peine de divergence entre le `CHECK`
    de la base et la validation Pydantic.
    """
    liste = ", ".join(f"'{valeur}'" for valeur in valeurs)
    return f"{colonne} IN ({liste})"


# --------------------------------------------------------------------------------------
# Mixins d'horodatage (DATABASE.md §2)
# --------------------------------------------------------------------------------------


class CreatedAtMixin:
    """`created_at` seul — tables en écriture unique (`liaisons_compte`)."""

    #: `sort_order` place les colonnes d'horodatage **après** celles du modèle, dans
    #: l'ordre de `DATABASE.md` §4 (les colonnes de mixin passeraient en tête sinon).
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        sort_order=100,
    )


class TimestampMixin(CreatedAtMixin):
    """`created_at` + `updated_at` en `timestamptz NOT NULL DEFAULT now()`.

    `updated_at` est maintenu par la **couche applicative** (DATABASE.md §2) : aucun
    déclencheur en base. `onupdate` place ce rafraîchissement au niveau de l'ORM, seul
    point de passage des écritures (l'API interdit l'écriture directe, DATA-01) ; aucun service
    ne l'affecte lui-même. `now()` plutôt qu'une heure Python : une seule horloge, celle de la
    base, date `created_at` et `updated_at`, et la valeur revient par `RETURNING`
    (`eager_defaults` de `Base`). Une écriture qui ne change rien n'émet pas d'`UPDATE` et ne fait
    donc pas avancer `updated_at`.
    """

    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
        sort_order=101,
    )
