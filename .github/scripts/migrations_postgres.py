"""Exercice des migrations Alembic sur un vrai PostgreSQL — job « migrations » de la CI.

La suite de tests crée le schéma par `create_all` sur SQLite : elle ne joue jamais une migration,
et ne voit donc ni les index que le schéma de départ (`0026`) crée en SQL explicite, ni le
`REVOKE` qui rend le journal d'audit immuable au niveau de la base (NFR-04, `DATABASE.md` §9). Ce
script outille le job qui comble ce trou, en quatre sous-commandes :

- `provisionner` : rejoue sur l'instance de la CI le provisionnement d'ETIC Data
  (`docs/etic-data/README.md`) — base `eticdocs` possédée par `eticdocs_owner`, rôle runtime
  `eticdocs_app`, `ALTER DEFAULT PRIVILEGES` owner→app. Les migrations tournent donc, comme en
  production, avec un propriétaire **non superutilisateur** ;
- `verifier-tete` : après `alembic upgrade head`, compare le catalogue aux métadonnées des
  modèles, dans les deux sens — tables, colonnes et nullabilité, contraintes (nom et sorte) et
  `ON DELETE` des clés étrangères, index, listes fermées (`CHECK … IN (…)`) et prédicats d'index
  partiels —, plus les index écrits en SQL brut, hors métadonnées ; tente réellement `UPDATE`,
  `DELETE` et `TRUNCATE` sur `evenements_audit` avec le rôle applicatif — c'est la vérification
  de recette de `DATABASE.md` §9, automatisée — et vérifie que ce rôle écrit, sans `GRANT`
  explicite, dans les tables que seuls les droits par défaut lui ouvrent (`jetons_liage`,
  `analyses_phasage`, `jetons_depot`, `empreintes_requetes_carte`) ; éprouve
  `documents.document_parent_id` (`NO ACTION`) : un parent ne se supprime pas seul, mais un
  `DELETE` qui emporte aussi ses avenants passe ; éprouve enfin le référentiel des balises : clé
  unique, et rattachements retirés en cascade avec la balise ou le type ;
- `verifier-vide` : après `alembic downgrade base`, exige qu'il ne reste que `alembic_version`,
  vide ;
- `cycle-json` : la dernière migration de version du JSON d'étude (MET-07) est jouée **sur des
  données** — base amenée à la révision qui la précède, payloads écrits dans la version
  précédente, `upgrade` puis relecture par le schéma courant, `downgrade` puis retour attendu
  exigé ; la reprise des titres de balises (0050) y est éprouvée de même (`BALISES_TITREES`) ;
  les lignes semées sont ensuite retirées. Alembic y est appelé en sous-processus : la
  CI et `scripts/tester-migration.sh` jouent la même séquence.

Connexions (URL libpq ; le préfixe SQLAlchemy `+psycopg` est accepté et retiré) :
`ADMIN_DATABASE_URL` (superutilisateur de l'instance de CI, pour `provisionner` seulement),
`DATABASE_URL_OWNER` et `DATABASE_URL` — les mêmes variables que lit Alembic.

**Les modèles font foi.** Le schéma attendu est lu dans les métadonnées SQLAlchemy, jamais
recopié : une migration qui fait diverger la base des modèles échoue ici. Seuls trois index sont
listés (`INDEX_SQL_BRUT`), parce qu'ils n'existent qu'en SQL brut. Types et valeurs par défaut
des colonnes ne sont pas comparés.

**Listes fermées.** Une valeur ajoutée à une constante de `app/core/constants.py` (natures
d'incohérence, familles, états d'analyse, formats de balise, origines…) passe la suite de tests,
qui crée son schéma par `create_all` depuis les modèles ; sans la migration qui élargit le `CHECK`,
elle échouerait en production à la première écriture. Le contrôle est **générique** : toute
`CheckConstraint` de la forme `<colonne> IN (…)` des métadonnées est comparée, valeur par valeur,
à la contrainte de même nom à la tête. Aucune liste n'est recopiée ici.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import sqlalchemy as sa

# `psycopg` est importé par les fonctions qui se connectent, pas ici : la suite du backend
# charge ce module pour ses comparaisons pures (`test_migrations_postgres.py`), sans base, et
# l'import de psycopg y coûtait 0,1 à 0,3 s. Le job 5 l'importe au premier appel, au même effet.
if TYPE_CHECKING:
    import psycopg

#: Le `backend/` de **ce** checkout, avant toute installation éditable : dans un worktree, le
#: paquet installé est celui du checkout principal, et comparer la base à ses modèles ne
#: vérifierait pas les migrations du worktree.
RACINE_BACKEND = Path(__file__).resolve().parents[2] / "backend"

ROLE_PROPRIETAIRE = "eticdocs_owner"
ROLE_APPLICATIF = "eticdocs_app"

#: Index écrits en SQL brut par le schéma de départ (`0026`), hors métadonnées — `create_all`
#: casserait sur SQLite : nom → fragments attendus dans `pg_indexes.indexdef`. Les autres index
#: sont lus dans les modèles (`index_du_modele`) ; le prédicat d'un index partiel, qu'aucun test
#: n'exerce (la suite tourne sur la variante `sqlite_where`), est comparé valeur par valeur par
#: `predicats_partiels_du_modele`, et éprouvé par insertion dans `_ecrire_dans_les_tables_du_lot2`.
INDEX_SQL_BRUT: dict[str, tuple[str, ...]] = {
    "ix_etudes_json_payload": (" ON public.etudes_json ", "USING gin", "jsonb_path_ops"),
    "ix_etudes_json_date_signature": (" ON public.etudes_json ", "'dates'", "'signature'"),
    "ix_etudes_json_date_fin": (" ON public.etudes_json ", "'dates'", "'fin_etude'"),
}

# --- JSON d'étude : la dernière migration de version, jouée sur des données ------------------
#
# À reporter à chaque nouvelle version du JSON d'étude (MET-07, `DATABASE.md` §8) : révision
# qui précède sa migration, version qu'elle convertit, payloads semés dans cette version.

#: Révision qui précède la migration de la version courante du JSON d'étude (`0043`).
REVISION_AVANT_JSON = "0042"
#: Version que cette migration convertit.
VERSION_JSON_PRECEDENTE = 5
_SYNC = {"synchronise_le": "2026-10-30T08:00:00+00:00"}

#: Études semées en `REVISION_AVANT_JSON` : `(numero, type_contrat, titre, cadre, payload)`.
#: Les formes que la production peut porter : une étude au montant total sans frais renseigné,
#: une convention cadre sans titre ni synchronisation, un bon de commande au montant vide.
ETUDES_SEMEES: tuple[tuple[str, str, str | None, str | None, dict[str, object]], ...] = (
    (
        "9001",
        "CE",
        "Refonte",
        None,
        {
            "schema_version": VERSION_JSON_PRECEDENTE,
            "etude": {
                "numero": "9001",
                "hubspot_deal_id": "CI-9001",
                "type_contrat": "CE",
                "titre": "Refonte",
            },
            "transaction": {
                "montant": 1000.0,
                "total_signe_sans_frais": 800.0,
                "montant_frais_gestion": 180.0,
                "montant_eco_participation": 20.0,
            },
            "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 2, "prix_jeh": 400.0}],
            "sync": _SYNC,
        },
    ),
    (
        "9002",
        "CC",
        None,
        None,
        {
            "schema_version": VERSION_JSON_PRECEDENTE,
            "etude": {
                "numero": "9002",
                "hubspot_deal_id": "CI-9002",
                "type_contrat": "CC",
                "titre": None,
            },
        },
    ),
    (
        "90021",
        "BC",
        "Lot 1",
        "9002",
        {
            "schema_version": VERSION_JSON_PRECEDENTE,
            "etude": {
                "numero": "90021",
                "hubspot_deal_id": "CI-90021",
                "type_contrat": "BC",
                "titre": "Lot 1",
            },
            "transaction": {"montant": None, "total_signe_sans_frais": None},
            "sync": _SYNC,
        },
    ),
)


#: Ce que la migration 0043 renomme hors du JSON : la clé de correspondance HubSpot que le seed
#: posait (sa valeur devient le défaut, elle disparaît) et une balise lue sous l'ancien nom.
PARAMETRE_SEME = (
    "hubspot.propriete_transaction.total_signe_sans_frais",
    "montant_total_sans_frais",
)
BALISE_SEMEE = ("ci.montant_sans_frais", "transaction.total_signe_sans_frais")
SOURCE_RENOMMEE = "transaction.montant_total_sans_frais"

#: Ce que la migration 0050 reprend : `(clé, description semée, titre et description attendus
#: après elle, description attendue après son downgrade)`. Ses fonctions SQL (`replace`, `trim`,
#: `substr`) sont jouées ici sur PostgreSQL, le test du dépôt ne les jouant que sous SQLite.
BALISES_TITREES = (
    ("ci.titre_simple", "Numéro d'étude ", ("Numéro d'étude", None), "Numéro d'étude"),
    (
        "ci.titre_lignes",
        " Montant\r\n\r\nsans frais\n",
        ("Montant sans frais", " Montant\r\n\r\nsans frais\n"),
        " Montant\r\n\r\nsans frais\n",
    ),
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
    import psycopg
    from psycopg import sql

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
    from psycopg import errors

    try:
        connexion.execute(requete)
    except errors.InsufficientPrivilege:
        return True
    return False


# --- Listes fermées : métadonnées des modèles ↔ catalogue ----------------------------------

#: `<colonne> IN (<littéraux>)`, la forme que produit `app.models.base.check_in` — et elle seule :
#: une contrainte qui combine plusieurs conditions (`ck_etudes_numero_format`) n'est pas une liste.
_LISTE_FERMEE = re.compile(r"\s*\w+ IN \((?P<valeurs>'[^()]*')\)\s*", re.DOTALL)
_LITTERAL = re.compile(r"'((?:[^']|'')*)'")


def valeurs_litterales(expression: str) -> frozenset[str]:
    """Littéraux SQL d'une expression — `'a'::text` comme `'a'`, `''` dédoublé."""
    return frozenset(valeur.replace("''", "'") for valeur in _LITTERAL.findall(expression))


