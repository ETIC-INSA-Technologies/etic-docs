"""Types de contrat (CE, CC, BC) et incohérences étude ↔ transaction — cahier §5.1.1.

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-13

Trois changements, tous issus de la décision §15.6 :

1. `etudes.type_contrat` (`CE` | `CC` | `BC`), lu dans la propriété HubSpot `type_de_contrat`.
   Les lignes existantes reçoivent `CE` : avant cette révision, **aucun chemin applicatif ne
   créait d'étude** (la création était un stub) et le seul format admis était 4 chiffres. Une
   ligne posée à la main hors application est à vérifier : si elle désigne une convention
   cadre, corriger son type par SQL avant la mise en service.
2. `etudes.convention_cadre_id` — un BC référence l'étude de sa CC — et le `CHECK` de forme de
   l'identifiant, élargi aux BC (`39382`, `393812`).
3. Table `incoherences` et son index unique **partiel** : au plus un épisode ouvert par nature
   et par transaction.

Listes de valeurs écrites en dur, comme dans `0001` : une migration est un instantané figé.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ------------------------------------------------------------------ etudes
    op.add_column(
        "etudes",
        # `server_default` le temps de renseigner les lignes existantes, puis retiré : le type
        # est toujours fourni par l'application, jamais deviné par la base.
        sa.Column("type_contrat", sa.Text(), nullable=False, server_default="CE"),
    )
    op.alter_column("etudes", "type_contrat", server_default=None)
    op.add_column("etudes", sa.Column("convention_cadre_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f("fk_etudes_convention_cadre_id"),
        "etudes",
        "etudes",
        ["convention_cadre_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(op.f("ix_etudes_type_contrat"), "etudes", ["type_contrat"])
    op.create_index(op.f("ix_etudes_convention_cadre_id"), "etudes", ["convention_cadre_id"])

    op.drop_constraint(op.f("ck_etudes_numero_format"), "etudes", type_="check")
    op.create_check_constraint(
        op.f("ck_etudes_numero_format"),
        "etudes",
        "(type_contrat IN ('CE', 'CC') AND numero ~ '^[0-9]{4}$') "
        "OR (type_contrat = 'BC' AND numero ~ '^[0-9]{4}[1-9][0-9]*$')",
    )
    op.create_check_constraint(
        op.f("ck_etudes_type_contrat"), "etudes", "type_contrat IN ('CE', 'CC', 'BC')"
    )
    op.create_check_constraint(
        op.f("ck_etudes_convention_cadre"),
        "etudes",
        "(type_contrat = 'BC') = (convention_cadre_id IS NOT NULL)",
    )

    # ------------------------------------------------------------ incoherences
    op.create_table(
        "incoherences",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("nature", sa.Text(), nullable=False),
        sa.Column("hubspot_deal_id", sa.Text(), nullable=False),
        sa.Column("etude_id", sa.BigInteger(), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "detectee_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "verifiee_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("levee_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incoherences")),
        sa.ForeignKeyConstraint(
            ["etude_id"],
            ["etudes.id"],
            name=op.f("fk_incoherences_etude_id"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "nature IN ('identifiant_en_double', 'numero_divergent', 'type_contradictoire')",
            name=op.f("ck_incoherences_nature"),
        ),
    )
    op.create_index(
        "uq_incoherences_ouverte",
        "incoherences",
        ["nature", "hubspot_deal_id"],
        unique=True,
        postgresql_where=sa.text("levee_at IS NULL"),
    )
    op.create_index(op.f("ix_incoherences_levee_at"), "incoherences", ["levee_at"])
    op.create_index(op.f("ix_incoherences_hubspot_deal_id"), "incoherences", ["hubspot_deal_id"])
    op.create_index(op.f("ix_incoherences_etude_id"), "incoherences", ["etude_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_incoherences_etude_id"), table_name="incoherences")
    op.drop_index(op.f("ix_incoherences_hubspot_deal_id"), table_name="incoherences")
    op.drop_index(op.f("ix_incoherences_levee_at"), table_name="incoherences")
    op.drop_index("uq_incoherences_ouverte", table_name="incoherences")
    op.drop_table("incoherences")

    op.drop_constraint(op.f("ck_etudes_convention_cadre"), "etudes", type_="check")
    op.drop_constraint(op.f("ck_etudes_type_contrat"), "etudes", type_="check")
    op.drop_constraint(op.f("ck_etudes_numero_format"), "etudes", type_="check")
    # Le retour au format « 4 chiffres » échoue s'il existe des BC : c'est voulu, une
    # rétrogradation ne détruit pas silencieusement des études.
    op.create_check_constraint(op.f("ck_etudes_numero_format"), "etudes", "numero ~ '^[0-9]{4}$'")
    op.drop_index(op.f("ix_etudes_convention_cadre_id"), table_name="etudes")
    op.drop_index(op.f("ix_etudes_type_contrat"), table_name="etudes")
    op.drop_constraint(op.f("fk_etudes_convention_cadre_id"), "etudes", type_="foreignkey")
    op.drop_column("etudes", "convention_cadre_id")
    op.drop_column("etudes", "type_contrat")
