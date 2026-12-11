# DATABASE.md — Schéma de la base de données ETIC Docs

> Schéma **effectif** de la base `eticdocs` : tables, colonnes, types, contraintes, index et ERD, mis à jour **dans le même commit** que toute migration qui le modifie. Les exigences métier sont dans `CAHIER_DES_CHARGES.md` (§9 en particulier) ; en cas d'écart avec les migrations, les migrations font foi et ce document se corrige. L'histoire du schéma est dans `git log` et dans la docstring de chaque migration.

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
- **Horodatage** : `created_at` et `updated_at` en `timestamptz NOT NULL DEFAULT now()` ; `updated_at` est écrit par l'ORM (`now()` à chaque `UPDATE`, relu par `RETURNING`), jamais par un service : une seule horloge, celle de la base, et une écriture qui ne change rien ne le fait pas avancer.
- **Valeurs énumérées** : colonnes `text` + contrainte `CHECK`, plutôt que types `ENUM` PostgreSQL — l'extension d'une liste de valeurs se fait par migration simple du `CHECK`. Les valeurs stockées sont en ASCII sans accent (`envoye`, `signe`) ; les libellés affichés (« envoyé », « signé ») relèvent de l'application.
- **Noms internes HubSpot** : la base ne stocke **jamais** les noms internes des libellés d'association (`signataire`, `signataire_decideur`, …). Elle stocke des **clés de rôle métier** (`client`, `intervenant`, `signataire`, `payeur`) ; la résolution vers les libellés d'association passe exclusivement par le module de mapping unique du code (MET-03).
- **Nommage des contraintes et index** : convention SQLAlchemy déclarée dans les métadonnées, appliquée par Alembic — `pk_<table>`, `uq_<table>_<colonnes>`, `fk_<table>_<colonnes>`, `ck_<table>_<nom>`, `ix_<table>_<colonnes>`.

## 3. Vue d'ensemble (ERD)

```mermaid
erDiagram
    ETUDES ||--o| ETUDES_JSON : "possède (0-1)"
    ETUDES ||--o{ DOCUMENTS : "contient"
    ETUDES ||--o{ ETUDES : "convention cadre de (BC)"
    ETUDES ||--o{ INCOHERENCES : "concernée par"
    ETUDES ||--o{ ANALYSES_PHASAGE : "analysée par"
    ETUDES ||--o{ JETONS_DEPOT : "lien de dépôt de"
    TYPES_DOCUMENT ||--o{ DOCUMENTS : "type de"
    TYPES_DOCUMENT ||--o{ TYPES_DOCUMENT_BALISES : "emploie"
    BALISES ||--o{ TYPES_DOCUMENT_BALISES : "employée par"
    TYPES_DOCUMENT ||--o{ TYPES_DOCUMENT_AVENANTS : "avenant de / complété par"
    TYPES_DOCUMENT ||--o{ TYPES_DOCUMENT_TEMPLATES : "template selon le contrat"
    DOCUMENTS ||--o{ DOCUMENTS : "complété par (avenant)"
    DOCUMENTS ||--o{ DOSSIERS_SIGNATURE : "envoyé en signature"
    DOCUMENTS |o--o{ ANALYSES_PHASAGE : "source de"

    ETUDES {
        bigint id PK
        text numero UK "3732, 4117, 41171"
        text hubspot_deal_id UK
        text type_contrat "CE, CC, BC"
        text titre "nom de la transaction"
        bigint convention_cadre_id FK "BC seulement"
        boolean recettes_echeancier "choix de la génération"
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
        text pdf_drive_file_id UK "PDF exporté"
        text origine "importe, genere"
        text statut
        date signe_le "signé seulement"
        text hubspot_contact_id "famille intervenant seulement"
        int numero_intervenant "RM seulement"
        text livrable_id "cible livrable seulement"
        text signataire_contact_id "signataire retenu à la génération"
        bigint document_parent_id FK "avenant seulement"
        text cree_par "membre_id de l'auteur"
    }
    TYPES_DOCUMENT_AVENANTS {
        bigint type_avenant_id PK, FK
        bigint type_parent_id PK, FK
    }
    TYPES_DOCUMENT {
        bigint id PK
        text code UK
        text famille "commercial, contractuel, intervenant, tresorerie, autre"
        text nature UK "type de référence : PC, CE, RM… ; nul pour un type libre"
        text role_destinataire
        text template_drive_file_id
        boolean archive
        boolean accepte_avenants
    }
    TYPES_DOCUMENT_TEMPLATES {
        bigint type_document_id PK, FK
        text type_contrat PK "CE, CC, BC"
        text template_drive_file_id
    }
    TYPES_DOCUMENT_BALISES {
        bigint type_document_id PK, FK
        bigint balise_id PK, FK
    }
    BALISES {
        bigint id PK
        text cle UK
        text titre
        text source "chemin du catalogue ou hubspot.provenance.nom"
        text format "texte, montant, montant_court, montant_lettres, date, liste, siret"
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
    ERREURS {
        bigint id PK
        text empreinte "UK partielle si ouverte"
        text domaine
        text service
        integer occurrences
        timestamptz traitee_le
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
    JETONS_LIAGE {
        bigint id PK
        text nonce_hash UK
        text hubspot_user_id
        timestamptz expire_at
    }
    EMPREINTES_REQUETES_CARTE {
        bigint id PK
        text empreinte UK
        timestamptz expire_at
    }
    ANALYSES_PHASAGE {
        bigint id PK
        bigint etude_id FK
        text drive_file_id "fichier analysé (Drive)"
        text source "phasage, PC, CE, CC, BC"
        bigint document_id FK "document de l'étude analysé"
        text etat "en_cours … echouee"
        jsonb resultat "extraction conservée"
        jsonb ecarts
        text membre_id
    }
    JETONS_DEPOT {
        bigint id PK
        text nonce_hash UK
        bigint etude_id FK
        text membre_id
        timestamptz expire_at
    }
    DOSSIERS_SIGNATURE {
        bigint id PK
        bigint document_id FK
        text fournisseur
        text dossier_externe_id
        text statut "brouillon … annule"
        jsonb suivi "ordre, rôle, statut, date"
        text jeton_retour_empreinte UK
        text envoye_par
    }
```

`liaisons_compte`, `evenements_audit`, `erreurs`, `parametres`, `sessions_admin`, `jetons_liage` et `empreintes_requetes_carte` sont volontairement **sans clé étrangère** vers les tables métier : les liaisons référencent des identités externes (HubSpot, ETIC Members) et les entrées d'audit doivent survivre à la suppression de leur cible (§4.7).

Les **fichiers** ne sont jamais stockés en base : PostgreSQL porte métadonnées, références et JSON d'étude ; le Drive partagé « ETIC Docs » porte les fichiers (INT-04). Aucune table ne comporte de colonne de contenu binaire.

## 4. Tables

### 4.1 `etudes`

Unité de travail (cahier §5.1, §5.1.1) : une étude ↔ une transaction HubSpot, convention d'étude (CE), convention cadre (CC) ou bon de commande (BC).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Identifiant technique |
| `numero` | `text` | `NOT NULL`, `UNIQUE`, `CHECK` de forme selon le type (voir ci-dessous) | Identifiant d'étude (MET-01, MET-13) : `3732` (CE), `4117` (CC), `41171` (BC 1 de la CC 4117). `text` pour préserver les zéros de tête |
| `hubspot_deal_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant de la transaction HubSpot (MET-02) |
| `type_contrat` | `text` | `NOT NULL`, `CHECK (type_contrat IN ('CE','CC','BC'))` | Propriété HubSpot type de contrat à la création, ou au dernier alignement sur HubSpot |
| `titre` | `text` | `NULL` | Nom de la transaction privé de son identifiant (`4123 - BC 3 - Refonte` → `Refonte`), repris à chaque resynchronisation ; nul avant la première, ou si le nom ne porte que l'identifiant. Recopié dans le bloc `etude` du JSON |
| `convention_cadre_id` | `bigint` | `NULL`, FK → `etudes(id)` `ON DELETE RESTRICT` ; `CHECK ((type_contrat = 'BC') = (convention_cadre_id IS NOT NULL))` | Pour un BC, l'étude de sa convention cadre ; nul pour une CE ou une CC |
| `recettes_echeancier` | `boolean` | `NULL` | L'échéancier d'un document généré dessine-t-il les lignes de recette (cahier GEN-13, §15.62) : dernier choix de la fenêtre de génération ; nul tant que rien n'est choisi, ce qui vaut « avec » |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

`CHECK` de forme de `numero` (`ck_etudes_numero_format`) : `(type_contrat IN ('CE','CC') AND numero ~ '^[0-9]{4}$') OR (type_contrat = 'BC' AND numero ~ '^[0-9]{4}[1-9][0-9]*$')`.

`numero` est **dérivé** du nom et du type de contrat de la transaction (cahier §15.1, §15.6, MET-13) : ni séquence ni valeur par défaut côté base, l'application fournit toujours la valeur et le `CHECK` en garantit la forme (MET-14). Il n'est **jamais** modifié automatiquement, même si la transaction est renommée (MET-15) : l'écart est suivi dans `incoherences` (§4.9) et se corrige dans HubSpot, ou par un alignement explicite qui **redérive** l'identifiant — jamais par saisie. `hubspot_deal_id` ne change que par rattachement explicite à une autre transaction.

### 4.2 `etudes_json`

JSON d'étude (cahier §5.4), une ligne par étude, séparé de `etudes` parce que volumineux et souvent réécrit.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `etude_id` | `bigint` | `NOT NULL`, `UNIQUE`, FK → `etudes(id)` `ON DELETE CASCADE` | Relation 1 ↔ 1 |
| `payload` | `jsonb` | `NOT NULL`, `CHECK (jsonb_typeof(payload) = 'object')` | JSON d'étude complet, conforme au schéma Pydantic versionné |
| `schema_version` | `int` | `NOT NULL` | **Dénormalisé** depuis `payload.schema_version` (MET-07). Version courante : **7**, la seule relisible — une ligne dans une autre version est refusée explicitement (§8). Sans index : aucune requête ne filtre dessus |
| `sync_at` | `timestamptz` | nullable | **Dernière synchronisation HubSpot** (MET-08), recopiée dans `payload.sync.synchronise_le` — pas la dernière écriture : une édition la conserve, sans quoi elle rajeunirait des données HubSpot non relues. **Nulle tant qu'aucune synchronisation n'a eu lieu** (bloc `sync` absent) : le JSON est alors tenu pour périmé |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Dernière écriture, quelle qu'en soit la voie. **Jeton de version** de l'édition (ADM-05) : `PUT /etudes/{id}/json` porte le `updated_at` lu et répond `409 json_modifie_entre_temps` s'il diffère, contrôle refait sous `FOR UPDATE` |

**Montants** (cahier §15.39) : HubSpot est leur seul stockage. Le bloc `transaction` du `payload` (montant, montant total sans frais, frais de gestion, éco-participation, et le nombre de JEH `nombre_de_jeh`, champ facultatif ajouté en version 5 sans migration, vide dans un payload écrit avant jusqu'à la resynchronisation suivante ; de même la durée de la garantie en mois `garantie_mois`, propriété `garantie`, champ facultatif de la version 7, sans migration) n'en est que le **reflet**, réécrit à chaque resynchronisation ; le schéma n'a pas de bloc de frais saisis (`frais_saisis`, supprimé en version 5). Le bloc facultatif `regles_frais` (cahier §15.39), ajouté en version 5 sans migration — un bloc facultatif ne change pas de version (§8) —, garde la **règle** de chaque frais (`{"mode": "pourcentage", "valeur": 15}` ou `{"mode": "montant", "valeur": null}`), jamais un montant ; seule la fixation des frais l'écrit.

**Lignes de la transaction** (cahier §15.41) : le bloc facultatif `lignes` du `payload` (reflet des lignes HubSpot, réécrit à chaque resynchronisation) et le champ facultatif `hubspot_line_item_id` d'une phase (sa ligne) sont des ajouts restés en version 5 : aucune migration, une étude plus ancienne se relit avec un bloc vide.

**Validation** : la base ne garantit que la forme minimale (`jsonb` objet). La validation normative — schéma Pydantic versionné, rejet des écritures invalides, recalcul des champs calculés — est **applicative** (DATA-01, MET-06, MET-07) : aucune écriture ne contourne l'API, qui tient `schema_version` et `sync_at` cohérents avec le `payload`.

### 4.3 `types_document`

Référentiel configurable des types de documents (cahier §5.3, §8.3).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `code` | `text` | `NOT NULL`, `UNIQUE` | Code court (`PC`, `CE`, `CEAV`, `RM`, `FA`, …). Celui d'un **type libre** compte de 2 à 6 lettres majuscules ou chiffres, contrôlé **à la création seulement** (cahier §15.29) : un code existant n'est pas revérifié. Le code affiché (`CE AV` pour CEAV) est calculé, pas stocké |
| `libelle` | `text` | `NOT NULL` | Libellé affiché |
| `famille` | `text` | `NOT NULL`, `CHECK (famille IN ('commercial','contractuel','intervenant','tresorerie','autre'))` | **Classe** le type à l'affichage ; ne décide du comportement que d'un type libre, dont elle fixe la cible (voir ci-dessous). Celle d'un type de référence est celle de sa nature et ne change pas (`409 famille_type_reference`) |
| `nature` | `text` | `NULL`, `UNIQUE` (`uq_types_document_nature`), `CHECK (nature IN ('PC','NDA','CE','CC','BC','CEAV','CCAV','BCAV','CERU','BCRE','BCRU','PVFR','PVF','RM','RMAV','RMRU','AUTRE'))` (`ck_types_document_nature`), `CHECK (nature IS NULL OR nature = code)` (`ck_types_document_nature_code`) | Nature d'un **type de référence** (cahier MET-04 amendée) — l'une des dix-sept de `core/natures.py`, dont l'autre document hors catégorie (`AUTRE`, cahier §15.59), seul endroit du code qui en connaisse une ; nulle pour un **type libre**. Un type par nature, dont le code est celui de sa nature |
| `role_destinataire` | `text` | `NOT NULL`, `CHECK (role_destinataire IN ('client','intervenant','signataire','payeur'))` | **Clé de rôle métier** (§2) — jamais le nom interne HubSpot (MET-03, MET-05) |
| `template_drive_file_id` | `text` | `NULL` | Fichier template dans `ETIC Docs/Templates` (ADM-03) ; nul tant qu'aucun n'est associé, et toujours nul pour un type non générable (facture, autre document : refus à l'enregistrement) |
| `archive` | `boolean` | `NOT NULL DEFAULT false` | Un type archivé n'est plus proposé à la génération ni à l'import, mais reste lisible et filtrable (ADM-03) |
| `accepte_avenants` | `boolean` | `NOT NULL DEFAULT false` | Le type **reçoit des avenants** (cahier §15.15) : seul un tel type peut être complété par un type d'avenant (§4.17). Toujours faux pour un type d'avenant — un avenant ne complète jamais un autre avenant |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Balises employées : `types_document_balises` (§4.18) — supprimer un type retire ces rattachements, jamais les balises. Templates propres à un type de contrat : `types_document_templates` (§4.19).

**Types de référence et types libres** (cahier MET-04 amendée, §15.13 révisée). Un **type de référence** (`nature` renseignée) est semé au démarrage avec ses liens d'avenant de départ (§7) et garde le code, la famille et la cible de sa nature ; il s'**archive** mais ne se **supprime** pas (`409 type_reference`), et s'il manque il est recréé au démarrage suivant. Libellé, destinataire, templates, balises et liens d'avenant se règlent comme pour tout type. Un **type libre** (`nature` nulle : factures, types créés dans l'admin) ne peut pas prendre le code d'une nature (`409 code_reserve`).

**Cible d'un type** — ce que ses documents désignent en plus de l'étude : rien (`etude`), un intervenant (`intervenant`, MET-16) ou un livrable (`livrable`, MET-20). **Non stockée** : celle d'un type de référence vient de sa nature (RM, RMAV, RMRU → `intervenant` ; PVFR → `livrable` ; les autres → `etude`), celle d'un type libre de sa famille (`intervenant` → `intervenant`, toute autre → `etude`), par une règle unique, `core/natures.py::cible`. C'est elle, et non la famille, qui décide : invariants de `documents.hubspot_contact_id` et `documents.livrable_id` (§4.5), reprise de l'intervenant par un avenant, liens d'avenant compatibles (§4.17), balises d'intervenant et de livrable (§4.4, §4.18).

### 4.4 `balises`

Référentiel **unique** des balises de template (cahier §8.3, §15.15). Une balise (`{{cle}}` dans un template) se définit **une fois** — clé, titre, source, format (GEN-02, ADM-03) —, puis chaque type choisit celles que ses documents remplissent (§4.18) ; la modifier la modifie pour tous ces types. **Aucune balise n'est semée** (§7).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `cle` | `text` | `NOT NULL`, `UNIQUE` (`uq_balises_cle`) | Nom de la balise dans le template, sans accolades. Unique dans tout le référentiel : `{{date_signature}}` veut dire la même chose dans une convention et dans son avenant. Forme vérifiée à l'enregistrement (ni accolade, ni saut de ligne, ni espace en bord) |
| `titre` | `text` | `NOT NULL`, `CHECK (titre <> '')` (`ck_balises_titre`) | **Nom lisible** de la balise (« Acompte - montant HT »), sous lequel l'admin la présente ; une ligne de 200 caractères au plus, sans espace en bord (vérifié à l'enregistrement). Repris de la description ou de la clé par la migration 0050 (§8) |
| `description` | `text` | `NULL` | Explication facultative : ce que la balise affiche, où l'employer |
| `source` | `text` | `NOT NULL`, `CHECK (source <> '')` (`ck_balises_source`) | Donnée affichée, toujours renseignée. Soit un **chemin du catalogue** des données préparées par ETIC Docs (`dates.signature`, `phases[1].titre`, `intervenant.nom`), soit une **propriété du portail HubSpot**, `hubspot.<provenance>.<nom interne>` (`hubspot.entreprise.name` ; provenances `transaction`, `entreprise`, `client`, `signataire`, `payeur`, `intervenant`). La base n'en vérifie que la non-vacuité : la grammaire des chemins vit dans le code (`services/resolution_balises.py`) et le portail fait autorité sur ses propriétés (vérifiées à l'enregistrement) — un `CHECK` ne pourrait que diverger. Seul le **nom** d'une propriété est en base, jamais sa valeur (§10) |
| `format` | `text` | `NOT NULL DEFAULT 'texte'`, `CHECK (format IN ('texte','montant','montant_court','montant_lettres','date','liste','siret'))` | Format de rendu (GEN-02 ; GEN-18 pour `montant_lettres`). Le couple source + format est vérifié **à l'enregistrement**, pas à la génération où le template serait déjà copié sur le Drive. Une propriété du portail n'admet jamais `liste` |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Deux règles applicatives franchissent la table, refusées dès le rattachement plutôt qu'à la génération : une balise dont la source désigne l'intervenant ne s'emploie que sur un type qui a l'intervenant pour cible (§4.3 ; `422 balises_hors_famille` au rattachement, `409 balise_employee_hors_famille` au changement de source) ; une balise qui lit le document d'origine d'un avenant (`avenant.*`) ne s'emploie que sur un type d'avenant (`422 balises_hors_avenant` au rattachement, `409 balise_employee_hors_avenant` au changement de source, `409 balises_hors_avenant` si le type cesse d'être un avenant — liens retirés, ou son seul type d'origine retiré ou supprimé).

### 4.5 `documents`

Référence d'un fichier stocké sur le Drive partagé (cahier §8.1, §8.2, INT-03, INT-04).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `etude_id` | `bigint` | `NOT NULL`, FK → `etudes(id)` `ON DELETE RESTRICT` | Rattachement obligatoire à une étude |
| `type_document_id` | `bigint` | `NOT NULL`, FK → `types_document(id)` `ON DELETE RESTRICT` | |
| `drive_file_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant du fichier sur le Drive partagé — l'ouverture passe par le lien Drive, jamais par un contenu en base |
| `nom_fichier` | `text` | `NOT NULL` | Nom du fichier au moment du référencement |
| `statut` | `text` | `NOT NULL`, `CHECK (statut IN ('brouillon','envoye','signe'))` | Statut de suivi (DATA-03, INT-06) — transitions contrôlées par la machine à états applicative (§6) |
| `hubspot_contact_id` | `text` | `NULL`, `CHECK (hubspot_contact_id IS NULL OR hubspot_contact_id <> '')`, indexé | Intervenant **désigné** par un document intervenant (MET-16), par son identifiant de contact HubSpot — jamais son nom ni aucune autre donnée de la personne (MET-18, §10). Filtre intervenant de l'explorateur (ADM-01, DATA-02) |
| `livrable_id` | `text` | `NULL`, `CHECK (livrable_id IS NULL OR livrable_id <> '')`, indexé | Livrable **désigné** par un document de livrable (MET-20, le PVFR), par son identifiant dans le JSON d'étude (`livrables[].id`), stable au renommage comme au déplacement. Son numéro L<n> et son nom se lisent dans le JSON au moment où ils servent |
| `signataire_contact_id` | `text` | `NULL`, `CHECK (signataire_contact_id IS NULL OR signataire_contact_id <> '')` | Contact « Signataire » **retenu à la génération** (cahier §15.61), par son identifiant de contact HubSpot seul (MET-18) : choisi dans la fenêtre quand plusieurs contacts portent le libellé, sinon le seul qui le porte. Nul pour un document qui ne lit pas le signataire, ou importé. L'envoi en signature l'adresse à ce contact (SIG-02) ; réécrit par la régénération d'un brouillon |
| `pdf_drive_file_id` | `text` | `NULL`, `UNIQUE`, `CHECK (pdf_drive_file_id IS NULL OR pdf_drive_file_id <> '')` | **PDF exporté** du document (GEN-05), à côté de lui sur le Drive. Une colonne plutôt qu'une ligne : le PDF n'est pas un document de plus, c'est une autre forme du même, qui partage type, étude, intervenant et statut. `UNIQUE` : un fichier n'est le PDF que d'un document — un second export met l'ancien à la corbeille et réécrit la colonne |
| `origine` | `text` | `NOT NULL DEFAULT 'importe'`, `CHECK (origine IN ('importe','genere'))` | Import manuel (ADM-02) ou génération (GEN-03). **Deux usages, aucun autre** : GEN-06 ne remplace qu'un brouillon produit par ETIC Docs — jamais un fichier déposé par un membre —, et GEN-05 n'exporte qu'un document natif Google, ce que n'est pas un `.docx` ou un PDF importé |
| `signe_le` | `date` | `NULL`, `CHECK ((statut = 'signe') = (signe_le IS NOT NULL))` (`ck_documents_signe_le`) | Date de signature (cahier §15.16), renseignée exactement pour un document `signe` ; réelle ou **présumée** selon la voie — voir ci-dessous. Citée par les avenants (balise `avenant.date_origine`) |
| `numero_intervenant` | `integer` | `NULL`, `CHECK (numero_intervenant IS NULL OR numero_intervenant >= 1)` (`ck_documents_numero_intervenant`) | **Numéro d'intervenant** que porte un RM (cahier §15.29) : rang du premier RM de son intervenant dans l'étude, repris par les RM suivants de la même personne et lu par ses avenants (référence `3732/RM2/AV1`). Posé à la création du RM, sous verrou de l'étude, jamais changé ensuite — une régénération garde la ligne. Nul pour tout autre document |
| `document_parent_id` | `bigint` | `NULL`, FK → `documents(id)` `ON DELETE NO ACTION`, indexé | Document d'origine qu'un **avenant** complète (cahier §15.14), jamais un autre avenant. `NO ACTION` plutôt que `RESTRICT` : la vérification attend la fin de l'instruction, si bien qu'un document ne disparaît pas **seul** avant ses avenants, mais qu'un seul `DELETE` emporte une étude et tous ses documents, avenants compris |
| `cree_par` | `text` | `NULL`, `CHECK (cree_par IS NULL OR cree_par <> '')` (`ck_documents_cree_par`) | **Auteur du fichier actuel** : `membre_id` ETIC Members de qui l'a importé (ADM-02) ou généré (GEN-03), jamais un nom (§10) — le nom est lu dans l'annuaire à l'affichage (`INTEGRATIONS.md` §2.4). Une régénération qui garde la ligne (GEN-06) le remplace ; l'auteur précédent reste dans le journal d'audit. Nul pour un document antérieur dont le journal ne nommait pas l'auteur (migration 0049, §8) |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

