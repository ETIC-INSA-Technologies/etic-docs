"""Schéma v1 — Lot 1 (socle).

Revision ID: 0001
Revises:
Create Date: 2026-08-15

Crée les huit tables de `DATABASE.md` §4 et tous les index de §5.

Deux écarts assumés avec les métadonnées SQLAlchemy, prescrits par `ARCHITECTURE.md` §4 :

1. Les clés primaires sont déclarées ici en `sa.Identity(always=True)` — soit
   `bigint GENERATED ALWAYS AS IDENTITY` (`DATABASE.md` §2). Les modèles ne peuvent pas
   la porter : SQLAlchemy émet alors une DDL invalide sur SQLite, où tourne la suite de
   tests.
2. Les trois index PostgreSQL (`GIN jsonb_path_ops` et index d'expression sur `payload`)
   n'existent que dans cette migration, en SQL explicite : les déclarer dans les
   métadonnées casserait `create_all()` sur SQLite.

Les noms de contraintes et d'index sont donnés sous leur **forme finale**, enveloppée dans
`op.f(...)` : Alembic applique sinon la convention de nommage des métadonnées par-dessus,
et `ck_%(table_name)s_%(constraint_name)s` produirait `ck_etudes_ck_etudes_numero_format`.

Les listes de valeurs des `CHECK` sont écrites **en dur** ici, et non importées de
`app.core.constants` : une migration est un instantané figé de l'histoire du schéma, elle
ne doit pas changer de sens quand le code évolue. Étendre une liste (par exemple le statut
des documents importés, §15.3) se fait par une nouvelle migration du `CHECK`.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import context, op

#: Journal d'Alembic : c'est lui que l'exploitant voit défiler pendant `alembic upgrade head`
#: (et donc dans `docker compose logs api` au démarrage).
logger = logging.getLogger("alembic.runtime.migration")

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


#: Rôle applicatif de `DATABASE.md` §9. Écrit en dur, comme les listes de `CHECK` ci-dessus :
#: une migration est un instantané figé, elle ne doit pas changer de sens selon la valeur
#: courante d'une variable d'environnement.
ROLE_APPLICATIF: str = "eticdocs_app"

# --------------------------------------------------------------------------------------------
# Immuabilité du journal d'audit (NFR-04, `DATABASE.md` §9)
# --------------------------------------------------------------------------------------------
# Le script d'initialisation du conteneur PostgreSQL (`docker-compose.yml`, `configs.init_roles`)
# NE PEUT PAS poser cette restriction : il tourne à la création du volume, quand
# `evenements_audit` n'existe pas encore. Elle vit donc dans la migration qui crée la table —
# c'est le seul endroit où « la table existe » et « le rôle est censé exister » coïncident.
#
# `ALTER DEFAULT PRIVILEGES` du script d'init accorde SELECT/INSERT/UPDATE/DELETE au rôle
# applicatif sur les tables créées par le propriétaire : sans le REVOKE ci-dessous, l'application
# pourrait réécrire son propre journal. Le GRANT explicite qui suit rend la migration correcte
# même là où ces droits par défaut n'ont pas été posés (base créée à la main sur l'instance
# mutualisée du VPS, cahier §10.1).
#
# Tolérance à l'absence du rôle : un poste de développement peut n'avoir qu'un seul rôle. On ne
# fait pas échouer la migration pour autant — mais on ne se tait pas : `RAISE WARNING` laisse une
# trace dans le journal PostgreSQL et dans la sortie d'`alembic upgrade head`. Le message ne
# contient ni apostrophe ni `%` : les deux sont des métacaractères de `RAISE` en PL/pgSQL.
_SQL_IMMUABILITE_AUDIT: str = f"""
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE_APPLICATIF}') THEN
        RAISE WARNING 'NFR-04 : role {ROLE_APPLICATIF} absent, immuabilite de evenements_audit '
                      'NON posee au niveau base. Creer le role puis rejouer : '
                      'REVOKE UPDATE, DELETE, TRUNCATE ON evenements_audit FROM {ROLE_APPLICATIF};';
    ELSE
        REVOKE UPDATE, DELETE, TRUNCATE ON TABLE evenements_audit FROM {ROLE_APPLICATIF};
        GRANT SELECT, INSERT ON TABLE evenements_audit TO {ROLE_APPLICATIF};
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        RAISE WARNING 'NFR-04 : droits insuffisants pour restreindre evenements_audit pour '
                      '{ROLE_APPLICATIF}. Rejouer avec le role proprietaire du schema.';
