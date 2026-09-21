"""Incohérence `transaction_introuvable` : l'étude dont la transaction a disparu de HubSpot.

Revision ID: 0008
Revises: 0007
Create Date: 2026-09-21

Une transaction supprimée (ou fusionnée dans une autre) sans qu'aucune autre ne revendique
l'identifiant de son étude laissait une étude **fantôme** : rien ne la signalait, seule sa
resynchronisation échouait. `incoherences.nature` admet désormais `transaction_introuvable`
(cahier §5.1.1).

Aucune donnée à reprendre : les études concernées sont détectées à leur prochaine vérification
(resynchronisation, ou « Vérifier les transactions » de l'écran des incohérences).

`batch_alter_table` pour le `CHECK` : SQLite, sur lequel tournent les vérifications locales, ne
sait pas supprimer une contrainte en place ; sur PostgreSQL, le lot se réduit à un
`DROP CONSTRAINT` puis un `ADD CONSTRAINT`.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Listes figées ici : une migration est un instantané, elle ne suit pas `NATURES_INCOHERENCE`.
_CHECK_NATURE_0008: str = (
    "nature IN ('identifiant_en_double', 'numero_divergent', 'type_contradictoire', "
    "'transaction_introuvable')"
)
_CHECK_NATURE_0003: str = (
    "nature IN ('identifiant_en_double', 'numero_divergent', 'type_contradictoire')"
)


def _remplacer_check_nature(expression: str) -> None:
    with op.batch_alter_table("incoherences") as lot:
        lot.drop_constraint(op.f("ck_incoherences_nature"), type_="check")
        lot.create_check_constraint(op.f("ck_incoherences_nature"), expression)


def upgrade() -> None:
    _remplacer_check_nature(_CHECK_NATURE_0008)


def downgrade() -> None:
    # Les épisodes de la nature retirée doivent disparaître avant que le `CHECK` resserré ne
    # soit reposé ; leur détection et leur levée restent dans le journal d'audit.
    op.execute("DELETE FROM incoherences WHERE nature = 'transaction_introuvable'")
    _remplacer_check_nature(_CHECK_NATURE_0003)
