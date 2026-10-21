"""Codes des natures : `<origine><sorte>` pour les avenants, rectificatifs et ruptures.

Revision ID: 0033
Revises: 0032
Create Date: 2026-10-20

Décision de Lino du 2026-10-20 (cahier MET-04 amendée, §15.29) : un document qui en modifie un
autre prend le code `<origine><sorte>`, quatre lettres sans tiret, la sorte étant `AV`
(avenant), `RE` (rectificatif) ou `RU` (rupture). Huit codes changent, et trois libellés de
départ deviennent des noms entiers :

| Avant | Après | Libellé de départ, s'il change |
|---|---|---|
| AVCE | CEAV | |
| CER | CERU | |
| AVCC | CCAV | « Avenant à la convention cadre » → « Avenant à la convention-cadre » |
| AVBC | BCAV | |
| BC-RECT | BCRE | « BC Rectificatif » → « Bon de commande rectificatif » |
| BC-RUPT | BCRU | « BC Rupture » → « Avenant de rupture du bon de commande » |
| ARM | RMAV | |
| RMR | RMRU | |

- `ck_types_document_nature` est remplacé par la nouvelle liste (instantané de
  `core/natures.CODES_NATURE`, contrôlé par `tests/test_natures.py`).
- Chaque type de référence est **renommé** — code et nature dans la même instruction, que
  `ck_types_document_nature_code` contrôle ligne à ligne. Son libellé ne change que s'il est encore
  celui de départ : un libellé réglé par l'admin est gardé (ADM-03). Ses documents, ses liens
  d'avenant et ses balises le suivent : ils désignent son identifiant. Si le nouveau code est déjà
  pris (type libre créé à la main), l'ancien type perd seulement sa nature ; le seed adopte alors
  le type libre.
- Les noms de fichier déjà donnés et les références déjà imprimées ne changent pas : un document
  produit garde les siens.

Idempotente : rejouée, elle ne trouve plus de type de l'ancienne nature. `downgrade` symétrique.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0033"
down_revision: str | None = "0032"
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
    "BC-RECT",
    "BC-RUPT",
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
    "CEAV",
    "CCAV",
    "BCAV",
    "CERU",
    "BCRE",
    "BCRU",
    "PVFR",
    "PVF",
    "RM",
    "RMAV",
    "RMRU",
)

#: (code, libellé de départ) avant → après.
RENOMMAGES: tuple[tuple[tuple[str, str], tuple[str, str]], ...] = (
    (
        ("AVCE", "Avenant à la convention d'étude"),
        ("CEAV", "Avenant à la convention d'étude"),
    ),
    (
        ("AVCC", "Avenant à la convention cadre"),
        ("CCAV", "Avenant à la convention-cadre"),
    ),
    (("AVBC", "Avenant au bon de commande"), ("BCAV", "Avenant au bon de commande")),
    (
        ("CER", "Avenant de rupture de la convention d'étude"),
        ("CERU", "Avenant de rupture de la convention d'étude"),
    ),
    (("BC-RECT", "BC Rectificatif"), ("BCRE", "Bon de commande rectificatif")),
    (("BC-RUPT", "BC Rupture"), ("BCRU", "Avenant de rupture du bon de commande")),
    (
        ("ARM", "Avenant au récapitulatif de mission"),
        ("RMAV", "Avenant au récapitulatif de mission"),
    ),
    (
        ("RMR", "Avenant de rupture du récapitulatif de mission"),
        ("RMRU", "Avenant de rupture du récapitulatif de mission"),
    ),
)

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
    for ancien, nouveau in RENOMMAGES:
        _renommer(ancien, nouveau)
    _remplacer_check_nature(CODES_NATURE)


def downgrade() -> None:
    _remplacer_check_nature(None)
    for ancien, nouveau in RENOMMAGES:
        _renommer(nouveau, ancien)
    _remplacer_check_nature(_AVANT)
