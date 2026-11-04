"""`erreurs` : journal des erreurs, consultable dans l'admin (cahier ADM-07).

Revision ID: 0048
Revises: 0047
Create Date: 2026-11-04

Une ligne par erreur ouverte (`DATABASE.md` §4.21) : tout log du backend de niveau `WARNING` ou
plus, classé par domaine et service, ses occurrences regroupées tant qu'elle n'est pas traitée.

- `uq_erreurs_ouverte` : index unique **partiel** sur `empreinte`, restreint à
  `traitee_le IS NULL` — une seule ligne ouverte par erreur ; les lignes traitées s'accumulent
  jusqu'à leur purge.
- `ix_erreurs_derniere_occurrence` : la purge et le tri par défaut de la liste.

Pas de restriction de droits comme sur `evenements_audit` : le rôle applicatif marque les
erreurs traitées (`UPDATE`) et purge les anciennes (`DELETE`).

Table neuve : aucune donnée à reprendre. `downgrade` : la table part avec son contenu.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0048"
down_revision: str | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "erreurs"
_INDEX_OUVERTE = "uq_erreurs_ouverte"
#: Recopiés (`DATABASE.md` §8) : une migration ne lit jamais `app.*`.
_PREDICAT_OUVERTE = "traitee_le IS NULL"
_NIVEAUX = "'warning', 'error', 'critical'"
_DOMAINES = (
    "'signature', 'slack', 'phasage', 'generation', 'synchronisation', 'authentification', "
    "'api', 'systeme'"
)
_SERVICES = "'hubspot', 'google', 'slack', 'signature', 'ia', 'etic_members'"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("empreinte", sa.Text(), nullable=False),
        sa.Column("niveau", sa.Text(), nullable=False),
        sa.Column("domaine", sa.Text(), nullable=False),
        sa.Column("service", sa.Text(), nullable=True),
        sa.Column("code", sa.Text(), nullable=True),
        sa.Column("logger", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("trace", sa.Text(), nullable=True),
        sa.Column("correlation_id", sa.Text(), nullable=True),
        sa.Column("occurrences", sa.Integer(), server_default="1", nullable=False),
        sa.Column("premiere_occurrence", sa.DateTime(timezone=True), nullable=False),
        sa.Column("derniere_occurrence", sa.DateTime(timezone=True), nullable=False),
        sa.Column("traitee_le", sa.DateTime(timezone=True), nullable=True),
        sa.Column("traitee_par", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_erreurs")),
        sa.CheckConstraint(f"niveau IN ({_NIVEAUX})", name=op.f("ck_erreurs_niveau")),
        sa.CheckConstraint(f"domaine IN ({_DOMAINES})", name=op.f("ck_erreurs_domaine")),
        sa.CheckConstraint(
            f"service IS NULL OR service IN ({_SERVICES})", name=op.f("ck_erreurs_service")
        ),
    )
    op.create_index(
        _INDEX_OUVERTE,
        _TABLE,
        ["empreinte"],
        unique=True,
        postgresql_where=sa.text(_PREDICAT_OUVERTE),
        sqlite_where=sa.text(_PREDICAT_OUVERTE),
    )
    op.create_index(
        op.f("ix_erreurs_derniere_occurrence"), _TABLE, ["derniere_occurrence"], unique=False
    )


def downgrade() -> None:
    op.drop_table(_TABLE)
