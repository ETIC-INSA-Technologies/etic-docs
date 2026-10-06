"""Familles des types du Lot 2 et intervenant d'un document — MET-04, MET-16.

Revision ID: 0011
Revises: 0010
Create Date: 2026-09-24

Deux changements, portés ensemble parce qu'ils décrivent le même objet — ce qu'un document
est, et pour qui :

1. **Familles élargies** (MET-04, cahier §5.3) : `famille` admet `commercial` et
   `intervenant` en plus de `contractuel`, `tresorerie` et `autre`.
2. **`documents.hubspot_contact_id`** (MET-16, §5.3) : l'intervenant que **désigne** un
   document de la famille `intervenant`, par son identifiant de contact HubSpot — jamais son
   nom, son adresse, sa date de naissance ni son numéro de sécurité sociale (MET-18,
   NFR-05). Indexée : l'explorateur filtre par intervenant (ADM-01, DATA-02).

Cette migration semait aussi six types (PC, NDA, AV, RM, ARM, PT). Depuis la décision du
2026-10-05 (cahier §15.13), aucun type n'est créé d'office : une base où elle a déjà été jouée
garde ses types, une base neuve n'en reçoit aucun.

**Ce que la base ne garantit pas** : qu'un document de la famille `intervenant` — et lui seul —
porte un intervenant. La famille vit sur `types_document`, un `CHECK` ne franchit pas la table,
et un déclencheur pour cela coûterait plus qu'il ne rapporte. L'invariant est applicatif
(`services/documents.py`) ; le `CHECK` posé ici dit seulement qu'un identifiant présent n'est
pas vide.

**`downgrade` avec perte, documentée** : la colonne disparaît, donc les intervenants désignés
avec elle — un RM redeviendrait un document d'étude comme un autre. Un type resté dans une
famille retirée est **rebasculé en `autre`** avant que le `CHECK` resserré ne soit reposé — sans
quoi la contrainte refuserait de se créer et le retour arrière échouerait en laissant la base à
mi-chemin. Sa famille d'origine est alors perdue ; elle se corrige dans l'admin (ADM-03).

`batch_alter_table` pour le `CHECK`, comme `0010` : sans effet propre sur PostgreSQL, seule base
où les migrations sont jouées, le lot s'y réduit à un `DROP CONSTRAINT` puis un `ADD CONSTRAINT`.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


#: Listes figées ici : une migration est un instantané, elle ne suit pas `FAMILLES_DOCUMENT`.
_CHECK_FAMILLE_0011: str = (
    "famille IN ('commercial', 'contractuel', 'intervenant', 'tresorerie', 'autre')"
)
_CHECK_FAMILLE_0001: str = "famille IN ('contractuel', 'tresorerie', 'autre')"

#: Familles retirées par le `downgrade` — les lignes qui y restent basculent en `autre`.
_FAMILLES_RETIREES: tuple[str, ...] = ("commercial", "intervenant")


def _remplacer_check_famille(expression: str) -> None:
    with op.batch_alter_table("types_document") as lot:
        lot.drop_constraint(op.f("ck_types_document_famille"), type_="check")
        lot.create_check_constraint(op.f("ck_types_document_famille"), expression)


def upgrade() -> None:
    # ------------------------------------------------------ types_document (§4.3)
    _remplacer_check_famille(_CHECK_FAMILLE_0011)

    # ------------------------------------------------------------- documents (§4.5)
    # Colonne et `CHECK` dans le même lot : sur PostgreSQL, deux `ALTER TABLE` successifs.
    with op.batch_alter_table("documents") as lot:
        lot.add_column(sa.Column("hubspot_contact_id", sa.Text(), nullable=True))
        lot.create_check_constraint(
            op.f("ck_documents_hubspot_contact_id"),
            "hubspot_contact_id IS NULL OR hubspot_contact_id <> ''",
        )
    op.create_index(op.f("ix_documents_hubspot_contact_id"), "documents", ["hubspot_contact_id"])


def downgrade() -> None:
    # Les documents intervenants perdent l'intervenant qu'ils désignaient : la colonne part,
    # et rien d'autre ne le portait (MET-18 interdit d'en garder le nom).
    op.drop_index(op.f("ix_documents_hubspot_contact_id"), table_name="documents")
    with op.batch_alter_table("documents") as lot:
        lot.drop_constraint(op.f("ck_documents_hubspot_contact_id"), type_="check")
        lot.drop_column("hubspot_contact_id")

    # Un type d'une famille retirée doit rentrer dans le `CHECK` resserré, sinon
    # l'`ADD CONSTRAINT` échoue et le retour arrière s'arrête à mi-chemin. `autre` est la seule
    # famille qui ne préjuge de rien.
    op.execute(
        "UPDATE types_document SET famille = 'autre' WHERE famille IN ("
        + ", ".join(f"'{famille}'" for famille in _FAMILLES_RETIREES)
        + ")"
    )
    _remplacer_check_famille(_CHECK_FAMILLE_0001)
