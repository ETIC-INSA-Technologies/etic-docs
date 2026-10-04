"""Documents : PDF exporté et origine (importé ou généré).

Revision ID: 0015
Revises: 0014
Create Date: 2026-09-26

Les deux colonnes que la génération du Lot 2 (§5.5) lit et écrit, et que `DATABASE.md` §11
annonçait « à ajouter avec la génération qui les lira » :

- **`pdf_drive_file_id`** — l'export PDF de GEN-05, produit **à la demande**, à côté du
  document et **rattaché à lui**. Une colonne plutôt qu'une seconde ligne `documents` : le PDF
  n'est pas un document de plus dans l'explorateur ni dans la carte — c'est une autre forme du
  même document, qui partage son type, son étude, son intervenant et son statut. `UNIQUE`,
  comme `drive_file_id` : un fichier du Drive n'est le PDF que d'un seul document, et un
  second export met l'ancien à la corbeille au lieu de le laisser référencé deux fois. Le
  `CHECK` dit qu'une valeur présente n'est pas vide — « pas de PDF » n'a qu'une forme, comme
  pour `hubspot_contact_id` en `0011`.
- **`origine`** — `importe` (ADM-02) ou `genere` (GEN-03). Deux usages, et aucun autre :
  GEN-06 ne remplace un brouillon que si ETIC Docs l'a **produit** — un fichier déposé par un
  membre ne part pas à la corbeille parce qu'on régénère son type —, et GEN-05 n'exporte que
  ce qui est exportable, un `.docx` ou un PDF importé n'étant pas un document natif Google.

**Ce que deviennent les documents existants** : tous portent `origine = 'importe'`, et c'est
exact — le Lot 1 ne générait rien, et la génération est livrée par ce même lot que cette
migration. Le `server_default` les remplit en une passe, sans `UPDATE` de reprise, et le
modèle le déclare à l'identique (`models/document.py`) pour qu'`alembic check` ne dérive pas.
Aucune ligne n'a de PDF : la colonne naît nullable, ce qu'exige de toute façon une migration
jouée sans personne devant l'écran — pas de valeur inventée, pas de ligne supprimée, pas
d'échec sur une base qui porte déjà des documents.

`batch_alter_table` pour les deux colonnes et les trois contraintes, comme `0011` et `0014` :
sans effet propre sur PostgreSQL, seule base où les migrations sont jouées, le lot s'y réduit à
des `ALTER TABLE` successifs. Pas de `GRANT` : `ALTER DEFAULT PRIVILEGES` owner→app couvre les colonnes d'une table
existante (DATABASE.md §9).

`downgrade` : les deux colonnes sont supprimées, **avec perte**. Les PDF exportés restent sur
le Drive mais ne sont plus rattachés à leur document, et l'origine des documents est perdue —
une base en `0014` ne distingue plus un document généré d'un document importé, donc GEN-06 y
mettrait à la corbeille le brouillon d'un membre. Les documents eux-mêmes, leur fichier et
leur statut sont intacts.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Origines d'un document — **instantané**, figé à la date de cette migration (`DATABASE.md`
#: §8) : une migration ne lit jamais `app.core.constants`, qui évolue.
_ORIGINES: tuple[str, ...] = ("importe", "genere")

#: Origine des documents existants, et défaut de tout document créé sans origine : le Lot 1
#: ne générait rien, tout ce qui est en base y a été importé (ADM-02).
_ORIGINE_DEFAUT: str = "importe"


def _check_origine() -> str:
    return "origine IN (" + ", ".join(f"'{origine}'" for origine in _ORIGINES) + ")"


def upgrade() -> None:
    with op.batch_alter_table("documents") as lot:
        lot.add_column(sa.Column("pdf_drive_file_id", sa.Text(), nullable=True))
        lot.add_column(
            sa.Column(
                "origine",
                sa.Text(),
                nullable=False,
                server_default=sa.text(f"'{_ORIGINE_DEFAUT}'"),
            )
        )
        lot.create_check_constraint(op.f("ck_documents_origine"), _check_origine())
        lot.create_check_constraint(
            op.f("ck_documents_pdf_drive_file_id"),
            "pdf_drive_file_id IS NULL OR pdf_drive_file_id <> ''",
        )
        lot.create_unique_constraint(op.f("uq_documents_pdf_drive_file_id"), ["pdf_drive_file_id"])


def downgrade() -> None:
    # Les PDF exportés survivent sur le Drive mais perdent leur rattachement, et l'origine des
    # documents est perdue : une base en `0014` ne sait plus lequel ETIC Docs a produit.
    with op.batch_alter_table("documents") as lot:
        lot.drop_constraint(op.f("uq_documents_pdf_drive_file_id"), type_="unique")
        lot.drop_constraint(op.f("ck_documents_pdf_drive_file_id"), type_="check")
        lot.drop_constraint(op.f("ck_documents_origine"), type_="check")
        lot.drop_column("origine")
        lot.drop_column("pdf_drive_file_id")
