"""Liage de compte de la carte : `jetons_liage` et méthode `rapprochement_hubspot_id`.

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-18

Deux changements du liage de compte HubSpot ↔ ETIC Members (AUTH-04, AUTH-05) :

- **`jetons_liage`** (DATABASE.md §4.11) remplace le registre des jetons consommés que l'API
  gardait en mémoire de processus : perdu à chaque redémarrage, propre à chaque worker, il
  laissait un lien de liage resservir. L'usage unique repose désormais sur la base — contrainte
  d'unicité sur l'empreinte du nonce et réclamation par `UPDATE` conditionnel. La ligne garde
  aussi, le temps du liage, l'e-mail HubSpot affiché sur la page de confirmation.
- **`liaisons_compte.methode`** admet `rapprochement_hubspot_id` : un rapprochement établi sur
  `hubspot_id` était jusqu'ici enregistré `rapprochement_email`, faute de valeur au `CHECK`.

Aucune donnée à reprendre : le critère réel des liaisons existantes n'est que dans l'audit
(`details.critere`), et un liage en cours au moment de la migration se relance depuis la carte.
Pas de `GRANT` : `ALTER DEFAULT PRIVILEGES` owner→app couvre la nouvelle table (DATABASE.md §9).

`batch_alter_table` pour le `CHECK` : SQLite, sur lequel tournent les vérifications locales, ne
sait pas supprimer une contrainte en place ; sur PostgreSQL, le lot se réduit à un
`DROP CONSTRAINT` puis un `ADD CONSTRAINT`.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Listes figées ici, comme dans `0001` : une migration est un instantané, elle ne suit pas
#: `METHODES_LIAISON` du modèle.
_CHECK_METHODE_0006: str = "methode IN ('rapprochement_email', 'rapprochement_hubspot_id', 'sso')"
_CHECK_METHODE_0001: str = "methode IN ('rapprochement_email', 'sso')"


def _remplacer_check_methode(expression: str) -> None:
    with op.batch_alter_table("liaisons_compte") as lot:
        lot.drop_constraint(op.f("ck_liaisons_compte_methode"), type_="check")
        lot.create_check_constraint(op.f("ck_liaisons_compte_methode"), expression)


def upgrade() -> None:
    _remplacer_check_methode(_CHECK_METHODE_0006)

    op.create_table(
        "jetons_liage",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("nonce_hash", sa.Text(), nullable=False),
        sa.Column("hubspot_user_id", sa.Text(), nullable=False),
        sa.Column("email_hubspot", sa.Text(), nullable=True),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consomme_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jetons_liage")),
        sa.UniqueConstraint("nonce_hash", name=op.f("uq_jetons_liage_nonce_hash")),
    )
    op.create_index(op.f("ix_jetons_liage_expire_at"), "jetons_liage", ["expire_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_jetons_liage_expire_at"), table_name="jetons_liage")
    op.drop_table("jetons_liage")

    # Les lignes doivent satisfaire le `CHECK` resserré avant qu'il ne soit reposé : le critère
    # `hubspot_id` reste lisible dans l'audit (`details.critere`).
    op.execute(
        "UPDATE liaisons_compte SET methode = 'rapprochement_email' "
        "WHERE methode = 'rapprochement_hubspot_id'"
    )
    _remplacer_check_methode(_CHECK_METHODE_0001)
