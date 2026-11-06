"""`documents.cree_par` : le membre qui a importé ou généré le fichier d'un document.

Revision ID: 0049
Revises: 0048
Create Date: 2026-11-06

`documents.cree_par` (`text NULL`, `CHECK (cree_par IS NULL OR cree_par <> '')`) porte le
`membre_id` ETIC Members de l'auteur du fichier actuel (`DATABASE.md` §4.5) — jamais un nom.

**Reprise** : chaque document existant reçoit l'acteur de sa **dernière** entrée d'audit
`document.import` ou `document.generation` — la dernière, parce qu'une régénération qui garde la
ligne en remplace l'auteur. Un document sans telle entrée reste nul.

`downgrade` : retire la colonne ; le journal d'audit garde les auteurs.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0049"
down_revision: str | None = "0048"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Recopiée (`DATABASE.md` §8 : une migration n'importe pas `app.*`) ; portable PostgreSQL et
#: SQLite, et servie au test de la reprise.
REPRISE_AUTEURS = """
UPDATE documents SET cree_par = (
    SELECT e.acteur_id
    FROM evenements_audit AS e
    WHERE e.cible_type = 'document'
      AND e.cible_id = CAST(documents.id AS TEXT)
      AND e.action IN ('document.import', 'document.generation')
      AND e.acteur_type = 'membre'
      AND e.acteur_id IS NOT NULL
      AND e.acteur_id <> ''
    ORDER BY e.horodatage DESC, e.id DESC
    LIMIT 1
)
"""


def upgrade() -> None:
    with op.batch_alter_table("documents") as lot:
        lot.add_column(sa.Column("cree_par", sa.Text(), nullable=True))
        lot.create_check_constraint(
            op.f("ck_documents_cree_par"), "cree_par IS NULL OR cree_par <> ''"
        )
    op.execute(REPRISE_AUTEURS)


def downgrade() -> None:
    with op.batch_alter_table("documents") as lot:
        lot.drop_constraint(op.f("ck_documents_cree_par"), type_="check")
        lot.drop_column("cree_par")