def _metadonnees() -> sa.MetaData:
    """Métadonnées des modèles **de ce checkout** (voir `RACINE_BACKEND`)."""
    sys.path.insert(0, str(RACINE_BACKEND))
    from app.models import Base

    return Base.metadata


def listes_check_du_modele(metadonnees: sa.MetaData | None = None) -> dict[str, frozenset[str]]:
    """Nom de chaque `CHECK … IN (…)` des modèles → ensemble des valeurs admises."""

    listes: dict[str, frozenset[str]] = {}
    for table in (metadonnees or _metadonnees()).tables.values():
        for contrainte in table.constraints:
            if not isinstance(contrainte, sa.CheckConstraint):
                continue
            correspondance = _LISTE_FERMEE.fullmatch(str(contrainte.sqltext))
            if correspondance:
                listes[str(contrainte.name)] = valeurs_litterales(correspondance["valeurs"])
    return listes


def predicats_partiels_du_modele(
    metadonnees: sa.MetaData | None = None,
) -> dict[str, frozenset[str]]:
    """Nom de chaque index partiel PostgreSQL des modèles → littéraux de son prédicat."""
    predicats: dict[str, frozenset[str]] = {}
    for table in (metadonnees or _metadonnees()).tables.values():
        for index in table.indexes:
            predicat = index.dialect_options["postgresql"].get("where")
            if predicat is not None:
                predicats[str(index.name)] = valeurs_litterales(str(predicat))
    return predicats


