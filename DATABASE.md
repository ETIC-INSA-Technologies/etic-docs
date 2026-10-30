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
- **Horodatage** : `created_at` et `updated_at` en `timestamptz NOT NULL DEFAULT now()` ; `updated_at` maintenu par la couche applicative — l'ORM écrit `now()` à chaque `UPDATE` (`onupdate`) et relit la valeur par `RETURNING` (`eager_defaults`), sans `SELECT` supplémentaire. Une seule horloge, celle de la base, pour `created_at` comme pour `updated_at` ; aucun service n'affecte `updated_at` lui-même, et une écriture qui ne change rien ne le fait pas avancer.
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

    ETUDES {
        bigint id PK
        text numero UK "3732, 4117, 41171"
        text hubspot_deal_id UK
        text type_contrat "CE, CC, BC"
        text titre "nom de la transaction"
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
        text pdf_drive_file_id UK "PDF exporté"
        text origine "importe, genere"
        text statut
        date signe_le "signé seulement"
        text hubspot_contact_id "famille intervenant seulement"
        int numero_intervenant "RM seulement"
        text livrable_id "cible livrable seulement"
        bigint document_parent_id FK "avenant seulement"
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
        text source "chemin du catalogue ou hubspot.provenance.nom"
        text format "texte, montant, montant_lettres, date, liste"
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
        text drive_file_id "PDF déposé (Drive)"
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

`liaisons_compte`, `evenements_audit`, `parametres`, `sessions_admin`, `jetons_liage` et `empreintes_requetes_carte` sont volontairement **sans clé étrangère** vers les tables métier : les liaisons référencent des identités externes (HubSpot, ETIC Members) et les entrées d'audit doivent survivre à la suppression de leur cible (§4.7).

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
| `schema_version` | `int` | `NOT NULL` | **Dénormalisé** depuis `payload.schema_version`, maintenu par l'application : chaque payload est relu avec le schéma de sa version (MET-07). Version courante : **4** — c'est la seule relisible, une ligne dans une autre version est refusée explicitement. Sans index : aucune requête ne filtre dessus |
| `sync_at` | `timestamptz` | nullable | Horodatage de la **dernière synchronisation HubSpot** (MET-08), recopié dans `payload.sync.synchronise_le` — pas de la dernière écriture : une édition le conserve, sans quoi elle rajeunirait des données HubSpot qu'elle n'a pas relues. **Nul tant qu'aucune synchronisation n'a eu lieu** (bloc `sync` absent du payload) : un tel JSON est tenu pour périmé. La date de dernière écriture est `updated_at` |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Date de la dernière écriture, quelle qu'en soit la voie. **Jeton de version** de l'édition (ADM-05) : `PUT /etudes/{id}/json` porte le `updated_at` lu (`updated_at_lu`) et répond `409 json_modifie_entre_temps` s'il diffère, contrôle refait sous `FOR UPDATE` |

**Validation** : la base ne garantit que la forme minimale (`jsonb` objet, non nul). La validation normative — schéma Pydantic versionné, rejet des écritures invalides, recalcul des champs calculés — est **applicative** (DATA-01, MET-06, MET-07) ; aucune écriture ne doit contourner l'API. `schema_version` et `sync_at` reflètent les métadonnées portées par le `payload` : l'application les maintient cohérentes à chaque écriture.

### 4.3 `types_document`

Référentiel configurable des types de documents (§5.3, §8.3 du cahier).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `code` | `text` | `NOT NULL`, `UNIQUE` | Code court (`PC`, `NDA`, `CE`, `CEAV`, `RM`, `RMAV`, `FA`, …). Celui d'un **type libre** compte de 2 à 6 lettres majuscules ou chiffres, contrôlé à la création (`schemas/type_document.py`, cahier §15.29) ; les types libres créés avant gardent le leur. Le **code affiché** (`CE AV` pour CEAV) n'est pas stocké : `TypeDocument.code_affiche` le calcule (`core/references.py`) |
| `libelle` | `text` | `NOT NULL` | Libellé affiché |
| `famille` | `text` | `NOT NULL`, `CHECK (famille IN ('commercial','contractuel','intervenant','tresorerie','autre'))` | Famille de document (§5.3 du cahier). Elle **classe** le type à l'affichage (sections de la carte) ; elle ne décide du comportement que d'un type libre, dont elle fixe la cible (voir ci-dessous). Celle d'un type de référence est celle de sa nature et ne change pas (`409 famille_type_reference`) |
| `nature` | `text` | `NULL`, `UNIQUE` (`uq_types_document_nature`), `CHECK (nature IN ('PC','NDA','CE','CC','BC','CEAV','CCAV','BCAV','CERU','BCRE','BCRU','PVFR','PVF','RM','RMAV','RMRU'))` (`ck_types_document_nature`, `0033`), `CHECK (nature IS NULL OR nature = code)` (`ck_types_document_nature_code`) | Nature d'un **type de référence** (cahier MET-04 amendée, §15.19, §15.27, §15.29, `0027`, `0032`, `0033`) — l'une des seize que le code connaît (`core/natures.py`, seul endroit qui en connaisse une) ; nulle pour un **type libre**. Un type par nature ; son code est celui de sa nature |
| `role_destinataire` | `text` | `NOT NULL`, `CHECK (role_destinataire IN ('client','intervenant','signataire','payeur'))` | **Clé de rôle métier** (§2) — jamais le nom interne HubSpot (MET-03, MET-05) |
| `template_drive_file_id` | `text` | `NULL` | Fichier template dans `ETIC Docs/Templates` (ADM-03) ; nul tant qu'aucun template n'est associé, et toujours nul pour un type non générable — une facture (refus à l'enregistrement) |
| `archive` | `boolean` | `NOT NULL DEFAULT false` | Archivage (ADM-03) : un type archivé n'est plus proposé à la génération ni à l'import, mais reste lisible et filtrable |
| `accepte_avenants` | `boolean` | `NOT NULL DEFAULT false` | Le type **reçoit des avenants** (cahier §5.3, décision §15.15) : seuls ces types peuvent être complétés par un type d'avenant (§4.17). Toujours faux pour un type d'avenant — un avenant complète le document d'origine, jamais un autre avenant |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Les balises qu'un type emploie sont dans `types_document_balises` (§4.18) ; supprimer un type retire ces rattachements, jamais les balises elles-mêmes. Ses templates propres à un type de contrat sont dans `types_document_templates` (§4.19).

**Types de référence et types libres** (cahier MET-04 amendée, §15.13 révisée, `0027`). Un **type de référence** porte une `nature` : semé au démarrage avec ses liens d'avenant de départ (§7), il garde le code, la famille et la **cible** de sa nature ; il s'**archive** mais ne se **supprime** pas (`409 type_reference`), et un type de référence manquant est recréé au démarrage suivant. Libellé, rôle destinataire, templates, balises et liens d'avenant se règlent comme pour tout type. Un **type libre** (`nature` nulle — les factures, ou tout type créé dans l'admin) ne peut pas prendre le code d'une nature (`409 code_reserve`).

**Cible d'un type** — ce que ses documents désignent en plus de l'étude : rien (`etude`), un intervenant (`intervenant`, MET-16) ou un livrable (`livrable`, MET-20 ; PVFR). Elle n'est **pas stockée** : celle d'un type de référence vient de sa nature (RM, RMAV, RMRU → `intervenant` ; PVFR → `livrable` ; les autres → `etude`), celle d'un type libre de sa famille (`intervenant` → `intervenant`, toute autre → `etude`), par **une** règle, `core/natures.py::cible`. C'est elle, et non la famille, qui décide du comportement : invariants de `documents.hubspot_contact_id` et de `documents.livrable_id` (§4.5), balises de livrable (`livrable.*`), reprise de l'intervenant par un avenant, compatibilité des liens d'avenant (§4.17), balises d'intervenant (§4.18).

### 4.4 `balises`

Référentiel **unique** des balises de template (§8.3 du cahier, décision §15.15). Une balise s'écrit `{{cle}}` dans un template ; elle se définit **une fois** — clé, **source** et **format** (GEN-02, ADM-03) — puis chaque type choisit celles que ses documents remplissent (`types_document_balises`, §4.18). Une balise modifiée l'est pour tous les types qui l'emploient. **Aucune balise n'est semée** (§7) : chaque Junior-Entreprise paramètre les siennes.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `cle` | `text` | `NOT NULL`, `UNIQUE` (`uq_balises_cle`) | Nom de la balise tel qu'il figure dans le template, sans accolades. Unique dans tout le référentiel : `{{date_signature}}` veut dire la même chose dans une convention et dans son avenant. Forme vérifiée à l'enregistrement (ni accolade, ni saut de ligne, ni espace en bord : `services/balises.py`) |
| `description` | `text` | `NULL` | Aide à la saisie / documentation de la balise |
| `source` | `text` | `NOT NULL`, `CHECK (source <> '')` (`ck_balises_source`) | **Donnée affichée**, toujours renseignée — une balise se crée avec sa donnée. Deux formes : un **chemin du catalogue** des données préparées par ETIC Docs (contexte d'étude GEN-01, contexte intervenant GEN-07, document d'origine d'un avenant, annuaire) — `dates.signature`, `phases[1].titre`, `intervenant.nom` — ou une **propriété du portail HubSpot**, `hubspot.<provenance>.<nom interne>` (`hubspot.entreprise.name`), pour les provenances `transaction`, `entreprise`, `client`, `signataire`, `payeur`, `intervenant`. La base n'en vérifie que la non-vacuité : la grammaire des chemins vit dans le code (`services/resolution_balises.py`), seul endroit qui connaisse le catalogue, et le portail fait autorité sur ses propriétés (vérifiées à l'enregistrement, `services/balises.py`) — un `CHECK` ne pourrait que diverger. Le nom d'une propriété n'est pas une donnée personnelle ; sa **valeur**, lue à la génération, n'est jamais écrite en base (§10) |
| `format` | `text` | `NOT NULL DEFAULT 'texte'`, `CHECK (format IN ('texte','montant','montant_lettres','date','liste'))` | Format de rendu (§2). `texte` rend la valeur telle quelle, `montant` en euros (`1 800,00 €`), `montant_lettres` en toutes lettres (`mille huit cents euros`, GEN-18), `date` en français (`15 décembre 2026`), `liste` une ligne par élément. Le couple source + format est vérifié **à l'enregistrement** (ADM-03) : une date sur une liste de phases est refusée là, pas à la génération, où le template serait déjà copié sur le Drive. Une propriété du portail admet `texte`, `montant`, `montant_lettres` et `date`, jamais `liste` |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Une balise se modifie |

Une balise n'appartient à aucun type : elle s'y rattache (§4.18), et l'admin les liste par clé. Deux règles applicatives franchissent la table, refusées dès le rattachement plutôt qu'à la génération : une balise dont la source désigne l'intervenant ne s'emploie que sur un type qui a l'intervenant pour cible (§4.3 ; `422 balises_hors_famille` au rattachement, `409 balise_employee_hors_famille` si une balise déjà employée sur un type d'une autre cible passe à une telle source) ; une balise qui lit le document d'origine d'un avenant (`avenant.*`) ne s'emploie que sur un type d'avenant (`422 balises_hors_avenant` au rattachement, `409 balise_employee_hors_avenant` au changement de source, `409 balises_hors_avenant` si le type cesse d'être un avenant — en retirant ses types d'origine, ou parce que son seul type d'origine le retire de ses avenants ou est supprimé).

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
| `hubspot_contact_id` | `text` | `NULL`, `CHECK (hubspot_contact_id IS NULL OR hubspot_contact_id <> '')` | Intervenant **désigné** par un document intervenant (MET-16, §5.3 du cahier), par son identifiant de contact HubSpot. Indexé : filtre intervenant de l'explorateur (ADM-01, DATA-02). Aucun nom, aucune adresse, aucune date de naissance, aucun numéro de sécurité sociale (MET-18, NFR-05, §10) |
| `livrable_id` | `text` | `NULL`, `CHECK (livrable_id IS NULL OR livrable_id <> '')`, indexé | Livrable **désigné** par un document de livrable (MET-20, le PVFR ; `0030`), par l'identifiant que porte le livrable dans le JSON d'étude (`livrables[].id`) — stable au renommage comme au déplacement. Son numéro L<n> (sa position) et son nom se lisent dans le JSON au moment où ils servent |
| `pdf_drive_file_id` | `text` | `NULL`, `UNIQUE`, `CHECK (pdf_drive_file_id IS NULL OR pdf_drive_file_id <> '')` | Identifiant Drive du **PDF exporté** du document (GEN-05), produit à la demande, à côté de lui. Une colonne plutôt qu'une seconde ligne : le PDF n'est pas un document de plus dans l'explorateur ni dans la carte, c'est une autre forme du même document, qui partage son type, son étude, son intervenant et son statut. `UNIQUE` comme `drive_file_id` : un fichier n'est le PDF que d'un seul document — un second export met l'ancien à la corbeille et réécrit la colonne, Drive tolérant les homonymes |
| `origine` | `text` | `NOT NULL DEFAULT 'importe'`, `CHECK (origine IN ('importe','genere'))` | Ce qui a fait entrer le fichier dans ETIC Docs : import manuel (ADM-02) ou génération (GEN-03). **Deux usages, et aucun autre** : GEN-06 ne remplace un brouillon que si ETIC Docs l'a produit — un fichier déposé par un membre ne part pas à la corbeille parce qu'on régénère son type —, et GEN-05 n'exporte que ce qui est exportable, un `.docx` ou un PDF importé n'étant pas un document natif Google |
| `signe_le` | `date` | `NULL`, `CHECK ((statut = 'signe') = (signe_le IS NOT NULL))` (`ck_documents_signe_le`) | Date de signature (cahier §15.16), renseignée exactement pour un document `signe`. **Présumée** aux Lots 1 et 2 — voir ci-dessous. Citée par les avenants (balise `avenant.date_origine`) |
| `numero_intervenant` | `integer` | `NULL`, `CHECK (numero_intervenant IS NULL OR numero_intervenant >= 1)` (`ck_documents_numero_intervenant`) | **Numéro d'intervenant** que porte un RM (cahier §15.29, `0034`) : le rang du premier RM de son intervenant dans l'étude, repris par les RM suivants de la même personne, lu par ses avenants (référence `3732/RM2/AV1`, nom `3732 - RM2 AV1 - …`). Posé à la création du RM, généré ou importé, sous verrou de l'étude (`services/nommage.py::attribuer`), jamais changé ensuite — une régénération garde la ligne. Nul pour tout autre document |
| `document_parent_id` | `bigint` | `NULL`, FK → `documents(id)` `ON DELETE NO ACTION`, indexé | Document d'origine qu'un **avenant** complète (cahier §5.3, décision §15.14) — toujours le document d'origine, jamais un autre avenant. `NO ACTION` plutôt que `RESTRICT` : la vérification attend la fin de l'instruction, si bien qu'un document ne disparaît pas **seul** avant ses avenants, mais qu'un seul `DELETE` emporte une étude et tous ses documents, avenants compris (`services/suppression_etude.py`) |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

`ON DELETE RESTRICT` : on ne supprime ni une étude ni un type tant que des documents les référencent ; pour un type, le service refuse d'abord en `409` et propose l'archivage (`services/types_document.py::supprimer`) — la suppression de documents est un acte explicite, journalisé. La suppression confirmée d'une étude (`services/suppression_etude.py`) retire d'abord ces lignes, puis l'étude ; les fichiers du Drive restent.

**Régénération et PDF** (GEN-05, GEN-06) : la régénération d'un **brouillon généré** réécrit `drive_file_id`, `nom_fichier` et remet `pdf_drive_file_id` à `NULL` **sur la même ligne** — « le nouveau prend sa place » au sens littéral, l'identifiant du document ne change pas et son historique d'audit reste d'un seul tenant. L'ancien fichier et son PDF partent à la **corbeille** du Drive (récupérables, jamais supprimés définitivement : le compte de service n'en a pas le droit — INT-05 — et une compensation après échec ne doit pas être irréversible). La régénération d'un document `envoye` ou `signe`, elle, **insère une nouvelle ligne** après confirmation explicite, l'ancienne restant intacte. L'ordre des écritures est celui de NFR-06 : la corbeille de l'ancien fichier suit le `commit` de la nouvelle référence, jamais l'inverse (`services/generation.py`).

**Un brouillon généré par cible** (GEN-06, `0035`). L'index unique **partiel** `uq_documents_brouillon_genere` porte sur `(etude_id, type_document_id, coalesce(hubspot_contact_id, ''), coalesce(livrable_id, ''), coalesce(document_parent_id, 0))`, restreint à `statut = 'brouillon' AND origine = 'genere'` : exactement l'ensemble que la régénération remplace (`generation/preparation.py::_document_de_meme_type`). Les `coalesce` rendent « aucune cible » comparable — deux `NULL` ne se valent pas dans un index unique, et `NULLS NOT DISTINCT` n'existe ni avant PostgreSQL 15 ni sous SQLite. La régénération réécrit la ligne existante ; la **première** génération, elle, n'avait rien à verrouiller : deux générations simultanées du même type pour la même cible (l'admin et la carte, deux membres) inséraient deux brouillons. C'est désormais la base qui tranche : la seconde est refusée au référencement (`409`, `details.contrainte = "uq_documents_brouillon_genere"`), après la copie, donc compensée (NFR-06). Plusieurs documents d'un même type restent légitimes : un brouillon **importé** à côté d'un brouillon généré, des documents envoyés ou signés, d'autres cibles (avenants d'autres parents, RM d'autres intervenants, PVFR d'autres livrables).

**Invariant applicatif de `hubspot_contact_id`** (MET-16) : renseigné exactement pour les documents dont le type a l'**intervenant pour cible** (§4.3 : RM, RMAV, RMRU, ou type libre de la famille `intervenant`), nul pour tous les autres. La base **ne peut pas** le garantir — la cible se lit sur `types_document`, et un `CHECK` ne franchit pas la table ; un déclencheur coûterait plus qu'il ne rapporterait pour un invariant que toutes les écritures traversent déjà. Il est tenu par `services/documents.py`, avant tout dépôt sur le Drive : un RM sans intervenant, un RM pour un contact absent du bloc Personnes du JSON d'étude, ou un intervenant posé sur une convention ou une facture sont refusés en `422` sur ce champ. Le `CHECK` de la base dit seulement qu'un identifiant présent n'est pas vide — sans quoi « pas d'intervenant » aurait deux formes.

**Invariant applicatif de `livrable_id`** (MET-20) : renseigné exactement pour les documents dont le type a le **livrable pour cible** (§4.3 : le PVFR), nul pour tous les autres, et — à l'import comme à la génération — avec un livrable présent dans le JSON d'étude. Tenu par `services/documents.py::verifier_livrable`, pour la même raison que celui de `hubspot_contact_id` ; refus `422` sur `livrable_id` (`livrable_obligatoire`, `livrable_non_attendu`, `livrable_inconnu`, `livrable_disparu`). Un livrable qui **quitte** ensuite le JSON (nouvelle application du phasage, correction, édition) laisse le document **orphelin** : la colonne n'est pas effacée, le document est signalé (`livrable_pvfr_orphelin`, §4.9) et seule sa régénération est refusée (`livrable_disparu`). Le signalement se lève quand le livrable réapparaît — une écriture du JSON peut reprendre un identifiant que cite un document (`services/etudes_json.py::identifiants_cites`), et n'en attribue jamais un neuf qui en soit un —, ou quand l'admin rattache le document à un autre livrable (`PATCH /documents/{id}/livrable`, journalisé `document.livrable`). La régénération d'un PVFR (GEN-06) cherche le document de même type **et de même livrable**.

**Date de signature présumée** (§15.16). ETIC Docs ne voit pas la signature d'un document : il apprend qu'elle a eu lieu. `signe_le` porte donc, aux Lots 1 et 2, la date **du jour (UTC) où le document passe à `signe`** (`PATCH /documents/{id}/statut`) ou **est importé déjà signé** (ADM-02), posée par `services/statuts_document.py::signe_le` — pas la date écrite sur le document, qui peut la précéder de plusieurs jours. Aucun écran ne la saisit ni ne la corrige, et l'interface ne signale pas qu'elle est présumée. **Elle peut donc être fausse** dans un avenant généré, qui doit être relu. Un document envoyé en **signature électronique** (Lot 3, §4.20) reçoit au contraire la date réelle : celle de l'horodatage du fournisseur (`DossierSignature.horodatage`, `INTEGRATIONS.md` §4), en date civile à Paris (`statuts_document.signe_le(statut, horodatage)`).

**Invariant applicatif de `document_parent_id`** (§15.14) : renseigné exactement pour les documents dont le type est un **type d'avenant** (lié dans `types_document_avenants`, §4.17), nul pour tous les autres ; le parent est de la **même étude**, d'un type **lié** au type de l'avenant, au statut **`signe`** au moment du rattachement, et n'est pas lui-même un avenant. Un avenant qui a l'intervenant pour cible (RMAV, RMRU) reprend le `hubspot_contact_id` de son parent. Tenu par `services/avenants.py::verifier_parent`, **à l'écriture** — import et génération, avant tout dépôt sur le Drive —, pour la même raison que l'invariant ci-dessus : il franchit la table. **Non rétroactif** : un document référencé avant que son type ne devienne un type d'avenant (§4.17) reste sans parent, rien ne permettant de deviner quel document il complétait. Les avenants d'un même parent se numérotent dans l'ordre de création (`created_at`, `id`) : AV1, AV2…, rang porté par le nom du fichier généré et servi avec chaque document (`rang_avenant`, `services/avenants.py::champs_sortie`). Le rang décidé avant la copie est revérifié au référencement, sous le verrou de ligne du parent : une génération concurrente qui l'a pris entre-temps fait refuser la seconde (`409 avenant_concurrent`, copie mise à la corbeille). **Une seule rupture engagée par document d'origine** (§15.29) : une rupture (CERU, BCRU, RMRU) n'est envoyée ou signée — par `PATCH /documents/{id}/statut` ou à l'import — que si son parent n'en a pas d'autre envoyée ou signée (`409 rupture_deja_engagee`) ; deux brouillons de rupture peuvent coexister (un importé, un généré), un seul s'engage. Invariant **applicatif**, contrôlé sous le verrou de ligne du parent en relisant ses avenants (`services/avenants.py::refuser_seconde_rupture`) : la sorte « rupture » se lit sur `types_document.nature`, qu'un index partiel sur `documents` ne peut pas exprimer. La famille d'un type libre ne change pas non plus en changeant sa cible tant que le type a des liens d'avenant (`409 famille_type_lie`), puisque cela romprait la règle des liens.

### 4.6 `liaisons_compte`

Association `hubspot_user_id ↔ membre ETIC Members` établie par rapprochement automatique dans l'annuaire — sur `hubspot_id` ou sur l'e-mail — ou par liage SSO confirmé (AUTH-04, AUTH-05).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `hubspot_user_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant utilisateur HubSpot issu de la requête signée |
| `membre_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant du membre côté ETIC Members, tel que fourni par le SSO — un membre ↔ un utilisateur HubSpot |
| `methode` | `text` | `NOT NULL`, `CHECK (methode IN ('rapprochement_email','rapprochement_hubspot_id','sso'))` | Mode d'établissement de la liaison : rapprochement automatique sur `hubspot_id` (repris dans l'audit sous `details.critere`), ou liage SSO. `rapprochement_email` n'est jamais écrit (l'e-mail n'est pas un critère, AUTH-04) : le `CHECK` l'admet encore, aucune ligne ne le porte |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Minimisation (NFR-05)** : l'**email n'est ni persisté ni journalisé** — il n'est utilisé que transitoirement lors du rapprochement (AUTH-04). Seul le liage explicite le garde, quelques minutes, dans `jetons_liage` (§4.11) : jamais ici. HubSpot l'ajoute pourtant à chaque appel de la carte (`userEmail` en query string) : le journal d'accès masque les valeurs de query string (`core/logging.py`), si bien qu'il n'apparaît pas non plus dans les journaux du conteneur (§10). Les droits (`eticdocs.manage` / `eticdocs.write` / `eticdocs.read`) ne sont pas non plus stockés : ils sont résolus auprès d'ETIC Members, unique source de vérité.

### 4.7 `evenements_audit`

Journal d'audit des actions sensibles (NFR-04). **Append-only** : jamais de `UPDATE` ni de `DELETE` (garanti au niveau des droits PostgreSQL, §9).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `horodatage` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `acteur_type` | `text` | `NOT NULL`, `CHECK (acteur_type IN ('membre','systeme'))` | |
| `acteur_id` | `text` | `NULL` | `membre_id` de l'acteur ; `NULL` pour une action système |
| `action` | `text` | `NOT NULL` | Vocabulaire applicatif stable (`services/audit.py::ACTIONS_CONNUES`, liste ouverte) : `document.import`, `document.statut`, `document.generation`, `document.export_pdf`, `document.livrable`, `retribution.confirmation`, `acompte.confirmation` (GEN-18 : `type_code`, `actif`, `pourcentage`), `type_client.confirmation` (GEN-14 : `type_code`, `type_client`), `json.edition`, `json.resynchronisation`, `json.correction` (GEN-17 : `type_code`, `listes`, `incoherences` créées, compteurs), `type.modification`, `type.suppression`, `balise.creation`, `balise.modification`, `balise.suppression`, `compte.liage`, `parametre.modification`, `etude.creation`, `etude.alignement_hubspot`, `etude.rattachement`, `etude.suppression`, `incoherence.detection`, `incoherence.levee`, `phasage.depot`, `phasage.analyse`, `phasage.contexte`, `phasage.reverification`, `phasage.repartition`, `phasage.correction` (PHA-06 corrigeable : `listes`, compteurs — le résultat conservé de l'analyse est corrigé), `phasage.application`, `phasage.abandon`, `document.signature_envoi`, `document.signature_annulation`, `document.signature_relance` (Lot 3, SIG-10 : `dossier_id`, `fournisseur`, rôles des signataires — jamais leurs noms ni e-mails), `document.signature_signe` et `document.signature_echec` (acteur `systeme` : `statut`, `motif_fin`, `signe_le`, fichiers déposés) |
| `cible_type` | `text` | `NOT NULL` | Type d'entité visée (`etude`, `document`, `type_document`, `balise`, `liaison_compte`, …) |
| `cible_id` | `text` | `NOT NULL` | Identifiant de la cible, stocké en `text` |
| `details` | `jsonb` | `NULL` | Contexte complémentaire (avant/après, paramètres) |
| `correlation_id` | `text` | `NULL` | Identifiant de corrélation de la requête (NFR-08) |

Pas de FK vers les tables métier : les entrées d'audit **survivent** à la suppression de leur cible.

Balises (§15.15) : `balise.*` vise la balise (`cible_type = 'balise'`) et porte sa clé ; `balise.suppression` nomme les types dont elle est retirée (`details.types_retires`). Le choix des balises d'un type est une `type.modification` (`details.operation = "balises"`, `ajoutees` / `retirees`), comme la place d'un type parmi les avenants (`details.operation = "avenants"`, §4.17). L'import des balises de référence (`services/import_balises.py`, par `scripts/importer_balises.py`) écrit les mêmes entrées que l'admin, par l'acteur système et avec `details.origine = "import"` (comme `"seed"` pour le seed) : une `balise.creation` par balise créée (`cible_id` = la balise ; `cle`, `source`, `format`), une `type.modification` par type dont il change le choix (`operation = "balises"`, `code`, `ajoutees`, `retirees = []` — il ne détache rien —, `remises` : celles des `ajoutees` que l'admin avait retirées de ce type, lues dans ces mêmes entrées). Écarts, refus et types absents ne s'écrivent pas : ils sont dans le rapport du script.

### 4.8 `parametres`

Paramètres applicatifs persistés (ADM-04).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `cle` | `text` | PK | Clé du paramètre |
| `valeur` | `jsonb` | `NOT NULL` | Valeur typée (scalaire ou objet) |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Valeur libre, sauf pour les clés que le code lit** : leur valeur est validée à l'écriture (`services/parametres.py`), un refus répond `422` — accepter une valeur que le traitement ignorerait ensuite laisserait croire à un réglage sans effet. Le seed (`seeds/seed.py`, *create-only*) pose les clés dont le code porte déjà le repli, et n'invente pas les autres :

| Clé | Valeurs admises | Seed | Lu par |
|---|---|---|---|
| `seuil.fraicheur_heures` | nombre d'heures strictement positif (`true` n'en est pas un) | `24` | Seuil au-delà duquel la fraîcheur d'un JSON d'étude est affichée comme périmée (MET-08, HUB-04, ADM-05) ; repli sur 24 h si la clé manque |
| `pourcentage.frais_gestion_defaut` | **pourcentage** du prix total signé, frais compris, de 0 inclus à 100 exclu (`15` = 15 %) | `15` (seed et repli du code) | Frais de gestion appliqués quand ni la carte ni la transaction HubSpot ne fixent le montant (ADM-04, §5.4.4 du cahier, décision §15.8 amendée le 2026-10-04) ; le JSON d'étude en reçoit le **montant** en euros. Sans prix connu, le montant reste vide |
| `pourcentage.eco_participation_defaut` | idem | `3` | Éco-participation, même règle |
| `pourcentage.acompte_defaut` | **pourcentage** du montant total HT de l'étude, frais compris : de 1 à 99 inclus, au centième (`30` = 30 %) — toujours proposé **actif**, il suit la plage unique de l'acompte (`schemas/etude_json/v4.py::POURCENTAGE_ACOMPTE_MINIMUM`, `POURCENTAGE_ACOMPTE_MAXIMUM`, décision du 2026-10-21) ; une valeur hors plage écrite hors API est ignorée au profit de 30 | `30` (seed et repli du code) | Acompte proposé à la génération d'une PC, CE ou BC (ADM-04, GEN-18) — `parametres.pourcentage_acompte_defaut` |
| `duree_recette_intermediaire_semaines` | nombre **entier** de semaines, de 1 à 52 (`true` n'en est pas un) | `1` (seed et repli du code) | Durée de la recette d'un livrable **intermédiaire** (ADM-04, GEN-13, décision du 2026-10-20 ; comptée aussi dans la balise `etude.duree_semaines`) — `parametres.duree_recette_intermediaire_semaines` |
| `duree_recette_finale_semaines` | idem | `2` (seed et repli du code) | Durée de la recette du livrable **final**, rattaché à la dernière phase non optionnelle (ADM-04, GEN-13 ; comptée aussi dans la balise `etude.duree_semaines`) — `parametres.duree_recette_finale_semaines` |
| `delai_validite_proposition_jours` | nombre **entier** de jours, de 1 à 365 | `30` (seed et repli du code) | Délai de validité d'une proposition commerciale depuis sa génération (ADM-04, balise `etude.date_validite_proposition`) — `parametres.delai_validite_proposition_jours` |
| `ia.cle_api` | chaîne de 16 à 500 caractères — **secret** (voir ci-dessous) | *(aucun)* | Clé API du fournisseur d'IA (ADM-04, INT-09) ; absente ou illisible, l'analyse du phasage est refusée explicitement |
| `ia.modele` | identifiant de modèle (lettres, chiffres, `.`, `_`, `-`, sans espace) | `claude-sonnet-5-5` | Modèle du fournisseur d'IA (INT-09) ; repli sur `claude-sonnet-5-5` si la clé manque. Seed *create-only* : une base existante garde sa valeur |
| `ia.effort` | l'un de `low`, `medium`, `high` | `low` (seed et repli du code) | Effort du fournisseur d'IA (ADM-04, `INTEGRATIONS.md` §6.3) — `parametres.effort_ia` |
| `hubspot.propriete_transaction.<nom>` (9 clés : `type_de_contrat`, `total_signe_sans_frais`, `frais_de_gestion`, `eco_participation`, `nombre_de_jeh`, `date_signature`, `date_de_fin`, `charge_de_qualite`, `responsable_ua`) | nom interne de propriété HubSpot (minuscules, chiffres, `_`, lettre en tête), ni propriété standard lue sous son nom, ni nom déjà pris par une autre clé de la catégorie ; **existant sur le portail** | *(aucun)* | Correspondance HubSpot (§15.12 du cahier) : nom sur le portail de la propriété personnalisée de transaction ; repli sur `<nom>`, celui du portail d'ETIC |
| `hubspot.propriete_contact.<nom>` (6 clés : `civilite_contact`, `adresse`, `code_postal`, `date_of_birth`, `nationalite`, `n__de_securite_social`) | idem, propriété de contact | *(aucun)* | Idem, propriétés de contact lues à la génération (GEN-07) |
| `hubspot.type_contrat.ce` / `.cc` / `.bc` | chaîne de 1 à 100 caractères, sans espace en bord, trois valeurs distinctes ; **option de la propriété type de contrat** du portail | *(aucun)* | Valeur de la propriété type de contrat qui désigne CE, CC ou BC ; repli sur le code. Clé en minuscules : la forme des clés l'impose |
| `hubspot.association.<rôle>` (`client`, `intervenant`, `signataire`, `payeur`) | chaîne de 1 à 100 caractères, quatre libellés distincts ; **libellé d'association transaction → contact** du portail | *(aucun)* | Libellé d'association du rôle (MET-03) ; repli sur la table de `services/roles_hubspot.py` |

**Secret d'intégration** (NFR-02, amendement du 2026-09-18) : la valeur d'une clé secrète n'est **jamais** stockée en clair. Elle est rangée sous la forme `{"chiffre": "v1.…", "apercu": "sk-ant…"}` — AES-256-GCM, clé dérivée de `ENCRYPTION_KEY` par HKDF avec un contexte propre aux paramètres (distinct de celui des jetons de `sessions_admin`, §4.10), chiffré **lié à sa clé de paramètre** : recopié sous une autre clé, il ne se déchiffre pas. En **écriture seule** : l'API n'en rend que `{"secret": true, "apercu": "…"}`, le journal d'audit n'en garde ni le clair ni le chiffré (`[REDIGE]`, NFR-04), et le clair ne se relit que par `services/parametres.py::cle_api_ia`, pour l'appel sortant. Une `ENCRYPTION_KEY` changée rend le secret illisible : il se ré-enregistre, il ne se répare pas.

**Correspondance HubSpot** (clés `hubspot.*`) : écrites **uniquement** par `PUT /api/v1/correspondance-hubspot` (`services/correspondance_hubspot.py`), qui vérifie les noms modifiés sur le portail et journalise chaque clé (`parametre.modification`) ; les routes génériques ne les listent pas et refusent de les écrire (`400`). Le préfixe est **réservé** par son module propriétaire (`parametres.reserver_prefixe`, qui écrit par `parametres.definir_reservee`) : `parametres` ne connaît en dur aucun préfixe. Seule exception à la relecture en base : la correspondance est relue au démarrage et tenue en mémoire du processus (un seul worker), remplacée après le commit de chaque écriture — le client HubSpot qui la lit n'a pas de session. Une valeur non admise écrite hors de l'API est ignorée (repli sur le défaut) ; deux noms identiques dans une catégorie font retomber toute la catégorie sur ses défauts.

Toute autre clé reste libre (« extensible au fil du développement », ADM-04). La création passe par `POST /api/v1/parametres` (`409` si la clé existe), la modification par `PUT /api/v1/parametres/{cle}`.

### 4.9 `incoherences`

Écarts constatés entre une étude et sa transaction HubSpot (§5.1.1 du cahier), y compris ceux que crée une correction libre du JSON d'étude (MET-17). Une ligne par **épisode** : ouverte à la détection, `levee_at` renseigné quand la cause disparaît. Une ligne levée n'est jamais rouverte — une nouvelle détection ouvre un nouvel épisode. La correction se fait dans HubSpot — quand HubSpot est déjà juste, l'étude peut en outre être alignée sur sa transaction ou rattachée à une autre (§5.1.1 du cahier), ce qui lève l'épisode. `json_divergent` et `phasage_incoherent` sont **portées par la donnée** : elles sont recalculées à chaque édition du JSON et à chaque resynchronisation, et se lèvent dès que la valeur cesse de diverger. `phasage_incoherent` cite dans `details.controles` les contrôles en échec (`services/coherence_json.py::controles_phasage_en_echec`) : `intervenant_non_associe`, `total_jeh`, `repartition_jeh_phase` (somme des JEH des intervenants d'une phase différente des JEH de la phase, ou intervenant cité deux fois — contrôle interne au JSON, sans contrepartie HubSpot) et `prix_total`. Ouverte **seule**, elle ne refuse pas les actions de phasage (exception à MET-10 du 2026-10-04, `services/synchronisation_action.py::ACTIONS_TOLERANTES`) ni les fenêtres de la génération (aperçu, correction, acompte ; GEN-17), mais toujours la génération, la rétribution et l'import. Ses contrôles de totaux ne portent que sur les phases **facturées** (`totaux.prix_total`, `totaux.nb_jeh_factures` ; GEN-16). `livrables_a_rattacher`, portée par la donnée comme les deux précédentes, cite dans `details.controles` `livrable_sans_phase` — un livrable sans phase, ou citant un numéro qu'aucune phase ne porte, nommé dans `details.valeurs` par sa position et son nom ; vérifiée seulement quand le JSON a des phases — et `livrable_pvfr_orphelin` (MET-20) — un document de livrable dont le `livrable_id` n'est plus dans le JSON, nommé dans `details.valeurs` par son identifiant et son nom de fichier ; vérifié à chaque écriture du JSON et au rattachement d'un document à un autre livrable (`etudes_json.synchroniser_livrables`). C'est la seule nature **non bloquante** (`ACTIONS_TOLERANTES` : toutes les actions) : elle ne refuse aucune action de MET-10, et la carte garde ses écritures.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `nature` | `text` | `NOT NULL`, `CHECK (nature IN ('identifiant_en_double','numero_divergent','type_contradictoire','transaction_introuvable','json_divergent','phasage_incoherent','livrables_a_rattacher'))` | Identifiant déjà pris par l'étude d'une autre transaction ; transaction renommée (MET-15) ; type de contrat contradictoire ; transaction supprimée ou fusionnée dans HubSpot ; JSON d'étude corrigé par un administrateur qui ne correspond plus à la transaction, et blocs de provenance phasage en échec sur les contrôles de cohérence (MET-17) — dont les contrôles internes `livrable_sans_phase` et `element_client_sans_phase` (GEN-16, `details.controles` est libre) ; document de livrable dont le livrable a quitté le JSON, `livrable_pvfr_orphelin` (MET-20) |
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
| `jeton_acces_chiffre` | `text` | `NOT NULL` | Jeton d'accès, AES-256-GCM (clé dérivée de `ENCRYPTION_KEY`, `cle_hash` authentifié) |
| `jeton_rafraichissement_chiffre` | `text` | `NOT NULL` | Jeton de rafraîchissement, même chiffrement — toujours émis par ETIC Members |
| `acces_expire_at` | `timestamptz` | `NOT NULL` | Échéance du jeton d'accès — déclenche le rafraîchissement proactif |
| `expire_at` | `timestamptz` | `NOT NULL` | Fin absolue de la session (12 h au plus), jamais prolongée |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Dernier rafraîchissement |

Cycle de vie : ligne créée au callback SSO, jetons remplacés à chaque rafraîchissement, ligne supprimée à la déconnexion, à un rafraîchissement refusé, ou purgée à la connexion suivante d'un utilisateur une fois `expire_at` passé. **Minimisation (NFR-05)** : ni e-mail, ni nom, ni permission. Les jetons sont chiffrés parce que la base est sauvegardée par un service tiers (§1) et qu'un jeton de rafraîchissement vaut 30 jours côté ETIC Members.

### 4.11 `jetons_liage`

Liage de compte demandé depuis la carte HubSpot, de l'émission du lien à sa confirmation (AUTH-05, `ARCHITECTURE.md` §5.2). Remplace le registre des jetons consommés que l'API gardait en mémoire de processus — perdu à chaque redémarrage, propre à chaque worker.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Seule référence portée par le cookie de session pendant le liage |
| `nonce_hash` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) du jeton porté par le lien — un aléa de 256 bits (`auth/jeton_usage_unique.py`), jamais stocké lui-même |
| `hubspot_user_id` | `text` | `NOT NULL` | Identifiant utilisateur HubSpot issu de la requête **signée** de la carte refusée pour liaison manquante (`account_link_required`) |
| `email_hubspot` | `text` | `NULL` | E-mail HubSpot de la même requête (`userEmail`, couvert par la signature), affiché sur la page de confirmation ; `NULL` si HubSpot ne l'a pas transmis — la page affiche alors l'identifiant seul |
| `expire_at` | `timestamptz` | `NOT NULL` | Échéance de la ligne : celle du lien (5 min après l'émission) tant qu'il n'a pas été ouvert, puis celle du liage en attente (10 min après l'ouverture) |
| `consomme_at` | `timestamptz` | `NULL` | Ouverture du lien par `/auth/login?liage=…` ; `NULL` tant qu'il n'a pas servi |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Cycle de vie : ligne créée par la garde de la carte, avec le refus `account_link_required` qui porte le lien (`details.url_liage`) ; **réclamée** par `/auth/login` au moyen d'un `UPDATE … WHERE consomme_at IS NULL AND expire_at > now()` conditionnel — la base n'accorde la réclamation qu'une fois, quel que soit le nombre de workers, et un redémarrage n'oublie rien ; **supprimée** à la confirmation (« Lier »), à l'annulation, à un retour SSO en échec, à une confirmation refusée ou à une nouvelle connexion dans le même navigateur. Les lignes échues sont purgées au début de chaque écriture sur la table — aucune tâche planifiée.

**Minimisation (NFR-05)** : l'e-mail HubSpot ne quitte pas cette table — ni dans le lien (qui ne porte que le jeton), ni dans le cookie (qui ne porte que `id`), ni dans un journal — et disparaît avec la ligne, au plus tard à son échéance suivie d'une écriture.

### 4.12 `empreintes_requetes_carte`

Anti-rejeu des actions non idempotentes de la carte HubSpot (NFR-09, `ARCHITECTURE.md` §5.2). Une requête signée par HubSpot reste valable cinq minutes (fenêtre de la signature v3) : dans le socle, la rejouer ne faisait que refaire converger l'étude vers ce que porte HubSpot. Les actions du Lot 2 — génération d'un document, dépôt et application d'un phasage, confirmation d'une rétribution — ne convergent pas : cette table les rend consommables **une fois**.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `empreinte` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) de la signature v3 de la requête — jamais la signature. Celle-ci étant déjà le HMAC de la méthode, de l'URI, du corps et de l'horodatage, son empreinte désigne une requête signée et une seule, sans rien en restituer |
| `expire_at` | `timestamptz` | `NOT NULL` | Horodatage **signé** de la requête + 10 min, deux fois la tolérance de la signature : au-delà de 5 min, la vérification de signature rejette déjà la requête d'elle-même ; les 5 min de plus couvrent la garde, qui s'exécute entre la vérification de signature et la consignation de l'empreinte |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Cycle de vie : ligne insérée — **dans sa propre transaction** — par la garde d'action de la carte (`auth/deps.py::get_principal_carte_action`), après vérification de la signature et avant tout traitement métier ; une seconde présentation de la même requête bute sur `uq_empreintes_requetes_carte_empreinte` et reçoit `401` sans avoir rien déclenché. **C'est l'`INSERT` qui tranche**, jamais une lecture suivie d'une écriture : deux requêtes identiques arrivant en même temps sur deux workers se départagent dessus, et un redémarrage n'oublie rien — même principe que `jetons_liage` (§4.11) et que les codes SSO d'ETIC Members. Les lignes échues sont purgées au début de chaque écriture sur la table, c'est-à-dire à chaque action de la carte : aucune tâche planifiée, et la table ne contient jamais plus de quelques minutes d'actions. Les **lectures** de la carte (`GET /carte/contexte`, la requête la plus fréquente) n'écrivent rien ici : rejouer une lecture ne produit rien de plus qu'elle-même.