`ON DELETE RESTRICT` : ni une étude ni un type ne se suppriment tant que des documents les référencent ; pour un type, le service refuse en `409` et propose l'archivage. La suppression confirmée d'une étude retire d'abord ses documents, puis l'étude ; les fichiers du Drive restent.

**Régénération** (GEN-06) : celle d'un **brouillon généré** réécrit `drive_file_id`, `nom_fichier` et remet `pdf_drive_file_id` à `NULL` **sur la même ligne** — l'identifiant du document ne change pas et son historique d'audit reste d'un seul tenant ; celle d'un document `envoye` ou `signe` **insère une nouvelle ligne** après confirmation, l'ancienne intacte. L'ancien fichier et son PDF partent à la **corbeille** du Drive, jamais supprimés définitivement (INT-05), et seulement après le `commit` de la nouvelle référence (NFR-06). Déroulé : `ARCHITECTURE.md` §1, `services/generation/`.

**Un brouillon généré par cible** (GEN-06). L'index unique **partiel** `uq_documents_brouillon_genere` porte sur `(etude_id, type_document_id, coalesce(hubspot_contact_id, ''), coalesce(livrable_id, ''), coalesce(document_parent_id, 0))`, restreint à `statut = 'brouillon' AND origine = 'genere'` : exactement l'ensemble que la régénération remplace. Les `coalesce` rendent « aucune cible » comparable — deux `NULL` ne se valent pas dans un index unique, et `NULLS NOT DISTINCT` n'existe ni avant PostgreSQL 15 ni sous SQLite. Il tranche entre deux **premières** générations simultanées de la même cible (admin et carte, deux membres), qui n'avaient aucune ligne à verrouiller : la seconde est refusée au référencement (`409`, `details.contrainte = "uq_documents_brouillon_genere"`), après la copie, donc compensée (NFR-06). Restent légitimes : un brouillon **importé** à côté d'un brouillon généré, des documents envoyés ou signés, d'autres cibles.

**Invariant applicatif de `hubspot_contact_id`** (MET-16) : renseigné exactement pour les documents dont le type a l'**intervenant pour cible** (§4.3), nul pour tous les autres. La base **ne peut pas** le garantir : la cible se lit sur `types_document`, un `CHECK` ne franchit pas la table, et un déclencheur coûterait plus qu'il ne rapporterait pour un invariant que toutes les écritures traversent déjà. Tenu par `services/documents.py`, avant tout dépôt sur le Drive : `422` sur ce champ pour un RM sans intervenant, un contact absent du bloc Personnes du JSON, ou un intervenant posé sur un document d'une autre cible. Le `CHECK` dit seulement qu'un identifiant présent n'est pas vide — sans quoi « pas d'intervenant » aurait deux formes.

**Invariant applicatif de `livrable_id`** (MET-20) : renseigné exactement pour les documents dont le type a le **livrable pour cible**, nul pour les autres, et, à l'écriture, avec un livrable présent dans le JSON d'étude ; même raison, refus `422` sur `livrable_id` (`livrable_obligatoire`, `livrable_non_attendu`, `livrable_inconnu`, `livrable_disparu`). Un livrable qui **quitte** ensuite le JSON laisse le document **orphelin** : la colonne n'est pas effacée, le document est signalé (`livrable_pvfr_orphelin`, §4.9) et seule sa régénération est refusée. Le signalement se lève quand le livrable réapparaît — une écriture du JSON peut reprendre un identifiant cité par un document, et n'en attribue jamais un neuf qui en soit un — ou quand l'admin rattache le document à un autre livrable (`PATCH /documents/{id}/livrable`). La régénération d'un PVFR cherche le document de même type **et de même livrable**.

**Date de signature réelle, saisie ou présumée** (cahier §15.16). Par la **signature électronique** (§4.20), `signe_le` est la date réelle : l'horodatage du fournisseur, en date civile à Paris. À l'import d'un document déjà signé (ADM-02), c'est la date **saisie** (`signe_le` du formulaire), obligatoire et jamais postérieure au jour à Paris. Par la voie manuelle (`PATCH /documents/{id}/statut`), ETIC Docs apprend la signature sans la voir : `signe_le` est la date **du jour (UTC) du passage à `signe`**, pas celle écrite sur le document, qui peut la précéder de plusieurs jours. Aucun écran ne la corrige, et l'interface ne signale pas qu'elle est présumée : **elle peut être fausse** dans un avenant généré, qui doit être relu.

**Invariant applicatif de `document_parent_id`** (cahier §15.14) : renseigné exactement pour les documents dont le type est un **type d'avenant** (lié dans `types_document_avenants`, §4.17), nul pour les autres ; le parent est de la **même étude**, d'un type **lié** à celui de l'avenant, **`signe`** au moment du rattachement, et n'est pas lui-même un avenant. Un avenant qui a l'intervenant pour cible reprend le `hubspot_contact_id` de son parent. Tenu par `services/avenants.py`, **à l'écriture** (import et génération, avant tout dépôt sur le Drive), parce qu'il franchit la table. **Non rétroactif** : un document référencé avant que son type ne devienne un type d'avenant reste sans parent, rien ne disant quel document il complétait.

- **Rang d'avenant** (AV1, AV2…) : ordre d'insertion (`id` ; pas `created_at`, que fausse une horloge qui recule) parmi les avenants du même parent, **non stocké** — porté par le nom du fichier généré et servi avec chaque document. Le rang décidé avant la copie est revérifié au référencement sous le verrou de ligne du parent : une génération concurrente qui l'a pris fait refuser la seconde (`409 avenant_concurrent`, copie mise à la corbeille).
- **Une seule rupture engagée par document d'origine** (cahier §15.29) : une rupture (CERU, BCRU, RMRU) ne passe à `envoye` ou `signe` — à la main ou à l'import — que si son parent n'en a pas d'autre envoyée ou signée (`409 rupture_deja_engagee`) ; plusieurs brouillons de rupture peuvent coexister. Contrôlé sous le verrou de ligne du parent : la sorte « rupture » se lit sur `types_document.nature`, qu'un index partiel sur `documents` ne peut pas exprimer.
- La famille d'un type libre ne change pas si cela change sa cible tant que le type a des liens d'avenant (`409 famille_type_lie`).

### 4.6 `liaisons_compte`

