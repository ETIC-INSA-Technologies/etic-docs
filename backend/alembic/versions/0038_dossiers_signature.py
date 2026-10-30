"""`dossiers_signature` : envoi d'un document en signature électronique (Lot 3).

Revision ID: 0038
Revises: 0037
Create Date: 2026-10-29

Une ligne par demande de signature d'un document (`DATABASE.md` §4.20) : le fournisseur et
l'identifiant qu'il donne, le statut (ceux de `integrations/signature/base.StatutSignature`,
recopiés : une migration est un instantané), le suivi par signataire sans donnée de contact
(MET-18), l'empreinte du jeton de rappel, l'auteur et les dates de l'envoi et de la fin, les
fichiers signés déposés sur le Drive.

- `document_id` : `ON DELETE CASCADE` — le dossier part avec son document, donc avec son étude
  (`services/suppression_etude.py` supprime les documents par un seul `DELETE`).
- `uq_dossiers_signature_ouvert` : index unique **partiel** sur `document_id`, restreint à
  `statut = 'envoye'` — un seul dossier ouvert par document ; les dossiers clos s'accumulent.
- `ck_dossiers_signature_termine_le` : un dossier clos (`signe`, `refuse`, `expire`, `annule`) a
  une date de fin, et lui seul.

Table neuve : aucune donnée à reprendre. `downgrade` : la table part, et l'historique des envois
avec elle ; les documents gardent leur statut.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0038"
down_revision: str | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "dossiers_signature"
_INDEX_OUVERT = "uq_dossiers_signature_ouvert"
#: Recopiés (`DATABASE.md` §8) : une migration ne lit jamais `app.*`.
_PREDICAT_OUVERT = "statut = 'envoye'"
_STATUTS = "'brouillon', 'envoye', 'signe', 'refuse', 'expire', 'annule'"
_TERMINES = "'signe', 'refuse', 'expire', 'annule'"


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=False),
        sa.Column("fournisseur", sa.Text(), nullable=False),
        sa.Column("dossier_externe_id", sa.Text(), nullable=True),
        sa.Column("statut", sa.Text(), nullable=False),
        sa.Column("suivi", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("jeton_retour_empreinte", sa.Text(), nullable=False),
        sa.Column("envoye_par", sa.Text(), nullable=False),
        sa.Column("envoye_le", sa.DateTime(timezone=True), nullable=False),
        sa.Column("termine_le", sa.DateTime(timezone=True), nullable=True),
        sa.Column("motif_fin", sa.Text(), nullable=True),
        sa.Column("pdf_signe_drive_file_id", sa.Text(), nullable=True),
        sa.Column("certificat_drive_file_id", sa.Text(), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_dossiers_signature")),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_dossiers_signature_document_id"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(f"statut IN ({_STATUTS})", name=op.f("ck_dossiers_signature_statut")),
        sa.CheckConstraint(
            f"(statut IN ({_TERMINES})) = (termine_le IS NOT NULL)",
            name=op.f("ck_dossiers_signature_termine_le"),
        ),
        sa.CheckConstraint(
            "dossier_externe_id IS NULL OR dossier_externe_id <> ''",
            name=op.f("ck_dossiers_signature_dossier_externe_id"),
        ),
        sa.UniqueConstraint(
            "fournisseur",
            "dossier_externe_id",
            name=op.f("uq_dossiers_signature_fournisseur_dossier_externe_id"),
        ),
        sa.UniqueConstraint(
            "jeton_retour_empreinte", name=op.f("uq_dossiers_signature_jeton_retour_empreinte")
        ),
    )
    op.create_index(op.f("ix_dossiers_signature_document_id"), _TABLE, ["document_id"])
    op.create_index(
        _INDEX_OUVERT,
        _TABLE,
        ["document_id"],
        unique=True,
        postgresql_where=sa.text(_PREDICAT_OUVERT),
        sqlite_where=sa.text(_PREDICAT_OUVERT),
    )


def downgrade() -> None:
    op.drop_table(_TABLE)
