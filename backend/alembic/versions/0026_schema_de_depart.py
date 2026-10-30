"""Schéma de départ : la base telle que l'ont laissée les migrations 0001 à 0026.

Revision ID: 0026
Revises:
Create Date: 2026-10-27

Les migrations `0001` à `0026` ont été fusionnées ici le 2026-10-27. La dernière d'entre elles
remettait la base à zéro (cahier §15.19) : aucune base en service n'est antérieure à `0026`, et
aucune donnée d'avant n'existe plus. Le schéma créé ici est celui que produisait la chaîne
complète, **à l'identique** (colonnes dans le même ordre, mêmes noms de contraintes et d'index,
mêmes droits) — vérifié en comparant les `pg_dump --schema-only` des deux chemins, à `0026` puis
à la tête. La révision garde l'identifiant `0026` : une base déjà migrée n'y voit rien à jouer,
et `0027` s'y raccroche sans changement. L'historique des migrations fusionnées se lit par
`git log -- backend/alembic/versions/` ; les règles de migration sont dans `DATABASE.md` §8.

Trois écarts assumés avec les métadonnées SQLAlchemy (`ARCHITECTURE.md` §4) :

1. Les clés primaires sont `bigint GENERATED ALWAYS AS IDENTITY` (`DATABASE.md` §2) : les
   modèles ne peuvent pas la porter, SQLAlchemy émettrait une DDL invalide sur SQLite, où tourne
   la suite de tests.
2. Les trois index sur `etudes_json.payload` (`GIN jsonb_path_ops` et index d'expression sur les
   dates) n'existent qu'ici, en SQL explicite : les déclarer dans les métadonnées casserait
   `create_all()` sur SQLite.
3. Les droits de `evenements_audit` (NFR-04) : voir `_SQL_IMMUABILITE_AUDIT`.

Les noms de contraintes et d'index sont donnés sous leur **forme finale**, enveloppée dans
`op.f(...)` : Alembic appliquerait sinon la convention de nommage des métadonnées par-dessus
(`ck_etudes_ck_etudes_numero_format`). Les listes des `CHECK` sont écrites **en dur**, jamais
importées de `app.core` : une migration est un instantané (`DATABASE.md` §8) ; le job 5 de la CI
compare chaque liste fermée de la tête aux modèles.

`downgrade` : supprime tout, la base revient vide.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import context, op

#: Journal d'Alembic : c'est lui que l'exploitant voit défiler pendant `alembic upgrade head`.
logger = logging.getLogger("alembic.runtime.migration")

revision: str = "0026"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: Rôle applicatif de `DATABASE.md` §9, écrit en dur comme les listes des `CHECK`.
ROLE_APPLICATIF: str = "eticdocs_app"

# --------------------------------------------------------------------------------------------
# Immuabilité du journal d'audit (NFR-04, `DATABASE.md` §9)
# --------------------------------------------------------------------------------------------
# `ALTER DEFAULT PRIVILEGES` (provisionnement ETIC Data) accorde SELECT/INSERT/UPDATE/DELETE au
# rôle applicatif sur les tables créées par le propriétaire : sans le REVOKE ci-dessous,
# l'application pourrait réécrire son propre journal. Le GRANT explicite rend la migration
# correcte même là où ces droits par défaut n'ont pas été posés.
#
# Tolérance à l'absence du rôle : un poste de développement peut n'avoir qu'un seul rôle. La
# migration n'échoue pas, mais `RAISE WARNING` laisse une trace dans le journal PostgreSQL et
# `_alerter_si_role_absent` dans la sortie d'Alembic. Le message ne contient ni apostrophe ni
# `%` : les deux sont des métacaractères de `RAISE` en PL/pgSQL.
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


def _est_postgresql() -> bool:
    """Vrai si la migration cible PostgreSQL — en ligne comme hors ligne (`--sql`)."""
    return op.get_context().dialect.name == "postgresql"


def _alerter_si_role_absent() -> None:
    """Remonte l'absence du rôle applicatif **dans la sortie d'Alembic** : les `RAISE WARNING`
    de PL/pgSQL ne partent que dans le journal du serveur. Hors ligne, aucune connexion : le
    `RAISE WARNING` du script reste le seul signal, pour le DBA qui l'exécutera."""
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
    """Clé primaire technique `bigint GENERATED ALWAYS AS IDENTITY` (`DATABASE.md` §2)."""
    return sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False)