Association `hubspot_user_id ↔ membre ETIC Members` établie par rapprochement automatique dans l'annuaire — sur `hubspot_id` ou sur l'e-mail — ou par liage SSO confirmé (AUTH-04, AUTH-05).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `hubspot_user_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant utilisateur HubSpot issu de la requête signée |
| `membre_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant du membre côté ETIC Members, tel que fourni par le SSO — un membre ↔ un utilisateur HubSpot |
| `methode` | `text` | `NOT NULL`, `CHECK (methode IN ('rapprochement_email','rapprochement_hubspot_id','sso'))` | Rapprochement automatique sur `hubspot_id` (repris dans l'audit sous `details.critere`), ou liage SSO. `rapprochement_email` n'est jamais écrit (l'e-mail n'est pas un critère, AUTH-04) : le `CHECK` l'admet encore, aucune ligne ne le porte |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Minimisation (NFR-05)** : l'**e-mail n'est ni persisté ni journalisé** ici — seul le liage explicite le garde quelques minutes, dans `jetons_liage` (§4.11) ; masquage dans les journaux : §10. Les droits (`eticdocs.manage` / `write` / `read`) ne sont pas stockés : ETIC Members les résout.

### 4.7 `evenements_audit`

Journal d'audit des actions sensibles (NFR-04). **Append-only** : jamais de `UPDATE` ni de `DELETE` (garanti au niveau des droits PostgreSQL, §9).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `horodatage` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `acteur_type` | `text` | `NOT NULL`, `CHECK (acteur_type IN ('membre','systeme'))` | |
| `acteur_id` | `text` | `NULL` | `membre_id` de l'acteur ; `NULL` pour une action système |
| `action` | `text` | `NOT NULL` | Vocabulaire stable, contraint à l'écriture par `services/audit.py::ACTIONS_CONNUES` (qui fait foi) : `document.import`, `document.statut`, `document.generation`, `document.export_pdf`, `document.livrable`, `document.renommage` (`nom_avant`, `nom_apres`, `pdf_renomme`), `document.suppression` (`type`, `statut`, `nom_fichier`, fichiers mis à la corbeille), `retribution.confirmation`, `frais.fixation` (règles des frais enregistrées et montants écrits dans HubSpot : `saisies`, détails `hubspot_avant` / `hubspot_apres`, cahier HUB-11), `transaction.alignement_montants` (prix, JEH, frais en pourcentage et montant reportés dans HubSpot : mêmes détails, cahier §5.1.1), `transaction.ecriture_dates` (dates et garantie corrigées dans le JSON écrites dans HubSpot : mêmes détails, cahier §5.1.1), `transaction.ecriture_type` (type de contrat de l'étude écrit dans HubSpot : `type_avant`, `type_apres`, cahier §5.1.1), `phasage.montants` (montants du phasage appliqué écrits dans HubSpot : `analyse_id`, mêmes détails, cahier PHA-06, §15.39), `acompte.confirmation` (GEN-18 : `type_code`, `actif`, `pourcentage`), `type_client.confirmation` (GEN-14 : `type_code`, `type_client`), `recettes.confirmation` (GEN-13 : `type_code`, `recettes`), `synthese_cc.confirmation` (GEN-20 : `type_code`, nombre d'`objectifs`), `json.edition`, `json.resynchronisation` (la seule demandée depuis la carte ou l'admin, cahier §15.56), `json.correction` (GEN-17 : `type_code`, `listes`, `incoherences` créées, compteurs), `type.modification`, `type.suppression`, `balise.creation`, `balise.modification`, `balise.suppression`, `compte.liage`, `parametre.modification`, `etude.creation`, `etude.alignement_hubspot`, `etude.rattachement`, `etude.suppression`, `incoherence.detection`, `incoherence.levee`, `phasage.depot`, `phasage.analyse`, `phasage.contexte`, `phasage.reverification`, `phasage.repartition`, `phasage.correction` (PHA-06 : `listes`, compteurs — le résultat conservé de l'analyse est corrigé), `phasage.application`, `phasage.abandon`, `document.signature_envoi`, `document.signature_annulation`, `document.signature_relance` (SIG-10 : `dossier_id`, `fournisseur`, rôles des signataires — jamais leurs noms ni e-mails), `document.signature_signe` et `document.signature_echec` (acteur `systeme` : `statut`, `motif_fin`, `signe_le`, fichiers déposés), `slack.canal_intervenants` (HUB-14 : `canal`, `cree`, `abouti`, et, l'action aboutie, des **nombres** — `invites`, `deja_membres`, `introuvables`, `non_invites` —, jamais un nom, un e-mail ni un identifiant Slack de personne ; un canal créé est journalisé même si la suite échoue, `abouti` à faux) |
| `cible_type` | `text` | `NOT NULL` | Type d'entité visée (`etude`, `document`, `type_document`, `balise`, `liaison_compte`, …) |
| `cible_id` | `text` | `NOT NULL` | Identifiant de la cible, stocké en `text` |
| `details` | `jsonb` | `NULL` | Contexte complémentaire (avant/après, paramètres) |
| `correlation_id` | `text` | `NULL` | Identifiant de corrélation de la requête (NFR-08) |

Pas de FK vers les tables métier : les entrées d'audit **survivent** à la suppression de leur cible.

**Balises et types** : `balise.*` vise la balise (`cible_type = 'balise'`) et porte sa clé ; `balise.suppression` nomme les types dont elle est retirée (`details.types_retires`). Le choix des balises d'un type est une `type.modification` (`details.operation = "balises"`, `ajoutees` / `retirees`), comme ses liens d'avenant (`details.operation = "avenants"`, §4.17) ou ses templates par contrat (`details.champs_modifies` : `templates_contrat.BC`, sans identifiant Drive). L'import des balises de référence (`scripts/importer_balises.py`) écrit les mêmes entrées, par l'acteur système avec `details.origine = "import"` : une `balise.creation` par balise créée, une `type.modification` par type dont il change le choix (`retirees = []` — il ne détache rien —, et `remises` : celles des `ajoutees` que l'admin avait retirées de ce type). Écarts, refus et types absents ne s'écrivent pas : ils sont dans le rapport du script.

### 4.8 `parametres`

Paramètres applicatifs persistés (ADM-04).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `cle` | `text` | PK | Clé du paramètre |
| `valeur` | `jsonb` | `NOT NULL` | Valeur typée (scalaire ou objet) |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Seules les clés que le code lit s'écrivent**, validées à l'écriture (`422` sinon) ; toute autre clé est refusée (`400`) et une ligne hors registre écrite hors API n'est pas listée — accepter une clé ou une valeur que le traitement ignorerait laisserait croire à un réglage sans effet. Le registre (`services/parametres.py::REGLAGES`) donne aussi le **défaut** d'une clé lue, qui s'applique tant qu'elle n'est pas enregistrée ; il n'est jamais enregistré : `PUT` au défaut supprime la clé (réponse `null`, journalisé) et le seed ne pose aucun paramètre (§7) — un défaut changé dans le code s'applique ainsi à tout réglage que personne n'a écarté (migration 0052, §8) :

| Clé | Valeurs admises | Défaut | Usage |
|---|---|---|---|
| `pourcentage.frais_gestion_defaut` | **pourcentage** du montant total, frais compris, de 0 inclus à 100 exclu (`12` = 12 %) | `12` | Règle des frais de gestion quand l'étude n'en a pas d'enregistrée (`regles_frais`) et que la transaction ne les porte pas : appliquée à l'import du phasage, qui en écrit le **montant** dans HubSpot (ADM-04, cahier MET-19, §15.39) |
| `pourcentage.eco_participation_defaut` | idem | `3` | Éco-participation, même règle |
| `montant.prix_jeh_defaut` | nombre **entier** d'euros, de 1 à 5000 (`true` n'en est pas un) | `450` | Prix du JEH d'une phase dont le phasage ne donne pas le prix, lu quand l'analyse établit son complément (ADM-04, PHA-04) |
| `pourcentage.acompte_defaut` | **pourcentage visé** du montant total HT, frais compris (GEN-18), de 1 à 99 inclus au centième — la plage de l'acompte du JSON d'étude ; hors plage (écrit hors API), ignoré au profit de 30 | `30` | Acompte proposé, toujours **actif**, à la génération d'une PC, CE ou BC (ADM-04, GEN-18) |
| `retribution.taux_normal_min` / `retribution.taux_normal_max` | **pourcentage entier** de 0 à 100 ; la basse ne dépasse pas la haute **en vigueur** (enregistrée, sinon son défaut), contrôlé à l'écriture de chacune ; deux bornes inversées (écrites hors API) ramènent l'intervalle à son défaut | `50` / `60` | Intervalle normal du taux de rétribution : hors de lui, la fenêtre de rétribution avertit d'un taux inhabituel (ADM-04, GEN-08) |
| `duree_recette_intermediaire_semaines` | nombre **entier** de semaines, de 1 à 52 (`true` n'en est pas un) | `1` | Recette d'un livrable **intermédiaire** (ADM-04, GEN-13 ; comptée dans la balise `etude.duree_semaines`, sauf échéancier sans recettes) |
| `duree_recette_finale_semaines` | idem | `2` | Recette du livrable **final**, rattaché à la dernière phase non optionnelle (idem) |
| `signature.validite_jours` | nombre **entier** de jours, de 1 à 365 | `30` | Validité d'une demande de signature depuis son envoi ou sa dernière relance, quand le prestataire ne donne pas l'échéance : `dossiers_signature.expire_le` (cahier INT-12) |
| `signature.rappel_expiration_jours` | nombre **entier** de jours, de 1 à 30 | `5` | Jours avant l'échéance où le rappel d'expiration est posté dans le canal d'étude (INT-12) |
| `slack.canal_alertes` | identifiant de canal Slack (`C` ou `G`, puis 6 à 20 majuscules et chiffres), ou `""` | *(aucun)* | Canal des alertes d'erreur (cahier INT-13) ; vide, absent ou inexploitable (écrit hors API) : aucune alerte |
| `delai_validite_proposition_jours` | nombre **entier** de jours, de 1 à 365 | `30` | Validité d'une proposition commerciale depuis sa génération (ADM-04, balise `etude.date_validite_proposition`) |
| `ia.cle_api` | chaîne de 16 à 500 caractères — **secret** (voir ci-dessous) | *(aucun)* | Clé API du fournisseur d'IA (ADM-04, INT-09) ; absente ou illisible, l'analyse du phasage est refusée explicitement |
| `ia.modele` | identifiant de modèle (lettres, chiffres, `.`, `_`, `-`, sans espace) | `claude-sonnet-5-5` | Modèle du fournisseur d'IA (INT-09) |
| `ia.effort` | l'un de `low`, `medium`, `high` | `low` | Effort du fournisseur d'IA (ADM-04, `INTEGRATIONS.md` §6.3) |
| `signature.adresse_president` | `{"active": bool, "email": str \| null}`, rien d'autre ; `email` une adresse ASCII (partie locale en lettres, chiffres et `._%+-`, domaine d'au moins deux segments non vides), obligatoire si `active` | *(aucun)* | Cochée, la demande de signature du président part à `email` telle quelle, au lieu de la sous-adresse `+signature` de son adresse d'ETIC Members (SIG-02, cahier §15.35) ; absente, décochée ou inexploitable (écrite hors API), l'annuaire fait foi |
| `hubspot.propriete_transaction.<nom>` (12 clés : `type_de_contrat`, `montant_total_sans_frais`, `frais_de_gestion`, `eco_participation`, `nombre_de_jeh`, `date_signature`, `date_de_fin`, `garantie`, `charge_de_qualite`, `responsable_ua`, `slack_intervenant_id`, `slack_canal_etude_id`) | nom interne de propriété HubSpot (minuscules, chiffres, `_`, lettre en tête), ni propriété standard lue sous son nom, ni nom déjà pris par une autre clé de la catégorie, différent de son défaut ; **existant sur le portail** | *(aucun)* | Correspondance HubSpot (§15.12 du cahier) : nom sur le portail de la propriété personnalisée de transaction ; repli sur celui du portail d'ETIC — `<nom>`, sauf pour une propriété que ce portail a renommée sans que le nom interne change (table du code, `services/correspondance_hubspot.py`) |
| `hubspot.propriete_contact.<nom>` (7 clés : `civilite_contact`, `type_de_contact`, `adresse`, `code_postal`, `date_of_birth`, `nationalite`, `n__de_securite_social`) | idem, propriété de contact | *(aucun)* | Idem, propriétés de contact lues à la génération (GEN-07) ou, pour le type de contact, à l'envoi en signature (SIG-02) |
| `hubspot.propriete_ligne.<nom>` (3 clés : `numero_de_phase`, `semaine_de_debut`, `semaines`) | idem, propriété de ligne de produit | *(aucun)* | Idem, propriétés personnalisées des lignes de la transaction (§15.41 du cahier) |
| `hubspot.type_contrat.ce` / `.cc` / `.bc` | chaîne de 1 à 100 caractères, sans espace en bord, trois valeurs distinctes, différentes de leur défaut ; **option de la propriété type de contrat** du portail | *(aucun)* | Valeur de la propriété type de contrat qui désigne CE, CC ou BC ; repli sur le code. Clé en minuscules : la forme des clés l'impose |
| `hubspot.type_contact.intervenant_valide` / `.intervenant_alumni` | chaîne de 1 à 100 caractères, sans espace en bord, deux valeurs distinctes, différentes de leur défaut ; **option de la propriété type de contact** du portail | *(aucun)* | Valeurs de la propriété type de contact qui disent un intervenant valide (SIG-02, §15.48 du cahier ; validité « Valide » de HUB-03) ou alumni (validité « Alumni ») ; repli sur `intervenant valide` et `intervenant alumni` |
| `hubspot.civilite.m` / `.mme` | chaîne de 1 à 100 caractères, sans espace en bord, deux valeurs distinctes, différentes de leur défaut ; **option de la propriété civilité du contact** du portail | *(aucun)* | Valeurs de la propriété civilité du contact qui disent Monsieur ou Madame (`<personne>.civilite`, §15.21 du cahier) ; repli sur `M.` et `Mme.`. Clé tirée de la valeur, en minuscules et sans point |
| `hubspot.association.<rôle>` (`client`, `intervenant`, `signataire`, `payeur`) | chaîne de 1 à 100 caractères, quatre libellés distincts, différents de leur défaut ; **libellé d'association transaction → contact** du portail | *(aucun)* | Libellé d'association du rôle (MET-03) ; repli sur la table de `services/roles_hubspot.py` |
| `ia.prompt.phasage.systeme` | chaîne non vide de 50 000 caractères au plus, différente du texte par défaut | *(aucun)* | Prompts IA (§15.42 du cahier) : prompt système de l'analyse du phasage, seul texte réglable ; repli sur le texte par défaut de `integrations/ia/prompt.py` |

**Secret d'intégration** (NFR-02) : jamais stocké en clair. Forme `{"chiffre": "v1.…", "apercu": "sk-ant-api03-1FL...ZwAA"}` — AES-256-GCM, clé dérivée de `ENCRYPTION_KEY` par HKDF avec un contexte propre aux paramètres (distinct de celui de `sessions_admin`, §4.10), chiffré **lié à sa clé de paramètre** : recopié sous une autre clé, il ne se déchiffre pas. En **écriture seule** : l'API n'en rend que `{"secret": true, "apercu": "…"}`, le journal d'audit n'en garde ni le clair ni le chiffré (`[REDIGE]`), et le clair n'est relu que pour l'appel sortant. Une `ENCRYPTION_KEY` changée rend le secret illisible : il se ré-enregistre, il ne se répare pas.

**Correspondance HubSpot** (clés `hubspot.*`) : écrites **uniquement** par `PUT /api/v1/correspondance-hubspot`, qui vérifie les noms modifiés sur le portail et journalise chaque clé (`parametre.modification`) ; un nom remis à son défaut supprime la clé, comme pour les autres réglages (migration 0053, §8) ; les routes génériques ne les listent pas et refusent de les écrire (`400`). Seule exception à la relecture en base : la correspondance est relue au démarrage et tenue en mémoire du processus (un seul worker), remplacée après le commit de chaque écriture — le client HubSpot qui la lit n'a pas de session. Une valeur non admise écrite hors de l'API est ignorée (repli sur le défaut) ; deux noms identiques dans une catégorie font retomber toute la catégorie sur ses défauts.

**Prompts IA** (clés `ia.prompt.*`) : écrites **uniquement** par `PUT /api/v1/prompts-ia/{cle}`, qui supprime la clé quand le texte est celui par défaut (aux espaces de bord près), chaque écriture et suppression journalisée (`parametre.modification`) ; les routes génériques ne les listent pas et refusent de les écrire (`400`). Rétablir un texte supprime sa clé plutôt que d'y recopier le défaut : un défaut amélioré dans le code s'applique aux textes que personne n'a modifiés. Relues à chaque analyse ; une valeur illisible écrite hors de l'API vaut le défaut.

### 4.9 `incoherences`

Écarts constatés entre une étude et sa transaction HubSpot (cahier §5.1.1), y compris ceux que crée une correction libre du JSON d'étude (MET-17). Une ligne par **épisode** : ouverte à la détection, `levee_at` posé quand la cause disparaît ; une ligne levée n'est jamais rouverte, une nouvelle détection ouvre un nouvel épisode. La correction se fait dans HubSpot ; quand HubSpot est déjà juste, aligner l'étude sur sa transaction ou la rattacher à une autre lève aussi l'épisode.

`json_divergent`, `contenu_incoherent`, `livrables_a_rattacher` et `montant_incoherent` sont **portées par la donnée** : recalculées à chaque écriture du JSON (édition, resynchronisation, phasage), elles se lèvent dès que la valeur cesse de diverger.

