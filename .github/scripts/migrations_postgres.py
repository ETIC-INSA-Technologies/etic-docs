"""Exercice des migrations Alembic sur un vrai PostgreSQL — job « migrations » de la CI.

La suite de tests crée le schéma par `create_all` sur SQLite : elle ne joue jamais une migration,
et ne voit donc ni les index que `0001_initial` crée en SQL explicite, ni le `REVOKE` qui rend le
journal d'audit immuable au niveau de la base (NFR-04, `DATABASE.md` §9). Ce script outille le job
qui comble ce trou, en trois sous-commandes :

- `provisionner` : rejoue sur l'instance de la CI le provisionnement d'ETIC Data
  (`docs/etic-data/README.md`) — base `eticdocs` possédée par `eticdocs_owner`, rôle runtime
  `eticdocs_app`, `ALTER DEFAULT PRIVILEGES` owner→app. Les migrations tournent donc, comme en
  production, avec un propriétaire **non superutilisateur** ;
- `verifier-tete` : après `alembic upgrade head`, contrôle dans le catalogue les contraintes et
  index de `0001` et de `0006` et ce que `0007` retire ou resserre, puis tente réellement
  `UPDATE`, `DELETE` et `TRUNCATE` sur `evenements_audit` avec le rôle applicatif — c'est la
  vérification de recette de `DATABASE.md` §9, automatisée — et vérifie que ce rôle écrit dans
  `jetons_liage`, créée après coup ;
- `verifier-vide` : après `alembic downgrade base`, exige qu'il ne reste que `alembic_version`,
  vide.

Connexions (URL libpq ; le préfixe SQLAlchemy `+psycopg` est accepté et retiré) :
`ADMIN_DATABASE_URL` (superutilisateur de l'instance de CI, pour `provisionner` seulement),
`DATABASE_URL_OWNER` et `DATABASE_URL` — les mêmes variables que lit Alembic.

Les noms vérifiés sont ceux de `0001_initial`, `0006` et `0007` (conventions de `DATABASE.md` §2),
relus à la tête : une migration ultérieure qui en supprime ou en renomme un doit mettre ces listes à
jour, et c'est voulu — c'est exactement le genre de changement qu'une revue doit voir passer.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from urllib.parse import urlsplit

import psycopg
from psycopg import errors, sql

ROLE_PROPRIETAIRE = "eticdocs_owner"
ROLE_APPLICATIF = "eticdocs_app"

#: Contraintes posées par `0001_initial` : nom → type attendu dans `pg_constraint.contype`.
CONTRAINTES_0001: dict[str, str] = {
    # CHECK
    "ck_etudes_numero_format": "c",  # élargie aux bons de commande par 0003, même nom
    "ck_types_document_famille": "c",
    "ck_types_document_role_destinataire": "c",
    "ck_etudes_json_payload_objet": "c",
    "ck_etudes_json_sync_source": "c",
    "ck_documents_statut": "c",
    "ck_liaisons_compte_methode": "c",
    "ck_evenements_audit_acteur_type": "c",
    # UNIQUE
    "uq_etudes_numero": "u",
    "uq_etudes_hubspot_deal_id": "u",
    "uq_types_document_code": "u",
    "uq_etudes_json_etude_id": "u",
    "uq_balises_type_cle": "u",
    "uq_documents_drive_file_id": "u",
    "uq_liaisons_compte_hubspot_user_id": "u",
    "uq_liaisons_compte_membre_id": "u",
}

#: Contraintes posées par `0006` (`jetons_liage`). `ck_liaisons_compte_methode`, reposée par la
#: même migration avec une valeur de plus, garde son nom : elle reste vérifiée ci-dessus.
CONTRAINTES_0006: dict[str, str] = {
    "pk_jetons_liage": "p",
    "uq_jetons_liage_nonce_hash": "u",
}

#: Index de `0001_initial` : nom → fragments attendus dans `pg_indexes.indexdef`. Les trois
#: derniers sont écrits en SQL brut, hors métadonnées : aucun test SQLite ne les a jamais vus.
#: `ix_etudes_json_schema_version`, créé par `0001` et supprimé par `0007`, est dans
#: `INDEX_SUPPRIMES`.
INDEX_0001: dict[str, tuple[str, ...]] = {
    "ix_documents_etude_id": ("documents", "etude_id"),
    "ix_documents_type_document_id": ("documents", "type_document_id"),
    "ix_documents_statut": ("documents", "statut"),
    "ix_evenements_audit_cible": ("evenements_audit", "cible_type", "cible_id"),
    "ix_evenements_audit_horodatage": ("evenements_audit", "horodatage"),
    "ix_evenements_audit_correlation_id": ("evenements_audit", "correlation_id"),
    "ix_etudes_json_payload": ("etudes_json", "USING gin", "jsonb_path_ops"),
    "ix_etudes_json_date_signature": ("etudes_json", "'dates'", "'signature'"),
    "ix_etudes_json_date_fin": ("etudes_json", "'dates'", "'fin_etude'"),
}

#: Index de `0006` : purge des jetons de liage échus.
INDEX_0006: dict[str, tuple[str, ...]] = {
    "ix_jetons_liage_expire_at": ("jetons_liage", "expire_at"),
}

#: Index supprimés par une migration ultérieure : leur retour à la tête serait une régression.
INDEX_SUPPRIMES: tuple[str, ...] = ("ix_etudes_json_schema_version",)

#: Colonnes que `0007` passe en `NOT NULL` : `(table, colonne)`.
COLONNES_NOT_NULL_0007: tuple[tuple[str, str], ...] = (
    ("sessions_admin", "jeton_rafraichissement_chiffre"),
)

#: Colonnes supprimées par `0007` : `(table, colonne)`.
COLONNES_SUPPRIMEES_0007: tuple[tuple[str, str], ...] = (
    ("liaisons_compte", "derniere_utilisation_at"),
)


def _url(variable: str) -> str:
    valeur = os.environ.get(variable, "").strip()
    if not valeur:
        sys.exit(f"::error::{variable} n'est pas définie.")
    return valeur.replace("postgresql+psycopg://", "postgresql://", 1)


def _mot_de_passe(url: str) -> str:
    mot_de_passe = urlsplit(url).password
    if not mot_de_passe:
        sys.exit("::error::URL sans mot de passe : impossible de créer le rôle correspondant.")
    return mot_de_passe


def provisionner() -> None:
    """Base et rôles comme sur ETIC Data (`docs/etic-data/README.md`, « Administration »)."""
    url_proprietaire = _url("DATABASE_URL_OWNER")
    url_applicatif = _url("DATABASE_URL")
    base = urlsplit(url_proprietaire).path.lstrip("/")

    with psycopg.connect(_url("ADMIN_DATABASE_URL"), autocommit=True) as admin:
        for role, url in ((ROLE_PROPRIETAIRE, url_proprietaire), (ROLE_APPLICATIF, url_applicatif)):
            admin.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
                ).format(sql.Identifier(role), sql.Literal(_mot_de_passe(url)))
            )
        admin.execute(
            sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8'").format(
                sql.Identifier(base), sql.Identifier(ROLE_PROPRIETAIRE)
            )
        )
        admin.execute(
            sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(sql.Identifier(base))
        )
        admin.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
                sql.Identifier(base),
                sql.Identifier(ROLE_PROPRIETAIRE),
                sql.Identifier(ROLE_APPLICATIF),
            )
        )

    # Les droits par défaut se posent **en tant que** propriétaire, dans sa base.
    with psycopg.connect(url_proprietaire, autocommit=True) as proprietaire:
        proprietaire.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(ROLE_APPLICATIF))
        )
        proprietaire.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
            ).format(sql.Identifier(ROLE_APPLICATIF))
        )
        proprietaire.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {}"
            ).format(sql.Identifier(ROLE_APPLICATIF))
        )
    _ecrire(f"Base {base!r} et rôles {ROLE_PROPRIETAIRE!r} / {ROLE_APPLICATIF!r} provisionnés.")


def _refuse(connexion: psycopg.Connection, requete: str) -> bool:
    """Vrai si PostgreSQL refuse `requete` pour défaut de privilège — et rien d'autre."""
    try:
        connexion.execute(requete)
    except errors.InsufficientPrivilege:
        return True
    return False