def _horodatage(nom: str) -> sa.Column:
    """Colonne `timestamptz NOT NULL DEFAULT now()` (`DATABASE.md` §2)."""
    return sa.Column(
        nom, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _jsonb(nom: str, *, nullable: bool) -> sa.Column:
    return sa.Column(nom, postgresql.JSONB(astext_type=sa.Text()), nullable=nullable)


def upgrade() -> None:
    # ---------------------------------------------------------------- etudes (§4.1)
    op.create_table(
        "etudes",
        _id(),
        sa.Column("numero", sa.Text(), nullable=False),
        sa.Column("hubspot_deal_id", sa.Text(), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        # Toujours fourni par l'application, jamais deviné par la base.
        sa.Column("type_contrat", sa.Text(), nullable=False),
        sa.Column("convention_cadre_id", sa.BigInteger(), nullable=True),
        sa.Column("titre", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_etudes")),
        sa.ForeignKeyConstraint(
            ["convention_cadre_id"],
            ["etudes.id"],
            name=op.f("fk_etudes_convention_cadre_id"),
            ondelete="RESTRICT",
        ),
        # Un bon de commande, et lui seul, dépend d'une convention cadre.
        sa.CheckConstraint(
            "(type_contrat = 'BC') = (convention_cadre_id IS NOT NULL)",
            name=op.f("ck_etudes_convention_cadre"),
        ),
        # Numéro dérivé du `dealname` (MET-01, MET-13) : quatre chiffres, suivis du rang du bon
        # de commande pour un BC. Aucune séquence : la valeur vient toujours de l'application.
        sa.CheckConstraint(
            "(type_contrat IN ('CE', 'CC') AND numero ~ '^[0-9]{4}$') "
            "OR (type_contrat = 'BC' AND numero ~ '^[0-9]{4}[1-9][0-9]*$')",
            name=op.f("ck_etudes_numero_format"),
        ),
        sa.CheckConstraint(
            "type_contrat IN ('CE', 'CC', 'BC')", name=op.f("ck_etudes_type_contrat")
        ),
        sa.UniqueConstraint("hubspot_deal_id", name=op.f("uq_etudes_hubspot_deal_id")),
        sa.UniqueConstraint("numero", name=op.f("uq_etudes_numero")),
    )
    op.create_index(op.f("ix_etudes_convention_cadre_id"), "etudes", ["convention_cadre_id"])
    op.create_index(op.f("ix_etudes_type_contrat"), "etudes", ["type_contrat"])

    # -------------------------------------------------------- types_document (§4.3)
    op.create_table(
        "types_document",
        _id(),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("libelle", sa.Text(), nullable=False),
        sa.Column("famille", sa.Text(), nullable=False),
        sa.Column("role_destinataire", sa.Text(), nullable=False),
        sa.Column("template_drive_file_id", sa.Text(), nullable=True),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.Column("archive", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("accepte_avenants", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_types_document")),
        sa.CheckConstraint(
            "famille IN ('commercial', 'contractuel', 'intervenant', 'tresorerie', 'autre')",
            name=op.f("ck_types_document_famille"),
        ),
        # Clé de rôle métier, jamais le nom interne HubSpot (MET-03, MET-05).
        sa.CheckConstraint(
            "role_destinataire IN ('client', 'intervenant', 'signataire', 'payeur')",
            name=op.f("ck_types_document_role_destinataire"),
        ),
        sa.UniqueConstraint("code", name=op.f("uq_types_document_code")),
    )

    # Quels types sont des avenants de quels autres (§15.15).
    op.create_table(
        "types_document_avenants",
        sa.Column("type_avenant_id", sa.BigInteger(), nullable=False),
        sa.Column("type_parent_id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint(
            "type_avenant_id", "type_parent_id", name=op.f("pk_types_document_avenants")
        ),
        sa.ForeignKeyConstraint(
            ["type_avenant_id"],
            ["types_document.id"],
            name=op.f("fk_types_document_avenants_type_avenant_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["type_parent_id"],
            ["types_document.id"],
            name=op.f("fk_types_document_avenants_type_parent_id"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "type_avenant_id <> type_parent_id", name=op.f("ck_types_document_avenants_distincts")
        ),
    )
    op.create_index(
        op.f("ix_types_document_avenants_type_parent_id"),
        "types_document_avenants",
        ["type_parent_id"],
    )

    # --------------------------------------------------------------- balises (§4.4)
    # Référentiel unique (§15.15) : une balise se définit une fois et se rattache aux types qui
    # l'emploient ; elle se crée avec la donnée qu'elle affiche.
    op.create_table(
        "balises",
        _id(),
        sa.Column("cle", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("format", sa.Text(), server_default=sa.text("'texte'"), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_balises")),
        sa.CheckConstraint(
            "format IN ('texte', 'montant', 'date', 'liste')", name=op.f("ck_balises_format")
        ),
        sa.CheckConstraint("source <> ''", name=op.f("ck_balises_source")),
        sa.UniqueConstraint("cle", name=op.f("uq_balises_cle")),
    )
    op.create_table(
        "types_document_balises",
        sa.Column("type_document_id", sa.BigInteger(), nullable=False),
        sa.Column("balise_id", sa.BigInteger(), nullable=False),
        sa.PrimaryKeyConstraint(
            "type_document_id", "balise_id", name=op.f("pk_types_document_balises")
        ),
        sa.ForeignKeyConstraint(
            ["type_document_id"],
            ["types_document.id"],
            name=op.f("fk_types_document_balises_type_document_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["balise_id"],
            ["balises.id"],
            name=op.f("fk_types_document_balises_balise_id"),
            ondelete="CASCADE",
        ),
    )
    # « Quels types emploient cette balise ? » se lit par la balise.
    op.create_index(
        op.f("ix_types_document_balises_balise_id"), "types_document_balises", ["balise_id"]
    )

    # ----------------------------------------------------------- etudes_json (§4.2)
    op.create_table(
        "etudes_json",
        _id(),
        sa.Column("etude_id", sa.BigInteger(), nullable=False),
        _jsonb("payload", nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        # Nul tant que le JSON n'a jamais été synchronisé depuis HubSpot (MET-08).
        sa.Column("sync_at", sa.DateTime(timezone=True), nullable=True),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_etudes_json")),
        sa.ForeignKeyConstraint(
            ["etude_id"], ["etudes.id"], name=op.f("fk_etudes_json_etude_id"), ondelete="CASCADE"
        ),
        # La base ne garantit que la forme minimale : la validation normative (schéma Pydantic
        # versionné) est applicative (DATA-01, MET-06, MET-07).
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name=op.f("ck_etudes_json_payload_objet")
        ),
        sa.UniqueConstraint("etude_id", name=op.f("uq_etudes_json_etude_id")),
    )
    if _est_postgresql():
        # `jsonb_path_ops` : GIN compact, dédié à la recherche d'études par intervenant
        # (`payload @> '{"personnes":{"intervenants":[…]}}'`, DATA-02).
        op.execute(
            "CREATE INDEX ix_etudes_json_payload ON etudes_json USING gin (payload jsonb_path_ops)"
        )
        # Dates en ISO 8601 : l'ordre lexicographique est l'ordre chronologique, les filtres par
        # plage sont servis sans colonne dédiée (`DATABASE.md` §5). `services/etudes.py` emploie
        # **la même expression** (`tests/test_etudes_filtres.py`).
        op.execute(
            "CREATE INDEX ix_etudes_json_date_signature "
            "ON etudes_json (((payload -> 'dates') ->> 'signature'))"
        )
        op.execute(
            "CREATE INDEX ix_etudes_json_date_fin "
            "ON etudes_json (((payload -> 'dates') ->> 'fin_etude'))"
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
        # Intervenant que désigne un document intervenant.
        sa.Column("hubspot_contact_id", sa.Text(), nullable=True),
        sa.Column("pdf_drive_file_id", sa.Text(), nullable=True),
        sa.Column("origine", sa.Text(), server_default=sa.text("'importe'"), nullable=False),
        # Avenant rattaché au document qu'il modifie.
        sa.Column("document_parent_id", sa.BigInteger(), nullable=True),
        sa.Column("signe_le", sa.Date(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documents")),
        # RESTRICT : ni étude ni type ne se suppriment tant que des documents les référencent —
        # la suppression de documents est un acte explicite, journalisé.
        sa.ForeignKeyConstraint(
            ["etude_id"], ["etudes.id"], name=op.f("fk_documents_etude_id"), ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(
            ["type_document_id"],
            ["types_document.id"],
            name=op.f("fk_documents_type_document_id"),
            ondelete="RESTRICT",
        ),
        # NO ACTION, vérifié en fin d'instruction : un parent ne se supprime pas seul, mais un
        # même `DELETE` emporte une étude, ses documents et leurs avenants.
        sa.ForeignKeyConstraint(
            ["document_parent_id"],
            ["documents.id"],
            name=op.f("fk_documents_document_parent_id"),
        ),
        sa.CheckConstraint(
            "hubspot_contact_id IS NULL OR hubspot_contact_id <> ''",
            name=op.f("ck_documents_hubspot_contact_id"),
        ),
        sa.CheckConstraint("origine IN ('importe', 'genere')", name=op.f("ck_documents_origine")),
        sa.CheckConstraint(
            "pdf_drive_file_id IS NULL OR pdf_drive_file_id <> ''",
            name=op.f("ck_documents_pdf_drive_file_id"),
        ),
        # Un document signé est daté, et lui seul (§15.16).
        sa.CheckConstraint(
            "(statut = 'signe') = (signe_le IS NOT NULL)", name=op.f("ck_documents_signe_le")
        ),
        # Domaine de valeurs (DATA-03) ; les transitions relèvent de l'application (§6).
        sa.CheckConstraint(
            "statut IN ('brouillon', 'envoye', 'signe')", name=op.f("ck_documents_statut")
        ),
        sa.UniqueConstraint("drive_file_id", name=op.f("uq_documents_drive_file_id")),
        sa.UniqueConstraint("pdf_drive_file_id", name=op.f("uq_documents_pdf_drive_file_id")),
    )
    op.create_index(op.f("ix_documents_document_parent_id"), "documents", ["document_parent_id"])
    op.create_index(op.f("ix_documents_etude_id"), "documents", ["etude_id"])
    op.create_index(op.f("ix_documents_hubspot_contact_id"), "documents", ["hubspot_contact_id"])
    op.create_index(op.f("ix_documents_statut"), "documents", ["statut"])
    op.create_index(op.f("ix_documents_type_document_id"), "documents", ["type_document_id"])

    # ------------------------------------------------------ analyses_phasage (§4.10)
    op.create_table(
        "analyses_phasage",
        _id(),
        sa.Column("etude_id", sa.BigInteger(), nullable=False),
        sa.Column("etat", sa.Text(), nullable=False),
        _jsonb("resultat", nullable=True),
        _jsonb("ecarts", nullable=False),
        _jsonb("contextes", nullable=False),
        _jsonb("erreur", nullable=True),
        sa.Column("nom_fichier", sa.Text(), nullable=False),
        sa.Column("membre_id", sa.Text(), nullable=False),
        sa.Column("modele", sa.Text(), nullable=True),
        sa.Column("nb_appels_ia", sa.Integer(), nullable=False),
        sa.Column("consommation_entree", sa.Integer(), nullable=False),
        sa.Column("consommation_sortie", sa.Integer(), nullable=False),
        sa.Column("applique_le", sa.DateTime(timezone=True), nullable=True),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        _jsonb("complement", nullable=True),
        _jsonb("repartition", nullable=True),
        # Le PDF analysé, désigné par l'analyse elle-même : le phasage n'est pas un document.
        sa.Column("drive_file_id", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "etat IN ('en_cours', 'incomplete', 'en_attente', 'prete', 'appliquee', "
            "'abandonnee', 'echouee')",
            name=op.f("ck_analyses_phasage_etat"),
        ),
        sa.ForeignKeyConstraint(
            ["etude_id"],
            ["etudes.id"],
            name=op.f("fk_analyses_phasage_etude_id_etudes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_analyses_phasage")),
    )
    op.create_index(op.f("ix_analyses_phasage_etude_id"), "analyses_phasage", ["etude_id"])
    # PHA-03 : une seule analyse ouverte par étude, tenue par la base.
    op.create_index(
        "uq_analyses_phasage_ouverte",
        "analyses_phasage",
        ["etude_id"],
        unique=True,
        postgresql_where=sa.text("etat IN ('en_cours', 'incomplete', 'en_attente', 'prete')"),
    )

    # Liens de dépôt du phasage depuis la carte.
    op.create_table(
        "jetons_depot",
        _id(),
        sa.Column("nonce_hash", sa.Text(), nullable=False),
        sa.Column("etude_id", sa.BigInteger(), nullable=False),
        sa.Column("membre_id", sa.Text(), nullable=False),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consomme_at", sa.DateTime(timezone=True), nullable=True),
        _horodatage("created_at"),
        sa.ForeignKeyConstraint(
            ["etude_id"],
            ["etudes.id"],
            name=op.f("fk_jetons_depot_etude_id_etudes"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jetons_depot")),
        sa.UniqueConstraint("nonce_hash", name=op.f("uq_jetons_depot_nonce_hash")),
    )
    op.create_index(op.f("ix_jetons_depot_etude_id"), "jetons_depot", ["etude_id"])
    op.create_index(op.f("ix_jetons_depot_expire_at"), "jetons_depot", ["expire_at"])

    # ---------------------------------------------------------- incoherences (§4.9)
    op.create_table(
        "incoherences",
        _id(),
        sa.Column("nature", sa.Text(), nullable=False),
        sa.Column("hubspot_deal_id", sa.Text(), nullable=False),
        sa.Column("etude_id", sa.BigInteger(), nullable=True),
        _jsonb("details", nullable=True),
        _horodatage("detectee_at"),
        _horodatage("verifiee_at"),
        sa.Column("levee_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_incoherences")),
        sa.ForeignKeyConstraint(
            ["etude_id"], ["etudes.id"], name=op.f("fk_incoherences_etude_id"), ondelete="CASCADE"
        ),
        sa.CheckConstraint(
            "nature IN ('identifiant_en_double', 'numero_divergent', 'type_contradictoire', "
            "'transaction_introuvable', 'json_divergent', 'phasage_incoherent')",
            name=op.f("ck_incoherences_nature"),
        ),
    )
    # Une seule incohérence ouverte par nature et par transaction.
    op.create_index(
        "uq_incoherences_ouverte",
        "incoherences",
        ["nature", "hubspot_deal_id"],
        unique=True,
        postgresql_where=sa.text("levee_at IS NULL"),
    )
    op.create_index(op.f("ix_incoherences_etude_id"), "incoherences", ["etude_id"])
    op.create_index(op.f("ix_incoherences_hubspot_deal_id"), "incoherences", ["hubspot_deal_id"])
    op.create_index(op.f("ix_incoherences_levee_at"), "incoherences", ["levee_at"])

    # ------------------------------------------------------- liaisons_compte (§4.6)
    op.create_table(
        "liaisons_compte",
        _id(),
        sa.Column("hubspot_user_id", sa.Text(), nullable=False),
        sa.Column("membre_id", sa.Text(), nullable=False),
        sa.Column("methode", sa.Text(), nullable=False),
        _horodatage("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_liaisons_compte")),
        sa.CheckConstraint(
            "methode IN ('rapprochement_email', 'rapprochement_hubspot_id', 'sso')",
            name=op.f("ck_liaisons_compte_methode"),
        ),
        sa.UniqueConstraint("hubspot_user_id", name=op.f("uq_liaisons_compte_hubspot_user_id")),
        sa.UniqueConstraint("membre_id", name=op.f("uq_liaisons_compte_membre_id")),
    )

    # Liage du compte HubSpot par SSO : jetons à usage unique, purgés à échéance.
    op.create_table(
        "jetons_liage",
        _id(),
        sa.Column("nonce_hash", sa.Text(), nullable=False),
        sa.Column("hubspot_user_id", sa.Text(), nullable=False),
        sa.Column("email_hubspot", sa.Text(), nullable=True),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consomme_at", sa.DateTime(timezone=True), nullable=True),
        _horodatage("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jetons_liage")),
        sa.UniqueConstraint("nonce_hash", name=op.f("uq_jetons_liage_nonce_hash")),
    )
    op.create_index(op.f("ix_jetons_liage_expire_at"), "jetons_liage", ["expire_at"])

    # Anti-rejeu des actions de la carte.
    op.create_table(
        "empreintes_requetes_carte",
        _id(),
        sa.Column("empreinte", sa.Text(), nullable=False),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        _horodatage("created_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_empreintes_requetes_carte")),
        sa.UniqueConstraint("empreinte", name=op.f("uq_empreintes_requetes_carte_empreinte")),
    )
    op.create_index(
        op.f("ix_empreintes_requetes_carte_expire_at"), "empreintes_requetes_carte", ["expire_at"]
    )

    # Sessions de l'admin, jetons ETIC Members chiffrés au repos.
    op.create_table(
        "sessions_admin",
        _id(),
        sa.Column("cle_hash", sa.Text(), nullable=False),
        sa.Column("membre_id", sa.Text(), nullable=False),
        sa.Column("jeton_acces_chiffre", sa.Text(), nullable=False),
        sa.Column("jeton_rafraichissement_chiffre", sa.Text(), nullable=False),
        sa.Column("acces_expire_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expire_at", sa.DateTime(timezone=True), nullable=False),
        _horodatage("created_at"),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions_admin")),
        sa.UniqueConstraint("cle_hash", name=op.f("uq_sessions_admin_cle_hash")),
    )
    op.create_index(op.f("ix_sessions_admin_expire_at"), "sessions_admin", ["expire_at"])

    # ------------------------------------------------------ evenements_audit (§4.7)
    # Append-only : aucune FK vers les tables métier, les entrées survivent à la suppression de
    # leur cible. L'immuabilité est portée par les droits PostgreSQL, posés juste après.
    op.create_table(
        "evenements_audit",
        _id(),
        _horodatage("horodatage"),
        sa.Column("acteur_type", sa.Text(), nullable=False),
        sa.Column("acteur_id", sa.Text(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("cible_type", sa.Text(), nullable=False),
        sa.Column("cible_id", sa.Text(), nullable=False),
        _jsonb("details", nullable=True),
        sa.Column("correlation_id", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evenements_audit")),
        sa.CheckConstraint(
            "acteur_type IN ('membre', 'systeme')", name=op.f("ck_evenements_audit_acteur_type")
        ),
    )
    op.create_index(
        op.f("ix_evenements_audit_cible"), "evenements_audit", ["cible_type", "cible_id"]
    )
    op.create_index(
        op.f("ix_evenements_audit_correlation_id"), "evenements_audit", ["correlation_id"]
    )
    op.create_index(op.f("ix_evenements_audit_horodatage"), "evenements_audit", ["horodatage"])
    if _est_postgresql():
        _alerter_si_role_absent()
        op.execute(_SQL_IMMUABILITE_AUDIT)

    # ------------------------------------------------------------ parametres (§4.8)
    op.create_table(
        "parametres",
        sa.Column("cle", sa.Text(), nullable=False),
        _jsonb("valeur", nullable=False),
        _horodatage("updated_at"),
        sa.PrimaryKeyConstraint("cle", name=op.f("pk_parametres")),
    )


def downgrade() -> None:
    # Les index et les droits partent avec leur table.
    for table in (
        "parametres",
        "evenements_audit",
        "sessions_admin",
        "empreintes_requetes_carte",
        "jetons_liage",
        "liaisons_compte",
        "incoherences",
        "jetons_depot",
        "analyses_phasage",
        "documents",
        "etudes_json",
        "types_document_balises",
        "balises",
        "types_document_avenants",
        "types_document",
        "etudes",
    ):
        op.drop_table(table)
