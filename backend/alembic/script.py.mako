"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

Rappels (DATABASE.md §8) :
  - une seule tête de révision ;
  - `downgrade` implémenté, sauf impossibilité **documentée ici** ;
  - les index d'expression et les migrations de données ne sont pas autogénérés :
    les ajouter à la main et relire l'autogénération ;
  - toute migration modifiant le schéma met à jour `DATABASE.md` dans le même commit.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}
revision: str = ${repr(up_revision)}
down_revision: str | None = ${repr(down_revision)}
branch_labels: str | Sequence[str] | None = ${repr(branch_labels)}
depends_on: str | Sequence[str] | None = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
