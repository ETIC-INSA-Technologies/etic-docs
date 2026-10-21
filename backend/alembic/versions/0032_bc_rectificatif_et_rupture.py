"""Natures du BC : BC Rectificatif ajouté, rupture renommée BCR → BC-RUPT.

Revision ID: 0032
Revises: 0031
Create Date: 2026-10-20

Décision de Lino du 2026-10-20 (cahier MET-04 amendée, §15.27) : un BC se modifie par un
**BC Rectificatif** (`BC-RECT`), qui le réécrit en entier, ou par un avenant (`AVBC`) ; la rupture
du BC, `BCR` (« Bon de commande de rupture »), devient `BC-RUPT` (« BC Rupture »). Seize natures.

- `ck_types_document_nature` est remplacé par la liste des seize natures (instantané de
  `core/natures.CODES_NATURE`, contrôlé par `tests/test_natures.py`).
- Le type `BCR`, s'il existe (le seed l'a créé), est **renommé** `BC-RUPT` — code et nature dans
  la même instruction, que `ck_types_document_nature_code` contrôle ligne à ligne. Son libellé ne
  change que s'il est encore celui de départ : un libellé réglé par l'admin est gardé (ADM-03).
  Ses documents, ses liens d'avenant et ses balises le suivent : ils désignent son identifiant.
  Si un type `BC-RUPT` existe déjà (type libre créé à la main), `BCR` perd sa nature et devient
  un type libre ; le seed adopte alors `BC-RUPT`.
- `BC-RECT` n'est **pas** créé ici : le seed le crée au démarrage, avec son lien vers le BC.

Idempotente : rejouée, elle ne trouve plus de type `BCR` de nature `BCR`.

`downgrade` symétrique : `BC-RUPT` reprend le code `BCR` (et son libellé de départ, s'il n'a pas
été changé), et le type `BC-RECT`, que l'ancienne liste ne connaît pas, perd sa nature — il reste,
devenu type libre, avec ses documents.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Instantanés de `core/natures.CODES_NATURE` avant et après (`DATABASE.md` §8) : une migration
#: ne lit jamais `app.core.natures`, qui évolue.
_AVANT: tuple[str, ...] = (
    "PC",
    "NDA",
    "CE",
    "CC",
    "BC",
    "AVCE",
    "AVCC",
    "AVBC",
    "CER",
    "BCR",
    "PVFR",
    "PVF",
    "RM",
    "ARM",
    "RMR",
)
CODES_NATURE: tuple[str, ...] = (
    "PC",
    "NDA",
    "CE",
    "CC",
    "BC",
    "AVCE",
    "AVCC",
    "AVBC",
    "CER",
    "BC-RECT",
    "BC-RUPT",
    "PVFR",
    "PVF",
    "RM",
    "ARM",
    "RMR",
)

_RUPTURE_AVANT = ("BCR", "Bon de commande de rupture")
_RUPTURE_APRES = ("BC-RUPT", "BC Rupture")
_RECTIFICATIF = "BC-RECT"

_TYPES = sa.table(
    "types_document",
    sa.column("id", sa.BigInteger),
    sa.column("code", sa.Text),
    sa.column("libelle", sa.Text),
    sa.column("nature", sa.Text),
)


def _remplacer_check_nature(codes: tuple[str, ...] | None) -> None:
    """Retire le `CHECK` de liste des natures, puis, si `codes` est donné, le repose."""
    with op.batch_alter_table("types_document") as lot:
        if codes is None:
            lot.drop_constraint(op.f("ck_types_document_nature"), type_="check")
        else:
            lot.create_check_constraint(
                op.f("ck_types_document_nature"),
                "nature IN (" + ", ".join(f"'{code}'" for code in codes) + ")",
            )


def _existe(code: str) -> bool:
    connexion = op.get_bind()
    return (
        connexion.execute(sa.select(_TYPES.c.id).where(_TYPES.c.code == code)).first() is not None
    )


def _renommer(ancien: tuple[str, str], nouveau: tuple[str, str]) -> None:
    """Le type de référence `ancien` prend le code, la nature et — s'il n'a pas été changé — le
    libellé de `nouveau` ; si `nouveau` est déjà pris, il perd seulement sa nature."""
    (code_ancien, libelle_ancien), (code_nouveau, libelle_nouveau) = ancien, nouveau
    du_type = (_TYPES.c.code == code_ancien) & (_TYPES.c.nature == code_ancien)
    if _existe(code_nouveau):
        op.execute(_TYPES.update().where(du_type).values(nature=None))
        return
    op.execute(
        _TYPES.update()
        .where(du_type)
        .values(
            code=code_nouveau,
            nature=code_nouveau,
            libelle=sa.case(
                (_TYPES.c.libelle == libelle_ancien, libelle_nouveau),
                else_=_TYPES.c.libelle,
            ),
        )
    )


def upgrade() -> None:
    _remplacer_check_nature(None)
    _renommer(_RUPTURE_AVANT, _RUPTURE_APRES)
    _remplacer_check_nature(CODES_NATURE)


def downgrade() -> None:
    _remplacer_check_nature(None)
    op.execute(_TYPES.update().where(_TYPES.c.nature == _RECTIFICATIF).values(nature=None))
    _renommer(_RUPTURE_APRES, _RUPTURE_AVANT)
    _remplacer_check_nature(_AVANT)