def verifier_tete() -> None:
    echecs: list[str] = []

    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        contraintes = dict(
            proprietaire.execute(
                "SELECT c.conname, c.contype FROM pg_constraint c "
                "JOIN pg_namespace n ON n.oid = c.connamespace WHERE n.nspname = 'public'"
            ).fetchall()
        )
        for nom, attendu in {**CONTRAINTES_0001, **CONTRAINTES_0006}.items():
            trouve = contraintes.get(nom)
            if trouve != attendu:
                echecs.append(f"contrainte {nom} : attendu contype={attendu!r}, trouvé {trouve!r}")

        index = dict(
            proprietaire.execute(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
            ).fetchall()
        )
        for nom, fragments in {**INDEX_0001, **INDEX_0006}.items():
            definition = index.get(nom)
            if definition is None:
                echecs.append(f"index {nom} absent")
                continue
            manquants = [fragment for fragment in fragments if fragment not in definition]
            if manquants:
                echecs.append(f"index {nom} : {manquants} absents de « {definition} »")
        for nom in INDEX_SUPPRIMES:
            if nom in index:
                echecs.append(f"index {nom} présent alors qu'une migration le supprime")

        colonnes = {
            (table, colonne): nullable
            for table, colonne, nullable in proprietaire.execute(
                "SELECT table_name, column_name, is_nullable FROM information_schema.columns "
                "WHERE table_schema = 'public'"
            ).fetchall()
        }
        for cle in COLONNES_NOT_NULL_0007:
            if colonnes.get(cle) != "NO":
                trouve = colonnes.get(cle)
                echecs.append(f"colonne {'.'.join(cle)} : attendue NOT NULL, trouvé {trouve!r}")
        for cle in COLONNES_SUPPRIMEES_0007:
            if cle in colonnes:
                echecs.append(f"colonne {'.'.join(cle)} présente alors que 0007 la supprime")

    # NFR-04 au niveau base : c'est le rôle applicatif qui essaie, pas un contrôle du catalogue.
    # `WHERE false` suffit : le privilège est contrôlé avant toute lecture de ligne.
    with psycopg.connect(_url("DATABASE_URL"), autocommit=True) as applicatif:
        for requete in (
            "UPDATE evenements_audit SET action = action WHERE false",
            "DELETE FROM evenements_audit WHERE false",
            "TRUNCATE evenements_audit",
        ):
            if not _refuse(applicatif, requete):
                echecs.append(f"{ROLE_APPLICATIF} peut exécuter : {requete}")
        applicatif.execute("SELECT count(*) FROM evenements_audit")
        with applicatif.transaction(force_rollback=True):
            applicatif.execute(
                "INSERT INTO evenements_audit (acteur_type, action, cible_type, cible_id) "
                "VALUES ('systeme', 'ci.verification', 'ci', '0')"
            )
        # `jetons_liage` (0006) n'a aucun `GRANT` explicite : ce sont les droits par défaut
        # owner→app qui doivent permettre au runtime d'y écrire, d'y réclamer et d'y purger.
        with applicatif.transaction(force_rollback=True):
            applicatif.execute(
                "INSERT INTO jetons_liage (nonce_hash, hubspot_user_id, expire_at) "
                "VALUES ('ci', '0', now())"
            )
            applicatif.execute(
                "UPDATE jetons_liage SET consomme_at = now() WHERE nonce_hash = 'ci'"
            )
            applicatif.execute("DELETE FROM jetons_liage WHERE expire_at <= now()")

    _conclure(
        echecs,
        "Contraintes, index, immuabilité du journal d'audit et droits sur jetons_liage vérifiés "
        "à la tête.",
    )


def verifier_vide() -> None:
    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        tables = [
            nom
            for (nom,) in proprietaire.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
            ).fetchall()
        ]
        echecs = [
            f"table {nom} restante après downgrade" for nom in tables if nom != "alembic_version"
        ]
        if "alembic_version" in tables:
            (revisions,) = proprietaire.execute("SELECT count(*) FROM alembic_version").fetchone()
            if revisions:
                echecs.append(f"alembic_version porte encore {revisions} révision(s)")
    _conclure(echecs, "Schéma vide après downgrade base.")


def _ecrire(ligne: str) -> None:
    """Sortie du job : `::error::` en tête de ligne devient une annotation GitHub Actions."""
    sys.stdout.write(f"{ligne}\n")


def _conclure(echecs: list[str], succes: str) -> None:
    if echecs:
        for echec in echecs:
            _ecrire(f"::error::{echec}")
        sys.exit(1)
    _ecrire(succes)


COMMANDES: dict[str, Callable[[], None]] = {
    "provisionner": provisionner,
    "verifier-tete": verifier_tete,
    "verifier-vide": verifier_vide,
}


if __name__ == "__main__":
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument("commande", choices=COMMANDES)
    COMMANDES[analyseur.parse_args().commande]()
