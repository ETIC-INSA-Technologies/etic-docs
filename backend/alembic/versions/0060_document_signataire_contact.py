"""Document : le signataire retenu à la génération.

Revision ID: 0060
Revises: 0059
Create Date: 2026-12-11

Plusieurs contacts peuvent porter le libellé « Signataire » sur une transaction : la génération
fait choisir lequel signe, et le document garde son identifiant de contact HubSpot, que l'envoi
en signature reprend.

- `documents.signataire_contact_id` : `TEXT` nullable, non vide quand il est renseigné.

`downgrade` : la colonne est supprimée ; l'envoi d'un document généré avec plusieurs signataires
est alors refusé tant qu'il n'est pas régénéré.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0060"
down_revision: str | None = "0059"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("documents") as lot:
        lot.add_column(sa.Column("signataire_contact_id", sa.Text(), nullable=True))
        lot.create_check_constraint(
            op.f("ck_documents_signataire_contact_id"),
            "signataire_contact_id IS NULL OR signataire_contact_id <> ''",
        )


def downgrade() -> None:
    with op.batch_alter_table("documents") as lot:
        lot.drop_constraint(op.f("ck_documents_signataire_contact_id"), type_="check")
        lot.drop_column("signataire_contact_id")
