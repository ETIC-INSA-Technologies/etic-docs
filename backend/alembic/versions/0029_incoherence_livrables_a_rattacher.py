"""Incohérence `livrables_a_rattacher` : un livrable du JSON d'étude rattaché à rien (GEN-16).

Revision ID: 0029
Revises: 0028
Create Date: 2026-10-19

`incoherences.nature` admet une septième nature, la seule **non bloquante**. Posée ici pour un
livrable sans phase de rattachement (GEN-16), elle ne désigne plus, depuis le 2026-10-20, que le
PVFR orphelin, dont le livrable a disparu du JSON (MET-20) : un livrable sans phase est devenu un
contrôle bloquant de `phasage_incoherent`. Cette migration est un instantané, le nom de la
nature est resté. Elle est signalée avec les autres, mais ne refuse que la régénération du
document concerné. Seul le `CHECK` `ck_incoherences_nature` change ;
aucune ligne n'est touchée : les études concernées sont détectées à leur prochaine écriture du
JSON (édition, application d'un phasage, resynchronisation).

`downgrade` : les épisodes de cette nature sont supprimés avant que l'ancien `CHECK` ne soit
remis ; leur détection et leur levée restent dans le journal d'audit.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantanés des natures avant et après (DATABASE.md §8) : une migration ne lit jamais
#: `app.core.constants`.
_AVANT: tuple[str, ...] = (
    "identifiant_en_double",
    "numero_divergent",
    "type_contradictoire",
    "transaction_introuvable",
    "json_divergent",
    "phasage_incoherent",
)
_APRES: tuple[str, ...] = (*_AVANT, "livrables_a_rattacher")


def _check(natures: tuple[str, ...]) -> str:
    return "nature IN (" + ", ".join(f"'{nature}'" for nature in natures) + ")"


def _remplacer_check_nature(natures: tuple[str, ...]) -> None:
    with op.batch_alter_table("incoherences") as lot:
        lot.drop_constraint(op.f("ck_incoherences_nature"), type_="check")
        lot.create_check_constraint(op.f("ck_incoherences_nature"), _check(natures))


def upgrade() -> None:
    _remplacer_check_nature(_APRES)


def downgrade() -> None:
    op.execute("DELETE FROM incoherences WHERE nature = 'livrables_a_rattacher'")
    _remplacer_check_nature(_AVANT)