- `contenu_incoherent` cite dans `details.controles` les contrôles en échec : `intervenant_non_associe`, `total_jeh`, `repartition_jeh_phase` (JEH des intervenants d'une phase ≠ JEH de la phase, ou intervenant cité deux fois — contrôle interne au JSON), `prix_total` — les totaux ne portant que sur les phases **facturées** (GEN-16) —, et les contrôles internes du rattachement à une phase, `livrable_sans_phase` et `element_client_sans_phase` (GEN-16 ; vérifiés seulement quand le JSON a des phases ; `details.controles` est libre). Ouverte **seule**, elle ne refuse ni les actions de phasage ni les fenêtres de la génération (aperçu, correction, acompte ; GEN-17), mais toujours la génération, la rétribution et l'import (exception à MET-10).
- `livrables_a_rattacher` ne cite plus que `livrable_pvfr_orphelin` (MET-20) : un document de livrable dont le `livrable_id` n'est plus dans le JSON, nommé dans `details.valeurs` par son identifiant et son nom de fichier ; vérifié à chaque écriture du JSON et au rattachement d'un document à un autre livrable. C'est la seule nature **non bloquante** : elle ne refuse aucune action de MET-10, seule la régénération du document concerné est refusée (§4.5).
- `montant_incoherent` cite `montant_transaction` (cahier §15.37) : `transaction.montant` du JSON ne vaut pas, **au centime**, `montant_total_sans_frais` plus les frais de gestion et l'éco-participation, tous quatre **tels que HubSpot les porte** ; `details.valeurs` porte la somme (`etic_docs`), le montant (`hubspot`) et ses `composantes`. Vérifiée seulement quand les quatre montants sont renseignés. Elle refuse la génération, la rétribution et l'import, mais pas la fixation des frais, le phasage ni les fenêtres de la génération. La carte la répare en écrivant le montant recalculé dans HubSpot (`transaction.alignement_montants`, cahier §5.1.1).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `nature` | `text` | `NOT NULL`, `CHECK (nature IN ('identifiant_en_double','numero_divergent','type_contradictoire','transaction_introuvable','json_divergent','contenu_incoherent','livrables_a_rattacher','montant_incoherent'))` | Dans l'ordre : identifiant déjà pris par l'étude d'une autre transaction ; transaction renommée (MET-15) ; type de contrat contradictoire ; transaction supprimée ou fusionnée dans HubSpot ; JSON corrigé par un administrateur qui ne correspond plus à la transaction (MET-17) ; phases de l'étude en échec sur les contrôles de cohérence ; document de livrable orphelin (MET-20) ; montant différent du total signé plus les frais (cahier §15.37) |
| `hubspot_deal_id` | `text` | `NOT NULL` | Transaction dont le nom ou le type pose problème |
| `etude_id` | `bigint` | `NULL`, FK → `etudes(id)` `ON DELETE CASCADE` | Étude de la transaction, ou, pour un identifiant en double, étude qui détient déjà l'identifiant |
| `details` | `jsonb` | `NULL` | Ce qui a été constaté : identifiants, types, nom de transaction cité (borné à 120 caractères) |
| `detectee_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Ouverture de l'épisode |
| `verifiee_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Dernière vérification ayant confirmé l'écart |
| `levee_at` | `timestamptz` | `NULL` | Disparition de la cause ; nul tant que l'incohérence est ouverte |

Au plus **un épisode ouvert** par nature et par transaction : index unique **partiel** `uq_incoherences_ouverte (nature, hubspot_deal_id) WHERE levee_at IS NULL`. C'est la base qui tranche entre deux vérifications concurrentes.

### 4.10 `sessions_admin`

Session serveur de l'admin web ouverte par le SSO ETIC Members (AUTH-01, `ARCHITECTURE.md` §5.1). Le cookie de session (`__Host-etic_session`, `eticdocs_session` sans HTTPS) ne porte qu'une clé opaque ; les jetons vivent ici. La table est celle de la bibliothèque `etic_auth` (`ColonnesSession`, `StockageSQLAlchemy`), qui seule la lit et l'écrit, chaque écriture dans sa propre transaction.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `cle_hash` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) de la clé du cookie — jamais la clé elle-même |
| `membre_id` | `text` | `NOT NULL` | Membre ETIC Members authentifié |
| `jeton_acces_chiffre` | `text` | `NOT NULL` | Jeton d'accès, AES-256-GCM (clé dérivée de `ENCRYPTION_KEY` par HKDF, contexte `etic-auth/sessions/jetons/v1` ; `cle_hash` authentifié) |
| `jeton_rafraichissement_chiffre` | `text` | `NOT NULL` | Jeton de rafraîchissement, même chiffrement — toujours émis par ETIC Members |
| `acces_expire_at` | `timestamptz` | `NOT NULL` | Échéance du jeton d'accès — déclenche le rafraîchissement proactif |
| `expire_at` | `timestamptz` | `NOT NULL` | Fin absolue de la session (12 h au plus), jamais prolongée |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Dernier rafraîchissement |

Cycle de vie : ligne créée au callback SSO, jetons remplacés à chaque rafraîchissement, ligne supprimée à la déconnexion, à un rafraîchissement refusé, quand ses jetons ne se déchiffrent plus (`ENCRYPTION_KEY` changée), ou purgée à la connexion suivante d'un utilisateur une fois `expire_at` passé. **Minimisation (NFR-05)** : ni e-mail, ni nom, ni permission. Les jetons sont chiffrés parce que la base est sauvegardée par un service tiers (§1) et qu'un jeton de rafraîchissement vaut 30 jours côté ETIC Members.

### 4.11 `jetons_liage`

Liage de compte demandé depuis la carte HubSpot, de l'émission du lien à sa confirmation (AUTH-05, `ARCHITECTURE.md` §5.2). En base plutôt qu'en mémoire de processus, qui serait perdue à chaque redémarrage et propre à chaque worker.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Seule référence portée par le cookie de session pendant le liage |
| `nonce_hash` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) du jeton porté par le lien — un aléa de 256 bits (`auth/jeton_usage_unique.py`), jamais stocké lui-même |
| `hubspot_user_id` | `text` | `NOT NULL` | Identifiant utilisateur HubSpot issu de la requête **signée** de la carte refusée pour liaison manquante (`account_link_required`) |
| `email_hubspot` | `text` | `NULL` | E-mail HubSpot de la même requête (`userEmail`, couvert par la signature), affiché sur la page de confirmation ; `NULL` si HubSpot ne l'a pas transmis — la page affiche alors l'identifiant seul |
| `expire_at` | `timestamptz` | `NOT NULL` | Échéance de la ligne : celle du lien (5 min après l'émission) tant qu'il n'a pas été ouvert, puis celle du liage en attente (10 min après l'ouverture) |
| `consomme_at` | `timestamptz` | `NULL` | Ouverture du lien par `/auth/liage?jeton=…` ; `NULL` tant qu'il n'a pas servi |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Cycle de vie : ligne créée par la garde de la carte, avec le refus `account_link_required` qui porte le lien (`details.url_liage`) ; **réclamée** par `/auth/liage` au moyen d'un `UPDATE … WHERE consomme_at IS NULL AND expire_at > now()` conditionnel — la base n'accorde la réclamation qu'une fois, quel que soit le nombre de workers, et un redémarrage n'oublie rien ; **supprimée** à la confirmation (« Lier »), à l'annulation, à une confirmation refusée, quand la page de confirmation est ouverte sans session admise ou après échéance, ou à une nouvelle demande de liage dans le même navigateur. Un échec du SSO ou une déconnexion la laissent en place : elle part à son échéance. Les lignes échues sont purgées au début de chaque écriture sur la table — aucune tâche planifiée.

**Minimisation (NFR-05)** : l'e-mail HubSpot ne quitte pas cette table — ni dans le lien (qui ne porte que le jeton), ni dans le cookie (qui ne porte que `id`), ni dans un journal — et disparaît avec la ligne, au plus tard à son échéance suivie d'une écriture.

### 4.12 `empreintes_requetes_carte`

Anti-rejeu des actions de la carte HubSpot (NFR-09, `ARCHITECTURE.md` §5.2). Une requête signée reste valable cinq minutes (fenêtre de la signature v3), et une action comme une génération ou l'application d'un phasage ne converge pas si on la rejoue : cette table rend **toute route d'écriture** de la carte consommable **une fois**.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `empreinte` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) de la signature v3 de la requête — jamais la signature. Celle-ci étant déjà le HMAC de la méthode, de l'URI, du corps et de l'horodatage, son empreinte désigne une requête signée et une seule, sans rien en restituer |
| `expire_at` | `timestamptz` | `NOT NULL` | Horodatage **signé** de la requête + 10 min, deux fois la tolérance de la signature : au-delà de 5 min, la vérification de signature rejette déjà la requête d'elle-même ; les 5 min de plus couvrent la garde, qui s'exécute entre la vérification de signature et la consignation de l'empreinte |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Cycle de vie : ligne insérée — **dans sa propre transaction** — par la garde d'action de la carte (`get_principal_carte_action`), après vérification de la signature et avant tout traitement métier ; une seconde présentation de la même requête bute sur `uq_empreintes_requetes_carte_empreinte` et reçoit `401` sans avoir rien déclenché. **C'est l'`INSERT` qui tranche**, jamais une lecture suivie d'une écriture : deux requêtes identiques sur deux workers se départagent dessus, et un redémarrage n'oublie rien. Les lignes échues sont purgées au début de chaque écriture sur la table — aucune tâche planifiée, quelques minutes d'actions au plus. Les **lectures** de la carte n'écrivent rien ici : rejouer une lecture ne produit rien de plus qu'elle-même.

**Minimisation (NFR-05)** : aucune donnée personnelle, aucune identité HubSpot, ni chemin ni corps de requête — une empreinte et une échéance. Rien dans cette table ne désigne un utilisateur ni ne se rejoue.

### 4.13 *(numéro non attribué)*

Aucune table : numéro laissé libre pour que les renvois à §4.14 et suivants restent stables.

### 4.14 `analyses_phasage`

Analyse du phasage technique d'une étude, du dépôt du PDF à son application (cahier §5.6). État **persisté** : la carte et l'admin suivent l'analyse en relisant cette ligne, jamais en attendant le fournisseur d'IA (PHA-03, NFR-10).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Repris dans le bloc `phasage` du JSON d'étude à l'application (§5.4.1) |
| `etude_id` | `bigint` | `NOT NULL`, `UNIQUE`, FK → `etudes(id)` `ON DELETE CASCADE` | Une seule analyse par étude (voir sous le tableau) |
| `drive_file_id` | `text` | `NOT NULL` | Fichier analysé : le PDF déposé dans le dossier Drive de l'étude (PHA-01, PHA-08), qui n'est **pas un document d'étude** (cahier §15.11) et n'a aucune ligne `documents` ; ou le document de l'étude choisi comme source (Google Docs, Google Slides ou PDF importé), que l'analyse ne modifie, ne déplace ni ne met jamais à la corbeille |
| `source` | `text` | `NOT NULL`, `CHECK` | `phasage`, `PC`, `CE`, `CC` ou `BC` (PHA-08) : nature choisie au dépôt d'un fichier, ou celle du document choisi. `CC` : l'analyse d'une convention cadre, seule source d'une étude CC (cahier §5.6), dont le `resultat` suit son propre schéma (`schemas/extraction_convention_cadre.py`) et qui n'a ni `complement` ni `repartition` |
| `document_id` | `bigint` | `NULL`, FK → `documents(id)` `ON DELETE SET NULL` | Document de l'étude analysé, quand la source en est un ; `NULL` pour un fichier déposé. Le document supprimé, l'analyse reste et ne le désigne plus |
| `fichier_depose` | `boolean` | `NOT NULL` | Vrai si le fichier a été déposé pour l'analyse (PHA-01) : son PDF part à la corbeille quand elle est remplacée (cahier §15.40). Faux pour un document de l'étude (PHA-08), même supprimé depuis — `document_id` nul ne le distingue plus d'un dépôt |
| `etat` | `text` | `NOT NULL`, `CHECK` | `en_cours`, `incomplete`, `en_attente`, `prete`, `appliquee`, `abandonnee`, `echouee` (PHA-03) |
| `resultat` | `jsonb` | `NULL` | Résultat d'extraction conservé (`schemas/extraction_phasage.py`, PHA-02), que « revérifier » recontrôle sans nouvel appel et que « compléter » renvoie au fournisseur (PHA-05). Une correction de l'aperçu (PHA-06, GEN-17) le **remplace** : le résultat brut du fournisseur n'est alors plus conservé |
| `complement` | `jsonb` | `NULL` | Complément du dernier contrôle (PHA-04) : `{"prix_jeh": <prix du JEH par défaut lu au contrôle>, "intervenants": [<identifiants « Intervenant.e »>], "repartition": [[{"hubspot_contact_id", "nb_jeh"}], …] \| null}`, gardé pour construire l'aperçu et la saisie de la répartition sans rappeler HubSpot. `NULL` avant tout contrôle |
| `repartition` | `jsonb` | `NULL` | Répartition des JEH saisie quand la transaction a plusieurs intervenants (PHA-05) : une liste par phase de `{"hubspot_contact_id", "nb_jeh"}`. Saisie humaine, elle survit aux contrôles qui la jugent |
| `ecarts` | `jsonb` | `NOT NULL` | Écarts avec la transaction au dernier contrôle (PHA-04) : `[{"ecart": …, "valeurs": {"etic_docs": …, "hubspot": …}}]`, vide quand le résultat concorde. Un code que l'API ne connaît plus (`prix_jeh_indetermine`, d'avant le prix du JEH par défaut) n'est pas servi : l'analyse se lit en attente sans écart, et « revérifier » le recalcule |
| `contexte` | `text` | `NULL` | Contexte complémentaire **de l'étude** (PHA-01, PHA-05) : un seul texte, commun à tous, que le dépôt et « compléter » réécrivent. Il survit au remplacement de l'analyse parce que les écrans pré-remplissent le dépôt suivant avec lui ; un dépôt au champ vide l'efface. `NULL` : aucun contexte |
| `erreur` | `jsonb` | `NULL` | Ce qui bloque, quand quelque chose bloque : `{"code": …, "message": …}`, message déjà rédigé pour l'utilisateur (NFR-06) |
| `nom_fichier` | `text` | `NOT NULL` | Nom du fichier analysé : standardisé au dépôt (`<identifiant> - Phasage - <titre>.pdf`, `<identifiant> - <PC\|CE\|BC\|CC> (source) - <titre>.pdf`, cahier §15.40, PHA-08), ou celui du document de l'étude choisi. Texte du lien affiché, recopié dans le bloc `phasage` du JSON à l'application |
| `membre_id` | `text` | `NOT NULL` | Membre à l'origine du dépôt (`membre_id` d'ETIC Members, jamais un nom — NFR-05) |
| `modele` | `text` | `NULL` | Modèle réellement servi au dernier appel au fournisseur (PHA-07) |
| `nb_appels_ia` | `integer` | `NOT NULL` | Nombre d'appels au fournisseur pour cette analyse |
| `consommation_entree` | `integer` | `NOT NULL` | Cumul, tous appels confondus (PHA-07) |
| `consommation_sortie` | `integer` | `NOT NULL` | Idem |
| `analyse_lancee_le` | `timestamptz` | `NULL` | Début de la dernière analyse : entrée dans le dépôt ou dans « compléter » (NFR-10) |
| `analyse_terminee_le` | `timestamptz` | `NULL` | Instant où la dernière analyse a rendu son résultat (passage de `en_cours` à `incomplete`, `en_attente` ou `prete`) ; `NULL` pendant l'analyse, et si elle a échoué ou été abandonnée avant. L'écart avec `analyse_lancee_le` est la durée affichée (`duree_analyse_s`) |
| `applique_le` | `timestamptz` | `NULL` | Instant de l'application confirmée (PHA-06) |
| `created_at` / `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Une seule analyse par étude, quel que soit son état** (cahier §15.40), et c'est la base qui le tient : la contrainte `uq_analyses_phasage_etude_id`. Un dépôt supprime l'analyse précédente dans la transaction qui crée la nouvelle ; aucun historique n'est conservé, seul le journal d'audit garde la trace du dépôt remplacé (`phasage.depot`, `details.remplace`). Deux dépôts simultanés se départagent sur la contrainte, quel que soit le nombre de workers.

**Redémarrage** : au `lifespan`, toute analyse restée `en_cours` passe à `echouee` — sa tâche de fond vivait dans un processus qui n'existe plus (PHA-03, NFR-06). C'est le seul état qui ne survit pas à un redémarrage, et l'étude n'en reste pas bloquée.

Les listes et les compteurs sont `NOT NULL` **sans valeur par défaut côté base** : c'est le modèle qui les pose (`default=list`, `default=0`). Un défaut serveur que le modèle ne déclarerait pas ferait dériver `alembic check` sans rien apporter — rien n'insère dans cette table hors de l'ORM.

**Le PDF n'est pas ici** : il vit sur le Drive (INT-04), désigné par `drive_file_id`. « Compléter » le relit à ce moment-là plutôt que de garder plusieurs mégaoctets en base pour un usage qui n'aura peut-être jamais lieu.

**Minimisation (NFR-05)** : aucun nom de personne hors du contexte rédigé (§10). Le résultat d'extraction ne nomme personne — les intervenants ne sont pas lus dans le PDF —, et le complément comme la répartition ne portent que des identifiants de contact.

### 4.15 `jetons_depot`

Lien de dépôt du phasage demandé depuis la carte HubSpot (AUTH-09, cahier §4.5). Calque de `jetons_liage` (§4.11), pour le même genre de problème : la page de dépôt vit sur `docs.etic-insa.com` et n'a ni session admin, ni signature HubSpot — le lien est sa seule preuve.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `nonce_hash` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) du jeton porté par le lien — un aléa de 256 bits (`auth/jeton_usage_unique.py`), jamais stocké lui-même |
| `etude_id` | `bigint` | `NOT NULL`, FK → `etudes(id)` `ON DELETE CASCADE` | L'étude, et **elle seule**, que ce lien autorise à recevoir un phasage |
| `membre_id` | `text` | `NOT NULL` | Membre qui a demandé le lien, établi par la signature v3 puis la liaison de compte ; le dépôt est journalisé en son nom |
| `expire_at` | `timestamptz` | `NOT NULL` | Échéance courte (15 min) : le temps d'ouvrir l'onglet et de choisir un fichier |
| `consomme_at` | `timestamptz` | `NULL` | Instant où le lien a servi ; `NULL` tant qu'il n'a pas été présenté |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Cycle de vie : ligne créée — **dans sa propre transaction** — par `POST /carte/phasage/lien-depot`, sur requête signée d'un `eticdocs.write` ; **réclamée** par `POST /phasage/depot` au moyen d'un `UPDATE … WHERE consomme_at IS NULL AND expire_at > now()` conditionnel. C'est la ligne qui fixe l'étude : la page de dépôt n'en désigne aucune. Avant le dépôt, `POST /phasage/depot/contexte` **lit** la ligne sans la réclamer (`SELECT` aux mêmes conditions), pour servir à la page le contexte de l'étude. Le lien voyage dans le **fragment** de l'URL (`/phasage/depot#jeton=…`), jamais envoyé au serveur ni journalisé. Le lien est **brûlé dès qu'il est présenté**, avant que le dépôt ne commence : un dépôt ensuite refusé ne le rend pas, et l'utilisateur en redemande un depuis la carte. Les lignes échues sont purgées au début de chaque écriture sur la table — aucune tâche planifiée.

