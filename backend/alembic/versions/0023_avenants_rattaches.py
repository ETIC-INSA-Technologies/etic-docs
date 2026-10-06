"""Avenants rattachés au document qu'ils complètent.

Revision ID: 0023
Revises: 0022
Create Date: 2026-10-05

Décision du 2026-10-05 (cahier §5.3, §15.14) : un avenant se rattache **toujours au document
d'origine**, jamais à un autre avenant, et seul un document **signé** en reçoit un.

- **`types_document_avenants`** (`type_avenant_id`, `type_parent_id`) : quel type d'avenant
  complète quel type. Clé primaire composite, deux FK `ON DELETE CASCADE` — un type supprimé
  emporte ses liens —, `CHECK` qu'un type ne se complète pas lui-même, index sur le parent.
  Remplace la table `AVENANTS_SUGGERES` codée en dur dans `services/generation.py`. La famille
  ne change pas : c'est le lien qui fait d'un type un type d'avenant.
- **`documents.document_parent_id`** : self-FK `ON DELETE NO ACTION`, indexée, nullable. Pas
  `RESTRICT` : `NO ACTION` vérifie à la fin de l'instruction, si bien qu'un seul `DELETE` emporte
  une étude et tous ses documents, avenants compris ; un parent supprimé seul reste refusé.

**Liens de départ** — AV → CE, CC, BC ; ARM → RM — posés **seulement si les deux types
existent**, par `INSERT … SELECT` sur les codes : une base neuve, sans type seedé, n'en reçoit
aucun, et la migration ne présume d'aucun identifiant.

**Documents existants** : les AV et ARM déjà référencés restent **sans parent**. La règle
« parent obligatoire pour un type d'avenant » est applicative et ne vaut qu'**à l'écriture**
(import, génération : `services/avenants.py`) ; elle n'est pas rétroactive — rien ne permet de
deviner quel document un avenant importé complétait.

`downgrade` : supprime la colonne, son index et la table, **avec perte** des rattachements et
des liens configurés ; les documents eux-mêmes sont intacts.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Liens de départ (avenant, parent) — instantané du 2026-10-05.
_LIENS_DE_DEPART: tuple[tuple[str, str], ...] = (
    ("AV", "CE"),
    ("AV", "CC"),
    ("AV", "BC"),
    ("ARM", "RM"),
)


def upgrade() -> None:
    op.create_table(
        "types_document_avenants",
        sa.Column("type_avenant_id", sa.BigInteger(), nullable=False),
        sa.Column("type_parent_id", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "type_avenant_id <> type_parent_id", name=op.f("ck_types_document_avenants_distincts")
        ),
        sa.ForeignKeyConstraint(
            ["type_avenant_id"],
            ["types_document.id"],
            name=op.f("fk_types_document_avenants_type_avenant_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["type_parent_id"],
            ["types_document.id"],
            name=op.f("fk_types_document_avenants_type_parent_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "type_avenant_id", "type_parent_id", name=op.f("pk_types_document_avenants")
        ),
    )
    op.create_index(
        op.f("ix_types_document_avenants_type_parent_id"),
        "types_document_avenants",
        ["type_parent_id"],
    )

    with op.batch_alter_table("documents") as lot:
        lot.add_column(sa.Column("document_parent_id", sa.BigInteger(), nullable=True))
        lot.create_foreign_key(
            op.f("fk_documents_document_parent_id"),
            "documents",
            ["document_parent_id"],
            ["id"],
            ondelete="NO ACTION",
        )
        lot.create_index(op.f("ix_documents_document_parent_id"), ["document_parent_id"])

    for avenant, parent in _LIENS_DE_DEPART:
        op.execute(
            sa.text(
                "INSERT INTO types_document_avenants (type_avenant_id, type_parent_id) "
                "SELECT a.id, p.id FROM types_document a, types_document p "
                "WHERE a.code = :avenant AND p.code = :parent"
            ).bindparams(avenant=avenant, parent=parent)
        )


def downgrade() -> None:
    with op.batch_alter_table("documents") as lot:
        lot.drop_index(op.f("ix_documents_document_parent_id"))
        lot.drop_constraint(op.f("fk_documents_document_parent_id"), type_="foreignkey")
        lot.drop_column("document_parent_id")
    op.drop_index(
        op.f("ix_types_document_avenants_type_parent_id"), table_name="types_document_avenants"
    )
    op.drop_table("types_document_avenants")
