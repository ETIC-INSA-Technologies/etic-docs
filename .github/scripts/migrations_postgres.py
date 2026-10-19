"""Exercice des migrations Alembic sur un vrai PostgreSQL — job « migrations » de la CI.

La suite de tests crée le schéma par `create_all` sur SQLite : elle ne joue jamais une migration,
et ne voit donc ni les index que `0001_initial` crée en SQL explicite, ni le `REVOKE` qui rend le
journal d'audit immuable au niveau de la base (NFR-04, `DATABASE.md` §9). Ce script outille le job
qui comble ce trou, en trois sous-commandes de contrôle du schéma, plus celles du JSON d'étude :

- `provisionner` : rejoue sur l'instance de la CI le provisionnement d'ETIC Data
  (`docs/etic-data/README.md`) — base `eticdocs` possédée par `eticdocs_owner`, rôle runtime
  `eticdocs_app`, `ALTER DEFAULT PRIVILEGES` owner→app. Les migrations tournent donc, comme en
  production, avec un propriétaire **non superutilisateur** ;
- `verifier-tete` : après `alembic upgrade head`, contrôle dans le catalogue les contraintes et
  index de `0001`, `0006` et du Lot 2 (`0010` à `0015`) et ce que `0007` retire ou resserre ;
  compare chaque liste fermée (`CHECK … IN (…)`) et chaque prédicat d'index partiel aux
  métadonnées des modèles ; tente réellement `UPDATE`, `DELETE` et `TRUNCATE` sur
  `evenements_audit` avec le rôle applicatif — c'est la vérification de recette de `DATABASE.md`
  §9, automatisée — et vérifie que ce rôle écrit dans les tables créées après coup, sans `GRANT`
  explicite (`jetons_liage`, `analyses_phasage`, `jetons_depot`, `empreintes_requetes_carte`) ;
  éprouve `documents.document_parent_id` (`0023`, `NO ACTION`) : un parent ne se supprime
  pas seul, mais un `DELETE` qui emporte aussi ses avenants passe ; éprouve enfin le référentiel
  des balises (`0024`) : clé unique, et rattachements retirés en cascade avec la balise ou le
  type ;
- `verifier-vide` : après `alembic downgrade base`, exige qu'il ne reste que `alembic_version`,
  vide ;
- `cycle-json` : la dernière migration de version du JSON d'étude (MET-07) est jouée **sur des
  données** — base amenée à la révision de semis, payloads écrits dans la version précédente,
  `upgrade` jusqu'à la révision qui précède la remise à zéro (`0026`) puis relecture par le
  schéma courant, `downgrade` jusqu'à la révision de semis puis retour exact exigé ; enfin la
  remise à zéro elle-même est jouée sur ces lignes, plus une entrée du journal d'audit et un
  paramètre : tout est effacé sauf le paramètre. Alembic y est appelé en sous-processus : la CI
  et `scripts/tester-migration.sh` jouent la même séquence.

Connexions (URL libpq ; le préfixe SQLAlchemy `+psycopg` est accepté et retiré) :
`ADMIN_DATABASE_URL` (superutilisateur de l'instance de CI, pour `provisionner` seulement),
`DATABASE_URL_OWNER` et `DATABASE_URL` — les mêmes variables que lit Alembic.

Les noms vérifiés sont ceux des migrations (conventions de `DATABASE.md` §2), relus à la tête : une
migration ultérieure qui en supprime ou en renomme un doit mettre ces listes à jour, et c'est voulu
— c'est exactement le genre de changement qu'une revue doit voir passer.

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
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import sqlalchemy as sa
from psycopg import errors, sql
from psycopg.types.json import Jsonb

#: Le `backend/` de **ce** checkout, avant toute installation éditable : dans un worktree, le
#: paquet installé est celui du checkout principal, et comparer la base à ses modèles ne
#: vérifierait pas les migrations du worktree.
RACINE_BACKEND = Path(__file__).resolve().parents[2] / "backend"

ROLE_PROPRIETAIRE = "eticdocs_owner"
ROLE_APPLICATIF = "eticdocs_app"

#: Contraintes posées par `0001_initial` : nom → type attendu dans `pg_constraint.contype`.
#: `ck_etudes_json_sync_source`, supprimée par `0020`, et `uq_balises_type_cle`, supprimée par
#: `0024`, sont dans `CONTRAINTES_SUPPRIMEES`.
CONTRAINTES_0001: dict[str, str] = {
    # CHECK
    "ck_etudes_numero_format": "c",  # élargie aux bons de commande par 0003, même nom
    "ck_types_document_famille": "c",
    "ck_types_document_role_destinataire": "c",
    "ck_etudes_json_payload_objet": "c",
    "ck_documents_statut": "c",
    "ck_liaisons_compte_methode": "c",
    "ck_evenements_audit_acteur_type": "c",
    # UNIQUE
    "uq_etudes_numero": "u",
    "uq_etudes_hubspot_deal_id": "u",
    "uq_types_document_code": "u",
    "uq_etudes_json_etude_id": "u",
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

#: Contraintes du Lot 2 (`0010` à `0015`). Les `CHECK` de liste fermée y figurent pour leur
#: présence ; leurs valeurs sont comparées aux modèles par `listes_check_du_modele`.
CONTRAINTES_LOT2: dict[str, str] = {
    # 0010 — natures d'incohérence élargies (la contrainte date de 0001, resserrée depuis)
    "ck_incoherences_nature": "c",
    # 0011 — intervenant désigné par un document
    "ck_documents_hubspot_contact_id": "c",
    # 0012 — anti-rejeu des actions de la carte
    "pk_empreintes_requetes_carte": "p",
    "uq_empreintes_requetes_carte_empreinte": "u",
    # 0013 — analyses de phasage et liens de dépôt
    "pk_analyses_phasage": "p",
    "ck_analyses_phasage_etat": "c",
    "fk_analyses_phasage_etude_id_etudes": "f",
    "pk_jetons_depot": "p",
    "uq_jetons_depot_nonce_hash": "u",
    "fk_jetons_depot_etude_id_etudes": "f",
    # 0014 — source et format des balises (recréées sous le même nom par 0024)
    "ck_balises_format": "c",
    "ck_balises_source": "c",
    # 0015 — PDF exporté et origine des documents
    "ck_documents_origine": "c",
    "ck_documents_pdf_drive_file_id": "c",
    "uq_documents_pdf_drive_file_id": "u",
}

#: Contraintes de `0024` : le référentiel des balises, à clé unique, et ses rattachements aux
#: types (§15.15).
CONTRAINTES_0024: dict[str, str] = {
    "pk_balises": "p",
    "uq_balises_cle": "u",
    "pk_types_document_balises": "p",
    "fk_types_document_balises_type_document_id": "f",
    "fk_types_document_balises_balise_id": "f",
}

#: Contraintes de `0025` : un document signé est daté, et lui seul (§15.16).
CONTRAINTES_0025: dict[str, str] = {
    "ck_documents_signe_le": "c",
}

#: Contraintes de `0027` : nature des types de référence, templates par type de contrat.
CONTRAINTES_0027: dict[str, str] = {
    "uq_types_document_nature": "u",
    "ck_types_document_nature": "c",
    "ck_types_document_nature_code": "c",
    "pk_types_document_templates": "p",
    "fk_types_document_templates_type_document_id": "f",
    "ck_types_document_templates_type_contrat": "c",
    "ck_types_document_templates_template_drive_file_id": "c",
}

#: Comportement `ON DELETE` des clés étrangères du Lot 2 et de `0024`
#: (`pg_constraint.confdeltype`) : `c` = `CASCADE`, `n` = `SET NULL`, `a` = `NO ACTION`.
SUPPRESSIONS_LOT2: dict[str, str] = {
    "fk_analyses_phasage_etude_id_etudes": "c",
    "fk_jetons_depot_etude_id_etudes": "c",
    # 0023 — avenant rattaché à son document d'origine : vérifié en fin d'instruction, pour
    # qu'un seul `DELETE` emporte une étude et tous ses documents (`_supprimer_des_avenants`).
    "fk_documents_document_parent_id": "a",
    # 0024 — un type supprimé emporte ses rattachements ; une balise supprimée est retirée des
    # types qui l'employaient (`_retirer_une_balise`).
    "fk_types_document_balises_type_document_id": "c",
    "fk_types_document_balises_balise_id": "c",
    # 0027 — un type supprimé emporte ses templates par type de contrat.
    "fk_types_document_templates_type_document_id": "c",
}

#: Index du Lot 2 : nom → fragments attendus dans `pg_indexes.indexdef`. Le prédicat de
#: `uq_analyses_phasage_ouverte` (0013, `postgresql_where`) n'est exercé par aucun test — la
#: suite tourne sur la variante `sqlite_where` du modèle : il est comparé valeur par valeur aux
#: métadonnées par `predicats_partiels_du_modele`, et éprouvé par insertion dans
#: `_ecrire_dans_les_tables_du_lot2`.
INDEX_LOT2: dict[str, tuple[str, ...]] = {
    "ix_documents_hubspot_contact_id": ("documents", "hubspot_contact_id"),
    "ix_empreintes_requetes_carte_expire_at": ("empreintes_requetes_carte", "expire_at"),
    "ix_analyses_phasage_etude_id": ("analyses_phasage", "etude_id"),
    "uq_analyses_phasage_ouverte": ("UNIQUE", "analyses_phasage", "etude_id", "WHERE"),
    "ix_jetons_depot_etude_id": ("jetons_depot", "etude_id"),
    "ix_jetons_depot_expire_at": ("jetons_depot", "expire_at"),
}

#: Index de `0024` : « quels types emploient cette balise ? » se lit par la balise.
INDEX_0024: dict[str, tuple[str, ...]] = {
    "ix_types_document_balises_balise_id": ("types_document_balises", "balise_id"),
}

#: Index supprimés par une migration ultérieure : leur retour à la tête serait une régression.
INDEX_SUPPRIMES: tuple[str, ...] = ("ix_etudes_json_schema_version",)

#: Colonnes que `0007` passe en `NOT NULL` : `(table, colonne)`.
COLONNES_NOT_NULL_0007: tuple[tuple[str, str], ...] = (
    ("sessions_admin", "jeton_rafraichissement_chiffre"),
)

#: Colonnes supprimées par une migration ultérieure (`0007`, `0020`, `0021`, `0024`) :
#: `(table, colonne)`.
COLONNES_SUPPRIMEES: tuple[tuple[str, str], ...] = (
    ("liaisons_compte", "derniere_utilisation_at"),
    ("etudes_json", "sync_source"),
    # Le phasage technique n'est plus un document : l'analyse désigne son PDF elle-même.
    ("analyses_phasage", "document_id"),
    # Une balise n'appartient plus à un type : elle s'y rattache (`types_document_balises`).
    ("balises", "type_document_id"),
    ("balises", "ordre"),
)

#: Colonnes que `0024` rend obligatoires : une balise se crée avec la donnée qu'elle affiche.
COLONNES_NOT_NULL_0024: tuple[tuple[str, str], ...] = (("balises", "source"),)

#: Colonnes que `0020` rend nullables : `(table, colonne)`.
COLONNES_NULLABLES_0020: tuple[tuple[str, str], ...] = (("etudes_json", "sync_at"),)

#: Contraintes supprimées par une migration ultérieure : leur retour serait une régression.
CONTRAINTES_SUPPRIMEES: tuple[str, ...] = ("ck_etudes_json_sync_source", "uq_balises_type_cle")

# --- JSON d'étude : la dernière migration de version, jouée sur des données ------------------
#
# À reporter à chaque nouvelle version du JSON d'étude (MET-07, `DATABASE.md` §8) : révision
# qui précède sa migration, version qu'elle convertit, payloads semés dans cette version.

#: Révision qui précède la migration de la version courante du JSON d'étude (`0020`).
REVISION_AVANT_JSON = "0019"
#: Remise à zéro de la base, sauf les paramètres (`0026`, cahier §15.19), et la révision qui la
#: précède : les données semées se relisent avant elle, et elle-même est jouée sur elles.
REVISION_REMISE_A_ZERO = "0026"
REVISION_AVANT_REMISE_A_ZERO = "0025"
#: Paramètre semé avec les études, que la remise à zéro doit garder.
_PARAMETRE_GARDE = "ci.remise_a_zero"
#: Version que cette migration convertit.
VERSION_JSON_PRECEDENTE = 3
#: Date de synchronisation des payloads semés, et `created_at` de leur ligne : un bloc
#: `source = "admin"` portait la date de création, que le `downgrade` de `0020` rétablit.
_SEMES_LE = "2026-09-30T08:00:00+00:00"
_SYNC_V3 = {"synchronise_le": _SEMES_LE, "source": "hubspot"}

#: Études semées en `REVISION_AVANT_JSON` : `(numero, type_contrat, titre, cadre, payload)`.
#: Les formes que la production peut porter : un JSON synchronisé, une convention cadre sans
#: titre créée par l'admin avant toute synchronisation (`source = "admin"`, bloc retiré par
#: `0020`), un bon de commande aux frais fixés depuis la carte.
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
            "phases": [{"numero": 1, "titre": "Cadrage", "nb_jeh": 2, "prix_jeh": 400.0}],
            "phasage": {"analyse_id": None, "applique_le": None, "fichier": None},
            "sync": _SYNC_V3,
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
            "sync": {**_SYNC_V3, "source": "admin"},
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
            "frais_saisis": {"montant_frais_gestion": 120.0, "montant_eco_participation": None},
            "sync": _SYNC_V3,
        },
    ),
)
#: Payload semé de chaque étude, par numéro : la référence des contrôles après conversion.
_PAYLOADS_SEMES: dict[str, dict[str, object]] = {
    numero: payload for numero, *_, payload in ETUDES_SEMEES
}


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


def _ecrire_dans_les_tables_du_lot2(applicatif: psycopg.Connection, echecs: list[str]) -> None:
    """Le rôle applicatif écrit dans les tables du Lot 2, que rien n'a `GRANT`ées.

    Tout se passe dans une transaction annulée : la base de la CI ressort intacte. L'étude
    créée pour l'occasion porte les clés étrangères ; l'index partiel est éprouvé au passage —
    une seconde analyse **ouverte** sur la même étude est refusée, une analyse close acceptée.
    """
    with applicatif.transaction(force_rollback=True):
        (etude_id,) = applicatif.execute(
            "INSERT INTO etudes (numero, type_contrat, hubspot_deal_id) "
            "VALUES ('9999', 'CE', 'ci-migrations') RETURNING id"
        ).fetchone()
        (analyse_id,) = applicatif.execute(
            "INSERT INTO analyses_phasage (etude_id, etat, ecarts, contextes, "
            "nom_fichier, membre_id, nb_appels_ia, consommation_entree, consommation_sortie) "
            "VALUES (%s, 'en_cours', '[]', '[]', 'ci.pdf', 'ci', 0, 0, 0) RETURNING id",
            (etude_id,),
        ).fetchone()
        try:
            with applicatif.transaction():
                applicatif.execute(
                    "INSERT INTO analyses_phasage (etude_id, etat, ecarts, "
                    "contextes, nom_fichier, membre_id, nb_appels_ia, consommation_entree, "
                    "consommation_sortie) "
                    "VALUES (%s, 'prete', '[]', '[]', 'ci.pdf', 'ci', 0, 0, 0)",
                    (etude_id,),
                )
            echecs.append("uq_analyses_phasage_ouverte admet deux analyses ouvertes")
        except errors.UniqueViolation:
            pass
        applicatif.execute(
            "INSERT INTO analyses_phasage (etude_id, etat, ecarts, contextes, "
            "nom_fichier, membre_id, nb_appels_ia, consommation_entree, consommation_sortie) "
            "VALUES (%s, 'appliquee', '[]', '[]', 'ci.pdf', 'ci', 0, 0, 0)",
            (etude_id,),
        )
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
    """`documents.document_parent_id` (0023) en `NO ACTION` : un document d'origine ne se
    supprime pas seul, mais un `DELETE` qui emporte aussi ses avenants passe — celui de la
    suppression d'une étude (`services/suppression_etude.py`), où le parent part le premier.

    Transaction annulée, comme `_ecrire_dans_les_tables_du_lot2`.
    """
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
    """`types_document_balises` (0024) : le rôle applicatif y écrit sans `GRANT` explicite, une
    clé de balise ne se répète pas, et les deux `CASCADE` retirent le rattachement — balise
    supprimée (`services/balises.py::supprimer`) comme type supprimé.

    Transaction annulée, comme `_ecrire_dans_les_tables_du_lot2`.
    """
    with applicatif.transaction(force_rollback=True):
        (type_id,) = applicatif.execute(
            "INSERT INTO types_document (code, libelle, famille, role_destinataire) "
            "VALUES ('CIB', 'CIB', 'contractuel', 'signataire') RETURNING id"
        ).fetchone()
        balises = [
            applicatif.execute(
                "INSERT INTO balises (cle, source) VALUES (%s, 'etude.numero') RETURNING id",
                (cle,),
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
                    "INSERT INTO balises (cle, source) VALUES ('ci_retiree', 'etude.titre')"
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
    echecs: list[str] = []

    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        lignes = proprietaire.execute(
            "SELECT c.conname, c.contype, c.confdeltype, pg_get_constraintdef(c.oid) "
            "FROM pg_constraint c "
            "JOIN pg_namespace n ON n.oid = c.connamespace WHERE n.nspname = 'public'"
        ).fetchall()
        contraintes = {nom: type_ for nom, type_, _, _ in lignes}
        suppressions = {nom: suppression for nom, _, suppression, _ in lignes}
        definitions = {nom: definition for nom, _, _, definition in lignes}
        attendues = {
            **CONTRAINTES_0001,
            **CONTRAINTES_0006,
            **CONTRAINTES_LOT2,
            **CONTRAINTES_0024,
            **CONTRAINTES_0025,
            **CONTRAINTES_0027,
        }
        for nom, attendu in attendues.items():
            trouve = contraintes.get(nom)
            if trouve != attendu:
                echecs.append(f"contrainte {nom} : attendu contype={attendu!r}, trouvé {trouve!r}")
        for nom in CONTRAINTES_SUPPRIMEES:
            if nom in contraintes:
                echecs.append(f"contrainte {nom} présente alors qu'une migration la supprime")
        for nom, attendu in SUPPRESSIONS_LOT2.items():
            trouve = suppressions.get(nom)
            if trouve != attendu:
                echecs.append(f"clé {nom} : attendu confdeltype={attendu!r}, trouvé {trouve!r}")
        echecs += comparer_listes(listes_check_du_modele(), definitions, objet="CHECK")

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
        echecs += comparer_listes(predicats_partiels_du_modele(), predicats, objet="index partiel")
        for nom, fragments in {**INDEX_0001, **INDEX_0006, **INDEX_LOT2, **INDEX_0024}.items():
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
        for cle in (*COLONNES_NOT_NULL_0007, *COLONNES_NOT_NULL_0024):
            if colonnes.get(cle) != "NO":
                trouve = colonnes.get(cle)
                echecs.append(f"colonne {'.'.join(cle)} : attendue NOT NULL, trouvé {trouve!r}")
        for cle in COLONNES_NULLABLES_0020:
            if colonnes.get(cle) != "YES":
                trouve = colonnes.get(cle)
                echecs.append(f"colonne {'.'.join(cle)} : attendue nullable, trouvé {trouve!r}")
        for cle in COLONNES_SUPPRIMEES:
            if cle in colonnes:
                echecs.append(
                    f"colonne {'.'.join(cle)} présente alors qu'une migration la supprime"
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
        _ecrire_dans_les_tables_du_lot2(applicatif, echecs)
        _supprimer_des_avenants(applicatif, echecs)
        _retirer_une_balise(applicatif, echecs)

    _conclure(
        echecs,
        "Contraintes, listes fermées, index, immuabilité du journal d'audit et droits du rôle "
        "applicatif sur les tables créées après coup vérifiés à la tête.",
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
    """Dernière migration de version du JSON d'étude, aller-retour sur des données semées, puis
    remise à zéro (`0026`) jouée sur ces mêmes données.

    La montée s'arrête avant la remise à zéro : au-delà, il ne reste rien à relire."""
    _alembic("upgrade", REVISION_AVANT_JSON)
    semer_json()
    _alembic("upgrade", REVISION_AVANT_REMISE_A_ZERO)
    verifier_json()
    _alembic("downgrade", REVISION_AVANT_JSON)
    verifier_json_precedent()
    semer_audit_et_parametre()
    _alembic("upgrade", REVISION_REMISE_A_ZERO)
    verifier_remise_a_zero()