def comparer_listes(
    attendues: dict[str, frozenset[str]], en_base: dict[str, str], *, objet: str
) -> list[str]:
    """Écarts entre les listes des modèles et les définitions relues dans le catalogue."""
    echecs: list[str] = []
    for nom, valeurs in sorted(attendues.items()):
        definition = en_base.get(nom)
        if definition is None:
            echecs.append(f"{objet} {nom} absent de la base")
            continue
        trouvees = valeurs_litterales(definition)
        if trouvees != valeurs:
            echecs.append(
                f"{objet} {nom} : manquantes en base {sorted(valeurs - trouvees)}, "
                f"en trop {sorted(trouvees - valeurs)} — une constante a changé sans migration ?"
            )
    return echecs


# --- Colonnes et contraintes : métadonnées des modèles ↔ catalogue --------------------------

#: `pg_constraint.contype` de chaque sorte de contrainte des métadonnées.
_CONTYPE: dict[type[sa.Constraint], str] = {
    sa.PrimaryKeyConstraint: "p",
    sa.UniqueConstraint: "u",
    sa.ForeignKeyConstraint: "f",
    sa.CheckConstraint: "c",
}
#: `ON DELETE` des métadonnées → `pg_constraint.confdeltype` (`NO ACTION` par défaut).
_CONFDELTYPE: dict[str, str] = {
    "NO ACTION": "a",
    "RESTRICT": "r",
    "CASCADE": "c",
    "SET NULL": "n",
    "SET DEFAULT": "d",
}


def colonnes_du_modele(metadonnees: sa.MetaData | None = None) -> dict[tuple[str, str], bool]:
    """`(table, colonne)` de chaque colonne des modèles → nullable."""
    return {
        (table.name, colonne.name): bool(colonne.nullable)
        for table in (metadonnees or _metadonnees()).tables.values()
        for colonne in table.columns
    }


def contraintes_du_modele(
    metadonnees: sa.MetaData | None = None,
) -> dict[str, tuple[str, str | None]]:
    """Nom de chaque contrainte des modèles → `(contype, confdeltype)` attendus ; le second
    n'a de sens que pour une clé étrangère (`None` sinon)."""
    contraintes: dict[str, tuple[str, str | None]] = {}
    for table in (metadonnees or _metadonnees()).tables.values():
        for contrainte in table.constraints:
            suppression = None
            if isinstance(contrainte, sa.ForeignKeyConstraint):
                suppression = _CONFDELTYPE[(contrainte.ondelete or "NO ACTION").upper()]
            contraintes[str(contrainte.name)] = (_CONTYPE[type(contrainte)], suppression)
    return contraintes


