"""Analyse du phasage technique : tables `analyses_phasage` et `jetons_depot`.

Revision ID: 0013
Revises: 0012
Create Date: 2026-09-24

Les deux tables du §5.6 arrivent ensemble parce qu'elles servent le même parcours et qu'aucune
n'a de sens sans l'autre : le lien de dépôt (`jetons_depot`, AUTH-09) ouvre la page qui crée
l'analyse (`analyses_phasage`, PHA-01/PHA-03).

**`analyses_phasage`** (DATABASE.md §4.14) porte l'état persisté d'une analyse : le document PT
analysé, le résultat d'extraction conservé, les écarts constatés avec la transaction (PHA-04),
les contextes complémentaires rédigés par les utilisateurs (PHA-05) et la traçabilité des appels
au fournisseur d'IA (PHA-07). Le PDF, lui, reste sur le Drive (INT-04) : la table n'en garde que
la référence et le nom de fichier.

L'invariant « une seule analyse ouverte par étude » (PHA-03) est tenu par un **index unique
partiel** sur `etude_id`, restreint aux quatre états ouverts. Un index partiel plutôt qu'une
contrainte d'unicité : les états terminaux (`appliquee`, `abandonnee`, `echouee`) doivent
pouvoir s'accumuler sans limite — les analyses closes sont conservées pour la traçabilité
(§9.4). Deux dépôts simultanés se départagent dessus, quel que soit le nombre de workers.

**`jetons_depot`** (DATABASE.md §4.15) est le calque de `jetons_liage` (§4.11) pour AUTH-09 :
nonce haché, étude et membre rattachés, échéance courte, usage unique tranché par un `UPDATE`
conditionnel. Aucune donnée personnelle : ni e-mail, ni nom — la page de dépôt n'affiche aucune
identité et ne sert qu'à recevoir un fichier.

Aucune donnée à reprendre : les deux tables naissent vides, les études existantes n'ayant jamais
eu d'analyse. Le `downgrade` est donc une simple suppression — il ne perd que des analyses
créées après cette migration, ce que la note de `DATABASE.md` §8 signale. Pas de `GRANT` :
`ALTER DEFAULT PRIVILEGES` owner→app couvre les nouvelles tables (DATABASE.md §9).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: États d'une analyse (PHA-03) — instantané, figé à la date de cette migration
#: (`DATABASE.md` §8) : une migration ne lit jamais `app.core.constants`, qui évolue.
_ETATS: tuple[str, ...] = (
    "en_cours",
    "incomplete",
    "en_attente",
    "prete",
    "appliquee",
    "abandonnee",
    "echouee",
)

#: États dans lesquels une analyse est **ouverte** : le prédicat de l'index unique partiel.
_ETATS_OUVERTS: tuple[str, ...] = ("en_cours", "incomplete", "en_attente", "prete")


#: Ces colonnes n'ont **pas** de valeur par défaut côté base : c'est l'application qui les pose
#: (`models/analyse_phasage.py`), et un défaut serveur que le modèle ne déclare pas ferait dériver
#: `alembic check` sans rien apporter — rien n'insère dans cette table hors de l'ORM.


def _liste(valeurs: tuple[str, ...]) -> str:
    return ", ".join(f"'{valeur}'" for valeur in valeurs)


def upgrade() -> None:
    op.create_table(
        "analyses_phasage",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("etude_id", sa.BigInteger(), nullable=False),
        sa.Column("document_id", sa.BigInteger(), nullable=True),
        sa.Column("etat", sa.Text(), nullable=False),
        sa.Column("resultat", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("rapprochement", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("ecarts", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("contextes", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("erreur", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("nom_fichier", sa.Text(), nullable=False),
        sa.Column("membre_id", sa.Text(), nullable=False),
        sa.Column("modele", sa.Text(), nullable=True),
        sa.Column("nb_appels_ia", sa.Integer(), nullable=False),
        sa.Column("consommation_entree", sa.Integer(), nullable=False),
        sa.Column("consommation_sortie", sa.Integer(), nullable=False),
        sa.Column("applique_le", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(f"etat IN ({_liste(_ETATS)})", name=op.f("ck_analyses_phasage_etat")),
        sa.ForeignKeyConstraint(
            ["etude_id"],
            ["etudes.id"],
            name=op.f("fk_analyses_phasage_etude_id_etudes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_analyses_phasage_document_id_documents"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analyses_phasage")),
    )
    op.create_index(op.f("ix_analyses_phasage_etude_id"), "analyses_phasage", ["etude_id"])
    # PHA-03 : une seule analyse ouverte par étude, tenue par la base.
    op.create_index(
        "uq_analyses_phasage_ouverte",
        "analyses_phasage",
        ["etude_id"],
        unique=True,
        postgresql_where=sa.text(f"etat IN ({_liste(_ETATS_OUVERTS)})"),
    )

    op.create_table(
        "jetons_depot",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("nonce_hash", sa.Text(), nullable=False),
        sa.Column("etude_id", sa.BigInteger(), nullable=False),
        sa.Column("membre_id", sa.Text(), nullable=False),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consomme_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["etude_id"],
            ["etudes.id"],
            name=op.f("fk_jetons_depot_etude_id_etudes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jetons_depot")),
        sa.UniqueConstraint("nonce_hash", name=op.f("uq_jetons_depot_nonce_hash")),
    )
    op.create_index(op.f("ix_jetons_depot_etude_id"), "jetons_depot", ["etude_id"])
    op.create_index(op.f("ix_jetons_depot_expire_at"), "jetons_depot", ["expire_at"])


def downgrade() -> None:
    # Les liens de dépôt encore présents désignent des dépôts qui n'auront pas lieu : ils
    # expirent en quelques minutes de toute façon. Les analyses, elles, sont perdues — un
    # retour à `0012` ramène une base qui ne sait pas ce qu'est une analyse de phasage.
    op.drop_index(op.f("ix_jetons_depot_expire_at"), table_name="jetons_depot")
    op.drop_index(op.f("ix_jetons_depot_etude_id"), table_name="jetons_depot")
    op.drop_table("jetons_depot")
    op.drop_index("uq_analyses_phasage_ouverte", table_name="analyses_phasage")
    op.drop_index(op.f("ix_analyses_phasage_etude_id"), table_name="analyses_phasage")
    op.drop_table("analyses_phasage")
