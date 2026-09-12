# DATABASE.md — Schéma de la base de données ETIC Docs

> **Document vivant.** Ce document décrit le schéma **effectif** de la base `eticdocs` : tables, colonnes, types, contraintes, index et ERD. Il est mis à jour **dans le même commit** que toute migration Alembic qui modifie le schéma. Les exigences et contraintes de niveau métier sont fixées par `CAHIER_DES_CHARGES.md` (§9 en particulier) ; en cas d'écart entre ce document et les migrations, les migrations font foi et ce document doit être corrigé.

| Sujet | Référence |
|---|---|
| Exigences métier sur les données | `CAHIER_DES_CHARGES.md` §5, §9 |
| Conventions de code et de couches | `ARCHITECTURE.md` |
| Contrats des services externes | `INTEGRATIONS.md` |
| Variables d'environnement (dont accès base) | `.env.example` |

Version du schéma décrite : **révision Alembic de tête** (une seule tête autorisée — §8).

---

## 1. Instance et base

- **SGBD** : PostgreSQL 18, sur **ETIC Data** — l'instance mutualisée du VPS, hôte `etic-data-cb7s2d:5432`, partagée avec ETIC Members (`docs/etic-data/README.md`, `CAHIER_DES_CHARGES.md` §10.1). En développement, un conteneur `postgres` de même majeure (profil Compose `dev`).
- **Base dédiée** : `eticdocs`. Aucune table ETIC Docs n'est créée dans une autre base ; aucune base d'un autre projet n'est lue ou écrite par ETIC Docs.
- **Encodage** : UTF-8. **Fuseau** : toutes les colonnes temporelles sont en `timestamptz` ; l'application travaille en UTC et convertit à l'affichage.
- **Accès** : exclusivement via les identifiants fournis par variables d'environnement (`.env.example`, NFR-02). Deux rôles PostgreSQL distincts (§9) : propriétaire (migrations) et applicatif (exécution).
- **Sauvegardes** : `eticdocs` est dans le périmètre du service backup d'ETIC Members, qui sauvegarde toute l'instance ETIC Data (`pg_dump -Fc` par base, vérifié par `pg_restore --list`) ; un test de restauration reste exigé avant mise en production (DEP-03).

## 2. Conventions

- **Nommage** : tables et colonnes en `snake_case`, en français, alignées sur le vocabulaire du cahier des charges et du JSON d'étude (`nb_jeh`, `hubspot_deal_id`, …). Tables au pluriel.
- **Clés primaires** : `id bigint GENERATED ALWAYS AS IDENTITY`, sauf `parametres` (clé naturelle).
- **Identifiants externes** (HubSpot, Google Drive, ETIC Members) : stockés en `text`, tels que fournis par le service émetteur, **sans interprétation de format**. Aucune hypothèse n'est faite sur leur structure.
- **Horodatage** : `created_at` et `updated_at` en `timestamptz NOT NULL DEFAULT now()` ; `updated_at` maintenu par la couche applicative.
- **Valeurs énumérées** : colonnes `text` + contrainte `CHECK`, plutôt que types `ENUM` PostgreSQL — l'extension d'une liste de valeurs se fait par migration simple du `CHECK`. Les valeurs stockées sont en ASCII sans accent (`envoye`, `signe`) ; les libellés affichés (« envoyé », « signé ») relèvent de l'application.
- **Noms internes HubSpot** : la base ne stocke **jamais** les noms internes des libellés d'association (`signataire`, `signataire_decideur`, …). Elle stocke des **clés de rôle métier** (`client`, `intervenant`, `signataire`, `payeur`) ; la résolution vers les noms internes passe exclusivement par le module de mapping unique du code (MET-03).
- **Nommage des contraintes et index** : convention SQLAlchemy déclarée dans les métadonnées, appliquée par Alembic — `pk_<table>`, `uq_<table>_<colonnes>`, `fk_<table>_<colonnes>`, `ck_<table>_<nom>`, `ix_<table>_<colonnes>`.

## 3. Vue d'ensemble (ERD)

