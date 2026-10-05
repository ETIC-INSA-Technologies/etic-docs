"""JSON d'étude en version 4 : bloc `sync` facultatif, sans provenance.

Revision ID: 0020
Revises: 0019
Create Date: 2026-10-06

La v3 rendait le bloc `sync` obligatoire. Un JSON créé par l'admin avant toute synchronisation
HubSpot portait donc `source = "admin"` et la date de sa création — une fausse date de
synchronisation, qui le faisait paraître frais. En v4, le bloc est **absent tant qu'aucune
synchronisation n'a eu lieu** ; seule une lecture de HubSpot le pose, si bien que `source` n'a
plus qu'une valeur et disparaît (bloc = `{"synchronise_le": …}`). Retirer un champ d'un bloc en
`extra="forbid"` est un changement cassant (MET-07, `DATABASE.md` §8) : nouvelle version.

- `payload` : `sync.source` retiré ; un bloc `source = "admin"` est retiré **en entier**, et la
  ligne voit sa `sync_at` passer à `NULL`.
- Colonnes : `CHECK ck_etudes_json_sync_source` et `sync_source` supprimés, `sync_at` nullable.

La conversion est un **instantané**, comme celles de `0010` et `0017` : pure, sans import de
`app.*`, testée par `tests/test_etude_json_migration.py`.

`downgrade` : sans perte pour un JSON synchronisé (`source = "hubspot"` rétabli). Un JSON sans
bloc retrouve `{"synchronise_le": <created_at>, "source": "admin"}`, `sync_at = created_at` et
`sync_source = 'admin'` : la date que la v3 posait à sa création, à ceci près qu'une ligne créée
autrement que par l'admin (application de phasage, par exemple) reprend elle aussi cette forme.

`batch_alter_table` pour les colonnes et le `CHECK`, comme `0014` : sans effet propre sur
PostgreSQL, il permet de rejouer la migration sur SQLite.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0020"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_JSONB = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

#: Table décrite ici et non importée des modèles : une migration est un instantané.
_ETUDES_JSON = sa.table(
    "etudes_json",
    sa.column("id", sa.BigInteger),
    sa.column("payload", _JSONB),
    sa.column("schema_version", sa.Integer),
    sa.column("sync_source", sa.Text),
    sa.column("sync_at", sa.DateTime(timezone=True)),
    sa.column("created_at", sa.DateTime(timezone=True)),
)

_CHECK_SYNC_SOURCE = "sync_source IN ('hubspot', 'admin')"


# --- Conversion des payloads (pure, sans accès base) ------------------------------------


def convertir_v3_vers_v4(payload: dict[str, Any]) -> dict[str, Any]:
    """JSON d'étude v3 → v4 : `sync.source` retiré, bloc entier retiré s'il venait de l'admin.

    Un bloc `sync` qui n'est pas un objet (écriture hors API) est laissé tel quel : la relecture
    le refusera, comme elle l'aurait fait en v3.
    """
    converti = copy.deepcopy(payload)
    converti["schema_version"] = 4

    sync = converti.get("sync")
    if isinstance(sync, dict) and sync.pop("source", None) == "admin":
        del converti["sync"]
    return converti


def convertir_v4_vers_v3(payload: dict[str, Any], *, cree_le: str) -> dict[str, Any]:
    """JSON d'étude v4 → v3 : `source = "hubspot"` rétabli, ou bloc admin daté de `cree_le`.

    `cree_le` : `created_at` de la ligne en ISO 8601 UTC, la date que la v3 posait à un JSON
    créé avant toute synchronisation. Un bloc nul est traité comme absent.
    """
    converti = copy.deepcopy(payload)
    converti["schema_version"] = 3

    sync = converti.get("sync")
    if isinstance(sync, dict):
        sync["source"] = "hubspot"
    elif sync is None:
        converti["sync"] = {"synchronise_le": cree_le, "source": "admin"}
    return converti


def _iso_utc(horodatage: datetime) -> str:
    """ISO 8601 en UTC : PostgreSQL rend l'heure dans le fuseau de la session, SQLite naïve."""
    if horodatage.tzinfo is None:
        horodatage = horodatage.replace(tzinfo=UTC)
    return horodatage.astimezone(UTC).isoformat()


