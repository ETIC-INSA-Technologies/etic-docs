"""`documents.numero_intervenant` : le numéro d'intervenant que porte un RM (§15.29).

Revision ID: 0034
Revises: 0033
Create Date: 2026-10-20

Décision de Lino du 2026-10-20 (cahier §15.29) : le numéro d'un intervenant est le **rang du
premier RM** qu'il reçoit dans l'étude, figé ensuite. Il est porté par le RM et repris par les RM
suivants de la même personne (`services/nommage.py`) ; il sert à la référence du RM et de ses
avenants (`3732/CE/RM2/AV1`) et à leur nom de fichier.

- Colonne entière nullable, avec un `CHECK` qui la veut positive.
- **Reprise** des RM existants (documents d'un type de nature `RM`, avec un intervenant), étude
  par étude : les intervenants sont numérotés dans l'ordre de leur premier RM (`created_at`,
  puis `id`), et chaque RM reçoit le numéro de son intervenant. Seuls les RM encore sans numéro
  sont touchés : rejouée, la reprise ne change rien.

`downgrade` : la colonne part, et avec elle les numéros.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Nature du RM, recopiée (`DATABASE.md` §8) : une migration ne lit jamais `app.core.natures`.
_NATURE_RM = "RM"

_DOCUMENTS = sa.table(
    "documents",
    sa.column("id", sa.BigInteger),
    sa.column("etude_id", sa.BigInteger),
    sa.column("type_document_id", sa.BigInteger),
    sa.column("hubspot_contact_id", sa.Text),
    sa.column("created_at", sa.DateTime),
    sa.column("numero_intervenant", sa.Integer),
)
_TYPES = sa.table("types_document", sa.column("id", sa.BigInteger), sa.column("nature", sa.Text))


def _reprendre_les_rm() -> None:
    """Numérote les intervenants de chaque étude dans l'ordre de leur premier RM."""
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.select(
            _DOCUMENTS.c.id,
            _DOCUMENTS.c.etude_id,
            _DOCUMENTS.c.hubspot_contact_id,
            _DOCUMENTS.c.numero_intervenant,
        )
        .select_from(_DOCUMENTS.join(_TYPES, _TYPES.c.id == _DOCUMENTS.c.type_document_id))
        .where(_TYPES.c.nature == _NATURE_RM, _DOCUMENTS.c.hubspot_contact_id.is_not(None))
        .order_by(_DOCUMENTS.c.etude_id, _DOCUMENTS.c.created_at, _DOCUMENTS.c.id)
    ).all()
    numeros: dict[int, dict[str, int]] = {}
    for _, etude_id, contact, numero in lignes:
        if numero is not None:
            numeros.setdefault(etude_id, {}).setdefault(contact, numero)
    for document_id, etude_id, contact, numero in lignes:
        if numero is not None:
            continue
        de_l_etude = numeros.setdefault(etude_id, {})
        if contact not in de_l_etude:
            de_l_etude[contact] = max(de_l_etude.values(), default=0) + 1
        connexion.execute(
            _DOCUMENTS.update()
            .where(_DOCUMENTS.c.id == document_id)
            .values(numero_intervenant=de_l_etude[contact])
        )


def upgrade() -> None:
    with op.batch_alter_table("documents") as lot:
        lot.add_column(sa.Column("numero_intervenant", sa.Integer(), nullable=True))
        lot.create_check_constraint(
            op.f("ck_documents_numero_intervenant"),
            "numero_intervenant IS NULL OR numero_intervenant >= 1",
        )
    _reprendre_les_rm()


def downgrade() -> None:
    with op.batch_alter_table("documents") as lot:
        lot.drop_constraint(op.f("ck_documents_numero_intervenant"), type_="check")
        lot.drop_column("numero_intervenant")