```mermaid
erDiagram
    ETUDES ||--|| ETUDES_JSON : "possède (1-1)"
    ETUDES ||--o{ DOCUMENTS : "contient"
    TYPES_DOCUMENT ||--o{ DOCUMENTS : "type de"
    TYPES_DOCUMENT ||--o{ BALISES : "définit"

    ETUDES {
        bigint id PK
        text numero UK "4 chiffres"
        text hubspot_deal_id UK
    }
    ETUDES_JSON {
        bigint id PK
        bigint etude_id FK "UNIQUE"
        jsonb payload
        int schema_version
    }
    DOCUMENTS {
        bigint id PK
        bigint etude_id FK
        bigint type_document_id FK
        text drive_file_id UK
        text statut
    }
    TYPES_DOCUMENT {
        bigint id PK
        text code UK
        text famille
        text role_destinataire
        text template_drive_file_id
    }
    BALISES {
        bigint id PK
        bigint type_document_id FK
        text cle
    }
    LIAISONS_COMPTE {
        bigint id PK
        text hubspot_user_id UK
        text membre_id UK
    }
    EVENEMENTS_AUDIT {
        bigint id PK
        timestamptz horodatage
        text action
        text cible_type
        text cible_id
    }
    PARAMETRES {
        text cle PK
        jsonb valeur
    }
```

`liaisons_compte`, `evenements_audit` et `parametres` sont volontairement **sans clé étrangère** vers les tables métier : les liaisons référencent des identités externes (HubSpot, ETIC Members) et les entrées d'audit doivent survivre à la suppression de leur cible (§4.7).

Les **fichiers** ne sont jamais stockés en base : PostgreSQL porte métadonnées, références et JSON d'étude ; le Drive partagé « ETIC Docs » porte les fichiers (INT-04). Aucune table ne comporte de colonne de contenu binaire.

## 4. Tables

### 4.1 `etudes`

Unité de travail (§5.1 du cahier). Une étude ↔ une transaction HubSpot.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Identifiant technique |
| `numero` | `text` | `NOT NULL`, `UNIQUE`, `CHECK (numero ~ '^[0-9]{4}$')` | Numéro d'étude à 4 chiffres (MET-01), dérivé des 4 premiers caractères du nom de la transaction HubSpot (MET-13). Stocké en `text` pour préserver les zéros de tête (« 0421 ») |
| `hubspot_deal_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant de la transaction HubSpot (MET-02) |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

La **source d'attribution** de `numero` est tranchée (§15.1 du cahier, MET-13) : le numéro est **dérivé des 4 premiers caractères du nom de la transaction HubSpot** (`dealname`). Aucune séquence ni valeur par défaut n'est donc définie côté base : la valeur est toujours fournie par l'application, et le `CHECK` garantit le format 4 chiffres (rejet des noms de transaction non conformes, MET-14). Le numéro n'est pas renuméroté automatiquement en cas de renommage de la transaction (MET-15).

### 4.2 `etudes_json`

JSON d'étude (§5.4 du cahier) : source de vérité de suivi, une ligne par étude. Table séparée de `etudes` pour isoler un document volumineux et fréquemment réécrit.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `etude_id` | `bigint` | `NOT NULL`, `UNIQUE`, FK → `etudes(id)` `ON DELETE CASCADE` | Relation 1 ↔ 1 |
| `payload` | `jsonb` | `NOT NULL`, `CHECK (jsonb_typeof(payload) = 'object')` | JSON d'étude complet, conforme au schéma Pydantic versionné |
| `schema_version` | `int` | `NOT NULL` | **Dénormalisé** depuis `payload.schema_version`, maintenu par l'application ; permet filtres et migrations de schéma sans parcourir les payloads |
| `sync_source` | `text` | `NOT NULL`, `CHECK (sync_source IN ('hubspot','admin'))` | Provenance de la dernière écriture (MET-08) |
| `sync_at` | `timestamptz` | `NOT NULL` | Horodatage de la dernière synchronisation ou édition (MET-08) |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Validation** : la base ne garantit que la forme minimale (`jsonb` objet, non nul). La validation normative — schéma Pydantic versionné, rejet des écritures invalides, recalcul des champs calculés — est **applicative** (DATA-01, MET-06, MET-07) ; aucune écriture ne doit contourner l'API. `schema_version`, `sync_source` et `sync_at` reflètent les métadonnées portées par le `payload` : l'application les maintient cohérentes à chaque écriture.

### 4.3 `types_document`

Référentiel configurable des types de documents (§5.3, §8.3 du cahier).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `code` | `text` | `NOT NULL`, `UNIQUE` | Code court (`CE`, `CC`, `BC`, `FA`, `FI`, `FS`, …) |
| `libelle` | `text` | `NOT NULL` | Libellé affiché |
| `famille` | `text` | `NOT NULL`, `CHECK (famille IN ('contractuel','tresorerie','autre'))` | Famille de document |
| `role_destinataire` | `text` | `NOT NULL`, `CHECK (role_destinataire IN ('client','intervenant','signataire','payeur'))` | **Clé de rôle métier** (§2) — jamais le nom interne HubSpot (MET-03, MET-05) |
| `template_drive_file_id` | `text` | `NULL` | Fichier template dans `ETIC Docs/Templates` (ADM-03) ; nul tant qu'aucun template n'est associé |
| `actif` | `boolean` | `NOT NULL DEFAULT true` | Désactivation logique (ADM-03) — jamais de suppression d'un type référencé |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

### 4.4 `balises`

Définition des balises d'un type de document (§8.3). Le Lot 1 stocke la **définition** dans un format stable ; la sémantique d'exécution (résolution balise → valeur) relève du Lot 2.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `type_document_id` | `bigint` | `NOT NULL`, FK → `types_document(id)` `ON DELETE CASCADE` | |
| `cle` | `text` | `NOT NULL` ; `UNIQUE (type_document_id, cle)` | Nom de la balise tel qu'il figure dans le template |
| `description` | `text` | `NULL` | Aide à la saisie / documentation de la balise |
| `ordre` | `int` | `NOT NULL DEFAULT 0` | Ordre d'affichage dans l'admin |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

### 4.5 `documents`

Référence d'un fichier stocké sur le Drive partagé (§8.1, §8.2, INT-03/INT-04).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `etude_id` | `bigint` | `NOT NULL`, FK → `etudes(id)` `ON DELETE RESTRICT` | Rattachement obligatoire à une étude |
| `type_document_id` | `bigint` | `NOT NULL`, FK → `types_document(id)` `ON DELETE RESTRICT` | |
| `drive_file_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant du fichier sur le Drive partagé — l'ouverture passe par le lien Drive, jamais par un contenu en base |
| `nom_fichier` | `text` | `NOT NULL` | Nom du fichier au moment du référencement |
| `statut` | `text` | `NOT NULL`, `CHECK (statut IN ('brouillon','envoye','signe'))` | Statut de suivi (DATA-03, INT-06) — transitions contrôlées par la machine à états applicative (§6) |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