**Minimisation (NFR-05)** : ni e-mail, ni nom. La page de dépôt n'affiche aucune identité et ne sert qu'à recevoir un fichier.

### 4.16 `alembic_version`

Table technique gérée par Alembic (révision courante). Jamais modifiée manuellement.

### 4.17 `types_document_avenants`

Quel type d'avenant complète quel type (cahier §5.3, §15.14). C'est le **lien**, et non la famille, qui fait d'un type un type d'avenant : CEAV, CCAV et BCAV restent `contractuel`, RMAV `intervenant`. Réglé avec `types_document.accepte_avenants` (§4.3) par `PUT /api/v1/types-document/{id}/avenants`, depuis l'un ou l'autre type du lien.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `type_avenant_id` | `bigint` | PK, FK → `types_document(id)` `ON DELETE CASCADE` | Le type d'avenant (CEAV, RMAV…) |
| `type_parent_id` | `bigint` | PK, FK → `types_document(id)` `ON DELETE CASCADE`, indexé ; `CHECK (type_avenant_id <> type_parent_id)` | Le type qu'il complète (CE, CC, BC ; RM) |

Clé primaire composite `(type_avenant_id, type_parent_id)`. `CASCADE` des deux côtés : un type supprimé emporte ses liens. Règles applicatives (`services/avenants.py`), qui portent sur plusieurs lignes : un type n'est pas à la fois avenant et parent (un avenant complète le document d'origine) ; un parent **reçoit des avenants** (`accepte_avenants`), un type d'avenant n'en reçoit pas ; un avenant qui a l'intervenant pour cible ne complète qu'un type de même cible, dont il reprend l'intervenant, et inversement ; un lien employé par un document rattaché ne se retire pas.

**Liens de départ** des types de référence (cahier MET-04 amendée) — CEAV et CERU → CE, CCAV → CC, BCAV, BCRE et BCRU → BC, RMAV et RMRU → RM — posés par le seed (§7) quand l'un des deux types vient d'être créé : un lien que l'admin a retiré n'est pas recréé. Un lien désigne les types par leur identifiant : il suit un type renommé.

### 4.18 `types_document_balises`

Balises qu'un type de document emploie, choisies dans le référentiel (§4.4 ; cahier §8.3, §15.15). Réglé par `PUT /api/v1/types-document/{id}/balises`, qui remplace toute la sélection.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `type_document_id` | `bigint` | PK, FK → `types_document(id)` `ON DELETE CASCADE` | Le type qui emploie la balise |
| `balise_id` | `bigint` | PK, FK → `balises(id)` `ON DELETE CASCADE`, indexé | La balise employée |