**Minimisation (NFR-05)** : aucune donnée personnelle, aucune identité HubSpot, ni chemin ni corps de requête — une empreinte et une échéance. Rien dans cette table ne désigne un utilisateur ni ne se rejoue.

### 4.13 *(numéro non attribué)*

Aucune table : le numéro est libre, et les renvois du code à §4.14 et §4.15 restent stables.

### 4.14 `analyses_phasage`

Analyse du phasage technique d'une étude, du dépôt du PDF à son application (§5.6 du cahier, PHA-01 à PHA-07). État **persisté** : la carte et l'admin suivent l'analyse en relisant cette ligne, jamais en attendant le fournisseur d'IA (PHA-03, NFR-10).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Repris dans le bloc `phasage` du JSON d'étude à l'application (§5.4.1) |
| `etude_id` | `bigint` | `NOT NULL`, FK → `etudes(id)` `ON DELETE CASCADE` | |
| `drive_file_id` | `text` | `NOT NULL` | PDF déposé dans le dossier Drive de l'étude (PHA-01) — la source analysée, que l'admin et la carte ouvrent par son lien. Le phasage n'est **pas un document d'étude** (§15.11 du cahier) : aucune ligne `documents` |
| `etat` | `text` | `NOT NULL`, `CHECK` | `en_cours`, `incomplete`, `en_attente`, `prete`, `appliquee`, `abandonnee`, `echouee` (PHA-03) |
| `resultat` | `jsonb` | `NULL` | Résultat d'extraction conservé, conforme à `schemas/extraction_phasage.ExtractionPhasage` (PHA-02). C'est lui que « revérifier » recontrôle sans nouvel appel et que « compléter » renvoie au fournisseur (PHA-05). Une correction de l'aperçu (PHA-06, GEN-17) le **remplace** par le résultat corrigé — journalisée `phasage.correction` ; le résultat brut du fournisseur n'est alors plus conservé |
| `complement` | `jsonb` | `NULL` | Complément du dernier contrôle (PHA-04, amendé le 2026-10-05) : `{"prix_jeh": …, "intervenants": [<identifiants « Intervenant.e »>], "repartition": [[{"hubspot_contact_id", "nb_jeh"}], …] \| null}`. Conservé pour que l'aperçu (PHA-06) et la saisie de la répartition se construisent sans rappeler HubSpot. `NULL` tant qu'aucun contrôle n'a eu lieu |
| `repartition` | `jsonb` | `NULL` | Répartition des JEH saisie quand la transaction a plusieurs intervenants (PHA-05) : une liste par phase de `{"hubspot_contact_id", "nb_jeh"}`. Saisie humaine, elle survit aux contrôles qui la jugent |
| `ecarts` | `jsonb` | `NOT NULL` | Écarts avec la transaction au dernier contrôle (PHA-04) : `[{"ecart": …, "valeurs": {"etic_docs": …, "hubspot": …}}]`. Vide quand le résultat concorde. Pour `prix_jeh_indetermine`, `hubspot` liste depuis le 2026-10-19 les propriétés de la transaction à renseigner (`["nombre_de_jeh", …]`) ; plus ancien, il vaut `null` et la consigne les cite toutes deux |
| `contextes` | `jsonb` | `NOT NULL` | Contextes complémentaires rédigés par les utilisateurs — au dépôt (PHA-01, depuis le 2026-10-28, écrit à la création de la ligne) puis par « compléter » (PHA-05) —, dans l'ordre : `[{"texte": …, "membre_id": …, "ajoute_le": …}]` |
| `erreur` | `jsonb` | `NULL` | Ce qui bloque, quand quelque chose bloque : `{"code": …, "message": …}`, message déjà rédigé pour l'utilisateur (NFR-06) |
| `nom_fichier` | `text` | `NOT NULL` | Nom du PDF analysé, tel que déposé : texte du lien affiché, recopié dans le bloc `phasage` du JSON à l'application |
| `membre_id` | `text` | `NOT NULL` | Membre à l'origine du dépôt (`membre_id` d'ETIC Members, jamais un nom — NFR-05) |
| `modele` | `text` | `NULL` | Modèle réellement servi au dernier appel au fournisseur (PHA-07) |
| `nb_appels_ia` | `integer` | `NOT NULL` | Nombre d'appels au fournisseur pour cette analyse |
| `consommation_entree` | `integer` | `NOT NULL` | Cumul, tous appels confondus (PHA-07) |
| `consommation_sortie` | `integer` | `NOT NULL` | Idem |
| `analyse_lancee_le` | `timestamptz` | `NULL` | Début de la dernière analyse : entrée dans le dépôt ou dans « compléter » (NFR-10) |
| `analyse_terminee_le` | `timestamptz` | `NULL` | Instant où la dernière analyse a rendu son résultat (passage de `en_cours` à `incomplete`, `en_attente` ou `prete`) ; `NULL` pendant l'analyse, et si elle a échoué ou été abandonnée avant. L'écart avec `analyse_lancee_le` est la durée affichée (`duree_analyse_s`) |
| `applique_le` | `timestamptz` | `NULL` | Instant de l'application confirmée (PHA-06) |
| `created_at` / `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Une seule analyse ouverte par étude** (PHA-03), et c'est la base qui le tient : l'index unique **partiel** `uq_analyses_phasage_ouverte` sur `etude_id`, restreint aux états ouverts (`en_cours`, `incomplete`, `en_attente`, `prete`). Un index partiel plutôt qu'une contrainte d'unicité : les états terminaux doivent pouvoir s'accumuler sans limite, les analyses closes étant conservées pour la traçabilité (§9.4 du cahier, PHA-07). Deux dépôts simultanés se départagent dessus, quel que soit le nombre de workers.

**Redémarrage** : au `lifespan`, toute analyse restée `en_cours` passe à `echouee` — sa tâche de fond vivait dans un processus qui n'existe plus (PHA-03, NFR-06). C'est le seul état qui ne survit pas à un redémarrage, et l'étude n'en reste pas bloquée.

Les listes et les compteurs sont `NOT NULL` **sans valeur par défaut côté base** : c'est le modèle qui les pose (`default=list`, `default=0`). Un défaut serveur que le modèle ne déclarerait pas ferait dériver `alembic check` sans rien apporter — rien n'insère dans cette table hors de l'ORM.

**Le PDF n'est pas ici** : il vit sur le Drive (INT-04), désigné par `drive_file_id`. « Compléter » le relit à ce moment-là plutôt que de garder plusieurs mégaoctets en base pour un usage qui n'aura peut-être jamais lieu.

**Minimisation (NFR-05)** : aucun nom de personne. Le résultat d'extraction ne nomme personne (amendement du 2026-10-05 : les intervenants ne sont plus lus dans le PDF), et le complément comme la répartition ne portent que des identifiants de contact.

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

Cycle de vie : ligne créée — **dans sa propre transaction** — par `POST /carte/phasage/lien-depot`, sur requête signée d'un `eticdocs.write` ; **réclamée** par `POST /phasage/depot` au moyen d'un `UPDATE … WHERE consomme_at IS NULL AND expire_at > now()` conditionnel. C'est la ligne qui fixe l'étude : la page de dépôt n'en désigne aucune. Le lien voyage dans le **fragment** de l'URL (`/phasage/depot#jeton=…`), jamais envoyé au serveur ni journalisé. Le lien est **brûlé dès qu'il est présenté**, avant que le dépôt ne commence : un dépôt ensuite refusé ne le rend pas, et l'utilisateur en redemande un depuis la carte. Les lignes échues sont purgées au début de chaque écriture sur la table — aucune tâche planifiée.