`ON DELETE RESTRICT` : on ne supprime ni une étude ni un type tant que des documents les référencent — la suppression de documents est un acte explicite, journalisé.

### 4.6 `liaisons_compte`

Association `hubspot_user_id ↔ membre ETIC Members` établie par rapprochement email ou liage SSO (AUTH-04, AUTH-05).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `hubspot_user_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant utilisateur HubSpot issu de la requête signée |
| `membre_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant du membre côté ETIC Members, tel que fourni par le SSO — un membre ↔ un utilisateur HubSpot |
| `methode` | `text` | `NOT NULL`, `CHECK (methode IN ('rapprochement_email','sso'))` | Mode d'établissement de la liaison |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `derniere_utilisation_at` | `timestamptz` | `NULL` | Dernière requête attribuée via cette liaison |

**Minimisation (NFR-05)** : l'**email n'est pas persisté** — il n'est utilisé que transitoirement lors du rapprochement (AUTH-04). Les droits (`eticdocs.manage` / `eticdocs.read`) ne sont pas non plus stockés : ils sont résolus auprès d'ETIC Members, unique source de vérité.

### 4.7 `evenements_audit`

Journal d'audit des actions sensibles (NFR-04). **Append-only** : jamais de `UPDATE` ni de `DELETE` (garanti au niveau des droits PostgreSQL, §9).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `horodatage` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `acteur_type` | `text` | `NOT NULL`, `CHECK (acteur_type IN ('membre','systeme'))` | |
| `acteur_id` | `text` | `NULL` | `membre_id` de l'acteur ; `NULL` pour une action système |
| `action` | `text` | `NOT NULL` | Vocabulaire applicatif stable : `document.import`, `document.statut`, `json.edition`, `json.resynchronisation`, `type.modification`, `compte.liage`, … |
| `cible_type` | `text` | `NOT NULL` | Type d'entité visée (`etude`, `document`, `type_document`, `liaison_compte`, …) |
| `cible_id` | `text` | `NOT NULL` | Identifiant de la cible, stocké en `text` |
| `details` | `jsonb` | `NULL` | Contexte complémentaire (avant/après, paramètres) |
| `correlation_id` | `text` | `NULL` | Identifiant de corrélation de la requête (NFR-08) |

