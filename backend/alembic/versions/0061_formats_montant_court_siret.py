"""Balises : formats « montant sans centimes nuls » et « SIRET » (GEN-02).

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-11

`balises.format` admet deux formats de plus : `montant_court`, un montant en euros dont les
centimes ne s'écrivent que s'il en a (« 3 000 € », le tableau de budget), et `siret`, une valeur
de 14 chiffres groupée 3-3-3-5 (« 495 104 085 00016 »). Seul le `CHECK` `ck_balises_format`
change ; aucune ligne n'est touchée.

`downgrade` : les balises déjà à l'un de ces formats reviennent au plus proche — `montant` (le
même nombre, au centime) et `texte` (la valeur telle quelle) — avant que l'ancien `CHECK` ne
soit remis.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0061"
down_revision: str | None = "0060"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantanés des formats avant et après (DATABASE.md §8) : une migration ne lit jamais
#: `app.core.constants`.
_AVANT: tuple[str, ...] = ("texte", "montant", "montant_lettres", "date", "liste")
_APRES: tuple[str, ...] = (
    "texte",
    "montant",
    "montant_court",
    "montant_lettres",
    "date",
    "liste",
    "siret",
)


def _check(formats: tuple[str, ...]) -> str:
    return "format IN (" + ", ".join(f"'{format_}'" for format_ in formats) + ")"


def upgrade() -> None:
    with op.batch_alter_table("balises") as lot:
        lot.drop_constraint(op.f("ck_balises_format"), type_="check")
        lot.create_check_constraint(op.f("ck_balises_format"), _check(_APRES))


def downgrade() -> None:
    op.execute("UPDATE balises SET format = 'montant' WHERE format = 'montant_court'")
    op.execute("UPDATE balises SET format = 'texte' WHERE format = 'siret'")
    with op.batch_alter_table("balises") as lot:
        lot.drop_constraint(op.f("ck_balises_format"), type_="check")
        lot.create_check_constraint(op.f("ck_balises_format"), _check(_AVANT))
