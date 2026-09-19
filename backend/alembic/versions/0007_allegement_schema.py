"""Allègement du schéma : un index et une colonne sans lecteur, un jeton désormais toujours émis.

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-18

Trois changements, sans reprise de données possible ni nécessaire :

- **`ix_etudes_json_schema_version`** est supprimé. Aucune requête ne filtre sur la version de
  schéma (toutes les lignes portent la même tant qu'aucune migration de schéma JSON n'est en
  cours) : l'index n'avait aucune sélectivité et coûtait à chaque écriture de la table la plus
  souvent réécrite. La colonne reste, dénormalisée : c'est elle que relit la validation (MET-07).
- **`liaisons_compte.derniere_utilisation_at`** est supprimée. Rien ne la lisait, et la tenir à
  jour coûtait un `UPDATE` à chaque requête de la carte HubSpot.
- **`sessions_admin.jeton_rafraichissement_chiffre`** passe en `NOT NULL` : ETIC Members émet
  toujours un jeton de rafraîchissement, et une session sans lui ne se prolonge pas. Les sessions
  qui n'en ont pas (ouvertes face à un ETIC Members antérieur au contrat 1.2) sont supprimées
  d'abord : leurs membres repassent une fois par le SSO, silencieusement si leur session ETIC
  Members est ouverte. `acces_expire_at`, l'échéance associée, est déjà `NOT NULL` (`0004`).

`batch_alter_table` pour la nullabilité : SQLite, sur lequel tournent les vérifications
locales, ne sait pas modifier une colonne en place ; sur PostgreSQL, le lot se réduit à un
`ALTER COLUMN … SET NOT NULL`.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_index(op.f("ix_etudes_json_schema_version"), table_name="etudes_json")

    op.drop_column("liaisons_compte", "derniere_utilisation_at")

    op.execute("DELETE FROM sessions_admin WHERE jeton_rafraichissement_chiffre IS NULL")
    with op.batch_alter_table("sessions_admin") as lot:
        lot.alter_column("jeton_rafraichissement_chiffre", existing_type=sa.Text(), nullable=False)


def downgrade() -> None:
    # Les sessions supprimées à la montée ne reviennent pas : elles se rouvrent par le SSO.
    with op.batch_alter_table("sessions_admin") as lot:
        lot.alter_column("jeton_rafraichissement_chiffre", existing_type=sa.Text(), nullable=True)

    # La date de dernière utilisation n'est pas reconstituable : la colonne revient vide.
    op.add_column(
        "liaisons_compte",
        sa.Column("derniere_utilisation_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_index(op.f("ix_etudes_json_schema_version"), "etudes_json", ["schema_version"])
