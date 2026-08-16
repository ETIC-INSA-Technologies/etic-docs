"""Seed du référentiel des types de documents (MET-04, MET-05).

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-15

Migration de **données** : les six types de `DATABASE.md` §7 doivent exister dès
l'initialisation. `template_drive_file_id` reste nul — l'association d'un template se fait
dans l'admin (ADM-03) ; les balises ne sont pas seedées.

**Create-only et idempotente** : seuls les codes absents sont insérés. Un redéploiement,
un `alembic upgrade head` rejoué ou l'appel du script de seed (`seeds/seed.py`) n'écrase
donc **jamais** ce qu'un administrateur a modifié (libellé, famille, rôle destinataire,
template, désactivation). C'est la raison d'être de `appliquer_types_document()` : le seed
au démarrage du conteneur réutilise cette fonction plutôt que de dupliquer la liste.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from alembic import context, op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


#: Référentiel initial — copie exacte de `DATABASE.md` §7 (MET-04, MET-05).
#: CE/CC/BC → « Signataire » ; FA/FI/FS → « payeur ».
TYPES_DOCUMENT_INITIAUX: tuple[dict[str, object], ...] = (
    {
        "code": "CE",
        "libelle": "Convention d'étude",
        "famille": "contractuel",
        "role_destinataire": "signataire",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "CC",
        "libelle": "Convention cadre",
        "famille": "contractuel",
        "role_destinataire": "signataire",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "BC",
        "libelle": "Bon de commande",
        "famille": "contractuel",
        "role_destinataire": "signataire",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "FA",
        "libelle": "Facture d'acompte",
        "famille": "tresorerie",
        "role_destinataire": "payeur",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "FI",
        "libelle": "Facture intermédiaire",
        "famille": "tresorerie",
        "role_destinataire": "payeur",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "FS",
        "libelle": "Facture de solde",
        "famille": "tresorerie",
        "role_destinataire": "payeur",
        "template_drive_file_id": None,
        "actif": True,
    },
)


#: Colonnes alimentées par le seed, dans l'ordre. `id`, `created_at` et `updated_at` sont laissés
#: à leurs valeurs par défaut (identity, `now()`).
_COLONNES_SEED: tuple[str, ...] = (
    "code",
    "libelle",
    "famille",
    "role_destinataire",
    "template_drive_file_id",
    "actif",
)


def _table_types_document() -> sa.TableClause:
    """Vue allégée de `types_document`, figée à la date de cette migration.

    Une migration ne référence jamais les modèles ORM : ils suivent le code, alors qu'une
    migration doit rester rejouable telle quelle sur une base neuve, des années plus tard.
    """
    return sa.table(
        "types_document",
        sa.column("id", sa.BigInteger),
        sa.column("code", sa.Text),
        sa.column("libelle", sa.Text),
        sa.column("famille", sa.Text),
        sa.column("role_destinataire", sa.Text),
        sa.column("template_drive_file_id", sa.Text),
        sa.column("actif", sa.Boolean),
    )


def appliquer_types_document(connexion: Connection) -> list[str]:
    """Insère les types de documents manquants et rend la liste des codes créés.

    Idempotente et *create-only* : une ligne existante n'est **jamais** modifiée, même si
    elle diverge du référentiel initial — un administrateur a pu la renommer ou la
    désactiver légitimement (ADM-03).

    Réutilisée par `seeds/seed.py` : le seed au démarrage du conteneur et la migration
    initiale appliquent ainsi rigoureusement les mêmes données.
    """
    types_document = _table_types_document()

    codes_existants = set(connexion.scalars(sa.select(types_document.c.code)).all())
    manquants = [
        dict(ligne) for ligne in TYPES_DOCUMENT_INITIAUX if ligne["code"] not in codes_existants
    ]
    if not manquants:
        return []

    # `created_at` / `updated_at` sont laissés à leur valeur par défaut (`now()`), et `id`
    # à l'identity de la table.
    connexion.execute(sa.insert(types_document), manquants)
    return [str(ligne["code"]) for ligne in manquants]


def _suppression_si_intacte(ligne: Mapping[str, object]) -> sa.Delete:
    """`DELETE` d'un type seedé, **à la condition qu'il n'ait pas été touché ni référencé**."""
    types_document = _table_types_document()
    documents = sa.table("documents", sa.column("type_document_id", sa.BigInteger))
    balises = sa.table("balises", sa.column("type_document_id", sa.BigInteger))
    return sa.delete(types_document).where(
        types_document.c.code == ligne["code"],
        types_document.c.libelle == ligne["libelle"],
        types_document.c.famille == ligne["famille"],
        types_document.c.role_destinataire == ligne["role_destinataire"],
        types_document.c.template_drive_file_id.is_(None),
        types_document.c.actif.is_(True),
        ~sa.exists().where(documents.c.type_document_id == types_document.c.id),
        ~sa.exists().where(balises.c.type_document_id == types_document.c.id),
    )


def retirer_types_document_intacts(connexion: Connection) -> list[str]:
    """Supprime les types seedés **restés strictement identiques au seed**.

    Un type modifié par un administrateur, ou déjà référencé par un document ou une
    balise, est conservé : `downgrade` est donc réversible sans jamais détruire du
    travail. Les types référencés seraient de toute façon protégés par le
    `ON DELETE RESTRICT` de `documents`.
    """
    retires: list[str] = []
    for ligne in TYPES_DOCUMENT_INITIAUX:
        resultat = connexion.execute(_suppression_si_intacte(ligne))
        if resultat.rowcount:
            retires.append(str(ligne["code"]))
    return retires


# --------------------------------------------------------------------------------------------
# Mode hors-ligne (`alembic upgrade head --sql`)
# --------------------------------------------------------------------------------------------
# Générer le script SQL d'un déploiement est un usage réel ici : `CAHIER_DES_CHARGES.md` §10.1
# place la base sur l'instance PostgreSQL **existante** du VPS, où c'est un exploitant — pas le
# conteneur — qui peut avoir à appliquer les migrations.
#
# Le mode hors-ligne n'a aucune connexion : impossible de lire les codes déjà présents. Le
# contrat *create-only* est donc porté par le SQL lui-même (`INSERT … SELECT … WHERE NOT
# EXISTS`), et non par un aller-retour Python. Même sémantique, même résultat — un script
# rejouable qui n'écrase jamais ce qu'un administrateur a modifié (ADM-03).


def _insertion_si_absente(ligne: Mapping[str, object]) -> sa.Insert:
    """`INSERT … SELECT … WHERE NOT EXISTS` — équivalent SQL de `appliquer_types_document`."""
    types_document = _table_types_document()
    valeurs = sa.select(
        *[
            sa.literal(ligne[colonne]) if ligne[colonne] is not None else sa.null()
            for colonne in _COLONNES_SEED
        ]
    ).where(~sa.exists().where(types_document.c.code == ligne["code"]))
    return types_document.insert().from_select(list(_COLONNES_SEED), valeurs)


def upgrade() -> None:
    if context.is_offline_mode():
        for ligne in TYPES_DOCUMENT_INITIAUX:
            op.execute(_insertion_si_absente(ligne))
        return
    appliquer_types_document(op.get_bind())


def downgrade() -> None:
    if context.is_offline_mode():
        for ligne in TYPES_DOCUMENT_INITIAUX:
            op.execute(_suppression_si_intacte(ligne))
        return
    retirer_types_document_intacts(op.get_bind())
