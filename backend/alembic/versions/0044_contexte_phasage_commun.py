"""Un seul contexte complémentaire par étude ; seul le prompt système se règle (§15.42).

Revision ID: 0044
Revises: 0043
Create Date: 2026-11-02

`analyses_phasage.contextes` (liste `[{"texte", "membre_id", "ajoute_le"}]`, un ajout par
dépôt ou « compléter ») devient `analyses_phasage.contexte` (texte, `NULL` sans contexte) :
le contexte commun de l'étude, que chaque analyse réécrit. Les textes d'une analyse existante
sont réunis dans l'ordre, séparés d'une ligne vide — rien de ce qui a été écrit n'est perdu,
et le texte réuni peut dépasser les 4000 caractères admis : l'écran le pré-remplit tel quel, et
il se raccourcit avant le prochain envoi.

Les réglages des trois prompts qui ne se règlent plus (`ia.prompt.phasage.analyse`,
`.introduction_contextes`, `.introduction_fiche_precedente`) sont supprimés : plus rien ne les
lit, et le journal d'audit garde leur texte (`parametre.modification`). Chaque suppression est
journalisée au niveau `WARNING`.

`downgrade` : rétablit `contextes`, avec le contexte comme seule entrée (membre du dépôt,
date de dernière modification de l'analyse) ; les réglages supprimés ne reviennent pas.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0044"
down_revision: str | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

_CLES_RETIREES: tuple[str, ...] = (
    "ia.prompt.phasage.analyse",
    "ia.prompt.phasage.introduction_contextes",
    "ia.prompt.phasage.introduction_fiche_precedente",
)

_PARAMETRES = sa.table("parametres", sa.column("cle", sa.Text))


def _analyses(*colonnes: sa.Column) -> sa.TableClause:
    return sa.table("analyses_phasage", sa.column("id", sa.BigInteger), *colonnes)


def contexte_reuni(contextes: object) -> str | None:
    """Les textes d'une liste `contextes`, dans l'ordre, séparés d'une ligne vide — ou `None`."""
    if not isinstance(contextes, list):
        return None
    textes = [
        str(entree["texte"]).strip()
        for entree in contextes
        if isinstance(entree, dict) and str(entree.get("texte") or "").strip()
    ]
    return "\n\n".join(textes) or None


def upgrade() -> None:
    connexion = op.get_bind()
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.add_column(sa.Column("contexte", sa.Text(), nullable=True))

    analyses = _analyses(sa.column("contextes", sa.JSON), sa.column("contexte", sa.Text))
    for ligne in connexion.execute(sa.select(analyses.c.id, analyses.c.contextes)).all():
        contexte = contexte_reuni(ligne.contextes)
        if contexte is not None:
            connexion.execute(
                sa.update(analyses).where(analyses.c.id == ligne.id).values(contexte=contexte)
            )

    with op.batch_alter_table("analyses_phasage") as lot:
        lot.drop_column("contextes")

    retirees = connexion.execute(
        sa.select(_PARAMETRES.c.cle).where(_PARAMETRES.c.cle.in_(_CLES_RETIREES))
    ).scalars()
    for cle in retirees:
        logger.warning("réglage de prompt IA supprimé, il ne se règle plus : %s", cle)
    connexion.execute(sa.delete(_PARAMETRES).where(_PARAMETRES.c.cle.in_(_CLES_RETIREES)))


def downgrade() -> None:
    connexion = op.get_bind()
    with op.batch_alter_table("analyses_phasage") as lot:
        lot.add_column(
            sa.Column(
                "contextes",
                postgresql.JSONB(astext_type=sa.Text()),
                nullable=False,
                server_default="[]",
            )
        )

    analyses = _analyses(
        sa.column("contextes", sa.JSON),
        sa.column("contexte", sa.Text),
        sa.column("membre_id", sa.Text),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    lignes = connexion.execute(
        sa.select(
            analyses.c.id, analyses.c.contexte, analyses.c.membre_id, analyses.c.updated_at
        ).where(analyses.c.contexte.is_not(None))
    ).all()
    for ligne in lignes:
        entree = {
            "texte": ligne.contexte,
            "membre_id": ligne.membre_id,
            "ajoute_le": ligne.updated_at.isoformat(),
        }
        connexion.execute(
            sa.update(analyses).where(analyses.c.id == ligne.id).values(contextes=[entree])
        )

    with op.batch_alter_table("analyses_phasage") as lot:
        lot.alter_column("contextes", server_default=None)
        lot.drop_column("contexte")
