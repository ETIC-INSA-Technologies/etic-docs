"""JSON d'étude en version 2, et les incohérences que crée une correction d'administrateur.

Revision ID: 0010
Revises: 0009
Create Date: 2026-09-23

Deux changements, portés ensemble parce qu'ils servent la même exigence (MET-17, cahier §5.4) :

1. **JSON d'étude v2** (MET-07, §5.4.1) : intervenants de chaque phase avec leur nombre de JEH,
   JEH par intervenant dans les totaux calculés, taux de rétribution de chaque intervenant dans
   le bloc Personnes, `transaction.total_signe_sans_frais`, bloc Phasage — et **retrait du bloc
   `taux`**, les frais de gestion et l'éco-participation étant des montants négociés au cas par
   cas (décision §15.8, amendée le 2026-09-23). Les payloads en version 1 sont convertis **une
   fois**, ici : seul le bloc `taux` est perdu, et il ne portait que des valeurs repliées des
   Paramètres, que la resynchronisation suivante repose en euros dans `transaction`. Après quoi
   plus aucun code ne lit la version 1 (`schemas/etude_json/__init__.py`).
2. **Incohérences** (§5.1.1) : `nature` admet `json_divergent` (un bloc de provenance HubSpot
   corrigé par un administrateur ne correspond plus à la transaction) et `phasage_incoherent`
   (un bloc de provenance phasage qui échoue aux contrôles de cohérence, §5.6).

La conversion est un **instantané**, écrite ici et non importée du paquet `schemas` : le module
de la version 1 n'existe plus, et celui de la version 2 disparaîtra au passage suivant — une
migration qui en dépendrait casserait `alembic upgrade head` sur une base neuve. Elle est pure,
sans accès base, et testée à ce titre (`tests/test_etude_json_migration.py`).

`batch_alter_table` pour le `CHECK` : sans effet propre sur PostgreSQL, seule base où les
migrations sont jouées (la suite de tests crée son schéma SQLite par `create_all`), le lot s'y
réduit à un `DROP CONSTRAINT` puis un `ADD CONSTRAINT`.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Listes figées ici : une migration est un instantané, elle ne suit pas `NATURES_INCOHERENCE`.
_CHECK_NATURE_0010: str = (
    "nature IN ('identifiant_en_double', 'numero_divergent', 'type_contradictoire', "
    "'transaction_introuvable', 'json_divergent', 'phasage_incoherent')"
)
_CHECK_NATURE_0008: str = (
    "nature IN ('identifiant_en_double', 'numero_divergent', 'type_contradictoire', "
    "'transaction_introuvable')"
)
#: Table décrite ici et non importée des modèles : une migration est un instantané du schéma,
#: elle ne suit pas les modèles qui, eux, continuent d'évoluer.
_ETUDES_JSON = sa.table(
    "etudes_json",
    sa.column("id", sa.BigInteger),
    sa.column(
        "payload", sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")
    ),
    sa.column("schema_version", sa.Integer),
)


# --- Conversion des payloads (pure, sans accès base) ------------------------------------


def convertir_v1_vers_v2(payload: dict[str, Any]) -> dict[str, Any]:
    """JSON d'étude v1 → v2 : des ajouts, et le retrait du bloc `taux`.

    Ce que la v2 ajoute (§5.4.1) et que la v1 ne pouvait pas porter : les intervenants d'une
    phase, les JEH par intervenant, le taux de rétribution d'un intervenant, le **total signé
    sans frais** de la transaction et le bloc Phasage. Tous naissent vides — les inventer
    reviendrait à fabriquer une répartition de JEH, un taux contractuel ou un montant signé que
    personne n'a décidés. En particulier, `total_signe_sans_frais` n'est **pas** déduit de
    `montant - frais - éco` : la relation est vérifiée sur le portail, mais la resynchronisation
    suivante lit la propriété elle-même, et un calcul posé ici passerait pour une donnée lue.

    Ce qu'elle retire : le bloc `taux`. Les frais de gestion et l'éco-participation sont des
    **montants** (décision §15.8, amendée le 2026-09-23), portés par `transaction` en euros ;
    un taux ne s'y convertit pas — le pourcentage qu'un montant représente varie d'une étude à
    l'autre sans règle. Les valeurs perdues venaient du repli sur les Paramètres, que la
    resynchronisation suivante repose en euros.

    Les blocs absents du payload (les plus anciens n'ont ni `transaction`, ni `totaux`) le
    restent : le schéma leur donne leur valeur par défaut à la relecture.
    """
    converti = copy.deepcopy(payload)
    converti["schema_version"] = 2

    converti.pop("taux", None)

    transaction = converti.get("transaction")
    if isinstance(transaction, dict):
        transaction.setdefault("total_signe_sans_frais", None)

    for phase in _liste(converti, "phases"):
        phase.setdefault("intervenants", [])

    totaux = converti.get("totaux")
    if isinstance(totaux, dict):
        totaux.setdefault("jeh_par_intervenant", [])

    for intervenant in _intervenants(converti):
        intervenant.setdefault("taux_retribution", None)

    converti.setdefault("phasage", {"analyse_id": None, "applique_le": None, "fichier": None})
    return converti


def convertir_v2_vers_v1(payload: dict[str, Any]) -> dict[str, Any]:
    """JSON d'étude v2 → v1 : retire ce que la v1 ne sait pas relire, repose son bloc `taux`.

    Conversion **avec perte**, et c'est la seule possible : `extra="forbid"` ferait rejeter par
    la v1 toute clé qu'elle ne connaît pas. Un retour arrière perd donc la répartition des JEH,
    les taux de rétribution, l'analyse de phasage appliquée et le total signé sans frais — une
    nouvelle application du phasage et une nouvelle fenêtre de rétribution les rétablissent.

    Le bloc `taux` que la v1 attend revient **vide** : un montant en euros ne se reconvertit pas
    en taux, et le reposer à partir des frais donnerait un pourcentage que personne n'a négocié.
    La resynchronisation suivante le repeuplera depuis les Paramètres, comme avant.
    """
    converti = copy.deepcopy(payload)
    converti["schema_version"] = 1

    converti.setdefault("taux", {"frais_gestion": None, "eco_participation": None})

    transaction = converti.get("transaction")
    if isinstance(transaction, dict):
        transaction.pop("total_signe_sans_frais", None)

    for phase in _liste(converti, "phases"):
        phase.pop("intervenants", None)

    totaux = converti.get("totaux")
    if isinstance(totaux, dict):
        totaux.pop("jeh_par_intervenant", None)

    for intervenant in _intervenants(converti):
        intervenant.pop("taux_retribution", None)

    converti.pop("phasage", None)
    return converti


def _liste(payload: dict[str, Any], cle: str) -> list[dict[str, Any]]:
    """Éléments-objets d'une liste du payload — tolérante à une donnée écrite hors API."""
    valeur = payload.get(cle)
    if not isinstance(valeur, list):
        return []
    return [element for element in valeur if isinstance(element, dict)]


def _intervenants(payload: dict[str, Any]) -> list[dict[str, Any]]:
    personnes = payload.get("personnes")
    return _liste(personnes, "intervenants") if isinstance(personnes, dict) else []


# --- Migration ---------------------------------------------------------------------------


def _remplacer_check_nature(expression: str) -> None:
    with op.batch_alter_table("incoherences") as lot:
        lot.drop_constraint(op.f("ck_incoherences_nature"), type_="check")
        lot.create_check_constraint(op.f("ck_incoherences_nature"), expression)


def _convertir_payloads(version_source: int, convertir: Any) -> None:
    """Réécrit `payload` **et** `schema_version` de chaque ligne restée en `version_source`.

    Ligne à ligne : le volume est celui du nombre d'études (quelques centaines), et un `UPDATE`
    ensembliste en SQL demanderait deux implémentations, une par dialecte, pour une
    transformation que Python fait exactement de la même façon des deux côtés.
    """
    connexion = op.get_bind()
    lignes = connexion.execute(
        sa.select(_ETUDES_JSON.c.id, _ETUDES_JSON.c.payload).where(
            _ETUDES_JSON.c.schema_version == version_source
        )
    ).all()
    for identifiant, payload in lignes:
        if not isinstance(payload, dict):  # écriture hors API : laissée telle quelle
            continue
        converti = convertir(payload)
        connexion.execute(
            _ETUDES_JSON.update()
            .where(_ETUDES_JSON.c.id == identifiant)
            .values(payload=converti, schema_version=converti["schema_version"])
        )


def upgrade() -> None:
    _remplacer_check_nature(_CHECK_NATURE_0010)
    _convertir_payloads(1, convertir_v1_vers_v2)


def downgrade() -> None:
    _convertir_payloads(2, convertir_v2_vers_v1)
    # Les épisodes des natures retirées doivent disparaître avant que le `CHECK` resserré ne
    # soit reposé ; leur détection et leur levée restent dans le journal d'audit.
    op.execute("DELETE FROM incoherences WHERE nature IN ('json_divergent', 'phasage_incoherent')")
    _remplacer_check_nature(_CHECK_NATURE_0008)