def semer_json() -> None:
    """Sème `ETUDES_SEMEES` et leur JSON dans la version précédente (base en
    `REVISION_AVANT_JSON`)."""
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
                "INSERT INTO etudes_json (etude_id, payload, schema_version, sync_source, sync_at, "
                "created_at) VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    identifiant,
                    Jsonb(payload),
                    VERSION_JSON_PRECEDENTE,
                    payload["sync"]["source"],  # type: ignore[index]
                    _SEMES_LE,
                    _SEMES_LE,
                ),
            )
    _ecrire(f"{len(ETUDES_SEMEES)} JSON d'étude semés en version {VERSION_JSON_PRECEDENTE}.")


def _json_semes(
    connexion: psycopg.Connection,
) -> list[tuple[str, str, str | None, int, object, datetime | None]]:
    """`(numero, type_contrat, titre, schema_version, payload, sync_at)` des études semées."""
    return connexion.execute(
        "SELECT e.numero, e.type_contrat, e.titre, j.schema_version, j.payload, j.sync_at "
        "FROM etudes e JOIN etudes_json j ON j.etude_id = e.id "
        "WHERE e.numero = ANY(%s) ORDER BY e.numero",
        ([numero for numero, *_ in ETUDES_SEMEES],),
    ).fetchall()


