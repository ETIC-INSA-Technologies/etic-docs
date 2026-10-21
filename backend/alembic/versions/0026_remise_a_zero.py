"""Remise à zéro de la base, sauf les paramètres, avant les types de référence.

Revision ID: 0026
Revises: 0025
Create Date: 2026-10-19

Décision du 2026-10-19 (cahier §15.19, MET-04 amendée) : au déploiement des **types de
référence**, la production repart d'une base vide. Rien n'y était encore réellement utilisé ni
paramétré, et repartir de zéro évite de convertir des types d'essai en types de référence.

**Effacé** — toutes les tables de données, sauf `parametres` et `alembic_version` :
documents, types, balises et leurs rattachements, études et leurs JSON, analyses de phasage,
incohérences, journal d'audit, liaisons de comptes, sessions de l'admin, jetons de liage et de
dépôt, empreintes anti-rejeu de la carte. Les **fichiers du Drive ne sont pas touchés** : seules
leurs références en base disparaissent. Chacun se reconnecte à l'admin (sessions effacées) et
refait la liaison de la carte (liaisons effacées) ; les études se recréent à l'ouverture de la
carte. Les seize types de référence sont semés ensuite, au démarrage, par `seeds/seed.py`, sur
la table `types_document` vide (après `0027`, qui leur donne leur colonne `nature`).

**Le journal d'audit est vidé.** C'est l'**exception unique** à NFR-04 que tranche §15.19 : le
journal est append-only par les **droits** PostgreSQL (`DATABASE.md` §9) — le rôle de
l'application, `eticdocs_app`, n'a sur `evenements_audit` que `INSERT` et `SELECT` (`REVOKE
UPDATE, DELETE, TRUNCATE` de `0001`). La migration tourne, elle, sous le **rôle propriétaire**
(`eticdocs_owner`, `DATABASE_URL_OWNER`), propriétaire de la table : le `REVOKE` ne le vise pas,
et aucun déclencheur ne protège la table (`DATABASE.md` §2 : aucun déclencheur en base). Le rôle
de l'application garde son absence de droit de suppression : rien n'est accordé ici.

**Comment.** Un seul `TRUNCATE … RESTART IDENTITY` sur PostgreSQL : toutes les tables à la fois,
si bien que leurs clés étrangères mutuelles ne gênent pas, et les identités repartent de 1.
**Sans `CASCADE`** : si une table hors de la liste référençait l'une d'elles, PostgreSQL
refuserait plutôt que de la vider en silence — `parametres` ne peut donc pas partir par ricochet.
Hors PostgreSQL (tests unitaires sur SQLite : la démonstration locale ne passe pas par Alembic),
des `DELETE` dans l'ordre des dépendances.

La liste des tables est **recopiée**, jamais lue dans `app.models` (`DATABASE.md` §8 : une
migration est un instantané) ; `tests/test_natures.py` vérifie qu'elle couvre toutes les tables
des modèles de l'époque, hors `parametres` et la table créée ensuite par `0027`.

`downgrade` : **sans restauration possible** — les lignes effacées ne sont gardées nulle part.
Il ne fait rien et ne lève pas d'erreur, pour que le retour arrière des migrations précédentes
reste jouable (le cycle `upgrade`/`downgrade` de la CI le parcourt).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Tables effacées, dépendantes d'abord (l'ordre sert aux `DELETE` hors PostgreSQL). Toutes les
#: tables de `0025`, sauf `parametres` (gardée, §15.19) et `alembic_version`.
TABLES_EFFACEES: tuple[str, ...] = (
    "types_document_balises",
    "types_document_avenants",
    "balises",
    "documents",
    "types_document",
    "etudes_json",
    "analyses_phasage",
    "incoherences",
    "jetons_depot",
    "etudes",
    "evenements_audit",
    "liaisons_compte",
    "sessions_admin",
    "jetons_liage",
    "empreintes_requetes_carte",
)


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"TRUNCATE TABLE {', '.join(TABLES_EFFACEES)} RESTART IDENTITY")
        return
    for table in TABLES_EFFACEES:
        if table == "documents":
            # Un avenant référence son document d'origine : les avenants partent d'abord.
            op.execute("DELETE FROM documents WHERE document_parent_id IS NOT NULL")
        if table == "etudes":
            # Un bon de commande référence sa convention cadre : les BC partent d'abord.
            op.execute("DELETE FROM etudes WHERE convention_cadre_id IS NOT NULL")
        op.execute(f"DELETE FROM {table}")


def downgrade() -> None:
    """Rien à restaurer : les lignes effacées ne sont gardées nulle part."""
