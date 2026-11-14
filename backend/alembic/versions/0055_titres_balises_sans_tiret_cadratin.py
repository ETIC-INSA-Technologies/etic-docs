"""Titres de balises : « - » au lieu du tiret cadratin « — », sans « (toutes les lignes) ».

Revision ID: 0055
Revises: 0054
Create Date: 2026-11-14

Les libellés des données du catalogue et les titres de la liste de référence
(`seeds/balises_reference.json`) séparent désormais l'objet et son champ par « - »
(« Acompte - montant HT »), et une donnée lue sur toutes les lignes d'une liste ne porte plus
la mention « (toutes les lignes) ». L'import de la liste de référence ne modifie jamais une
balise déjà en base : les titres déjà importés, ou repris des descriptions par 0050, gardaient
l'une ou l'autre. Cette migration remplace chaque séparateur « — » (entre espaces) des titres
par « - » et retire la mention quand elle termine le titre ; un « — » ou une mention ailleurs,
saisis par un admin, restent.

`downgrade` : rien. Rien ne distingue un titre ainsi corrigé d'un titre saisi tel quel.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0055"
down_revision: str | None = "0054"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MENTION = " (toutes les lignes)"

#: Portables PostgreSQL et SQLite.
SEPARATEURS = "UPDATE balises SET titre = replace(titre, ' — ', ' - ') WHERE titre LIKE '% — %'"
MENTIONS = (
    f"UPDATE balises SET titre = substr(titre, 1, length(titre) - {len(MENTION)}) "
    f"WHERE titre LIKE '%{MENTION}' AND length(titre) > {len(MENTION)}"
)


def upgrade() -> None:
    op.execute(SEPARATEURS)
    op.execute(MENTIONS)


def downgrade() -> None:
    pass