def verifier_json() -> None:
    """Après la montée jusqu'à `REVISION_AVANT_REMISE_A_ZERO` : chaque JSON semé est en version
    courante, relisible par le schéma
    du paquet, et porte l'identité de sa ligne `etudes`.

    Échoue d'abord si la version courante ne suit pas `VERSION_JSON_PRECEDENTE` : une nouvelle
    version dont on a oublié de reporter le semis jouerait encore l'avant-dernière migration.
    """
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

    echecs: list[str] = []
    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        lignes = _json_semes(proprietaire)
    if len(lignes) != len(ETUDES_SEMEES):
        echecs.append(f"{len(lignes)} JSON semés retrouvés sur {len(ETUDES_SEMEES)}")
    semes = _PAYLOADS_SEMES
    for numero, type_contrat, titre, version, payload, sync_at in lignes:
        if version != SCHEMA_VERSION_COURANTE:
            echecs.append(f"étude {numero} : schema_version {version} ≠ {SCHEMA_VERSION_COURANTE}")
            continue
        try:
            modele = valider_payload(payload, version=version)
        except AppError as exc:
            echecs.append(f"étude {numero} : JSON illisible après migration — {exc.details}")
            continue
        if (modele.etude.type_contrat, modele.etude.titre) != (type_contrat, titre):
            echecs.append(f"étude {numero} : identité du JSON différente de la ligne etudes")
        # `0020` : un bloc `source = "admin"` disparaît avec `sync_at` ; les autres restent.
        synchronise = semes[numero]["sync"]["source"] == "hubspot"  # type: ignore[index]
        if synchronise != (isinstance(payload, dict) and "sync" in payload):
            echecs.append(f"étude {numero} : bloc sync {'absent' if synchronise else 'présent'}")
        if synchronise != (sync_at is not None):
            echecs.append(f"étude {numero} : sync_at {sync_at!r} incohérent avec le bloc sync")
    _conclure(echecs, f"JSON d'étude semés migrés en version {SCHEMA_VERSION_COURANTE}.")


