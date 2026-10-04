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
- **Noms internes HubSpot** : la base ne stocke **jamais** les noms internes des libellés d'association (`signataire`, `signataire_decideur`, …). Elle stocke des **clés de rôle métier** (`client`, `intervenant`, `signataire`, `payeur`) ; la résolution vers les noms internes passe exclusivement par le module de mapping unique du code (MET-03).
- **Nommage des contraintes et index** : convention SQLAlchemy déclarée dans les métadonnées, appliquée par Alembic — `pk_<table>`, `uq_<table>_<colonnes>`, `fk_<table>_<colonnes>`, `ck_<table>_<nom>`, `ix_<table>_<colonnes>`.

## 3. Vue d'ensemble (ERD)

```mermaid
erDiagram
    ETUDES ||--|| ETUDES_JSON : "possède (1-1)"
    ETUDES ||--o{ DOCUMENTS : "contient"
    ETUDES ||--o{ ETUDES : "convention cadre de (BC)"
    ETUDES ||--o{ INCOHERENCES : "concernée par"
    ETUDES ||--o{ ANALYSES_PHASAGE : "analysée par"
    ETUDES ||--o{ JETONS_DEPOT : "lien de dépôt de"
    DOCUMENTS ||--o| ANALYSES_PHASAGE : "source PT de"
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
        text hubspot_contact_id "famille intervenant seulement"
    }
    TYPES_DOCUMENT {
        bigint id PK
        text code UK
        text famille "commercial, contractuel, intervenant, tresorerie, autre"
        text role_destinataire
        text template_drive_file_id
    }
    BALISES {
        bigint id PK
        bigint type_document_id FK
        text cle
        text source "chemin du contexte, NULL = a configurer"
        text format "texte, montant, date, liste"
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
        bigint document_id FK "document PT analysé"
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
| `schema_version` | `int` | `NOT NULL` | **Dénormalisé** depuis `payload.schema_version`, maintenu par l'application : chaque payload est relu avec le schéma de sa version (MET-07). Version courante : **2** (`0010`) — c'est la seule relisible, une ligne restée en `1` est refusée explicitement. Sans index (supprimé par `0007`) : aucune requête ne filtre dessus |
| `sync_source` | `text` | `NOT NULL`, `CHECK (sync_source IN ('hubspot','admin'))` | Provenance de la dernière synchronisation (MET-08) : `hubspot`, ou `admin` tant que le JSON n'a été écrit que par une édition. Une édition conserve la valeur en place |
| `sync_at` | `timestamptz` | `NOT NULL` | Horodatage de la **dernière synchronisation HubSpot** (MET-08) — pas de la dernière écriture : une édition le conserve, sans quoi elle rajeunirait des données HubSpot qu'elle n'a pas relues. Seule exception, un JSON créé par une édition avant toute synchronisation porte l'heure de cette création. La date de dernière écriture est `updated_at` |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | Date de la dernière écriture, quelle qu'en soit la voie. **Jeton de version** de l'édition (ADM-05) : `PUT /etudes/{id}/json` porte le `updated_at` lu (`updated_at_lu`) et répond `409 json_modifie_entre_temps` s'il diffère, contrôle refait sous `FOR UPDATE` |

**Validation** : la base ne garantit que la forme minimale (`jsonb` objet, non nul). La validation normative — schéma Pydantic versionné, rejet des écritures invalides, recalcul des champs calculés — est **applicative** (DATA-01, MET-06, MET-07) ; aucune écriture ne doit contourner l'API. `schema_version`, `sync_source` et `sync_at` reflètent les métadonnées portées par le `payload` : l'application les maintient cohérentes à chaque écriture.

### 4.3 `types_document`

Référentiel configurable des types de documents (§5.3, §8.3 du cahier).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `code` | `text` | `NOT NULL`, `UNIQUE` | Code court (`PC`, `NDA`, `CE`, `CC`, `BC`, `AV`, `RM`, `ARM`, `FA`, `FI`, `FS`, `PT`, …) |
| `libelle` | `text` | `NOT NULL` | Libellé affiché |
| `famille` | `text` | `NOT NULL`, `CHECK (famille IN ('commercial','contractuel','intervenant','tresorerie','autre'))` | Famille de document (§5.3 du cahier). **Elle décide du comportement, pas le code** : seuls les types de la famille `intervenant` portent un intervenant sur leurs documents (MET-16, §4.5). Élargie de trois à cinq valeurs par `0011` |
| `role_destinataire` | `text` | `NOT NULL`, `CHECK (role_destinataire IN ('client','intervenant','signataire','payeur'))` | **Clé de rôle métier** (§2) — jamais le nom interne HubSpot (MET-03, MET-05) |
| `template_drive_file_id` | `text` | `NULL` | Fichier template dans `ETIC Docs/Templates` (ADM-03) ; nul tant qu'aucun template n'est associé |
| `actif` | `boolean` | `NOT NULL DEFAULT true` | Désactivation logique (ADM-03) — jamais de suppression d'un type référencé |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

### 4.4 `balises`

Définition des balises d'un type de document (§8.3 du cahier). Une balise s'écrit `{{cle}}` dans le template et porte, depuis `0014`, sa **source** et son **format** (GEN-02, ADM-03).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `type_document_id` | `bigint` | `NOT NULL`, FK → `types_document(id)` `ON DELETE CASCADE` | |
| `cle` | `text` | `NOT NULL` ; `UNIQUE (type_document_id, cle)` | Nom de la balise tel qu'il figure dans le template |
| `description` | `text` | `NULL` | Aide à la saisie / documentation de la balise |
| `source` | `text` | `NULL`, `CHECK (source IS NULL OR source <> '')` | **Chemin de la donnée** dans le contexte d'étude (GEN-01) ou le contexte intervenant (GEN-07) : `dates.signature`, `phases[1].titre`, `intervenant.nom`. La base n'en vérifie que la non-vacuité : la grammaire des chemins vit dans le code (`services/resolution_balises.py`), seul endroit qui connaisse le catalogue, et un `CHECK` ne pourrait que diverger. **Nulle = balise à configurer** : la génération refuse alors le document en la nommant (GEN-04), plutôt que d'y laisser un `{{…}}` |
| `format` | `text` | `NOT NULL DEFAULT 'texte'`, `CHECK (format IN ('texte','montant','date','liste'))` | Format de rendu (§2). `texte` rend la valeur telle quelle, `montant` en euros (`1 800,00 €`), `date` en français (`15 décembre 2026`), `liste` une ligne par élément. Le couple source + format est vérifié **à l'enregistrement** (ADM-03) : une date sur une liste de phases est refusée là, pas à la génération, où le template serait déjà copié sur le Drive |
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
| `hubspot_contact_id` | `text` | `NULL`, `CHECK (hubspot_contact_id IS NULL OR hubspot_contact_id <> '')` | Intervenant **désigné** par un document intervenant (MET-16, §5.3 du cahier), par son identifiant de contact HubSpot. Indexé : filtre intervenant de l'explorateur (ADM-01, DATA-02). Aucun nom, aucune adresse, aucune date de naissance, aucun numéro de sécurité sociale (MET-18, NFR-05, §10) |
| `pdf_drive_file_id` | `text` | `NULL`, `UNIQUE`, `CHECK (pdf_drive_file_id IS NULL OR pdf_drive_file_id <> '')` | Identifiant Drive du **PDF exporté** du document (GEN-05), produit à la demande, à côté de lui. Une colonne plutôt qu'une seconde ligne : le PDF n'est pas un document de plus dans l'explorateur ni dans la carte, c'est une autre forme du même document, qui partage son type, son étude, son intervenant et son statut. `UNIQUE` comme `drive_file_id` : un fichier n'est le PDF que d'un seul document — un second export met l'ancien à la corbeille et réécrit la colonne, Drive tolérant les homonymes |
| `origine` | `text` | `NOT NULL DEFAULT 'importe'`, `CHECK (origine IN ('importe','genere'))` | Ce qui a fait entrer le fichier dans ETIC Docs : import manuel (ADM-02) ou génération (GEN-03). **Deux usages, et aucun autre** : GEN-06 ne remplace un brouillon que si ETIC Docs l'a produit — un fichier déposé par un membre ne part pas à la corbeille parce qu'on régénère son type —, et GEN-05 n'exporte que ce qui est exportable, un `.docx` ou un PDF importé n'étant pas un document natif Google |
| `created_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

`ON DELETE RESTRICT` : on ne supprime ni une étude ni un type tant que des documents les référencent — la suppression de documents est un acte explicite, journalisé.

