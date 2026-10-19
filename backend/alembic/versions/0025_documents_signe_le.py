"""Date de signature des documents signés.

Revision ID: 0025
Revises: 0024
Create Date: 2026-10-19

Décision du 2026-10-19 (cahier §15.16) : un document signé porte sa **date de signature**,
`documents.signe_le`, que les avenants citent (`avenant.date_origine`). Renseignée exactement
pour un document `signe` — `CHECK ((statut = 'signe') = (signe_le IS NOT NULL))`.

Aux Lots 1 et 2, la date est **présumée** : ETIC Docs ne voit pas la signature, il apprend
qu'elle a eu lieu. Les documents déjà signés reçoivent donc la date, en UTC, de la dernière
entrée d'audit `document.statut` qui les a passés à `signe` ; à défaut — document importé déjà
signé —, celle de leur référencement (`created_at`). Le fournisseur de signature donnera la
vraie date au Lot 3.

`downgrade` : supprime la contrainte et la colonne, **avec perte** des dates ; les documents
eux-mêmes sont intacts.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("signe_le", sa.Date(), nullable=True))
    op.execute(
        """
        UPDATE documents SET signe_le = (
            COALESCE(
                (
                    SELECT max(e.horodatage) FROM evenements_audit e
                    WHERE e.action = 'document.statut'
                      AND e.cible_type = 'document'
                      AND e.cible_id = CAST(documents.id AS text)
                      AND e.details ->> 'statut_apres' = 'signe'
                ),
                documents.created_at
            ) AT TIME ZONE 'UTC'
        )::date
        WHERE statut = 'signe'
        """
    )
    op.create_check_constraint(
        op.f("ck_documents_signe_le"),
        "documents",
        "(statut = 'signe') = (signe_le IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_documents_signe_le"), "documents", type_="check")
    op.drop_column("documents", "signe_le")
