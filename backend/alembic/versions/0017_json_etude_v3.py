"""JSON d'étude en version 3 : retrait de ce que la v2 gardait pour relire la v1.

Revision ID: 0017
Revises: 0016
Create Date: 2026-10-05

La v2 tolérait encore deux traces de la v1, contraires à la règle du dépôt (pas de code de
compatibilité) : `etude.type_contrat` et `etude.titre` optionnels, parce que les premiers
payloads v1 ne les portaient pas ; et l'horodatage du bloc `sync` nommé `updated_at`, alors qu'il
date la dernière **synchronisation HubSpot** et non la dernière écriture. La v3 rend les deux
champs requis (le titre reste nullable) et renomme l'horodatage `synchronise_le` : deux
changements cassants (MET-07, `DATABASE.md` §8), donc une nouvelle version.

**Aucune valeur n'est inventée.** Le bloc `etude` est détenu par le serveur, qui le réécrit depuis
la ligne `etudes` à **chaque** écriture (`services/etudes_json._appliquer_identite_serveur`) : le
remplir ici depuis `etudes.type_contrat` (`NOT NULL`) et `etudes.titre` (nullable, comme dans le
JSON) pose exactement ce que la prochaine écriture aurait posé. Une valeur déjà présente est
remplacée de même : la base fait foi.

La conversion est un **instantané**, comme celle de `0010` : pure, sans import de `app.*`, testée
par `tests/test_etude_json_migration.py`.

`downgrade` : sans perte. L'horodatage reprend son ancien nom ; `type_contrat` et `titre`
restent, la v2 les acceptant.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Tables décrites ici et non importées des modèles : une migration est un instantané.
_ETUDES = sa.table(
    "etudes",
    sa.column("id", sa.BigInteger),
    sa.column("type_contrat", sa.Text),
    sa.column("titre", sa.Text),
)
_ETUDES_JSON = sa.table(
    "etudes_json",
    sa.column("id", sa.BigInteger),
    sa.column("etude_id", sa.BigInteger),
    sa.column(
        "payload", sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    ),
    sa.column("schema_version", sa.Integer),
)


# --- Conversion des payloads (pure, sans accès base) ------------------------------------


def convertir_v2_vers_v3(
    payload: dict[str, Any], *, type_contrat: str, titre: str | None
) -> dict[str, Any]:
    """JSON d'étude v2 → v3 : identité complétée depuis la ligne `etudes`, horodatage renommé.

    `type_contrat` et `titre` sont ceux de la ligne `etudes` de l'étude : la valeur que le
    serveur réécrit à chaque écriture. Un bloc `etude` ou `sync` qui n'est pas un objet (écriture
    hors API) est laissé tel quel : la relecture le refusera, comme elle l'aurait fait en v2.
    """
    converti = copy.deepcopy(payload)
    converti["schema_version"] = 3

    etude = converti.get("etude")
    if isinstance(etude, dict):
        etude["type_contrat"] = type_contrat
        etude["titre"] = titre

    sync = converti.get("sync")
    if isinstance(sync, dict) and "updated_at" in sync:
        sync["synchronise_le"] = sync.pop("updated_at")
    return converti


def convertir_v3_vers_v2(payload: dict[str, Any], **_identite: Any) -> dict[str, Any]:
    """JSON d'étude v3 → v2, sans perte : la v2 relit `type_contrat` et `titre`, seul
    l'horodatage du bloc `sync` reprend son ancien nom.

    `_identite` : l'identité de la ligne `etudes` que reçoit tout convertisseur
    (`_convertir_payloads`), sans usage ici — le payload v3 la porte déjà."""
    converti = copy.deepcopy(payload)
    converti["schema_version"] = 2

    sync = converti.get("sync")
    if isinstance(sync, dict) and "synchronise_le" in sync:
        sync["updated_at"] = sync.pop("synchronise_le")
    return converti


# --- Migration ---------------------------------------------------------------------------


def _convertir_payloads(version_source: int, convertir: Callable[..., dict[str, Any]]) -> None:
    """Réécrit `payload` **et** `schema_version` de chaque ligne restée en `version_source`.

    Conversion en Python, comme `0010` : quelques centaines d'études, et une transformation que
    Python fait de la même façon sur les deux dialectes. L'écriture, elle, part en un seul
    `executemany`. `convertir` reçoit le payload et l'identité de la ligne `etudes`
    (`type_contrat`, `titre`), signature commune aux deux convertisseurs.
    """
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.select(
            _ETUDES_JSON.c.id, _ETUDES_JSON.c.payload, _ETUDES.c.type_contrat, _ETUDES.c.titre
        )
        .join(_ETUDES, _ETUDES.c.id == _ETUDES_JSON.c.etude_id)
        .where(_ETUDES_JSON.c.schema_version == version_source)
    ).all()
    ecritures: list[dict[str, Any]] = []
    for identifiant, payload, type_contrat, titre in lignes:
        if not isinstance(payload, dict):  # écriture hors API : laissée telle quelle
            continue
        converti = convertir(payload, type_contrat=type_contrat, titre=titre)
        ecritures.append(
            {
                "ligne_id": identifiant,
                "nouveau_payload": converti,
                "nouvelle_version": converti["schema_version"],
            }
        )
    if not ecritures:
        return
    connexion.execute(
        _ETUDES_JSON.update()
        .where(_ETUDES_JSON.c.id == sa.bindparam("ligne_id"))
        .values(
            payload=sa.bindparam("nouveau_payload", type_=_ETUDES_JSON.c.payload.type),
            schema_version=sa.bindparam("nouvelle_version"),
        ),
        ecritures,
    )


def upgrade() -> None:
    _convertir_payloads(2, convertir_v2_vers_v3)


def downgrade() -> None:
    _convertir_payloads(3, convertir_v3_vers_v2)