**Régénération et PDF** (GEN-05, GEN-06) : la régénération d'un **brouillon généré** réécrit `drive_file_id`, `nom_fichier` et remet `pdf_drive_file_id` à `NULL` **sur la même ligne** — « le nouveau prend sa place » au sens littéral, l'identifiant du document ne change pas et son historique d'audit reste d'un seul tenant. L'ancien fichier et son PDF partent à la **corbeille** du Drive (récupérables, jamais supprimés définitivement : le compte de service n'en a pas le droit — INT-05 — et une compensation après échec ne doit pas être irréversible). La régénération d'un document `envoye` ou `signe`, elle, **insère une nouvelle ligne** après confirmation explicite, l'ancienne restant intacte. L'ordre des écritures est celui de NFR-06 : la corbeille de l'ancien fichier suit le `commit` de la nouvelle référence, jamais l'inverse (`services/generation.py`).

**Limite connue, non fermée.** Aucune contrainte d'unicité ne porte sur `(etude_id, type_document_id)`, et la génération ne pose pas de verrou : **deux générations simultanées** du même type sur la même étude ne se voient pas l'une l'autre et insèrent **deux brouillons**, chacun avec son fichier sur le Drive. Ce n'est pas une corruption — les deux lignes sont complètes et cohérentes —, et la fenêtre est celle d'un double clic ou de deux utilisateurs au même instant. Une contrainte d'unicité ne serait pas la bonne réponse : plusieurs documents d'un même type sur une étude sont légitimes (avenants, factures), et GEN-06 distingue déjà le remplacement d'un brouillon généré de la création d'une nouvelle ligne. Le point est **ouvert** ; aucune route ne supprime un document (§10), le brouillon en trop se traite donc hors application — ou se laisse vivre, un brouillon n'engageant rien.

**Invariant applicatif de `hubspot_contact_id`** (MET-16) : renseigné exactement pour les documents dont le type appartient à la famille `intervenant` (§4.3), nul pour tous les autres. La base **ne peut pas** le garantir — la famille vit sur `types_document`, et un `CHECK` ne franchit pas la table ; un déclencheur coûterait plus qu'il ne rapporterait pour un invariant que toutes les écritures traversent déjà. Il est tenu par `services/documents.py`, avant tout dépôt sur le Drive : un RM sans intervenant, un RM pour un contact absent du bloc Personnes du JSON d'étude, ou un intervenant posé sur une convention ou une facture sont refusés en `422` sur ce champ. Le `CHECK` de la base dit seulement qu'un identifiant présent n'est pas vide — sans quoi « pas d'intervenant » aurait deux formes.

### 4.6 `liaisons_compte`