# --- Migration ---------------------------------------------------------------------------


def _lignes(version: int) -> list[sa.Row[Any]]:
    """Lignes de `etudes_json` restées en `version`, avec ce que la conversion lit."""
    return (
        op.get_bind()
        .execute(
            sa.select(
                _ETUDES_JSON.c.id,
                _ETUDES_JSON.c.payload,
                _ETUDES_JSON.c.sync_at,
                _ETUDES_JSON.c.created_at,
            ).where(_ETUDES_JSON.c.schema_version == version)
        )
        .all()
    )


def _reecrire(ecritures: list[dict[str, Any]], *, avec_source: bool) -> None:
    """Réécrit `payload`, `schema_version`, `sync_at` (et `sync_source`) en un `executemany`."""
    if not ecritures:
        return
    valeurs: dict[str, Any] = {
        "payload": sa.bindparam("nouveau_payload", type_=_JSONB),
        "schema_version": sa.bindparam("nouvelle_version"),
        "sync_at": sa.bindparam("nouvelle_sync_at", type_=sa.DateTime(timezone=True)),
    }
    if avec_source:
        valeurs["sync_source"] = sa.bindparam("nouvelle_source")
    op.get_bind().execute(
        _ETUDES_JSON.update()
        .where(_ETUDES_JSON.c.id == sa.bindparam("ligne_id"))
        .values(**valeurs),
        ecritures,
    )


def upgrade() -> None:
    with op.batch_alter_table("etudes_json") as lot:
        lot.alter_column("sync_at", existing_type=sa.DateTime(timezone=True), nullable=True)

    ecritures: list[dict[str, Any]] = []
    for identifiant, payload, sync_at, _cree_le in _lignes(3):
        if not isinstance(payload, dict):  # écriture hors API : laissée telle quelle
            continue
        converti = convertir_v3_vers_v4(payload)
        ecritures.append(
            {
                "ligne_id": identifiant,
                "nouveau_payload": converti,
                "nouvelle_version": converti["schema_version"],
                "nouvelle_sync_at": sync_at if "sync" in converti else None,
            }
        )
    _reecrire(ecritures, avec_source=False)

    with op.batch_alter_table("etudes_json") as lot:
        lot.drop_constraint(op.f("ck_etudes_json_sync_source"), type_="check")
        lot.drop_column("sync_source")


def downgrade() -> None:
    with op.batch_alter_table("etudes_json") as lot:
        lot.add_column(sa.Column("sync_source", sa.Text(), nullable=True))

    ecritures: list[dict[str, Any]] = []
    for identifiant, payload, sync_at, cree_le in _lignes(4):
        if not isinstance(payload, dict):  # écriture hors API : laissée telle quelle
            continue
        converti = convertir_v4_vers_v3(payload, cree_le=_iso_utc(cree_le))
        synchronise = isinstance(payload.get("sync"), dict)
        ecritures.append(
            {
                "ligne_id": identifiant,
                "nouveau_payload": converti,
                "nouvelle_version": converti["schema_version"],
                "nouvelle_sync_at": sync_at if synchronise and sync_at is not None else cree_le,
                "nouvelle_source": "hubspot" if synchronise else "admin",
            }
        )
    _reecrire(ecritures, avec_source=True)

    with op.batch_alter_table("etudes_json") as lot:
        lot.alter_column("sync_source", existing_type=sa.Text(), nullable=False)
        lot.alter_column("sync_at", existing_type=sa.DateTime(timezone=True), nullable=False)
        lot.create_check_constraint(op.f("ck_etudes_json_sync_source"), _CHECK_SYNC_SOURCE)
