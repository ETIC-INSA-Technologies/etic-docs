"""Session serveur de l'admin web — `sessions_admin` (DATABASE.md §4.10, AUTH-01).

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-14

Jusqu'ici, le jeton ETIC Members vivait dans le cookie `eticdocs_session` lui-même : le
`SessionMiddleware` de Starlette **signe** son contenu mais ne le chiffre pas, et un simple
décodage base64 du cookie rendait le jeton. Le contrat ETIC Members 1.2 ajoute un jeton de
rafraîchissement valable 30 jours, « côté serveur uniquement » (`AUTHENTICATION.md` §6) : les
jetons passent donc en base, le cookie ne garde qu'une clé opaque.

Aucune donnée à migrer : les sessions existantes, portées par l'ancien cookie, ne sont plus
reconnues — chaque utilisateur repasse une fois par `/authorize` (silencieux si sa session ETIC
Members est ouverte).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sessions_admin",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("cle_hash", sa.Text(), nullable=False),
        sa.Column("membre_id", sa.Text(), nullable=False),
        sa.Column("jeton_acces_chiffre", sa.Text(), nullable=False),
        sa.Column("jeton_rafraichissement_chiffre", sa.Text(), nullable=True),
        sa.Column("acces_expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions_admin")),
        sa.UniqueConstraint("cle_hash", name=op.f("uq_sessions_admin_cle_hash")),
    )
    op.create_index(op.f("ix_sessions_admin_expire_at"), "sessions_admin", ["expire_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_sessions_admin_expire_at"), table_name="sessions_admin")
    op.drop_table("sessions_admin")