Pas de FK vers les tables métier : les entrées d'audit **survivent** à la suppression de leur cible.

### 4.8 `parametres`

Paramètres applicatifs persistés (ADM-04).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `cle` | `text` | PK | Clé du paramètre |
| `valeur` | `jsonb` | `NOT NULL` | Valeur typée (scalaire ou objet) |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

### 4.9 `alembic_version`

Table technique gérée par Alembic (révision courante). Jamais modifiée manuellement.

---

## 5. Index

Les index couvrent les champs de recherche exigés par DATA-02 (numéro d'étude, dates, intervenants) et les parcours de l'explorateur (ADM-01). Tous figurent dans les migrations Alembic.

| Table | Index | Type | Usage |
|---|---|---|---|
| `etudes` | `uq_etudes_numero` | unique B-tree | Recherche par numéro d'étude |
| `etudes` | `uq_etudes_hubspot_deal_id` | unique B-tree | Résolution transaction → étude (carte HubSpot) |
| `etudes_json` | `uq_etudes_json_etude_id` | unique B-tree | Accès 1 ↔ 1 depuis l'étude |
| `etudes_json` | `ix_etudes_json_payload` | **GIN** (`jsonb_path_ops`) sur `payload` | Recherche par contenu, notamment par identifiant de contact des intervenants (`personnes.intervenants[*].hubspot_contact_id`) |
| `etudes_json` | `ix_etudes_json_date_signature` | B-tree sur expression `(payload->'dates'->>'signature')` | Filtre par date de signature |
| `etudes_json` | `ix_etudes_json_date_fin` | B-tree sur expression `(payload->'dates'->>'fin_etude')` | Filtre par date de fin |
| `etudes_json` | `ix_etudes_json_schema_version` | B-tree | Suivi des migrations de schéma JSON |
| `documents` | `ix_documents_etude_id` | B-tree | Documents d'une étude (carte, explorateur) |
| `documents` | `ix_documents_type_document_id` | B-tree | Filtre par type |
| `documents` | `ix_documents_statut` | B-tree | Filtre par statut |
| `documents` | `uq_documents_drive_file_id` | unique B-tree | Unicité de la référence Drive |
| `balises` | `uq_balises_type_cle` | unique B-tree composite | Unicité de la clé par type |
| `liaisons_compte` | `uq_liaisons_compte_hubspot_user_id` | unique B-tree | Résolution de l'identité de la carte à chaque requête |
| `liaisons_compte` | `uq_liaisons_compte_membre_id` | unique B-tree | Unicité côté membre |
| `evenements_audit` | `ix_evenements_audit_cible` | B-tree composite (`cible_type`, `cible_id`) | Historique d'une entité |
| `evenements_audit` | `ix_evenements_audit_horodatage` | B-tree | Consultation chronologique |
| `evenements_audit` | `ix_evenements_audit_correlation_id` | B-tree | Suivi de bout en bout d'une requête (NFR-08) |

Les dates du JSON d'étude sont stockées au format ISO 8601 (`AAAA-MM-JJ`) : l'ordre lexicographique des expressions indexées coïncide avec l'ordre chronologique, ce qui rend les filtres par plage efficaces sans colonne dédiée.

## 6. Machine à états des statuts de document

Valeurs autorisées par le `CHECK` de `documents.statut` : `brouillon`, `envoye`, `signe` (DATA-03, INT-06).

```
brouillon ──► envoye ──► signe
```

- Les **transitions** sont contrôlées par la machine à états **applicative** : toute transition non listée est rejetée (DATA-03). La base garantit le domaine de valeurs ; l'application garantit les transitions.
- Tout changement de statut est journalisé dans `evenements_audit` (`action = document.statut`, NFR-04).
- **Extension** : l'ajout d'une valeur (par exemple un statut dédié aux documents importés — point ouvert §15.3 du cahier) se fait par migration du `CHECK` et mise à jour de la machine à états, sans refonte.

## 7. Données d'initialisation (seed)

Le seed est porté par une **migration de données Alembic** (rejouable en environnement neuf) et fournit le référentiel exigé par MET-04 et MET-05 :

| `code` | `libelle` | `famille` | `role_destinataire` | `actif` |
|---|---|---|---|---|
| `CE` | Convention d'étude | `contractuel` | `signataire` | `true` |
| `CC` | Convention cadre | `contractuel` | `signataire` | `true` |
| `BC` | Bon de commande | `contractuel` | `signataire` | `true` |
| `FA` | Facture d'acompte | `tresorerie` | `payeur` | `true` |
| `FI` | Facture intermédiaire | `tresorerie` | `payeur` | `true` |
| `FS` | Facture de solde | `tresorerie` | `payeur` | `true` |

`template_drive_file_id` est nul au seed : l'association d'un template se fait dans l'admin (ADM-03). Les balises ne sont pas seedées.

## 8. Migrations Alembic

- **Une seule tête** de révision ; toute divergence est fusionnée avant merge.
- Les migrations générées par autogénération sont **relues et ajustées à la main** (les index d'expression et les migrations de données ne sont pas autogénérés).
- Chaque migration est **réversible** (`downgrade` implémenté) sauf impossibilité documentée dans la migration.
- Les **index exigés par DATA-02** figurent explicitement dans les migrations (critère d'acceptation).
- Convention de nommage des contraintes déclarée dans les métadonnées SQLAlchemy (§2) — les noms sont stables et prévisibles.
- Toute migration modifiant le schéma met à jour **ce document dans le même commit** (tables, ERD, index).
- Migration de **version du schéma JSON** (MET-07) : procédure documentée avec la migration concernée — mise à jour du modèle Pydantic, migration de données des `payload`, incrément de `schema_version`.

## 9. Rôles PostgreSQL et immuabilité de l'audit

Deux rôles distincts, identifiants fournis par variables d'environnement (NFR-02, NFR-03). En production ils sont provisionnés sur ETIC Data (depuis le 2026-08-30), avec `ALTER DEFAULT PRIVILEGES` owner→app en place — les tables créées par une migration sont donc immédiatement utilisables en DML par le runtime, sans `GRANT` manuel. En développement, c'est `configs.init_roles` de `docker-compose.yml` qui rejoue le même dispositif dans le conteneur `postgres` :

| Rôle | Usage | Droits |
|---|---|---|
| `eticdocs_owner` | Migrations Alembic (CI/déploiement) | Propriétaire du schéma : DDL + DML |
| `eticdocs_app` | Application (FastAPI) | DML sur les tables métier ; sur `evenements_audit` : **`INSERT` et `SELECT` uniquement** |

La restriction `INSERT`/`SELECT` sur `evenements_audit` garantit **au niveau base** que le journal d'audit n'est pas modifiable via l'application (NFR-04), en complément de l'absence d'endpoint de modification.

**Où elle est posée** : dans la migration **`0001_initial`**, immédiatement après la création de la table (`REVOKE UPDATE, DELETE, TRUNCATE` puis `GRANT SELECT, INSERT`), conditionnée au dialecte PostgreSQL — la suite de tests tourne sur SQLite. Ce n'est pas un choix esthétique : le script d'initialisation du conteneur PostgreSQL (`docker-compose.yml`, `configs.init_roles`) ne peut pas la poser, puisqu'il s'exécute à la création du volume, avant que la table n'existe. Si le rôle `eticdocs_app` est absent (poste de développement à rôle unique), la migration **n'échoue pas** mais émet un `WARNING` — visible dans la sortie d'Alembic et dans le journal du serveur PostgreSQL. Un tel avertissement signifie que NFR-04 n'est **pas** garanti au niveau base, et doit être traité.

*Vérification en recette* : avec le rôle `eticdocs_app`, `UPDATE`, `DELETE` et `TRUNCATE` sur `evenements_audit` doivent tous répondre `ERROR: permission denied for table evenements_audit`, tandis que `INSERT` et `SELECT` fonctionnent.

## 10. Données personnelles (revue NFR-05)

Revue des champs à caractère personnel stockés, conformément au principe de minimisation :

| Donnée | Table / champ | Finalité | Base de minimisation |
|---|---|---|---|
| Identifiants de contacts HubSpot | `etudes_json.payload` (bloc Personnes) | Rattacher intervenants et clients à l'étude ; requêtes ultérieures | Référence pseudonymisée — aucune réplication des fiches CRM (nom, email, téléphone restent dans HubSpot) |
| `hubspot_user_id` | `liaisons_compte` | Attribuer les requêtes de la carte à un membre | Identifiant technique seul ; email de rapprochement **non persisté** |
| `membre_id` | `liaisons_compte`, `evenements_audit.acteur_id` | Droits et traçabilité des actions | Identifiant technique seul ; identité résolue à la demande auprès d'ETIC Members |
| Noms de fichiers | `documents.nom_fichier` | Identification des documents | Peut contenir des noms de personnes selon les conventions de nommage — pris en compte par la procédure d'effacement |
| `hubspot_user_id` (copie) | `evenements_audit.details` des entrées `compte.liage` | Prouver *quel* utilisateur HubSpot a été lié à quel membre, et quand | Identifiant technique seul, jamais l'e-mail de rapprochement. Cette copie est **volontairement conservée** : une entrée d'audit amputée de son sujet ne prouve plus rien (NFR-04) — voir la procédure d'effacement ci-dessous |

**Procédure d'effacement / rectification** (sur demande d'une personne concernée) : (1) retirer ou remplacer l'identifiant de contact dans les `payload` concernés via l'API (édition validée, journalisée) ; (2) supprimer la liaison de compte le cas échéant ; (3) traiter les fichiers Drive et leurs références `documents` concernés ; (4) conserver les entrées d'audit, qui ne portent que des identifiants techniques — y compris le `hubspot_user_id` recopié dans `details` des entrées `compte.liage` —, au titre de la traçabilité. Toute exécution de la procédure est journalisée.

## 11. Points ouverts impactant le schéma

Renvois vers `CAHIER_DES_CHARGES.md` §15 — le schéma v1 reste neutre tant qu'ils ne sont pas tranchés :

| Point | Impact potentiel sur le schéma |
|---|---|
| §15.3 — statut des documents importés | Ajout éventuel d'une valeur au `CHECK` de `documents.statut` (§6) |
| §15.5 — répartition champs synchronisés / saisis | Sans impact : le `payload` reste unique, la répartition est portée par le schéma Pydantic et la logique de resynchronisation |
| §15.7 — resynchronisation automatique périodique | Sans impact immédiat ; une table de suivi de tâches planifiées pourrait être introduite |
| §15.9 — rétention et archivage | Ajout éventuel d'un statut d'archivage sur `etudes` (absent en v1) |

**Évolutions Lot 2 réservées** (contraintes d'extensibilité du cahier, non spécifiées ici) : suivi des demandes de signature derrière l'abstraction « fournisseur de signature » (INT-06) et données de génération de documents. Elles s'ajouteront par migrations sans remise en cause des tables v1.

---

## Historique du document

| Date | Révision Alembic | Changement |
|---|---|---|
| 2026-08-14 | *(initiale)* | Schéma v1 — Lot 1 : `etudes`, `etudes_json`, `types_document`, `balises`, `documents`, `liaisons_compte`, `evenements_audit`, `parametres` |
| 2026-08-15 | `0001` → `0002` (tête) | Révision initiale implémentée : `0001_initial` crée les huit tables de §4 et tous les index de §5 (dont les trois index PostgreSQL sur `payload` en SQL explicite) ; `0002_seed_types_document` charge le référentiel de §7 (`CE`, `CC`, `BC`, `FA`, `FI`, `FS`) en *create-only* |
| 2026-08-15 | `0001` (droits) | §9 : le `REVOKE UPDATE, DELETE, TRUNCATE` + `GRANT SELECT, INSERT` sur `evenements_audit` pour `eticdocs_app` est porté par `0001_initial` (dialecte PostgreSQL uniquement, tolérant à l'absence du rôle avec avertissement). Aucun changement de schéma. `0002` sait en outre s'émettre en SQL hors-ligne (`alembic upgrade head --sql`) en conservant la sémantique *create-only* |
| 2026-08-30 | *(inchangée)* | §1 : la base `eticdocs` est provisionnée sur **ETIC Data** (PostgreSQL 18, `etic-data-cb7s2d:5432`) avec ses deux rôles et `ALTER DEFAULT PRIVILEGES` owner→app ; sauvegardes assurées par le service backup d'ETIC Members. Aucun changement de schéma |
