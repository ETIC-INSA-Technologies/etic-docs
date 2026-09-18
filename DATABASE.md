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
    ETUDES ||--o{ ETUDES : "convention cadre de (BC)"
    ETUDES ||--o{ INCOHERENCES : "concernée par"
    TYPES_DOCUMENT ||--o{ DOCUMENTS : "type de"
    TYPES_DOCUMENT ||--o{ BALISES : "définit"

    ETUDES {
        bigint id PK
        text numero UK "3732, 4117, 41171"
        text hubspot_deal_id UK
        text type_contrat "CE, CC, BC"
        bigint convention_cadre_id FK "BC seulement"
    }
    INCOHERENCES {
        bigint id PK
        text nature
        text hubspot_deal_id
        bigint etude_id FK
        timestamptz levee_at "NULL = ouverte"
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
    SESSIONS_ADMIN {
        bigint id PK
        text cle_hash UK
        text membre_id
        timestamptz expire_at
    }
```

`liaisons_compte`, `evenements_audit`, `parametres` et `sessions_admin` sont volontairement **sans clé étrangère** vers les tables métier : les liaisons référencent des identités externes (HubSpot, ETIC Members) et les entrées d'audit doivent survivre à la suppression de leur cible (§4.7).

Les **fichiers** ne sont jamais stockés en base : PostgreSQL porte métadonnées, références et JSON d'étude ; le Drive partagé « ETIC Docs » porte les fichiers (INT-04). Aucune table ne comporte de colonne de contenu binaire.

## 4. Tables

### 4.1 `etudes`

Unité de travail (§5.1 et §5.1.1 du cahier). Une étude ↔ une transaction HubSpot, de l'un des trois types de contrat : convention d'étude (CE), convention cadre (CC), bon de commande (BC).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Identifiant technique |
| `numero` | `text` | `NOT NULL`, `UNIQUE`, `CHECK` de forme selon le type (voir ci-dessous) | Identifiant d'étude (MET-01), dérivé du nom et du type de contrat de la transaction (MET-13, §5.1.1) : `3732` (CE), `4117` (CC), `41171` (BC 1 de la CC 4117). Stocké en `text` pour préserver les zéros de tête |
| `hubspot_deal_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant de la transaction HubSpot (MET-02) |
| `type_contrat` | `text` | `NOT NULL`, `CHECK (type_contrat IN ('CE','CC','BC'))` | Valeur de la propriété HubSpot `type_de_contrat` à la création, ou au dernier alignement sur HubSpot (§5.1.1 du cahier). Tri et exclusion par type dans les recherches |
| `titre` | `text` | `NULL` | Nom de la transaction privé de son identifiant (`4123 - BC 3 - Refonte` → `Refonte`), dérivé par `services/numero_etude.py` et repris à chaque resynchronisation ; nul avant la première, ou si le nom ne porte que l'identifiant. Recopié dans le bloc `etude` du JSON |
| `convention_cadre_id` | `bigint` | `NULL`, FK → `etudes(id)` `ON DELETE RESTRICT` ; `CHECK ((type_contrat = 'BC') = (convention_cadre_id IS NOT NULL))` | Pour un BC, l'étude de sa convention cadre ; nul pour une CE ou une CC |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

`CHECK` de forme de `numero` (`ck_etudes_numero_format`) : `(type_contrat IN ('CE','CC') AND numero ~ '^[0-9]{4}$') OR (type_contrat = 'BC' AND numero ~ '^[0-9]{4}[1-9][0-9]*$')`.

La **source d'attribution** de `numero` est tranchée (§15.1 et §15.6 du cahier, MET-13) : l'identifiant est **dérivé** du nom (`dealname`) et du type de contrat (`type_de_contrat`) de la transaction HubSpot. Aucune séquence ni valeur par défaut n'est donc définie côté base : la valeur est toujours fournie par l'application, et le `CHECK` garantit sa forme (rejet des noms non conformes, MET-14). L'identifiant n'est **jamais** modifié automatiquement, même en cas de renommage de la transaction (MET-15) : l'écart est suivi dans `incoherences` (§4.9) et se corrige dans HubSpot, ou, si HubSpot est juste, par un alignement explicite qui **redérive** l'identifiant (§5.1.1 du cahier) — jamais par saisie. `hubspot_deal_id` ne change que par rattachement explicite, quand la transaction d'origine ne désigne plus l'étude.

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

**Minimisation (NFR-05)** : l'**email n'est pas persisté** — il n'est utilisé que transitoirement lors du rapprochement (AUTH-04). Les droits (`eticdocs.manage` / `eticdocs.write` / `eticdocs.read`) ne sont pas non plus stockés : ils sont résolus auprès d'ETIC Members, unique source de vérité.

### 4.7 `evenements_audit`

Journal d'audit des actions sensibles (NFR-04). **Append-only** : jamais de `UPDATE` ni de `DELETE` (garanti au niveau des droits PostgreSQL, §9).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `horodatage` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `acteur_type` | `text` | `NOT NULL`, `CHECK (acteur_type IN ('membre','systeme'))` | |
| `acteur_id` | `text` | `NULL` | `membre_id` de l'acteur ; `NULL` pour une action système |
| `action` | `text` | `NOT NULL` | Vocabulaire applicatif stable : `document.import`, `document.statut`, `json.edition`, `json.resynchronisation`, `type.modification`, `compte.liage`, `parametre.modification`, `etude.creation`, `etude.alignement_hubspot`, `etude.rattachement`, `incoherence.detection`, `incoherence.levee` |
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

### 4.9 `incoherences`

Écarts constatés entre une étude et sa transaction HubSpot (§5.1.1 du cahier). Une ligne par **épisode** : ouverte à la détection, `levee_at` renseigné quand la cause disparaît. Une ligne levée n'est jamais rouverte — une nouvelle détection ouvre un nouvel épisode. La correction se fait dans HubSpot — quand HubSpot est déjà juste, l'étude peut en outre être alignée sur sa transaction ou rattachée à une autre (§5.1.1 du cahier), ce qui lève l'épisode.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `nature` | `text` | `NOT NULL`, `CHECK (nature IN ('identifiant_en_double','numero_divergent','type_contradictoire'))` | Identifiant déjà pris par l'étude d'une autre transaction ; transaction renommée (MET-15) ; type de contrat contradictoire |
| `hubspot_deal_id` | `text` | `NOT NULL` | Transaction dont le nom ou le type pose problème |
| `etude_id` | `bigint` | `NULL`, FK → `etudes(id)` `ON DELETE CASCADE` | Étude de la transaction, ou, pour un identifiant en double, étude qui détient déjà l'identifiant |
| `details` | `jsonb` | `NULL` | Ce qui a été constaté : identifiants, types, nom de transaction cité (borné à 120 caractères) |
| `detectee_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Ouverture de l'épisode |
| `verifiee_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Dernière vérification ayant confirmé l'écart |
| `levee_at` | `timestamptz` | `NULL` | Disparition de la cause ; nul tant que l'incohérence est ouverte |

Au plus **un épisode ouvert** par nature et par transaction : index unique **partiel** `uq_incoherences_ouverte (nature, hubspot_deal_id) WHERE levee_at IS NULL`. C'est la base qui tranche entre deux vérifications concurrentes.

### 4.10 `sessions_admin`

Session serveur de l'admin web ouverte par le SSO ETIC Members (AUTH-01, `ARCHITECTURE.md` §5.1). Le cookie `eticdocs_session` ne porte qu'une clé opaque ; les jetons vivent ici.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `cle_hash` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) de la clé du cookie — jamais la clé elle-même |
| `membre_id` | `text` | `NOT NULL` | Membre ETIC Members authentifié |
| `jeton_acces_chiffre` | `text` | `NOT NULL` | Jeton d'accès, AES-256-GCM (clé dérivée de `SESSION_SECRET`, `cle_hash` authentifié) |
| `jeton_rafraichissement_chiffre` | `text` | `NULL` | Jeton de rafraîchissement, même chiffrement ; `NULL` face à un ETIC Members antérieur au contrat 1.2 |
| `acces_expire_at` | `timestamptz` | `NOT NULL` | Échéance du jeton d'accès — déclenche le rafraîchissement proactif |
| `expire_at` | `timestamptz` | `NOT NULL` | Fin absolue de la session (12 h au plus), jamais prolongée |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Dernier rafraîchissement |

Cycle de vie : ligne créée au callback SSO, jetons remplacés à chaque rafraîchissement, ligne supprimée à la déconnexion, à un rafraîchissement refusé, ou purgée à la connexion suivante d'un utilisateur une fois `expire_at` passé. **Minimisation (NFR-05)** : ni e-mail, ni nom, ni permission. Les jetons sont chiffrés parce que la base est sauvegardée par un service tiers (§1) et qu'un jeton de rafraîchissement vaut 30 jours côté ETIC Members.

### 4.11 `alembic_version`

Table technique gérée par Alembic (révision courante). Jamais modifiée manuellement.

---

## 5. Index

Les index couvrent les champs de recherche exigés par DATA-02 (numéro d'étude, dates, intervenants) et les parcours de l'explorateur (ADM-01). Tous figurent dans les migrations Alembic.

| Table | Index | Type | Usage |
|---|---|---|---|
| `etudes` | `uq_etudes_numero` | unique B-tree | Recherche par numéro d'étude |
| `etudes` | `uq_etudes_hubspot_deal_id` | unique B-tree | Résolution transaction → étude (carte HubSpot) |
| `etudes` | `ix_etudes_type_contrat` | B-tree | Tri et exclusion par type de contrat (§5.1.1) |
| `etudes` | `ix_etudes_convention_cadre_id` | B-tree | Bons de commande d'une convention cadre |
| `incoherences` | `uq_incoherences_ouverte` | unique B-tree **partiel** (`WHERE levee_at IS NULL`) | Un épisode ouvert par nature et par transaction |
| `incoherences` | `ix_incoherences_hubspot_deal_id` | B-tree | Incohérences d'une transaction (carte HubSpot) |
| `incoherences` | `ix_incoherences_etude_id` | B-tree | Incohérences d'une étude (admin) |
| `incoherences` | `ix_incoherences_levee_at` | B-tree | Écran des incohérences ouvertes |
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
| `sessions_admin` | `uq_sessions_admin_cle_hash` | unique B-tree | Résolution de la session à chaque requête de l'admin |
| `sessions_admin` | `ix_sessions_admin_expire_at` | B-tree | Purge des sessions échues |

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
| `membre_id` | `liaisons_compte`, `evenements_audit.acteur_id`, `sessions_admin` | Droits, traçabilité des actions, session de l'admin | Identifiant technique seul ; identité résolue à la demande auprès d'ETIC Members |
| Noms de fichiers | `documents.nom_fichier` | Identification des documents | Peut contenir des noms de personnes selon les conventions de nommage — pris en compte par la procédure d'effacement |
| Nom de transaction cité | `incoherences.details`, `evenements_audit.details` des entrées `incoherence.*` | Dire quoi corriger dans HubSpot | Nom de transaction borné à 120 caractères — donnée commerciale, pas personnelle, sauf si le nom de la transaction contient un nom de personne |
| `hubspot_user_id` (copie) | `evenements_audit.details` des entrées `compte.liage` | Prouver *quel* utilisateur HubSpot a été lié à quel membre, et quand | Identifiant technique seul, jamais l'e-mail de rapprochement. Cette copie est **volontairement conservée** : une entrée d'audit amputée de son sujet ne prouve plus rien (NFR-04) — voir la procédure d'effacement ci-dessous |

### Procédure d'effacement / rectification

Sur demande d'une personne concernée, dans cet ordre. **Chaque étape indique par quel outil elle s'exécute et si elle laisse une trace** : l'API n'expose aucune route de suppression au Lot 1, et prétendre le contraire rendrait la procédure inapplicable au moment où elle servirait.

| # | Étape | Outil | Journalisée ? |
|---|---|---|---|
| 1 | Retirer ou remplacer l'identifiant de contact dans les `payload` concernés | `PUT /api/v1/etudes/{id}/json` (édition validée) | **Oui** — `json.edition`, avec son acteur |
| 2 | Supprimer la liaison de compte le cas échéant | **SQL direct** sur `liaisons_compte` (rôle `eticdocs_owner`) | **Non** — aucune route de suppression n'existe ; consigner l'exécution hors application |
| 3 | Traiter les fichiers Drive concernés et leurs lignes `documents` | **Console Drive** + **SQL direct** | **Non** — idem |
| 4 | Conserver les entrées d'audit, qui ne portent que des identifiants techniques — y compris le `hubspot_user_id` recopié dans `details` des entrées `compte.liage` | — | Sans objet : le journal est append-only (§9) |

Les étapes 2 et 3 sont **délibérément hors application** : leur ouvrir un endpoint reviendrait à exposer une suppression de données que rien, dans le Lot 1, n'a besoin d'appeler — et une route de suppression qui existe finit par être appelée. Leur exécution relève donc d'un acte d'administration consigné hors de la base, jusqu'à ce que §15.9 (rétention et archivage) tranche la question du cycle de vie des données et, avec elle, de l'outillage qui la porte.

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
| 2026-09-13 | `0003` | §5.1.1 du cahier (décision §15.6) : `etudes.type_contrat` et `etudes.convention_cadre_id`, `CHECK` de forme de `numero` élargi aux bons de commande, table `incoherences` et son index unique partiel. Lignes existantes typées `CE`. **Exercée sur PostgreSQL 17** : `upgrade`, `downgrade`, `upgrade`, contraintes vérifiées par insertion, `alembic check` sans dérive hors écarts documentés de `0001` |
| 2026-09-14 | `0004` (tête) | Table `sessions_admin` (§4.10) : les jetons ETIC Members quittent le cookie, qui était signé mais pas chiffré, pour une session serveur chiffrée au repos — prérequis des jetons de rafraîchissement du contrat 1.2. Aucune donnée migrée : chaque utilisateur se reconnecte une fois |
| 2026-08-30 | *(inchangée)* | §1 : la base `eticdocs` est provisionnée sur **ETIC Data** (PostgreSQL 18, `etic-data-cb7s2d:5432`) avec ses deux rôles et `ALTER DEFAULT PRIVILEGES` owner→app ; sauvegardes assurées par le service backup d'ETIC Members. Aucun changement de schéma |
