"""Balises : format « montant en lettres » (GEN-18).

Revision ID: 0028
Revises: 0027
Create Date: 2026-10-19

`balises.format` admet un cinquième format, `montant_lettres` : un montant en euros écrit en
toutes lettres (« trois mille neuf cents euros »). Seul le `CHECK` `ck_balises_format` change ;
aucune ligne n'est touchée.

`downgrade` : les balises déjà au format `montant_lettres` reviennent à `montant` (le plus
proche : le même nombre, en chiffres) avant que l'ancien `CHECK` ne soit remis.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantanés des formats avant et après (DATABASE.md §8) : une migration ne lit jamais
#: `app.core.constants`.
_AVANT: tuple[str, ...] = ("texte", "montant", "date", "liste")
_APRES: tuple[str, ...] = ("texte", "montant", "montant_lettres", "date", "liste")


def _check(formats: tuple[str, ...]) -> str:
    return "format IN (" + ", ".join(f"'{format_}'" for format_ in formats) + ")"


def upgrade() -> None:
    with op.batch_alter_table("balises") as lot:
        lot.drop_constraint(op.f("ck_balises_format"), type_="check")
        lot.create_check_constraint(op.f("ck_balises_format"), _check(_APRES))


def downgrade() -> None:
    op.execute("UPDATE balises SET format = 'montant' WHERE format = 'montant_lettres'")
    with op.batch_alter_table("balises") as lot:
        lot.drop_constraint(op.f("ck_balises_format"), type_="check")
        lot.create_check_constraint(op.f("ck_balises_format"), _check(_AVANT))
