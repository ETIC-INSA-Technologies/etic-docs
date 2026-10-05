"""Balises : source et format de chaque balise de template.

Revision ID: 0014
Revises: 0013
Create Date: 2026-09-26

`balises` (DATABASE.md §4.4) ne portait que la **définition** d'une balise : sa clé et son
libellé d'aide. La génération du Lot 2 (GEN-02, cahier §5.5) a besoin des deux colonnes que
l'écran de configuration des types de documents édite (ADM-03, §8.3) :

- **`source`** — le chemin de la donnée dans le contexte d'étude ou dans le contexte
  intervenant (`dates.signature`, `phases[1].titre`, `intervenant.nom`). C'est une chaîne :
  la grammaire des chemins vit dans le code (`services/resolution_balises.py`), pas dans la
  base, qui n'a aucun moyen de la vérifier et n'aurait plus qu'à diverger. Le `CHECK` dit
  seulement qu'une source présente n'est pas vide — sans quoi « pas de source » aurait deux
  formes, comme pour `documents.hubspot_contact_id` en `0011`.
- **`format`** — `texte`, `montant`, `date` ou `liste`, la liste close du cahier, redite ici
  par un `CHECK`.

**Ce que deviennent les balises existantes** : elles n'ont ni source ni format, et aucune ne
peut en recevoir un juste — deviner le chemin d'un `{{signataire}}` reviendrait à inventer une
configuration qui finirait imprimée dans une convention. Elles prennent donc `source = NULL`
et `format = 'texte'`, le format qui n'interprète rien. Une balise sans source est une balise
**à configurer** : l'écran des types la signale, et la génération refuse le document en la
nommant (GEN-04) au lieu d'y laisser un `{{…}}`. La colonne reste donc nullable, ce qui est
aussi ce qu'exige une migration jouée sans personne devant l'écran : pas de valeur inventée,
pas de ligne supprimée, pas d'échec sur une base qui porte déjà des balises.

`format` naît avec un `server_default` — c'est lui qui remplit les lignes existantes en une
passe, sans `UPDATE` de reprise —, et le modèle le déclare à l'identique
(`models/balise.py`) : un défaut serveur que le modèle ignore ferait dériver `alembic check`.

`batch_alter_table` pour les deux colonnes et les deux `CHECK`, comme `0011` : sans effet propre
sur PostgreSQL, seule base où les migrations sont jouées, le lot s'y réduit à des `ALTER TABLE`
successifs. Pas de `GRANT` : `ALTER DEFAULT PRIVILEGES` owner→app couvre les colonnes d'une
table existante (DATABASE.md §9).

`downgrade` : les deux colonnes sont supprimées, **avec perte** — les sources et les formats
configurés dans l'admin ne sont portés par rien d'autre, et un retour à `0013` ramène une base
qui ne sait pas ce qu'une balise désigne. Les balises elles-mêmes, clé et description, sont
intactes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Formats de rendu d'une balise (GEN-02) — **instantané**, figé à la date de cette migration
#: (`DATABASE.md` §8) : une migration ne lit jamais `app.core.constants`, qui évolue.
_FORMATS: tuple[str, ...] = ("texte", "montant", "date", "liste")

#: Format des balises existantes, et défaut de toute balise créée sans format : celui qui rend
#: la valeur telle quelle, sans rien interpréter.
_FORMAT_DEFAUT: str = "texte"


def _check_format() -> str:
    return "format IN (" + ", ".join(f"'{format_}'" for format_ in _FORMATS) + ")"


def upgrade() -> None:
    with op.batch_alter_table("balises") as lot:
        lot.add_column(sa.Column("source", sa.Text(), nullable=True))
        lot.add_column(
            sa.Column(
                "format",
                sa.Text(),
                nullable=False,
                server_default=sa.text(f"'{_FORMAT_DEFAUT}'"),
            )
        )
        lot.create_check_constraint(op.f("ck_balises_format"), _check_format())
        lot.create_check_constraint(op.f("ck_balises_source"), "source IS NULL OR source <> ''")


def downgrade() -> None:
    # Les sources et les formats configurés sont perdus : rien d'autre ne les porte, et une
    # base en `0013` ne sait pas ce qu'une balise désigne. Les clés et descriptions restent.
    with op.batch_alter_table("balises") as lot:
        lot.drop_constraint(op.f("ck_balises_source"), type_="check")
        lot.drop_constraint(op.f("ck_balises_format"), type_="check")
        lot.drop_column("format")
        lot.drop_column("source")