def verifier_json_precedent() -> None:
    """Après `downgrade` jusqu'à `REVISION_AVANT_JSON` : chaque JSON semé est revenu tel qu'il
    a été semé, à l'identité près — détenue par le serveur, elle reste celle de `etudes`."""
    echecs: list[str] = []
    semes = _PAYLOADS_SEMES
    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        lignes = _json_semes(proprietaire)
    for numero, type_contrat, titre, version, payload, _sync_at in lignes:
        identite = {"type_contrat": type_contrat, "titre": titre}
        attendu = {**semes[numero], "schema_version": VERSION_JSON_PRECEDENTE}
        attendu["etude"] = {**attendu["etude"], **identite}  # type: ignore[dict-item]
        if version != VERSION_JSON_PRECEDENTE or payload != attendu:
            echecs.append(f"étude {numero} : downgrade inattendu — {version}, {payload}")
    _conclure(echecs, f"JSON d'étude semés revenus en version {VERSION_JSON_PRECEDENTE}.")


def semer_audit_et_parametre() -> None:
    """Une entrée du journal d'audit et un paramètre, à côté des études semées (base en
    `REVISION_AVANT_JSON`) : la remise à zéro doit effacer la première et garder le second."""
    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        proprietaire.execute(
            "INSERT INTO evenements_audit (acteur_type, action, cible_type, cible_id) "
            "VALUES ('systeme', 'ci.remise_a_zero', 'ci', '0')"
        )
        proprietaire.execute(
            "INSERT INTO parametres (cle, valeur) VALUES (%s, %s)",
            (_PARAMETRE_GARDE, Jsonb(True)),
        )


def verifier_remise_a_zero() -> None:
    """Après `0026` : toute table de données est vide, sauf `parametres`, qui garde sa ligne —
    retirée ensuite, la suite du cycle reste celle d'une base neuve."""
    echecs: list[str] = []
    with psycopg.connect(_url("DATABASE_URL_OWNER"), autocommit=True) as proprietaire:
        tables = [
            table
            for (table,) in proprietaire.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"
            ).fetchall()
            if table not in {"parametres", "alembic_version"}
        ]
        for table in sorted(tables):
            (lignes,) = proprietaire.execute(
                sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))
            ).fetchone()
            if lignes:
                echecs.append(f"remise à zéro : {table} garde {lignes} ligne(s)")
        garde = proprietaire.execute(
            "DELETE FROM parametres WHERE cle = %s RETURNING cle", (_PARAMETRE_GARDE,)
        ).fetchone()
        if garde is None:
            echecs.append("remise à zéro : le paramètre semé a été effacé")
    _conclure(echecs, f"Remise à zéro : {len(tables)} tables vidées, paramètres gardés.")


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
