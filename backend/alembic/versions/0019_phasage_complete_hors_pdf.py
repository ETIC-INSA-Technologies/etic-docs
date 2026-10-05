"""Analyse du phasage complétée hors du PDF : ni noms lus, complément et répartition conservés.

Revision ID: 0019
Revises: 0018
Create Date: 2026-10-05

Un phasage réel ne nomme pas ses intervenants, ne donne pas le prix du JEH et planifie ses phases
en semaines (cahier §5.6, amendement du 2026-10-05). Le résultat d'extraction ne porte donc plus
d'intervenants, mais les semaines de chaque phase ; l'analyse complète le reste depuis la
transaction et conserve ce complément, avec la répartition saisie quand il y a plusieurs
intervenants.

- `analyses_phasage.rapprochement` — les noms **lus dans le PDF** face aux identifiants de
  contact — disparaît, et avec lui la seule copie de noms de personnes que la base gardait
  (`DATABASE.md` §10). Il est remplacé par `complement` et `repartition`, tous deux nullables.
- Les résultats déjà conservés sont mis au nouveau schéma, une fois (règle du dépôt : pas de code
  de compatibilité) : intervenants retirés des phases — et avec eux les noms —, semaines posées à
  `null`, manques portant sur les intervenants retirés.
- Une analyse ouverte hors `en_cours` n'a plus de complément : elle passe `en_attente`, sans
  écart ; « revérifier », toujours proposé, la complète sans appel à l'IA (PHA-05).

La conversion est un **instantané**, pure et sans import de `app.*` (`DATABASE.md` §8).

`downgrade` : schéma restauré, **avec perte**. Les noms retirés ne reviennent pas : chaque phase
retrouve une liste d'intervenants vide, que l'ancien code signale comme une répartition absente.
Les semaines sont retirées des résultats et des JSON d'étude, que l'ancien code ne relirait pas
(`extra="forbid"`).
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSONB = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

#: Tables décrites ici et non importées des modèles : une migration est un instantané.
_ANALYSES = sa.table(
    "analyses_phasage",
    sa.column("id", sa.BigInteger),
    sa.column("etat", sa.Text),
    sa.column("resultat", _JSONB),
    sa.column("ecarts", _JSONB),
    sa.column("erreur", _JSONB),
)
_ETUDES_JSON = sa.table(
    "etudes_json",
    sa.column("id", sa.BigInteger),
    sa.column("payload", _JSONB),
)

#: États ouverts qu'un contrôle a déjà jugés, au 2026-10-05 (`en_cours` en est exclu : sa
#: tâche de fond conclura avec le nouveau code).
_ETATS_JUGES = ("incomplete", "en_attente", "prete")

_SEMAINES = ("semaine_debut", "semaine_fin")
_MANQUE_INTERVENANT = re.compile(r"^phases\[\d+\]\.intervenants\b")


# --- Conversions (pures, sans accès base) -------------------------------------------------


def resultat_sans_intervenants(resultat: dict[str, Any]) -> dict[str, Any]:
    """Résultat d'extraction au schéma du 2026-10-05 : ni intervenant, semaines à `null`.

    Un bloc qui n'a pas la forme attendue (écriture hors API) est laissé tel quel : la relecture
    le refusera, comme elle l'aurait fait avant.
    """
    converti = copy.deepcopy(resultat)
    for phase in converti.get("phases") or []:
        if isinstance(phase, dict):
            phase.pop("intervenants", None)
            for semaine in _SEMAINES:
                phase.setdefault(semaine, None)
    manques = converti.get("manques")
    if isinstance(manques, list):
        converti["manques"] = [
            manque
            for manque in manques
            if not (
                isinstance(manque, dict) and _MANQUE_INTERVENANT.match(str(manque.get("champ", "")))
            )
        ]
    return converti


def resultat_avec_intervenants_vides(resultat: dict[str, Any]) -> dict[str, Any]:
    """Résultat d'extraction au schéma antérieur : semaines retirées, intervenants vides."""
    converti = copy.deepcopy(resultat)
    for phase in converti.get("phases") or []:
        if isinstance(phase, dict):
            for semaine in _SEMAINES:
                phase.pop(semaine, None)
            phase.setdefault("intervenants", [])
    return converti


def payload_sans_semaines(payload: dict[str, Any]) -> dict[str, Any]:
    """JSON d'étude sans les semaines de ses phases, pour un code qui ne les connaît pas."""
    converti = copy.deepcopy(payload)
    for phase in converti.get("phases") or []:
        if isinstance(phase, dict):
            for semaine in _SEMAINES:
                phase.pop(semaine, None)
    return converti


# --- Migration ----------------------------------------------------------------------------


def _reecrire(
    table: sa.TableClause, colonne: str, convertir: Callable[[dict[str, Any]], dict[str, Any]]
) -> None:
    """Réécrit une colonne JSON ligne par ligne, en un seul `executemany` (comme `0017`)."""
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.select(table.c.id, table.c[colonne]).where(table.c[colonne].is_not(None))
    ).all()
    ecritures = [
        {"ligne_id": identifiant, "valeur": convertir(valeur)}
        for identifiant, valeur in lignes
        if isinstance(valeur, dict)
    ]
    if ecritures:
        connexion.execute(
            table.update()
            .where(table.c.id == sa.bindparam("ligne_id"))
            .values({colonne: sa.bindparam("valeur", type_=table.c[colonne].type)}),
            ecritures,
        )


def upgrade() -> None:
    op.add_column("analyses_phasage", sa.Column("complement", _JSONB, nullable=True))
    op.add_column("analyses_phasage", sa.Column("repartition", _JSONB, nullable=True))
    _reecrire(_ANALYSES, "resultat", resultat_sans_intervenants)
    op.execute(
        _ANALYSES.update()
        .where(_ANALYSES.c.etat.in_(_ETATS_JUGES))
        .values(etat="en_attente", ecarts=[], erreur=None)
    )
    op.drop_column("analyses_phasage", "rapprochement")


def downgrade() -> None:
    op.add_column(
        "analyses_phasage",
        sa.Column("rapprochement", _JSONB, nullable=False, server_default=sa.text("'[]'")),
    )
    op.alter_column("analyses_phasage", "rapprochement", server_default=None)
    _reecrire(_ANALYSES, "resultat", resultat_avec_intervenants_vides)
    _reecrire(_ETUDES_JSON, "payload", payload_sans_semaines)
    op.drop_column("analyses_phasage", "repartition")
    op.drop_column("analyses_phasage", "complement")
