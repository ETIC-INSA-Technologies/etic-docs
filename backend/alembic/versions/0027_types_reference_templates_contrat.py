"""Nature des types de référence ; template d'un type selon le contrat de l'étude.

Revision ID: 0027
Revises: 0026
Create Date: 2026-10-19

Décisions du 2026-10-19 (cahier MET-04 amendée, §15.13 révisée, §15.19) :

- **`types_document.nature`** (`text`, nullable, `UNIQUE`) : la nature d'un **type de
  référence** — l'une des seize que le code connaît (`core/natures.py`) —, nulle pour un type
  libre. `CHECK (nature IN (…))` ferme la liste ; `CHECK (nature IS NULL OR nature = code)` dit
  que le code d'un type de référence est celui de sa nature. `UNIQUE` : un type par nature. Les
  types eux-mêmes ne sont pas posés ici : le seed (`seeds/seed.py::semer_types_reference`) les
  crée au démarrage, après la migration, et recrée un type de référence manquant.
- **`types_document_templates`** : le template **propre à un type de contrat d'étude** (CE, CC
  ou BC) qu'un type peut porter en plus du sien — retenu à la génération pour une étude de ce
  type de contrat. Clé primaire composite (`type_document_id`, `type_contrat`), FK `ON DELETE
  CASCADE` (un type supprimé emporte ses templates, les fichiers restent sur le Drive),
  `CHECK` de liste sur `type_contrat` et identifiant Drive non vide.

Listes **recopiées**, jamais importées de `app.*` (`DATABASE.md` §8) ; `tests/test_natures.py`
vérifie qu'elles suivent `core/natures.CODES_NATURE` et `core/constants.TYPES_CONTRAT`, et le
job « Migrations PostgreSQL » de la CI compare le `CHECK` de liste aux modèles.

La remise à zéro du 2026-10-19 (l'ancienne `0026`, fusionnée depuis dans le schéma de départ)
venait de vider `types_document` : la colonne s'est ajoutée sur une table vide en production.
Sur une base de développement qui aurait gardé des types, ils restent libres (`nature` nulle) ;
le seed adopte ensuite ceux qui portent le code d'une nature.

`downgrade` : supprime la table et la colonne — templates par contrat et natures perdus, les
types restent, devenus libres.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantané de `core/natures.CODES_NATURE`, dans l'ordre du tableau de MET-04.
CODES_NATURE: tuple[str, ...] = (
    "PC",
    "NDA",
    "CE",
    "CC",
    "BC",
    "AVCE",
    "AVCC",
    "AVBC",
    "CER",
    "BCR",
    "PVFR",
    "PVF",
    "RM",
    "ARM",
    "RMR",
)
#: Instantané de `core/constants.TYPES_CONTRAT`.
TYPES_CONTRAT: tuple[str, ...] = ("CE", "CC", "BC")


def _liste(colonne: str, valeurs: Sequence[str]) -> str:
    return f"{colonne} IN ({', '.join(repr(valeur) for valeur in valeurs)})"


def _horodatage(nom: str) -> sa.Column:
    return sa.Column(
        nom, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    with op.batch_alter_table("types_document") as lot:
        lot.add_column(sa.Column("nature", sa.Text(), nullable=True))
        lot.create_unique_constraint(op.f("uq_types_document_nature"), ["nature"])
        lot.create_check_constraint(
            op.f("ck_types_document_nature"), _liste("nature", CODES_NATURE)
        )
        lot.create_check_constraint(
            op.f("ck_types_document_nature_code"), "nature IS NULL OR nature = code"
        )

    op.create_table(
        "types_document_templates",
        sa.Column("type_document_id", sa.BigInteger(), nullable=False),
        sa.Column("type_contrat", sa.Text(), nullable=False),
        sa.Column("template_drive_file_id", sa.Text(), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.ForeignKeyConstraint(
            ["type_document_id"],
            ["types_document.id"],
            name=op.f("fk_types_document_templates_type_document_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "type_document_id", "type_contrat", name=op.f("pk_types_document_templates")
        ),
        sa.CheckConstraint(
            _liste("type_contrat", TYPES_CONTRAT),
            name=op.f("ck_types_document_templates_type_contrat"),
        ),
        sa.CheckConstraint(
            "template_drive_file_id <> ''",
            name=op.f("ck_types_document_templates_template_drive_file_id"),
        ),
    )


def downgrade() -> None:
    op.drop_table("types_document_templates")
    with op.batch_alter_table("types_document") as lot:
        lot.drop_constraint(op.f("ck_types_document_nature_code"), type_="check")
        lot.drop_constraint(op.f("ck_types_document_nature"), type_="check")
        lot.drop_constraint(op.f("uq_types_document_nature"), type_="unique")
        lot.drop_column("nature")
