"""`balises.titre` : le nom lisible d'une balise, à côté de sa description.

Revision ID: 0050
Revises: 0049
Create Date: 2026-11-07

`balises.titre` (`text NOT NULL`, `CHECK (titre <> '')`) porte le nom sous lequel l'admin
présente la balise (`DATABASE.md` §4.4) ; `description` reste l'explication facultative.

**Reprise** : la description servait de libellé, elle devient le titre de toute balise qui en a
une ; une balise sans description prend sa clé pour titre. Le titre tenant sur une ligne d'au
plus 200 caractères, les sauts de ligne y deviennent des espaces et une description plus longue
y est coupée. La description se vide quand le titre la reprend à l'identique, aux espaces de
bord près ; sinon (plusieurs lignes, coupée) elle reste entière.

`downgrade` : une description vide reprend le titre, sauf un titre égal à la clé ; puis la
colonne est retirée.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0050"
down_revision: str | None = "0049"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Recopiée (`DATABASE.md` §8 : une migration n'importe pas `app.*`) ; `schemas/balise.py`.
LONGUEUR_TITRE = 200

#: La description sur une ligne : chaque saut de ligne devient une espace, les espaces répétées
#: se réduisent (trois passes : jusqu'à huit d'affilée), sans espace en bord. Portable
#: PostgreSQL et SQLite : les sauts de ligne sont écrits tels quels dans les littéraux.
_UNE_LIGNE = "replace(replace(replace(description, '\r\n', ' '), '\r', ' '), '\n', ' ')"
for _passe in range(3):
    _UNE_LIGNE = f"replace({_UNE_LIGNE}, '  ', ' ')"
_UNE_LIGNE = f"trim({_UNE_LIGNE})"

#: Portables PostgreSQL et SQLite, servies au test de la reprise et rejouées sur PostgreSQL par
#: `.github/scripts/migrations_postgres.py` (`cycle-json`).
REPRISE_TITRES = f"UPDATE balises SET titre = rtrim(substr({_UNE_LIGNE}, 1, {LONGUEUR_TITRE}))"
TITRES_PAR_LA_CLE = "UPDATE balises SET titre = cle WHERE titre IS NULL OR titre = ''"
VIDAGE_DESCRIPTIONS = "UPDATE balises SET description = NULL WHERE trim(description) = titre"
RETOUR_DESCRIPTIONS = (
    "UPDATE balises SET description = titre WHERE description IS NULL AND titre <> cle"
)


def upgrade() -> None:
    op.add_column("balises", sa.Column("titre", sa.Text(), nullable=True))
    op.execute(REPRISE_TITRES)
    op.execute(TITRES_PAR_LA_CLE)
    op.execute(VIDAGE_DESCRIPTIONS)
    with op.batch_alter_table("balises") as lot:
        lot.alter_column("titre", existing_type=sa.Text(), nullable=False)
        lot.create_check_constraint(op.f("ck_balises_titre"), "titre <> ''")


def downgrade() -> None:
    op.execute(RETOUR_DESCRIPTIONS)
    with op.batch_alter_table("balises") as lot:
        lot.drop_constraint(op.f("ck_balises_titre"), type_="check")
        lot.drop_column("titre")
