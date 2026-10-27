"""`documents` : un seul brouillon généré par étude, type et cible (GEN-06).

Revision ID: 0035
Revises: 0034
Create Date: 2026-10-21

Une régénération **remplace** le brouillon généré de sa cible (GEN-06) ; sa première génération,
elle, n'avait rien à remplacer ni à verrouiller : deux générations simultanées du même type pour
la même cible (l'admin et la carte, deux membres) créaient deux brouillons. L'index unique
partiel `uq_documents_brouillon_genere` laisse la base trancher : la seconde est refusée en `409`
au référencement, après la copie, donc compensée (NFR-06).

- Colonnes : `etude_id`, `type_document_id`, puis la cible — `hubspot_contact_id`,
  `livrable_id`, `document_parent_id` — sous `coalesce`, pour que « aucune cible » se compare :
  deux `NULL` ne se valent pas dans un index unique (et `NULLS NOT DISTINCT` n'existe ni avant
  PostgreSQL 15 ni sous SQLite).
- Prédicat : `statut = 'brouillon' AND origine = 'genere'`. Un brouillon **importé** n'est
  jamais remplacé (il reste à côté), un document envoyé ou signé non plus.

La base a été remise à zéro le 2026-10-19 (l'ancienne `0026`) et la génération remplace déjà son
brouillon depuis : aucun doublon n'est attendu. S'il y en avait un, la création de l'index
échouerait en le nommant, sans rien modifier — à résoudre à la main avant de rejouer.

`downgrade` : l'index part.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEX = "uq_documents_brouillon_genere"
#: Recopié (`DATABASE.md` §8) : une migration ne lit jamais `app.models`.
_PREDICAT = "statut = 'brouillon' AND origine = 'genere'"


def upgrade() -> None:
    op.create_index(
        _INDEX,
        "documents",
        [
            "etude_id",
            "type_document_id",
            sa.text("coalesce(hubspot_contact_id, '')"),
            sa.text("coalesce(livrable_id, '')"),
            sa.text("coalesce(document_parent_id, 0)"),
        ],
        unique=True,
        postgresql_where=sa.text(_PREDICAT),
        sqlite_where=sa.text(_PREDICAT),
    )


def downgrade() -> None:
    op.drop_index(_INDEX, table_name="documents")