def index_du_modele(metadonnees: sa.MetaData | None = None) -> dict[str, tuple[str, ...]]:
    """Nom de chaque index des modèles → fragments attendus dans `pg_indexes.indexdef` : sa
    table, `UNIQUE` s'il l'est, et ses colonnes (une expression n'est pas détaillée)."""
    return {
        str(index.name): (
            f" ON public.{table.name} ",
            *(("UNIQUE INDEX",) if index.unique else ()),
            *(colonne.name for colonne in index.columns),
        )
        for table in (metadonnees or _metadonnees()).tables.values()
        for index in table.indexes
    }


def comparer_index(
    attendus: dict[str, tuple[str, ...]], en_base: dict[str, str], *, des_contraintes: set[str]
) -> list[str]:
    """Index absents de la base ou d'une autre forme, et index en base que ni les modèles, ni
    `INDEX_SQL_BRUT`, ni une contrainte (clé primaire, unicité) ne déclarent."""
    echecs: list[str] = []
    for nom, fragments in sorted(attendus.items()):
        definition = en_base.get(nom)
        if definition is None:
            echecs.append(f"index {nom} absent de la base")
            continue
        manquants = [fragment for fragment in fragments if fragment not in definition]
        if manquants:
            echecs.append(f"index {nom} : {manquants} absents de « {definition} »")
    echecs += [
        f"index {nom} en base, absent des modèles"
        for nom in sorted(en_base.keys() - attendus.keys() - des_contraintes)
    ]
    return echecs


def comparer_colonnes(
    attendues: dict[tuple[str, str], bool], en_base: dict[tuple[str, str], bool]
) -> list[str]:
    """Tables et colonnes absentes ou en trop, et nullabilités différentes ; `alembic_version`,
    la table d'Alembic, n'est pas comparée."""
    tables = {table for table, _ in attendues}
    en_base = {cle: nullable for cle, nullable in en_base.items() if cle[0] != "alembic_version"}
    echecs = [
        f"table {table} en base, absente des modèles"
        for table in sorted({table for table, _ in en_base} - tables)
    ]
    echecs += [
        f"colonne {table}.{colonne} absente de la base"
        for table, colonne in sorted(attendues.keys() - en_base.keys())
    ]
    echecs += [
        f"colonne {table}.{colonne} en base, absente des modèles"
        for table, colonne in sorted(en_base.keys() - attendues.keys())
        if table in tables
    ]
    for cle in sorted(attendues.keys() & en_base.keys()):
        if attendues[cle] != en_base[cle]:
            attendu = "nullable" if attendues[cle] else "NOT NULL"
            echecs.append(f"colonne {'.'.join(cle)} : attendue {attendu} comme dans les modèles")
    return echecs


def comparer_contraintes(
    attendues: dict[str, tuple[str, str | None]], en_base: dict[str, tuple[str, str]]
) -> list[str]:
    """Contraintes des modèles absentes de la base, d'une autre sorte, ou dont la clé
    étrangère ne supprime pas comme le modèle le déclare ; contraintes en base que les modèles
    ne déclarent pas. Les `NOT NULL` que PostgreSQL 18 range aussi dans `pg_constraint`
    (`contype = 'n'`) relèvent des colonnes, et la clé d'`alembic_version` d'Alembic."""
    echecs: list[str] = []
    for nom, (sorte, suppression) in sorted(attendues.items()):
        trouvee = en_base.get(nom)
        if trouvee is None:
            echecs.append(f"contrainte {nom} des modèles absente de la base")
        elif trouvee[0] != sorte:
            echecs.append(f"contrainte {nom} : contype={trouvee[0]!r} en base, {sorte!r} attendu")
        elif suppression is not None and trouvee[1] != suppression:
            echecs.append(
                f"clé {nom} : confdeltype={trouvee[1]!r} en base, {suppression!r} dans les modèles"
            )
    echecs += [
        f"contrainte {nom} en base, absente des modèles"
        for nom in sorted(en_base.keys() - attendues.keys())
        if en_base[nom][0] != "n" and nom != "alembic_version_pkc"
    ]
    return echecs


