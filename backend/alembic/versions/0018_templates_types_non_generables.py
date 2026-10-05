"""Types non générables : template détaché.

Revision ID: 0018
Revises: 0017
Create Date: 2026-10-05

Un type qu'ETIC Docs ne génère jamais — une **facture** (famille `tresorerie`, « ETIC Docs ne
génère aucune facture », §3.3) ou le **phasage technique** (`PT`, « jamais généré », §5.3) — ne
reçoit pas de template (ADM-03). Le refus à l'enregistrement est désormais **inconditionnel**
(`services/types_document._type_modifiable`) : un template rattaché avant ce refus bloquerait
toute modification du type. Il est détaché ici, une fois, plutôt que toléré par le code (règle
du dépôt : pas de code de compatibilité). La génération le refusait déjà : rien ne s'en servait.

La règle est **recopiée** de `types_document.est_generable` : une migration est un instantané
(`DATABASE.md` §8), elle n'importe pas `app.*`.

`downgrade` : ne restaure rien. Le template détaché n'était utilisé par aucune génération, et
une base en `0017` sans lui est l'état qu'aurait laissé un administrateur qui l'eût retiré.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantané de `types_document.est_generable` au 2026-10-05.
_FAMILLE_TRESORERIE = "tresorerie"
_CODE_TYPE_PHASAGE = "PT"

_TYPES_DOCUMENT = sa.table(
    "types_document",
    sa.column("code", sa.Text),
    sa.column("famille", sa.Text),
    sa.column("template_drive_file_id", sa.Text),
)


def upgrade() -> None:
    op.execute(
        _TYPES_DOCUMENT.update()
        .where(
            sa.or_(
                _TYPES_DOCUMENT.c.famille == _FAMILLE_TRESORERIE,
                _TYPES_DOCUMENT.c.code == _CODE_TYPE_PHASAGE,
            ),
            _TYPES_DOCUMENT.c.template_drive_file_id.is_not(None),
        )
        .values(template_drive_file_id=None)
    )


def downgrade() -> None:
    pass