Clé primaire composite `(type_document_id, balise_id)`. `CASCADE` des deux côtés : un type supprimé emporte ses rattachements, et une balise supprimée est retirée des types qui l'employaient — l'admin les nomme avant de confirmer, et l'entrée `balise.suppression` les garde (§4.7). Une règle applicative franchit la table : une balise encore écrite dans un template d'un type (le sien ou celui d'un contrat, §4.19) ne se retire pas de ce type, ni ne se supprime du référentiel (`ARCHITECTURE.md` §7) — la génération de ce template serait refusée. L'index sur `balise_id` sert « quels types emploient cette balise ? », lu à chaque liste du référentiel ; la clé primaire, qui commence par le type, ne le couvre pas. Règles de rattachement : §4.4. Les balises d'un type valent pour tous ses templates, le sien comme ceux de ses types de contrat (§4.19).

### 4.19 `types_document_templates`

Template **propre à un type de contrat d'étude** (CE, CC ou BC) qu'un type, de référence ou libre, porte en plus du sien (cahier MET-04 amendée, ADM-03). À la génération, celui du type de contrat de l'étude (`etudes.type_contrat`) est retenu s'il existe, sinon celui du type (`types_document.template_drive_file_id`) ; le commercial n'a rien à choisir. Un type est proposé à la génération d'une étude si l'un ou l'autre s'applique, et si sa nature admet le type de contrat de l'étude : une CE, une CC, un BC et leurs avenants ne se génèrent que sous leur propre contrat (cahier §15.36, `core/natures.py::contrats_admis`).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `type_document_id` | `bigint` | PK, FK → `types_document(id)` `ON DELETE CASCADE` | Le type |
| `type_contrat` | `text` | PK, `CHECK (type_contrat IN ('CE','CC','BC'))` (`ck_types_document_templates_type_contrat`) | Le type de contrat d'étude pour lequel ce template est retenu |
| `template_drive_file_id` | `text` | `NOT NULL`, `CHECK (template_drive_file_id <> '')` | Fichier template dans `ETIC Docs/Templates`, vérifié dans Drive comme celui du type (ADM-03) ; refusé pour un type non générable |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Clé primaire composite `(type_document_id, type_contrat)` : un template par type et par contrat ; pas de ligne, pas de template propre. `CASCADE` : un type supprimé emporte ses lignes, les fichiers restent sur le Drive. Écrit par `PATCH /api/v1/types-document/{id}` (`templates_contrat`, `null` retire).

### 4.20 `dossiers_signature`

Envoi d'un document en **signature électronique** (cahier §3.4, §6.4), du dépôt de la demande chez le fournisseur à sa fin ; contrat du fournisseur : `INTEGRATIONS.md` §4. Une ligne par demande : un document refusé, revenu en brouillon puis renvoyé, en compte plusieurs.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Identifiant transmis au fournisseur pour rendre la création idempotente |
| `document_id` | `bigint` | `NOT NULL`, FK → `documents(id)` `ON DELETE CASCADE`, indexé | Le document envoyé. Un dossier clos part avec lui, y compris à la suppression d'une étude ; une étude dont un document a un dossier **ouvert** ne se supprime pas (`409 signature_en_cours`) |
| `fournisseur` | `text` | `NOT NULL` | Fournisseur qui porte la demande (`liveconsent`, `factice` en développement) |
| `dossier_externe_id` | `text` | `NULL`, `CHECK (dossier_externe_id IS NULL OR dossier_externe_id <> '')`, `UNIQUE (fournisseur, dossier_externe_id)` | Identifiant de la demande chez le fournisseur ; `NULL` tant qu'il n'a pas répondu. Le rappel et le balayage retrouvent le dossier par lui. Un dossier ouvert encore `NULL` au-delà de `DELAI_REPRISE_ENVOI` (10 min après `envoye_le`) est un **envoi interrompu** : le balayage ou l'annulation le cherchent chez le fournisseur par leur référence (`id` du dossier) — trouvé, l'identifiant est posé ; absent, le dossier est clos `annule` |
| `statut` | `text` | `NOT NULL`, `CHECK (statut IN ('brouillon','envoye','signe','refuse','expire','annule'))` | Statut chez le fournisseur — valeurs de `integrations/signature/base.py::StatutSignature`, recopiées par la migration. `envoye` : dossier **ouvert** ; `signe`, `refuse`, `expire`, `annule` : clos |
| `suivi` | `jsonb` | `NOT NULL` | Suivi par signataire, dans l'ordre d'envoi (le président d'ETIC, puis la contrepartie) : `[{"ordre", "role", "statut", "horodatage"}]`, `role` parmi `president`, `signataire`, `intervenant` (un signataire que le fournisseur rend sans rôle connu prend celui de son ordre, ou n'est pas enregistré). **Aucune donnée de contact** (MET-18) |
| `jeton_retour_empreinte` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) du jeton porté par l'adresse de rappel donnée au fournisseur — jamais le jeton lui-même, comme `jetons_depot.nonce_hash` |
| `envoye_par` | `text` | `NOT NULL` | Membre qui a envoyé le document (`membre_id` d'ETIC Members, jamais un nom — NFR-05) |
| `envoye_le` | `timestamptz` | `NOT NULL` | Instant de l'envoi au fournisseur |
| `termine_le` | `timestamptz` | `NULL`, `CHECK ((statut IN ('signe','refuse','expire','annule')) = (termine_le IS NOT NULL))` (`ck_dossiers_signature_termine_le`) | Instant où ETIC Docs a constaté la fin du dossier ; renseigné exactement pour un dossier clos |
| `motif_fin` | `text` | `NULL` | Motif d'un refus, d'une expiration ou d'une annulation, rédigé pour l'utilisateur, affiché et journalisé |
| `pdf_signe_drive_file_id` | `text` | `NULL` | PDF signé, déposé sur le Drive à côté du document (INT-04) |
| `certificat_drive_file_id` | `text` | `NULL` | Certificat de preuve du fournisseur, déposé à côté |
| `expire_le` | `timestamptz` | `NULL` | Échéance de la demande (cahier INT-12) : celle que donne le fournisseur, sinon l'envoi — ou la dernière relance — plus `signature.validite_jours`. Posée à l'envoi, au rattachement d'un envoi interrompu et à chaque relance ; `NULL` pour un dossier ouvert avant la migration 0045, qui n'a pas de rappel jusqu'à sa prochaine relance |
| `rappel_expiration_le` | `timestamptz` | `NULL` | Instant où le balayage a marqué le rappel d'expiration, posté dans le canal d'étude ; remis à `NULL` par une relance — un rappel par échéance |
| `created_at` / `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Un dossier ouvert par document**, tenu par la base : l'index unique **partiel** `uq_dossiers_signature_ouvert` sur `document_id`, restreint à `statut = 'envoye'`. Deux envois simultanés du même document se départagent dessus ; les dossiers clos s'accumulent, pour l'historique des envois. Le dossier est créé directement `envoye`, avant l'appel au fournisseur : c'est ce qui lui fait jouer ce rôle.

**Garde-fous applicatifs** : tant qu'un dossier est ouvert, le statut du document ne change pas à la main (`PATCH /documents/{id}/statut`, `409 signature_en_cours`) — il suit la machine à états de la signature (§6) —, et aucun document de **la même cible** (mêmes étude, type, intervenant, livrable et document d'origine, GEN-06) ne se génère (`409 signature_en_cours`, avant la copie) : un dossier refusé ramène son document en brouillon, qui heurterait sinon `uq_documents_brouillon_genere` (§4.5).

**Minimisation (NFR-05, MET-18)** : ni nom, ni e-mail, ni téléphone de signataire. Les coordonnées du président et de la contrepartie sont lues au moment de l'envoi (annuaire ETIC Members, HubSpot) et transmises au fournisseur seulement ; le suivi ne garde que l'ordre et le rôle métier de chacun.

### 4.21 `erreurs`

Journal des erreurs (cahier ADM-07, §15.53) : tout log du backend de niveau `WARNING` ou plus (exclusions : `ARCHITECTURE.md` §3.4), et un log `INFO` marqué pour y entrer en gravité `info`, recopié par un handler de `logging` et un fil d'écriture dédié (`services/journal_erreurs.py`, `ARCHITECTURE.md` §3.4). Distinct de `evenements_audit` (§4.7), réservé aux actions qui ont eu lieu. Une ligne par **épisode** : ouverte à la première occurrence, les suivantes de même `empreinte` l'incrémentent tant que `traitee_le` est nul ; une ligne traitée n'est jamais rouverte, une récidive ouvre un nouvel épisode.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `empreinte` | `text` | `NOT NULL` | SHA-256 (hex) de ce qui fait « la même erreur » : logger, gabarit du message (avant arguments), niveau, service, code, type de l'exception et `fichier:ligne` où elle a été levée — jamais les valeurs d'une occurrence |
| `niveau` | `text` | `NOT NULL`, `CHECK (niveau IN ('info','warning','error','critical'))` | Niveau du log ; `info` : une ligne `INFO` marquée `AU_JOURNAL_ERREURS` (`ARCHITECTURE.md` §3.4) |
| `domaine` | `text` | `NOT NULL`, `CHECK (domaine IN ('signature','slack','phasage','generation','synchronisation','authentification','api','systeme'))` | Étiquette du domaine émetteur, déduite du nom du logger (`DOMAINES_PAR_LOGGER`) ; `systeme` à défaut, et pour les bibliothèques |
| `service` | `text` | `NULL`, `CHECK (service IS NULL OR service IN ('hubspot','google','slack','signature','ia','etic_members'))` | Étiquette du service externe en cause : le `service` du log ou de l'exception, à défaut déduit du logger ; `NULL` si aucun |
| `code` | `text` | `NULL` | `code` du log ou de l'exception (`IntegrationError`, `AppError`) |
| `logger` | `text` | `NOT NULL` | Nom du logger émetteur |
| `source` | `text` | `NULL` | `module:ligne` de l'appel de log, dernière occurrence |
| `message` | `text` | `NOT NULL` | Message rendu de la dernière occurrence, query strings masquées, borné à 1 000 caractères |
| `details` | `jsonb` | `NULL` | `extra` de la dernière occurrence, clés sensibles masquées comme dans les logs (`core/logging.py::contexte_masque`), borné à 8 000 caractères |
| `trace` | `text` | `NULL` | Trace de l'exception de la dernière occurrence, masquée, ses 20 000 derniers caractères |
| `correlation_id` | `text` | `NULL` | Identifiant de corrélation de la requête de la dernière occurrence (NFR-08) |
| `occurrences` | `integer` | `NOT NULL DEFAULT 1` | Nombre d'occurrences de l'épisode |
| `premiere_occurrence` / `derniere_occurrence` | `timestamptz` | `NOT NULL` | Instants de la première et de la dernière occurrence |
| `traitee_le` | `timestamptz` | `NULL` | Marquage « traitée » ; nul tant que l'erreur est ouverte |
| `traitee_par` | `text` | `NULL` | `membre_id` de qui l'a marquée traitée |

Au plus **une erreur ouverte** par empreinte : index unique **partiel** `uq_erreurs_ouverte (empreinte) WHERE traitee_le IS NULL`, cible de l'`INSERT … ON CONFLICT DO UPDATE` qui regroupe les occurrences — deux occurrences simultanées ne peuvent pas ouvrir deux lignes.

**Purge** : une ligne dont `derniere_occurrence` a plus de 90 jours est supprimée, traitée ou non, par le fil d'écriture au démarrage puis toutes les 24 heures. Pas de restriction de droits comme au §9 : le rôle applicatif marque (`UPDATE`) et purge (`DELETE`). Le journal n'est alimenté que sur PostgreSQL : sur SQLite (tests, démo locale), toutes les sessions partagent une connexion, qu'un second fil ne doit pas valider.

---

## 5. Index

Les index couvrent les champs de recherche exigés par DATA-02 (numéro d'étude, dates, intervenants) et les filtres de l'explorateur de documents (ADM-01 : étude, type, statut). Les trois index sur le JSON d'étude servent les filtres de la **liste des études** (`GET /api/v1/etudes` : période de signature, période de fin, intervenant) — l'explorateur de documents n'en utilise aucun. Tous figurent dans les migrations Alembic.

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
| `etudes_json` | `ix_etudes_json_payload` | **GIN** (`jsonb_path_ops`) sur `payload` | Filtre **intervenant** de la liste des études : containment `@>` sur un identifiant de contact exact (`personnes.intervenants[*].hubspot_contact_id`) ; sert aussi la vérification de la procédure d'effacement (§10) |
| `etudes_json` | `ix_etudes_json_date_signature` | B-tree sur expression `(payload->'dates'->>'signature')` | Filtre **période de signature** de la liste des études |
| `etudes_json` | `ix_etudes_json_date_fin` | B-tree sur expression `(payload->'dates'->>'fin_etude')` | Filtre **période de fin** de la liste des études |
| `documents` | `ix_documents_etude_id` | B-tree | Documents d'une étude (carte, explorateur) |
| `documents` | `ix_documents_type_document_id` | B-tree | Filtre par type |
| `documents` | `ix_documents_statut` | B-tree | Filtre par statut |
| `documents` | `ix_documents_hubspot_contact_id` | B-tree | Filtre **intervenant** de l'explorateur (ADM-01, MET-16) : égalité sur l'identifiant de contact |
| `documents` | `ix_documents_livrable_id` | B-tree | Documents de livrable d'une étude (MET-20) : contrôle de l'orphelin, identifiants cités repris à l'écriture du JSON, régénération d'un PVFR |
| `documents` | `uq_documents_drive_file_id` | unique B-tree | Unicité de la référence Drive |
| `documents` | `uq_documents_pdf_drive_file_id` | unique B-tree | Unicité du PDF exporté (GEN-05) : un fichier n'est le PDF que d'un seul document. `NULL` n'est pas contraint — autant de documents sans PDF que nécessaire |
| `documents` | `ix_documents_document_parent_id` | B-tree | Avenants d'un document (rang, liste servie avec chaque document — §15.14) |
| `balises` | `uq_balises_cle` | unique B-tree | Unicité de la clé dans tout le référentiel (§15.15) — c'est cette contrainte qui tranche entre deux créations simultanées de la même clé |
| `types_document_balises` | `pk_types_document_balises` | unique B-tree composite (`type_document_id`, `balise_id`) | Balises qu'un type emploie (génération, onglet Balises du type) |
| `types_document_balises` | `ix_types_document_balises_balise_id` | B-tree | Types qui emploient une balise (liste du référentiel, suppression) |
| `types_document_avenants` | `pk_types_document_avenants` | unique B-tree composite (`type_avenant_id`, `type_parent_id`) | Types qu'un type d'avenant complète |
| `types_document_avenants` | `ix_types_document_avenants_type_parent_id` | B-tree | Types d'avenant qu'un document peut recevoir, lus par son type |
| `types_document` | `uq_types_document_nature` | unique B-tree | Un type de référence par nature (`NULL` non contraint : autant de types libres que nécessaire) |
| `types_document_templates` | `pk_types_document_templates` | unique B-tree composite (`type_document_id`, `type_contrat`) | Templates par contrat d'un type, lus avec lui |
| `liaisons_compte` | `uq_liaisons_compte_hubspot_user_id` | unique B-tree | Résolution de l'identité de la carte à chaque requête |
| `liaisons_compte` | `uq_liaisons_compte_membre_id` | unique B-tree | Unicité côté membre |
| `evenements_audit` | `ix_evenements_audit_cible` | B-tree composite (`cible_type`, `cible_id`) | Historique d'une entité |
| `evenements_audit` | `ix_evenements_audit_horodatage` | B-tree | Consultation chronologique |
| `evenements_audit` | `ix_evenements_audit_correlation_id` | B-tree | Suivi de bout en bout d'une requête (NFR-08) |
| `sessions_admin` | `uq_sessions_admin_cle_hash` | unique B-tree | Résolution de la session à chaque requête de l'admin |
| `sessions_admin` | `ix_sessions_admin_expire_at` | B-tree | Purge des sessions échues |
| `jetons_liage` | `uq_jetons_liage_nonce_hash` | unique B-tree | Réclamation du lien de liage à `/auth/liage` — usage unique |
| `jetons_liage` | `ix_jetons_liage_expire_at` | B-tree | Purge des liages échus |
| `empreintes_requetes_carte` | `uq_empreintes_requetes_carte_empreinte` | unique B-tree | Anti-rejeu des actions de la carte — c'est cette contrainte qui tranche entre deux requêtes identiques (NFR-09) |
| `empreintes_requetes_carte` | `ix_empreintes_requetes_carte_expire_at` | B-tree | Purge des empreintes périmées |
| `analyses_phasage` | `uq_analyses_phasage_ouverte` | unique B-tree **partiel** (`WHERE etat IN ('en_cours','incomplete','en_attente','prete')`) | Une seule analyse **ouverte** par étude (PHA-03) — c'est cette contrainte qui tranche entre deux dépôts simultanés |
| `analyses_phasage` | `ix_analyses_phasage_etude_id` | B-tree | Analyses d'une étude, ouvertes comme closes (suivi, traçabilité) |
| `documents` | `uq_documents_brouillon_genere` | unique B-tree **partiel** sur expressions (`etude_id`, `type_document_id`, `coalesce` de la cible ; `WHERE statut = 'brouillon' AND origine = 'genere'`) | Un brouillon généré par cible (GEN-06) — c'est cette contrainte qui tranche entre deux premières générations simultanées (§4.5) |
| `jetons_depot` | `uq_jetons_depot_nonce_hash` | unique B-tree | Réclamation du lien de dépôt — usage unique (AUTH-09) |
| `jetons_depot` | `ix_jetons_depot_etude_id` | B-tree | Liens d'une étude ; purge à la suppression d'une étude |
| `jetons_depot` | `ix_jetons_depot_expire_at` | B-tree | Purge des liens échus |
| `dossiers_signature` | `uq_dossiers_signature_ouvert` | unique B-tree **partiel** (`WHERE statut = 'envoye'`) | Un seul dossier de signature **ouvert** par document — c'est cette contrainte qui tranche entre deux envois simultanés (§4.20) |
| `dossiers_signature` | `ix_dossiers_signature_document_id` | B-tree | Dossiers d'un document, ouverts comme clos ; garde-fous du statut et de la génération |
| `dossiers_signature` | `uq_dossiers_signature_jeton_retour_empreinte` | unique B-tree | Rappel du fournisseur : le dossier retrouvé par l'empreinte de son jeton |
| `dossiers_signature` | `uq_dossiers_signature_fournisseur_dossier_externe_id` | unique B-tree composite | Un identifiant du fournisseur ne désigne qu'un dossier |
| `erreurs` | `uq_erreurs_ouverte` | unique B-tree **partiel** (`WHERE traitee_le IS NULL`) | Une erreur ouverte par empreinte — regroupement des occurrences (§4.21) |
| `erreurs` | `ix_erreurs_derniere_occurrence` | B-tree | Purge à 90 jours et tri par défaut du journal des erreurs |

Les dates du JSON d'étude sont stockées au format ISO 8601 (`AAAA-MM-JJ`) : l'ordre lexicographique des expressions indexées coïncide avec l'ordre chronologique, ce qui rend les filtres par plage efficaces sans colonne dédiée.

**Expression indexée, requête identique.** PostgreSQL n'utilise un index d'expression que si la requête porte exactement la même expression : `services/etudes.py` écrit `payload -> 'dates' ->> 'signature'` en littéraux SQL, pas en paramètres liés. La suite de tests exécute cette expression telle quelle sur SQLite, qui ne connaît les opérateurs `->` / `->>` qu'à partir de la **version 3.38** : les tests exigent donc SQLite ≥ 3.38. Seul le filtre intervenant a un équivalent propre à SQLite (`json_each`), `@>` n'y existant pas.

**Noms des intervenants.** Le filtre intervenant porte sur un identifiant de contact ; pour qu'un membre choisisse un nom, `GET /api/v1/etudes/intervenants` liste les identifiants cités par les JSON d'étude et lit leurs `firstname` / `lastname` **en direct dans HubSpot**, à chaque appel. Ces noms ne sont **jamais stockés** (§10) ; HubSpot indisponible, la liste est servie sans eux.

## 6. Machine à états des statuts de document

Valeurs autorisées par le `CHECK` de `documents.statut` : `brouillon`, `envoye`, `signe` (DATA-03, INT-06).

```
brouillon ──► envoye ──► signe              voie manuelle (TRANSITIONS)
brouillon ──► envoye ──► signe | brouillon  voie de la signature électronique (TRANSITIONS_SIGNATURE)
```

- La base garantit le domaine de valeurs ; la machine à états **applicative** (`services/statuts_document.py`) garantit les transitions et rejette toute transition non listée (DATA-03).
- **Deux voies, deux tables.** À la main (`PATCH /documents/{id}/statut`) : `brouillon → envoye → signe`, sans retour arrière. Par la signature électronique : l'envoi fait passer le brouillon à `envoye` ; le document passe à `signe` quand le fournisseur le dit, ou revient en `brouillon` sur un refus, une expiration ou une annulation (§4.20) — retour réservé à cette voie. Les deux voies écrivent par la même fonction, en mise à jour conditionnelle sur le statut lu. Tant qu'un dossier de signature est ouvert, la voie manuelle est fermée (`409 signature_en_cours`).
- Tout changement de statut est journalisé (`document.statut`, NFR-04).
- Le passage à `signe` pose `documents.signe_le` (§4.5), lié au statut par `ck_documents_signe_le` : date réelle par la signature électronique, saisie à l'import, présumée par la voie manuelle.
- **Extension** (DATA-03) : une valeur s'ajoute par migration du `CHECK` et mise à jour de la machine à états. Le statut d'un document importé est choisi parmi les valeurs existantes (cahier §15.3).

## 7. Données d'initialisation (seed)

Le seed (`seeds/seed.py`, joué au démarrage du conteneur après `alembic upgrade head`, sous le verrou de `docker-entrypoint.py`, *create-only*) pose une chose, et rien d'autre :

- les dix-sept **types de référence** (cahier MET-04 amendée), un par nature de `core/natures.py` : PC, NDA, CE, CC, BC, CEAV, CCAV, BCAV, CERU, BCRE, BCRU, PVFR, PVF, RM, RMAV, RMRU et AUTRE — code, libellé par défaut, famille, rôle destinataire, `accepte_avenants` (CE, CC, BC, RM) et `nature`, **sans template ni balise** ; avec eux, les **liens d'avenant de départ** (§4.17), posés seulement pour un lien dont l'un des deux types vient d'être créé.

*Create-only* : un type de référence existant n'est jamais réécrit — ce que l'admin a réglé survit aux redéploiements, et un lien de départ retiré n'est pas recréé. Un type de référence effacé hors de l'application est recréé au démarrage suivant, avec ses liens. Un **type libre qui porte déjà le code d'une nature** est **adopté** : il prend la nature et la famille de sa nature et garde le reste, liens et `accepte_avenants` compris — sauf le type adopté par l'autre document (`AUTRE`, cahier §15.59), qui perd template, templates par contrat, `accepte_avenants` et liens d'avenant ; un lien de départ vers lui n'est posé que si les règles de §4.17 l'admettent. La sortie du seed nomme ce qu'il a créé ou adopté ; il n'écrit rien au journal d'audit.

Ne sont pas semés les **paramètres** : un réglage vaut son défaut tant qu'il n'est pas enregistré, et le poser au défaut le figerait (§4.8). Ni les **types libres** — factures (FA, FI, FS, produites par Pennylane, cahier §3.3) ou autres : l'admin les crée — ni **aucune balise** (cahier §15.15) : chaque Junior-Entreprise paramètre les siennes, contre son propre portail HubSpot. Celles des templates d'ETIC (`seeds/balises_reference.json`) s'importent **à la demande**, jamais au démarrage (`scripts/importer_balises.py`, `EXPLOITATION.md` § « Importer les balises de référence ») : balises absentes créées, rattachements manquants ajoutés, rien de modifié ni de détaché.

## 8. Migrations Alembic

- **Une seule tête** de révision ; toute divergence est fusionnée avant merge.
- **Schéma de départ** : `0026_schema_de_depart.py` (révision `0026`, sans parent) crée d'un trait le schéma que laissaient les anciennes migrations `0001` à `0026`, fusionnées ; `0027` et les suivantes s'y raccrochent, et leur docstring dit ce que chacune reprend et ce que son `downgrade` perd. Une base restée à une révision antérieure à `0026` (aucune n'est en service) ne se migre plus : `alembic upgrade` y échoue sur une révision introuvable ; la recréer vide.
- **Les modèles font foi pour le schéma** : le job 5 de la CI compare à la tête, aux métadonnées SQLAlchemy et dans les deux sens, les tables, chaque colonne et sa nullabilité, chaque contrainte (nom et sorte), le `ON DELETE` de chaque clé étrangère et chaque index ; seuls les trois index en SQL brut de §5 sont listés à part (`.github/scripts/migrations_postgres.py`). Une migration qui fait diverger la base des modèles échoue là, et non en production. Types et valeurs par défaut des colonnes ne sont pas comparés.
- Une migration **déjà jouée en production** ne se réécrit que pour cesser de produire un effet sur une base neuve, jamais pour en changer un sur une base existante.
- Les migrations autogénérées sont **relues et ajustées à la main** (index d'expression et migrations de données ne sont pas autogénérés).
- Chaque migration est **réversible** (`downgrade` implémenté), sauf impossibilité documentée dans sa docstring.
- Les **index exigés par DATA-02** figurent explicitement dans les migrations (critère d'acceptation).
- Convention de nommage des contraintes déclarée dans les métadonnées SQLAlchemy (§2) — les noms sont stables et prévisibles.
- Toute migration modifiant le schéma met à jour **ce document dans le même commit** (tables, ERD, index).
- Une migration **n'importe jamais `app.*`** : listes de `CHECK`, noms de clés et règles y sont recopiés — elle est un instantané, et le code qu'elle importerait aura changé à la migration suivante.
- Une **règle métier resserrée** sur des données déjà écrites les met en conformité par une **migration de données**, une fois, plutôt que de tolérer l'ancien état dans le code (règle du dépôt : pas de code de compatibilité). Exception admise quand aucune donnée ne dit comment se conformer — en inventer serait pire que l'absence : la règle ne vaut alors qu'à l'écriture, et ce document le dit (ainsi `documents.document_parent_id`, §4.5).
- Une migration de données qui pose des **lignes de référentiel** les conditionne à l'existence de ce qu'elles désignent, pour fonctionner sur une base neuve comme peuplée. Les types de référence et leurs liens ne sont pas posés par migration mais par le seed (§7).
- Migration de **version du schéma JSON** (MET-07) — procédure normative : docstring de `backend/app/schemas/etude_json/__init__.py`. Le critère est unique — *tout payload déjà écrit dans la version N reste lisible par le module N* :
  - un **ajout optionnel avec valeur par défaut** reste dans la même version, module modifié en place, sans migration de données ;
  - tout **changement cassant** — champ rendu requis, suppression, renommage, resserrement d'un type ou d'une contrainte, changement de sens d'un champ — impose une **nouvelle version** (module renommé, conversion pure, migration Alembic de données des `payload` et de `schema_version`) ; les champs requis de la version publiée sont figés par un test (`test_met07_les_champs_requis_de_la_version_publiee_sont_figes`) ;
  - la **dernière migration de version se joue sur des données** dans le job 5 de la CI et `scripts/tester-migration.sh` (étape `cycle-json` de `.github/scripts/migrations_postgres.py`) : payloads semés dans la version précédente (v6) en 0049, avant les migrations 0050 et 0051, relus par le schéma courant (v7) après `upgrade head`, retrouvés après `downgrade` ; la reprise des titres de balises (0050) y est éprouvée de même. Le semis suit la version courante : une migration de version qui s'y ajoute apporte son propre semis, sans quoi le contrôle refuse (version semée ≠ version précédente) ;
  - la **migration 0062** (cahier §15.62) ajoute `etudes.recettes_echeancier`, nullable, sans données : nulle, l'échéancier garde ses recettes. Son `downgrade` supprime la colonne ;
  - la **migration 0061** (cahier GEN-02) admet `montant_court` et `siret` au `CHECK` de `balises.format`, sans toucher aux données. Son `downgrade` ramène ces balises à `montant` et à `texte` ;
  - la **migration 0060** (cahier §15.61) ajoute `documents.signataire_contact_id`, nullable, sans données : un document déjà généré n'a pas de signataire retenu. Son `downgrade` supprime la colonne ;
  - la **migration 0059** renomme la nature d'incohérence `phasage_incoherent` en `contenu_incoherent`, dans le `CHECK` de `incoherences.nature` et sur ses épisodes ;
  - la **migration 0058** (cahier GEN-16) met les payloads à la règle « offerte ⇔ 0 JEH » : toute phase non optionnelle offerte, à 0 JEH ou à un prix du JEH nul devient offerte, à 0 JEH, sans intervenant, son `prix_phase` à 0, et `totaux.nb_jeh_total` et `totaux.nb_jeh_factures` perdent les JEH retirés. Le JSON reste en version 7 : la règle s'applique aussi à la lecture. Les lignes HubSpot ne sont pas touchées ; une ligne remisée à 100 % se relit à 0 JEH, et la prochaine écriture des lignes la remet à 0. Son `downgrade` ne fait rien, les JEH et les intervenants retirés ne se retrouvant pas ;
  - la **migration 0057** (cahier ADM-07) admet `info` au `CHECK` de `erreurs.niveau`. Son `downgrade` supprime les lignes `info` du journal, que les logs du conteneur gardent ;
  - la **migration 0056** (cahier §15.59) admet `AUTRE` au `CHECK` de `types_document.nature`, sans toucher aux données : le seed crée le type au démarrage, ou adopte un type libre de ce code (§7). Son `downgrade` retire la nature au type `AUTRE`, qui reste, devenu type libre, avec ses documents ;
  - la **migration 0055** remplace le séparateur « — » (entre espaces) par « - » dans `balises.titre` et retire la mention « (toutes les lignes) » qui termine un titre : l'import de la liste de référence ne modifie jamais une balise existante, et ses titres comme les libellés du catalogue n'en portent plus. Son `downgrade` ne fait rien, rien ne distinguant un titre ainsi corrigé d'un titre saisi tel quel ;
  - la **migration 0054** (cahier §5.6, §15.55) admet `CC` au `CHECK` de `analyses_phasage.source`, sans toucher aux données : aucune analyse n'avait cette source. Le champ `source` du bloc `phasage` du JSON admet la même valeur, sans nouvelle version. Son `downgrade` supprime les analyses de source `CC` — l'ancien `CHECK` les refuserait —, dont le fichier déposé reste sur le Drive, puis rétablit le `CHECK` ;
  - la **migration 0053** (ADM-04) fait de même pour la correspondance HubSpot : chaque clé `hubspot.*` enregistrée à son nom par défaut est supprimée (§4.8), défauts recopiés à cette révision ; son `downgrade` ne fait rien, un nom absent valant son défaut ;
  - la **migration 0052** (ADM-04) supprime chaque clé du registre des réglages enregistrée à sa valeur par défaut (§4.8), sans changer la valeur en vigueur ; défauts recopiés à cette révision. Son `downgrade` recrée chaque défaut manquant, sans effet sur les valeurs en vigueur ;
  - la **migration 0051** (v6 → v7, cahier GEN-16) rend facultatif le prix du JEH d'une phase : vide, il n'est pas connu, et 0 veut dire 0. Les prix à 0 des payloads, ambigus en v6 — le défaut, ou une ligne de transaction sans prix —, deviennent vides ; une ligne qui porte vraiment 0 le redonne à la resynchronisation suivante. Son `downgrade` rend 0 aux prix vides ;
  - la **migration 0050** ajoute `balises.titre` (§4.4). La description servait de libellé : elle devient le titre de toute balise qui en a une, ses sauts de ligne changés en espaces et coupée à 200 caractères ; elle se vide quand le titre la reprend à l'identique, et reste entière sinon. Une balise sans description prend sa clé pour titre. Son `downgrade` rend le titre à une description vide, sauf un titre égal à la clé, puis retire la colonne ;
  - la **migration 0049** ajoute `documents.cree_par` (§4.5) et la remplit, pour chaque document existant, de l'acteur de sa **dernière** entrée d'audit `document.import` ou `document.generation` ; un document sans telle entrée reste nul. Son `downgrade` retire la colonne, le journal d'audit gardant les auteurs ;
  - la **migration 0047** (session de l'admin confiée à `etic_auth`, §4.10) vide `sessions_admin`, dont le schéma ne change pas : les jetons y sont désormais chiffrés sous un autre contexte HKDF et le cookie change de nom, une ligne d'avant ne serait plus relue. Chaque utilisateur se reconnecte une fois ; le nombre de sessions fermées est journalisé au niveau `WARNING`. Son `downgrade` ne rend rien ;
  - la **migration 0046** (cahier §15.43) ajoute `analyses_phasage.source`, posée à `phasage` sur les analyses existantes, et `analyses_phasage.document_id`, nul pour elles ; le champ `source` du bloc `phasage` du JSON est un ajout optionnel, sans nouvelle version. Son `downgrade` retire les deux colonnes : une analyse lancée depuis un document y perd sa source ;
  - la **migration 0044** (cahier §15.42, §15.47) réunit les contextes de chaque analyse en un seul texte, dans l'ordre, une ligne vide entre eux — il peut alors dépasser les 4000 caractères admis, et se raccourcit avant le prochain envoi —, et supprime les réglages des trois prompts qui ne se règlent plus, chacun journalisé au niveau `WARNING` (le journal d'audit garde leur texte). Son `downgrade` rétablit `contextes` avec ce texte pour seule entrée, pas les réglages ;
  - la **migration 0043** (v5 → v6) renomme `total_signe_sans_frais` en `montant_total_sans_frais`, le nom de la propriété sur le portail d'ETIC : dans le bloc `transaction` des payloads, dans les sources de balises (`transaction.…` et `hubspot.transaction.…` ; les clés, écrites dans les templates, ne changent pas), dans la clé de correspondance HubSpot (supprimée si elle valait le nouveau nom, devenu le défaut) et dans le détail consigné des incohérences (clés et chemins, `champs` d'un `json_divergent` compris). Le journal d'audit garde l'ancien nom. Son `downgrade` fait l'inverse, sauf là où l'ancien nom désignerait une propriété que le portail n'a plus : la correspondance garde `montant_total_sans_frais`, et une source `hubspot.transaction.montant_total_sans_frais` reste telle quelle ;
  - la **migration 0042** (cahier §15.40) ne garde que la dernière analyse de phasage de chaque étude. Elle n'a pas accès au Drive : le PDF de chaque analyse supprimée est **journalisé** au niveau `WARNING` (étude, identifiant Drive), pour le mettre à la corbeille à la main. Son `downgrade` rétablit les index, pas les analyses ;
  - la **migration 0041** (v4 → v5, cahier §15.39) retire `frais_saisis` des payloads. Elle n'a pas accès à HubSpot : les frais qu'une étude avait fixés depuis la carte sont **journalisés** au niveau `WARNING`, étude par étude, et sont à refixer depuis la carte s'ils ne figurent pas dans HubSpot. Son `downgrade` repasse les payloads en v4 sans rétablir ces frais ;
  - **une seule version est relisible à la fois** : celle du paquet. Une version remplacée est convertie **une fois** par sa migration, puis plus aucun code ne la lit. Tant que la migration n'a pas tourné, une ligne restée dans l'ancienne version est refusée à la lecture (`json_schema_invalid`, « version de schéma inconnue ») : la migration est un **prérequis de mise en service**, pas une opération de fond différable ;
  - la **fonction de conversion vit dans la migration**, pas dans le paquet : placée dans le module de schéma, elle disparaîtrait au passage de version suivant et `alembic upgrade head` échouerait à l'import sur une base neuve. Elle est pure — aucun accès base, aucun import de `app.*` — et se teste en chargeant le module de migration par son chemin (`tests.aides.charger_module`), puis en revalidant sa sortie avec le schéma courant ;
  - **retour arrière du code non supporté après un ajout** : `extra="forbid"` rend les payloads réécrits depuis l'ajout illisibles par un code qui ne connaît pas la nouvelle clé (`json_schema_invalid`). Revenir en arrière suppose de retirer d'abord ces clés des `payload` par une migration de données écrite pour l'occasion.

## 9. Rôles PostgreSQL et immuabilité de l'audit

Deux rôles distincts, identifiants fournis par variables d'environnement (NFR-02, NFR-03). En production ils sont provisionnés sur ETIC Data, avec `ALTER DEFAULT PRIVILEGES` owner→app : une table créée par une migration est immédiatement utilisable en DML par le runtime, sans `GRANT` manuel. En développement, `configs.init_roles` de `docker-compose.yml` rejoue le même dispositif dans le conteneur `postgres` :

| Rôle | Usage | Droits |
|---|---|---|
| `eticdocs_owner` | Migrations Alembic (CI/déploiement) | Propriétaire du schéma : DDL + DML |
| `eticdocs_app` | Application (FastAPI) | DML sur les tables métier ; sur `evenements_audit` : **`INSERT` et `SELECT` uniquement** |

La restriction `INSERT`/`SELECT` sur `evenements_audit` garantit **au niveau base** que le journal d'audit n'est pas modifiable via l'application (NFR-04), en complément de l'absence d'endpoint de modification. **Exception unique** (cahier §15.19) : la remise à zéro de la base, jouée par l'ancienne migration `0026` avant sa fusion dans le schéma de départ (§8), a vidé le journal sous le rôle propriétaire, que le `REVOKE` ne vise pas ; le rôle applicatif n'a reçu aucun droit pour cela.

**Où elle est posée** : dans **`0026_schema_de_depart`**, juste après la création de la table (`REVOKE UPDATE, DELETE, TRUNCATE` puis `GRANT SELECT, INSERT`), sur PostgreSQL seulement — la suite de tests tourne sur SQLite. Le script d'initialisation du conteneur (`configs.init_roles`) ne peut pas la poser : il s'exécute à la création du volume, avant que la table n'existe. Si le rôle `eticdocs_app` est absent (poste de développement à rôle unique), la migration **n'échoue pas** mais émet un `WARNING` — visible dans la sortie d'Alembic et dans le journal du serveur PostgreSQL. Un tel avertissement signifie que NFR-04 n'est **pas** garanti au niveau base, et doit être traité.

*Vérification en recette* : avec le rôle `eticdocs_app`, `UPDATE`, `DELETE` et `TRUNCATE` sur `evenements_audit` doivent tous répondre `ERROR: permission denied for table evenements_audit`, tandis que `INSERT` et `SELECT` fonctionnent. Cette vérification est **automatisée** par le job « 5 · Migrations PostgreSQL » de la CI (`.github/scripts/migrations_postgres.py`), sur une base provisionnée comme ETIC Data ; elle reste à faire une fois sur ETIC Data même (`\dp evenements_audit`), où la CI n'a pas accès.

## 10. Données personnelles (revue NFR-05)

Revue des champs à caractère personnel stockés, conformément au principe de minimisation :

| Donnée | Table / champ | Finalité | Base de minimisation |
|---|---|---|---|
| Identifiants de contacts HubSpot | `etudes_json.payload` : bloc Personnes, **et** `phases[*].intervenants[*]`, dont se déduit `totaux.jeh_par_intervenant[*]` | Rattacher intervenants et clients à l'étude ; répartir les JEH d'une phase entre ses intervenants ; requêtes ultérieures | Référence pseudonymisée — aucune réplication des fiches CRM (nom, email, téléphone restent dans HubSpot ; le filtre intervenant de la liste des études lit prénom et nom à la demande, sans les stocker, §5). **Deux régimes** : le bloc Personnes suit HubSpot — reconstruit depuis les associations de la transaction à chaque resynchronisation, que déclenchent aussi chaque import et chaque création d'étude ; les intervenants des phases suivent le **phasage** — posés par l'application d'une analyse (PHA-06) et **préservés** par la resynchronisation. Les totaux sont recalculés depuis les phases à chaque écriture. Voir l'étape 0 de la procédure |
| Identifiant de contact HubSpot (copie) | `analyses_phasage.complement` et `analyses_phasage.repartition` ; `incoherences.details` et `evenements_audit.details` d'une incohérence `contenu_incoherent` dont le contrôle `intervenant_non_associe` échoue (identifiants cités par les phases sans être associés à la transaction) | Intervenants et répartition de leurs JEH avant application (PHA-04, PHA-05, PHA-06) ; dire quel intervenant n'est plus associé | Référence pseudonymisée. Complément et répartition sont conservés avec l'analyse, sans limite de durée — étape 5 *bis* ; la copie d'audit d'une incohérence l'est aussi (§9) — étapes 0 et 6 |
| Identifiant de contact HubSpot | `documents.hubspot_contact_id` **et ses copies** dans `evenements_audit.details` des entrées `document.import`, `document.generation` et `retribution.confirmation` | Désigner l'intervenant d'un document intervenant (MET-16) ; filtre intervenant de l'explorateur (ADM-01) | Référence pseudonymisée, **seul champ écrit** : prénom et nom sont lus dans HubSpot le temps de nommer le dossier Drive `…/Intervenants/<Prénom Nom>` (INT-03) et ne sont persistés nulle part (MET-18). Contrairement au bloc Personnes, cette valeur **ne suit pas** HubSpot : elle date l'import et ne se corrige pas par resynchronisation — voir l'étape 5 de la procédure |
| `hubspot_user_id` | `liaisons_compte` | Attribuer les requêtes de la carte à un membre | Identifiant technique seul. L'e-mail de rapprochement n'est **ni persisté en base, ni écrit dans les journaux** : HubSpot l'ajoute en query string à chaque appel de la carte (`userEmail`), et le journal d'accès de l'application masque les valeurs de query string (`core/logging.py`) |
| `membre_id` | `liaisons_compte`, `evenements_audit.acteur_id`, `sessions_admin` | Droits, traçabilité des actions, session de l'admin | Identifiant technique seul ; identité résolue à la demande auprès d'ETIC Members — pour l'acteur d'une entrée d'audit, le nom (`display_name`) est lu dans l'annuaire à l'affichage du journal, gardé une heure en mémoire du processus (`services/noms_membres.py`), jamais écrit en base ni journalisé |
| E-mail HubSpot, `hubspot_user_id` | `jetons_liage` | Montrer, sur la page de confirmation du liage, quel utilisateur HubSpot va être lié — un lien transmis par un tiers doit se reconnaître | **Transitoire** : quelques minutes au plus (§4.11). Supprimé à la confirmation, à l'annulation ou à l'abandon, et purgé à l'échéance ; jamais dans le lien, le cookie ni les journaux |
| *(aucune)* | `empreintes_requetes_carte` | Anti-rejeu des actions de la carte (NFR-09) | Une empreinte de signature et une échéance : **rien de personnel**, aucune identité HubSpot, aucun chemin ni corps de requête. Mentionnée ici pour que la revue soit exhaustive (§4.12) |
| Texte libre rédigé par un membre | `analyses_phasage.contexte` | Contexte de l'étude soumis au fournisseur d'IA, au dépôt (PHA-01) ou pour lever un manque (PHA-05) | Saisi par les membres, réécrit à chaque envoi, servi à la page de dépôt du lien de l'étude. **Jamais recopié dans le journal d'audit**, qui n'en porte que la longueur : le journal est lisible par tout `manage` et conservé sans limite. Peut contenir un nom de personne si son auteur en écrit un |
| `membre_id` | `analyses_phasage.membre_id`, `jetons_depot.membre_id` | Attribuer un dépôt et un lien de dépôt à leur auteur (AUTH-09, PHA-07) ; l'auteur d'un contexte est dans le journal d'audit (`phasage.contexte`) | Identifiant technique seul ; identité résolue à la demande auprès d'ETIC Members. `jetons_depot` est **transitoire** : quinze minutes au plus (§4.15) |
| `membre_id` | `documents.cree_par` | Dire qui a importé ou généré le fichier d'un document, dans l'admin et l'aperçu de la carte | Identifiant technique seul ; le nom (`display_name`) est lu dans l'annuaire à l'affichage, gardé une heure en mémoire du processus (`services/noms_membres.py`), jamais écrit en base ni journalisé |
| `membre_id` | `dossiers_signature.envoye_par` | Attribuer un envoi en signature électronique à son auteur | Identifiant technique seul. Les coordonnées des **signataires** (président d'ETIC, contrepartie) ne sont **pas** persistées : lues à l'envoi, transmises au fournisseur, le suivi n'en garde que l'ordre et le rôle (§4.20, MET-18) |
| Noms de fichiers | `analyses_phasage.nom_fichier` (nom du PDF déposé) | Dire quel fichier une analyse a analysé ; renseigner le bloc `phasage` du JSON à l'application | Mêmes réserves que `documents.nom_fichier` ci-dessous ; conservée avec l'analyse, sans limite de durée |
| Noms de fichiers | `documents.nom_fichier` **et ses copies** dans `evenements_audit.details` des entrées `document.import`, `document.generation`, `document.export_pdf` et `document.renommage` | Identification des documents ; preuve de ce qui a été importé, généré ou renommé | Peut contenir des noms de personnes **pour un nom saisi par l'utilisateur** seulement — à l'import ou au renommage : un document généré, ou importé sans nom saisi, est nommé `<identifiant> - <code> - <libellé du type>` par le serveur (`services/nommage.py::nom_fichier_document`), sans aucune donnée de personne, **y compris pour un document intervenant** — c'est le dossier `…/Intervenants/<Prénom Nom>` qui désigne la personne (INT-03), et lui seul. La copie d'audit est **conservée à vie** (§9) : voir l'étape 6 de la procédure |
| Nom de transaction | `etudes.titre` ; `incoherences.details`, `evenements_audit.details` des entrées `incoherence.*` | Libellé de l'étude ; dire quoi corriger dans HubSpot | Donnée commerciale (borné à 120 caractères dans les incohérences), pas personnelle — sauf si le nom de la transaction contient un nom de personne. `etudes.titre` suit HubSpot à chaque resynchronisation ; la copie d'audit, non |
| **Aucune** — civilité, prénom, nom, e-mail, adresse, code postal, date de naissance, nationalité, numéro de sécurité sociale d'un **intervenant** | *(nulle part)* | Remplir un récapitulatif de mission ou son avenant (GEN-07) | **Lues dans HubSpot au moment de la génération, jamais persistées** (MET-18, NFR-05). Elles vivent dans un objet en mémoire (`schemas/contexte.py::ContexteIntervenant`), le temps d'une requête, et n'existent ensuite que dans le **document produit sur le Drive**. Trois garde-fous exécutables plutôt qu'une intention : elles sont demandées par un tuple de propriétés **distinct** de celui de la synchronisation (`integrations/hubspot.py::PROPRIETES_CONTACT_GENERATION`), la fonction qui les lit ne reçoit **pas** de session de base et ne journalise rien, et aucun schéma de sortie de l'API ne porte ce modèle. `tests/test_contexte_intervenant.py` sème des valeurs témoins, agrège le contexte, puis balaie **toutes les colonnes de toutes les tables** et les journaux en `DEBUG` |
| **Aucune** — valeur de toute **propriété du portail HubSpot** qu'une balise désigne (`hubspot.<provenance>.<nom>`, §4.4) : transaction, entreprise, client, signataire, payeur, intervenant — l'admin peut y choisir une adresse, une date de naissance ou toute autre propriété du portail | *(nulle part)* ; seul le **nom** de la propriété est en base, dans `balises.source` | Remplir les balises qui la désignent (GEN-02, décision §15.15) | **Lue à la génération, jamais persistée ni journalisée** (MET-18, NFR-05) : `services/contexte_etude.py::proprietes_portail` ne demande que les propriétés que les balises du type désignent (`resolution_balises.proprietes_requises`), ne reçoit **pas** de session de base et ne journalise que l'objet HubSpot d'une définition refusée. Les valeurs vivent dans `ProprietesPortail` (`services/resolution_balises.py`), structure tenue **hors** de `ContexteEtude` : aucun schéma de sortie ne la porte, et l'audit de `document.generation` n'en garde rien. Elles n'existent ensuite que dans le **document produit**. `tests/test_contexte_intervenant.py` (`test_met18_les_proprietes_du_portail_ne_sont_ni_persistees_ni_journalisees`) sème des valeurs témoins — libellé d'option compris —, les lit, puis balaie toutes les tables et les journaux en `DEBUG`, comme pour GEN-07 |
| **Aucune** — nom, poste, e-mail et téléphone des **contacts ETIC** (chef de projet, responsable suivi d'étude) et e-mail et téléphone du **président** (balises `president.email`, `president.telephone`, relus par `GET /directory/officers` avec les mêmes champs), et l'e-mail que la réponse des propriétaires HubSpot porte | *(nulle part)* ; ni les identifiants de propriétaire (`charge_de_qualite`, `responsable_ua`) ni l'utilisateur HubSpot ne sont écrits dans le JSON d'étude | Remplir les balises `contacts.<rôle>.<champ>` (GEN-19) | **Lus à la génération, jamais persistés ni journalisés** (NFR-05) : `services/contexte_etude.py::lire_contacts_etic` ne lit que les contacts que les balises du type emploient, ne reçoit **pas** de session de base et ne journalise que le code d'une erreur d'annuaire ; seul `userId` est retenu de la réponse des propriétaires. Les valeurs vivent dans `ContactsEtic` (`services/resolution_balises.py`), hors de `ContexteEtude`. `tests/test_contacts_etic.py` sème des valeurs témoins, les lit et les résout, puis balaie toutes les tables et les journaux en `DEBUG` ; une génération de bout en bout vérifie en plus le JSON d'étude et l'audit |
| `hubspot_user_id` (copie) | `evenements_audit.details` des entrées `compte.liage` | Prouver *quel* utilisateur HubSpot a été lié à quel membre, et quand | Identifiant technique seul, jamais l'e-mail de rapprochement. Cette copie est **volontairement conservée** : une entrée d'audit amputée de son sujet ne prouve plus rien (NFR-04) — voir la procédure d'effacement ci-dessous |
| Ce que les journaux du conteneur contiennent au niveau `WARNING` ou plus (identifiants techniques, nom de transaction d'une création refusée, `membre_id`, motif d'un refus tel que le service l'écrit — qui peut citer l'adresse e-mail d'un destinataire refusé —, cahier NFR-06) | `erreurs.message`, `erreurs.details`, `erreurs.trace` | Montrer les erreurs dans l'admin (ADM-07) | Rien de plus que les journaux : même masquage des secrets et des query strings (NFR-08). **Purgé 90 jours** après la dernière occurrence (§4.21) |

**Hors base, mais à recenser aussi** :

| Donnée | Où | Conservation |
|---|---|---|
| Journaux du conteneur `api` : adresse IP du client, chemin des requêtes (valeurs de query string masquées), identifiants techniques, `nom_fichier` dans le log d'erreur « fichier orphelin » d'un import interrompu | Pilote `json-file` de Docker, `docker-compose.yml` (`logging: *journal`) | Rotation **par volume, pas par durée** : 5 fichiers × 10 Mo par conteneur. Sur un service peu sollicité, une ligne peut donc rester des semaines. Les journaux disparaissent avec le conteneur (un redéploiement qui le recrée les efface) |
| Journal d'accès du reverse proxy (Traefik de Dokploy), s'il est activé | VPS, hors de ce dépôt | Il écrit l'URL complète, query string comprise, **sans** le masquage de l'application : à vérifier dans Dokploy |
| Dumps de la base | Sauvegardes d'ETIC Members (bucket S3, `docs/etic-data/README.md`) | Jusqu'à expiration de leur rétention : un effacement en base n'atteint pas les dumps antérieurs |
| Fichiers supprimés du Drive | Corbeille du Drive partagé | Purgés d'office après 30 jours, ou à la main |

### Procédure d'effacement / rectification

Sur demande d'une personne concernée, dans cet ordre. **Chaque étape indique par quel outil elle s'exécute et si elle laisse une trace** : l'API n'expose aucune route de suppression d'un document, d'une liaison de compte ou d'une analyse (seule une étude entière se supprime), et prétendre le contraire rendrait la procédure inapplicable au moment où elle servirait.

**Pourquoi HubSpot d'abord.** Retirer l'identifiant de contact du JSON par `PUT /api/v1/etudes/{id}/json` ne tient pas : la resynchronisation suivante reconstruit le bloc Personnes depuis les associations HubSpot, et elle est déclenchée par « Rafraîchir la synchro » (admin, carte), mais aussi par **chaque import** de document et chaque création d'étude. Tant que l'association existe dans HubSpot, le contact revient. La source doit donc être corrigée avant la copie.

**Sauf pour les phases, qui passent avant.** Les intervenants des phases (`phases[*].intervenants`, d'où se déduit `totaux.jeh_par_intervenant`) viennent du phasage, et la resynchronisation les **préserve** : elle ne les retire jamais. Et si le contact est dissocié alors qu'une phase le cite encore, la vérification qui suit la resynchronisation ouvre une incohérence `contenu_incoherent` (contrôle `intervenant_non_associe`) dont les détails portent son identifiant — recopiés dans l'entrée d'audit `incoherence.*`, conservée sans limite (§9). L'étape 0 retire donc l'intervenant des phases **pendant qu'il est encore associé**, ce qui ne déclenche aucune incohérence.

| # | Étape | Outil | Journalisée ? |
|---|---|---|---|
| 0 | **Retirer l'intervenant des phases** de chaque étude qui le cite : `SELECT etude_id FROM etudes_json WHERE payload @> '{"phases":[{"intervenants":[{"hubspot_contact_id":"<id>"}]}]}'` (index GIN de §5) les liste. Pour chacune, éditer le JSON (écran JSON de l'admin, `PUT /api/v1/etudes/{id}/json`, MET-17) en supprimant ses entrées de `phases[*].intervenants` — en réattribuant ses JEH si la répartition doit rester complète —, ou appliquer un nouveau phasage qui ne le cite plus. `totaux.jeh_par_intervenant` est recalculé à l'écriture. Si le contact a déjà été dissocié ou supprimé dans HubSpot, l'étape reste à faire : l'incohérence `intervenant_non_associe` ouverte entre-temps est **attendue**, elle se lève à cette édition, et l'étape 6 dit ce qu'il advient de sa copie | Admin (écran JSON) ou API ; à défaut, application d'un phasage | **Oui** — `json.edition` ou `phasage.application`, avec son acteur ; leurs `details` ne portent que des compteurs, pas d'identifiant de contact |
| 1 | **Dissocier** le contact de chaque transaction concernée, ou **supprimer** le contact si la demande vise aussi le CRM | **HubSpot** (fiche transaction ou contact) | Dans l'historique HubSpot ; rien côté ETIC Docs |
| 2 | **Resynchroniser** chaque étude concernée : le bloc Personnes est reconstruit sans le contact | Admin (« Rafraîchir la synchro ») ou `POST /api/v1/etudes/{id}/resynchroniser` | **Oui** — `json.resynchronisation`, avec son acteur |
| 3 | **Vérifier** qu'aucun JSON ne cite plus le contact — requête servie par l'index GIN de §5 : `SELECT etude_id FROM etudes_json WHERE payload @> '{"personnes":{"intervenants":[{"hubspot_contact_id":"<id>"}]}}' OR payload @> '{"personnes":{"clients":[{"hubspot_contact_id":"<id>"}]}}' OR payload @> '{"phases":[{"intervenants":[{"hubspot_contact_id":"<id>"}]}]}' OR payload @> '{"totaux":{"jeh_par_intervenant":[{"hubspot_contact_id":"<id>"}]}}'` doit être vide ; sinon, reprendre l'étape 0 (phases, totaux) ou l'étape 2 (Personnes) pour les études listées | **SQL** en lecture (rôle `eticdocs_app` suffit) | Non (lecture) |
| 4 | Supprimer la liaison de compte le cas échéant | **SQL direct** sur `liaisons_compte` (rôle `eticdocs_owner`) | **Non** — aucune route de suppression n'existe ; consigner l'exécution hors application |
| 5 | Traiter les fichiers Drive concernés et leurs lignes `documents` (suppression, ou renommage si seul le nom de fichier pose problème), **y compris le dossier `…/Intervenants/<Prénom Nom>`** dont le nom porte celui de la personne, puis **vider la corbeille** du Drive partagé pour ces fichiers. `SELECT id, etude_id, nom_fichier FROM documents WHERE hubspot_contact_id = '<id>'` (index de §5) liste les lignes à traiter ; leur `hubspot_contact_id` ne part pas tout seul — l'étape 2 ne le touche pas | **Console Drive** + **SQL direct** | **Non** — idem |
| 5 *bis* | **Analyses de phasage** : `SELECT id, etude_id, nom_fichier FROM analyses_phasage WHERE complement::text LIKE '%"<id>"%' OR repartition::text LIKE '%"<id>"%' OR contexte ILIKE '%<nom>%'` liste les analyses qui citent la personne — par son identifiant de contact dans le complément ou la répartition, ou par son nom dans le contexte rédigé par les membres (lecture séquentielle : aucun index sur ces colonnes, la table est petite). Les vider (`UPDATE … SET complement = NULL, repartition = NULL`, et réécrire ou vider `contexte`) rend l'analyse inexploitable mais conserve sa trace (état, dates, consommations). Le résultat d'extraction ne nomme personne. Traiter aussi le **PDF du phasage** sur le Drive avec les autres fichiers de l'étape 5 : il peut citer la personne | **SQL direct** (rôle `eticdocs_owner`) + **Console Drive** | **Non** — aucune route ne le fait ; consigner l'exécution hors application |
| 6 | **Journal d'audit : rien n'est effacé.** Les entrées restent — identifiants techniques, `hubspot_user_id` recopié dans `details` des entrées `compte.liage`, **`nom_fichier` recopié dans `details` des entrées `document.import`**, nom de transaction des entrées `incoherence.*`, et identifiant de contact des entrées `incoherence.*` d'une incohérence `contenu_incoherent` ouverte faute d'avoir fait l'étape 0 avant la dissociation. La ligne `incoherences` correspondante, elle, n'est pas append-only : `SELECT id FROM incoherences WHERE details::text LIKE '%<id>%'` la retrouve, et ses `details` se vident par **SQL direct** comme à l'étape 5 | — | Sans objet : le journal est append-only et le rôle applicatif ne peut ni le modifier ni le purger (§9) |
| 7 | Journaux et sauvegardes : ne rien réécrire à la main. Les journaux sortent par rotation (5 × 10 Mo) ou à la recréation du conteneur `api` ; les dumps, à l'expiration de leur rétention | — | — |

**Limite assumée, à dire dans la réponse à la personne.** Les étapes 6 et 7 n'effacent pas : si un nom de fichier importé contenait son nom, ce nom demeure dans le journal d'audit, sans limite de durée : le cahier retient une conservation illimitée, sans purge ni archivage (§9.4 du cahier, décision §15.9). La procédure ne prétend pas le contraire ; purger une entrée d'audit exigerait le rôle propriétaire et contredirait NFR-04 — c'est une décision de l'association, pas un geste d'exploitation. Les étapes 7 (journaux, dumps) sont de même bornées dans le temps, pas immédiates.

Les étapes 4 et 5 sont **délibérément hors application** : leur ouvrir un endpoint exposerait une suppression de données que rien d'autre n'a besoin d'appeler — et une route de suppression qui existe finit par être appelée. Leur exécution relève d'un acte d'administration consigné hors de la base. La conservation étant illimitée (cahier §9.4), aucun outillage de cycle de vie n'est prévu ; la question se rouvrira si le besoin apparaît.

## 11. Décisions du cahier et évolutions du schéma

Les questions de `CAHIER_DES_CHARGES.md` §15 sont toutes tranchées et appliquées. Celles qui touchent au schéma :

| Décision (sections du cahier) | Effet sur le schéma (sections de ce document) |
|---|---|
| §15.3 — statut choisi obligatoirement à l'import (ADM-02, §8.2) | Aucun statut par défaut : ni valeur de plus dans le `CHECK` de `documents.statut`, ni paramètre (§4.8) |
| §15.5 — JSON d'étude sans saisie, une provenance par bloc (§5.4) | `payload` unique, schéma JSON en **version 7** (§4.2, §8) |
| §15.6 — création d'une étude et rattachement à sa transaction (§5.1, §5.1.1) | `etudes.type_contrat`, `convention_cadre_id`, `CHECK` de forme de `numero`, table `incoherences` (§4.1, §4.9) |
| §15.7 — pas de resynchronisation périodique (§5.4.4, MET-10) | Aucun |
| §15.8 — frais de gestion et éco-participation par défaut, en pourcentage, dans les paramètres (ADM-04, §5.4.4) | Clés validées de `parametres` (§4.8) ; les montants de l'étude vivent dans le bloc `transaction` du JSON |
| §15.9 — conservation illimitée, sans archivage (§9.4) | Aucun statut d'archivage sur `etudes` |
| §15.11 — le phasage technique n'est pas un document | `analyses_phasage.drive_file_id` désigne le PDF (§4.14), aucune ligne `documents` |
| §15.13, §15.19 — types de référence | `types_document.nature`, `types_document_templates` (§4.3, §4.19), seed (§7) |
| §15.14, §15.15 — avenants, balises centralisées | `types_document_avenants`, `documents.document_parent_id`, `balises` à clé unique, `types_document_balises`, `types_document.accepte_avenants` (§4.3 à §4.5, §4.17, §4.18) |
| §15.16 — date de signature | `documents.signe_le` (§4.5) |
| §15.29 — codes des natures, numéro d'intervenant | `CHECK` de `types_document.nature`, `documents.numero_intervenant` (§4.3, §4.5) |

**Signature électronique** (cahier §3.4, §6.4) : suivi des demandes derrière l'abstraction « fournisseur de signature » (INT-06) et automatisation des statuts (DATA-03), qui donne à `documents.signe_le` la date du fournisseur. L'envoi en signature tient dans la table `dossiers_signature` (§4.20) et la voie automatique de la machine à états (§6), sans remise en cause des tables existantes.