def _ecrire_dans_les_tables_du_lot2(applicatif: psycopg.Connection, echecs: list[str]) -> None:
    """Le rôle applicatif écrit dans les tables du Lot 2, que rien n'a `GRANT`ées.

    Tout se passe dans une transaction annulée : la base de la CI ressort intacte. L'étude
    créée pour l'occasion porte les clés étrangères ; l'unicité est éprouvée au passage — une
    seconde analyse sur la même étude est refusée, même close (cahier §15.40).
    """
    from psycopg import errors

    with applicatif.transaction(force_rollback=True):
        (etude_id,) = applicatif.execute(
            "INSERT INTO etudes (numero, type_contrat, hubspot_deal_id) "
            "VALUES ('9999', 'CE', 'ci-migrations') RETURNING id"
        ).fetchone()
        analyse = (
            "INSERT INTO analyses_phasage (etude_id, etat, ecarts, drive_file_id, source, "
            "fichier_depose, nom_fichier, membre_id, nb_appels_ia, consommation_entree, "
            "consommation_sortie) "
            "VALUES (%s, %s, '[]', 'ci', 'phasage', true, 'ci.pdf', 'ci', 0, 0, 0) RETURNING id"
        )
        (analyse_id,) = applicatif.execute(analyse, (etude_id, "en_cours")).fetchone()
        try:
            with applicatif.transaction():
                applicatif.execute(analyse, (etude_id, "appliquee"))
            echecs.append("uq_analyses_phasage_etude_id admet deux analyses pour une étude")
        except errors.UniqueViolation:
            pass
        applicatif.execute(
            "UPDATE analyses_phasage SET etat = 'abandonnee' WHERE id = %s", (analyse_id,)
        )
        applicatif.execute("DELETE FROM analyses_phasage WHERE etude_id = %s", (etude_id,))

        applicatif.execute(
            "INSERT INTO jetons_depot (nonce_hash, etude_id, membre_id, expire_at) "
            "VALUES ('ci', %s, 'ci', now())",
            (etude_id,),
        )
        applicatif.execute("UPDATE jetons_depot SET consomme_at = now() WHERE nonce_hash = 'ci'")
        applicatif.execute("DELETE FROM jetons_depot WHERE expire_at <= now()")

        applicatif.execute(
            "INSERT INTO empreintes_requetes_carte (empreinte, expire_at) VALUES ('ci', now())"
        )
        applicatif.execute(
            "UPDATE empreintes_requetes_carte SET expire_at = now() WHERE empreinte = 'ci'"
        )
        applicatif.execute("DELETE FROM empreintes_requetes_carte WHERE expire_at <= now()")


def _supprimer_des_avenants(applicatif: psycopg.Connection, echecs: list[str]) -> None:
    """`documents.document_parent_id` en `NO ACTION` : un document d'origine ne se
    supprime pas seul, mais un `DELETE` qui emporte aussi ses avenants passe — celui de la
    suppression d'une étude (`services/suppression_etude.py`), où le parent part le premier.

    Transaction annulée, comme `_ecrire_dans_les_tables_du_lot2`.
    """
    from psycopg import errors

    with applicatif.transaction(force_rollback=True):
        (etude_id,) = applicatif.execute(
            "INSERT INTO etudes (numero, type_contrat, hubspot_deal_id) "
            "VALUES ('9998', 'CE', 'ci-avenants') RETURNING id"
        ).fetchone()
        (type_id,) = applicatif.execute(
            "INSERT INTO types_document (code, libelle, famille, role_destinataire) "
            "VALUES ('CI', 'CI', 'contractuel', 'signataire') RETURNING id"
        ).fetchone()
        (parent_id,) = applicatif.execute(
            "INSERT INTO documents (etude_id, type_document_id, drive_file_id, nom_fichier, "
            "statut, signe_le) VALUES (%s, %s, 'ci-parent', 'ci-parent', 'signe', "
            "current_date) RETURNING id",
            (etude_id, type_id),
        ).fetchone()
        applicatif.execute(
            "INSERT INTO documents (etude_id, type_document_id, drive_file_id, nom_fichier, "
            "statut, document_parent_id) VALUES (%s, %s, 'ci-avenant', 'ci-avenant', "
            "'brouillon', %s)",
            (etude_id, type_id, parent_id),
        )
        try:
            with applicatif.transaction():
                applicatif.execute("DELETE FROM documents WHERE id = %s", (parent_id,))
            echecs.append("fk_documents_document_parent_id laisse supprimer un parent seul")
        except errors.ForeignKeyViolation:
            pass
        try:
            with applicatif.transaction():
                applicatif.execute("DELETE FROM documents WHERE etude_id = %s", (etude_id,))
        except errors.ForeignKeyViolation as erreur:
            echecs.append(f"un DELETE qui emporte parent et avenants est refusé : {erreur}")