**Minimisation (NFR-05)** : ni e-mail, ni nom. La page de dépôt n'affiche aucune identité et ne sert qu'à recevoir un fichier.

### 4.16 `alembic_version`

Table technique gérée par Alembic (révision courante). Jamais modifiée manuellement.

### 4.17 `types_document_avenants`

Quel type d'avenant complète quel type (cahier §5.3, décision §15.14). C'est le **lien**, et non la famille, qui fait d'un type un type d'avenant : CEAV, CCAV et BCAV restent `contractuel`, RMAV `intervenant`. Configurable par l'admin depuis l'un ou l'autre type du lien, avec `types_document.accepte_avenants` (§4.3) : `PUT /api/v1/types-document/{id}/avenants` règle en une fois si le type reçoit des avenants, lesquels, ou ce qu'il complète s'il en est un ; journalisé en `type.modification` (`details.operation = "avenants"`).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `type_avenant_id` | `bigint` | PK, FK → `types_document(id)` `ON DELETE CASCADE` | Le type d'avenant (CEAV, RMAV…) |
| `type_parent_id` | `bigint` | PK, FK → `types_document(id)` `ON DELETE CASCADE`, indexé ; `CHECK (type_avenant_id <> type_parent_id)` | Le type qu'il complète (CE, CC, BC ; RM) |