END
$$
"""

#: Symétrique du bloc ci-dessus, pour `downgrade`.
_SQL_IMMUABILITE_AUDIT_ANNULEE: str = f"""
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{ROLE_APPLICATIF}') THEN
        GRANT UPDATE, DELETE ON TABLE evenements_audit TO {ROLE_APPLICATIF};
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        RAISE WARNING 'Droits insuffisants pour retablir les droits de {ROLE_APPLICATIF} sur '
                      'evenements_audit.';
END
$$
"""


def _est_postgresql() -> bool:
    """Vrai si la migration cible PostgreSQL.

    `op.get_bind()` n'existe pas en mode hors-ligne (`alembic upgrade head --sql`) ; le contexte,
    lui, connaît son dialecte dans les deux modes. Le garde-fou sert aussi à SQLite, sur lequel
    tournent les tests (`ARCHITECTURE.md` §11) : `pg_roles` et `REVOKE` n'y existent pas.
    """
    return op.get_context().dialect.name == "postgresql"


def _alerter_si_role_absent() -> None:
    """Remonte l'absence du rôle applicatif **dans la sortie d'Alembic**.

    Les `RAISE WARNING` de PL/pgSQL partent dans le journal du serveur PostgreSQL ; le pilote ne
    les fait pas remonter à la console. Sans ce contrôle, un déploiement où le rôle manque
    passerait donc pour un succès complet alors que NFR-04 n'est pas posé au niveau base. En
    mode hors-ligne il n'y a aucune connexion pour interroger `pg_roles` : le `RAISE WARNING` du
    script SQL reste le seul signal, ce qui est cohérent — c'est un DBA qui l'exécutera.
    """
    if context.is_offline_mode():
        return
    present = op.get_bind().scalar(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": ROLE_APPLICATIF}
    )
    if not present:
        logger.warning(
            "NFR-04 : role PostgreSQL %r absent — l'immuabilite de evenements_audit n'est PAS "
            "posee au niveau base. Creer le role (DATABASE.md §9) puis rejouer cette migration, "
            "ou appliquer a la main : REVOKE UPDATE, DELETE, TRUNCATE ON evenements_audit FROM %s",
            ROLE_APPLICATIF,
            ROLE_APPLICATIF,
        )


def _id() -> sa.Column:
    """Clé primaire technique `bigint GENERATED ALWAYS AS IDENTITY` (DATABASE.md §2)."""
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def _horodatage(nom: str) -> sa.Column:
    """Colonne `timestamptz NOT NULL DEFAULT now()` (DATABASE.md §2)."""
    return sa.Column(
        nom,
        sa.DateTime(timezone=True),
        server_default=sa.text("now()"),
        nullable=False,
    )


def upgrade() -> None:
    # ---------------------------------------------------------------- etudes (§4.1)
    op.create_table(
        "etudes",
        _id(),
        sa.Column("numero", sa.Text(), nullable=False),
        sa.Column("hubspot_deal_id", sa.Text(), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_etudes")),
        # Numéro à 4 chiffres dérivé du `dealname` (MET-01, MET-13) : aucune séquence ni
        # valeur par défaut, la valeur est toujours fournie par l'application.
        sa.CheckConstraint(r"numero ~ '^[0-9]{4}$'", name=op.f("ck_etudes_numero_format")),
        sa.UniqueConstraint("numero", name=op.f("uq_etudes_numero")),
        sa.UniqueConstraint("hubspot_deal_id", name=op.f("uq_etudes_hubspot_deal_id")),
    )

    # -------------------------------------------------------- types_document (§4.3)
    op.create_table(
        "types_document",
        _id(),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("libelle", sa.Text(), nullable=False),
        sa.Column("famille", sa.Text(), nullable=False),
        sa.Column("role_destinataire", sa.Text(), nullable=False),
        sa.Column("template_drive_file_id", sa.Text(), nullable=True),
        sa.Column("actif", sa.Boolean(), server_default=sa.true(), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_types_document")),
        sa.CheckConstraint(
            "famille IN ('contractuel', 'tresorerie', 'autre')",
            name=op.f("ck_types_document_famille"),
        ),
        # Clé de rôle métier, jamais le nom interne HubSpot (MET-03, MET-05).
        sa.CheckConstraint(
            "role_destinataire IN ('client', 'intervenant', 'signataire', 'payeur')",
            name=op.f("ck_types_document_role_destinataire"),
        ),
        sa.UniqueConstraint("code", name=op.f("uq_types_document_code")),
    )

    # ----------------------------------------------------------- etudes_json (§4.2)
    op.create_table(
        "etudes_json",
        _id(),
        sa.Column("etude_id", sa.BigInteger(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("sync_source", sa.Text(), nullable=False),
        sa.Column("sync_at", sa.DateTime(timezone=True), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_etudes_json")),
        sa.ForeignKeyConstraint(
            ["etude_id"],
            ["etudes.id"],
            name=op.f("fk_etudes_json_etude_id"),
            ondelete="CASCADE",
        ),
        # La base ne garantit que la forme minimale : la validation normative (schéma
        # Pydantic versionné) est applicative (DATA-01, MET-06, MET-07).
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name=op.f("ck_etudes_json_payload_objet")
        ),
        sa.CheckConstraint(
            "sync_source IN ('hubspot', 'admin')", name=op.f("ck_etudes_json_sync_source")
        ),
        sa.UniqueConstraint("etude_id", name=op.f("uq_etudes_json_etude_id")),
    )

    # --------------------------------------------------------------- balises (§4.4)
    op.create_table(
        "balises",
        _id(),
        sa.Column("type_document_id", sa.BigInteger(), nullable=False),
        sa.Column("cle", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("ordre", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _horodatage("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_balises")),
        sa.ForeignKeyConstraint(
            ["type_document_id"],
            ["types_document.id"],
            name=op.f("fk_balises_type_document_id"),
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("type_document_id", "cle", name=op.f("uq_balises_type_cle")),
    )

    # ------------------------------------------------------------- documents (§4.5)
    op.create_table(
        "documents",
        _id(),
        sa.Column("etude_id", sa.BigInteger(), nullable=False),
        sa.Column("type_document_id", sa.BigInteger(), nullable=False),
        sa.Column("drive_file_id", sa.Text(), nullable=False),
        sa.Column("nom_fichier", sa.Text(), nullable=False),
        sa.Column("statut", sa.Text(), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        # RESTRICT : on ne supprime ni une étude ni un type tant que des documents les
        # référencent — la suppression de documents est un acte explicite, journalisé.
        sa.ForeignKeyConstraint(
            ["etude_id"], ["etudes.id"], name=op.f("fk_documents_etude_id"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["type_document_id"],
            ["types_document.id"],
            name=op.f("fk_documents_type_document_id"),
            ondelete="RESTRICT",
        ),
        # Domaine de valeurs (DATA-03) ; les transitions relèvent de la machine à états
        # applicative (DATABASE.md §6).
        sa.CheckConstraint(
            "statut IN ('brouillon', 'envoye', 'signe')", name=op.f("ck_documents_statut")
        ),
        sa.UniqueConstraint("drive_file_id", name=op.f("uq_documents_drive_file_id")),
    )

    # ------------------------------------------------------- liaisons_compte (§4.6)
    op.create_table(
        "liaisons_compte",
        _id(),
        sa.Column("hubspot_user_id", sa.Text(), nullable=False),
        sa.Column("membre_id", sa.Text(), nullable=False),
        sa.Column("methode", sa.Text(), nullable=False),
        _horodatage("created_at"),
        sa.Column("derniere_utilisation_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_liaisons_compte")),
        sa.CheckConstraint(
            "methode IN ('rapprochement_email', 'sso')", name=op.f("ck_liaisons_compte_methode")
        ),
        sa.UniqueConstraint("hubspot_user_id", name=op.f("uq_liaisons_compte_hubspot_user_id")),
        sa.UniqueConstraint("membre_id", name=op.f("uq_liaisons_compte_membre_id")),
    )

    # ------------------------------------------------------ evenements_audit (§4.7)
    # Append-only : aucune FK vers les tables métier, les entrées survivent à la
    # suppression de leur cible. L'immuabilité est portée par les droits PostgreSQL
    # (DATABASE.md §9), posés juste après la création de la table.
    op.create_table(
        "evenements_audit",
        _id(),
        _horodatage("horodatage"),
        sa.Column("acteur_type", sa.Text(), nullable=False),
        sa.Column("acteur_id", sa.Text(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("cible_type", sa.Text(), nullable=False),
        sa.Column("cible_id", sa.Text(), nullable=False),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("correlation_id", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evenements_audit")),
        sa.CheckConstraint(
            "acteur_type IN ('membre', 'systeme')", name=op.f("ck_evenements_audit_acteur_type")
        ),
    )

    # Immuabilité du journal au NIVEAU BASE (NFR-04) — voir le commentaire en tête de module.
    if _est_postgresql():
        _alerter_si_role_absent()
        op.execute(_SQL_IMMUABILITE_AUDIT)

    # ------------------------------------------------------------ parametres (§4.8)
    op.create_table(
        "parametres",
        sa.Column("cle", sa.Text(), nullable=False),
        sa.Column("valeur", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("cle", name=op.f("pk_parametres")),
    )

    # ------------------------------------------------------------------ index (§5)
    # Les contraintes UNIQUE ci-dessus créent déjà leur index (`uq_…`).
    op.create_index(op.f("ix_etudes_json_schema_version"), "etudes_json", ["schema_version"])
    op.create_index(op.f("ix_documents_etude_id"), "documents", ["etude_id"])
    op.create_index(op.f("ix_documents_type_document_id"), "documents", ["type_document_id"])
    op.create_index(op.f("ix_documents_statut"), "documents", ["statut"])
    op.create_index(
        op.f("ix_evenements_audit_cible"), "evenements_audit", ["cible_type", "cible_id"]
    )
    op.create_index(op.f("ix_evenements_audit_horodatage"), "evenements_audit", ["horodatage"])
    op.create_index(
        op.f("ix_evenements_audit_correlation_id"), "evenements_audit", ["correlation_id"]
    )

    # Index PostgreSQL uniquement (ARCHITECTURE.md §4) — absents des métadonnées
    # SQLAlchemy, sans quoi `create_all()` casserait sur SQLite (tests).
    #
    # `jsonb_path_ops` : index GIN compact, dédié aux recherches par contenu — notamment
    # la recherche d'études par intervenant
    # (`payload @> '{"personnes":{"intervenants":[{"hubspot_contact_id":"…"}]}}'`, DATA-02).
    op.execute(
        "CREATE INDEX ix_etudes_json_payload ON etudes_json USING gin (payload jsonb_path_ops)"
    )
    # Index d'expression sur les dates du JSON. Les dates sont en ISO 8601
    # (`AAAA-MM-JJ`) : l'ordre lexicographique coïncide avec l'ordre chronologique, donc
    # les filtres par plage sont efficaces sans colonne dédiée (DATABASE.md §5).
    op.execute(
        "CREATE INDEX ix_etudes_json_date_signature "
        "ON etudes_json (((payload -> 'dates') ->> 'signature'))"
    )
    op.execute(
        "CREATE INDEX ix_etudes_json_date_fin "
        "ON etudes_json (((payload -> 'dates') ->> 'fin_etude'))"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_etudes_json_date_fin")
    op.execute("DROP INDEX IF EXISTS ix_etudes_json_date_signature")
    op.execute("DROP INDEX IF EXISTS ix_etudes_json_payload")

    op.drop_index(op.f("ix_evenements_audit_correlation_id"), table_name="evenements_audit")
    op.drop_index(op.f("ix_evenements_audit_horodatage"), table_name="evenements_audit")
    op.drop_index(op.f("ix_evenements_audit_cible"), table_name="evenements_audit")
    op.drop_index(op.f("ix_documents_statut"), table_name="documents")
    op.drop_index(op.f("ix_documents_type_document_id"), table_name="documents")
    op.drop_index(op.f("ix_documents_etude_id"), table_name="documents")
    op.drop_index(op.f("ix_etudes_json_schema_version"), table_name="etudes_json")

    op.drop_table("parametres")

    # `DROP TABLE` emporterait de toute façon les droits avec la table. Le rétablissement
    # explicite est là pour que la migration reste honnête si l'ordre change un jour : un
    # `upgrade` pose une restriction, le `downgrade` correspondant la retire.
    if _est_postgresql():
        op.execute(_SQL_IMMUABILITE_AUDIT_ANNULEE)
    op.drop_table("evenements_audit")
    op.drop_table("liaisons_compte")
    op.drop_table("documents")
    op.drop_table("balises")
    op.drop_table("etudes_json")
    op.drop_table("types_document")
    op.drop_table("etudes")