def _retirer_une_balise(applicatif: psycopg.Connection, echecs: list[str]) -> None:
    """`types_document_balises` : le rôle applicatif y écrit sans `GRANT` explicite, une
    clé de balise ne se répète pas, et les deux `CASCADE` retirent le rattachement — balise
    supprimée (`services/balises.py::supprimer`) comme type supprimé.

    Transaction annulée, comme `_ecrire_dans_les_tables_du_lot2`.
    """
    from psycopg import errors

    with applicatif.transaction(force_rollback=True):
        (type_id,) = applicatif.execute(
            "INSERT INTO types_document (code, libelle, famille, role_destinataire) "
            "VALUES ('CIB', 'CIB', 'contractuel', 'signataire') RETURNING id"
        ).fetchone()
        balises = [
            applicatif.execute(
                "INSERT INTO balises (cle, titre, source) VALUES (%s, %s, 'etude.numero') "
                "RETURNING id",
                (cle, cle),
            ).fetchone()[0]
            for cle in ("ci_retiree", "ci_gardee")
        ]
        for balise_id in balises:
            applicatif.execute(
                "INSERT INTO types_document_balises (type_document_id, balise_id) VALUES (%s, %s)",
                (type_id, balise_id),
            )
        try:
            with applicatif.transaction():
                applicatif.execute(
                    "INSERT INTO balises (cle, titre, source) "
                    "VALUES ('ci_retiree', 'ci_retiree', 'etude.titre')"
                )
            echecs.append("uq_balises_cle admet deux balises de même clé")
        except errors.UniqueViolation:
            pass
        applicatif.execute("DELETE FROM balises WHERE id = %s", (balises[0],))
        (restants,) = applicatif.execute(
            "SELECT count(*) FROM types_document_balises WHERE type_document_id = %s", (type_id,)
        ).fetchone()
        if restants != 1:
            echecs.append(f"une balise supprimée laisse {restants - 1} rattachement(s) orphelin(s)")
        applicatif.execute("DELETE FROM types_document WHERE id = %s", (type_id,))
        (restants,) = applicatif.execute(
            "SELECT count(*) FROM types_document_balises WHERE type_document_id = %s", (type_id,)
        ).fetchone()
        if restants:
            echecs.append("un type supprimé laisse ses rattachements de balises")


def verifier_tete() -> None:
    import psycopg

    echecs: list[str] = []

    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        lignes = proprietaire.execute(
            "SELECT c.conname, c.contype, c.confdeltype, pg_get_constraintdef(c.oid) "
            "FROM pg_constraint c "
            "JOIN pg_namespace n ON n.oid = c.connamespace WHERE n.nspname = 'public'"
        ).fetchall()
        metadonnees = _metadonnees()
        definitions = {nom: definition for nom, _, _, definition in lignes}
        echecs += comparer_listes(listes_check_du_modele(metadonnees), definitions, objet="CHECK")
        echecs += comparer_contraintes(
            contraintes_du_modele(metadonnees),
            {nom: (type_, sup) for nom, type_, sup, _ in lignes},
        )
        echecs += comparer_colonnes(
            colonnes_du_modele(metadonnees),
            {
                (table, colonne): nullable == "YES"
                for table, colonne, nullable in proprietaire.execute(
                    "SELECT table_name, column_name, is_nullable FROM information_schema.columns "
                    "WHERE table_schema = 'public'"
                ).fetchall()
            },
        )

        index = dict(
            proprietaire.execute(
                "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
            ).fetchall()
        )
        predicats = {
            nom: definition.split(" WHERE ", 1)[1]
            for nom, definition in index.items()
            if " WHERE " in definition
        }
        echecs += comparer_listes(
            predicats_partiels_du_modele(metadonnees), predicats, objet="index partiel"
        )
        echecs += comparer_index(
            {**index_du_modele(metadonnees), **INDEX_SQL_BRUT},
            index,
            des_contraintes={nom for nom, type_, _, _ in lignes if type_ in "pu"},
        )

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
        # `jetons_liage` n'a aucun `GRANT` explicite : ce sont les droits par défaut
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
        _ecrire_dans_les_tables_du_lot2(applicatif, echecs)
        _supprimer_des_avenants(applicatif, echecs)
        _retirer_une_balise(applicatif, echecs)

    _conclure(
        echecs,
        "Colonnes, contraintes, listes fermées, index, immuabilité du journal d'audit et droits "
        "du rôle applicatif sur les tables créées après coup vérifiés à la tête.",
    )


def verifier_vide() -> None:
    import psycopg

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


# --- JSON d'étude : migration de version sur données semées --------------------------------


def _alembic(*arguments: str) -> None:
    """`alembic …` dans le `backend/` de ce checkout, avec l'interpréteur courant."""
    _ecrire(f"alembic {' '.join(arguments)}")
    resultat = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments], cwd=RACINE_BACKEND, check=False
    )
    if resultat.returncode:
        sys.exit(resultat.returncode)