Association `hubspot_user_id ↔ membre ETIC Members` établie par rapprochement automatique dans l'annuaire — sur `hubspot_id` ou sur l'e-mail — ou par liage SSO confirmé (AUTH-04, AUTH-05).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `hubspot_user_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant utilisateur HubSpot issu de la requête signée |
| `membre_id` | `text` | `NOT NULL`, `UNIQUE` | Identifiant du membre côté ETIC Members, tel que fourni par le SSO — un membre ↔ un utilisateur HubSpot |
| `methode` | `text` | `NOT NULL`, `CHECK (methode IN ('rapprochement_email','rapprochement_hubspot_id','sso'))` | Mode d'établissement de la liaison : rapprochement automatique sur `hubspot_id` (repris dans l'audit sous `details.critere`), ou liage SSO. `rapprochement_email` n'est plus écrit depuis le 2026-09-21 (l'e-mail n'est plus un critère, AUTH-04) mais reste admis pour les lignes existantes. Les liaisons rapprochées sur `hubspot_id` avant `0006` restent en `rapprochement_email` : seul l'audit dit leur critère réel |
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
| `action` | `text` | `NOT NULL` | Vocabulaire applicatif stable (`services/audit.py::ACTIONS_CONNUES`, liste ouverte) : `document.import`, `document.statut`, `document.generation`, `document.export_pdf`, `retribution.confirmation`, `json.edition`, `json.resynchronisation`, `type.modification`, `compte.liage`, `parametre.modification`, `etude.creation`, `etude.alignement_hubspot`, `etude.rattachement`, `incoherence.detection`, `incoherence.levee`, `phasage.depot`, `phasage.analyse`, `phasage.contexte`, `phasage.reverification`, `phasage.application`, `phasage.abandon` |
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

**Valeur libre, sauf pour les clés que le code lit** : leur valeur est validée à l'écriture (`services/parametres.py`), un refus répond `422` — accepter une valeur que le traitement ignorerait ensuite laisserait croire à un réglage sans effet. Le seed (`seeds/seed.py`, *create-only*) pose les clés dont le code porte déjà le repli, et n'invente pas les autres :

| Clé | Valeurs admises | Seed | Lu par |
|---|---|---|---|
| `seuil.fraicheur_heures` | nombre d'heures strictement positif (`true` n'en est pas un) | `24` | Seuil au-delà duquel la fraîcheur d'un JSON d'étude est affichée comme périmée (MET-08, HUB-04, ADM-05) ; repli sur 24 h si la clé manque |
| `pourcentage.frais_gestion_defaut` | **pourcentage** du prix total signé, frais compris, de 0 inclus à 100 exclu (`15` = 15 %) | `15` (seed et repli du code) | Frais de gestion appliqués quand ni la carte ni la transaction HubSpot ne fixent le montant (ADM-04, §5.4.4 du cahier, décision §15.8 amendée le 2026-10-04) ; le JSON d'étude en reçoit le **montant** en euros. Sans prix connu, le montant reste vide |
| `pourcentage.eco_participation_defaut` | idem | `3` | Éco-participation, même règle |
| `ia.cle_api` | chaîne de 16 à 500 caractères — **secret** (voir ci-dessous) | *(aucun)* | Clé API du fournisseur d'IA (ADM-04, INT-09) ; absente ou illisible, l'analyse du phasage est refusée explicitement |
| `ia.modele` | identifiant de modèle (lettres, chiffres, `.`, `_`, `-`, sans espace) | `claude-opus-5` | Modèle du fournisseur d'IA (INT-09) ; repli sur `claude-opus-5` si la clé manque |

**Secret d'intégration** (NFR-02, amendement du 2026-09-18) : la valeur d'une clé secrète n'est **jamais** stockée en clair. Elle est rangée sous la forme `{"chiffre": "v1.…", "apercu": "sk-ant…"}` — AES-256-GCM, clé dérivée de `ENCRYPTION_KEY` par HKDF avec un contexte propre aux paramètres (distinct de celui des jetons de `sessions_admin`, §4.10), chiffré **lié à sa clé de paramètre** : recopié sous une autre clé, il ne se déchiffre pas. En **écriture seule** : l'API n'en rend que `{"secret": true, "apercu": "…"}`, le journal d'audit n'en garde ni le clair ni le chiffré (`[REDIGE]`, NFR-04), et le clair ne se relit que par `services/parametres.py::cle_api_ia`, pour l'appel sortant. Une `ENCRYPTION_KEY` changée rend le secret illisible : il se ré-enregistre, il ne se répare pas.

Toute autre clé reste libre (« extensible au fil du développement », ADM-04). La création passe par `POST /api/v1/parametres` (`409` si la clé existe), la modification par `PUT /api/v1/parametres/{cle}`.

### 4.9 `incoherences`

Écarts constatés entre une étude et sa transaction HubSpot (§5.1.1 du cahier), y compris ceux que crée une correction libre du JSON d'étude (MET-17). Une ligne par **épisode** : ouverte à la détection, `levee_at` renseigné quand la cause disparaît. Une ligne levée n'est jamais rouverte — une nouvelle détection ouvre un nouvel épisode. La correction se fait dans HubSpot — quand HubSpot est déjà juste, l'étude peut en outre être alignée sur sa transaction ou rattachée à une autre (§5.1.1 du cahier), ce qui lève l'épisode. `json_divergent` et `phasage_incoherent` sont **portées par la donnée** : elles sont recalculées à chaque édition du JSON et à chaque resynchronisation, et se lèvent dès que la valeur cesse de diverger. `phasage_incoherent` cite dans `details.controles` les contrôles en échec (`services/coherence_json.py::controles_phasage_en_echec`) : `intervenant_non_associe`, `total_jeh`, `repartition_jeh_phase` (somme des JEH des intervenants d'une phase différente des JEH de la phase, ou intervenant cité deux fois — contrôle interne au JSON, sans contrepartie HubSpot) et `prix_total`. Ouverte **seule**, elle ne refuse pas les actions de phasage (exception à MET-10 du 2026-10-04, `services/synchronisation_action.py::NATURES_TOLEREES`), mais toujours la génération, la rétribution et l'import.

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | |
| `nature` | `text` | `NOT NULL`, `CHECK (nature IN ('identifiant_en_double','numero_divergent','type_contradictoire','transaction_introuvable','json_divergent','phasage_incoherent'))` | Identifiant déjà pris par l'étude d'une autre transaction ; transaction renommée (MET-15) ; type de contrat contradictoire ; transaction supprimée ou fusionnée dans HubSpot (migration `0008`) ; JSON d'étude corrigé par un administrateur qui ne correspond plus à la transaction, et blocs de provenance phasage en échec sur les contrôles de cohérence (MET-17, migration `0010`) |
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

Aucune table : le numéro est resté libre quand `analyses_phasage` et `jetons_depot` ont été rédigées, et les renvois à §4.14 et §4.15 (migration `0013`, modèles) sont gardés tels quels.

### 4.14 `analyses_phasage`

Analyse du phasage technique d'une étude, du dépôt du PDF à son application (§5.6 du cahier, PHA-01 à PHA-07). État **persisté** : la carte et l'admin suivent l'analyse en relisant cette ligne, jamais en attendant le fournisseur d'IA (PHA-03, NFR-10).

| Colonne | Type | Contraintes | Description |
|---|---|---|---|
| `id` | `bigint` | PK, identity | Repris dans le bloc `phasage` du JSON d'étude à l'application (§5.4.1) |
| `etude_id` | `bigint` | `NOT NULL`, FK → `etudes(id)` `ON DELETE CASCADE` | |
| `document_id` | `bigint` | `NULL`, FK → `documents(id)` `ON DELETE SET NULL` | Document de type **PT** déposé sur le Drive (PHA-01) — la source analysée. `NULL` seulement si ce document a disparu du référentiel : l'analyse reste lisible, son résultat ne se recalcule plus |
| `etat` | `text` | `NOT NULL`, `CHECK` | `en_cours`, `incomplete`, `en_attente`, `prete`, `appliquee`, `abandonnee`, `echouee` (PHA-03) |
| `resultat` | `jsonb` | `NULL` | Résultat d'extraction conservé, conforme à `schemas/extraction_phasage.ExtractionPhasage` (PHA-02). C'est lui que « revérifier » recontrôle sans nouvel appel et que « compléter » renvoie au fournisseur (PHA-05) |
| `rapprochement` | `jsonb` | `NOT NULL` | Rapprochement des intervenants au dernier contrôle : `[{"nom": <tel que le document l'écrit>, "hubspot_contact_id": …}]`. Conservé pour que l'aperçu (PHA-06) se construise sans rappeler HubSpot ; les noms viennent du **PDF**, pas du CRM (NFR-05) |
| `ecarts` | `jsonb` | `NOT NULL` | Écarts avec la transaction au dernier contrôle (PHA-04) : `[{"ecart": …, "valeurs": {"etic_docs": …, "hubspot": …}}]`. Vide quand le résultat concorde |
| `contextes` | `jsonb` | `NOT NULL` | Contextes complémentaires rédigés par les utilisateurs (PHA-05), dans l'ordre : `[{"texte": …, "membre_id": …, "ajoute_le": …}]` |
| `erreur` | `jsonb` | `NULL` | Ce qui bloque, quand quelque chose bloque : `{"code": …, "message": …}`, message déjà rédigé pour l'utilisateur (NFR-06) |
| `nom_fichier` | `text` | `NOT NULL` | Nom du PDF analysé, recopié dans le bloc `phasage` du JSON à l'application |
| `membre_id` | `text` | `NOT NULL` | Membre à l'origine du dépôt (`membre_id` d'ETIC Members, jamais un nom — NFR-05) |
| `modele` | `text` | `NULL` | Modèle réellement servi au dernier appel au fournisseur (PHA-07) |
| `nb_appels_ia` | `integer` | `NOT NULL` | Nombre d'appels au fournisseur pour cette analyse |
| `consommation_entree` | `integer` | `NOT NULL` | Cumul, tous appels confondus (PHA-07) |
| `consommation_sortie` | `integer` | `NOT NULL` | Idem |
| `applique_le` | `timestamptz` | `NULL` | Instant de l'application confirmée (PHA-06) |
| `created_at` / `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` | |

**Une seule analyse ouverte par étude** (PHA-03), et c'est la base qui le tient : l'index unique **partiel** `uq_analyses_phasage_ouverte` sur `etude_id`, restreint aux états ouverts (`en_cours`, `incomplete`, `en_attente`, `prete`). Un index partiel plutôt qu'une contrainte d'unicité : les états terminaux doivent pouvoir s'accumuler sans limite, les analyses closes étant conservées pour la traçabilité (§9.4 du cahier, PHA-07). Deux dépôts simultanés se départagent dessus, quel que soit le nombre de workers.

**Redémarrage** : au `lifespan`, toute analyse restée `en_cours` passe à `echouee` — sa tâche de fond vivait dans un processus qui n'existe plus (PHA-03, NFR-06). C'est le seul état qui ne survit pas à un redémarrage, et l'étude n'en reste pas bloquée.

Les listes et les compteurs sont `NOT NULL` **sans valeur par défaut côté base** : c'est le modèle qui les pose (`default=list`, `default=0`). Un défaut serveur que le modèle ne déclarerait pas ferait dériver `alembic check` sans rien apporter — rien n'insère dans cette table hors de l'ORM.

**Le PDF n'est pas ici** : il vit sur le Drive (INT-04), désigné par `document_id`. « Compléter » le relit à ce moment-là plutôt que de garder plusieurs mégaoctets en base pour un usage qui n'aura peut-être jamais lieu.

**Minimisation (NFR-05)** : le résultat porte les prénoms et noms **lus dans le PDF** — c'est le document, pas l'annuaire — et le rapprochement n'ajoute que des identifiants de contact. Rien du CRM n'entre ici.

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
| `documents` | `uq_documents_drive_file_id` | unique B-tree | Unicité de la référence Drive |
| `documents` | `uq_documents_pdf_drive_file_id` | unique B-tree | Unicité du PDF exporté (GEN-05) : un fichier n'est le PDF que d'un seul document. `NULL` n'est pas contraint — autant de documents sans PDF que nécessaire |
| `balises` | `uq_balises_type_cle` | unique B-tree composite | Unicité de la clé par type |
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
| `jetons_depot` | `uq_jetons_depot_nonce_hash` | unique B-tree | Réclamation du lien de dépôt — usage unique (AUTH-09) |
| `jetons_depot` | `ix_jetons_depot_etude_id` | B-tree | Liens d'une étude ; purge à la suppression d'une étude |
| `jetons_depot` | `ix_jetons_depot_expire_at` | B-tree | Purge des liens échus |

Les dates du JSON d'étude sont stockées au format ISO 8601 (`AAAA-MM-JJ`) : l'ordre lexicographique des expressions indexées coïncide avec l'ordre chronologique, ce qui rend les filtres par plage efficaces sans colonne dédiée.

**Expression indexée, requête identique.** PostgreSQL n'utilise un index d'expression que si la requête porte exactement la même expression : `services/etudes.py` écrit `payload -> 'dates' ->> 'signature'` en littéraux SQL, pas en paramètres liés. La suite de tests exécute cette expression telle quelle sur SQLite, qui ne connaît les opérateurs `->` / `->>` qu'à partir de la **version 3.38** : les tests exigent donc SQLite ≥ 3.38. Seul le filtre intervenant a un équivalent propre à SQLite (`json_each`), `@>` n'y existant pas.

**Noms des intervenants.** Le filtre intervenant porte sur un identifiant de contact ; pour qu'un membre choisisse un nom, `GET /api/v1/etudes/intervenants` liste les identifiants cités par les JSON d'étude et lit leurs `firstname` / `lastname` **en direct dans HubSpot**, à chaque appel. Ces noms ne sont **jamais stockés** (§10) ; HubSpot indisponible, la liste est servie sans eux.

## 6. Machine à états des statuts de document

Valeurs autorisées par le `CHECK` de `documents.statut` : `brouillon`, `envoye`, `signe` (DATA-03, INT-06).

```
brouillon ──► envoye ──► signe
```

- Les **transitions** sont contrôlées par la machine à états **applicative** : toute transition non listée est rejetée (DATA-03). La base garantit le domaine de valeurs ; l'application garantit les transitions.
- Tout changement de statut est journalisé dans `evenements_audit` (`action = document.statut`, NFR-04).
- **Extension** : l'ajout d'une valeur (DATA-03 : statuts extensibles) se fait par migration du `CHECK` et mise à jour de la machine à états, sans refonte. La décision §15.3 du cahier n'en ajoute pas : le statut d'un document importé est choisi parmi les valeurs existantes.

## 7. Données d'initialisation (seed)

Le seed est porté par des **migrations de données Alembic** (rejouables en environnement neuf) et fournit le référentiel exigé par MET-04 et MET-05 — **douze types** après `0011` :

| `code` | `libelle` | `famille` | `role_destinataire` | `actif` | Migration |
|---|---|---|---|---|---|
| `PC` | Proposition commerciale | `commercial` | `client` | `true` | `0011` |
| `NDA` | Accord de confidentialité | `contractuel` | `signataire` | `true` | `0011` |
| `CE` | Convention d'étude | `contractuel` | `signataire` | `true` | `0002` |
| `CC` | Convention cadre | `contractuel` | `signataire` | `true` | `0002` |
| `BC` | Bon de commande | `contractuel` | `signataire` | `true` | `0002` |
| `AV` | Avenant | `contractuel` | `signataire` | `true` | `0011` |
| `RM` | Récapitulatif de mission | `intervenant` | `intervenant` | `true` | `0011` |
| `ARM` | Avenant au récapitulatif de mission | `intervenant` | `intervenant` | `true` | `0011` |
| `FA` | Facture d'acompte | `tresorerie` | `payeur` | `true` | `0002` |
| `FI` | Facture intermédiaire | `tresorerie` | `payeur` | `true` | `0002` |
| `FS` | Facture de solde | `tresorerie` | `payeur` | `true` | `0002` |
| `PT` | Phasage technique | `autre` | `intervenant` | `true` | `0011` |

`role_destinataire` porte des **clés de rôle métier** (§2) : `signataire` y désigne le signataire des documents légaux, dont le nom interne HubSpot est `signataire_decideur` (MET-03, §5.2 du cahier). `PT` (phasage technique) est un document de travail **jamais généré** (§5.3 du cahier) : il est référencé comme un document d'étude, et le rôle qu'il porte est celui de l'intervenant qui l'a rédigé.

`template_drive_file_id` est nul au seed : l'association d'un template se fait dans l'admin (ADM-03). Les balises ne sont pas seedées. `seeds/seed.py` rejoue les fonctions *create-only* des deux migrations plutôt que de recopier la liste : une seule définition du référentiel dans le dépôt.

## 8. Migrations Alembic

- **Une seule tête** de révision ; toute divergence est fusionnée avant merge.
- Les migrations générées par autogénération sont **relues et ajustées à la main** (les index d'expression et les migrations de données ne sont pas autogénérés).
- Chaque migration est **réversible** (`downgrade` implémenté) sauf impossibilité documentée dans la migration.
- Les **index exigés par DATA-02** figurent explicitement dans les migrations (critère d'acceptation).
- Convention de nommage des contraintes déclarée dans les métadonnées SQLAlchemy (§2) — les noms sont stables et prévisibles.
- Toute migration modifiant le schéma met à jour **ce document dans le même commit** (tables, ERD, index).
- Migration de **version du schéma JSON** (MET-07) : procédure documentée avec la migration concernée — mise à jour du modèle Pydantic, migration de données des `payload`, incrément de `schema_version`. Procédure normative : docstring de `backend/app/schemas/etude_json/__init__.py`. Le critère est unique — *tout payload déjà écrit dans la version N reste lisible par le module N* :
  - un **ajout optionnel avec valeur par défaut** reste dans la même version, module modifié en place : les payloads antérieurs se relisent avec la valeur par défaut, sans migration de données. Ce fut le cas de `etude.type_contrat`, `etude.titre` et du bloc `transaction`, ajoutés à la v1 publiée ;
  - tout **changement cassant** — champ rendu requis, suppression, renommage, resserrement d'un type ou d'une contrainte, changement de sens d'un champ — impose une **nouvelle version** (module renommé, conversion pure, migration Alembic de données des `payload` et de `schema_version`) ; les champs requis de la version publiée sont figés par un test (`test_met07_les_champs_requis_de_la_v2_publiee_sont_figes`) ;
  - **une seule version est relisible à la fois** : celle du paquet. Une version remplacée est convertie **une fois** par sa migration, puis plus aucun code ne la lit (règle du dépôt : pas de code de compatibilité). Conséquence de déploiement : tant que la migration n'a pas tourné, une ligne restée dans l'ancienne version est refusée à la lecture par un `json_schema_invalid` explicite (« version de schéma inconnue »). La migration est un **prérequis de mise en service**, pas une opération de fond différable ;
  - la **fonction de conversion vit dans la migration**, pas dans le paquet : elle est un instantané, comme les tables décrites dans les migrations. La placer dans le module de schéma la ferait disparaître au passage de version suivant, et `alembic upgrade head` échouerait alors à l'import sur une base neuve. Elle est pure — aucun accès base, aucun import de `app.*` — et testée à ce titre (`tests/test_etude_json_migration.py`, qui charge le module de migration par son chemin et revalide sa sortie avec le schéma courant) ;
  - **retour arrière du code non supporté après un ajout** : `extra="forbid"` rend les payloads réécrits depuis l'ajout illisibles par un code qui ne connaît pas la nouvelle clé (`json_schema_invalid`). Revenir en arrière suppose de retirer d'abord ces clés des `payload` par une migration de données écrite pour l'occasion — c'est ce que fait le `downgrade` de `0010`, avec la perte qu'il documente.

## 9. Rôles PostgreSQL et immuabilité de l'audit

Deux rôles distincts, identifiants fournis par variables d'environnement (NFR-02, NFR-03). En production ils sont provisionnés sur ETIC Data (depuis le 2026-08-30), avec `ALTER DEFAULT PRIVILEGES` owner→app en place — les tables créées par une migration sont donc immédiatement utilisables en DML par le runtime, sans `GRANT` manuel. En développement, c'est `configs.init_roles` de `docker-compose.yml` qui rejoue le même dispositif dans le conteneur `postgres` :

| Rôle | Usage | Droits |
|---|---|---|
| `eticdocs_owner` | Migrations Alembic (CI/déploiement) | Propriétaire du schéma : DDL + DML |
| `eticdocs_app` | Application (FastAPI) | DML sur les tables métier ; sur `evenements_audit` : **`INSERT` et `SELECT` uniquement** |

La restriction `INSERT`/`SELECT` sur `evenements_audit` garantit **au niveau base** que le journal d'audit n'est pas modifiable via l'application (NFR-04), en complément de l'absence d'endpoint de modification.

**Où elle est posée** : dans la migration **`0001_initial`**, immédiatement après la création de la table (`REVOKE UPDATE, DELETE, TRUNCATE` puis `GRANT SELECT, INSERT`), conditionnée au dialecte PostgreSQL — la suite de tests tourne sur SQLite. Ce n'est pas un choix esthétique : le script d'initialisation du conteneur PostgreSQL (`docker-compose.yml`, `configs.init_roles`) ne peut pas la poser, puisqu'il s'exécute à la création du volume, avant que la table n'existe. Si le rôle `eticdocs_app` est absent (poste de développement à rôle unique), la migration **n'échoue pas** mais émet un `WARNING` — visible dans la sortie d'Alembic et dans le journal du serveur PostgreSQL. Un tel avertissement signifie que NFR-04 n'est **pas** garanti au niveau base, et doit être traité.

*Vérification en recette* : avec le rôle `eticdocs_app`, `UPDATE`, `DELETE` et `TRUNCATE` sur `evenements_audit` doivent tous répondre `ERROR: permission denied for table evenements_audit`, tandis que `INSERT` et `SELECT` fonctionnent. Cette vérification est **automatisée** par le job « 5 · Migrations PostgreSQL » de la CI (`.github/scripts/migrations_postgres.py`), sur une base provisionnée comme ETIC Data ; elle reste à faire une fois sur ETIC Data même (`\dp evenements_audit`), où la CI n'a pas accès.

## 10. Données personnelles (revue NFR-05)

Revue des champs à caractère personnel stockés, conformément au principe de minimisation :

| Donnée | Table / champ | Finalité | Base de minimisation |
|---|---|---|---|
| Identifiants de contacts HubSpot | `etudes_json.payload` : bloc Personnes, **et** `phases[*].intervenants[*]`, dont se déduit `totaux.jeh_par_intervenant[*]` | Rattacher intervenants et clients à l'étude ; répartir les JEH d'une phase entre ses intervenants ; requêtes ultérieures | Référence pseudonymisée — aucune réplication des fiches CRM (nom, email, téléphone restent dans HubSpot ; le filtre intervenant de la liste des études lit prénom et nom à la demande, sans les stocker, §5). **Deux régimes** : le bloc Personnes suit HubSpot — reconstruit depuis les associations de la transaction à chaque resynchronisation, que déclenchent aussi chaque import et chaque création d'étude ; les intervenants des phases suivent le **phasage** — posés par l'application d'une analyse (PHA-06) et **préservés** par la resynchronisation. Les totaux sont recalculés depuis les phases à chaque écriture. Voir l'étape 0 de la procédure |
| Identifiant de contact HubSpot (copie) | `analyses_phasage.rapprochement[*].hubspot_contact_id` ; `incoherences.details` et `evenements_audit.details` d'une incohérence `phasage_incoherent` dont le contrôle `intervenant_non_associe` échoue (identifiants cités par les phases sans être associés à la transaction) | Aperçu du rapprochement avant application (PHA-04, PHA-06) ; dire quel intervenant n'est plus associé | Référence pseudonymisée. Le rapprochement est conservé avec l'analyse, sans limite de durée — étape 5 *bis* ; la copie d'audit d'une incohérence l'est aussi (§9) — étapes 0 et 6 |
| Identifiant de contact HubSpot | `documents.hubspot_contact_id` **et ses copies** dans `evenements_audit.details` des entrées `document.import`, `document.generation` et `retribution.confirmation` | Désigner l'intervenant d'un document intervenant (MET-16) ; filtre intervenant de l'explorateur (ADM-01) | Référence pseudonymisée, **seul champ écrit** : prénom et nom sont lus dans HubSpot le temps de nommer le dossier Drive `…/Intervenants/<Prénom Nom>` (INT-03) et ne sont persistés nulle part (MET-18). Contrairement au bloc Personnes, cette valeur **ne suit pas** HubSpot : elle date l'import et ne se corrige pas par resynchronisation — voir l'étape 5 de la procédure |
| `hubspot_user_id` | `liaisons_compte` | Attribuer les requêtes de la carte à un membre | Identifiant technique seul. L'email de rapprochement n'est **ni persisté en base, ni écrit dans les journaux** : HubSpot l'ajoute à chaque appel de la carte (`userEmail`), et le log d'accès du serveur l'écrivait en clair jusqu'au masquage des query strings (`core/logging.py`, 2026-09-18) |
| `membre_id` | `liaisons_compte`, `evenements_audit.acteur_id`, `sessions_admin` | Droits, traçabilité des actions, session de l'admin | Identifiant technique seul ; identité résolue à la demande auprès d'ETIC Members |
| E-mail HubSpot, `hubspot_user_id` | `jetons_liage` | Montrer, sur la page de confirmation du liage, quel utilisateur HubSpot va être lié — un lien transmis par un tiers doit se reconnaître | **Transitoire** : quelques minutes au plus (§4.11). Supprimé à la confirmation, à l'annulation ou à l'abandon, et purgé à l'échéance ; jamais dans le lien, le cookie ni les journaux |
| *(aucune)* | `empreintes_requetes_carte` | Anti-rejeu des actions de la carte (NFR-09) | Une empreinte de signature et une échéance : **rien de personnel**, aucune identité HubSpot, aucun chemin ni corps de requête. Mentionnée ici pour que la revue soit exhaustive (§4.12) |
| **Prénoms et noms d'intervenants** | `analyses_phasage.resultat` (intervenants des phases) et `analyses_phasage.rapprochement` | Rapprocher chaque personne citée par le phasage avec un contact « Intervenant.e » de la transaction (PHA-04) ; montrer le rapprochement dans l'aperçu avant confirmation (PHA-06) | **Première table qui stocke des noms de personnes** — et ils ne viennent pas du CRM : ils sont **lus dans le PDF du phasage**, rédigé par l'intervenant. Le JSON d'étude, lui, n'en reçoit aucun : l'application n'y écrit que des identifiants de contact (MET-18). Conservation **illimitée** (§9.4 du cahier), les analyses closes étant gardées pour la traçabilité (PHA-07) — voir l'étape 5 *bis* de la procédure |
| Texte libre rédigé par un membre | `analyses_phasage.contextes[].texte` | Contexte complémentaire soumis au fournisseur d'IA pour lever un manque (PHA-05) | Saisi par un membre, conservé pour expliquer pourquoi un résultat a changé d'un appel à l'autre (PHA-07). **Jamais recopié dans le journal d'audit**, qui n'en porte que la longueur : le journal est lisible par tout `manage` et conservé sans limite. Peut contenir un nom de personne si son auteur en écrit un |
| `membre_id` | `analyses_phasage.membre_id`, `analyses_phasage.contextes[].membre_id`, `jetons_depot.membre_id` | Attribuer un dépôt, un contexte et un lien de dépôt à leur auteur (AUTH-09, PHA-07) | Identifiant technique seul ; identité résolue à la demande auprès d'ETIC Members. `jetons_depot` est **transitoire** : quinze minutes au plus (§4.15) |
| Noms de fichiers | `analyses_phasage.nom_fichier` (copie de `documents.nom_fichier` du PT déposé) | Dire quel fichier une analyse a analysé, même si son document a disparu ; renseigner le bloc `phasage` du JSON à l'application | Mêmes réserves que `documents.nom_fichier` ci-dessous ; conservée avec l'analyse, sans limite de durée |
| Noms de fichiers | `documents.nom_fichier` **et ses copies** dans `evenements_audit.details` des entrées `document.import`, `document.generation` et `document.export_pdf` | Identification des documents ; preuve de ce qui a été importé ou généré | Peut contenir des noms de personnes selon les conventions de nommage — **pour un import seulement** : un document **généré** est nommé `<identifiant> - <code> - <libellé du type>` par le serveur (`services/generation.py::nom_fichier_genere`), sans aucune donnée de personne, **y compris pour un document intervenant** — c'est le dossier `…/Intervenants/<Prénom Nom>` qui désigne la personne (INT-03), et lui seul. La copie d'audit est **conservée à vie** (§9) : voir l'étape 6 de la procédure |
| Nom de transaction | `etudes.titre` ; `incoherences.details`, `evenements_audit.details` des entrées `incoherence.*` | Libellé de l'étude ; dire quoi corriger dans HubSpot | Donnée commerciale (borné à 120 caractères dans les incohérences), pas personnelle — sauf si le nom de la transaction contient un nom de personne. `etudes.titre` suit HubSpot à chaque resynchronisation ; la copie d'audit, non |
| **Aucune** — civilité, prénom, nom, e-mail, adresse, code postal, date de naissance, nationalité, numéro de sécurité sociale d'un **intervenant** | *(nulle part)* | Remplir un récapitulatif de mission ou son avenant (GEN-07) | **Lues dans HubSpot au moment de la génération, jamais persistées** (MET-18, NFR-05). Elles vivent dans un objet en mémoire (`schemas/contexte.py::ContexteIntervenant`), le temps d'une requête, et n'existent ensuite que dans le **document produit sur le Drive**. Trois garde-fous exécutables plutôt qu'une intention : elles sont demandées par un tuple de propriétés **distinct** de celui de la synchronisation (`integrations/hubspot.py::PROPRIETES_CONTACT_GENERATION`), la fonction qui les lit ne reçoit **pas** de session de base et ne journalise rien, et aucun schéma de sortie de l'API ne porte ce modèle. `tests/test_contexte_intervenant.py` sème des valeurs témoins, agrège le contexte, puis balaie **toutes les colonnes de toutes les tables** et les journaux en `DEBUG` |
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
| 5 *bis* | **Analyses de phasage** : `SELECT id, etude_id, nom_fichier FROM analyses_phasage WHERE resultat::text ILIKE '%<nom>%' OR rapprochement::text ILIKE '%<nom>%' OR rapprochement @> '[{"hubspot_contact_id":"<id>"}]'` liste les analyses qui citent la personne, par son nom ou par son identifiant de contact (lecture séquentielle : aucun index sur ces colonnes, la table est petite). Leur `resultat` et leur `rapprochement` portent son prénom et son nom, **lus dans le PDF**, et le rapprochement son identifiant ; les vider (`UPDATE … SET resultat = NULL, rapprochement = '[]'`) rend l'analyse inexploitable mais conserve sa trace (état, dates, consommations). Traiter aussi le **PDF du phasage** sur le Drive avec les autres fichiers de l'étape 5 : c'est lui la source. Un contexte complémentaire (`contextes`) peut également citer la personne | **SQL direct** (rôle `eticdocs_owner`) + **Console Drive** | **Non** — aucune route ne le fait ; consigner l'exécution hors application |
| 6 | **Journal d'audit : rien n'est effacé.** Les entrées restent — identifiants techniques, `hubspot_user_id` recopié dans `details` des entrées `compte.liage`, **`nom_fichier` recopié dans `details` des entrées `document.import`**, nom de transaction des entrées `incoherence.*`, et identifiant de contact des entrées `incoherence.*` d'une incohérence `phasage_incoherent` ouverte faute d'avoir fait l'étape 0 avant la dissociation. La ligne `incoherences` correspondante, elle, n'est pas append-only : `SELECT id FROM incoherences WHERE details::text LIKE '%<id>%'` la retrouve, et ses `details` se vident par **SQL direct** comme à l'étape 5 | — | Sans objet : le journal est append-only et le rôle applicatif ne peut ni le modifier ni le purger (§9) |
| 7 | Journaux et sauvegardes : ne rien réécrire à la main. Les journaux sortent par rotation (5 × 10 Mo) ou à la recréation du conteneur `api` ; les dumps, à l'expiration de leur rétention | — | — |

**Limite assumée, à dire dans la réponse à la personne.** Les étapes 6 et 7 n'effacent pas : si un nom de fichier importé contenait son nom, ce nom demeure dans le journal d'audit, sans limite de durée : le cahier retient une conservation illimitée, sans purge ni archivage (§9.4 du cahier, décision §15.9). La procédure ne prétend pas le contraire ; purger une entrée d'audit exigerait le rôle propriétaire et contredirait NFR-04 — c'est une décision de l'association, pas un geste d'exploitation. Les étapes 7 (journaux, dumps) sont de même bornées dans le temps, pas immédiates.

Les étapes 4 et 5 sont **délibérément hors application** : leur ouvrir un endpoint reviendrait à exposer une suppression de données que rien, dans les Lots 1 et 2, n'a besoin d'appeler — et une route de suppression qui existe finit par être appelée. Leur exécution relève donc d'un acte d'administration consigné hors de la base. La conservation étant illimitée (§9.4 du cahier), aucun outillage de cycle de vie n'est prévu ; la question sera rouverte au Lot 3 si le besoin apparaît.

## 11. Décisions du cahier et évolutions du schéma

Les questions de `CAHIER_DES_CHARGES.md` §15 sont toutes tranchées (2026-09-18). Leurs effets sur le schéma relevaient du Lot 2 : le lot est livré, et chacun porte ci-dessous la migration qui l'a réalisé.

| Décision (sections du cahier) | Effet sur le schéma (sections de ce document) |
|---|---|
| §15.3 — statut choisi obligatoirement à l'import (ADM-02, §8.2) | **Faite** (`0009`) : aucune valeur ajoutée au `CHECK` de `documents.statut` ; paramètre `documents.statut_import_defaut` retiré (§4.8) |
| §15.5 — JSON d'étude sans saisie, une provenance par bloc (§5.4) | **Faite** (`0010`) : `payload` unique inchangé, schéma JSON en **version 2** (voir ci-dessous) |
| §15.7 — pas de resynchronisation périodique (§5.4.4, MET-10) | Aucun |
| §15.8 (amendée le 2026-09-23) — **montants** par défaut de frais de gestion et d'éco-participation dans les paramètres (ADM-04, §5.4.4) | **Faite**, sans migration : nouvelles clés validées de `parametres` (§4.8). Le JSON d'étude ne porte plus de bloc `taux` : les montants vivent dans `transaction` (v2, `0010`) |
| §15.9 — conservation illimitée, sans archivage (§9.4) | Aucun statut d'archivage sur `etudes` |

**Évolutions du Lot 2** (entités du cahier §9.2) — **toutes livrées**, chacune avec la migration qui la porte :

- ~~une table des **analyses de phasage** : étude, document PT source, état (PHA-03), résultat, manques, écarts, contextes complémentaires, auteur — conservée après application ou abandon (PHA-07, §9.4)~~ **faite** (`0013`, §4.14), avec la table `jetons_depot` du lien de dépôt (AUTH-09, §4.15) ;
- ~~`documents` : identifiant Drive du **PDF exporté** (GEN-05) et **origine** (importé ou généré), à ajouter avec la génération qui les lira~~ **fait** (`0015`, §4.5) ; ~~**intervenant** pour un document intervenant (MET-16, indexé — DATA-02)~~ **fait** (`0011`, §4.5) ;
- ~~`types_document` : familles `commercial` et `intervenant`, types PC, NDA, AV, RM, ARM et PT (MET-04, MET-05)~~ **fait** (`0011`, §4.3 et §7) ;
- ~~`balises` : **source** et **format** de chaque balise (GEN-02, ADM-03)~~ **fait** (`0014`, §4.4) ;
- ~~`parametres` : valeur **chiffrée au repos** pour un secret d'intégration — clé API Claude (NFR-02, ADM-04)~~ **faite**, sans migration : la clé `ia.cle_api` range son chiffré dans la valeur JSON existante (§4.8) ;
- ~~JSON d'étude **v2** (MET-07) : intervenants et JEH des phases, taux de rétribution, total signé sans frais de la transaction, bloc Phasage, retrait du bloc `taux` ; les `payload` v1 migrés une fois, selon la procédure de §8~~ **faite** (`0010`) ; la même migration élargit le `CHECK` de `incoherences.nature` (§4.9).

**Lot 3** (hors périmètre Lot 2 — contrainte d'extensibilité, cahier §3.4 et §6.4) : suivi des demandes de signature derrière l'abstraction « fournisseur de signature » (INT-06) et automatisation des statuts (DATA-03). Ces évolutions s'ajouteront par migrations, sans remise en cause des tables existantes.

---

## Historique du document

| Date | Révision Alembic | Changement |
|---|---|---|
| 2026-09-26 | *(aucune)* | **Clôture documentaire du Lot 2** — aucun changement de schéma. §11 : les effets des décisions §15 sur le schéma ne sont plus « à venir », le lot est livré et chaque ligne porte sa migration ; l'en-tête de colonne et les deux phrases d'introduction suivent. §4.5 : **limite connue** ajoutée — aucune contrainte d'unicité sur `(etude_id, type_document_id)` et aucun verrou dans la génération, donc deux générations simultanées du même type insèrent deux brouillons ; point ouvert, sans corruption. §10 : « aucune route de suppression au Lot 1 » devient « aux Lots 1 et 2 » (toujours exact) |
| 2026-08-14 | *(initiale)* | Schéma v1 — Lot 1 : `etudes`, `etudes_json`, `types_document`, `balises`, `documents`, `liaisons_compte`, `evenements_audit`, `parametres` |
| 2026-08-15 | `0001` → `0002` (tête) | Révision initiale implémentée : `0001_initial` crée les huit tables de §4 et tous les index de §5 (dont les trois index PostgreSQL sur `payload` en SQL explicite) ; `0002_seed_types_document` charge le référentiel de §7 (`CE`, `CC`, `BC`, `FA`, `FI`, `FS`) en *create-only* |
| 2026-08-15 | `0001` (droits) | §9 : le `REVOKE UPDATE, DELETE, TRUNCATE` + `GRANT SELECT, INSERT` sur `evenements_audit` pour `eticdocs_app` est porté par `0001_initial` (dialecte PostgreSQL uniquement, tolérant à l'absence du rôle avec avertissement). Aucun changement de schéma. `0002` sait en outre s'émettre en SQL hors-ligne (`alembic upgrade head --sql`) en conservant la sémantique *create-only* |
| 2026-09-13 | `0003` | §5.1.1 du cahier (décision §15.6) : `etudes.type_contrat` et `etudes.convention_cadre_id`, `CHECK` de forme de `numero` élargi aux bons de commande, table `incoherences` et son index unique partiel. Lignes existantes typées `CE`. **Exercée sur PostgreSQL 17** : `upgrade`, `downgrade`, `upgrade`, contraintes vérifiées par insertion, `alembic check` sans dérive hors écarts documentés de `0001` |
| 2026-09-14 | `0004` | Table `sessions_admin` (§4.10) : les jetons ETIC Members quittent le cookie, qui était signé mais pas chiffré, pour une session serveur chiffrée au repos — prérequis des jetons de rafraîchissement du contrat 1.2. Aucune donnée migrée : chaque utilisateur se reconnecte une fois |
| 2026-09-16 | `0005` | Colonne `etudes.titre` (§4.1), nullable : nom de la transaction privé de son identifiant, dérivé à chaque resynchronisation et recopié dans le bloc `etude` du JSON. Aucune reprise possible (le nom de transaction n'était pas stocké) : les études existantes restent sans titre jusqu'à leur prochaine resynchronisation. JSON d'étude : `etude.titre` et bloc `transaction` ajoutés **en v1**, optionnels avec valeur par défaut (§8, versionnement) — aucune migration de données |
| 2026-08-30 | *(inchangée)* | §1 : la base `eticdocs` est provisionnée sur **ETIC Data** (PostgreSQL 18, `etic-data-cb7s2d:5432`) avec ses deux rôles et `ALTER DEFAULT PRIVILEGES` owner→app ; sauvegardes assurées par le service backup d'ETIC Members. Aucun changement de schéma |
| 2026-09-18 | *(inchangée)* | §8 : procédure de versionnement du JSON d'étude amendée — un ajout optionnel avec valeur par défaut reste dans la version publiée, tout changement cassant impose une nouvelle version, retour arrière du code non supporté après un ajout (`extra="forbid"`). Aucun changement de schéma |
| 2026-09-18 | *(inchangée)* | §4.2 : `sync_at` date la dernière synchronisation HubSpot, qu'une édition conserve. §4.6 : e-mail de rapprochement ni stocké ni journalisé. §4.8 : clés validées et semées (`documents.statut_import_defaut`, `seuil.fraicheur_heures`). §5 : index du JSON rattachés aux filtres de la liste des études, SQLite ≥ 3.38 pour les tests, noms d'intervenants lus sans stockage. Aucun changement de schéma |
| 2026-09-18 | `0006` | Table `jetons_liage` (§4.11) : l'usage unique du lien de liage de la carte passe du registre en mémoire du processus à la base (nonce `UNIQUE`, réclamation par `UPDATE` conditionnel), et la ligne garde l'e-mail HubSpot le temps de la page de confirmation, effacé ensuite. `liaisons_compte.methode` admet `rapprochement_hubspot_id` (§4.6) ; aucune reprise des liaisons existantes, dont le critère réel n'est que dans l'audit. `downgrade` : table supprimée, `rapprochement_hubspot_id` ramené à `rapprochement_email` avant de resserrer le `CHECK`. Exercée sur PostgreSQL 18 (`upgrade`, `downgrade -1`, `upgrade`, `downgrade base`, réclamations concurrentes) et sur SQLite |
| 2026-09-18 | `0007` (tête) | Allègement : `ix_etudes_json_schema_version` supprimé (aucun filtre ne le sert, coût à chaque écriture du JSON d'étude, §5) ; `liaisons_compte.derniere_utilisation_at` supprimée (écrite à chaque requête de la carte, lue nulle part, §4.6) ; `sessions_admin.jeton_rafraichissement_chiffre` passe en `NOT NULL` (§4.10) après suppression des sessions qui n'en avaient pas — leurs membres repassent une fois par le SSO. `downgrade` : index et colonne (vide) reposés, jeton de nouveau nullable ; les sessions supprimées ne reviennent pas. Exercée sur PostgreSQL 18 (`upgrade`, `verifier-tete`, seed ×2, `downgrade 0006` puis `upgrade` avec une session sans jeton, `downgrade base`, `upgrade`) ; `alembic check` sans dérive hors écarts documentés de `0001` |
| 2026-09-18 | *(inchangée)* | Renvois alignés sur le cahier réécrit, dont §15 entièrement tranchée : §4.8, `documents.statut_import_defaut` appelé à disparaître (ADM-02) et `seuil.fraicheur_heures` rattaché à l'affichage de la fraîcheur (MET-08) ; §10, conservation illimitée (§9.4 du cahier) ; §11 réécrite — décisions et évolutions prévues aux Lots 2 et 3. Aucun changement de schéma |
| 2026-09-23 | `0009` | Décision §15.3 du cahier : le statut d'un document importé est **choisi obligatoirement** par l'utilisateur (ADM-02) ; le paramètre `documents.statut_import_defaut` n'est plus lu par personne et sa ligne est supprimée (§4.8) — migration de données seule, le schéma ne change pas. `downgrade` : la valeur d'origine (`brouillon`) est reposée en *create-only*. §4.8 : clés du Lot 2 ajoutées (`montant.frais_gestion_defaut`, `montant.eco_participation_defaut`, `ia.cle_api`, `ia.modele`) et **secret d'intégration chiffré au repos** décrit (NFR-02) — aucune migration, la valeur JSON existante porte le chiffré |
| 2026-09-23 | `0010` (tête) | **JSON d'étude v2** (MET-07, cahier §5.4.1) : intervenants de chaque phase avec leur nombre de JEH, JEH par intervenant dans les totaux calculés, taux de rétribution de chaque intervenant, `transaction.total_signe_sans_frais`, bloc Phasage — et **retrait du bloc `taux`** (décision §15.8 du cahier, amendée le 2026-09-23 : les frais de gestion et l'éco-participation sont des montants négociés au cas par cas, portés en euros par `transaction`). Les `payload` en v1 sont convertis **une fois** par cette migration : le bloc `taux` est supprimé sans se convertir — un montant ne se déduit pas d'un taux — et `total_signe_sans_frais` naît vide, que la resynchronisation suivante lit dans HubSpot ; aucun autre bloc issu de HubSpot n'est touché, et plus aucun code ne lit la v1 (§8). `incoherences.nature` admet `json_divergent` et `phasage_incoherent` (§4.9), les écarts que crée une correction libre du JSON par un administrateur (MET-17). `downgrade` : conversion inverse, **avec perte** (répartition des JEH, rétributions, analyse appliquée, total signé sans frais ; le bloc `taux` revient vide) et suppression des épisodes des deux natures retirées. Exercée sur SQLite (`upgrade`, `downgrade 0009`, `upgrade`, données vérifiées) **avant** l'amendement du 2026-09-24 (retrait de `taux`, initialisation de `total_signe_sans_frais`) ; depuis, la conversion de données est exercée aller-retour sur une table SQLite réelle et couverte par `tests/test_etude_json_migration.py` ; la reprise complète par `alembic upgrade` a été **jouée en production** (PostgreSQL d'ETIC Data), au redéploiement Dokploy qui rejoue les migrations : la production est depuis en `0015` |
| 2026-09-24 | `0012` | Table `empreintes_requetes_carte` (§4.12) : anti-rejeu des actions non idempotentes de la carte (NFR-09). Le socle s'en passait — dans la fenêtre de 5 min de la signature v3, une requête rejouée ne faisait que refaire converger l'étude vers ce que porte HubSpot — mais les actions du Lot 2 (génération d'un document, dépôt et application d'un phasage, confirmation d'une rétribution) ne convergent pas. La règle remplace l'analyse route par route : **toute route d'écriture de la carte** passe par la garde d'action, qui insère l'empreinte SHA-256 de la signature avant tout traitement ; une lecture n'écrit rien. Rétention bornée à l'horodatage signé + 5 min, purge à l'écriture suivante, sans tâche planifiée. Aucune donnée à reprendre : la table naît vide. `downgrade` : index et table supprimés, sans perte (les lignes désignent des requêtes de toute façon périmées). Exercée sur PostgreSQL 18 (`upgrade head`, `downgrade -1`, `upgrade`, `downgrade base`, `upgrade head`, plus huit insertions **vraiment concurrentes** de la même empreinte : une acceptée, sept rejetées) et sur SQLite par la suite de tests |
| 2026-09-24 | `0011` | **Référentiel du Lot 2 et intervenant d'un document** (cahier §5.3). `types_document.famille` admet `commercial` et `intervenant` (§4.3) ; six types s'ajoutent en *create-only* — PC, NDA, AV, RM, ARM, PT —, portant le référentiel à **douze** (§7, MET-04, MET-05). `documents.hubspot_contact_id` (§4.5), nullable, indexée (§5) : l'intervenant que désigne un document intervenant (MET-16), par son seul identifiant de contact — jamais son nom (MET-18, NFR-05, §10). L'invariant « famille `intervenant` ⇔ intervenant renseigné » est **applicatif** : il franchit deux tables, un `CHECK` ne le peut pas ; la base garantit seulement qu'un identifiant présent n'est pas vide. `downgrade` : colonne, index et `CHECK` retirés — les intervenants désignés sont perdus avec eux —, types du Lot 2 supprimés seulement s'ils sont restés identiques au seed et référencés par rien, les survivants rebasculés en famille `autre` avant que le `CHECK` resserré ne soit reposé (leur famille d'origine est perdue, et le seed *create-only* ne la rend pas au prochain `upgrade` : elle se corrige dans l'admin). **Exercée sur PostgreSQL 18** (conteneur jetable, données représentatives posées avant) : `upgrade 0010` → données → `upgrade head`, douze types vérifiés avec leur famille et leur rôle, les deux `CHECK` éprouvés par insertion refusée (identifiant vide, famille inconnue), `downgrade 0010` avec un type `RM` renommé **et** référencé par un document (conservé, rebasculé en `autre`, `CHECK` resserré reposé sans échec), puis `upgrade head` de nouveau ; `seeds.seed` joué deux fois (idempotent) ; `alembic upgrade 0010:0011 --sql` (mode hors-ligne) vérifié ; `alembic check` sans dérive **hors les écarts documentés de `0001`** (identity `always`, trois index d'expression/GIN du JSON d'étude déclarés en SQL explicite) |
| 2026-09-24 | `0013` | **Analyse du phasage technique** (cahier §5.6) : `analyses_phasage` (§4.14) — document PT source, état persisté (PHA-03), résultat d'extraction conservé, rapprochement des intervenants, écarts avec la transaction (PHA-04), contextes complémentaires (PHA-05), traçabilité des appels au fournisseur (PHA-07) — et `jetons_depot` (§4.15), le lien de dépôt à usage unique rattaché à une étude et à un membre (AUTH-09). L'invariant « une seule analyse **ouverte** par étude » est porté par l'index unique **partiel** `uq_analyses_phasage_ouverte` : les états terminaux en sortent, les analyses closes s'accumulant sans limite (§9.4). Les deux tables naissent vides : aucune donnée à reprendre. `downgrade` : index et tables supprimés — les liens de dépôt encore présents désignent des dépôts qui n'auront pas lieu, les analyses sont **perdues**, un retour à `0012` ramenant une base qui ne sait pas ce qu'est une analyse. **Exercée sur PostgreSQL 18** (conteneur jetable, données représentatives posées avant) : `upgrade 0012` → études, JSON, document PT → `upgrade head` → analyses (appliquée avec rapprochement, contexte et consommations ; en attente avec ses écarts) et jetons → `downgrade 0012` → `upgrade head`, études, JSON et documents intacts. Contraintes éprouvées par insertion refusée : seconde analyse **ouverte** sur la même étude (`uq_analyses_phasage_ouverte`), `etat` hors liste (`ck_analyses_phasage_etat`), `nonce_hash` en double ; une analyse `appliquee` supplémentaire acceptée sur la même étude ; `ON DELETE CASCADE` de `jetons_depot` et `ON DELETE SET NULL` de `analyses_phasage.document_id` vérifiés. `alembic check` sans dérive **hors les écarts documentés de `0001`** — identity `always` (qui couvre désormais les deux nouvelles tables) et les trois index d'expression/GIN du JSON d'étude |
| 2026-09-26 | `0014` | **Source et format des balises** (cahier §5.5, §8.3) : `balises.source` (nullable, `CHECK` de non-vacuité) et `balises.format` (`NOT NULL DEFAULT 'texte'`, `CHECK` sur les quatre formats du cahier) — §4.4. La source est un **chemin du contexte** de génération ; sa grammaire et son catalogue vivent dans le code (`services/resolution_balises.py`), qui les vérifie à l'enregistrement (ADM-03), la base n'en gardant que la chaîne. **Ce que deviennent les balises existantes** : `source = NULL` et `format = 'texte'` — deviner le chemin d'un `{{signataire}}` reviendrait à inventer une configuration qui finirait imprimée dans une convention ; une balise sans source est *à configurer*, et la génération refuse le document en la nommant (GEN-04). Aucune ligne supprimée, aucune valeur inventée, aucun `UPDATE` de reprise (le `server_default` remplit `format` en une passe, et le modèle le déclare à l'identique pour ne pas faire dériver `alembic check`). `batch_alter_table` pour les deux colonnes et les deux `CHECK`, comme `0011` : SQLite ne sait pas ajouter une contrainte en place. `downgrade` : les deux colonnes sont supprimées, **avec perte** des sources et formats configurés — rien d'autre ne les porte ; les clés, descriptions et ordres sont intacts. **Exercée sur PostgreSQL 18** (conteneur jetable) : quatre balises représentatives **sans** source ni format posées en `0013`, `upgrade head` (les quatre prennent `NULL` / `texte`, descriptions et ordres conservés), les deux `CHECK` éprouvés par insertion refusée (`format = 'html'`, `source = ''`), sources et formats configurés, `downgrade 0013` (colonnes retirées, les quatre balises intactes), `upgrade head` de nouveau, puis `downgrade base` → `upgrade head`. `alembic upgrade 0013:0014 --sql` (mode hors-ligne) vérifié ; `alembic check` sans dérive **hors les écarts documentés de `0001`** — identity `always` et les trois index d'expression/GIN du JSON d'étude ; en particulier **aucune** dérive sur `balises`, le `server_default` de `format` étant déclaré à l'identique dans le modèle. **Et sur SQLite** — c'est là que `batch_alter_table` sert, la suite de tests passant par `create_all` et ne l'exerçant donc pas : `0001` n'y est pas rejouable (ses `CHECK` sont des expressions régulières PostgreSQL), la table `balises` de `0013` a donc été posée telle quelle et `alembic_version` estampillée, puis `upgrade head` → `downgrade 0013` → `upgrade head` avec deux balises, les deux `CHECK` éprouvés par insertion refusée |
| 2026-09-26 | `0015` | **PDF exporté et origine d'un document** (cahier §5.5) : `documents.pdf_drive_file_id` (nullable, `UNIQUE`, `CHECK` de non-vacuité) et `documents.origine` (`NOT NULL DEFAULT 'importe'`, `CHECK (origine IN ('importe','genere'))`) — §4.5, §5. Les deux colonnes que la génération lit et écrit, et rien de plus : le PDF de GEN-05, rattaché à son document plutôt que référencé comme un document de plus ; l'origine, dont GEN-06 a besoin pour ne remplacer qu'un brouillon **qu'ETIC Docs a produit** (le fichier d'un membre ne part pas à la corbeille parce qu'on régénère son type) et GEN-05 pour n'exporter qu'un document natif Google. **Ce que deviennent les documents existants** : tous `origine = 'importe'`, et c'est exact — le Lot 1 ne générait rien, et la génération est livrée par le lot même de cette migration ; le `server_default` les remplit en une passe, sans `UPDATE` de reprise, et le modèle le déclare à l'identique pour ne pas faire dériver `alembic check`. Aucune ligne n'a de PDF : la colonne naît nullable. `batch_alter_table` pour les deux colonnes et les trois contraintes, comme `0011` et `0014` (SQLite ne sait pas ajouter une contrainte en place). `downgrade` : les deux colonnes sont supprimées, **avec perte** — les PDF exportés restent sur le Drive mais perdent leur rattachement, et une base en `0014` ne distingue plus un document généré d'un document importé, donc GEN-06 y mettrait à la corbeille le brouillon d'un membre ; les documents, leur fichier et leur statut sont intacts. **Exercée sur PostgreSQL 18** (conteneur jetable, `--locale=C`) : `upgrade 0014` → données représentatives (une étude, son JSON v2 avec un intervenant et son taux, une CE `signe`, une PC `brouillon`, un RM `brouillon` portant son intervenant, une balise configurée) → `upgrade head` (les trois documents prennent `origine = 'importe'` et `pdf_drive_file_id = NULL`, rien d'autre ne bouge) ; les trois contraintes éprouvées par écriture refusée (`origine = 'fabrique'`, `pdf_drive_file_id = ''`, même PDF sur deux documents) et l'unicité vérifiée non contraignante sur `NULL` ; `downgrade 0014` (colonnes retirées, les trois documents, le JSON et l'intervenant désigné intacts) puis `upgrade head` de nouveau. `alembic upgrade 0014:0015 --sql` (mode hors-ligne) vérifié ; `seeds.seed` joué deux fois (idempotent) ; `alembic check` sans dérive **hors les écarts documentés de `0001`** — identity `always` et les trois index d'expression/GIN du JSON d'étude —, en particulier **aucune** dérive sur `documents`, le `server_default` d'`origine` étant déclaré à l'identique dans le modèle |
| 2026-10-04 | `0016` (tête) | Décision §15.8 du cahier amendée : les frais par défaut se règlent en **pourcentage du prix total signé** (`pourcentage.frais_gestion_defaut`, `pourcentage.eco_participation_defaut`, posés à 15 et 3 par le seed) ; les lignes `montant.frais_gestion_defaut` et `montant.eco_participation_defaut` sont **supprimées** — un montant ne se convertit pas en pourcentage sans le prix de l'étude. Migration de données seule. `downgrade` : rien n'est restauré. JSON d'étude : bloc `frais_saisis` (frais fixés depuis la carte, HUB-11), optionnel — aucun payload à convertir |