Clé primaire composite `(type_avenant_id, type_parent_id)`. `CASCADE` des deux côtés : un type supprimé emporte ses liens. Règles applicatives (`services/avenants.py::configurer_avenants`), qui portent sur plusieurs lignes : un type n'est pas à la fois avenant et parent (un avenant complète le document d'origine) ; un parent **reçoit des avenants** (`accepte_avenants`), un type d'avenant n'en reçoit pas ; un avenant qui a l'intervenant pour cible ne complète qu'un type de même cible, dont il reprend l'intervenant, et inversement ; un lien employé par un document rattaché ne se retire pas.

**Liens de départ** des types de référence (cahier MET-04 amendée) — CEAV et CERU → CE, CCAV → CC, BCAV, BCRE et BCRU → BC, RMAV et RMRU → RM — posés par le seed (§7) quand l'un des deux types vient d'être créé : un lien que l'admin a retiré n'est pas recréé. Un lien désigne les types par leur identifiant : il suit un type renommé.

### 4.18 `types_document_balises`

Quelles balises un type de document emploie (cahier §8.3, décision §15.15) : les balises que ses documents remplissent, choisies dans le référentiel (§4.4). Configurable par l'admin (`PUT /api/v1/types-document/{id}/balises`, remplacement intégral de la sélection), journalisé en `type.modification` (`details.operation = "balises"`).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `type_document_id` | `bigint` | PK, FK → `types_document(id)` `ON DELETE CASCADE` | Le type qui emploie la balise |
| `balise_id` | `bigint` | PK, FK → `balises(id)` `ON DELETE CASCADE`, indexé | La balise employée |

Clé primaire composite `(type_document_id, balise_id)`. `CASCADE` des deux côtés : un type supprimé emporte ses rattachements, et une balise supprimée est retirée des types qui l'employaient — l'admin les nomme avant de confirmer, et l'entrée `balise.suppression` les garde (§4.7). L'index sur `balise_id` sert « quels types emploient cette balise ? », lu à chaque liste du référentiel ; la clé primaire, qui commence par le type, ne le couvre pas. Règle applicative (`services/types_document.py::remplacer_balises`) : une balise qui désigne l'intervenant ne se rattache qu'à un type qui a l'intervenant pour cible (§4.3 ; `422`, type `balises_hors_famille`). Les balises d'un type valent pour tous ses templates, le sien comme ceux de ses types de contrat (§4.19).

### 4.19 `types_document_templates`

Template **propre à un type de contrat d'étude** (CE, CC ou BC, cahier §5.1.1) qu'un type, de référence ou libre, porte en plus de son template (cahier MET-04 amendée, « Template selon le contrat » ; ADM-03 ; `0027`). À la génération, le template du type de contrat de l'étude (`etudes.type_contrat`) est retenu s'il existe, sinon celui du type (`types_document.template_drive_file_id`) — `services/types_document.py::template_pour`. Le commercial n'a rien à choisir : le type de contrat ne fait que choisir le template. Un type est proposé à la génération d'une étude si l'un ou l'autre s'applique.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `type_document_id` | `bigint` | PK, FK → `types_document(id)` `ON DELETE CASCADE` | Le type |
| `type_contrat` | `text` | PK, `CHECK (type_contrat IN ('CE','CC','BC'))` (`ck_types_document_templates_type_contrat`) | Le type de contrat d'étude pour lequel ce template est retenu |
| `template_drive_file_id` | `text` | `NOT NULL`, `CHECK (template_drive_file_id <> '')` | Fichier template dans `ETIC Docs/Templates`, vérifié dans Drive comme celui du type (ADM-03) ; refusé pour un type non générable |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

Clé primaire composite `(type_document_id, type_contrat)` : un template par type et par contrat ; pas de ligne, pas de template propre. `CASCADE` : un type supprimé emporte ses lignes, les fichiers restent sur le Drive. Écrit par `PATCH /api/v1/types-document/{id}` (`templates_contrat`, `null` retire), journalisé en `type.modification` comme le template du type (`details.champs_modifies` : `templates_contrat.BC`, sans identifiant Drive). La page du type confronte les balises à chacun de ses templates (`GET …/balises-template?type_contrat=BC`).

### 4.20 `dossiers_signature`