def cycle_json() -> None:
    """Dernière migration de version du JSON d'étude, aller-retour sur des données semées.

    Part d'une base vide (juste provisionnée, ou après `downgrade base`) et la rend vide : les
    étapes suivantes du job jouent sur une base neuve."""
    _alembic("upgrade", REVISION_AVANT_JSON)
    semer_json()
    _alembic("upgrade", "head")
    verifier_json()
    _alembic("downgrade", REVISION_AVANT_JSON)
    verifier_json_precedent()
    retirer_json_semes()
    _alembic("downgrade", "base")


def semer_json() -> None:
    """Sème `ETUDES_SEMEES` et leur JSON dans la version précédente."""
    import psycopg
    from psycopg.types.json import Jsonb

    with psycopg.connect(_url("DATABASE_URL_OWNER")) as proprietaire:
        identifiants: dict[str, int] = {}
        for numero, type_contrat, titre, cadre, payload in ETUDES_SEMEES:
            (identifiant,) = proprietaire.execute(
                "INSERT INTO etudes (numero, type_contrat, titre, hubspot_deal_id, "
                "convention_cadre_id) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (numero, type_contrat, titre, f"CI-{numero}", identifiants.get(cadre or "")),
            ).fetchone()
            identifiants[numero] = identifiant
            proprietaire.execute(
                "INSERT INTO etudes_json (etude_id, payload, schema_version, sync_at) "
                "VALUES (%s, %s, %s, %s)",
                (
                    identifiant,
                    Jsonb(payload),
                    VERSION_JSON_PRECEDENTE,
                    _SYNC["synchronise_le"] if "sync" in payload else None,
                ),
            )
        proprietaire.execute(
            "INSERT INTO parametres (cle, valeur) VALUES (%s, %s)",
            (PARAMETRE_SEME[0], Jsonb(PARAMETRE_SEME[1])),
        )
        proprietaire.execute("INSERT INTO balises (cle, source) VALUES (%s, %s)", BALISE_SEMEE)
        for cle, description, *_ in BALISES_TITREES:
            proprietaire.execute(
                "INSERT INTO balises (cle, source, description) VALUES (%s, 'etude.numero', %s)",
                (cle, description),
            )
    _ecrire(f"{len(ETUDES_SEMEES)} JSON d'étude semés en version {VERSION_JSON_PRECEDENTE}.")


def _json_semes(connexion: psycopg.Connection) -> list[tuple[str, int, object]]:
    """`(numero, schema_version, payload)` des études semées."""
    return connexion.execute(
        "SELECT e.numero, j.schema_version, j.payload "
        "FROM etudes e JOIN etudes_json j ON j.etude_id = e.id "
        "WHERE e.numero = ANY(%s) ORDER BY e.numero",
        ([numero for numero, *_ in ETUDES_SEMEES],),
    ).fetchall()


def _referentiel_seme(connexion: psycopg.Connection) -> tuple[dict[str, object], object]:
    """Clés de correspondance du montant total sans frais, et source de la balise semée."""
    parametres = dict(
        connexion.execute(
            "SELECT cle, valeur FROM parametres WHERE cle LIKE %s",
            ("hubspot.propriete_transaction.%sans_frais",),
        ).fetchall()
    )
    ligne = connexion.execute(
        "SELECT source FROM balises WHERE cle = %s", (BALISE_SEMEE[0],)
    ).fetchone()
    return parametres, ligne[0] if ligne else None


def _balises_titrees(connexion: psycopg.Connection, colonnes: str) -> dict[str, object]:
    """Par clé des `BALISES_TITREES`, les `colonnes` lues (`titre, description` ou
    `description`)."""
    lignes = connexion.execute(
        f"SELECT cle, {colonnes} FROM balises WHERE cle = ANY(%s)",
        ([cle for cle, *_ in BALISES_TITREES],),
    ).fetchall()
    return {cle: tuple(valeurs) if len(valeurs) > 1 else valeurs[0] for cle, *valeurs in lignes}


def _renomme(payload: dict[str, object]) -> dict[str, object]:
    """Le payload semé tel que la migration doit le rendre : seul le montant total sans frais
    du bloc `transaction` change de nom."""
    transaction = payload.get("transaction")
    if not isinstance(transaction, dict):
        return dict(payload)
    return {
        **payload,
        "transaction": {
            ("montant_total_sans_frais" if cle == "total_signe_sans_frais" else cle): valeur
            for cle, valeur in transaction.items()
        },
    }


