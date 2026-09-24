"""Anti-rejeu des actions de la carte : table `empreintes_requetes_carte`.

Revision ID: 0012
Revises: 0011
Create Date: 2026-09-24

**`empreintes_requetes_carte`** (DATABASE.md §4.12) porte l'anti-rejeu des actions non
idempotentes de la carte HubSpot (NFR-09). Le socle s'en passait : dans la fenêtre de 5 minutes
de la signature v3, une requête rejouée ne faisait que refaire converger l'étude vers ce que
porte HubSpot, et un registre aurait coûté un stockage partagé entre workers sans rien protéger.
Les actions du Lot 2 — génération d'un document, dépôt et application d'un phasage, confirmation
d'une rétribution — ne convergent pas : rejouées, elles produisent un second document, une
seconde application, une seconde confirmation. La table les rend consommables une fois.

Une ligne ne garde que l'empreinte SHA-256 de la signature v3 (jamais la signature) et son
échéance : aucune donnée personnelle, aucune clé étrangère, rien de réutilisable par qui lirait
une sauvegarde. L'usage unique repose sur la contrainte d'unicité — un `INSERT` concurrent perd,
quel que soit le nombre de workers — et les lignes échues sont purgées à l'écriture suivante,
sans tâche planifiée (`auth/hubspot_signature.py`).

Aucune donnée à reprendre : la table naît vide et ne contient jamais plus de quelques minutes
d'actions. Pas de `GRANT` : `ALTER DEFAULT PRIVILEGES` owner→app couvre la nouvelle table
(DATABASE.md §9).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "empreintes_requetes_carte",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("empreinte", sa.Text(), nullable=False),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_empreintes_requetes_carte")),
        sa.UniqueConstraint("empreinte", name=op.f("uq_empreintes_requetes_carte_empreinte")),
    )
    op.create_index(
        op.f("ix_empreintes_requetes_carte_expire_at"),
        "empreintes_requetes_carte",
        ["expire_at"],
    )


def downgrade() -> None:
    # Rien à sauvegarder : les lignes encore présentes désignent des requêtes signées qui
    # seront de toute façon périmées dans les minutes qui suivent.
    op.drop_index(
        op.f("ix_empreintes_requetes_carte_expire_at"), table_name="empreintes_requetes_carte"
    )
    op.drop_table("empreintes_requetes_carte")