Envoi d'un document en **signature électronique** (Lot 3, cahier §3.4 ; décisions de Lino du 2026-10-29), du dépôt de la demande chez le fournisseur à sa fin (`0038`). Une ligne par demande : un document refusé, revenu en brouillon puis renvoyé, en compte plusieurs.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Identifiant transmis au fournisseur pour rendre la création idempotente |
| `document_id` | `bigint` | `NOT NULL`, FK → `documents(id)` `ON DELETE CASCADE`, indexé | Le document envoyé. Un dossier clos part avec lui, y compris dans le `DELETE` unique de la suppression d'une étude (`services/suppression_etude.py`) ; une étude dont un document a un dossier **ouvert** ne se supprime pas (`409 signature_en_cours`) |
| `fournisseur` | `text` | `NOT NULL` | Fournisseur qui porte la demande (`liveconsent`, `factice` en développement) |
| `dossier_externe_id` | `text` | `NULL`, `CHECK (dossier_externe_id IS NULL OR dossier_externe_id <> '')`, `UNIQUE (fournisseur, dossier_externe_id)` | Identifiant de la demande chez le fournisseur ; `NULL` tant qu'il n'a pas répondu. Le rappel et le balayage retrouvent le dossier par lui. Un dossier ouvert encore `NULL` au-delà de `DELAI_REPRISE_ENVOI` (10 min après `envoye_le`) est un **envoi interrompu** : le balayage ou l'annulation le cherchent chez le fournisseur par leur référence (`id` du dossier) — trouvé, l'identifiant est posé ; absent, le dossier est clos `annule` |
| `statut` | `text` | `NOT NULL`, `CHECK (statut IN ('brouillon','envoye','signe','refuse','expire','annule'))` | Statut chez le fournisseur — les valeurs de `integrations/signature/base.py::StatutSignature`, lues par le modèle, recopiées par la migration. `envoye` : dossier **ouvert** ; `signe`, `refuse`, `expire`, `annule` : clos |
| `suivi` | `jsonb` | `NOT NULL` | Suivi par signataire, dans l'ordre d'envoi (le président d'ETIC, puis la contrepartie) : `[{"ordre", "role", "statut", "horodatage"}]`, `role` parmi `president`, `signataire`, `intervenant` (`ROLES_SIGNATAIRE` ; un signataire que le fournisseur rend sans rôle connu prend celui de son ordre, ou n'est pas enregistré). **Aucune donnée de contact** (MET-18) |
| `jeton_retour_empreinte` | `text` | `NOT NULL`, `UNIQUE` | SHA-256 (hex) du jeton porté par l'adresse de rappel donnée au fournisseur — jamais le jeton lui-même, comme `jetons_depot.nonce_hash` |
| `envoye_par` | `text` | `NOT NULL` | Membre qui a envoyé le document (`membre_id` d'ETIC Members, jamais un nom — NFR-05) |
| `envoye_le` | `timestamptz` | `NOT NULL` | Instant de l'envoi au fournisseur |
| `termine_le` | `timestamptz` | `NULL`, `CHECK ((statut IN ('signe','refuse','expire','annule')) = (termine_le IS NOT NULL))` (`ck_dossiers_signature_termine_le`) | Instant où ETIC Docs a constaté la fin du dossier ; renseigné exactement pour un dossier clos |
| `motif_fin` | `text` | `NULL` | Motif d'un refus, d'une expiration ou d'une annulation, rédigé pour l'utilisateur, affiché et journalisé |
| `pdf_signe_drive_file_id` | `text` | `NULL` | PDF signé, déposé sur le Drive à côté du document (INT-04) |
| `certificat_drive_file_id` | `text` | `NULL` | Certificat de preuve du fournisseur, déposé à côté |
| `created_at` / `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Un dossier ouvert par document**, tenu par la base : l'index unique **partiel** `uq_dossiers_signature_ouvert` sur `document_id`, restreint à `statut = 'envoye'`. Deux envois simultanés du même document se départagent dessus ; les dossiers clos s'accumulent, pour l'historique des envois. Le dossier est créé directement `envoye`, avant l'appel au fournisseur : c'est ce qui lui fait jouer ce rôle.

**Garde-fous applicatifs** (`services/documents.py::document_en_signature`) : tant qu'un dossier est ouvert, le statut du document ne change pas à la main (`PATCH /documents/{id}/statut`, `409 signature_en_cours`) — il suit la machine à états de la signature (§6) —, et aucun document de **la même cible** (mêmes étude, type, intervenant, livrable et document d'origine, GEN-06) ne se génère (`409 signature_en_cours`, avant la copie) : un dossier refusé ramène son document en brouillon, qui heurterait sinon `uq_documents_brouillon_genere` (§4.5).

**Minimisation (NFR-05, MET-18)** : ni nom, ni e-mail, ni téléphone de signataire. Les coordonnées du président et de la contrepartie sont lues au moment de l'envoi (annuaire ETIC Members, HubSpot) et transmises au fournisseur seulement ; le suivi ne garde que l'ordre et le rôle métier de chacun.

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
| `jetons_liage` | `uq_jetons_liage_nonce_hash` | unique B-tree | Réclamation du lien de liage à `/auth/login` — usage unique |
| `jetons_liage` | `ix_jetons_liage_expire_at` | B-tree | Purge des liages échus |
| `empreintes_requetes_carte` | `uq_empreintes_requetes_carte_empreinte` | unique B-tree | Anti-rejeu des actions de la carte — c'est cette contrainte qui tranche entre deux requêtes identiques (NFR-09) |
| `empreintes_requetes_carte` | `ix_empreintes_requetes_carte_expire_at` | B-tree | Purge des empreintes périmées |
| `analyses_phasage` | `uq_analyses_phasage_ouverte` | unique B-tree **partiel** (`WHERE etat IN ('en_cours','incomplete','en_attente','prete')`) | Une seule analyse **ouverte** par étude (PHA-03) — c'est cette contrainte qui tranche entre deux dépôts simultanés |
| `analyses_phasage` | `ix_analyses_phasage_etude_id` | B-tree | Analyses d'une étude, ouvertes comme closes (suivi, traçabilité) |
| `documents` | `uq_documents_brouillon_genere` | unique B-tree **partiel** sur expressions (`etude_id`, `type_document_id`, `coalesce` de la cible ; `WHERE statut = 'brouillon' AND origine = 'genere'`, `0035`) | Un brouillon généré par cible (GEN-06) — c'est cette contrainte qui tranche entre deux premières générations simultanées (§4.5) |
| `jetons_depot` | `uq_jetons_depot_nonce_hash` | unique B-tree | Réclamation du lien de dépôt — usage unique (AUTH-09) |
| `jetons_depot` | `ix_jetons_depot_etude_id` | B-tree | Liens d'une étude ; purge à la suppression d'une étude |
| `jetons_depot` | `ix_jetons_depot_expire_at` | B-tree | Purge des liens échus |
| `dossiers_signature` | `uq_dossiers_signature_ouvert` | unique B-tree **partiel** (`WHERE statut = 'envoye'`) | Un seul dossier de signature **ouvert** par document — c'est cette contrainte qui tranche entre deux envois simultanés (§4.20) |
| `dossiers_signature` | `ix_dossiers_signature_document_id` | B-tree | Dossiers d'un document, ouverts comme clos ; garde-fous du statut et de la génération |
| `dossiers_signature` | `uq_dossiers_signature_jeton_retour_empreinte` | unique B-tree | Rappel du fournisseur : le dossier retrouvé par l'empreinte de son jeton |
| `dossiers_signature` | `uq_dossiers_signature_fournisseur_dossier_externe_id` | unique B-tree composite | Un identifiant du fournisseur ne désigne qu'un dossier |

Les dates du JSON d'étude sont stockées au format ISO 8601 (`AAAA-MM-JJ`) : l'ordre lexicographique des expressions indexées coïncide avec l'ordre chronologique, ce qui rend les filtres par plage efficaces sans colonne dédiée.

**Expression indexée, requête identique.** PostgreSQL n'utilise un index d'expression que si la requête porte exactement la même expression : `services/etudes.py` écrit `payload -> 'dates' ->> 'signature'` en littéraux SQL, pas en paramètres liés. La suite de tests exécute cette expression telle quelle sur SQLite, qui ne connaît les opérateurs `->` / `->>` qu'à partir de la **version 3.38** : les tests exigent donc SQLite ≥ 3.38. Seul le filtre intervenant a un équivalent propre à SQLite (`json_each`), `@>` n'y existant pas.

**Noms des intervenants.** Le filtre intervenant porte sur un identifiant de contact ; pour qu'un membre choisisse un nom, `GET /api/v1/etudes/intervenants` liste les identifiants cités par les JSON d'étude et lit leurs `firstname` / `lastname` **en direct dans HubSpot**, à chaque appel. Ces noms ne sont **jamais stockés** (§10) ; HubSpot indisponible, la liste est servie sans eux.

## 6. Machine à états des statuts de document

Valeurs autorisées par le `CHECK` de `documents.statut` : `brouillon`, `envoye`, `signe` (DATA-03, INT-06).

```
brouillon ──► envoye ──► signe              voie manuelle (TRANSITIONS)
brouillon ──► envoye ──► signe | brouillon  voie de la signature électronique (TRANSITIONS_SIGNATURE)
```

- Les **transitions** sont contrôlées par la machine à états **applicative** (`services/statuts_document.py`) : toute transition non listée est rejetée (DATA-03). La base garantit le domaine de valeurs ; l'application garantit les transitions.
- **Deux voies, deux tables.** À la main (`PATCH /documents/{id}/statut`, `verifier_transition`) : `brouillon → envoye → signe`, sans retour arrière. Par la signature électronique (Lot 3) : l'envoi fait passer le brouillon à `envoye` ; le document envoyé passe à `signe` quand le fournisseur le dit, ou revient en `brouillon` sur un refus, une expiration ou une annulation (§4.20) — retour réservé à cette voie. Les deux voies écrivent par la même fonction (`appliquer(…, voie=)`), mise à jour conditionnelle sur le statut lu. Tant qu'un dossier de signature est ouvert, la voie manuelle est fermée au document (`409 signature_en_cours`, aucune transition proposée).
- Tout changement de statut est journalisé dans `evenements_audit` (`action = document.statut`, NFR-04).
- Le passage à `signe` pose `documents.signe_le` (§4.5), que le `CHECK` `ck_documents_signe_le` lie au statut : la **date réelle** du fournisseur de signature, date civile à Paris de son horodatage, par la voie automatique ; la **date présumée** du jour (cahier §15.16) par la voie manuelle et à l'import.
- **Extension** : l'ajout d'une valeur (DATA-03 : statuts extensibles) se fait par migration du `CHECK` et mise à jour de la machine à états, sans refonte. La décision §15.3 du cahier n'en ajoute pas : le statut d'un document importé est choisi parmi les valeurs existantes.

## 7. Données d'initialisation (seed)

Le seed (`seeds/seed.py`, joué au démarrage du conteneur après `alembic upgrade head`, sous le verrou de `docker-entrypoint.py`, *create-only*) pose deux choses, et rien d'autre :

- les **paramètres** dont le code porte le repli (§4.8) ;
- les seize **types de référence** (cahier MET-04 amendée, §15.13 révisée, §15.19, §15.27 ; `semer_types_reference`), un par nature de `core/natures.py` : PC, NDA, CE, CC, BC, CEAV, CCAV, BCAV, CERU, BCRE, BCRU, PVFR, PVF, RM, RMAV, RMRU — code, libellé par défaut, famille, rôle destinataire, `accepte_avenants` (CE, CC, BC, RM) et `nature`, **sans template ni balise**, que l'admin associe ensuite. Avec eux, les **liens d'avenant de départ** (§4.17), posés seulement pour un lien dont l'un des deux types vient d'être créé.

*Create-only* : un type de référence existant n'est jamais réécrit — libellé, destinataire, archivage, templates et liens réglés dans l'admin survivent aux redéploiements, et un lien de départ retiré n'est pas recréé. Un type de référence effacé hors de l'application est recréé au démarrage suivant, avec ses liens. Un **type libre qui porte déjà le code d'une nature** (base de développement d'avant `0027`) est **adopté** : il prend la nature et la famille de sa nature, garde le reste — liens et `accepte_avenants` compris ; un lien de départ vers lui n'est posé que si les règles de §4.17 l'admettent (il reçoit des avenants). La sortie du seed nomme ce qu'il a créé ou adopté ; il n'écrit rien au journal d'audit, comme pour les paramètres.

Les **types libres** — les factures (FA, FI, FS, produites par Pennylane, §3.3 du cahier), ou tout autre type — ne sont pas semés : l'admin les crée. **Aucune balise non plus** (décision du 2026-10-06, cahier §15.15) : chaque Junior-Entreprise paramètre les siennes, contre son propre portail HubSpot. Celles des templates d'ETIC sont listées dans `seeds/balises_reference.json` et s'importent **à la demande**, jamais au démarrage (`scripts/importer_balises.py`, `EXPLOITATION.md` § « Importer les balises de référence ») : balises absentes créées, rattachements manquants ajoutés, rien de modifié ni de détaché.

## 8. Migrations Alembic

- **Une seule tête** de révision ; toute divergence est fusionnée avant merge.
- **Schéma de départ** : `0026_schema_de_depart.py` (révision `0026`, sans parent) remplace depuis le 2026-10-27 les migrations `0001` à `0026`, dont il reproduit le schéma à l'identique ; `0027` et les suivantes s'y raccrochent. Les numéros antérieurs cités dans ce document sont historiques (voir l'historique, entrée du 2026-10-27). Une base restée à une révision antérieure à `0026` (aucune n'est en service) ne se migre plus : `alembic upgrade` y échoue sur une révision introuvable ; la recréer vide.
- **Les modèles font foi pour le schéma** : le job 5 de la CI compare à la tête, aux métadonnées SQLAlchemy et dans les deux sens, les tables, chaque colonne et sa nullabilité, chaque contrainte (nom et sorte), le `ON DELETE` de chaque clé étrangère et chaque index ; seuls les trois index en SQL brut de §5 sont listés à part (`.github/scripts/migrations_postgres.py`). Une migration qui fait diverger la base des modèles échoue là, et non en production. Types et valeurs par défaut des colonnes ne sont pas comparés.
- Une migration **déjà jouée en production** ne se réécrit que pour cesser de produire un effet sur une base neuve, jamais pour en changer un sur une base existante : `0002` et `0011` ne sèment plus de types depuis le 2026-10-05 (§7).
- Les migrations générées par autogénération sont **relues et ajustées à la main** (les index d'expression et les migrations de données ne sont pas autogénérés).
- Chaque migration est **réversible** (`downgrade` implémenté) sauf impossibilité documentée dans la migration.
- Les **index exigés par DATA-02** figurent explicitement dans les migrations (critère d'acceptation).
- Convention de nommage des contraintes déclarée dans les métadonnées SQLAlchemy (§2) — les noms sont stables et prévisibles.
- Toute migration modifiant le schéma met à jour **ce document dans le même commit** (tables, ERD, index).
- Une **règle métier resserrée** sur des données déjà écrites les met en conformité par une **migration de données**, une fois, plutôt que de tolérer l'ancien état dans le code (règle du dépôt : pas de code de compatibilité). La règle y est recopiée, pas importée : la migration est un instantané. Ce fut le cas de `0018` : template détaché des types non générables (facture, `PT`), dont le refus à l'enregistrement devient inconditionnel ; `downgrade` sans restauration. Puis de `0021` : le phasage technique sort des documents (§15.11 du cahier) — identifiant Drive recopié sur `analyses_phasage`, documents et type `PT` supprimés, sans rien exiger de leur présence ; `downgrade` qui recrée un document par fichier encore analysé, orphelins perdus. Exception assumée, `0023` (§15.14) : la règle « un avenant a un document d'origine » n'est **pas** appliquée aux AV et ARM déjà référencés — aucune donnée ne dit quel document ils complétaient, et en inventer un serait pire que l'absence ; elle vaut à l'écriture seulement. Autre exception assumée, `0024` (§15.15) : **perte de données décidée**, sans mise en conformité — la table `balises` est recréée **vide**, balises et rattachements perdus, parce qu'aucune règle ne permet de fusionner deux balises de même clé et de sources différentes, et que la production n'était pas encore en service (choix de Lino du 2026-10-06). Seul `accepte_avenants` est déduit des données (vrai pour les types déjà parents d'un lien). Puis `0025` (§15.16) : la date de signature, désormais exigée de tout document signé, est **présumée** pour ceux qui l'étaient déjà (dernière entrée d'audit de passage à `signe`, sinon `created_at`) plutôt que laissée vide. Enfin `0026` (§15.19) : **remise à zéro décidée** de toute la base sauf `parametres`, journal d'audit compris — l'exception unique à NFR-04 (§9) —, avant les types de référence ; `downgrade` sans restauration, qui ne fait rien.
- Une migration de données qui pose des **lignes de référentiel** (`0023` : liens d'avenant de départ) les conditionne à l'existence des types qu'elles désignent, par code : elle fonctionne sur une base neuve comme sur une base peuplée. Les types de référence et leurs liens, eux, ne sont pas posés par migration mais par le seed (§7), qui recrée un type manquant à chaque démarrage.
- Migration de **version du schéma JSON** (MET-07) : procédure documentée avec la migration concernée — mise à jour du modèle Pydantic, migration de données des `payload`, incrément de `schema_version`. Procédure normative : docstring de `backend/app/schemas/etude_json/__init__.py`. Le critère est unique — *tout payload déjà écrit dans la version N reste lisible par le module N* :
  - un **ajout optionnel avec valeur par défaut** reste dans la même version, module modifié en place : les payloads antérieurs se relisent avec la valeur par défaut, sans migration de données. Ce fut le cas du bloc `transaction`, ajouté à la v1 publiée, et du bloc `frais_saisis`, ajouté à la v2 ;
  - tout **changement cassant** — champ rendu requis, suppression, renommage, resserrement d'un type ou d'une contrainte, changement de sens d'un champ — impose une **nouvelle version** (module renommé, conversion pure, migration Alembic de données des `payload` et de `schema_version`) ; les champs requis de la version publiée sont figés par un test (`test_met07_les_champs_requis_de_la_version_publiee_sont_figes`). Ce fut le cas de la v3 (`0017`) : `etude.type_contrat` et `etude.titre`, ajoutés en optionnels à la v1, rendus requis, et `sync.updated_at` renommé `sync.synchronise_le` ; puis de la v4 (`0020`) : bloc `sync` facultatif, absent avant toute synchronisation, et `sync.source` retiré ;
  - la **prochaine migration de version (v5) se jouera sur des données** dans le job 5 de la CI et `scripts/tester-migration.sh` : payloads semés dans la version précédente juste avant elle, relus par le schéma courant après `upgrade head`, retrouvés à l'identique après `downgrade`. Ce semis est à rétablir avec elle dans `.github/scripts/migrations_postgres.py` : celui de la v4, `cycle-json`, est parti avec la fusion du 2026-10-27 et reste dans `git log` ;
  - **une seule version est relisible à la fois** : celle du paquet. Une version remplacée est convertie **une fois** par sa migration, puis plus aucun code ne la lit (règle du dépôt : pas de code de compatibilité). Conséquence de déploiement : tant que la migration n'a pas tourné, une ligne restée dans l'ancienne version est refusée à la lecture par un `json_schema_invalid` explicite (« version de schéma inconnue »). La migration est un **prérequis de mise en service**, pas une opération de fond différable ;
  - la **fonction de conversion vit dans la migration**, pas dans le paquet : elle est un instantané, comme les tables décrites dans les migrations. La placer dans le module de schéma la ferait disparaître au passage de version suivant, et `alembic upgrade head` échouerait alors à l'import sur une base neuve. Elle est pure — aucun accès base, aucun import de `app.*` — et se teste à ce titre : charger le module de migration par son chemin (`tests.aides.charger_module`), puis revalider sa sortie avec le schéma courant ;
  - **exception unique** au resserrement : celui des listes v4 (numéros de phase, identifiants de livrable), admis sans nouvelle version parce que l'ancienne `0026` a vidé `etudes_json` dans le même déploiement (§15.19 ; `schemas/etude_json/v4.py`). Ce n'est pas un précédent ;
  - **retour arrière du code non supporté après un ajout** : `extra="forbid"` rend les payloads réécrits depuis l'ajout illisibles par un code qui ne connaît pas la nouvelle clé (`json_schema_invalid`). Revenir en arrière suppose de retirer d'abord ces clés des `payload` par une migration de données écrite pour l'occasion — c'est ce que faisait le `downgrade` de `0010`, avec la perte qu'il documentait.

## 9. Rôles PostgreSQL et immuabilité de l'audit

Deux rôles distincts, identifiants fournis par variables d'environnement (NFR-02, NFR-03). En production ils sont provisionnés sur ETIC Data (depuis le 2026-08-30), avec `ALTER DEFAULT PRIVILEGES` owner→app en place — les tables créées par une migration sont donc immédiatement utilisables en DML par le runtime, sans `GRANT` manuel. En développement, c'est `configs.init_roles` de `docker-compose.yml` qui rejoue le même dispositif dans le conteneur `postgres` :

| Rôle | Usage | Droits |
|---|---|---|
| `eticdocs_owner` | Migrations Alembic (CI/déploiement) | Propriétaire du schéma : DDL + DML |
| `eticdocs_app` | Application (FastAPI) | DML sur les tables métier ; sur `evenements_audit` : **`INSERT` et `SELECT` uniquement** |

La restriction `INSERT`/`SELECT` sur `evenements_audit` garantit **au niveau base** que le journal d'audit n'est pas modifiable via l'application (NFR-04), en complément de l'absence d'endpoint de modification. **Exception unique** (cahier §15.19) : l'ancienne migration `0026` (fusionnée le 2026-10-27, §8) a vidé le journal avec le reste de la base, sous le rôle propriétaire, que le `REVOKE` ne vise pas ; aucun droit n'est accordé au rôle applicatif pour cela (§8).

**Où elle est posée** : dans la migration **`0026_schema_de_depart`**, immédiatement après la création de la table (`REVOKE UPDATE, DELETE, TRUNCATE` puis `GRANT SELECT, INSERT`), conditionnée au dialecte PostgreSQL — la suite de tests tourne sur SQLite. Ce n'est pas un choix esthétique : le script d'initialisation du conteneur PostgreSQL (`docker-compose.yml`, `configs.init_roles`) ne peut pas la poser, puisqu'il s'exécute à la création du volume, avant que la table n'existe. Si le rôle `eticdocs_app` est absent (poste de développement à rôle unique), la migration **n'échoue pas** mais émet un `WARNING` — visible dans la sortie d'Alembic et dans le journal du serveur PostgreSQL. Un tel avertissement signifie que NFR-04 n'est **pas** garanti au niveau base, et doit être traité.

*Vérification en recette* : avec le rôle `eticdocs_app`, `UPDATE`, `DELETE` et `TRUNCATE` sur `evenements_audit` doivent tous répondre `ERROR: permission denied for table evenements_audit`, tandis que `INSERT` et `SELECT` fonctionnent. Cette vérification est **automatisée** par le job « 5 · Migrations PostgreSQL » de la CI (`.github/scripts/migrations_postgres.py`), sur une base provisionnée comme ETIC Data ; elle reste à faire une fois sur ETIC Data même (`\dp evenements_audit`), où la CI n'a pas accès.

## 10. Données personnelles (revue NFR-05)

Revue des champs à caractère personnel stockés, conformément au principe de minimisation :

| Donnée | Table / champ | Finalité | Base de minimisation |
|---|---|---|---|
| Identifiants de contacts HubSpot | `etudes_json.payload` : bloc Personnes, **et** `phases[*].intervenants[*]`, dont se déduit `totaux.jeh_par_intervenant[*]` | Rattacher intervenants et clients à l'étude ; répartir les JEH d'une phase entre ses intervenants ; requêtes ultérieures | Référence pseudonymisée — aucune réplication des fiches CRM (nom, email, téléphone restent dans HubSpot ; le filtre intervenant de la liste des études lit prénom et nom à la demande, sans les stocker, §5). **Deux régimes** : le bloc Personnes suit HubSpot — reconstruit depuis les associations de la transaction à chaque resynchronisation, que déclenchent aussi chaque import et chaque création d'étude ; les intervenants des phases suivent le **phasage** — posés par l'application d'une analyse (PHA-06) et **préservés** par la resynchronisation. Les totaux sont recalculés depuis les phases à chaque écriture. Voir l'étape 0 de la procédure |
| Identifiant de contact HubSpot (copie) | `analyses_phasage.complement` et `analyses_phasage.repartition` ; `incoherences.details` et `evenements_audit.details` d'une incohérence `phasage_incoherent` dont le contrôle `intervenant_non_associe` échoue (identifiants cités par les phases sans être associés à la transaction) | Intervenants et répartition de leurs JEH avant application (PHA-04, PHA-05, PHA-06) ; dire quel intervenant n'est plus associé | Référence pseudonymisée. Complément et répartition sont conservés avec l'analyse, sans limite de durée — étape 5 *bis* ; la copie d'audit d'une incohérence l'est aussi (§9) — étapes 0 et 6 |
| Identifiant de contact HubSpot | `documents.hubspot_contact_id` **et ses copies** dans `evenements_audit.details` des entrées `document.import`, `document.generation` et `retribution.confirmation` | Désigner l'intervenant d'un document intervenant (MET-16) ; filtre intervenant de l'explorateur (ADM-01) | Référence pseudonymisée, **seul champ écrit** : prénom et nom sont lus dans HubSpot le temps de nommer le dossier Drive `…/Intervenants/<Prénom Nom>` (INT-03) et ne sont persistés nulle part (MET-18). Contrairement au bloc Personnes, cette valeur **ne suit pas** HubSpot : elle date l'import et ne se corrige pas par resynchronisation — voir l'étape 5 de la procédure |
| `hubspot_user_id` | `liaisons_compte` | Attribuer les requêtes de la carte à un membre | Identifiant technique seul. L'email de rapprochement n'est **ni persisté en base, ni écrit dans les journaux** : HubSpot l'ajoute à chaque appel de la carte (`userEmail`), et le log d'accès du serveur l'écrivait en clair jusqu'au masquage des query strings (`core/logging.py`, 2026-09-18) |
| `membre_id` | `liaisons_compte`, `evenements_audit.acteur_id`, `sessions_admin` | Droits, traçabilité des actions, session de l'admin | Identifiant technique seul ; identité résolue à la demande auprès d'ETIC Members |
| E-mail HubSpot, `hubspot_user_id` | `jetons_liage` | Montrer, sur la page de confirmation du liage, quel utilisateur HubSpot va être lié — un lien transmis par un tiers doit se reconnaître | **Transitoire** : quelques minutes au plus (§4.11). Supprimé à la confirmation, à l'annulation ou à l'abandon, et purgé à l'échéance ; jamais dans le lien, le cookie ni les journaux |
| *(aucune)* | `empreintes_requetes_carte` | Anti-rejeu des actions de la carte (NFR-09) | Une empreinte de signature et une échéance : **rien de personnel**, aucune identité HubSpot, aucun chemin ni corps de requête. Mentionnée ici pour que la revue soit exhaustive (§4.12) |
| Texte libre rédigé par un membre | `analyses_phasage.contextes[].texte` | Contexte complémentaire soumis au fournisseur d'IA, au dépôt (PHA-01) ou pour lever un manque (PHA-05) | Saisi par un membre, conservé pour expliquer pourquoi un résultat a changé d'un appel à l'autre (PHA-07). **Jamais recopié dans le journal d'audit**, qui n'en porte que la longueur : le journal est lisible par tout `manage` et conservé sans limite. Peut contenir un nom de personne si son auteur en écrit un |
| `membre_id` | `analyses_phasage.membre_id`, `analyses_phasage.contextes[].membre_id`, `jetons_depot.membre_id` | Attribuer un dépôt, un contexte et un lien de dépôt à leur auteur (AUTH-09, PHA-07) | Identifiant technique seul ; identité résolue à la demande auprès d'ETIC Members. `jetons_depot` est **transitoire** : quinze minutes au plus (§4.15) |
| `membre_id` | `dossiers_signature.envoye_par` | Attribuer un envoi en signature électronique à son auteur (Lot 3) | Identifiant technique seul. Les coordonnées des **signataires** (président d'ETIC, contrepartie) ne sont **pas** persistées : lues à l'envoi, transmises au fournisseur, le suivi n'en garde que l'ordre et le rôle (§4.20, MET-18) |
| Noms de fichiers | `analyses_phasage.nom_fichier` (nom du PDF déposé) | Dire quel fichier une analyse a analysé ; renseigner le bloc `phasage` du JSON à l'application | Mêmes réserves que `documents.nom_fichier` ci-dessous ; conservée avec l'analyse, sans limite de durée |
| Noms de fichiers | `documents.nom_fichier` **et ses copies** dans `evenements_audit.details` des entrées `document.import`, `document.generation` et `document.export_pdf` | Identification des documents ; preuve de ce qui a été importé ou généré | Peut contenir des noms de personnes selon les conventions de nommage — **pour un import seulement** : un document **généré** est nommé `<identifiant> - <code> - <libellé du type>` par le serveur (`services/generation.py::nom_fichier_genere`), sans aucune donnée de personne, **y compris pour un document intervenant** — c'est le dossier `…/Intervenants/<Prénom Nom>` qui désigne la personne (INT-03), et lui seul. La copie d'audit est **conservée à vie** (§9) : voir l'étape 6 de la procédure |
| Nom de transaction | `etudes.titre` ; `incoherences.details`, `evenements_audit.details` des entrées `incoherence.*` | Libellé de l'étude ; dire quoi corriger dans HubSpot | Donnée commerciale (borné à 120 caractères dans les incohérences), pas personnelle — sauf si le nom de la transaction contient un nom de personne. `etudes.titre` suit HubSpot à chaque resynchronisation ; la copie d'audit, non |
| **Aucune** — civilité, prénom, nom, e-mail, adresse, code postal, date de naissance, nationalité, numéro de sécurité sociale d'un **intervenant** | *(nulle part)* | Remplir un récapitulatif de mission ou son avenant (GEN-07) | **Lues dans HubSpot au moment de la génération, jamais persistées** (MET-18, NFR-05). Elles vivent dans un objet en mémoire (`schemas/contexte.py::ContexteIntervenant`), le temps d'une requête, et n'existent ensuite que dans le **document produit sur le Drive**. Trois garde-fous exécutables plutôt qu'une intention : elles sont demandées par un tuple de propriétés **distinct** de celui de la synchronisation (`integrations/hubspot.py::PROPRIETES_CONTACT_GENERATION`), la fonction qui les lit ne reçoit **pas** de session de base et ne journalise rien, et aucun schéma de sortie de l'API ne porte ce modèle. `tests/test_contexte_intervenant.py` sème des valeurs témoins, agrège le contexte, puis balaie **toutes les colonnes de toutes les tables** et les journaux en `DEBUG` |
| **Aucune** — valeur de toute **propriété du portail HubSpot** qu'une balise désigne (`hubspot.<provenance>.<nom>`, §4.4) : transaction, entreprise, client, signataire, payeur, intervenant — l'admin peut y choisir une adresse, une date de naissance ou toute autre propriété du portail | *(nulle part)* ; seul le **nom** de la propriété est en base, dans `balises.source` | Remplir les balises qui la désignent (GEN-02, décision §15.15) | **Lue à la génération, jamais persistée ni journalisée** (MET-18, NFR-05) : `services/contexte_etude.py::proprietes_portail` ne demande que les propriétés que les balises du type désignent (`resolution_balises.proprietes_requises`), ne reçoit **pas** de session de base et ne journalise que l'objet HubSpot d'une définition refusée. Les valeurs vivent dans `ProprietesPortail` (`services/resolution_balises.py`), structure tenue **hors** de `ContexteEtude` : `GET /api/v1/etudes/{id}/contexte` ne la sert pas, aucun schéma de sortie ne la porte, et l'audit de `document.generation` n'en garde rien. Elles n'existent ensuite que dans le **document produit**. `tests/test_contexte_intervenant.py` (`test_met18_les_proprietes_du_portail_ne_sont_ni_persistees_ni_journalisees`) sème des valeurs témoins — libellé d'option compris —, les lit, puis balaie toutes les tables et les journaux en `DEBUG`, comme pour GEN-07 |
| **Aucune** — nom, poste, e-mail et téléphone des **contacts ETIC** (chef de projet, responsable suivi d'étude) et e-mail et téléphone du **président** (balises `president.email`, `president.telephone`, relus par `GET /directory/officers` avec les mêmes champs), et l'e-mail que la réponse des propriétaires HubSpot porte | *(nulle part)* ; ni les identifiants de propriétaire (`charge_de_qualite`, `responsable_ua`) ni l'utilisateur HubSpot ne sont écrits dans le JSON d'étude | Remplir les balises `contacts.<rôle>.<champ>` (GEN-19) | **Lus à la génération, jamais persistés ni journalisés** (NFR-05) : `services/contexte_etude.py::lire_contacts_etic` ne lit que les contacts que les balises du type emploient, ne reçoit **pas** de session de base et ne journalise que le code d'une erreur d'annuaire ; seul `userId` est retenu de la réponse des propriétaires. Les valeurs vivent dans `ContactsEtic` (`services/resolution_balises.py`), hors de `ContexteEtude`. `tests/test_contacts_etic.py` sème des valeurs témoins, les lit et les résout, puis balaie toutes les tables et les journaux en `DEBUG` ; une génération de bout en bout vérifie en plus le JSON d'étude et l'audit |
| `hubspot_user_id` (copie) | `evenements_audit.details` des entrées `compte.liage` | Prouver *quel* utilisateur HubSpot a été lié à quel membre, et quand | Identifiant technique seul, jamais l'e-mail de rapprochement. Cette copie est **volontairement conservée** : une entrée d'audit amputée de son sujet ne prouve plus rien (NFR-04) — voir la procédure d'effacement ci-dessous |

**Hors base, mais à recenser aussi** :

| Donnée | Où | Conservation |
|---|---|---|
| Journaux du conteneur `api` : adresse IP du client, chemin des requêtes (valeurs de query string masquées), identifiants techniques, `nom_fichier` dans le log d'erreur « fichier orphelin » d'un import interrompu | Pilote `json-file` de Docker, `docker-compose.yml` (`logging: *journal`) | Rotation **par volume, pas par durée** : 5 fichiers × 10 Mo par conteneur. Sur un service peu sollicité, une ligne peut donc rester des semaines. Les journaux disparaissent avec le conteneur (un redéploiement qui le recrée les efface) |
| Journal d'accès du reverse proxy (Traefik de Dokploy), s'il est activé | VPS, hors de ce dépôt | Il écrit l'URL complète, query string comprise, **sans** le masquage de l'application : à vérifier dans Dokploy |
| Dumps de la base | Sauvegardes d'ETIC Members (bucket S3, `docs/etic-data/README.md`) | Jusqu'à expiration de leur rétention : un effacement en base n'atteint pas les dumps antérieurs |
| Fichiers supprimés du Drive | Corbeille du Drive partagé | Purgés d'office après 30 jours, ou à la main |

### Procédure d'effacement / rectification

Sur demande d'une personne concernée, dans cet ordre. **Chaque étape indique par quel outil elle s'exécute et si elle laisse une trace** : l'API n'expose aucune route de suppression aux Lots 1 et 2, et prétendre le contraire rendrait la procédure inapplicable au moment où elle servirait.

**Pourquoi HubSpot d'abord.** Retirer l'identifiant de contact du JSON par `PUT /api/v1/etudes/{id}/json` ne tient pas : la resynchronisation suivante reconstruit le bloc Personnes depuis les associations HubSpot, et elle est déclenchée par « Rafraîchir la synchro » (admin, carte), mais aussi par **chaque import** de document et chaque création d'étude. Tant que l'association existe dans HubSpot, le contact revient. La source doit donc être corrigée avant la copie.

**Sauf pour les phases, qui passent avant.** Les intervenants des phases (`phases[*].intervenants`, d'où se déduit `totaux.jeh_par_intervenant`) viennent du phasage, et la resynchronisation les **préserve** : elle ne les retire jamais. Et si le contact est dissocié alors qu'une phase le cite encore, la vérification qui suit la resynchronisation ouvre une incohérence `phasage_incoherent` (contrôle `intervenant_non_associe`) dont les détails portent son identifiant — recopiés dans l'entrée d'audit `incoherence.*`, conservée sans limite (§9). L'étape 0 retire donc l'intervenant des phases **pendant qu'il est encore associé**, ce qui ne déclenche aucune incohérence.

| # | Étape | Outil | Journalisée ? |
|---|---|---|---|
| 0 | **Retirer l'intervenant des phases** de chaque étude qui le cite : `SELECT etude_id FROM etudes_json WHERE payload @> '{"phases":[{"intervenants":[{"hubspot_contact_id":"<id>"}]}]}'` (index GIN de §5) les liste. Pour chacune, éditer le JSON (écran JSON de l'admin, `PUT /api/v1/etudes/{id}/json`, MET-17) en supprimant ses entrées de `phases[*].intervenants` — en réattribuant ses JEH si la répartition doit rester complète —, ou appliquer un nouveau phasage qui ne le cite plus. `totaux.jeh_par_intervenant` est recalculé à l'écriture. Si le contact a déjà été dissocié ou supprimé dans HubSpot, l'étape reste à faire : l'incohérence `intervenant_non_associe` ouverte entre-temps est **attendue**, elle se lève à cette édition, et l'étape 6 dit ce qu'il advient de sa copie | Admin (écran JSON) ou API ; à défaut, application d'un phasage | **Oui** — `json.edition` ou `phasage.application`, avec son acteur ; leurs `details` ne portent que des compteurs, pas d'identifiant de contact |
| 1 | **Dissocier** le contact de chaque transaction concernée, ou **supprimer** le contact si la demande vise aussi le CRM | **HubSpot** (fiche transaction ou contact) | Dans l'historique HubSpot ; rien côté ETIC Docs |
| 2 | **Resynchroniser** chaque étude concernée : le bloc Personnes est reconstruit sans le contact | Admin (« Rafraîchir la synchro ») ou `POST /api/v1/etudes/{id}/resynchroniser` | **Oui** — `json.resynchronisation`, avec son acteur |
| 3 | **Vérifier** qu'aucun JSON ne cite plus le contact — requête servie par l'index GIN de §5 : `SELECT etude_id FROM etudes_json WHERE payload @> '{"personnes":{"intervenants":[{"hubspot_contact_id":"<id>"}]}}' OR payload @> '{"personnes":{"clients":[{"hubspot_contact_id":"<id>"}]}}' OR payload @> '{"phases":[{"intervenants":[{"hubspot_contact_id":"<id>"}]}]}' OR payload @> '{"totaux":{"jeh_par_intervenant":[{"hubspot_contact_id":"<id>"}]}}'` doit être vide ; sinon, reprendre l'étape 0 (phases, totaux) ou l'étape 2 (Personnes) pour les études listées | **SQL** en lecture (rôle `eticdocs_app` suffit) | Non (lecture) |
| 4 | Supprimer la liaison de compte le cas échéant | **SQL direct** sur `liaisons_compte` (rôle `eticdocs_owner`) | **Non** — aucune route de suppression n'existe ; consigner l'exécution hors application |
| 5 | Traiter les fichiers Drive concernés et leurs lignes `documents` (suppression, ou renommage si seul le nom de fichier pose problème), **y compris le dossier `…/Intervenants/<Prénom Nom>`** dont le nom porte celui de la personne, puis **vider la corbeille** du Drive partagé pour ces fichiers. `SELECT id, etude_id, nom_fichier FROM documents WHERE hubspot_contact_id = '<id>'` (index de §5) liste les lignes à traiter ; leur `hubspot_contact_id` ne part pas tout seul — l'étape 2 ne le touche pas | **Console Drive** + **SQL direct** | **Non** — idem |
| 5 *bis* | **Analyses de phasage** : `SELECT id, etude_id, nom_fichier FROM analyses_phasage WHERE complement::text LIKE '%"<id>"%' OR repartition::text LIKE '%"<id>"%' OR contextes::text ILIKE '%<nom>%'` liste les analyses qui citent la personne — par son identifiant de contact dans le complément ou la répartition, ou par son nom dans un contexte complémentaire rédigé par un membre (lecture séquentielle : aucun index sur ces colonnes, la table est petite). Les vider (`UPDATE … SET complement = NULL, repartition = NULL`, et retirer le contexte concerné) rend l'analyse inexploitable mais conserve sa trace (état, dates, consommations). Le résultat d'extraction ne nomme personne. Traiter aussi le **PDF du phasage** sur le Drive avec les autres fichiers de l'étape 5 : il peut citer la personne | **SQL direct** (rôle `eticdocs_owner`) + **Console Drive** | **Non** — aucune route ne le fait ; consigner l'exécution hors application |
| 6 | **Journal d'audit : rien n'est effacé.** Les entrées restent — identifiants techniques, `hubspot_user_id` recopié dans `details` des entrées `compte.liage`, **`nom_fichier` recopié dans `details` des entrées `document.import`**, nom de transaction des entrées `incoherence.*`, et identifiant de contact des entrées `incoherence.*` d'une incohérence `phasage_incoherent` ouverte faute d'avoir fait l'étape 0 avant la dissociation. La ligne `incoherences` correspondante, elle, n'est pas append-only : `SELECT id FROM incoherences WHERE details::text LIKE '%<id>%'` la retrouve, et ses `details` se vident par **SQL direct** comme à l'étape 5 | — | Sans objet : le journal est append-only et le rôle applicatif ne peut ni le modifier ni le purger (§9) |
| 7 | Journaux et sauvegardes : ne rien réécrire à la main. Les journaux sortent par rotation (5 × 10 Mo) ou à la recréation du conteneur `api` ; les dumps, à l'expiration de leur rétention | — | — |

**Limite assumée, à dire dans la réponse à la personne.** Les étapes 6 et 7 n'effacent pas : si un nom de fichier importé contenait son nom, ce nom demeure dans le journal d'audit, sans limite de durée : le cahier retient une conservation illimitée, sans purge ni archivage (§9.4 du cahier, décision §15.9). La procédure ne prétend pas le contraire ; purger une entrée d'audit exigerait le rôle propriétaire et contredirait NFR-04 — c'est une décision de l'association, pas un geste d'exploitation. Les étapes 7 (journaux, dumps) sont de même bornées dans le temps, pas immédiates.

Les étapes 4 et 5 sont **délibérément hors application** : leur ouvrir un endpoint reviendrait à exposer une suppression de données que rien, dans les Lots 1 et 2, n'a besoin d'appeler — et une route de suppression qui existe finit par être appelée. Leur exécution relève donc d'un acte d'administration consigné hors de la base. La conservation étant illimitée (§9.4 du cahier), aucun outillage de cycle de vie n'est prévu ; la question sera rouverte au Lot 3 si le besoin apparaît.

## 11. Décisions du cahier et évolutions du schéma

Les questions de `CAHIER_DES_CHARGES.md` §15 sont toutes tranchées et appliquées. Celles qui touchent au schéma :

| Décision (sections du cahier) | Effet sur le schéma (sections de ce document) |
|---|---|
| §15.3 — statut choisi obligatoirement à l'import (ADM-02, §8.2) | Aucun statut par défaut : ni valeur de plus dans le `CHECK` de `documents.statut`, ni paramètre (§4.8) |
| §15.5 — JSON d'étude sans saisie, une provenance par bloc (§5.4) | `payload` unique, schéma JSON en **version 4** (§4.2, §8) |
| §15.7 — pas de resynchronisation périodique (§5.4.4, MET-10) | Aucun |
| §15.8 — **montants** par défaut de frais de gestion et d'éco-participation dans les paramètres (ADM-04, §5.4.4) | Clés validées de `parametres` (§4.8) ; les montants de l'étude vivent dans le bloc `transaction` du JSON |
| §15.9 — conservation illimitée, sans archivage (§9.4) | Aucun statut d'archivage sur `etudes` |
| §15.11 — le phasage technique n'est pas un document | `analyses_phasage.drive_file_id` désigne le PDF (§4.14), aucune ligne `documents` |
| §15.13, §15.19 — types de référence | `types_document.nature`, `types_document_templates` (§4.3, §4.19), seed (§7) |
| §15.14, §15.15 — avenants, balises centralisées | `types_document_avenants`, `documents.document_parent_id`, `balises` à clé unique, `types_document_balises`, `types_document.accepte_avenants` (§4.3 à §4.5, §4.17, §4.18) |
| §15.16 — date de signature | `documents.signe_le` (§4.5) |

**Lot 3** (cahier §3.4 et §6.4) : suivi des demandes de signature derrière l'abstraction « fournisseur de signature » (INT-06) et automatisation des statuts (DATA-03), qui remplace aussi la date de signature présumée de `documents.signe_le` (§4.5) par celle du fournisseur. Premier volet, l'envoi en signature électronique (décisions de Lino du 2026-10-29) : table `dossiers_signature` (§4.20, `0038`) et voie automatique de la machine à états (§6), sans remise en cause des tables existantes.

---

## Historique du document

Une entrée par migration (ou par révision du document sans migration), dans l'ordre
chronologique. Le détail de chaque migration — reprise des données, perte au `downgrade` — est
dans sa docstring ; les vérifications de recette sont, depuis, rejouées par le job 5 de la CI.

**2026-08-14 — schéma initial (Lot 1).** `etudes`, `etudes_json`, `types_document`, `balises`,
`documents`, `liaisons_compte`, `evenements_audit`, `parametres`.

**2026-08-15 — `0001`, `0002`.** `0001_initial` crée les huit tables de §4 et les index de §5,
dont les trois index PostgreSQL du `payload` en SQL explicite, et porte le `REVOKE` / `GRANT` de
`evenements_audit` pour `eticdocs_app` (§9 ; PostgreSQL seulement, tolérant à l'absence du rôle).
`0002` sème le référentiel `CE`, `CC`, `BC`, `FA`, `FI`, `FS` en *create-only*, y compris en SQL
hors ligne (`--sql`).

**2026-08-30 — sans migration.** §1 : base provisionnée sur ETIC Data (PostgreSQL 18), deux
rôles, `ALTER DEFAULT PRIVILEGES` owner→app ; sauvegardes par le service d'ETIC Members.

**2026-09-13 — `0003`.** Décision §15.6 (§5.1.1 du cahier) : `etudes.type_contrat`,
`etudes.convention_cadre_id`, `CHECK` de `numero` élargi aux bons de commande, table
`incoherences` et son index unique partiel. Lignes existantes typées `CE`.

**2026-09-14 — `0004`.** Table `sessions_admin` (§4.10) : jetons ETIC Members en session serveur
chiffrée au repos, et non plus dans le cookie. Chaque utilisateur se reconnecte une fois.

**2026-09-16 — `0005`.** `etudes.titre` (§4.1), nullable, recopié dans le bloc `etude` du JSON :
nul jusqu'à la prochaine resynchronisation (le nom de transaction n'était pas stocké). JSON
d'étude : `etude.titre` et bloc `transaction` ajoutés en optionnels à la v1.

**2026-09-18 — `0006`, `0007`, révisions du document.**
- `0006` : table `jetons_liage` (§4.11), usage unique du lien de liage en base ; méthode
  `rapprochement_hubspot_id` (§4.6). `downgrade` : ramenée à `rapprochement_email`.
- `0007` : `ix_etudes_json_schema_version` et `liaisons_compte.derniere_utilisation_at`
  supprimés (sans lecteur) ; `sessions_admin.jeton_rafraichissement_chiffre` en `NOT NULL`, après
  suppression des sessions sans jeton.
- Sans migration : §8, procédure de versionnement du JSON (ajout optionnel dans la version,
  changement cassant = nouvelle version) ; §4.2, `sync_at` conservé par une édition ; §4.6,
  e-mail de rapprochement ni stocké ni journalisé ; §4.8, §10 et §11 alignés sur le cahier
  réécrit (§15 tranchée).

**2026-09-21 — `0008`.** `incoherences.nature` admet `transaction_introuvable` : l'étude dont la
transaction a disparu de HubSpot (§5.1.1). Aucune reprise : détection à la vérification suivante.

**2026-09-23 — `0009`, `0010`.**
- `0009` : décision §15.3, statut d'import choisi par l'utilisateur ; ligne
  `documents.statut_import_defaut` supprimée (reposée à `brouillon` au `downgrade`). §4.8 : clés
  du Lot 2 et secret d'intégration chiffré au repos (NFR-02), sans migration.
- `0010` : **JSON d'étude v2** (MET-07) — intervenants et JEH des phases, JEH par intervenant,
  taux de rétribution, `transaction.total_signe_sans_frais`, bloc Phasage, retrait du bloc `taux`
  (décision §15.8). Payloads v1 convertis une fois : `taux` supprimé sans conversion,
  `total_signe_sans_frais` né vide. `incoherences.nature` admet `json_divergent` et
  `phasage_incoherent` (MET-17). `downgrade` avec perte (répartition, rétributions, analyse,
  total signé). Jouée en production.

**2026-09-24 — `0011`, `0012`, `0013`.**
- `0011` : familles `commercial` et `intervenant`, six types en *create-only* (PC, NDA, AV, RM,
  ARM, PT), référentiel à douze (§7) ; `documents.hubspot_contact_id`, nullable, indexée (MET-16,
  jamais de nom). `downgrade` : types du Lot 2 supprimés s'ils sont intacts et non référencés,
  sinon rebasculés en famille `autre`.
- `0012` : table `empreintes_requetes_carte` (§4.12), anti-rejeu de toute route d'écriture de la
  carte (NFR-09), rétention bornée à l'horodatage signé + 5 min.
- `0013` : tables `analyses_phasage` (§4.14 ; une seule analyse ouverte par étude, index unique
  partiel) et `jetons_depot` (§4.15, AUTH-09). `downgrade` : analyses perdues.

**2026-09-26 — `0014`, `0015`, clôture documentaire du Lot 2.**
- `0014` : `balises.source` (nullable) et `balises.format` (`DEFAULT 'texte'`) — §4.4. Balises
  existantes *à configurer* (`source` nulle) : aucune source devinée. `downgrade` avec perte.
- `0015` : `documents.pdf_drive_file_id` (`UNIQUE`, nullable) et `documents.origine`
  (`DEFAULT 'importe'`, exact pour tout document antérieur) — §4.5. `downgrade` avec perte : une
  base en `0014` ne distingue plus un document généré.
- Sans migration : §11, effets des décisions §15 rattachés à leur migration ; §4.5, limite connue
  (deux générations simultanées du même type insèrent deux brouillons) ; §10, aucune route de
  suppression aux Lots 1 et 2.

**2026-10-04 — `0016`.** Décision §15.8 amendée : frais par défaut en **pourcentage** du prix
total signé (`pourcentage.*`, 15 et 3 au seed) ; lignes `montant.*` supprimées, rien de restauré
au `downgrade`. JSON d'étude : bloc `frais_saisis` ajouté en optionnel à la v2.

**2026-10-05 — `0017`.** **JSON d'étude v3** (MET-07) : `etude.type_contrat` et
`etude.titre` requis (le titre reste nullable), `sync.updated_at` renommé `sync.synchronise_le`
— la compatibilité v1 que gardait la v2 disparaît. Payloads v2 convertis une fois, identité
reprise de `etudes` (ce que la prochaine écriture aurait posé) : aucune valeur inventée.
`downgrade` sans perte. Le job 5 de la CI joue désormais la dernière migration de version sur des
lignes semées (§8). Historique condensé : lignes ramenées à 100 colonnes.

**2026-10-05 — `0018`.** Migration de données, sans changement de schéma :
`types_document.template_drive_file_id` remis à nul pour les types non générables (famille
`tresorerie`, code `PT`), dont le refus d'un template devient inconditionnel (§4.3, §8).
`downgrade` sans restauration : aucune génération ne se servait de ces templates.

**2026-10-05 — `0019`.** Analyse du phasage complétée hors du PDF (cahier §5.6, amendement
du 2026-10-05). `analyses_phasage.rapprochement` — les noms lus dans le PDF — remplacé par
`complement` et `repartition` (§4.14) ; résultats conservés mis au nouveau schéma d'extraction
(intervenants retirés, semaines à `null`) ; analyses ouvertes déjà jugées passées `en_attente`,
à revérifier. Plus aucun nom de personne en base (§10). Le JSON d'étude reste en v3 : les semaines
d'une phase y sont un ajout optionnel (§8). `downgrade` avec perte, documentée dans la migration :
les noms ne reviennent pas, les semaines sont retirées des résultats et des payloads.

**2026-10-06 — `0020`.** **JSON d'étude v4** (MET-08, cahier §5.4.1 amendé le
2026-10-06) : le bloc `sync` est **absent tant qu'aucune synchronisation HubSpot n'a eu lieu** et
ne porte plus que `synchronise_le` (`source` retiré : seule une lecture de HubSpot pose le bloc).
Payloads v3 convertis une fois : `source` retiré, bloc `source = "admin"` (fausse date de
synchronisation, celle de la création) retiré en entier avec `sync_at`. §4.2 : `CHECK
ck_etudes_json_sync_source` et `sync_source` supprimés, `sync_at` nullable. `downgrade` : un JSON
sans bloc reprend `source = "admin"` daté de `created_at` ; sans perte pour un JSON synchronisé.

**2026-10-06 — `0021`.** Décision §15.11 : le phasage technique n'est pas un document
d'étude. `analyses_phasage.drive_file_id` remplace `document_id` (recopié avant suppression) ;
documents `PT`, orphelins compris, puis type `PT` supprimés — fichiers laissés sur le Drive.
Tolère une base sans `PT`. `downgrade` : un document `PT` `brouillon` recréé par fichier encore
analysé ; orphelins, statuts et dates d'origine perdus.

**2026-10-06 — `0022`, réécriture de `0002` et `0011`.** Décision §15.13 du cahier :
`types_document.actif` devient `archive`, de sens inverse (`archive = NOT actif`), sans perte
dans un sens comme dans l'autre (§4.3). `0002` et `0011` ne sèment plus aucun type (sans effet
sur une base où elles ont déjà été jouées) ; `0011` garde ses familles et
`documents.hubspot_contact_id`. Le seed ne pose plus que les paramètres (§7).

**2026-10-06 — `0023`.** Décision §15.14 du cahier : table `types_document_avenants`
(§4.17) et `documents.document_parent_id` (self-FK `NO ACTION`, indexée). Liens de départ
AV → CE, CC, BC et ARM → RM posés seulement si les types existent. AV et ARM déjà référencés
laissés sans parent. `downgrade` : colonne et table supprimées, rattachements et liens perdus.

**2026-10-06 — `0024`.** Décision §15.15 du cahier : `balises` devient un référentiel
unique (§4.4) — recréée **vide**, clé unique (`uq_balises_cle`), `source` obligatoire, `updated_at`
ajoutée, `type_document_id` et `ordre` retirés ; table de liens `types_document_balises` (§4.18,
PK composite, FK `CASCADE` des deux côtés, index sur la balise) ; `types_document.accepte_avenants`
(§4.3), vrai pour les types déjà parents d'un lien d'avenant. Perte assumée des balises existantes
(§8). §4.7 : actions `balise.*`, cible `balise` ; §7 : aucune balise semée ; §10 : propriétés du
portail lues à la génération, jamais persistées. `downgrade` : colonne et table de liens
supprimées, `balises` recréée dans sa forme de `0014`, vide.

**2026-10-19 — `0025`.** Décision §15.16 du cahier : `documents.signe_le` (`date`), liée
au statut par `ck_documents_signe_le` (§4.5, §6). Date **présumée** : jour du passage à `signe` ou
de l'import déjà signé ; documents déjà signés datés de leur dernière entrée d'audit de passage à
`signe`, sinon de leur référencement (§8). `downgrade` : contrainte et colonne supprimées, dates
perdues.

**2026-10-19 — `0026`, remise à zéro.** Décision §15.19 du cahier : toutes les tables de
données sont vidées — documents, types, balises et rattachements, études et JSON, analyses de
phasage, incohérences, **journal d'audit**, liaisons de comptes, sessions, jetons de liage et de
dépôt, empreintes de la carte —, sauf `parametres` ; les fichiers du Drive ne sont pas touchés.
Un seul `TRUNCATE … RESTART IDENTITY`, **sans `CASCADE`** (une table hors liste qui en
référencerait une ferait échouer plutôt que vider en silence), sous le rôle propriétaire : vider le
journal est l'exception unique à NFR-04, faite par la migration, et le rôle applicatif garde son
absence de droit de suppression (§9). Liste des tables recopiée (son contrôle par
`tests/test_natures.py` est parti avec la fusion de `0001` à `0026`). Le job « Migrations PostgreSQL » la joue sur des données (études, JSON,
une entrée d'audit, un paramètre) : tout disparaît sauf le paramètre. `downgrade` : sans
restauration, ne fait rien.

**2026-10-27 — fusion de `0001` à `0026`, sans changement de schéma.** Les vingt-six premières
migrations sont remplacées par `0026_schema_de_depart.py` : même révision (`0026`), sans parent,
qui crée d'un trait le schéma qu'elles laissaient — vérifié identique par `pg_dump --schema-only`
des deux chemins, à `0026` et à la tête (colonnes, contraintes, index, droits). Aucune base en
service n'était antérieure à `0026`, qui avait tout effacé : la production n'y voit rien à jouer.
Partent avec elles les conversions du JSON d'étude v1 → v4 et leurs tests, le cycle `cycle-json`
du job 5 (semis v3, remise à zéro jouée sur données) et ses listes de colonnes et d'index
supprimés par l'historique. Les entrées ci-dessus, et les numéros `0001` à `0026` cités dans ce
document, décrivent cet historique ; le code de ces migrations est dans `git log`.

**2026-10-29 — sans migration, envoi interrompu.** `dossiers_signature.dossier_externe_id` resté
`NULL` au-delà de 10 minutes sur un dossier ouvert désigne un envoi interrompu, que le balayage
ou l'annulation cherchent chez le fournisseur par l'`id` du dossier (§4.20) ; les rôles de
`suivi` sont ceux de `ROLES_SIGNATAIRE` seuls (`president`, `signataire`, `intervenant`).

**2026-10-29 — `0038` (tête), dossiers de signature.** Lot 3, envoi en signature électronique
(décisions de Lino du 2026-10-29) : table `dossiers_signature` (§4.20) — FK `CASCADE` vers
`documents`, `CHECK` des six statuts de `StatutSignature` recopiés, `CHECK` liant `termine_le`
aux statuts clos, empreinte du jeton de rappel unique, `UNIQUE (fournisseur,
dossier_externe_id)`, index unique partiel `uq_dossiers_signature_ouvert` (un dossier ouvert par
document, §5). Machine à états (§6) : voie automatique `envoye → signe | brouillon`, réservée à la
signature ; `signe_le` réel, en date de Paris. Table neuve, aucune reprise. `downgrade` : la
table part, avec l'historique des envois ; les documents gardent leur statut.

**2026-10-27 — `0037`, durée de l'analyse.** Deux colonnes nullables sur
`analyses_phasage` (§4.14) : `analyse_lancee_le` et `analyse_terminee_le`, dont l'écart est la
durée servie à l'admin et à la carte (`duree_analyse_s`, NFR-10). Les lignes existantes restent
nulles : aucune durée n'est reconstituée pour une analyse passée. `downgrade` : les deux colonnes
sont retirées.

**2026-10-27 — `0036`, fichier d'analyse obligatoire.** `analyses_phasage.drive_file_id`
passe en `NOT NULL` (§4.14) : il n'était nul que pour des analyses antérieures à §15.11, effacées
par la remise à zéro. `lien_drive` devient obligatoire dans le contrat de l'analyse (admin et
carte). Aucune ligne touchée ; une ligne nulle ferait échouer la migration sans rien modifier.
`downgrade` : la colonne redevient nullable.

**2026-10-20 — sans migration, `type_client` du JSON d'étude.** Cahier GEN-14 : champ facultatif
de premier niveau, `particulier` ou `entreprise`, `null` tant que la fenêtre de génération n'a
rien enregistré (`services/etudes_json.py::appliquer_type_client`, audit
`type_client.confirmation`) ; ajout facultatif, sans nouvelle version (règle de MET-07). Absent, il
se déduit de l'entreprise associée à la transaction (`services/type_client.py`). Une
resynchronisation et une application de phasage le conservent.

**2026-10-21 — `0035`, un brouillon généré par cible.** GEN-06 (constat d'audit du
2026-10-21) : index unique partiel `uq_documents_brouillon_genere` sur `documents` (§4.5, §5) —
`etude_id`, `type_document_id` et la cible sous `coalesce`, `WHERE statut = 'brouillon' AND
origine = 'genere'`. Rien n'est repris : la base a été remise à zéro le 2026-10-19 (`0026`) et la
génération remplace son brouillon depuis ; un doublon ferait échouer la création de l'index en le
nommant, sans rien modifier. `downgrade` : l'index part.

**2026-10-20 — `0034`, `documents.numero_intervenant`.** Cahier §15.29 (décision de Lino
du 2026-10-20) : colonne `integer` nullable, `CHECK` positive (`ck_documents_numero_intervenant`).
**Reprise** des RM existants (documents d'un type de nature `RM`, avec un intervenant), étude par
étude : les intervenants sont numérotés dans l'ordre de leur premier RM (`created_at`, puis
`id`), et chaque RM reçoit le numéro de son intervenant ; seuls les RM sans numéro sont touchés.
`downgrade` : la colonne part.

**2026-10-20 — `0033`, codes des natures.** Cahier MET-04 amendée, §15.29 (décision de Lino du
2026-10-20) : un document qui en modifie un autre prend le code `<origine><sorte>` (`AV`, `RE`,
`RU`). `ck_types_document_nature` est remplacé ; huit types de référence sont **renommés**, code
et nature dans la même instruction — AVCE → CEAV, CER → CERU, AVCC → CCAV, AVBC → BCAV, BC-RECT →
BCRE, BC-RUPT → BCRU, ARM → RMAV, RMR → RMRU —, leur libellé seulement s'il est encore celui de
départ (« Avenant à la convention cadre » → « Avenant à la convention-cadre », « BC Rectificatif »
→ « Bon de commande rectificatif », « BC Rupture » → « Avenant de rupture du bon de commande »).
Documents, liens et balises suivent l'identifiant. Si le nouveau code est déjà pris par un type
libre, l'ancien type perd seulement sa nature. Idempotente ; `downgrade` symétrique. Les noms de
fichier et références déjà produits ne changent pas.

**2026-10-20 — `0032`, natures du BC.** Cahier MET-04 amendée, §15.27 (décision de Lino
du 2026-10-20) : seize natures. `ck_types_document_nature` est remplacé — `BC-RECT` (BC
Rectificatif) et `BC-RUPT` (BC Rupture) y entrent, `BCR` en sort. Le type `BCR`, s'il existe, est
**renommé** `BC-RUPT` (code et nature dans la même instruction ; libellé « BC Rupture » seulement
s'il était encore « Bon de commande de rupture ») : documents, liens et balises le suivent par son
identifiant. Si `BC-RUPT` est déjà pris par un type libre, `BCR` perd seulement sa nature.
`BC-RECT` n'est pas créé par la migration : le seed le crée (§7). Idempotente. `downgrade`
symétrique : `BC-RUPT` redevient `BCR`, et un type `BC-RECT` perd sa nature (type libre). Les
avenants se numérotent désormais par type au même document d'origine
(`services/avenants.py::rang`) : aucune donnée n'est réécrite, le rang n'est pas stocké.

**2026-10-20 — `0031`, deux durées de recette.** Cahier GEN-13, ADM-04 (décision de Lino
du 2026-10-20) : le paramètre `duree_recette_semaines` est **renommé**
`duree_recette_finale_semaines`, valeur comprise (la durée unique valait pour toutes les recettes,
son défaut est celui de la recette finale) ; si la clé finale existe déjà, l'ancienne est
supprimée. `duree_recette_intermediaire_semaines` est semée par le seed. Aucune table ne change.
`downgrade` : la durée finale reprend l'ancien nom, l'intermédiaire est supprimée.

**2026-10-19 — `0030`, `documents.livrable_id`.** Cahier MET-20 : colonne `text` nullable,
`CHECK (livrable_id IS NULL OR livrable_id <> '')` et index `ix_documents_livrable_id` (§4.5, §5).
Invariant applicatif (`services/documents.py::verifier_livrable`). Aucune ligne touchée : la remise
à zéro de `0026` n'a laissé aucun PVFR. `downgrade` : index, contrainte et colonne supprimés.

**2026-10-19 — `0029`, incohérence `livrables_a_rattacher`.** Cahier GEN-16, MET-20 :
`ck_incoherences_nature` admet une septième nature, non bloquante (§4.9). Aucune ligne touchée ;
`downgrade` supprime les épisodes de cette nature avant de remettre l'ancien `CHECK`. Le même lot
enrichit le JSON d'étude **sans changer de version** (ajouts facultatifs, règle de MET-07 ; deux
invariants de liste resserrés, admis parce que la base est remise à zéro au déploiement, `0026`) :
`phases[].offerte` et `phases[].optionnelle`, `livrables[].phase` et `livrables[].id` (identifiant
attribué à l'écriture par `services/etudes_json.py`, jamais par le schéma), `totaux.nb_jeh_factures`
et le bloc `acompte` (`actif`, `pourcentage` de 1 à 99 inclus au centième, actif ou non — plage
resserrée le 2026-10-21, sans migration) ; les éléments client ne portent pas d'identifiant ;
numéros de phase et identifiants de livrable uniques. **Sans migration, le 2026-10-20** :
`elements_client[].phases` (liste de numéros de phase, vide par défaut, toujours en version 4), et
le livrable sans phase passe sous `phasage_incoherent`, bloquante — les épisodes
`livrables_a_rattacher` ouverts pour ce seul motif se lèvent à la resynchronisation suivante.

**2026-10-19 — `0028`, format `montant_lettres`.** Cahier GEN-18 : `ck_balises_format` admet
`montant_lettres`, un montant en toutes lettres. Aucune ligne touchée ; `downgrade` ramène les
balises de ce format à `montant` avant de remettre l'ancien `CHECK`.

**2026-10-19 — `0027`.** Cahier MET-04 amendée, §15.13 révisée : `types_document.nature`
(`text`, nullable, `UNIQUE`, `CHECK` de liste des quinze natures recopiée, `CHECK (nature IS NULL
OR nature = code)`) et table `types_document_templates` (§4.19 : PK composite, FK `CASCADE`,
`CHECK` de liste sur `type_contrat`, identifiant non vide). Les types de référence sont semés au
démarrage par le seed (§7), pas par la migration. `downgrade` : table et colonne supprimées,
templates par contrat et natures perdus, les types restent, devenus libres.
