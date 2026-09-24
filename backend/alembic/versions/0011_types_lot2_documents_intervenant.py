"""Référentiel des types du Lot 2 et intervenant d'un document — MET-04, MET-05, MET-16.

Revision ID: 0011
Revises: 0010
Create Date: 2026-09-24

Trois changements, portés ensemble parce qu'ils décrivent le même objet — ce qu'un document
est, et pour qui :

1. **Familles élargies** (MET-04, cahier §5.3) : `famille` admet `commercial` et
   `intervenant` en plus de `contractuel`, `tresorerie` et `autre`.
2. **Six types de plus** (MET-04, MET-05) : `PC`, `NDA`, `AV`, `RM`, `ARM` et `PT`, chacun
   dans sa famille et avec son rôle destinataire par défaut. Avec les six du Lot 1, le
   référentiel en compte **douze**. `PT` (phasage technique) est un document de travail
   déposé pour analyse (§5.6) : référencé comme un document d'étude, jamais généré — d'où
   sa famille `autre` et son absence de destinataire propre (il n'est envoyé à personne ;
   le rôle porté est celui de l'intervenant qui l'a rédigé).
3. **`documents.hubspot_contact_id`** (MET-16, §5.3) : l'intervenant que **désigne** un
   document de la famille `intervenant`, par son identifiant de contact HubSpot — jamais son
   nom, son adresse, sa date de naissance ni son numéro de sécurité sociale (MET-18,
   NFR-05). Indexée : l'explorateur filtre par intervenant (ADM-01, DATA-02).

`role_destinataire` porte des **clés de rôle métier** (`client`, `signataire`, …), jamais les
noms internes des libellés d'association HubSpot : `signataire` ici est le signataire des
documents légaux, dont le nom interne est `signataire_decideur` (`DATABASE.md` §2, MET-03).
La traduction appartient à `services/roles_hubspot.py`, et à lui seul.

**Ce que la base ne garantit pas** : qu'un document de la famille `intervenant` — et lui seul —
porte un intervenant. La famille vit sur `types_document`, un `CHECK` ne franchit pas la table,
et un déclencheur pour cela coûterait plus qu'il ne rapporte. L'invariant est applicatif
(`services/documents.py`) ; le `CHECK` posé ici dit seulement qu'un identifiant présent n'est
pas vide.

**`downgrade` avec perte, documentée** : la colonne disparaît, donc les intervenants désignés
avec elle — un RM redeviendrait un document d'étude comme un autre. Les types ajoutés sont
retirés **create-only à l'envers** : seuls ceux restés strictement identiques au seed et
référencés par rien. Un type survivant dans une famille retirée (renommé par un administrateur,
ou porteur de documents) est **rebasculé en `autre`** avant que le `CHECK` resserré ne soit
reposé — sans quoi la contrainte refuserait de se créer et le retour arrière échouerait en
laissant la base à mi-chemin. Sa famille d'origine est alors perdue : un `upgrade` qui suivrait
ne la lui rendrait pas, le seed étant *create-only* et ne réécrivant jamais une ligne existante.
Un tel type se corrige dans l'admin (ADM-03), où sa famille est modifiable.

`batch_alter_table` pour le `CHECK`, comme `0010` : SQLite ne sait pas supprimer une contrainte
en place ; sur PostgreSQL le lot se réduit à un `DROP CONSTRAINT` puis un `ADD CONSTRAINT`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import sqlalchemy as sa
from sqlalchemy.engine import Connection

from alembic import context, op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


#: Listes figées ici : une migration est un instantané, elle ne suit pas `FAMILLES_DOCUMENT`.
_CHECK_FAMILLE_0011: str = (
    "famille IN ('commercial', 'contractuel', 'intervenant', 'tresorerie', 'autre')"
)
_CHECK_FAMILLE_0001: str = "famille IN ('contractuel', 'tresorerie', 'autre')"

#: Familles retirées par le `downgrade` — les lignes qui y restent basculent en `autre`.
_FAMILLES_RETIREES: tuple[str, ...] = ("commercial", "intervenant")


#: Types ajoutés au Lot 2 — copie exacte de `DATABASE.md` §7 (MET-04, MET-05, cahier §5.3).
#: PC → « Client » (clé métier `client`) ; NDA et AV → « Signataire » (clé `signataire`) ;
#: RM et ARM → « Intervenant ». Les six types du Lot 1 sont posés par `0002`.
TYPES_DOCUMENT_LOT2: tuple[dict[str, object], ...] = (
    {
        "code": "PC",
        "libelle": "Proposition commerciale",
        "famille": "commercial",
        "role_destinataire": "client",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "NDA",
        "libelle": "Accord de confidentialité",
        "famille": "contractuel",
        "role_destinataire": "signataire",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "AV",
        "libelle": "Avenant",
        "famille": "contractuel",
        "role_destinataire": "signataire",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "RM",
        "libelle": "Récapitulatif de mission",
        "famille": "intervenant",
        "role_destinataire": "intervenant",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "ARM",
        "libelle": "Avenant au récapitulatif de mission",
        "famille": "intervenant",
        "role_destinataire": "intervenant",
        "template_drive_file_id": None,
        "actif": True,
    },
    {
        "code": "PT",
        "libelle": "Phasage technique",
        "famille": "autre",
        "role_destinataire": "intervenant",
        "template_drive_file_id": None,
        "actif": True,
    },
)


#: Colonnes alimentées par le seed, dans l'ordre — mêmes que `0002`.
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
    """Insère les types du Lot 2 manquants et rend la liste des codes créés.

    Idempotente et *create-only*, comme `0002` : une ligne existante n'est **jamais**
    modifiée, même si elle diverge du référentiel — un administrateur a pu la renommer ou la
    désactiver légitimement (ADM-03).

    Réutilisée par `seeds/seed.py`, qui rejoue les migrations de données du référentiel au
    lieu d'en recopier la liste : il y a une seule définition des douze types dans le dépôt.
    """
    types_document = _table_types_document()

    codes_existants = set(connexion.scalars(sa.select(types_document.c.code)).all())
    manquants = [
        dict(ligne) for ligne in TYPES_DOCUMENT_LOT2 if ligne["code"] not in codes_existants
    ]
    if not manquants:
        return []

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
    """Supprime les types du Lot 2 **restés strictement identiques au seed**.

    Un type modifié par un administrateur, ou déjà référencé par un document ou une balise,
    est conservé — et sa famille rebasculée en `autre` par le `downgrade` si elle n'existe
    plus. Les types référencés seraient de toute façon protégés par le `ON DELETE RESTRICT`
    de `documents`.
    """
    retires: list[str] = []
    for ligne in TYPES_DOCUMENT_LOT2:
        resultat = connexion.execute(_suppression_si_intacte(ligne))
        if resultat.rowcount:
            retires.append(str(ligne["code"]))
    return retires


# --------------------------------------------------------------------------------------------
# Mode hors-ligne (`alembic upgrade head --sql`)
# --------------------------------------------------------------------------------------------
# Même dispositif que `0002` : `CAHIER_DES_CHARGES.md` §10.1 place la base sur l'instance
# PostgreSQL existante du VPS, où c'est un exploitant — pas le conteneur — qui peut avoir à
# appliquer les migrations. Sans connexion, impossible de lire les codes déjà présents : le
# contrat *create-only* est porté par le SQL lui-même (`INSERT … SELECT … WHERE NOT EXISTS`).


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


# --------------------------------------------------------------------------------------------
# Migration
# --------------------------------------------------------------------------------------------


def _remplacer_check_famille(expression: str) -> None:
    with op.batch_alter_table("types_document") as lot:
        lot.drop_constraint(op.f("ck_types_document_famille"), type_="check")
        lot.create_check_constraint(op.f("ck_types_document_famille"), expression)


def upgrade() -> None:
    # ------------------------------------------------------ types_document (§4.3, §7)
    _remplacer_check_famille(_CHECK_FAMILLE_0011)
    if context.is_offline_mode():
        for ligne in TYPES_DOCUMENT_LOT2:
            op.execute(_insertion_si_absente(ligne))
    else:
        appliquer_types_document(op.get_bind())

    # ------------------------------------------------------------- documents (§4.5)
    # Colonne et `CHECK` dans le même lot : SQLite ne sait pas ajouter une contrainte en
    # place, et `batch_alter_table` y recrée la table une seule fois pour les deux.
    with op.batch_alter_table("documents") as lot:
        lot.add_column(sa.Column("hubspot_contact_id", sa.Text(), nullable=True))
        lot.create_check_constraint(
            op.f("ck_documents_hubspot_contact_id"),
            "hubspot_contact_id IS NULL OR hubspot_contact_id <> ''",
        )
    op.create_index(op.f("ix_documents_hubspot_contact_id"), "documents", ["hubspot_contact_id"])


def downgrade() -> None:
    # Les documents intervenants perdent l'intervenant qu'ils désignaient : la colonne part,
    # et rien d'autre ne le portait (MET-18 interdit d'en garder le nom).
    op.drop_index(op.f("ix_documents_hubspot_contact_id"), table_name="documents")
    with op.batch_alter_table("documents") as lot:
        lot.drop_constraint(op.f("ck_documents_hubspot_contact_id"), type_="check")
        lot.drop_column("hubspot_contact_id")

    if context.is_offline_mode():
        for ligne in TYPES_DOCUMENT_LOT2:
            op.execute(_suppression_si_intacte(ligne))
    else:
        retirer_types_document_intacts(op.get_bind())

    # Un type administré ou référencé survit à la suppression ci-dessus : sa famille doit
    # rentrer dans le `CHECK` resserré, sinon l'`ADD CONSTRAINT` échoue et le retour arrière
    # s'arrête à mi-chemin. `autre` est la seule famille qui ne préjuge de rien.
    op.execute(
        "UPDATE types_document SET famille = 'autre' WHERE famille IN ("
        + ", ".join(f"'{famille}'" for famille in _FAMILLES_RETIREES)
        + ")"
    )
    _remplacer_check_famille(_CHECK_FAMILLE_0001)