def verifier_json() -> None:
    """Après `upgrade head` : chaque JSON semé est en version courante, relisible par le schéma
    du paquet, et n'a vu que son montant total sans frais changer de nom.

    Échoue d'abord si la version courante ne suit pas `VERSION_JSON_PRECEDENTE` : une nouvelle
    version dont on a oublié de reporter le semis jouerait encore l'avant-dernière migration.
    """
    import psycopg

    sys.path.insert(0, str(RACINE_BACKEND))
    from app.core.errors import AppError
    from app.schemas.etude_json import SCHEMA_VERSION_COURANTE, valider_payload

    if SCHEMA_VERSION_COURANTE != VERSION_JSON_PRECEDENTE + 1:
        _conclure(
            [
                f"JSON d'étude en version {SCHEMA_VERSION_COURANTE}, semis en version "
                f"{VERSION_JSON_PRECEDENTE} : reporter REVISION_AVANT_JSON, "
                "VERSION_JSON_PRECEDENTE et ETUDES_SEMEES sur la nouvelle migration de version."
            ],
            "",
        )
    semes = {numero: payload for numero, *_, payload in ETUDES_SEMEES}
    echecs: list[str] = []
    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        lignes = _json_semes(proprietaire)
        parametres, source = _referentiel_seme(proprietaire)
        titrees = _balises_titrees(proprietaire, "titre, description")
    if titrees != {cle: apres for cle, _, apres, _ in BALISES_TITREES}:
        echecs.append(f"balises : titres non repris des descriptions — {titrees}")
    if len(lignes) != len(ETUDES_SEMEES):
        echecs.append(f"{len(lignes)} JSON semés retrouvés sur {len(ETUDES_SEMEES)}")
    # La correspondance qui valait le nouveau nom, devenu le défaut, disparaît.
    if parametres or source != SOURCE_RENOMMEE:
        echecs.append(f"référentiel non renommé — {parametres}, balise {source}")
    for numero, version, payload in lignes:
        attendu = {**_renomme(semes[numero]), "schema_version": SCHEMA_VERSION_COURANTE}
        if version != SCHEMA_VERSION_COURANTE or payload != attendu:
            echecs.append(f"étude {numero} : conversion inattendue — {version}, {payload}")
            continue
        try:
            valider_payload(payload, version=version)
        except AppError as exc:
            echecs.append(f"étude {numero} : JSON illisible après migration — {exc.details}")
    _conclure(echecs, f"JSON d'étude semés migrés en version {SCHEMA_VERSION_COURANTE}.")


def verifier_json_precedent() -> None:
    """Après `downgrade` : chaque JSON semé est revenu tel quel dans la version précédente."""
    import psycopg

    semes = {numero: payload for numero, *_, payload in ETUDES_SEMEES}
    echecs: list[str] = []
    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        lignes = _json_semes(proprietaire)
        parametres, source = _referentiel_seme(proprietaire)
        titrees = _balises_titrees(proprietaire, "description")
    if titrees != {cle: retour for cle, *_, retour in BALISES_TITREES}:
        echecs.append(f"balises : descriptions non rétablies — {titrees}")
    for numero, version, payload in lignes:
        if version != VERSION_JSON_PRECEDENTE or payload != semes[numero]:
            echecs.append(f"étude {numero} : downgrade inattendu — {version}, {payload}")
    if parametres != dict([PARAMETRE_SEME]) or source != BALISE_SEMEE[1]:
        echecs.append(f"référentiel non rétabli — {parametres}, balise {source}")
    _conclure(echecs, f"JSON d'étude semés revenus en version {VERSION_JSON_PRECEDENTE}.")


def retirer_json_semes() -> None:
    """Retire les études semées (leur JSON part en cascade), la clé de correspondance et la
    balise semées : la base redevient neuve."""
    import psycopg

    numeros = [numero for numero, *_ in ETUDES_SEMEES]
    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        proprietaire.execute("DELETE FROM parametres WHERE cle = %s", (PARAMETRE_SEME[0],))
        proprietaire.execute(
            "DELETE FROM balises WHERE cle = ANY(%s)",
            ([BALISE_SEMEE[0], *(cle for cle, *_ in BALISES_TITREES)],),
        )
        # Les bons de commande d'abord : une convention cadre ne se supprime pas avant eux.
        proprietaire.execute(
            "DELETE FROM etudes WHERE numero = ANY(%s) AND convention_cadre_id IS NOT NULL",
            (numeros,),
        )
        proprietaire.execute("DELETE FROM etudes WHERE numero = ANY(%s)", (numeros,))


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
    "cycle-json": cycle_json,
}


if __name__ == "__main__":
    analyseur = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analyseur.add_argument("commande", choices=COMMANDES)
    COMMANDES[analyseur.parse_args().commande]()
