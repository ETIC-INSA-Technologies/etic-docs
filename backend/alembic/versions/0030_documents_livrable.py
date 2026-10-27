"""`documents.livrable_id` : le livrable que désigne un document de livrable (MET-20).

Revision ID: 0030
Revises: 0029
Create Date: 2026-10-19

Un **document de livrable** — aujourd'hui le seul PVFR — désigne un livrable de son étude par
l'**identifiant** que porte chaque livrable du JSON d'étude (`livrables[].id`, attribué par ETIC
Docs). Colonne nullable, indexée pour ranger les documents sous leur livrable et vérifier qu'un
livrable désigné existe encore ; un `CHECK` n'admet qu'une forme de « pas de livrable », `NULL`,
comme pour `hubspot_contact_id` (`0011`).

L'invariant « renseigné si et seulement si le type a le livrable pour cible » est **applicatif**
(`services/documents.py::verifier_livrable`) : la cible se lit sur le type, et un `CHECK` ne
franchit pas la table. Aucune ligne n'est touchée : la remise à zéro du 2026-10-19 n'a laissé aucun
PVFR à rattacher.

`downgrade` : la colonne part, et avec elle le livrable que chaque PVFR désignait.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Colonne et `CHECK` dans le même lot : sur PostgreSQL, deux `ALTER TABLE` successifs.
    with op.batch_alter_table("documents") as lot:
        lot.add_column(sa.Column("livrable_id", sa.Text(), nullable=True))
        lot.create_check_constraint(
            op.f("ck_documents_livrable_id"), "livrable_id IS NULL OR livrable_id <> ''"
        )
    op.create_index(op.f("ix_documents_livrable_id"), "documents", ["livrable_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_documents_livrable_id"), table_name="documents")
    with op.batch_alter_table("documents") as lot:
        lot.drop_constraint(op.f("ck_documents_livrable_id"), type_="check")
        lot.drop_column("livrable_id")
