"""Sources d'une analyse : phasage, PC, CE ou BC (cahier §15.43, PHA-08).

Revision ID: 0046
Revises: 0045
Create Date: 2026-11-04

`analyses_phasage.source` (`phasage` | `PC` | `CE` | `BC`, `NOT NULL`, `CHECK`) dit ce que
l'analyse a lu : toutes les analyses existantes ont lu un phasage technique déposé, et la
reçoivent. `analyses_phasage.document_id` (FK `documents(id)` `ON DELETE SET NULL`) désigne le
document de l'étude analysé quand la source en est un ; nul pour un fichier déposé, donc pour
toutes les analyses existantes. `analyses_phasage.fichier_depose` (`boolean NOT NULL`) dit si
le fichier a été déposé pour l'analyse — son PDF part à la corbeille quand elle est remplacée —,
ce que `document_id`, nul aussi pour un document supprimé, ne dit pas : toutes les analyses
existantes ont lu un fichier déposé, et le reçoivent vrai.

Le bloc `phasage` du JSON d'étude gagne un champ `source` facultatif : ajout optionnel, sans
nouvelle version ni migration de données (`DATABASE.md` §8).

`downgrade` : retire les trois colonnes ; la source d'une analyse lancée depuis un document est
perdue, et son `drive_file_id` désigne alors ce document comme un fichier déposé.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0046"
down_revision: str | None = "0045"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Recopiées de `core/constants.SOURCES_ANALYSE` : une migration n'importe pas `app.*`.
_SOURCES: tuple[str, ...] = ("phasage", "PC", "CE", "BC")


def upgrade() -> None:
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.add_column(sa.Column("source", sa.Text(), nullable=False, server_default="phasage"))
        lot.add_column(sa.Column("document_id", sa.BigInteger(), nullable=True))
        lot.add_column(
            sa.Column("fichier_depose", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        lot.create_check_constraint(
            op.f("ck_analyses_phasage_source"),
            "source IN (" + ", ".join(f"'{source}'" for source in _SOURCES) + ")",
        )
        lot.create_foreign_key(
            op.f("fk_analyses_phasage_document_id"),
            "documents",
            ["document_id"],
            ["id"],
            ondelete="SET NULL",
        )
    # Les défauts ne servent qu'aux lignes existantes : c'est le modèle qui pose la source et
    # dit si le fichier est déposé.
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.alter_column("source", server_default=None)
        lot.alter_column("fichier_depose", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.drop_constraint(op.f("fk_analyses_phasage_document_id"), type_="foreignkey")
        lot.drop_constraint(op.f("ck_analyses_phasage_source"), type_="check")
        lot.drop_column("fichier_depose")
        lot.drop_column("document_id")
        lot.drop_column("source")
