"""Phasage technique hors des documents : l'analyse désigne elle-même son PDF.

Revision ID: 0021
Revises: 0020
Create Date: 2026-10-05

Décision du 2026-10-05 (cahier §15.11) : le phasage technique n'est pas un document d'étude.
Les intervenants l'écrivent et le donnent à ETIC Docs pour compléter l'étude ; ETIC Docs ne le
génère jamais. Il sort donc du référentiel des types (`PT`) et de la table `documents` : le PDF
déposé reste dans le dossier Drive de l'étude, et c'est `analyses_phasage.drive_file_id` qui le
désigne, à la place de `document_id`. Le nom du fichier y était déjà (`nom_fichier`).

Dans cet ordre, pour ne rien perdre de ce qui sert encore :

1. `analyses_phasage.drive_file_id` est ajoutée et recopiée depuis le document référencé ;
2. les documents de type `PT` sont supprimés — **orphelins compris** (sans analyse) : ETIC
   Docs cesse de les suivre, les fichiers restent sur le Drive ;
3. le type `PT` est supprimé (ses balises éventuelles suivent, `ON DELETE CASCADE`) ;
4. `document_id` et sa clé étrangère sont supprimés.

**Tolère l'absence de `PT`** : une base neuve n'a plus ce type (les migrations de données
`0002`/`0011` ont cessé de l'insérer), et n'a de toute façon aucun document. Chaque
étape est un `UPDATE`/`DELETE` ensembliste, qui ne fait rien quand il n'y a rien.

`downgrade` : rétablit `document_id` et un document `PT` par fichier encore désigné par une
analyse — type `PT` recréé s'il manque, avec les valeurs de `0011`. **Pertes** : les documents
`PT` orphelins supprimés à l'aller ne reviennent pas (leurs fichiers sont sur le Drive), et les
documents recréés prennent le statut `brouillon`, l'origine `importe` et la date du retour, non
celles d'origine. `drive_file_id` est supprimée.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantané du type supprimé, tel que `0011` le posait (`DATABASE.md` §8 : une migration
#: n'importe pas `app.*`).
_CODE_PT = "PT"
_TYPE_PT = {
    "code": _CODE_PT,
    "libelle": "Phasage technique",
    "famille": "autre",
    "role_destinataire": "intervenant",
    "actif": True,
}
#: Statut donné aux documents recréés au `downgrade` : le premier de la machine à états.
_STATUT_RECREE = "brouillon"

_FK_DOCUMENT = "fk_analyses_phasage_document_id_documents"

#: Identifiants des types `PT` — aucun sur une base qui ne l'a jamais eu.
_TYPES_PT = "SELECT id FROM types_document WHERE code = :code"


def upgrade() -> None:
    op.add_column("analyses_phasage", sa.Column("drive_file_id", sa.Text(), nullable=True))
    op.execute(
        sa.text(
            "UPDATE analyses_phasage AS a SET drive_file_id = d.drive_file_id "
            "FROM documents AS d WHERE d.id = a.document_id"
        )
    )
    op.execute(
        sa.text(f"DELETE FROM documents WHERE type_document_id IN ({_TYPES_PT})").bindparams(
            code=_CODE_PT
        )
    )
    op.execute(sa.text("DELETE FROM types_document WHERE code = :code").bindparams(code=_CODE_PT))
    op.drop_constraint(op.f(_FK_DOCUMENT), "analyses_phasage", type_="foreignkey")
    op.drop_column("analyses_phasage", "document_id")


def downgrade() -> None:
    op.add_column("analyses_phasage", sa.Column("document_id", sa.BigInteger(), nullable=True))
    op.create_foreign_key(
        op.f(_FK_DOCUMENT),
        "analyses_phasage",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.execute(
        sa.text(
            "INSERT INTO types_document (code, libelle, famille, role_destinataire, actif) "
            "SELECT :code, :libelle, :famille, :role_destinataire, :actif "
            "WHERE NOT EXISTS (SELECT 1 FROM types_document WHERE code = :code)"
        ).bindparams(**_TYPE_PT)
    )
    # Un document par fichier : `documents.drive_file_id` est unique, et une analyse reprise
    # de zéro sur le même fichier n'existe pas — `DISTINCT ON` le garantit quand même.
    op.execute(
        sa.text(
            "INSERT INTO documents (etude_id, type_document_id, drive_file_id, nom_fichier, "
            "statut) "
            "SELECT DISTINCT ON (a.drive_file_id) a.etude_id, t.id, a.drive_file_id, "
            "a.nom_fichier, :statut "
            "FROM analyses_phasage AS a CROSS JOIN types_document AS t "
            "WHERE t.code = :code AND a.drive_file_id IS NOT NULL "
            "AND NOT EXISTS (SELECT 1 FROM documents AS d WHERE d.drive_file_id = a.drive_file_id) "
            "ORDER BY a.drive_file_id, a.id"
        ).bindparams(code=_CODE_PT, statut=_STATUT_RECREE)
    )
    op.execute(
        sa.text(
            "UPDATE analyses_phasage AS a SET document_id = d.id "
            "FROM documents AS d WHERE d.drive_file_id = a.drive_file_id"
        )
    )
    op.drop_column("analyses_phasage", "drive_file_id")
