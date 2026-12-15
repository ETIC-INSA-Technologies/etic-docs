# INTEGRATIONS.md — Contrats des services externes d'ETIC Docs

> **Document vivant.** Il décrit **comment ETIC Docs parle aux services externes** : ce qui est
> demandé, pourquoi, et ce qui reste à confirmer. Un changement de contrat externe met ce document
> à jour **dans le même commit** que le code (`ARCHITECTURE.md` §13).

| Sujet | Source de vérité |
|---|---|
| Décisions et exigences d'intégration (INT-01 à INT-12, AUTH-03 à AUTH-07, AUTH-09) | `CAHIER_DES_CHARGES.md` §4, §6 |
| Modules, signatures, politique de retries | `ARCHITECTURE.md` §5, §6 |
| Variables d'environnement et secrets | `.env.example` |
| SSO ETIC Members | `docs/etic-members/AUTHENTICATION.md` — **non dupliqué ici** |
| Annuaire ETIC Members | `docs/etic-members/DIRECTORY_API.md` — **non dupliqué ici** |

**Règle de rédaction de ce document.** Rien n'y est supposé (`CAHIER_DES_CHARGES.md` §1.1). Ce qui
n'est pas vérifié porte la mention **« À CONFIRMER »**, avec la raison et le moment où la
confirmation doit avoir lieu. Les éléments repris d'une documentation éditeur portent son URL,
parce qu'ils peuvent changer sans nous prévenir.

---

## 0. Ce qui vaut pour toutes les intégrations

- **Un seul endroit parle HTTP vers l'extérieur** : `backend/app/integrations/`. Un service
  externe ne s'appelle jamais depuis un routeur ni depuis un service métier
  (`ARCHITECTURE.md` §2.1, §6). **Exception nommée** : le SSO d'ETIC Members (connexion,
  introspection, droits de la carte, préférences), porté par la bibliothèque partagée `etic_auth`
  avec son propre client HTTP (§2.2) — mêmes règles de timeout, de rejeu et de journalisation.
- **Aucun appel sans timeout** (NFR-07) : `EXTERNAL_TIMEOUT_SECONDS`, défaut `10`. Google a en
  plus un délai par appel lourd (copie, lot, export : §3.3).
- **Retries bornés** (NFR-07) : `EXTERNAL_MAX_RETRIES`, défaut `2` tentatives supplémentaires,
  backoff exponentiel avec jitter, respect de `Retry-After`. On retente sur **timeout, erreur
  réseau, 408, 425, 429 et 5xx** (`STATUTS_REESSAYABLES`, importés d'`etic_auth` pour tous les
  services) ; **jamais** sur un 4xx métier — retenter un 403 ne le transforme pas en 200,
  cela ne fait qu'aggraver un éventuel rate limit — ni sur un 5xx `server_misconfigured` d'ETIC
  Members (sa configuration ne guérit pas en la répétant ; `CODES_DEFINITIFS` d'`etic_auth`).
  L'annuaire décide comme le transport d'`etic_auth` (`reessayable`) : ETIC Members enveloppe
  toutes ses erreurs, donc un 4xx **sans** son enveloppe vient d'un intermédiaire (le routeur
  pendant un redéploiement) et se rejoue comme une panne ; s'il persiste, l'erreur sort sans
  statut, comme un délai dépassé — ni « membre inconnu », ni refus de configuration, ni alerte.
- **Budget d'un appel interactif** : un appel qui bloque une requête de l'admin ou de la carte
  (HubSpot, annuaire, LiveConsent, Slack) a un budget de **8 s**
  (`BUDGET_APPEL_INTERACTIF_SECONDES`) : aucune tentative n'est lancée si l'attente qui la précède
  dépasse le budget, et chaque tentative a pour délai le plus court d'`EXTERNAL_TIMEOUT_SECONDS`
  et du budget restant (1 s au moins). Ce délai borne chaque attente du transport (connexion,
  envoi, lecture), pas leur somme : un serveur très lent peut encore déborder un peu, jamais d'un
  délai externe entier. Un délai imposé par l'appel (transfert d'un PDF) n'est pas réduit.
  Au-delà, un `502` lisible plutôt qu'une requête que la carte abandonne à 15 s. Google n'a pas
  ce découpage par tentative (§3.3) : seule sa lecture interactive, la recherche du dossier d'une
  étude (lien de la carte et de l'admin), est bornée en bloc par ce budget, rejeux compris.
- **Dégradation lisible** (NFR-06) : toute défaillance externe devient une `IntegrationError`
  portant le nom du service, traduite au bord en `AppError("external_service_unavailable", 502)`.
  L'admin et la carte affichent un état dégradé explicite ; **aucune écriture partielle** n'est
  laissée derrière.
- **Cause lue, jamais supposée** (cahier NFR-06) : ni un statut HTTP ni un mot-clé du texte ne
  disent pourquoi un service refuse. Le message d'erreur qu'il écrit est gardé tel quel (une
  ligne, 500 caractères, query strings et jetons masqués), et suit l'erreur jusqu'aux logs, au
  journal des erreurs et aux détails de l'erreur exposée (`motif_service`) ; un `4xx` s'y dit
  refus, pas « ne répond pas ». Une cause précise n'est affichée que sur un code machine documenté
  du service ou une relecture qui la constate (`ARCHITECTURE.md` §6). Formats lus, d'après la
  documentation de chaque service :

  | Service | Corps d'erreur | Code machine | Motif | Précisions gardées |
  |---|---|---|---|---|
  | ETIC Members | `{"error": {"code", "message", "details"}}` | `error.code` (`forbidden`, `application_revoked`, `member_disabled`…) | `error.message` | `details` : permission requise, champs, champ refusé et valeurs admises (annuaire) |
  | HubSpot | `{"status": "error", "message", "errors"?: [{"message", "code", "context"}], "category", "correlationId"}` | `category` ; `errorType` et `policyName` d'un `429` | `message`, puis les `errors[].message` qui en disent plus | `correlationId` (référence pour le support) |
  | Google (Drive, Docs, Slides) | `{"error": {"code", "message", "errors": [{"reason", "domain", "message"}]}}` | `errors[].reason` (`insufficientFilePermissions`, `storageQuotaExceeded`…) | `error.message` et ses raisons, dans leur ordre | — |
  | Anthropic | `{"type": "error", "error": {"type", "message", "details"?}, "request_id"}` | `error.type` (`invalid_request_error`, `rate_limit_error`, `billing_error`…) | `error.message` | `error.details.error_code`, `request_id` |
  | LiveConsent | `{"return_code", "description"}` (`400`, `412`) ; `{"description"}` (`401`, `403`) | `return_code` (§4.6) | `description` | `return_code` |
  | Slack | `200` `{"ok": false, "error"}` | `error` (`channel_not_found`, `missing_scope`…) | `error` | — |
- **Refus d'accès signalés** : un `401` ou `403` définitif — jeton invalide, droit manquant — est
  remis aux observateurs de `integrations.base` (`signaler_acces_refuse`) par le client qui le
  constate, ses propres reprises épuisées ; les alertes Slack s'y abonnent (§8.3 point 6,
  cahier INT-13). Un appel fait au nom d'un membre, avec son jeton (`PATCH /me`), ne signale
  pas : son refus tient au membre. Un client qui précise le refus (annuaire, LiveConsent)
  signale l'erreur précisée.
- **Aucun secret dans les logs** (NFR-08) : ni jeton, ni secret d'application, ni clé de service.
  Les erreurs d'intégration sont journalisées avec `service="…"` et le `correlation_id`. Les valeurs
  de query string sont masquées dans toute ligne de log (`core/logging.py`) : le `code` et le `state`
  du retour SSO, le `userEmail` que `hubspot.fetch()` ajoute à chaque appel, la recherche d'annuaire
  par e-mail n'y apparaissent jamais en clair.
- **Aucun secret côté navigateur** : ni `ETIC_APP_SECRET`, ni `HUBSPOT_PRIVATE_APP_TOKEN`, ni
  `GOOGLE_SERVICE_ACCOUNT_JSON`. Le front admin et la carte HubSpot ne parlent qu'à l'API ETIC Docs.

---

## 1. HubSpot

### 1.1 Dispositif

| Élément | Décision | Référence |
|---|---|---|
| Type d'intégration | **Projet développeur HubSpot** contenant une **app privée** | `CAHIER_DES_CHARGES.md` §6.1 |
| Interface | **UI Extension React** sur la fiche **Transaction** (`hubspot-card/`) | §6.1, §7 |
| Emplacements | Deux cartes : la **carte d'étude** dans la colonne du milieu (`crm.record.tab`), qui porte les actions, et l'**aperçu des documents** dans la barre latérale droite (`crm.record.sidebar`), sans action. Aucun canal entre les deux : l'aperçu se lit à son ouverture | §6.1, §7.1 |
| Appels carte → backend | **`hubspot.fetch()`** uniquement — requêtes signées, signature vérifiée côté backend | AUTH-03 |
| Appels backend → HubSpot | App privée, `Authorization: Bearer <HUBSPOT_PRIVATE_APP_TOKEN>` sur `HUBSPOT_API_BASE` | INT-01 |
| Composants d'interface | **Uniquement** ceux du SDK `@hubspot/ui-extensions` — pas de CSS maison | CHA-02 |
| Fermeture d'une fenêtre (`Modal`, `Panel`) depuis un de ses boutons | **`closeOverlay(id)`**, lu par le hook du SDK `useExtensionActions()` ; le second argument des `onClick` (`reactions.closeModal`), encore typé par le SDK, est sans effet sur la plateforme 2026.03 | `hubspot-card/README.md` § « Grandes surfaces » |
| Références d'implémentation | Exemples officiels, `platformVersion 2026.03` : [github.com/HubSpot/ui-extensions-examples](https://github.com/HubSpot/ui-extensions-examples) — correspondance exigence par exigence dans `hubspot-card/README.md` | — |

### 1.2 Scopes demandés — lecture, et écriture des montants et des lignes (INT-02, NFR-03)

ETIC Docs **lit** le CRM (INT-02) et n'y **écrit** que quatre choses : les montants d'une
transaction, dont HubSpot est le seul stockage (cahier §15.39), l'identifiant de son **canal Slack
des intervenants** (`slack_intervenant_id`, cahier HUB-14, §15.49), ses **lignes**, stockage des
phases vendues (cahier §15.41), et ses **dates de signature et de fin d'étude** quand une PC, une
CE ou un BC analysé les donne (PHA-09, §15.46). Il ne modifie ni contact ni entreprise, aucune
autre propriété de la transaction, et ne génère aucune facture (cahier §6.5).

| Scope | Pourquoi il est nécessaire |
|---|---|
| `crm.objects.deals.read` | Lire la transaction qui porte l'étude : `dealname` et `type_de_contrat` (qui dérivent ensemble l'**identifiant d'étude**, cahier §5.1.1), montant, dates. Couvre aussi la **recherche** (`POST /crm/objects/2026-09/deals/search`, lecture malgré le verbe), qui retrouve la convention cadre d'un bon de commande, et la **lecture groupée** (`POST /crm/objects/2026-09/deals/batch/read`, lecture elle aussi), qui vérifie que la transaction de chaque étude existe encore puis lit à la génération les propriétés que désignent les balises (§1.5). C'est enfin l'objet sur la fiche duquel la carte s'affiche. Lit aussi, seule, la propriété `slack_canal_etude_id` à chaque notification de signature (§8.3, cahier INT-12). |
| `crm.objects.deals.write` | **Écrire les montants de l'étude** dans la transaction (`PATCH /crm/objects/2026-09/deals/{id}`, `HubSpotClient.modifier_transaction`) : `amount`, `montant_total_sans_frais`, `frais_de_gestion`, `eco_participation`, `nombre_de_jeh` — et **seulement** ceux-là, par un calcul unique (cahier MET-19, §15.39) et trois gestes : l'application du phasage (PHA-06), la fixation des frais (HUB-11) et l'alignement des montants (cahier §5.1.1). L'application d'une analyse y joint, **dans le même `PATCH`**, `date_signature` et `date_de_fin` (format `AAAA-MM-JJ`) quand le document analysé les écrit complètes, et `garantie` (durée de la garantie, nombre entier de mois) quand il l'écrit (PHA-09) ; l'analyse d'une convention cadre n'envoie que `date_signature` et `date_de_fin`, la seconde calculée (cahier §15.55), **sans aucun montant** ni lecture ou écriture de ligne — une CC n'a pas de montant (§15.37) — noms traduits par la correspondance HubSpot : même audit, même remise en état — une propriété écrite puis un geste refusé reprend sa valeur lue ; une valeur que HubSpot porte déjà ne part pas. Les workflows du portail qui se déclenchent sur ces dates partent à l'application (§15.46). La correction d'une incohérence `json_divergent` (cahier §5.1.1, §15.60) écrit de même `date_signature`, `date_de_fin` et `garantie` corrigées dans le JSON d'étude, seules, par la même écriture (`transaction.ecriture_dates`) ; celle d'un `type_contradictoire` écrit `type_de_contrat` (code traduit en valeur du portail par la correspondance HubSpot, `transaction.ecriture_type`), seulement si le nom de la transaction, avec ce type, dérive l'identifiant de l'étude. Chaque écriture n'envoie que les propriétés qui changent, est journalisée (`phasage.montants`, `frais.fixation`, `transaction.alignement_montants`, détails `hubspot_avant` / `hubspot_apres`, NFR-04) et suivie d'une resynchronisation sur la transaction écrite ; sans propriété qui change, rien n'est envoyé ni resynchronisé. **Une écriture refusée fait échouer le geste** (§1.6) : ce qui était déjà passé dans HubSpot est défait, rien n'est enregistré dans ETIC Docs, et l'application du phasage, la correction, la fixation et l'alignement répondent `502` en nommant la cause (statut `401` : jeton invalide, à corriger par un administrateur ; `403` : droit manquant ; `404` : transaction ou ligne introuvable ; `429` : HubSpot surchargé, réessayer plus tard ; autre `4xx` : valeur refusée ; sinon service indisponible). Un refus `400` `PROPERTY_DOESNT_EXIST` — propriété absente du portail, correspondance HubSpot qui ne désigne plus rien — est rédigé à part (`ProprieteInconnueError`) : le geste répond `409 conflict` en nommant la propriété et en renvoyant à la page Correspondance HubSpot, suivi de l'état de la remise en état ; le détail par propriété est cherché dans les chaînes du corps, à la racine ou sous `errors[]`. Une panne de la resynchronisation qui suit une écriture acceptée laisse HubSpot juste et le JSON en retard d'une synchronisation, que la suivante rattrape ; l'application le dit dans son `avertissement`. Justification : HubSpot est le seul stockage des montants ; sans cette écriture, la carte devrait en garder une copie divergente (§15.39), et le commercial les saisir à la main alors que le phasage les détermine (§15.39). **Autre propriété écrite** : `slack_intervenant_id` (nom réglable dans la correspondance HubSpot), l'identifiant du canal Slack des intervenants, écrit **une fois**, à la création du canal par « Canal Slack » (HUB-14, §8.3), jamais remplacé ni vidé par ETIC Docs. Refusée, l'action répond `502` en disant que le canal existe et qu'un nouveau clic le retrouvera par son nom. Justification : c'est le seul stockage du lien entre l'étude et son canal (cahier §15.49) — sans lui, un second clic ne saurait pas quel canal reprendre. |
| `crm.objects.line_items.read` | **Lire les lignes** de la transaction à chaque resynchronisation : leurs associations (`GET /crm/objects/2026-09/deals/{id}/associations/line_items`, §1.5) puis leurs propriétés par lecture groupée (`POST /crm/objects/2026-09/line_items/batch/read`, lecture malgré le verbe). Elles alimentent le bloc `lignes` du JSON et les champs des phases (cahier §15.41). Refusé (`403`) : **la resynchronisation échoue**, donc toute action qui la précède (MET-10). |
| `crm.objects.line_items.write` | **Tenir les lignes** de la transaction (§1.6) : création, modification groupée, archivage, par les mêmes gestes que les montants (application du phasage, correction de la fenêtre de génération, fixation des frais, alignement des montants) — cahier §15.41. Demandé pour cela seul. |
| `crm.objects.contacts.read` | Lire les contacts **associés** à la transaction et leurs **libellés d'association**, d'où sont dérivés les rôles métier `client` / `intervenant` / `signataire` / `payeur` (MET-03). Sert aussi à lire les propriétés de contact de l'intervenant à la génération (GEN-07) et celles que désignent les balises — client, signataire, payeur, intervenant —, par lecture groupée (`POST /crm/objects/2026-09/contacts/batch/read`, §1.5). |
| `crm.objects.companies.read` | Lire l'entreprise cliente associée (raison sociale, coordonnées de facturation) ; lire les **définitions** des propriétés d'entreprise (`GET /crm/properties/2026-09/companies`) — liste proposée à l'admin pour une balise, vérification à l'enregistrement, libellé d'une option — et, à la génération, les propriétés d'entreprise que désignent les balises (`POST /crm/objects/2026-09/companies/batch/read`). |
| `crm.objects.owners.read` | **Contacts ETIC** (GEN-19). `charge_de_qualite` et `responsable_ua` contiennent un **identifiant de propriétaire** HubSpot, pas un identifiant d'utilisateur, alors que l'annuaire ETIC Members retrouve un membre par son identifiant d'utilisateur (`hubspot_id`). La conversion passe par `GET /crm/owners/2026-09/{ownerId}`, qui sert le `userId` (§1.5). Refusé (`403`) : la génération qui emploie une balise de contact ETIC est refusée avec une donnée manquante qui renvoie à un administrateur. Le même appel sert l'**e-mail et le nom du chef de projet** à « Canal Slack » (HUB-14, §8.3), qui l'y invite : lus à l'instant, jamais mis en cache ni conservés. |

Soit **sept** scopes, déclarés dans `hubspot-card/src/app/app-hsmeta.json` (`requiredScopes`) —
`backend/tests/test_contrat_carte.py` vérifie que cette table et le fichier concordent. L'app étant
celle d'un projet développeur, ses scopes ne se cochent pas dans HubSpot : chaque upload
(`/deployer-carte`) les réaligne sur ce fichier. Un scope ajouté n'est accordé qu'une fois
l'installation approuvée par un super-administrateur du portail (*Applications connectées*) ;
jusque-là, l'appel qui l'emploie répond `403` — pour les lignes, la resynchronisation, donc toute
action d'ETIC Docs (§7 n° 25). Deux précisions qui évitent d'en demander un de plus par erreur :

- Il n'existe **pas** de scope `crm.associations.read` : les libellés d'association sont servis en
  ligne avec les associations et couverts par les scopes de lecture des objets concernés.
- L'app privée de la carte déclare en outre `oauth`, requis par la plateforme des projets
  développeur HubSpot — ce n'est pas un accès aux données CRM.

**Scopes délibérément NON demandés** — la liste des refus vaut la liste des demandes :

| Scope écarté | Raison |
|---|---|
| Tout autre scope `*.write` | ETIC Docs ne modifie que les montants d'une transaction et l'identifiant de son canal Slack des intervenants (`crm.objects.deals.write`) et ses lignes (`crm.objects.line_items.write`) : ni contact, ni entreprise, ni autre objet (cahier §6.1, §6.5, §15.39, §15.41). |
| `crm.objects.*.sensitive.read`, `*.highly_sensitive.read` | Non demandés ; minimisation RGPD (NFR-05). **À CONSTATER EN RECETTE** (cahier §13.4, §7 n° 9) : la génération d'un document intervenant lit des propriétés de contact (GEN-07) dont certaines — `date_of_birth`, `nationalite`, `n__de_securite_social` — **peuvent** être classées sensibles dans le portail d'ETIC. Les tests simulent HubSpot, où un scope manquant s'est rendu, pas refusé : seule la réponse du **vrai** portail tranchera. Si la génération d'un RM sur un contact réel les rend vides ou répond `403`, le scope correspondant est demandé et justifié ici (INT-02) — et l'absence de propriété continue de faire refuser la génération (GEN-04), jamais produire un document à trous. Même réserve pour une **balise** posée sur une propriété sensible (§7 n° 14). |
| `crm.objects.quotes.read` | Les devis (objet des factures « FE… », qui copient les lignes à leur création) relèvent du **Lot 3** (cahier §7.4) : à demander alors, et seulement s'il les utilise (INT-02). |
| `crm.schemas.deals.read`, `crm.schemas.contacts.read`, `crm.schemas.companies.read` | Ces scopes résolvent les **définitions de propriétés** (libellés, options des listes). La documentation HubSpot de `GET /crm/properties/2026-09/{deals\|companies\|contacts}` (options comprises) et de `GET /crm/associations/2026-09/deals/contacts/labels` les ouvre à **l'un** d'une liste de scopes qui comprend `crm.objects.*.read`, déjà accordés : aucun scope de schéma n'est demandé pour la correspondance HubSpot ni pour les balises (à constater, §7 n° 13 et 14). La resynchronisation (MET-09) **ne les utilise pas** : elle lit des libellés d'association servis en ligne et des propriétés numériques et de date dont la **valeur brute** suffit ; seul `type_de_contrat` est une liste, et ses valeurs internes (`CE`, `CC`, `BC`) sont précisément ce que le code compare. Si le portail refuse les définitions (`403`), une balise sur une liste de choix imprime la **valeur interne** de l'option plutôt que de bloquer, et l'admin ne peut pas lister les propriétés (`502`) — le serveur accepte alors une balise sur la seule forme du nom. Non demandés : INT-02 exige qu'aucun scope ne soit demandé sans être utilisé. |

*Critère d'acceptation d'INT-02 : revue de la liste ci-dessus face au code — aucun scope non
utilisé.* Cette table est donc à relire **à chaque ajout d'appel HubSpot**.

### 1.3 Vérification de la signature v3 (AUTH-03, NFR-01)

Toute requête arrivant sur `/api/v1/carte/*` est rejetée en **401** si sa signature est absente ou
invalide, **avant tout traitement métier**. Il n'existe **aucun interrupteur** de désactivation :
`AUTH_MODE=mock` ne touche pas à cette vérification (`ARCHITECTURE.md` §3.2, §5.2).

Éléments repris de la documentation HubSpot
([validating-requests](https://developers.hubspot.com/docs/guides/apps/authentication/validating-requests)) :

| Élément | Valeur documentée |
|---|---|
| En-tête de signature | `X-HubSpot-Signature-v3` |
| En-tête d'horodatage | `X-HubSpot-Request-Timestamp` |
| Chaîne signée | `requestMethod + requestUri + requestBody + timestamp` (concaténation UTF-8) |
| Décodage de `requestUri` avant HMAC | HubSpot signe l'URI **après décodage** de ces 12 séquences, et d'elles seules : `%3A` `%2F` `%3F` `%40` `%21` `%24` `%27` `%28` `%29` `%2A` `%2C` `%3B` (insensible à la casse, une seule passe — `%20`, `%25`, `%2B` restent encodés, `%2540` reste `%2540`). La query string reçue doit être décodée de même avant de recalculer la signature : `hubspot.fetch()` ajoute `userEmail=…%40…` à **chaque** appel, et signer la query brute rejette toutes les requêtes de la carte |
| Algorithme | `base64(HMAC-SHA256(client_secret, chaîne))`, comparé en **temps constant** |
| Fenêtre de rejeu | rejeter si l'horodatage a plus de **5 minutes** (300 000 ms) |

**Deux pièges d'exploitation, à traiter explicitement :**

1. **`requestUri` derrière le reverse proxy.** HubSpot signe l'URL **publique** qu'il a appelée
   (schéma, hôte, chemin **et chaîne de requête**). Le backend, lui, voit l'URL réécrite par le
   reverse proxy du VPS. La reconstruction doit s'appuyer sur les en-têtes `X-Forwarded-Proto` /
   `X-Forwarded-Host` posés par ce proxy — et donc sur la garantie que ce proxy les **écrase** au
   lieu de recopier ceux du client. **À CONFIRMER** avec l'exploitant du VPS lors de la mise en
   place du routage (`EXPLOITATION.md` §1, « Routage Traefik » ; §7 n° 2).
2. **Corps brut.** La signature porte sur les **octets reçus**, pas sur un JSON re-sérialisé. Le
   corps doit être lu tel quel avant tout parsing.

En **développement local** de la carte, la documentation HubSpot indique que les requêtes proxifiées
« ne sont pas signées et ne comportent pas les métadonnées en paramètres de requête » par défaut, et
qu'on peut injecter la variable `CLIENT_SECRET` au lancement de `hs project dev`
([fetching-data](https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/fetching-data)).
Le développement local ne doit donc pas conduire à un mode « signature optionnelle » côté backend :
le contournement légitime est l'injection du secret côté HubSpot, pas l'affaiblissement du serveur.

### 1.4 Identité de l'utilisateur HubSpot

**Ce que HubSpot envoie**, et que le backend lit : `hubspot.fetch()` ajoute lui-même à **la chaîne
de requête** de chaque appel les paramètres `userId`, `portalId`, `userEmail` et `appId`
([fetching-data](https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/fetching-data)).
Ils sont donc dans `requestUri`, donc **couverts par la signature v3** (§1.3) — à condition que la
vérification porte sur l'URI complète, chaîne de requête comprise (piège n° 1 ci-dessus).

**Règle absolue** : l'identité n'est lue **que** d'une source à la fois couverte par la signature
et **posée par HubSpot**. Le corps de la requête est rédigé par la carte — signé ou non, ce n'est
pas une identité, c'est une suggestion. Le backend ne lit donc **ni les en-têtes ni le corps** :
un point d'extraction unique lit la query string, et rien d'autre (`ARCHITECTURE.md` §5.2). Les
noms des paramètres sont ceux **de HubSpot** : les renommer casse l'authentification de la carte
(`401 unauthenticated`, `raison="identite_hubspot_absente"`, « Session non reconnue »).

**Unicité des paramètres d'identité** : l'extension choisit l'URL qu'elle passe à
`hubspot.fetch()`, query string comprise. Elle peut donc y poser elle-même un `userId=…` (ou
`portalId`, `userEmail`), que HubSpot signe avec ses propres paramètres ; la valeur retenue
dépendrait alors de l'ordre où HubSpot ajoute les siens. Le backend exige donc que `userId`,
`portalId` et `userEmail` figurent **chacun une seule fois** : un doublon, même de valeur
identique, donne `401 unauthenticated` (`raison="identite_hubspot_ambigue"`, journalisé en
`warning` avec les noms des paramètres, sans leurs valeurs), avant la garde de portail et toute
lecture en base. La carte n'envoie jamais ces paramètres. `appId` n'est ni lu ni contrôlé.

**Portail** : `userId` n'est unique **qu'au sein d'un portail**, alors que
`liaisons_compte.hubspot_user_id` est unique tout court. Le `portalId` signé est donc comparé à
`HUBSPOT_PORTAL_ID` (Hub ID du portail d'ETIC) avant toute lecture de l'identité : absent ou
différent ⇒ `401 unauthenticated` (`raison="portail_inattendu"`, journalisé en `warning` avec le
portail reçu). À renseigner dans l'environnement du déploiement — sans quoi le backend refuse de
démarrer hors `dev`.

**Ce qui reste interdit** : aucun repli permissif. Pas de lecture d'un en-tête « probable », pas de
valeur par défaut, pas de mode dégradé qui laisserait passer une requête sans identité résolue.
Identité absente ou illisible ⇒ `401`. Un utilisateur HubSpot **sans** compte ETIC Members voit une
carte bloquée qui propose le liage (`account_link_required`, cahier §4.3).

### 1.5 Lecture du CRM (INT-01)

`HubSpotClient` (`ARCHITECTURE.md` §6) lit la transaction, ses contacts **avec leurs libellés
d'association**, son entreprise, des définitions de propriétés et des propriétaires. **Lecture
seule.**

- **Version de l'API** : la version datée `2026-09` de HubSpot, dans tous les chemins
  (`/crm/objects/2026-09/…`, `/crm/associations/2026-09/…`, `/crm/properties/2026-09/…`,
  `/crm/owners/2026-09/…`), réglée en un seul endroit (`VERSION_API_HUBSPOT`,
  `integrations/hubspot.py`). HubSpot cesse de prendre en charge `v4` après mars 2027 et `v3` après
  septembre 2027. Les chemins et les champs lus ont été relevés dans la référence 2026-09 : ils y
  figurent sous les mêmes noms, et les scopes de lecture des objets y suffisent (§1.2) — à
  constater sur le portail (§7 n° 24). Passer à une version plus récente : lire le journal des
  changements de HubSpot, changer `VERSION_API_HUBSPOT`, puis les chemins écrits en toutes lettres
  dans les tests.

- **Noms propres au portail** (cahier §15.12) : les noms cités dans cette section sont ceux du
  portail d'ETIC et valent **par défaut**. La page « Correspondance HubSpot » de l'admin règle,
  pour un autre portail, le nom interne des propriétés **personnalisées** de transaction
  (`type_de_contrat`, `montant_total_sans_frais`, `frais_de_gestion`, `eco_participation`,
  `nombre_de_jeh`, `date_signature`, `date_de_fin`, `garantie`, `charge_de_qualite`,
  `responsable_ua`) et de
  contact (`civilite_contact`, `type_de_contact`, `adresse`, `code_postal`, `date_of_birth`,
  `nationalite`, `n__de_securite_social`), les **valeurs** de la propriété type de contrat qui
  désignent `CE`, `CC` et `BC`, celles de la propriété type de contact qui disent un intervenant
  valide ou alumni et celles de la civilité qui disent `M.` et `Mme.`, et le **libellé
  d'association** de chaque rôle (clés `hubspot.*` de `parametres`,
  `DATABASE.md` §4.8). Les propriétés standard (`dealname`, `amount`, `closedate`, `firstname`,
  `email`, `name`…) ne se règlent pas. Le client **demande** les noms réglés et **rend tout sous sa
  forme canonique** — propriétés sous leur nom, type de contrat en code, type de contact et
  civilité en valeur d'ETIC (`intervenant valide`, `M.`), libellés d'association sous le libellé d'ETIC qu'ils remplacent
  (une valeur ou un libellé d'ETIC remplacé, encore employé sur le portail, est écarté) ; la recherche de CC filtre sur la propriété et la valeur réglées. Un type
  de contrat qui ne se traduit pas (vide, inconnu, ou code remplacé) vaut `None`, et le refus
  `invalid_contract_type` cite le nom de la propriété, la valeur brute et les valeurs attendues du
  portail. À l'enregistrement, seuls les noms modifiés sont vérifiés, en **une lecture par nature,
  en parallèle** : `GET /crm/properties/2026-09/deals`, `GET /crm/properties/2026-09/contacts`
  (seulement pour les objets dont un nom change) et
  `GET /crm/associations/2026-09/deals/contacts/labels`. Propriété, option ou libellé absents →
  refus sur le champ ; accès refusé (`403`) → enregistré avec un avertissement ; HubSpot
  injoignable → `502`, rien d'enregistré. La **vérification à la demande** fait les mêmes
  lectures (les trois objets, `line_items` compris) pour **toutes** les valeurs en vigueur,
  défauts compris, sans rien écrire : une entrée inconnue du portail est un écart, pas un refus.
  À la lecture d'un objet, HubSpot ignore sans erreur une propriété demandée qui n'existe pas :
  seule cette vérification voit un nom renommé ou supprimé sur le portail avant qu'une écriture
  soit refusée. Pour que la page propose chaque valeur parmi les options du portail, la **lecture
  des options** fait les lectures `deals` et `contacts` et rend, sous le nom de propriété en
  vigueur et avec ce nom, les options (valeur, libellé) du type de contrat, du type de contact et
  de la civilité, sans cache ; accès refusé à un objet → ses listes manquent et un avertissement
  les nomme, la page en fait saisir les valeurs ; HubSpot injoignable → `502`.

- **Propriétés désignées par les balises** (cahier §15.15). Une balise peut afficher **n'importe
  quelle propriété du portail** de la transaction (`deals`), de son entreprise (`companies`), ou
  d'un contact — client, signataire, payeur, tenus par leur rôle, et intervenant du document
  (`contacts`) : source `hubspot.<provenance>.<nom interne>` (`DATABASE.md` §4.4).
  - **Choix et vérification** : l'admin choisit dans la liste que sert
    `GET /api/v1/balises/proprietes-hubspot/{provenance}`, lue à chaque appel par
    `GET /crm/properties/2026-09/{objet}` (propriétés masquées de l'interface HubSpot écartées). À
    l'enregistrement, le nom est revérifié par la même lecture : absent → `422` sur la source ;
    HubSpot injoignable ou accès refusé → balise acceptée sur la forme du nom, incident journalisé
    (objet et code d'erreur, sans valeur).
  - **Lecture à la génération** : seulement les propriétés que désignent les balises du type
    généré, **sous leur nom du portail** — la correspondance ne s'y applique pas, l'admin ayant
    choisi le nom dans la liste du portail. Une lecture groupée par objet
    (`POST /crm/objects/2026-09/{deals|companies|contacts}/batch/read`, lots de 100), plus les
    définitions des objets concernés pour imprimer le **libellé** d'une option (valeurs multiples
    `a;b` → `A, B`) ; définitions refusées (`403`) → valeur interne imprimée, génération non
    bloquée. Les définitions lues avec succès sont gardées **5 minutes** par le processus : une
    option créée dans HubSpot s'imprime sous son libellé au plus tard 5 minutes après ; la liste
    servie à l'admin et les vérifications d'enregistrement lisent toujours le portail.
  - **Formats** : texte, montant, montant sans centimes nuls, montant en lettres (une propriété
    numérique arrive en chaîne, lue comme un nombre), date (`AAAA-MM-JJ`, ISO 8601 ou
    millisecondes depuis l'époque, ramenés à la date UTC), SIRET (14 chiffres, espaces retirés,
    groupés 3-3-3-5 ; toute autre valeur telle quelle). Jamais `liste`.
  - **Minimisation** (NFR-05, MET-18) : ces valeurs ne sont **ni persistées ni journalisées**, ni
    servies par aucune route ; elles ne vivent que le temps de la
    génération, puis dans le document produit (`DATABASE.md` §10). Absente ou vide : **donnée
    manquante** (GEN-04).

- **Contacts ETIC** (GEN-19) : balises `contacts.chef_projet.<champ>` et
  `contacts.responsable_suivi.<champ>`. La photo vient d'ETIC Members (§2.4), aucune API HubSpot
  ne servant l'avatar d'un utilisateur (§7 n° 16).
  - **Désignation** : `charge_de_qualite` (chef de projet) et `responsable_ua` (responsable suivi
    d'étude), propriétés de transaction lues avec elle (aucun appel de plus), réglables dans la
    correspondance. Elles contiennent un identifiant de **propriétaire**, écrit ni dans le JSON
    d'étude ni dans l'audit.
  - **Propriétaire → utilisateur** : `GET /crm/owners/2026-09/{ownerId}?idProperty=id&archived=false`.
    Un appel par propriétaire plutôt que la liste paginée `GET /crm/owners/2026-09`, qui servirait
    nom et e-mail de tous les utilisateurs du portail pour en garder deux (NFR-05). Seul `userId`
    est lu, gardé **5 minutes** par le processus. `404` → propriétaire inconnu (supprimé,
    archivé) ; réponse sans `userId` → utilisateur désactivé ; identifiant non numérique →
    inconnu, sans appel ; `403` → accès refusé ; autre erreur → `502`.
  - **Utilisateur → membre** : annuaire par `hubspot_id`, avec e-mail et téléphone (§2.4).
  - Lus **seulement si une balise du type les emploie** ; une même personne tenant les deux rôles
    n'est lue qu'une fois. Chaque manque est un refus nommé qui dit où corriger (cahier GEN-19,
    risque 14.16). Ni persistés ni journalisés.

- **Appels d'une génération** (et de son aperçu) — une instance du client pour toute la
  préparation, qui garde la transaction et les associations lues :
  1. resynchronisation (MET-10) : `GET /crm/objects/2026-09/deals/{id}?associations=companies` — la
     transaction **et** les identifiants de ses entreprises (§7 n° 17) — et, en parallèle,
     `GET /crm/objects/2026-09/deals/{id}/associations/contacts` (libellés) ;
  2. en parallèle : `POST /crm/objects/2026-09/contacts/batch/read` des contacts associés,
     `GET /crm/objects/2026-09/companies/{id}`, l'annuaire (§2.4) — et, pour un document
     intervenant, `POST /crm/objects/2026-09/contacts/batch/read` de son seul contact (identité,
     plus les propriétés du portail qui le désignent) ;
  3. seulement si une balise désigne une propriété du portail : une lecture groupée par objet
     encore à lire, plus les définitions absentes du cache ;
  4. en parallèle du 3, seulement si une balise désigne un **contact ETIC** : par propriétaire
     distinct, `GET /crm/owners/2026-09/{id}` puis `GET /directory/members?hubspot_id=…` (§2.4).

  Soit **4 appels HubSpot** pour un document d'étude (5 avec l'annuaire), **5** pour un document
  intervenant ; les deux contacts ETIC en ajoutent au plus **2 HubSpot** (aucun en cache) et
  **2 annuaire**. Les lectures de contacts du contexte et de l'intervenant restent **deux** : une
  lecture groupée demande un seul jeu de propriétés pour tous ses contacts, et les fusionner ferait
  lire l'adresse ou le numéro de sécurité sociale de chaque contact de la transaction (NFR-05).
- **Libellés d'association**, source des rôles métier (MET-03). L'API sert le libellé **affiché**
  (`associationTypes[].label` : « Client.e », « Intervenant.e », « Signataire », « payeur »), jamais
  le nom interne (`signataire`, `signataire_decideur`…), que seuls les paramètres de HubSpot
  montrent : le mapping compare donc le libellé affiché, tel quel (casse et ponctuation comprises)
  — comparer les noms internes ne reconnaîtrait aucun contact. La base stocke des clés de rôle
  métier, jamais de libellé ; la traduction se fait dans un module unique (`DATABASE.md` §2).
- **Transport** : pool HTTP partagé, jeton d'app privée porté par chaque appel et jamais par le
  pool. Chaque appel, délai de chaque tentative compris, est borné par le budget de 8 s des
  appels interactifs (§0) : ces lectures bloquent une requête de la carte, qui abandonne à 15 s.
- **Rate limits** : HubSpot renvoie `429` avec `Retry-After` ; la politique commune (§0) s'applique.
  Les seuils dépendent de l'abonnement et ne sont **pas recopiés ici** pour ne pas vieillir dans le
  document — se reporter à la documentation HubSpot en vigueur.
- **Identifiant d'étude et type de contrat** (risque 14.7) : dérivés de `dealname` et
  `type_de_contrat` selon le cahier §5.1.1 (erreurs `invalid_contract_type`, `invalid_deal_name`,
  `contract_type_mismatch`, `ARCHITECTURE.md` §3.3).
  - **Convention cadre d'un BC** : `POST /crm/objects/2026-09/deals/search`, filtres
    `dealname CONTAINS_TOKEN <NNNN>` et `type_de_contrat EQ CC`. `CONTAINS_TOKEN` ratisse large :
    le service ne retient qu'une transaction dont le nom et le type dérivent **exactement** `NNNN`.
    Aucune ou plusieurs → `framework_agreement_unresolved` (`introuvable` / `ambigue`).
  - **Aucune renumérotation** (cahier §5.1.1) : un renommage ou un changement de type devient une
    incohérence, que la carte peut corriger (`POST /api/v1/carte/corriger`) : l'étude suit
    HubSpot, ou, pour le type seul, HubSpot reçoit celui de l'étude. Une transaction
    **fusionnée** est rendue par HubSpot sous l'`id` de la survivante. Le dossier Drive suit
    (`files.update`, `supportsAllDrives`).

  Une vérification des transactions existantes (nom et `type_de_contrat` renseigné) est à mener
  avant la mise en service.

- **Propriétés de transaction lues**, et propriétés de contact. Toute propriété ajoutée est une
  donnée de plus copiée hors du CRM (NFR-05). **HubSpot fait foi** sur celles que la
  resynchronisation écrit (cahier §5.4) : elles se corrigent dans HubSpot, puis se
  resynchronisent. Un administrateur peut les corriger dans l'éditeur JSON (MET-17) jusqu'à la
  resynchronisation suivante ; l'écart est annoncé avant confirmation, puis listé en incohérence
  `json_divergent`.

  **Montants, frais de gestion et éco-participation** : HubSpot est leur **seul stockage**
  (cahier MET-19, §15.39). Le bloc `transaction` du JSON les reflète tels que la transaction les
  porte, sans repli ni calcul : un frais absent reste vide et la génération le refuse, avec une
  consigne qui renvoie à l'import du phasage et à l'onglet « Trésorerie » de la carte. Un
  `frais_de_gestion` à `0` est un montant négocié à zéro, pas une absence. ETIC Docs **écrit les
  montants dans HubSpot** (§1.2, `services/montants_hubspot.py`) puis resynchronise : le montant
  total sans frais et les JEH des phases facturées, chaque frais selon sa règle (pourcentage du
  montant total, ou montant que porte HubSpot ; à défaut de règle enregistrée, le montant porté
  s'il existe, sinon le pourcentage par défaut des Paramètres) et le montant total (cahier
  MET-19, §15.39).

  **Relation entre les montants** (vérifiée sur huit transactions du portail, dont la 1850 : 2945,
  2740, 200, 5) : `amount = montant_total_sans_frais + frais_de_gestion + eco_participation`.
  `montant_total_sans_frais` (le « montant total sans frais ») vaut **le prix des phases** : c'est à
  lui, et non à `amount`, que le contrôle de cohérence du phasage compare `totaux.prix_total`
  (cahier §5.6, PHA-04). L'écart admis est l'arrondi au centime du prix unitaire du JEH :
  **0,005 € par JEH facturé** (3 JEH à 333,33 € pour 1000 € passent ; 4 JEH à 338 € = 1352 €
  calculés contre 1350 € signés, transaction 1779, ne passent pas : un prix réellement différent).
  La relation elle-même est contrôlée, **au centime**, sur les quatre montants du bloc
  `transaction` du JSON, qui sont ceux de HubSpot : un montant qui s'en écarte ouvre l'incohérence
  `montant_incoherent` (cahier §15.37). Ces deux contrôles signalent une saisie à la main dans
  HubSpot après coup ; la carte les répare en réécrivant les montants (§1.2).

  | Propriété HubSpot | Sens | Écrite dans |
  |---|---|---|
  | `dealname` | nom de la transaction | identifiant d'étude et `etudes.titre` (dérivés, cahier §5.1.1), bloc `etude` du JSON |
  | `type_de_contrat` | `CE`, `CC` ou `BC` | `etudes.type_contrat`, bloc `etude` |
  | `amount` | montant de la transaction (€), frais compris | `transaction.montant`. **Écrite par ETIC Docs** : montant recalculé (application du phasage, HUB-11, alignement des montants) |
  | `montant_total_sans_frais` | montant total sans frais (€), soit le prix des phases | `transaction.montant_total_sans_frais` ; base du contrôle de cohérence du phasage. **Écrite par ETIC Docs** : prix des phases facturées, dès que l'étude a des phases (application du phasage, HUB-11, alignement) |
  | `frais_de_gestion` | montant des frais de gestion (€) | `transaction.montant_frais_gestion`, tel quel : vide reste vide (MET-19). **Écrite par ETIC Docs** selon sa règle (application du phasage, HUB-11, alignement) |
  | `eco_participation` | montant de l'éco-participation (€) | `transaction.montant_eco_participation`, même règle. **Écrite par ETIC Docs** selon sa règle (application du phasage, HUB-11, alignement) |
  | `nombre_de_jeh` | nombre de JEH vendus | nulle part : comparé à `totaux.nb_jeh_factures`, les JEH des phases facturées (cahier §5.6). Le prix du JEH d'un phasage qui ne l'écrit pas ne s'en déduit pas : c'est le prix par défaut des paramètres (PHA-04, ADM-04). Le total du JSON reste **calculé** depuis les phases (MET-06). **Écrite par ETIC Docs** : JEH des phases facturées (application du phasage, HUB-11 ; alignement des montants s'il est renseigné) |
  | `date_signature` | date de signature (`AAAA-MM-JJ`) | `dates.signature` ; base des dates des phases planifiées en semaines (MET-06) |
  | `date_de_fin` | date de fin d'étude (`AAAA-MM-JJ`) ; pour une CC, fin de la période où l'on peut signer des BC | `dates.fin_etude` |
  | `garantie` (« Durée de la garantie (en mois) ») | durée de la garantie accordée au client, en mois | `transaction.garantie_mois` ; imprimée brute par la balise de source `hubspot.transaction.garantie`. **Écrite par ETIC Docs** : la durée qu'écrit le document d'une analyse appliquée (PHA-09) |
  | `charge_de_qualite`, `responsable_ua` | propriétaire HubSpot du chef de projet et du responsable suivi d'étude | nulle part : traduits à la génération en contacts ETIC (GEN-19, ci-dessus) |
  | `hs_object_id`, `dealstage`, `pipeline`, `closedate`, `createdate`, `hs_lastmodifieddate` | métadonnées | nulle part : servies telles quelles par le contexte d'étude (GEN-01), **jamais persistées** — l'étape du pipeline ne fait pas partie du JSON (cahier §5.4.1), et l'audit n'en garde pas de copie (NFR-05) |
  | `firstname`, `lastname` — **contacts** intervenants cités par les JSON d'étude, et clients du JSON d'une étude | prénom et nom | nulle part : lus en direct à chaque `GET /api/v1/etudes/intervenants`, qui nomme les options du filtre intervenant de la liste des études, et à chaque `GET /api/v1/etudes/{id}/clients`, qui nomme les clients de la fiche d'étude. HubSpot indisponible ou lent (5 s) : contacts servis sans les noms |
  | `firstname`, `lastname`, `type_de_contact` — **contacts** intervenants affichés par la carte | prénom, nom et validité | nulle part : lus en direct (lecture groupée) à chaque contexte servi à la carte, pour nommer les intervenants et dire leur validité (HUB-03). Ni stockés, ni journalisés ; HubSpot indisponible ou lent (2,5 s) : chaque intervenant est désigné par son identifiant, sans validité |
  | `civilite_contact` (« Civilité contact ») — **contact**, liste de choix, options `M.` (Monsieur) et `Mme.` (Madame) | civilité du client, du signataire, du payeur et des intervenants (cahier §15.21) | nulle part : lue avec les autres propriétés des contacts du contexte (même lecture groupée), imprimée par `<personne>.civilite` (« M. », « Mme ») et `<personne>.civilite_longue` (« Monsieur », « Madame »). Vide ou autre option → donnée manquante (GEN-04) ; les options qui disent `M.` et `Mme.` se règlent dans la correspondance HubSpot. `civilite`, texte libre du portail, n'est pas lue |
  | `type_de_contact` (« Type de contact ») — **contact** de l'intervenant, liste de choix (`prospect/client`, `intervenant invalide`, `intervenant valide`, `intervenant alumni`, `partenaire`, `autre`) | le dossier de l'intervenant est-il validé ? | nulle part : lue à l'aperçu et à l'envoi en signature d'un RM, RMAV ou RMRU, avec le nom et l'e-mail du signataire (même lecture groupée) ; toute autre valeur que `intervenant valide` refuse l'envoi (cahier SIG-02, §15.48). Lue aussi avec le nom des intervenants affichés par la carte (ligne ci-dessus, même lecture), pour leur validité : `valide`, `alumni` (`intervenant alumni`) ou `invalide` (toute autre valeur) — HUB-03. Jamais écrite par ETIC Docs |
  | `firstname`, `lastname`, `email`, `adresse`, `code_postal`, `date_of_birth`, `nationalite`, `n__de_securite_social` — **contact** de l'intervenant, avec `civilite_contact` | identité de l'intervenant dans un document intervenant (GEN-07) | nulle part : lues à la génération, **jamais persistées** (MET-18, NFR-05), elles ne figurent que dans les documents générés. Noms internes relevés sur le portail ; classement « sensible » **à constater en recette** (§1.2, §7 n° 9) |
  | **Toute propriété** de la transaction, de son entreprise ou d'un contact (client, signataire, payeur, intervenant) qu'une **balise** désigne | ce que l'admin a choisi d'imprimer | nulle part : lue à chaque génération d'un type dont une balise la désigne, sous son nom du portail, jamais persistée ni journalisée. La liste n'est pas fixée par le code : l'admin l'étend balise par balise |

  Une propriété vide **vide** le champ correspondant à la resynchronisation suivante ; une valeur
  illisible (montant non numérique, date mal formée) le laisse vide et est journalisée, sans bloquer
  le reste. Une fin d'étude antérieure à la signature vide les deux dates : rien ne dit laquelle est
  fausse. **Date de signature** : deux propriétés coexistent dans le portail ; **`date_signature`
  fait foi**, `date_de_signature_de_la_ce` n'est pas lue.

- **Lignes de la transaction** (cahier §15.41) : la resynchronisation lit les identifiants des
  lignes par `GET /crm/objects/2026-09/deals/{id}/associations/line_items`, puis leurs propriétés
  par `POST /crm/objects/2026-09/line_items/batch/read` (lecture malgré le verbe, scope
  `crm.objects.line_items.read`) — celles de `PROPRIETES_LIGNE` (`integrations/hubspot.py`), servies
  sous leur forme canonique. Une fois par instance du client, comme la transaction. Le sens de
  chaque propriété est au §1.6 ; le bloc `lignes` du JSON les reflète, et les phases en reprennent
  leurs champs.

### 1.6 Écriture des lignes de la transaction (cahier §15.41)

`HubSpotClient.creer_ligne`, `modifier_lignes` et `supprimer_lignes` (`integrations/hubspot.py`),
appelées par le seul `services/montants_hubspot.py` sur le plan de `services/lignes_hubspot.py`,
tiennent les lignes en même temps que les montants (scope `crm.objects.line_items.write`, §1.2).
Les deux écritures partent des mêmes valeurs cibles (cahier §15.39) ; chaque écriture est
journalisée avec les montants, validée avec le geste qui l'a demandée, et suivie d'une
resynchronisation.

- **Création** : `POST /crm/objects/2026-09/line_items`, une ligne par appel, avec l'association
  `HUBSPOT_DEFINED` de **type 20** (ligne → transaction, `ASSOCIATION_LIGNE_VERS_TRANSACTION`) : la
  ligne naît associée à la transaction. Une par appel, parce que l'ordre des créations relie chaque
  ligne créée à sa phase. **Jamais rejouée** : une création dont la réponse s'est perdue a pu
  aboutir, et la rejouer doublerait la ligne.
- **Modification** : `POST /crm/objects/2026-09/line_items/batch/update`, par lots, envoyés un à
  un pour savoir lesquels HubSpot a acceptés.
- **Suppression** : `POST /crm/objects/2026-09/line_items/batch/archive`, par lots.
- **Ordre** : l'audit, envoyé à la base avec le geste ; puis créations, modifications,
  **propriétés de la transaction** (§1.2) ; puis la validation du geste dans la base ; enfin les
  suppressions — la seule écriture qui ne se défait pas vient après la validation. Une panne y
  laisse d'anciennes lignes en trop, auditées (`restes_dans_hubspot.lignes_non_supprimees`) :
  la resynchronisation qui suit les relit, les contrôles les signalent (`contenu_incoherent`,
  `montant_incoherent`) et l'alignement les retire — mieux qu'une transaction vidée de ses lignes.
- **Tout ou rien** : un refus de HubSpot en route, ou une validation en échec, est **défait** —
  lignes créées supprimées, lignes et propriétés modifiées rétablies à leur valeur lue — avant que
  le geste ne réponde `502` (cahier §15.39) — ou `409` pour une propriété absente du portail,
  comme pour les montants (§1.2). Sans cela, la resynchronisation suivante adopterait
  comme phases des lignes à demi écrites (cahier §15.41). Un appel refusé (4xx) n'a rien
  appliqué : seule son annulation est retirée, celles des lots acceptés restent. Toute autre
  panne (délai, coupure, `5xx`) laisse un effet incertain : rétablir une valeur lue ne coûte
  rien, et une création incertaine fait **relire une fois** les lignes de la transaction pour
  défaire aussi celle que HubSpot a pu créer (même nom, identifiant inconnu). Ce qui ne peut pas
  être défait, ou vérifié (`lignes_peut_etre_creees`), est journalisé en erreur et audité
  (`restes_dans_hubspot`), et le message le dit : il n'affirme « rien n'a été modifié » que
  vérifié. Le refus est journalisé avec son statut, son code, la catégorie et le message de
  HubSpot (`MISSING_SCOPES`, `VALIDATION_ERROR`…), lus dans le corps d'erreur propre à HubSpot
  (`integrations/base.py`, pour ce seul service), sans jeton.

| Propriété | Sens |
|---|---|
| `name` | titre de la phase |
| `description` | description de la phase |
| `quantity` | nombre de JEH |
| `price` | prix du JEH |
| `hs_discount_percentage` | `100` pour une phase offerte, `0` sinon (une remise vide, qui vaut 0, est laissée). À la lecture, la remise fait foi : une ligne à 100 % est une phase offerte, à 0 JEH quelle que soit sa quantité ; une ligne à 0 JEH ou à un prix nul l'est aussi (cahier GEN-16) |
| `hs_cost_of_goods_sold` | coût unitaire : **vide** sur toute ligne écrite, ETIC Docs n'en connaissant aucun (un coût de 0, qui vaut vide, est laissé) |
| `numero_de_phase` | numéro de la phase ; **`0` pour une ligne de frais**. Propriété personnalisée |
| `semaine_de_debut` | semaine de début de la phase, comptée depuis la signature. Propriété personnalisée, **créée sur le portail de production** |
| `semaines` | durée de la phase en semaines. Propriété personnalisée |
| `hs_position_on_quote` | rang de la ligne, qui suit l'ordre des phases |

Une phase **optionnelle** n'a pas de ligne : une ligne est facturée (cahier §15.41). Les frais ont
chacun la leur, de numéro de phase 0, nommée **« Frais de gestion »** ou **« Éco-participation »** ;
une ligne est reconnue comme ligne de frais par ce nom (casse, accents et ponctuation ignorés), non
par une propriété. Son montant égale la propriété de la transaction (cahier §15.39).

Les trois propriétés **personnalisées** (`numero_de_phase`, `semaine_de_debut`, `semaines`) se
règlent dans la page « Correspondance HubSpot » de l'admin, catégorie `propriete_ligne` (cahier
§15.12) ; `name`, `description`, `quantity`, `price`, `hs_discount_percentage`,
`hs_cost_of_goods_sold`, `hs_position_on_quote` et `amount` sont des propriétés standard, non
réglables. HubSpot calcule `amount` = `quantity` × `price`, remise déduite : ETIC Docs ne l'écrit
pas. ETIC Docs ne lit ni n'écrit les factures (objet Devis « FE… »), qui copient les lignes à
leur création.

---

## 2. ETIC Members

**Rien du protocole n'est dupliqué ici.** Les contrats font foi :

- SSO, en-têtes d'application, introspection, erreurs → **`docs/etic-members/AUTHENTICATION.md`**
- Annuaire (endpoints, filtres, champs) → **`docs/etic-members/DIRECTORY_API.md`**

Ce que ce document ajoute, c'est **ce qu'ETIC Docs en fait**.

### 2.1 Authentification de l'application

Chaque appel à `/api/ext/v1` porte les deux en-têtes d'application
(`AUTHENTICATION.md` §2.2) :

| En-tête | Variable |
|---|---|
| `X-Application-Code` | `ETIC_APP_CODE` (valeur : `eticdocs`) |
| `X-Application-Secret` | `ETIC_APP_SECRET` |

**Invariants non négociables** (`AUTHENTICATION.md` §0, §1, §5) :

- **Serveur à serveur uniquement.** Le secret d'application ne quitte jamais le backend.
- **Jamais de CORS sur `/api/ext/v1`.** Il n'y en a pas, volontairement, et il ne faut jamais en
  ajouter. Une tentative d'appel depuis un navigateur est le symptôme d'un secret exposé, pas un
  problème de configuration à contourner.
- **Aucune `DATABASE_URL` vers ETIC Members, aucune table miroir** des membres, groupes,
  permissions ou mandats (`ARCHITECTURE.md`, règle d'or).

### 2.2 SSO de l'admin web (AUTH-01, AUTH-02)

Flux et endpoints : `AUTHENTICATION.md` §3 ; implémentation : la bibliothèque `etic_auth`
(`etic-insa-auth`), réglée par ETIC Docs (`ARCHITECTURE.md` §5.1). Ce qui suit est le
comportement observable, dont ETIC Docs répond :

- **`redirect_uri` identique octet pour octet** entre `/authorize`, `POST /sso/token` et l'URL
  **enregistrée dans l'admin ETIC Members** — ETIC Members la compare caractère par caractère
  (`AUTHENTICATION.md` §2.1, §5). Elle se déduit d'`ADMIN_BASE_URL` en un seul endroit
  (`ConfigSSO.redirect_uri`, `auth/sso.py`) :

  ```
  {ADMIN_BASE_URL}/api/v1/auth/callback
  ```

  soit, en production : **`https://docs.etic-insa.com/api/v1/auth/callback`**.

  C'est cette chaîne exacte qui doit figurer dans ETIC Members : ni slash final, ni query, ni
  fragment, HTTPS obligatoire. Une divergence (`www.`, `http://`, `/` en trop) ne se voit pas au
  `/authorize` — elle sort en `400 invalid_grant` à l'échange du code, traduit en `401` avec
  `details.action = "relancer_authorize"`. Changer `ADMIN_BASE_URL` impose donc de mettre à jour la
  déclaration côté ETIC Members **avant** le déploiement (`EXPLOITATION.md` §4, action 2).
- **`state` obligatoire**, aléatoire (43 caractères, dans les 16–512 du contrat), stocké en
  session, vérifié au callback (anti-CSRF), à usage unique et valable **10 min**.
- **PKCE S256** (`AUTHENTICATION.md` §3.2, §3.3) : un `code_verifier` neuf par tentative, gardé
  en session à côté du `state` et consommé avec lui ; seul le `code_challenge` part dans l'URL,
  toujours avec `code_challenge_method=S256`. Un code intercepté ne s'échange pas sans le verifier.
- **Jeton d'accès jamais décodé.** Depuis le contrat 2.0 il ne porte plus `email`, `given_name`
  ni `family_name` ; ETIC Docs (backend, admin, carte) ne lit que les réponses JSON de
  `/sso/token` et de l'introspection.
- **Révocation par introspection à chaque requête**, pas par `exp`. Cache mémoire **30 s maximum**,
  jamais au-delà de `exp` : ce cache **borne le délai de révocation** d'un membre désactivé — ou
  déconnecté d'ETIC Members, dont les jetons satellites sont rendus inactifs à l'introspection
  suivante. Un `active: false` n'est gardé que 5 s.
- **`{"active": false}`** → un rafraîchissement est tenté si la session porte un jeton de
  rafraîchissement, sinon (ou s'il est refusé) la session serveur est supprimée → `401
  unauthenticated`. L'introspection répond toujours `200` et n'est volontairement pas un oracle de
  validité : ne pas essayer d'en déduire la cause.
- **Jetons côté serveur uniquement** (`AUTHENTICATION.md` §3.3, §6) : table `sessions_admin`,
  chiffrés au repos ; le cookie (`__Host-etic_session`, `eticdocs_session` sans HTTPS) n'en
  contient aucun — il est signé, pas chiffré.
- **Rafraîchissement proactif** 5 min avant l'échéance, sous verrou, une seule fois par jeton
  (§3.8) ; **révocation** du jeton de rafraîchissement à la déconnexion (§3.9).
- **Statut vérifié dès le retour du SSO** : le jeton tout juste émis est introspecté avant
  d'ouvrir la session. Un `alumni` (`account_alumni`) ou un `disabled` (`account_disabled`) n'en
  obtient pas, son jeton de rafraîchissement est révoqué, et le navigateur revient sur
  `/login?erreur=<code>` de l'admin — comme pour tout échec du SSO, avec le seul code machine.
  Même règle côté carte (§2.3) : ETIC Members rend un jeton actif à un ancien membre, la décision
  appartient au satellite.
- **Préférences d'interface** (`AUTHENTICATION.md` §3.6) : `/api/v1/auth/me` relit
  `GET /api/ext/v1/me` au nom du membre à chaque appel, pour servir `preferences.theme` ; ETIC
  Members indisponible, il les rend `null` sans échouer. `PATCH /api/v1/auth/preferences` relaie
  `PATCH /api/ext/v1/me/preferences`. Le jeton du membre suffit, sans scope.
- **Sobriété** : client HTTP de la bibliothèque, partagé (keep-alive), distinct de celui de
  l'annuaire ; un seul appel amont pour des requêtes concurrentes sur le même jeton, budget de
  8 s par appel bloquant une requête utilisateur. Délai et nouvelles tentatives :
  `EXTERNAL_TIMEOUT_SECONDS` et `EXTERNAL_MAX_RETRIES`, lus au démarrage.
- **URL d'autorisation** : `https://auth.etic-insa.com/api/v1/auth/sso/authorize` — la seule
  page d'autorisation.
- **Traduction des erreurs sur le code amont** (`error.code`, §7) : `invalid_grant` (échange ou
  rafraîchissement) → `401 relancer_authorize` ; `invalid_request` (jeton ou code en query string
  sur n'importe quelle route `/sso/*`, PKCE mal formé) → `502` + log `error`, jamais une
  déconnexion ; `401` d'application (message uniforme : code inconnu ou secret faux) et `403
  application_revoked` → `502` + alerte `critical` ; `403 member_disabled` à l'échange → `403
  account_disabled` ; `500 server_misconfigured` → `502` + alerte `critical`, **jamais rejoué**,
  session conservée ; `rate_limited`, autre `5xx`, timeout → `502`, session conservée.
- **Limites de débit d'ETIC Members** (`AUTHENTICATION.md` §2.3, par IP / par application /
  global par minute) : `/sso/introspect` 600 / 600 / 3000, `/sso/token` et `/sso/revoke`
  30 / 30 / 200, `/authz/permissions` 120 / 120 / 600. Toutes les instances d'ETIC Docs sortent
  par la même IP, sous le même code d'application : le plafond par application ne réduit donc pas
  ce qu'ETIC Docs peut faire. Un `429` (`error.code =
  "rate_limited"`, `details.retry_after_seconds`, en-tête `Retry-After`) est rejoué en respectant
  `Retry-After` (plafonné à 60 s, dans le budget de 8 s des appels bloquants), puis sort en `502` :
  **jamais** une déconnexion, la session est conservée. L'échange de code et le rafraîchissement
  ne sont pas rejoués (usage unique). Le vrai levier contre le `429` est la coalescence des
  introspections et leur cache.
- **Rotation du secret d'application** : ETIC Members accepte l'ancien secret **24 h** après une
  rotation (§2.1) — redéployer ETIC Docs avec le nouveau `ETIC_APP_SECRET` dans ce délai, ou
  **immédiatement** si l'administrateur a cliqué « Invalider l'ancien secret » (fuite) : ETIC Docs
  reçoit alors des `401`, traduits en `502` + alerte `critical`.
- **Prévoir `permissions: []`** : tout membre actif peut se connecter ; l'identité ne confère aucun
  droit. Les trois permissions d'ETIC Docs sont `eticdocs.read`, `eticdocs.write` et
  `eticdocs.manage` (AUTH-02), **cumulatives** (`manage ⇒ write ⇒ read`, appliqué par ETIC Docs :
  il suffit d'attribuer le niveau voulu), et elles sont **déclarées et attribuées dans ETIC
  Members**, jamais stockées en base ETIC Docs. Seul `manage` ouvre l'admin (AUTH-08) : une session
  sans lui n'y lit que `/auth/me`. `read` et `write` gouvernent la carte (§2.3).

### 2.3 Droits d'une requête de carte (AUTH-06)

Contrat : `AUTHENTICATION.md` §4. Une requête `hubspot.fetch()` est signée par HubSpot mais ne
transporte **ni cookie ni jeton utilisateur** ; ETIC Docs connaît pourtant le membre, dont il a
persisté l'identifiant au liage (`liaisons_compte`). Ce qui lui manque, ce sont les droits.

```
GET /api/ext/v1/authz/permissions?member_id=<uuid>
X-Application-Code / X-Application-Secret — et rien d'autre
→ { member_id, status, permissions, is_superadmin }
```

- **Aucun `Authorization`** n'est envoyé : c'est toute la raison d'être de cette route, et le
  jeton obtenu au liage ne sert pas ici : le jeton de rafraîchissement continue la session d'un
  utilisateur présent, il ne sert pas à lire ses droits en son absence (`AUTHENTICATION.md` §4).
- **Cette route n'authentifie personne.** Elle dit quels droits a ce membre, pas que c'est bien
  lui qui parle. L'identité vient de la signature HubSpot et de la liaison ; les droits viennent
  d'ici. Les deux sont distincts, et les confondre serait une faille, pas un raccourci.
- **`status` fait partie du contrat**, ce qui évite un second appel. Le rapprochement AUTH-04
  cherche avec `status="all"` : un membre `disabled` ou `alumni` **peut** donc être lié, et c'est
  ici qu'il est arrêté. `disabled` → `account_disabled`, `alumni` → `account_alumni` (décision
  d'ETIC Docs, `ARCHITECTURE.md` §5.2) ; deux codes distincts pour deux messages distincts.
- **Un `disabled` est un `200` avec `permissions: []`**, pas une erreur : la carte doit pouvoir
  dire « compte désactivé » plutôt que ressembler à une panne.
- **`404` → `account_link_stale` (409)**, pas un `502` : le `member_id` vient de notre propre
  table, donc un membre inconnu signale une liaison orpheline, qu'un rejeu ne corrigerait pas. La
  bibliothèque le signale par `MembreInconnu`, qu'ETIC Docs traduit.
- **Cache mémoire de 30 s par membre** (`etic_auth`), comme le recommande le contrat : l'ouverture
  de la carte puis les écritures qui la suivent coûtent un seul appel sortant. ETIC Members plafonne
  cette route (120 req/min par IP et par application) et dédoublonne ses traces d'audit par
  (application, membre).
- **Aucun repli permissif** : une panne sort en `502`, jamais en droits vides. « Service
  indisponible » et « aucun droit » ne doivent pas se confondre.

### 2.4 Annuaire (AUTH-07)

Un seul module parle à l'annuaire (`integrations/annuaire.py`, `ARCHITECTURE.md` §6), avec le
pool HTTP partagé d'`integrations/base.py` (le SSO a le sien, §2.2), les deux en-têtes
d'application portés par chaque appel, et le budget de 8 s (§0) — le rapprochement de compte
bloque une requête de la carte. Il porte aussi la seule écriture, l'inscription de `hubspot_id`
au liage (`PATCH /me`, ci-dessous), appelée avec le jeton du membre que lui passe
`AuthEtic.au_nom_du_membre`.

| Appel | Usage | Exigence |
|---|---|---|
| `GET /directory/officers` (`DIRECTORY_API.md` §3.1) | Président, secrétaire général, trésorier de l'année en cours, avec leur civilité (`gender`), en **cache court** : ces données changent une fois par mandat, et les lectures sont rate-limitées et journalisées côté ETIC Members | AUTH-07 |
| `GET /directory/officers?seats=president&fields=…,email,phone` (v1.1.0) | E-mail et téléphone du président (`president.email`, `president.telephone`), seulement si une balise les emploie : **un** appel, et `fields` s'appliquant à chaque siège renvoyé, `seats=president` évite que l'annuaire serve — ou que le cache (5 min) garde — les coordonnées du secrétaire général et du trésorier (NFR-05). Ces deux sièges, absents de la réponse, sont tenus pour non demandés, pas vacants. **Jamais** `officers` avec ces champs sans `seats` | GEN-19, NFR-05 |
| `GET /directory/members/{id}?fields=display_name` (`DIRECTORY_API.md` §3.3) | Nom de l'**auteur** d'un document (`documents.cree_par`), dans les listes de l'admin et l'aperçu de la carte, et de l'**acteur** d'une entrée du journal d'audit (`evenements_audit.acteur_id`), et de **chaque** auteur du journal pour son filtre « Auteur » (`GET /api/v1/audit/acteurs` : autant d'appels que d'auteurs distincts, à cache froid) : un appel par membre, simultanés, bornés à 2,5 s — un nom lu à temps est gardé même si un autre dépasse le délai —, en cache une heure, un `404` (membre inconnu) aussi ; un échec ou un dépassement est retenu une minute, pour qu'une panne ne coûte pas le délai à chaque ouverture de fiche. La réponse d'une écriture ne lit que le cache, où l'auteur d'un import ou d'une génération depuis l'admin entre avec le nom de sa session (`display_name`, le même). Un identifiant qui n'est pas un UUID n'est pas demandé (l'annuaire répondrait `422`). **Jamais levant** : sans réponse, le document ou l'entrée d'audit est servi sans nom (NFR-06). Chemin non plafonné par le limiteur de débit d'ETIC Members | NFR-05 |
| `GET /directory/members?hubspot_id=…` (champs par défaut) | **Seul critère** du rapprochement de compte : correspondance exacte et attestée, aucune donnée de contact lue | AUTH-04 |
| `GET /directory/members?hubspot_id=…&status=all&fields=…` | Contact ETIC d'une génération : le membre dont `hubspot_id` est l'utilisateur HubSpot désigné sur la transaction, avec nom, civilité (`gender`), poste, **e-mail et téléphone** (§1.5). `403` → donnée manquante qui renvoie à un administrateur, autre échec → annuaire indisponible | GEN-19 |
| `GET /directory/members/{id}?fields=has_photo` | Le contact ETIC ou le président a-t-il une photo ? Lu par l'identifiant du membre, sans cache, une fois le template relevé et pour les seuls membres dont le **template** porte la photo : un template sans photo n'exige pas le scope `directory.photo`. `403` → donnée manquante qui renvoie à un administrateur, autre échec → annuaire indisponible | GEN-19 |
| `GET /directory/members/{id}/photo` (`DIRECTORY_API.md` §3.5) | Photo d'un contact ETIC ou du président, lue **au moment où Google la télécharge** par le lien signé d'ETIC Docs (§3.1, « Photos des membres »), réencodée en JPEG (Slides refuse le WebP ; les métadonnées tombent), jamais conservée. `404` → pas de photo ; corps de plus de 10 Mo → réponse hors contrat | GEN-19, NFR-05 |

**Scopes annuaire à rattacher à l'application** (`DIRECTORY_API.md` §2) :

| Scope | Statut pour ETIC Docs | Justification |
|---|---|---|
| `eticmembers.directory.read` | **Requis** | Socle des champs annuaire : `id`, `first_name`, `last_name`, `display_name`, `gender`, `position`, `pole`, `mandate_year`, **`hubspot_id`**. Sert AUTH-07 (dirigeants), le rapprochement AUTH-04 par `hubspot_id`, et la civilité des dirigeants et des contacts ETIC (`gender` : `male` → « M. », `female` → « Mme » ; vide → donnée manquante qui renvoie à la fiche du membre, champ « Civilité » d'ETIC Members). |
| `eticmembers.directory.contact` | **Requis** | Ouvre `email` et `phone`, que la génération imprime pour les contacts ETIC (GEN-19) et le président — et eux seuls : le rapprochement de compte n'en lit aucun. **Action pour l'utilisateur** : rattacher ce scope à l'application `eticdocs` dans l'admin d'ETIC Members (carte « Droits rattachés » ; exige `eticmembers.access.manage` et `eticmembers.critical.manage`) ; sans lui, toute génération qui emploie une balise de contact ETIC est refusée (`403`, journalisé par `annuaire.refus_de_configuration`). |
| `eticmembers.directory.photo` | **Requis** dès qu'un template porte une photo | Ouvre `has_photo` et `GET /directory/members/{id}/photo`, lus pour les seuls templates qui portent une balise de photo (GEN-19). **Action pour l'utilisateur** : le rattacher à l'application `eticdocs` comme le précédent ; sans lui, une génération dont le template porte une photo est refusée (`403`). |

**Pas de rapprochement par e-mail.** Le rapprochement silencieux ne se fait que par `hubspot_id` :
un `userEmail` signé par HubSpot prouve que HubSpot a envoyé la valeur, pas que l'utilisateur
possède la boîte — un super-administrateur du portail pourrait créer un utilisateur à l'adresse
d'un membre et hériterait de ses droits. Le `hubspot_id`, lui, est inscrit par ETIC Docs au terme
d'un liage SSO : la correspondance est **attestée**. Un membre dont la fiche ne porte pas encore
`hubspot_id` se lie une fois par le SSO (AUTH-05), qui l'inscrit sur sa fiche (`PATCH /me`,
ci-dessous) : le champ se remplit de lui-même. Les liaisons `rapprochement_email` antérieures
restent valables.

**Scopes d'autorisation et de liage à rattacher à l'application** (`AUTHENTICATION.md` §4,
§3.10) :

| Scope | Statut pour ETIC Docs | Justification |
|---|---|---|
| `eticmembers.directory.link` | **Requis** | Ouvre `PATCH /api/ext/v1/me`, appelé quand le membre confirme le liage de carte (bouton « Lier » de la page de confirmation, AUTH-05) avec le jeton de sa session pour inscrire son identifiant d'utilisateur HubSpot dans l'annuaire. C'est ce qui rend le rapprochement par `hubspot_id` réel pour les liaisons à venir. Sans lui : `403` journalisé, le liage local aboutit quand même — comme pour un `409` (valeur déjà renseignée ou prise), un `403 member_disabled` ou un `401` (jeton révoqué entre l'échange et l'appel : déconnexion d'ETIC Members, SSO désactivé). |
| `eticmembers.authz.read` | **Requis** | Ouvre `GET /api/ext/v1/authz/permissions`, **seule** source des droits d'une requête de carte (AUTH-06) : une requête `hubspot.fetch()` est signée mais ne porte ni cookie ni jeton utilisateur, alors que le `membre_id` est connu par la liaison. Sans ce scope, la route répond `403` et **toute** requête de carte échoue en `502` — il n'y a aucun repli. |

Précisions utiles tirées du contrat (à ne pas ré-inventer côté code) :

- **Demander le minimum de champs** via `fields=` : moins de données transportées, moins de scope
  requis. Sans `fields`, seuls les champs de `directory.read` sont servis, **même si** l'application
  détient le scope contact — l'email et le téléphone sont **opt-in explicite**.
- Un **champ hors scope** répond `403` explicite (jamais d'omission silencieuse), un **champ
  inconnu** `422`.
- `GET /directory/officers` ne couvre **que** les trois postes du bureau — ce n'est pas « tout le
  CA ». Si un besoin « CA complet » apparaît, il passe par `GET /directory/members` filtré,
  pas par une extrapolation de `officers`. `seats=` (v1.1.0) n'en demande que certains : un siège
  non demandé est **absent** de la réponse, un siège demandé vacant vaut `null`. Un siège
  demandé absent de la réponse (les trois sans `seats=`) la rend hors contrat :
  `IntegrationError` `invalid_response`, jamais un siège vacant.
- **Mettre en cache** ce qui change rarement (dirigeants, référentiels) ; ces lectures sont
  rate-limitées et journalisées.

**RGPD (NFR-05)** : l'email utilisé pour le rapprochement AUTH-04 **n'est pas persisté**
(`DATABASE.md` §10). Seul le couple `hubspot_user_id ↔ membre_id` est stocké dans
`liaisons_compte`. Les permissions ne sont jamais stockées.

**Indisponibilité (NFR-06)** : ETIC Members injoignable → l'admin refuse l'accès (l'introspection
est la seule autorité) et la carte affiche un état dégradé explicite. Aucune écriture n'est tentée
sur la base d'une identité non vérifiée.

---

## 3. Google Drive, Docs et Slides

### 3.1 Dispositif

| Élément | Décision | Référence |
|---|---|---|
| Stockage des fichiers | **Drive partagé Google « ETIC Docs »** (100 To) | cahier §6.3 |
| Accès | **Compte de service** Google, membre de ce seul Drive partagé ; un seul compte pour les trois API | INT-05 |
| Identifiants | `GOOGLE_SERVICE_ACCOUNT_JSON`, `GOOGLE_SHARED_DRIVE_ID` — variables d'environnement | NFR-02 |
| Racine de l'arborescence | `GOOGLE_DRIVE_ROOT_FOLDER_ID` — dossier du Drive partagé, vide = sa racine | INT-03 |
| Clients | `integrations/drive.py` (`DriveClient`, et le socle commun aux trois API) et `integrations/docs_slides.py` (`DocsSlidesClient`, remplissage et composition) — `ARCHITECTURE.md` §6. Un service `googleapiclient` est construit **par thread** dans le thread qui exécute l'appel : un `httplib2.Http` n'est pas sûr entre threads | NFR-02, NFR-06, NFR-07 |

**Arborescence imposée (INT-03)** — le client la crée si elle manque, il ne la devine jamais :

```
ETIC Docs/                           (racine du Drive partagé)
└── ETIC Docs TEMPORARY/             ← `GOOGLE_DRIVE_ROOT_FOLDER_ID`, provisoire
    ├── Etudes/                      ← dossiers à plat, un par étude, nommés d'après l'identifiant
    │   ├── 0421 - CE/               ← convention d'étude
    │   ├── 4117 - CC/               ← convention cadre
    │   └── 41171 - BC1/             ← bon de commande n° 1 de la convention cadre 4117
    └── Templates/                   ← templates associés aux types de documents (ADM-03)
```

Le nom du dossier d'une étude suit le cahier §5.1.1 : l'identifiant ouvre toujours le nom, si bien
qu'une recherche Drive sur `41171` retrouve le dossier quel que soit son type. Quand une étude est
alignée sur sa transaction (§1.5), le dossier est renommé plutôt que doublé. Sous le dossier d'une
étude, `Intervenants/<Prénom Nom>/` reçoit les documents d'un intervenant (cahier §6.3). Ce nom
vient du contact HubSpot, qu'ETIC Docs **ne persiste pas** (MET-18) : le dossier d'un document
intervenant n'est pas reconstructible depuis la base, et l'export PDF le retrouve dans les
`parents` du document lui-même.

**Nom d'un document généré** (cahier §15.29) : `<identifiant> - <code> - <libellé du type>`, sans
extension ni donnée personnelle (`3732 - CE AV1 - Avenant à la convention d'étude`). Le PDF exporté
porte le même nom suivi de `.pdf` ; un document déjà produit garde son nom.

Le niveau `ETIC Docs TEMPORARY/` est un **confinement provisoire** : le temps de la mise en
service, tout ce que l'application crée y reste, et la racine du Drive partagé n'est pas touchée.
Vider `GOOGLE_DRIVE_ROOT_FOLDER_ID` remet `Etudes/` et `Templates/` directement à la racine —
c'est la cible. Les documents déjà déposés gardent alors leur identifiant Drive : un déplacement à
la main dans Drive suffit, il ne casse aucun lien.

**Répartition des responsabilités (INT-04)** : PostgreSQL porte les **métadonnées et références**
(identifiant Drive, type, étude, statut) ; le Drive porte les **fichiers**. Le modèle `documents`
ne comporte **aucune colonne de contenu binaire**, et l'ouverture d'un document passe par son lien
Drive.

**Appels Drive émis par le client**, et rien d'autre :

| Appel | Usage | Remarque |
|---|---|---|
| `files.list` | Résoudre un dossier par son nom sous un parent (INT-03) — y compris, sans le créer, celui d'une étude dont la carte affiche le lien | `corpora=drive`, `driveId`, `supportsAllDrives` |
| `files.create` (dossier) | Créer un niveau manquant de l'arborescence | |
| `files.create` (média, `resumable`) | Téléverser un fichier importé ou déposé (ADM-02, PHA-01) | **En flux**, par blocs de 5 Mio : le contenu ne devient jamais un `bytes` en mémoire |
| `files.get` | Métadonnées d'un fichier — vérification d'un template (ADM-03, avec sa `version`, §3.3), dossier parent d'un document dont on exporte le PDF (GEN-05), et taille (`size`) d'une PC, d'une CE ou d'un BC importés en PDF, refusés au-delà de 20 Mio avant d'être téléchargés (PHA-08) | `404` ⇒ identifiant faux ou hors du Drive partagé, rendu comme « absent », pas comme une panne |
| `files.get_media` | **Relire le PDF d'un phasage déjà déposé** pour le renvoyer au fournisseur d'IA avec un contexte complémentaire (PHA-05), et **lire une PC, une CE ou un BC importés en PDF** pour les analyser (PHA-08) | Rendu **en un bloc**, contrairement au téléversement : une API d'IA reçoit le document encodé dans le corps de sa requête, et la taille est déjà bornée au dépôt (20 Mio) |
| `files.copy` | **Copier le template** dans le dossier de l'étude ou de l'intervenant — premier geste de la génération (GEN-03) | Copie **côté serveur** : le contenu ne passe ni par le backend ni par PostgreSQL. La copie garde le `mimeType` de sa source, qui désigne ensuite l'API de remplissage ; elle porte une marque `appProperties` (§3.3) |
| `files.export` | **Exporter un document en PDF** (GEN-05, « à la demande ») ; **lire une PC, une CE ou un BC en Docs ou Slides** pour l'analyser (PHA-08) | Rend des octets : l'export à la demande les reverse aussitôt en fichier dans le même dossier — Drive n'écrit pas un export dans le Drive —, l'analyse les garde **en mémoire**, sans rien déposer (`exporter_pdf_en_memoire`). Plafond **imposé par l'API : 10 Mio** : au-delà, `403 exportSizeLimitExceeded`, que le client rend en `export_trop_volumineux` — l'analyse le refuse avec la consigne d'exporter le document et de le déposer. Un fichier non natif Google (PDF importé) répond `403 fileNotExportable` |
| `files.update` | Renommer le dossier d'une étude alignée sur sa transaction (§1.5), ou un document et son PDF exporté renommés depuis l'admin (`PATCH /documents/{id}/nom`) ; **mettre un fichier ou le dossier d'une étude supprimée à la corbeille** (`trashed`) | Corbeille et non `files.delete` : voir ci-dessous |

**Pas de `files.delete`.** Un brouillon régénéré (GEN-06), la compensation d'une génération
interrompue (NFR-06), le PDF d'un phasage remplacé par un nouveau dépôt (cahier §15.40, après
validation du dépôt ; un échec est journalisé sans défaire le dépôt) et la suppression d'une
étude, quand l'administrateur le demande (tout le dossier de l'étude), mettent à la
**corbeille** (`files.update trashed=true`). `files.delete` —
suppression définitive — exige le rôle *organizer* sur le Drive partagé, que le compte de service
n'a délibérément pas (§3.2) ; et une compensation irréversible serait un mauvais échange. Un
fichier à la corbeille sort des listages (`trashed = false`) et reste récupérable 30 jours.

**Appels Docs et Slides**, et rien d'autre :

| Appel | Usage | Remarque |
|---|---|---|
| `documents.get` (`includeTabsContent=true`), sans masque | Lire un **template** Docs, une fois, pour relever les balises qu'il porte réellement (GEN-04) et, si son texte annonce des marqueurs de rendu, analyser sa structure, tirée de la même réponse ; relire le texte de la **copie composée** dont un bloc conditionnel retiré (GEN-14) a emporté des balises | **Avant** la copie : le refus de GEN-04 ne doit laisser aucun fichier (NFR-06). Tous les onglets, enfants compris — la portée de `replaceAllText` ; corps, cellules de tableau, sommaire, en-têtes, pieds et notes de bas de page. Aucun masque `fields` : un masque silencieusement incomplet ferait manquer une balise |
| `presentations.get`, sans masque | Idem pour un template Slides, dont la structure est **toujours** analysée — ses directives sont dans les notes, que le texte relevé ignore | Texte relevé : diapositives seules — formes, cellules de tableau, éléments groupés (récursif). Ni masters, ni layouts, ni **notes du présentateur** : une balise laissée dans une note est un commentaire de rédaction. Asymétrie volontaire : `pageObjectIds` ne faisant que *restreindre*, le remplacement atteint quand même les notes, donc une balise **déclarée** y est remplie et seule une balise **inconnue du référentiel** y survivrait en clair |
| `documents.batchUpdate` / `presentations.batchUpdate` (`replaceAllText`) | Remplacer les balises `{{cle}}` d'une copie (GEN-03) | Un **seul** lot pour N balises ; même corps de requête, seuls la collection et le nom du paramètre d'identifiant changent |
| `presentations.get` / `documents.get` (`includeTabsContent=true`), **avec masque `fields`** | Lire une **copie** avec ses identifiants d'objets, indices, tailles et tableaux, pour la composer (cahier §5.7). Le template n'est pas lu ainsi : sa structure vient du `get` entier | Masques dans `integrations/docs_slides_structure.py` : ni masters, ni layouts, ni la plupart des styles ; groupes, tableaux imbriqués et onglets enfants décrits sur une profondeur fixe, puis demandés entiers. Les **notes du présentateur sont lues** ici (consignes de composition). Masque à constater sur une vraie copie (§7 n° 18) |
| `presentations.batchUpdate` / `documents.batchUpdate` (requêtes ci-dessous) | Un lot de requêtes de composition en **un** appel, atomique | Réponses rendues par requête, dans l'ordre (`duplicateObject.objectId`, `replaceAllText.occurrencesChanged`…). La composition d'une copie tient en **un** lot, envoyé **avant** le lot `replaceAllText` des balises ordinaires |

**Requêtes de composition** (noms et champs vérifiés contre la référence des deux API ;
constructeurs dans `integrations/docs_slides_requetes.py`) :

| API | Requête | Usage (cahier §5.7) |
|---|---|---|
| Slides | `duplicateObject` (`objectIds` imposés : 5 à 50 caractères, `[A-Za-z0-9_]` puis aussi `-` et `:`) | Diapositive répétée, diapositive de suite, page de grille, carte « option », jalon (GEN-10 à GEN-13) |
| Slides | `deleteObject` | Variante ou carte inutilisée, zone, bloc conditionnel (GEN-10, GEN-11, GEN-14) |
| Slides | `insertTableRows` (**20 lignes au plus** par requête), `deleteTableRow` | Tableau à lignes répétées, échéancier, ligne conditionnelle (GEN-10, GEN-13, GEN-14) |
| Slides | `insertTableColumns` (**20 colonnes au plus** par requête, style de la colonne de référence), `deleteTableColumn` | Colonnes de temps de l'échéancier (GEN-13) |
| Slides | `updateTableColumnProperties` (`columnWidth`, **32 pt au moins**) | Colonnes de temps de même largeur, qui remplissent la zone (GEN-13) |
| Slides | `updateTableRowProperties` (`minRowHeight`) | Lignes étirées pour remplir la zone (GEN-10) |
| Slides | `updateTableCellProperties` (`tableCellBackgroundFill.solidFill.color`) | Barres de l'échéancier (GEN-13) |
| Slides | `updateTextStyle` (`fontSize`, `textRange` `ALL` / `FIXED_RANGE` / `FROM_START_INDEX` ; `cellLocation` obligatoire pour un tableau) | Texte ajusté à son cadre (GEN-12) |
| Slides | `replaceAllText` limité par `pageObjectIds` | Balises d'élément d'une diapositive dupliquée (GEN-12), « (1/2) » d'une diapositive de suite ; sans restriction : numéros du sommaire (GEN-15) |
| Slides | `updatePageElementTransform` (`ABSOLUTE` / `RELATIVE`) | Position des cartes « option » et des jalons (`RELATIVE`, translation pure) (GEN-11, GEN-13) |
| Slides | `updatePageElementsZOrder` (`BRING_TO_FRONT` ; éléments d'une même page, hors groupe) | Jalons posés devant le tableau (GEN-13) |
| Slides | `replaceImage` (`imageReplaceMethod: CENTER_CROP` ; `url` publique, que Google télécharge pendant le lot) | Photo d'un membre à la place de l'image du template dont le texte alternatif porte sa balise (GEN-19). **Une requête par image**, après le remplacement des balises et une relecture de la copie : un `400` (image illisible) devient l'avertissement `photo_non_posee`, l'image du template reste. L'`url` est le lien signé `{ADMIN_BASE_URL}/api/v1/photos/{jeton}` (`services/generation/photos.py`) : identifiant du membre et échéance de 10 minutes chiffrés (AES-GCM, clé dérivée d'`ENCRYPTION_KEY`), rien en base ; la route relit la photo dans l'annuaire (§2.4) et la sert en JPEG, `no-store`. Le lien reste inscrit dans l'image (`sourceUrl`), où il ne sert plus une fois échu |
| Slides | `insertText`, `deleteText` | Remplir une cellule d'une ligne insérée, qui naît vide (GEN-10) ; balises d'une carte remplacées en place, en-tête de l'échéancier, marques et blocs conditionnels (GEN-11, GEN-13, GEN-14) |
| Docs | `insertTableRow` (**une** ligne ; tableau désigné par l'indice de son début), `deleteTableRow` | Tableau des livrables d'un PVF, ligne conditionnelle (GEN-10, GEN-14) |
| Docs | `pinTableHeaderRows` (`pinnedHeaderRowsCount`) | En-tête répété en haut de chaque page (GEN-10) |
| Docs | `deleteContentRange` | Paragraphe conditionnel ; bloc d'un paragraphe à blocs, ou ses marques, en indices UTF-16 du texte lu (GEN-14) |
| Docs | `insertText` | Remplir une ligne insérée (GEN-10) |

Pièges relevés dans la référence, à connaître avant d'écrire un rendu :

- Slides insère **des** lignes (`insertTableRows`) dans un tableau désigné par son **identifiant** ;
  Docs en insère **une** (`insertTableRow`) dans un tableau désigné par l'**indice de son début**.
  Les deux naissent **vides** : on les remplit par `insertText`. Dans Docs, le contenu de la
  première cellule commence à « début du tableau + 3 » (un caractère pour le tableau, un pour la
  ligne, un pour la cellule), et toute insertion **décale** les indices de ce qui suit ;
- Docs `deleteContentRange` refuse (`400`) le dernier retour à la ligne d'un segment ou d'une
  cellule, **une partie** de tableau, et « the newline before a table » sans le tableau : un
  paragraphe conditionnel placé juste avant un tableau ne se supprime pas d'un bloc, ni un
  paragraphe à blocs que ses blocs retirés vident : son texte seul part ;
- Docs : sans `tabId`, une requête vise le **premier** onglet ;
- `updateTableRowStyle.tableHeader` n'est documenté que comme un état ; l'en-tête répété passe
  par `pinTableHeaderRows` ;
- **composer un Google Docs en un seul lot** : toutes les positions viennent d'une seule lecture
  de la copie, et les opérations sont émises **de la fin du document vers son début** — chacune
  ne touche que sa position et ce qui la suit. Seules les cellules des lignes insérées dépendent
  d'une requête du même lot : une ligne vide de `C` cellules occupe `1 + 2C` indices, et le
  contenu de sa cellule `k` commence à `début de ligne + 2 + 2k`. Une balise de bloc qui précède
  un tableau, ou qui clôt le corps, perd son texte mais garde son retour à la ligne (un paragraphe
  vide reste) ;
- **à constater sur un vrai template** (§7 n° 19) : le style (police, gras) du texte inséré dans
  une ligne produite par `insertTableRow` sous la ligne modèle — la référence ne dit pas ce
  qu'une ligne insérée hérite de sa ligne de référence ;
- **composer un Google Slides en un seul lot** : `duplicateObject` place la copie **juste après**
  l'original, d'où des copies créées de la dernière à la première ; leurs identifiants
  (diapositive, tableau, cadres de texte) sont **imposés** par `objectIds` pour que la suite du
  lot les vise sans attendre de réponse. Ce qui doit valoir pour toutes les copies se fait sur le
  modèle **avant** de le dupliquer : directives retirées des notes par `deleteText` sur
  `speakerNotesObjectId` — jamais par un `replaceAllText` limité à une page de notes, que l'API
  refuse —, zone et groupes conditionnels faux supprimés. Les balises d'élément d'une diapositive
  répétée se remplissent par `replaceAllText` limité à la page de **chaque** copie ; un
  `occurrencesChanged` nul y refuse la génération (balise coupée par la mise en forme) ;
- **grille de cartes** : plusieurs cartes d'une même page portent les mêmes balises, qu'aucun
  `replaceAllText` ne distingue (sa seule restriction est la page). Chaque balise d'une carte se
  remplace donc **en place**, aux indices lus dans la copie, de la dernière à la première : le
  texte est inséré **après la première accolade** de la balise, puis la balise est retirée de part
  et d'autre (trois requêtes). La référence dit que le texte inséré prend le style de son voisin
  (« generally preserving the styling of neighboring text ») : inséré dans la balise, il prend
  celui de la balise. La carte d'un élément optionnel est une copie de la carte « option »
  (`duplicateObject` d'un groupe, ses enfants aux identifiants imposés), décalée par une
  translation `RELATIVE` de la différence des deux positions ;
- **échéancier** : les colonnes de temps se règlent **sur le modèle**, avant sa duplication —
  insérées à droite de la dernière (elles en prennent le style), supprimées depuis la fin, puis
  toutes à la même largeur, jamais sous 32 pt —, l'en-tête aussi. Les jalons sont des copies des
  formes de la légende, déplacées par translation `RELATIVE` sur la fin de leur semaine et
  passées au premier plan (`updatePageElementsZOrder`, que Slides refuse à un élément groupé :
  la légende des jalons est posée hors de tout groupe). Leur ordonnée suppose que chaque ligne
  garde la hauteur de la ligne modèle ;
- **sommaire et pagination** viennent **en dernier** dans le lot : `{{#continued}}` par
  `replaceAllText` limité à chaque page d'un même modèle, `{{#page X}}`, `{{#pages}}` et
  `{{#appendix_pages}}` par un `replaceAllText` sans restriction, une fois l'ordre final connu ;
- **budget de temps (NFR-10)** : toute la composition, grille et échéancier paginés compris, tient
  en **un** `batchUpdate` — une CE de 12 phases en compte environ 260 requêtes — grâce aux
  identifiants imposés ; le coût d'une génération se compte en appels, pas en requêtes (§3.3) ;
- **à constater sur un vrai Slides** : la liste est au §7 n° 20 et 21 ;
- un lot reste atomique, quel qu'en soit le contenu : une requête invalide fait échouer le lot
  entier. Une composition en **plusieurs** lots, elle, ne l'est pas : un échec au deuxième laisse
  la copie à moitié composée, et c'est la copie entière qui doit partir à la corbeille (NFR-06,
  GEN-09).

Ce que la référence des deux API garantit réellement — c'est ce qui justifie le lot unique,
l'économie d'appels n'en étant que le bénéfice visible :

- « Each request is validated before being applied. If any request is not valid, then the entire
  request will fail and nothing will be applied. » ;
- « The updates in your request are guaranteed to be applied together atomically. » — les N
  remplacements sont **une seule** transaction côté Google : jamais de document à moitié rempli ;
- portée : `tabsCriteria` omis (Docs) → « When omitted, the replacement applies to all tabs » ;
  `pageObjectIds` omis (Slides) → « If non-empty, limits the matches to page elements only on the
  given pages », donc toutes les diapositives, et le critère cherche « text in a shape » et « in
  the shape or table » (formes **et** tableaux). `matchCase` est posé à `true` : `{{Client}}` et
  `{{client}}` sont deux balises ;
- les réponses arrivent **dans l'ordre des requêtes** et portent `occurrencesChanged`, rendu par
  texte cherché. **`0` occurrence n'est pas une erreur** — c'est une balise déclarée au
  référentiel (cahier §8.3) que le template ne contient pas, et l'appel réussit.

Ce que les deux références **ne** disent pas, et qu'on ne promet donc pas : le sort d'une balise
coupée en deux fragments de mise en forme dans le template (une lettre passée en gras). Cela se
constate sur un vrai template, pas dans un test. La **lecture**, elle, recolle les `textRun` d'un
même paragraphe avant de rendre le texte : une balise fragmentée est bien **relevée**, et si elle
n'était pas remplacée, son `occurrencesChanged` nul le dirait.

La convention `{{cle}}` vit dans la résolution des balises, pas dans le client d'intégration, qui
reçoit un dictionnaire **texte cherché → texte de remplacement** et ne connaît pas les accolades
(`ARCHITECTURE.md` §6). Une balise **sans valeur** n'est pas l'affaire du client : GEN-04 refuse
de générer **avant** la copie du template, là où la provenance de la donnée manquante est connue.

### 3.2 Moindre privilège (INT-05, NFR-03)

La vraie frontière de privilège n'est pas le scope OAuth, c'est **le périmètre d'accès du compte de
service** : il est membre du **seul** Drive partagé « ETIC Docs » et d'aucune autre ressource
Google. Aucune délégation à l'échelle du domaine (*domain-wide delegation*) n'est nécessaire ni
demandée — un compte de service avec délégation pourrait usurper n'importe quel utilisateur du
domaine, ce qui est sans commune mesure avec le besoin.

| Point | Décision |
|---|---|
| Rôle sur le Drive partagé | Le **minimum permettant de créer des dossiers et de téléverser** dans `Etudes/`, de **lire** `Templates/`, et — pour la génération — de **copier**, **modifier** et **mettre à la corbeille** un fichier. **À CONFIRMER** au paramétrage (§7 n° 5) : « Gestionnaire de contenu » suffit *a priori* ; « Gestionnaire » (qui peut modifier les membres du Drive) est à éviter. C'est cette borne qui a fixé la corbeille plutôt que `files.delete` (§3.1), lequel exige *organizer*, c'est-à-dire « Gestionnaire ». |
| Scope OAuth | **`https://www.googleapis.com/auth/drive`**. `drive.file`, plus restrictif, ne donne accès qu'aux fichiers créés ou ouverts par l'application : il ne couvre pas la lecture des templates **déposés par un humain** dans `ETIC Docs/Templates`, dont ADM-03 a besoin (le référentiel des types associe un `template_drive_file_id` choisi parmi ces fichiers). Google n'offre aucun scope limité à un Drive partagé : le privilège est borné par l'**appartenance au seul Drive « ETIC Docs »**, et par l'absence de délégation à l'échelle du domaine. |
| Scopes de la génération (Docs et Slides) | **Aucun scope supplémentaire.** `documents.batchUpdate` et `presentations.batchUpdate` acceptent tous deux `https://www.googleapis.com/auth/drive`, déjà demandé. La génération composée n'y change rien : un scope s'accorde **par méthode**, pas par sorte de requête, et ses requêtes passent par ces deux mêmes `batchUpdate` ; sa lecture, par les deux mêmes `get`. Ajouter `auth/documents` et `auth/presentations` n'aurait **rien restreint** : ces scopes s'**ajoutent** à celui du Drive, dont la génération a besoin de bout en bout (copier, exporter, téléverser). Un test fige l'égalité des scopes Docs/Slides et Drive. |
| API à activer dans le projet Google Cloud | **API Google Docs** et **API Google Slides**, en plus de l'API Drive. Ce n'est **pas** une affaire de scope : une API non activée répond `403 accessNotConfigured` même avec le bon scope — traduit en `502 service=drive` lisible, mais dont la cause est une case à cocher dans la console. **Action de paramétrage** avant la première génération. |

### 3.3 Quotas et résilience (risque 14.3)

- Les quotas de l'API Drive sont **par projet Google Cloud** et se relèvent dans la console
  (IAM & Admin → Quotas). Ils ne sont **pas recopiés ici** : une valeur recopiée devient fausse
  sans prévenir. À relever au paramétrage et à surveiller.
- **Minimiser les appels** : les listages de l'explorateur (ADM-01) et de la carte sont servis
  **depuis PostgreSQL** (INT-04), jamais en interrogeant le Drive. Le Drive n'est appelé que pour
  téléverser, créer un dossier, copier, exporter ou produire un lien.
- **Retries** : la politique commune (§0) s'applique ; Google renvoie `403` avec des raisons de type
  quota (`userRateLimitExceeded`, `rateLimitExceeded`) qui, contrairement à un 403 de permission,
  **doivent** être retentées avec backoff. Le client distingue les deux — un 403 de permission
  retenté trois fois reste un 403 de permission. Ces rejeux sont ceux de `googleapiclient`
  (`num_retries`), et ils ne valent **que pour les appels idempotents** : lectures, création de
  dossier, corbeille, téléversement.
- **Trois appels ne sont jamais rejoués** (`num_retries=0`) :
  - `files.copy` : un rejeu après une copie réussie en ferait une seconde ;
  - **`batchUpdate`** : `googleapiclient` rejoue aussi après un délai dépassé ou un `5xx`, quand
    Google a pu appliquer le lot. Rejoué, un lot de composition Slides échoue en `400`
    (identifiants déjà pris), un lot Docs insère ou supprime une seconde fois à des indices
    décalés, et un remplacement rend `occurrencesChanged = 0`, donc un faux `409
    balise_non_remplacee`. Rendre le rejeu sûr par `writeControl.requiredRevisionId` coûterait une
    lecture de plus par lot et un rejeu à interpréter (`400` de révision : appliqué ou non ?), pour
    un gain qu'un utilisateur obtient en relançant ; ce n'est pas retenu. Un lot en échec fait
    échouer la génération, compensée (copie à la corbeille, NFR-06) ;
  - `files.export` : il ne modifie rien, mais trois exports à 40 s dépasseraient les 90 s de la
    carte. Un export en échec se relance.
- **Délais par sorte d'appel** (NFR-07). `httplib2` fixe le délai d'une connexion à son
  ouverture : chaque délai a donc son propre service, par thread.

  | Appel | Variable | Défaut | Rejeux |
  |---|---|---|---|
  | Lectures (`files.get`, `files.list`, `documents.get`, `presentations.get`, `get_media`), création de dossier, corbeille, bloc de téléversement | `EXTERNAL_TIMEOUT_SECONDS` | 10 s | `EXTERNAL_MAX_RETRIES` |
  | `files.copy` | `GOOGLE_TIMEOUT_COPIE_SECONDS` | 20 s | aucun |
  | `documents.batchUpdate`, `presentations.batchUpdate` (composition, remplacement) | `GOOGLE_TIMEOUT_LOT_SECONDS` | 20 s | aucun |
  | `files.export` (PDF) | `GOOGLE_TIMEOUT_EXPORT_SECONDS` | 40 s | aucun |

  Les trois variables sont bornées sous 90 s, le délai après lequel la carte abandonne une
  génération (`hubspot-card/README.md`). Le pire cas des appels lourds d'une génération composée
  — une copie et deux lots bloqués jusqu'à leur délai — fait 60 s, ce qui laisse 30 s à
  HubSpot et aux lectures ; un export bloqué, 40 s sur les 90 de sa route. Les durées nominales
  estimées (copie et lot d'une CE de 40 diapositives : quelques secondes ; export : 5 à 15 s)
  restent à **mesurer en recette** (§7 n° 22), et les défauts à ajuster d'après elles.
  **Aucune échéance ne borne la chaîne entière** : des lectures rejouées jusqu'au bout et des
  appels lourds tous bloqués dépassent les 90 s ; la carte abandonne alors, et le serveur
  termine (document créé, ou copie compensée) sans que l'utilisateur le voie — dette connue.
- **Connexion inactive** : une connexion persistante reprise après une inactivité peut avoir été
  coupée côté Google ou réseau, d'où un `Broken pipe` (rejoué) ou une requête sans réponse
  jusqu'au délai, assez pour épuiser le budget de 8 s du lien du dossier. Un thread inactif depuis
  plus d'une minute (`INACTIVITE_MAX_CONNEXION_SECONDES`) ferme donc ses connexions avant son
  appel, et en rouvre une : une poignée de main TLS.
- **Copie incertaine** : une copie dont l'appel échoue par délai dépassé, erreur réseau ou
  `5xx` a pu être faite par Google, sans que l'appelant en ait l'identifiant. Chaque copie porte
  une marque aléatoire, propriété privée de l'application (`appProperties.eticdocs_copie`) ; le
  client la cherche dans le dossier cible (`appProperties has { key=… and value=… }`, trois
  recherches à 0, 2 et 7 s) et met ce qu'il trouve à la corbeille, avant de relever l'erreur
  d'origine. La marque, et non le nom : le brouillon qu'une régénération remplace porte le même
  nom, dans le même dossier, et reste le document de l'étude tant que la nouvelle copie n'est pas
  référencée. Introuvable, ou recherche en panne : un avertissement donne le dossier et la marque
  pour une reprise à la main (`copie peut-être orpheline`), sans le nom du fichier (NFR-05). Une
  copie que Google achève après la dernière recherche reste orpheline : le cas est journalisé,
  pas résolu.
- **Exécuteur réservé** : les appels Google passent par un exécuteur de 8 threads qui leur est
  propre, et non par l'exécuteur par défaut de la boucle, qui sert aussi la résolution DNS des
  clients httpx (HubSpot, ETIC Members) : des appels Google lents ne retardent pas les autres
  intégrations. Au-delà de 8 appels simultanés, les suivants attendent leur tour, attente que leur
  délai ne compte pas.
- **Dette connue — attentes de rejeu** : `googleapiclient` attend au plus 2 s puis 4 s entre
  deux tentatives, alors que les quotas Docs et Slides se comptent par minute et par
  utilisateur (le compte de service en est un seul, pour toute l'association). Un vrai `429` de
  quota ne se lève pas en 6 s ; l'attendre ne tiendrait pas dans les 90 s de la carte. Hors
  d'atteinte au volume actuel (deux écritures par génération) : à reprendre si les quotas se
  rapprochent, par un rejeu manuel du seul `429` des lots (refusé avant traitement, donc sûr).
- **Appels sur Drive partagé** : les requêtes Drive doivent porter les paramètres de prise en charge
  des Drives partagés (`supportsAllDrives`, `includeItemsFromAllDrives`) ; sans eux, l'API se
  comporte comme si le contenu n'existait pas — panne silencieuse et déroutante.
- **Ce qu'une génération coûte** (GEN-03), une fois les dossiers en cache mémoire : `files.get`
  sur le template, **un** `documents.get`/`presentations.get` pour relever ses balises et, s'il
  porte des marqueurs, analyser sa structure (texte et structure tirés de la même réponse),
  `files.copy`, puis **un seul** `batchUpdate` — quatre appels, quel que soit le nombre de
  balises. Une génération **composée** coûte en plus une lecture structurée de la copie, **un**
  `batchUpdate` de composition et, quand un retrait (bloc, diapositive, variante, carte) a pu
  emporter des balises, une relecture du texte : le nombre de lots, et non le nombre de requêtes,
  fait le coût (NFR-10). Une régénération ajoute un `files.update` (corbeille de l'ancien
  fichier, et un second pour son PDF s'il en avait un) ; un export PDF coûte `files.export` +
  `files.create`, plus un `files.update` si un PDF précédent part à la corbeille, et un
  `files.get` quand le dossier n'est pas connu. Un aperçu (GEN-04) s'arrête aux deux premiers :
  **aucune copie** avant que la génération ne soit décidée ; l'enregistrement d'une fenêtre de la
  génération (GEN-17, GEN-18) rend l'aperçu recalculé au même prix, avec **une seule**
  resynchronisation HubSpot. Le premier appel d'un processus paie en plus la résolution des
  dossiers de l'arborescence (un `files.list`, et un `files.create` par niveau absent).
- **Analyse des templates en cache** : chaque examen d'un template lit sa **révision** — un
  `documents.get`/`presentations.get` sous masque `fields=revisionId`, de quelques octets. Ce que
  la lecture entière en a tiré est gardé **par processus** sous la clé
  `file_id|révision|type MIME|cible` (5 min, 64 entrées), la révision étant celle de la lecture
  entière elle-même. Un template inchangé ne coûte donc que son `files.get` et cette lecture
  masquée, au lieu de la lecture entière (plusieurs centaines de Ko) et de son analyse. La
  révision change dès l'enregistrement d'une modification, et le template est relu à l'examen
  suivant ; pas la `version` de Drive, qui ne suit l'édition d'un Google Docs qu'après plusieurs
  minutes. Google la dit opaque et susceptible de changer pour des raisons internes : au pire, une
  relecture de trop — elle ne sert qu'au cache, jamais conservée. La **copie** n'est jamais en
  cache : sa lecture structurée a lieu à chaque génération composée.
- **Ordre des gestes, et ce qu'il garantit** (NFR-06) : la copie du template est le **premier**
  geste irréversible, et tout échec postérieur la met à la corbeille. La corbeille du fichier
  **remplacé** (GEN-06) et celle du **PDF précédent** (GEN-05) viennent, elles, *après* le `commit`
  de la nouvelle référence : tant qu'elle n'est pas validée, l'ancien fichier est le seul que le
  document possède. Un `commit` refusé ne laisse donc rien du tout ; une corbeille refusée après le
  `commit` laisse un fichier non référencé dans le dossier de l'étude, journalisé avec son
  identifiant — l'action, elle, a bien eu lieu, et la faire échouer produirait une copie de plus.

---

## 4. Signature électronique — LiveConsent

**Lot 3** (cahier §3.4, §6.4), premier volet : l'envoi en signature. Le client est testé sur l'API
simulée (`respx`, d'après la documentation `https://liveconsent.readme.io/`) ; aucun appel au
service réel n'a encore été fait : les constats attendus sont au §7 n° 23.

### 4.1 Dispositif (INT-06)

Le domaine ne connaît qu'une interface **neutre** (`integrations/signature/base.py` :
`envoyer`, `retrouver`, `statut`, `annuler`, `relancer`, `telecharger_signe`) ;
`integrations/signature/liveconsent.py` est le seul module qui parle à LiveConsent, et un double
sans réseau sert au développement et aux tests (`ARCHITECTURE.md` §6). Changer de prestataire
reste l'affaire d'une classe (risque 14.6).

Configuration (`SIGNATURE_FOURNISSEUR`, `LIVECONSENT_*`) : `EXPLOITATION.md` §1, « Variables de
la signature électronique » ; garde de démarrage : `ARCHITECTURE.md` §3.2.

### 4.2 Authentification

`POST {LIVECONSENT_API_BASE}/account/auth/api-secret-key`, corps `{username, developer_key,
secret_key}` → `{authorization_token, expires_at}` (ISO 8601). Chaque appel porte ensuite deux
**en-têtes**, `developer_key` et `authorization_token`.

- Le jeton vaut **1 heure**. Il est gardé en mémoire du processus (jamais en base), sous un verrou
  asyncio : des appels simultanés ne déclenchent qu'une authentification.
- Renouvelé **4 minutes** avant `expires_at` : LiveConsent rend le **même** jeton tant qu'il lui
  reste plus de 5 minutes, et recommande de se réauthentifier environ 4 minutes avant l'échéance.
- Un `401` sur un appel jette le jeton et rejoue l'appel **une** fois avec un jeton neuf — sûr même
  pour une création, un `401` n'ayant rien consommé.
- Un `403` à l'authentification : code `acces_refuse`, message qui cite le motif de LiveConsent ;
  sa documentation ne prévoit ce refus que pour une IP non autorisée pour la clé (jamais constaté,
  §7 n° 23 (g)), des identifiants refusés sortant en `400` ou `401`.
- Tout refus garde son `return_code` (`code_service`), cité avec la description.

### 4.3 Opérations

| Opération | Appel LiveConsent | Rejeu |
|---|---|---|
| `envoyer` | `POST /createrequest` — `request` : `request_name`, `signatures_order=true`, `unique_submit_id` (référence du dossier côté ETIC Docs), `request_callback_url` (HTTPS, 240 caractères au plus), `request_custom` (id du document) ; `documents` : un PDF en `base64` ; `recipients` : `firstname`, `lastname`, `email`, `phone` s'il est connu, `code_delivery=email`, `recipient_unique_id` = **rôle métier** (`president`, `signataire`, `intervenant` — jamais l'e-mail), `order` ; `signatures` : une par emplacement, `signature_page_number`, `coordinates_type=pdf`, `signature_position` `"x,y"` en points arrondis → `201 {request_id}` | **jamais** : une création est facturée |
| `retrouver` | `GET /request/status`, en-têtes `request_id` = référence du dossier et `request_id_type=unique_submit_id` → `request_id`, puis `statut()` ; `return_code` 21 (« request_id not exist ») → absente (`None`) ; toute autre défaillance lève, un `404` sans ce code compris — l'absence n'est jamais présumée | oui (lectures) |
| `statut` | `GET /request/status` et `GET /request/recipientsstatus`, lancés ensemble, identifiant en en-tête `request_id` | oui (lectures) |
| `annuler` | `POST /request/abandon` `{request_id, send_notification: true}` — le motif reste chez ETIC Docs. Succès HTTP = abandon fait ; l'état rendu est relu par `statut()` (la réponse n'est pas tenue de porter `request_status`), ou vaut `annule` si la relecture échoue | jamais |
| `relancer` | `POST /request/addextratime` `{request_id, send_notification: true}` : prolonge la demande et renotifie les signataires. Succès HTTP = prolongation faite ; `expire_date`, si la réponse le porte, devient l'échéance de la demande ; état relu par `statut()` | jamais : chaque appel renvoie un e-mail |
| `telecharger_signe` | `GET /request/documents`, en-têtes `request_id`, `download_type=base64` → `archive_content` (zip en base64) : le **seul** PDF de l'archive est extrait par blocs, 50 Mo au plus | oui |
| `telecharger_certificat` (hors interface neutre) | `GET /request/certificates`, mêmes en-têtes, `language=fr` → certificat de preuve, extrait de même | oui |

Délai des appels qui transportent un PDF (création, archives) : 30 s ; les autres gardent
`EXTERNAL_TIMEOUT_SECONDS`. Tous sont bornés par le budget des appels interactifs (§0), qui ne
réduit pas le délai de 30 s d'un transport de PDF.

### 4.4 Correspondance des statuts

| `request_status` | Libellé LiveConsent | `StatutSignature` |
|---|---|---|
| 2 | `REQUEST_DRAFT` | `brouillon` |
| 3 | `REQUEST_ACCEPTED` (tout est signé) | `signe` |
| 4 | `REQUEST_LIVE` (signatures attendues) | `envoye` |
| 5 | `REQUEST_CANCELED` (annulée par ETIC) | `annule` |
| 6 | `REQUEST_REJECTED` (refusée par un destinataire) | `refuse` |
| 7 | `REQUEST_EXPIRED` | `expire` |

| `recipient_status` | Libellé LiveConsent | `StatutSignataire` |
|---|---|---|
| 1 | `RECIPIENT_TREATED` (pas encore sollicité : son tour n'est pas venu) | `en_attente` |
| 2 | `RECIPIENT_SENT` | `envoye` |
| 3 | `RECIPIENT_OPENED` | `ouvert` |
| 4 | `RECIPIENT_SIGNED` | `signe` |
| 5 | `RECIPIENT_REJECTED` | `refuse` |

`request_status_date` devient l'horodatage du dossier (pour `3`, la date de la dernière
signature, §4.7). Un statut inconnu est une `IntegrationError` `invalid_response`, jamais un statut
deviné. Le suivi par signataire garde l'ordre, le rôle, le statut et la date, **jamais l'e-mail**
que LiveConsent renvoie (MET-18) ; l'ordre est le rang dans la réponse, qui ne porte pas de champ
`order` (§7 n° 23). Le rôle est le `recipient_unique_id` s'il est l'un des rôles métier, sinon
`None` : le service écarte alors le signataire du suivi et le journalise — jamais un rôle inventé
ni déduit de son rang, qui n'est pas fiable.

### 4.5 Rappel (callback) et sa sécurité

LiveConsent appelle `request_callback_url` en **GET** à chaque événement, avec `requestId`,
`status`, `recipientEmail`, `eventDate`… en query string, et attend la réponse exacte `OK`. Sans
elle, il réessaie après 5, 15, 30, 60 puis 90 minutes, puis abandonne ce rappel **et les suivants**
de la demande. Le rappel **n'est ni signé ni authentifié** (seule une restriction par IP est
proposée). D'où deux règles :

- **Jeton dans l'URL** : chaque dossier a sa propre adresse de rappel,
  `{ADMIN_BASE_URL}/api/v1/signature/retour/{jeton}` — l'API est servie sous le domaine de l'admin
  (`EXPLOITATION.md` §1, routage `/api`) —, avec un jeton aléatoire (`secrets.token_urlsafe(32)`,
  43 caractères) dont seule l'**empreinte SHA-256** est stockée (`DATABASE.md` §4.20). Un jeton
  inconnu est ignoré.
- **Relecture du statut** : le contenu du rappel n'est jamais cru. Il ne sert que de signal : le
  service relit l'état par `statut()` (`GET /request/status`), qui seul fait foi. Un rappel forgé
  avec un jeton valide ne peut donc que déclencher une relecture.

La route répond `OK` en `text/plain` **tout de suite et quel que soit le jeton**, puis traite en
tâche de fond : un rappel n'attend ni le prestataire ni le Drive, et la réponse ne dit pas si un
jeton existe. Son débit est limité de sorte qu'une rafale de jetons au hasard ne fasse pas refuser
les vrais rappels (`ARCHITECTURE.md` §3.3, §7).

**Ce que le service en tire** (`ARCHITECTURE.md` §1, `services/signature/`) :

- **Balayage de secours** toutes les `SIGNATURE_BALAYAGE_MINUTES` (60 par défaut, `0` le
  désactive) : chaque dossier ouvert est relu par le même chemin que le rappel. Il rattrape un
  rappel perdu ou abandonné par LiveConsent, et un dépôt Drive en panne.
- **Envoi au sort incertain** (délai dépassé, erreur réseau, `5xx` à la création) : la demande a
  pu être créée, et facturée. Elle est cherchée par `retrouver` (référence `unique_submit_id`)
  avant de conclure ; recherche en échec, le dossier reste ouvert pour le balayage, et
  l'utilisateur lit un `502` qui lui dit de ne pas renvoyer. Tant que la recherche échoue,
  l'envoi ne s'annule pas non plus ; au troisième balayage en échec, une alerte Slack part
  (§8.3), et la réponse de LiveConsent est au journal des erreurs. Un refus net (`4xx`) à la
  création ne crée rien.
- **Issue** : `signe` → PDF signé et certificat téléchargés, déposés dans le dossier Drive du
  document sous `<nom> - signé.pdf` et `<nom> - certificat.pdf` (le certificat, propre à
  LiveConsent, n'empêche jamais la clôture) ; `refuse`, `expire`, `annule` → document rendu au
  brouillon (cahier §15.32).

### 4.6 Erreurs, journalisation

Toute défaillance est une `IntegrationError(service="signature")`, traduite au bord en `502`
(NFR-06), sauf les refus nets de la création, que le service d'envoi traduit en `409` métier
(`credits_insuffisants` ou `demande_refusee` en `details.raison`, avec `details.statut_service`
et `details.motif_service`), et `statut_incompatible` sur une annulation ou une relance
(`409 signature_terminee`, après application de l'issue relue). La cause d'un refus n'est
**jamais déduite du seul statut HTTP** : LiveConsent rend un refus en `{"return_code": n,
"description": "…"}` (table « Values and Description for Errors » de sa documentation) ; un `412`
à la création peut dire crédits insuffisants (`return_code` 2) ou limite de brouillons dépassée
(3). Seul `return_code` 2 vaut `credits_insuffisants` ; la description, le motif, figure dans le
message montré (avec le `return_code`, en `details.code_service`), dans les détails de l'erreur et
au journal des erreurs.

**Crédits** : `GET /account/details` rend deux soldes, `credits` (le compte de l'utilisateur
d'API) et `group_credits` (le groupe « ETIC INSA Lyon », partagé). Constaté en production : le
compte d'ETIC Docs n'a aucun crédit propre et ses envois passent, ils consomment donc les crédits
du **groupe** ; l'ordre de consommation quand les deux sont pourvus n'est pas documenté (§7 n° 23).
Une demande consomme un crédit ; `createrequest` est une fonction « HigherLevel », limitée à
120 appels par heure (`GET /account/apilimits`). Une création au sort incertain
n'est rendue en erreur qu'après la recherche par référence (§4.5). Codes propres à la signature :

| Code | Cause |
|---|---|
| `credits_insuffisants` | `412` à la création avec `return_code` 2 — message explicite, alerte INT-13, rien n'est créé |
| `demande_refusee` | tout autre `4xx` à la création (hors `401`/`403`) : description et `return_code` de LiveConsent cités, ou « sans en donner le motif » ; rien n'est créé |
| `statut_incompatible` | `412` à l'abandon ou à la prolongation (le fournisseur factice rend le même code) : la relecture de l'état tranche — terminée, `409 signature_terminee` ; toujours en cours, `409 demande_refusee` avec le motif de LiveConsent |
| `acces_refuse` | `403` à l'authentification : motif de LiveConsent cité ; la documentation réserve ce refus à une IP non autorisée |
| `configuration_absente` | identifiants `LIVECONSENT_*` absents (dev), aucun appel |
| `invalid_request` | demande refusée avant tout appel : aucun signataire, rôle en double, document non PDF, rappel non HTTPS ou trop long |
| `invalid_response` | réponse hors contrat : statut inconnu, archive illisible, zéro ou plusieurs PDF, PDF trop volumineux |

**Jamais journalisés** : corps de requête ou de réponse, PDF, e-mails, jeton, clés. Les journaux ne
portent que méthode, chemin, statut et code, plus le motif d'un refus de création (ci-dessus) ;
l'identifiant de la demande voyage en en-tête, pas
dans le chemin.

### 4.7 Date de signature

Un document signé par LiveConsent reçoit dans `documents.signe_le` la date de la dernière signature
(`request_status_date` du statut `3`), à la place de la date présumée qu'il porterait sinon
(cahier §15.16, `DATABASE.md` §4.5), dans le même `UPDATE` que le statut.

---

## 5. Pennylane

**Non intégré, et ce n'est pas un oubli** (cahier §6.5). La comptabilité et la **génération des
factures** sont gérées par Pennylane, qui dispose de sa propre extension HubSpot.

- **ETIC Docs ne génère aucune facture** et **n'appelle pas l'API Pennylane.** Aucun endpoint,
  aucun écran de génération de facture, aucune variable d'environnement Pennylane.
- ETIC Docs se limite au **référencement et à la visualisation** des documents de trésorerie
  (FA / FI / FS) rattachés à une étude, **comme tout autre document** (INT-07) : import manuel
  (ADM-02), stockage Drive (INT-03), affichage dans l'explorateur (ADM-01) et dans la section
  « Gestion trésorerie » de la carte (HUB-02), avec son lien Drive.

Le jour où une synchronisation Pennylane serait souhaitée, c'est une **décision de cahier des
charges**, pas une évolution technique : elle passe par `CAHIER_DES_CHARGES.md` avant d'arriver ici.

---

## 6. Anthropic (Claude)

Client : `backend/app/integrations/ia/` (`ARCHITECTURE.md` §6). Dépendance `anthropic>=2.3,<3`
(`backend/pyproject.toml`) ; le SDK 2.x parle la version d'API `2026-10-21` et envoie la clé en
`Authorization: Bearer` (plus en `x-api-key`). Le SDK embarque son propre client HTTP,
**`httpx2`**, distinct du `httpx` 0.28 des autres intégrations ; les deux paquets coexistent, aucun
code n'est partagé — et le filet `respx` de la suite de tests, qui intercepte `httpx`, **ne voit
pas** le trafic du SDK (la simulation se fait au niveau du client du SDK).

### 6.1 Usage et abstraction (INT-08)

L'analyse du phasage technique et des documents commerciaux (cahier §5.6) : extraction structurée
d'un PDF — phasage, PC, CE ou BC (PHA-08) —, conforme à un schéma imposé, avec **déclaration des
manques plutôt qu'inférence** (PHA-02). Au-delà des blocs du phasage, le schéma recueille
l'acompte, le type de client, les dates de signature et de fin d'étude, la durée de la garantie en
mois (une durée en années entières s'y compte en mois, toute autre durée reste vide) et le montant
total imprimé, facultatifs et jamais déclarés manquants (PHA-09) ; dans chaque livrable, ses
**limites** propres, recopiées là où le document les écrit pour lui, facultatives et jamais
déclarées manquantes. Les textes qui énumèrent (fonctionnalités, objectifs, limites, actions d'une
phase) sont demandés un élément par ligne **dans la description du champ** du schéma : un prompt
système réglé dans l'admin ne retire pas cette consigne.

Une **convention cadre** (sous une étude CC) a son analyse propre : son schéma
(`schemas/extraction_convention_cadre.py`) ne recueille que la synthèse — description, objectifs
un par entrée —, le type de client, les **dates des cartouches de signature électronique**,
toutes, et la **durée de la convention** en mois ; son prompt système propre, réglable dans le
groupe « Analyse d'une convention cadre » de la page Prompts IA, et l'introduction de sa fiche de
l'étude (synthèse, type de client) sont dans `integrations/ia/prompt.py`. L'IA recopie, sans
comparer ni calculer : la date de signature (la dernière des cartouches) et la date de fin
(signature plus durée) sont calculées par le backend (cahier §15.55). Aucun manque n'y bloque.

Le backend ne connaît que l'interface neutre de `integrations/ia/base.py` — entrée : PDF et sa
nature (qui choisit la consigne d'analyse), schéma attendu, contexte complémentaire de l'étude
éventuel (dès le premier appel quand il y en a un), et **soit** la fiche de l'étude (toute nouvelle
analyse d'une étude qui sait déjà quelque chose : ce que le document met à jour, PHA-09), **soit**
la fiche de base (« compléter » : la fiche actuelle, que l'IA modifie selon le contexte, §15.47) ;
sortie : résultat conforme au schéma et liste des manques. Les manques que retient l'analyse sont
classés par le backend, pas par l'IA (PHA-10). Deux
implémentations : la réelle et un double sans réseau. Un autre fournisseur s'ajoute comme une
classe, sans toucher à l'appelant (cahier §3.4, §6.6).

### 6.2 Contrat d'API exercé

Points repris de la documentation Anthropic et du SDK `anthropic` 2.x :

| Point | Ce qui est utilisé |
|---|---|
| Endpoint | `POST /v1/messages` en flux, via `AsyncAnthropic().messages.stream(...)` puis `get_final_message()` |
| Document PDF | bloc `{"type": "document", "source": {"type": "base64", "media_type": "application/pdf", …}}`, placé **avant** le texte qui l'accompagne |
| Sortie structurée | `output_config={"format": {"type": "json_schema", "schema": …}}`, schéma dérivé du modèle Pydantic par `anthropic.transform_schema` |
| Réflexion | `thinking={"type": "adaptive"}` — le modèle décide de la profondeur de son raisonnement |
| Effort | `output_config.effort`, réglage `ia.effort` (§6.3), toujours envoyé : le défaut du fournisseur varie selon le modèle (`high` sur Opus 5), un changement de modèle ne change pas l'effort |
| Plafond de réponse | `max_tokens = 16 000`, réflexion comprise |
| Consommation | `usage.input_tokens` / `usage.output_tokens` / `usage.cache_read_input_tokens` |
| Erreurs | exceptions typées du SDK (`APITimeoutError`, `AuthenticationError`, `NotFoundError`, `APIStatusError`…) |
| Catalogue des modèles | `GET /v1/models`, via `Anthropic().models.list()` (paginé par le SDK) : alimente la liste déroulante du réglage `ia.modele`. Seuls les modèles dont `capabilities` déclare `thinking.types.adaptive` **et** `structured_outputs` sont proposés ; un modèle sans `capabilities` est gardé. Pages de 1 000, délai de lecture 10 s, un rejeu au plus ; l'admin ne relit la liste qu'au changement de clé |

**Limites de l'API à connaître** : requête plafonnée à 32 Mo et PDF à 600 pages (100 pages sur les
modèles à fenêtre de 200 k). ETIC Docs refuse **avant l'appel** un PDF de plus de 20 Mio — l'encodage
base64 multiplie le volume par ~4/3 — avec le code `document_trop_volumineux` ; le nombre de pages
n'est pas contrôlé, il faudrait ouvrir le document pour cela.

**Ce que la sortie structurée ne garantit pas.** Le SDK ne transmet du schéma JSON que le sous-ensemble
que l'API sait imposer : les bornes (`ge`), longueurs (`min_length`) et motifs sont **déplacés dans la
description** du schéma, où ils ne sont qu'indicatifs. La conformité fine est donc vérifiée par la
validation Pydantic du backend (`app/schemas/extraction_phasage.py`), qui rejette la réponse en
`reponse_invalide`. C'est ce que PHA-02 demande : « garanti par la sortie structurée, **puis vérifié**
par la validation Pydantic ».

**Complexité du schéma.** L'API refuse en `400` un schéma de plus de 16 champs à type union (« type
ou `null` ») ou de plus de 24 champs facultatifs. Les textes libres facultatifs partent donc en
simples chaînes, la chaîne vide valant absence et redevenant `null` à la validation ; un test borne
les deux comptes. Un schéma refusé, un document illisible ou un crédit épuisé sortent tous en `400`
`invalid_request_error`, sans code machine qui les distingue : le refus sort en `http_400`, et
l'analyse en échec affiche le message du fournisseur, sans cause devinée dans son texte (§0).

**Ce que ce tableau n'a pas prouvé — à constater en recette (cahier §13.4).** Il est lu dans la
documentation et dans le SDK, et exercé contre un **double** du client : aucun test ne sort sur le
réseau, donc aucun test ne dit ce que l'API répond. Quatre points attendent un appel réel — les
trois premiers sur une étude de test, le dernier sur la page Paramètres :

- **réflexion adaptative et sortie structurée dans le même appel** — `thinking={"type": "adaptive"}`
  et `output_config` sont documentés séparément ; leur combinaison n'a pas été vue passer. Un refus
  de l'API sortirait en `http_400` explicite, pas en dégradation silencieuse, et se corrigerait en
  renonçant à l'un des deux ;
- **`max_tokens = 16 000` face à un long phasage** — une réponse coupée est bien **détectée**
  (`stop_reason == "max_tokens"` ⇒ panne `reponse_tronquee`, analyse `echouee`, PHA-03), donc elle ne
  se lira jamais comme un résultat partiel ; ce qu'on ignore, c'est si un phasage réel de trente
  pages tient dans ce plafond ;
- **la consommation et la durée réelles** d'une analyse courante, que NFR-10 borne à 120 s. Un banc
  hors dépôt (phasage de 4 pages, prompt, schéma et plafond de production) a mesuré l'appel seul :
  28,6 s sur `claude-opus-5` à l'effort `medium`, ~16 000 jetons en entrée et ~3 000 en sortie, la
  rédaction du JSON pesant l'essentiel ; 14,3 s sur `claude-sonnet-5-5` à l'effort `low`, les
  défauts retenus (§6.3), pour une extraction équivalente : mêmes 79 champs, chiffres et semaines
  compris, textes à peine plus courts. En production, la durée de chaque analyse est servie à
  l'écran et journalisée (§6.3) ;
- **l'arbre `capabilities` du catalogue des modèles** — lu dans les types du SDK, pas dans une
  réponse réelle : la liste déroulante du réglage du modèle doit proposer les modèles courants. Une
  liste vide trahirait un filtre trop strict.

### 6.3 Clé, modèle, coûts (INT-09, PHA-07)

- **Clé API et modèle** réglés dans les paramètres de l'admin (ADM-04, `DATABASE.md` §4.8), pas en
  variable d'environnement. La clé est stockée **chiffrée au repos**, en **écriture seule** : ni
  l'API, ni l'admin, ni les logs, ni le journal d'audit ne la restituent ; seuls ses premiers
  caractères sont affichés (NFR-02). Sans clé enregistrée, l'action est **refusée avec un message
  invitant un administrateur à la renseigner**. Une clé vide n'atteint jamais le SDK : il se
  rabattrait sinon sur la variable d'environnement `ANTHROPIC_API_KEY` ou sur un profil
  d'authentification local.
- **Prompts** : seul le prompt système se règle, dans la sous-page « Prompts IA » des paramètres
  (`DATABASE.md` §4.8, décision §15.42 du cahier), et se rétablit à son texte par défaut, celui
  de `integrations/ia/prompt.py`. La consigne d'analyse propre à la nature du document (une PC
  résume, une CE ou un BC contractualisent), les introductions du contexte, de la fiche de
  l'étude — priorité au document, conservation de ce qu'il ne dit pas — et de la fiche de base,
  et les marqueurs `<<< >>>` qui les encadrent ne se règlent pas. Un texte modifié vaut pour la
  prochaine analyse.
- **Modèle** : repli sur `claude-sonnet-5-5` à défaut de réglage (deux fois plus rapide au banc
  que `claude-opus-5` pour une extraction équivalente, §6.2). Aucun alias « dernier Sonnet »
  n'existe chez le fournisseur ; la version reste donc figée, et passer à un modèle plus récent
  est un choix explicite. Le modèle réglé doit appartenir à la génération courante : la réflexion
  adaptative est rejetée par les modèles plus anciens, ce qui sort en `http_400` explicite plutôt
  qu'en comportement dégradé silencieux. L'admin le choisit dans la liste que rend
  `GET /api/v1/parametres/ia/modeles` — le catalogue du fournisseur pour la clé enregistrée,
  filtré sur ces capacités (§6.2) ; sans clé (`404`) ou clé refusée (`502`), l'identifiant se
  saisit à la main.
- **Effort** : réglage `ia.effort`, l'un de `low`, `medium`, `high`, repli sur `low`. Une valeur
  hors liste est refusée à la saisie (`422`) ; écrite hors API, elle laisse le défaut. `xhigh` et
  `max` ne sont pas proposés : tous les modèles de la liste ne les acceptent pas, et réglés sur
  l'un d'eux, chaque analyse sortirait en `http_400`.
- **Journal** : chaque appel écrit `ia.analyse` avec le modèle demandé, le modèle servi, l'effort, la
  consommation de jetons et la durée de l'appel (`duree_ms`, rejeux compris ; aussi sur
  `ia.analyse.echec`) — **avant** l'exploitation de la réponse, pour qu'un appel payé puis
  rejeté laisse quand même sa trace de coût. Jamais le contenu du document, le contexte, le
  résultat ni la clé. Les clés de log sont nommées `consommation_*` : le formatter masque toute clé
  contenant « jeton » ou « token » (`core/logging.py`).
- **Durée de l'analyse (NFR-10)** : servie à l'admin et à la carte (« analysé en 1 min 23 s »), du
  début du dépôt ou de « compléter » au premier résultat ; les lignes `phasage.depot` et
  `phasage.analyse.terminee` détaillent où passe ce temps (`ARCHITECTURE.md` §6,
  `DATABASE.md` §4.14).

### 6.4 Données transmises (NFR-05)

Le PDF analysé, le contexte complémentaire de l'étude, la fiche de l'étude d'une nouvelle analyse
ou la fiche de base de « compléter », le prompt système en vigueur et la consigne d'analyse
(§6.3) — **et rien d'autre**. Aucune donnée lue dans HubSpot ni dans l'annuaire pour l'occasion.
Une PC, une CE ou un BC partent **tels qu'ils sont**, noms et adresses du client et du signataire
compris (cahier §15.45) : ETIC Docs n'en conserve rien, le résultat ne nomme personne. La fiche de
l'étude ne porte que les blocs du JSON que l'analyse écrit — synthèse, phases sans intervenants,
livrables sans identifiant, éléments client, acompte, type de client (`FicheEtude`) ; celle d'une
convention cadre, sa synthèse et son type de client (`FicheConventionCadre`). Une CC part telle
qu'elle est, cartouches de signature compris ; son résultat ne garde que leurs dates. La lecture du
catalogue des modèles (§6.2) n'envoie que la clé : une requête `GET` sans corps.

Ce n'est pas une intention mais une propriété de structure, vérifiée à trois niveaux :
la structure d'entrée (`DemandeAnalyse`) n'a pas de champ où loger une donnée du CRM ; le schéma
d'extraction et la fiche de l'étude ne connaissent **aucune personne** — les intervenants sont
pris en aval parmi les contacts de la transaction (PHA-04) — et refusent toute clé inconnue ; et
`tests/test_ia_claude.py` relit le **corps réellement émis** pour vérifier qu'il ne contient que
les blocs attendus.

### 6.5 Timeout et retries (NFR-07)

- **Appel streamé** : sans flux, l'API n'envoie rien avant la fin de la génération et le délai de
  lecture borne la durée totale — une analyse simplement lente échouerait, serait rejouée et
  facturée plusieurs fois. En flux, le délai de lecture (120 s) sépare deux fragments,
  l'**échéance** de 300 s borne l'appel entier, rejeux compris, et 5 s bornent l'établissement de
  la connexion. Les 120 s de NFR-10 sont une cible mesurée en recette, pas un seuil de coupure.
- **Retries : ceux du SDK**, avec `EXTERNAL_MAX_RETRIES` tentatives supplémentaires — backoff
  exponentiel, respect de `Retry-After`, rejeu sur 408/409/429/5xx et erreurs réseau, jamais sur un
  4xx métier. **Un délai dépassé n'est jamais rejoué** : la demande a pu être traitée, donc
  facturée. Aucun second étage de `tenacity` : même raison que pour Drive (§3.3).
- **Indisponibilité** → `IntegrationError(service="claude", …)` → analyse à l'état `echouee`,
  relançable (NFR-06, PHA-03). Une réponse reçue mais rejetée (tronquée, refusée, hors schéma) sort
  en `ReponseRejeteeError`, qui porte modèle et consommation : l'appel est compté sur l'analyse et
  journalisé (PHA-07). Chaque échec écrit une ligne `ia.analyse.echec` (modèle, code) ; une réponse
  HTTP en erreur y ajoute l'explication du fournisseur (`error.message`, tronqué) et l'identifiant
  de la requête, à retrouver dans les logs de sa console.

**À CONFIRMER — avant la mise en service du Lot 2** : les conditions de traitement des données du
fournisseur (conservation, usage des contenus transmis), à vérifier et consigner ici (risque 14.11,
§7 n° 11).

---

## 8. Slack

Client : `backend/app/integrations/slack.py` (`ARCHITECTURE.md` §6), sur le socle commun
(`integrations/base.py`, §0). Trois usages (cahier §6.7) :

- le **canal des intervenants** d'une étude (INT-10, INT-11, HUB-14), créé ou repris par le bouton
  « Canal Slack » de l'onglet Intervenants de la carte (`services/canal_intervenants.py`) ;
- les **notifications de la signature** dans le canal d'étude (INT-12) et les **alertes** dans
  le canal réglé `slack.canal_alertes` (INT-13), toutes deux dans
  `services/notifications_slack.py` — les seuls messages que l'app poste.

ETIC Docs ne lit aucun message et ne retire personne d'un canal.

### 8.1 Dispositif et authentification

Une **app Slack dédiée, « ETIC Docs »**, installée dans l'espace de travail de la
Junior-Entreprise — distincte du bot des automatisations n8n, pour que ses droits se lisent et se
révoquent seuls. Création et installation : `EXPLOITATION.md` §1. Son **jeton de bot** (`xoxb-…`)
est la variable `SLACK_BOT_TOKEN` : jamais en base, jamais journalisé, porté par chaque appel
(`Authorization: Bearer`) et jamais par le client HTTP partagé. Vide : l'action n'est pas proposée
sur la carte (`canal_slack_disponible`), l'API la refuse (`409 slack_desactive`) et aucune
notification ni alerte n'est envoyée. Un jeton
d'utilisateur (`xoxp-…`) y est refusé au démarrage.

**Jeton d'utilisateur, pour les invitations seulement.** Slack ne laisse pas un bot inviter un
**compte invité** de l'espace (invité multicanal : `user_is_restricted`) ; or les intervenants le
sont, pour ne pas voir les canaux d'étude. La variable facultative `SLACK_USER_TOKEN` porte le
jeton d'utilisateur (`xoxp-…`) donné par la même app au compte **administrateur** de l'espace qui
l'a installée — un compte de fonction transmis d'un mandat à l'autre, pour que le jeton survive
aux passations. Il ne sert qu'à `conversations.join`
et `conversations.invite` du canal des intervenants (§8.3, point 3) : ce compte devient donc
membre de chaque canal des intervenants. Tout le reste passe par le bot. Vide, le bot invite, et
un compte invité est rapporté sous son nom. Mêmes règles que le jeton de bot (jamais en base ni
journalisé) ; renseigné sans `SLACK_BOT_TOKEN`, ou sans le préfixe `xoxp-`, il fait refuser le
démarrage. Refusé par Slack (`token_revoked`…), l'action s'arrête en `502` qui dit de réinstaller
l'app depuis ce compte.

Base : `https://slack.com/api/<méthode>` (API Web). Lectures en `GET` à paramètres de requête,
écritures en `POST` à corps JSON (`Content-Type: application/json; charset=utf-8`).

### 8.2 Scopes demandés (moindre privilège)

| Scope Slack | Usage |
|---|---|
| `channels:manage` | `conversations.create` — créer le canal **public** des intervenants ; et `conversations.invite` dans un canal public. |
| `channels:join` | `conversations.join` — le bot entre dans le canal public que désigne la transaction s'il n'y est pas (canal créé à la main ou par un autre outil) : canal des intervenants, ou canal d'étude à notifier. |
| `chat:write` | `chat.postMessage` — poster une notification de signature dans le canal d'étude (INT-12) et une alerte dans le canal des alertes (INT-13), dont le bot est membre. |
| `channels:read` | `conversations.info` d'un canal public, et `conversations.list` (canaux publics non archivés) pour retrouver le canal par son nom. |
| `users:read` | Prérequis de `users.lookupByEmail` (lecture de l'utilisateur rendu : actif, robot). |
| `users:read.email` | `users.lookupByEmail` — retrouver un membre par l'e-mail de sa fiche HubSpot. |
| `team:read` | `team.info` — les domaines d'e-mail de l'espace (`email_domain`), pour chercher une personne introuvable par le même identifiant sur l'un d'eux (§8.3, point 3). |

Soit sept scopes de bot, et **un scope d'utilisateur**, pour le jeton facultatif de §8.1 :

| Scope Slack (utilisateur) | Usage |
|---|---|
| `channels:write` | `conversations.join` puis `conversations.invite` du canal public des intervenants, au nom du compte administrateur. |

**Non demandés** : `groups:read` et `groups:write` (un canal privé ne se
reprend pas comme canal des intervenants ; pour y notifier, on y invite l'app, et `chat:write`
suffit), `chat:write.public` (le bot rejoint un canal public avant d'y poster),
`channels:history` (aucun message n'est lu), `users:write`, `admin.*`, tout autre scope
d'utilisateur.
Un scope ajouté impose de réinstaller l'app (`EXPLOITATION.md` §1).

### 8.3 Opérations

1. **Canal enregistré** (`slack_intervenant_id` sur la transaction, §1.2) — `conversations.info`.
   Sans le bot : `conversations.join`. Archivé : refus `409 canal_slack_archive`. Supprimé ou
   privé, Slack répond `channel_not_found` : refus `409 canal_slack_inaccessible`, qui dit de vider
   la propriété pour qu'un nouveau canal soit créé. **Jamais de second canal** pour une transaction
   qui en désigne un.
2. **Pas de canal** — `conversations.create` (`name` : `intervenant<identifiant d'étude>`, cahier
   §5.1.1 — `intervenant3732`, `intervenant41171` pour le BC 1 de la CC 4117 ; `is_private:
   false`). **Jamais rejoué** (`rejouable=False`, §0). Nom déjà pris (`name_taken`) ou issue
   incertaine (délai, réseau, réponse hors contrat, `5xx`) : le canal public non archivé de ce nom
   est cherché par `conversations.list` (paginé par `cursor`, 1000 par page — la méthode est
   limitée en débit —, 10 pages au plus) et repris —
   `conversations.join` si le bot n'y est pas ; introuvable après `name_taken`, refus
   `409 nom_canal_slack_indisponible` (un canal privé ou archivé porte ce nom). Puis l'identifiant
   est écrit dans la transaction (§1.2) ; refusé, `502` : le clic suivant retrouvera le canal par
   son nom.
3. **Invités** — le chef de projet (e-mail du propriétaire HubSpot de `charge_de_qualite`, §1.2)
   et chaque intervenant du bloc Personnes (`email`, puis `hs_additional_emails` de sa fiche
   contact, séparés par `;`), chacun cherché par `users.lookupByEmail`, adresse après adresse —
   une même personne une seule fois ; `users_not_found`, un compte désactivé ou un robot valent
   « pas cette adresse ». Personne trouvée par aucune : le même identifiant est essayé sur
   chaque domaine d'e-mail de l'espace (`team.info`, `email_domain`, lu une fois par clic et
   seulement s'il sert) — l'adresse d'école d'un intervenant n'est souvent pas celle de son
   compte Slack. Sans `team:read` (app pas réinstallée), ce second essai est sauté et le refus
   d'accès signalé (journal des erreurs, alerte) sans arrêter les invitations. Sinon, la
   personne est « introuvable ». Puis un `conversations.invite` **par personne**,
   tous lancés ensemble, par le compte du jeton d'utilisateur s'il est configuré (§8.1) — qui
   d'abord rejoint le canal (`conversations.join`), Slack exigeant que l'inviteur en soit —,
   sinon par le bot : `already_in_channel` n'est pas une erreur ; tout autre refus propre à la
   personne (`user_is_restricted` d'un compte invité invité par le bot…) est rapporté sous son
   nom, sans arrêter les autres.
4. **Notification de signature** (INT-12) — une fois enregistrée l'étape d'un envoi (envoyé, ou
   envoi interrompu retrouvé par le balayage — pas celui que retrouve une annulation ; signé,
   refusé, expiré — jamais annulé), dans une **tâche
   détachée** : ni la carte, ni le rappel du prestataire, ni le balayage ne l'attendent. La
   transaction est relue pour sa seule propriété `slack_canal_etude_id` (nom réglable dans la
   correspondance HubSpot, écrite par n8n, jamais par ETIC Docs) ; vide, rien n'est posté. Puis
   `chat.postMessage` (texte mrkdwn, aperçus de liens désactivés) : nom du fichier du document, motif
   de fin (rôle du refusant, jamais son nom) et, signé, lien Drive du PDF signé ; un texte cité
   est échappé (`&`, `<`, `>`). `not_in_channel` : `conversations.join`, puis un second
   `chat.postMessage`. Un canal privé sans l'app répond `channel_not_found`. Tout échec — HubSpot,
   Slack, canal inaccessible — est journalisé (`notification Slack non envoyée`, avec le code ;
   `notification Slack interrompue` à l'arrêt du service) et la notification **perdue** (cahier
   §15.50). Le message est celui de l'étape signalée : un envoi lu après sa clôture ne cite ni
   motif ni PDF. Chaque notification est sa propre tâche : deux étapes très rapprochées peuvent
   arriver dans le désordre.
5. **Rappel d'expiration** (INT-12, cahier §15.51) — à chaque balayage, après la relecture des
   dossiers : un dossier ouvert dont l'échéance (`dossiers_signature.expire_le`, `DATABASE.md`
   §4.20) tombe dans les `signature.rappel_expiration_jours` à venir — ramenés sous
   `signature.validite_jours` s'ils la dépassent, sans quoi le rappel tomberait dès l'envoi —,
   sans rappel depuis l'envoi
   ou la dernière relance, est **marqué** (`rappel_expiration_le`, mise à jour conditionnelle)
   puis notifié comme au point 4, titre « Signature à relancer » et date d'échéance (à Paris).
   Marqué avant d'être posté : un seul rappel par échéance, perdu s'il ne part pas. Sans app
   Slack, rien n'est marqué. L'échéance est celle que donne le prestataire (`expire_le` de
   l'état rendu), sinon l'envoi — ou la relance — plus `signature.validite_jours` : LiveConsent ne
   la rend pas avec le statut, et `addextratime` ne la rend que si sa réponse la porte (§4.3).
6. **Alertes** (INT-13, cahier §15.51) — `chat.postMessage` dans le canal `slack.canal_alertes`
   (Paramètres ; vide, rien), en tâche détachée, au plus une fois par jour et par alerte (délai
   en mémoire du processus ; une alerte qu'aucune boucle n'a pu lancer n'est pas comptée) :
   accès refusé par un service ; crédits de signature épuisés ; dossier que le balayage n'a pas
   pu traiter à **trois passages d'affilée** (`ECHECS_AVANT_ALERTE` — une panne passagère se
   résout seule ; un refus d'accès a déjà son alerte) ; notification du point 4 que Slack
   refuse pour son canal (`channel_not_found`, `is_archived`, `not_in_channel` — pas une panne
   passagère). Les **refus d'accès** sont observés à la frontière des clients,
   une fois leurs reprises épuisées (`integrations.base.signaler_acces_refuse`, §0) : `401` et
   `403` de `appeler_json` (HubSpot, ETIC Members — en-têtes d'application —, LiveConsent — un
   `401` seulement s'il survit au renouvellement du jeton —, Slack), Drive (`401`, `403` hors
   quota : raisons `rateLimitExceeded`, `dailyLimitExceeded`, `quotaExceeded`…), le fournisseur
   d'IA ; jamais un appel fait au nom d'un membre (`PATCH /me`). Le canal des alertes
   se rejoint comme un canal d'étude : public, l'app y entre d'elle-même (`not_in_channel` →
   `conversations.join`) ; privé, il faut l'y inviter. La page Paramètres l'**essaie**
   (`POST /parametres/slack/essai-alertes`, canal saisi, même non enregistré) : un message
   d'essai posté en attendant Slack, sans délai entre deux essais ; app non configurée ou canal
   inaccessible (mêmes trois codes) : `409` qui dit quoi faire.

### 8.4 Erreurs, rejeu, journalisation

- Slack répond `200` même quand il refuse : `{"ok": false, "error": "<code>"}` devient une
  `IntegrationError(service="slack", code=<code>)`, non rejouée. Jeton refusé ou droit manquant
  (`invalid_auth`, `token_revoked`, `missing_scope`, `not_allowed_token_type`…) : erreur d'accès
  refusé (statut `403`, comme chez tout tiers), rendue en `502` rédigé qui demande à un
  administrateur de vérifier l'installation de l'app ; il arrête l'action, comme une panne pendant
  les invitations.
- `429` : `Retry-After` respecté, dans le budget d'un appel interactif (8 s,
  `BUDGET_APPEL_INTERACTIF_SECONDES`) ; `5xx`, délai et réseau : politique commune (§0). Sont
  rejoués les lectures, `conversations.join` et `conversations.invite` — idempotents, une
  répétition ne change rien —, jamais `conversations.create` ni `chat.postMessage` (un message
  rejoué après un succès silencieux serait posté deux fois).
- Journaux : méthode Slack et code d'erreur seulement — ni jeton, ni corps, ni argument. Aucun
  e-mail ni identifiant Slack de personne n'est journalisé ni conservé (MET-18, NFR-05) ; l'e-mail
  n'est transmis qu'à `users.lookupByEmail`. Le journal d'audit (`slack.canal_intervenants`) garde
  le canal, créé ou repris, et des **nombres** de personnes ; un canal créé y entre même si la
  suite échoue. Un canal retrouvé par son nom après une création d'issue incertaine compte comme
  créé.

**À CONFIRMER — à la mise en service** (§7 n° 26) : aucun appel n'a été fait au vrai Slack.

---

## 7. Récapitulatif des points à confirmer

Numéros stables : ils sont cités ailleurs (code, autres documents). Un point tranché quitte le
tableau, son numéro n'est pas réattribué.

**Tranchés** : n° 1 identité HubSpot dans la query string (§1.4) ; n° 3 aucun scope
`crm.schemas.*` (§1.2) ; n° 4 pas de rapprochement par e-mail (§2.4) ; n° 6
`GOOGLE_SERVICE_ACCOUNT_JSON` accepte le JSON brut sur une ligne **ou** le chemin d'un fichier
lisible, pas de base64 ; n° 7 utilisateur sans compte ETIC Members : carte bloquée (cahier §4.3) ;
n° 8 `date_signature` fait foi (§1.5) ; n° 10 aucun scope Google de plus pour Docs et Slides,
API à activer (§3.2).

| # | Point | Quand | Où il est consigné |
|---|---|---|---|
| 2 | Reconstruction de `requestUri` derrière le reverse proxy (`X-Forwarded-*` écrasés par le proxy) | Mise en place du routage | §1.3 |
| 5 | Rôle exact du compte de service sur le Drive partagé (« Gestionnaire de contenu » *a priori*). La génération ne relève pas la barre : copier, modifier et mettre à la corbeille tiennent dans ce rôle — `files.delete`, qui exigerait « Gestionnaire », n'est pas utilisé | Paramétrage Google | §3.2 |
| 9 | Classement « sensible » des propriétés de contact lues à la génération (GEN-07), et donc besoin d'un scope `sensitive.read` — le code les lit, les tests simulent HubSpot : rien ne l'a constaté sur le portail. Même incertitude pour la correspondance HubSpot : une propriété de contact sensible que l'API properties rendrait en `404` serait **refusée** à l'enregistrement (ETIC Docs ne la lirait pas non plus) | **Recette du Lot 2** (cahier §13.4) | §1.2, §1.5 |
| 11 | Conditions de traitement des données par Anthropic (risque 14.11) | Avant la mise en service du Lot 2 | §6 |
| 12 | Page de dépôt dans une fenêtre HubSpot (`openIframeModal`, AUTH-09) : la fenêtre est hébergée sous `https://app.hubspot.com` (seule origine du `frame-ancestors` de `frontend/nginx.conf`) ; le fragment `#jeton=…` parvient à la page ; `permittedUrls.iframe` accepte un chemin (repli : l'origine seule) ; à la fermeture de la fenêtre de dépôt, l'onglet « Phasage » de la carte d'étude relit l'état de l'analyse. Fenêtre blanche = l'un des deux premiers | Déploiement de la carte, recette du Lot 2 (cahier §13.4, étape 2) | `hubspot-card/README.md` § « `permittedUrls` », `CarteEtude.tsx` |
| 13 | Vérification de la correspondance HubSpot sous les seuls scopes `crm.objects.*.read` : la documentation dit que `GET /crm/properties/2026-09/…` et `GET /crm/associations/2026-09/deals/contacts/labels` les acceptent ; à constater sur le portail. **Action pour l'utilisateur** si la page affiche « n'ont pas pu être vérifiées » après un enregistrement : dans HubSpot (paramètres de l'app privée du projet), ajouter `crm.schemas.deals.read` et `crm.schemas.contacts.read`, puis les justifier au §1.2. Sans cela, la page enregistre sans vérifier | Premier enregistrement sur le portail (recette) | §1.2, §1.5 |
| 14 | **Balises sur une propriété du portail** (cahier §15.15) — trois constats que les tests, qui simulent HubSpot, ne peuvent pas faire : (a) `GET /crm/properties/2026-09/companies` sous le seul `crm.objects.companies.read`, jamais exercé avant (la correspondance ne lit que `deals` et `contacts`) ; (b) `POST /crm/objects/2026-09/companies/batch/read` sous ce même scope ; (c) une propriété **sensible** choisie pour une balise : absente de la liste servie à l'admin, ou rendue vide à la lecture groupée — dans les deux cas, la génération la refuse comme donnée manquante (GEN-04), jamais un document à trous. **Action pour l'utilisateur** si la liste des propriétés d'entreprise ne s'affiche pas (« HubSpot indisponible ») alors que celles de la transaction s'affichent : ajouter `crm.schemas.companies.read` dans l'app privée du projet HubSpot et le justifier au §1.2 ; pour (c), même conduite qu'au n° 9 | Recette du Lot 2 (cahier §13.4, étape 6) | §1.2, §1.5 |
| 15 | `closeOverlay(id)` sur une **`Modal`** (génération d'un document ou d'un avenant) : « Annuler » et « Enregistrer » / « Générer » la referment, et son `onClose` est appelé (il réinitialise la génération et relit le contexte après un refus pour incohérence) | Premier déploiement de la carte qui le porte | §1.1, `milieu/generation/FenetreUnique.tsx`, `FenetreGeneration.tsx` |
| 16 | `crm.objects.owners.read` (GEN-19) : (a) le déploiement de l'app qui l'ajoute demande-t-il qu'un super-administrateur du portail approuve de nouveau l'installation ? (d) un utilisateur **désactivé** rend-il son propriétaire sans `userId` (le code le suppose, d'après la documentation) ou en `404` (le refus dit alors « n'est plus un utilisateur ») ? Constatés sur le portail par le connecteur HubSpot en lecture : (b) l'API des propriétaires sert `userId` (le propriétaire 83890687 a l'identifiant d'utilisateur 83890687) ; (c) ni l'objet utilisateur ni les propriétaires ne portent d'avatar : la photo d'un contact ETIC vient d'ETIC Members (§2.4) | (a) au déploiement de la carte qui le déclare ; (d) à la première génération réelle qui emploie une balise de contact ETIC | §1.2, §1.5, `hubspot-card/src/app/app-hsmeta.json` |
| 17 | Entreprises associées rapportées par `GET /crm/objects/2026-09/deals/{id}?associations=companies` (§1.5, « Appels d'une génération ») : forme `associations.companies.results[].id`, clé `associations` **omise** quand la transaction n'a pas d'entreprise (le code conclut alors « aucune entreprise », HUB-06), une même entreprise citée une fois par type d'association (principale, sans libellé). Les tests simulent cette forme d'après la documentation de HubSpot ; à constater sur le portail. Si plusieurs entreprises sont associées, le code retient la première servie : l'ordre reste à constater sur une transaction qui en porte deux | Recette du Lot 2 (cahier §13.4) — une génération sur une étude dont la transaction a une entreprise, puis une sans | §1.5 |
| 18 | Masque `fields` de la lecture structurée d'une copie (§3.1), que seuls les tests ont analysé | Première composition sur un vrai template | §3.1, `integrations/docs_slides_structure.py` |
| 19 | Génération composée d'un Google Docs (GEN-10, GEN-14) — trois constats que le faux service ne fait pas : (a) le **style** du texte inséré dans une ligne produite par `insertTableRow` sous la ligne modèle (hérite-t-il de la police et du gras de la ligne modèle ?) ; (b) l'**en-tête épinglé** (`pinTableHeaderRows`) répété en haut de la seconde page d'un tableau de 12 livrables ; (c) le calcul `1 + 2C` des indices d'une ligne insérée, sur un vrai tableau dont des cellules portent plusieurs paragraphes ; (d) la coupe d'un bloc dans un paragraphe à blocs (`deleteContentRange` au milieu d'un paragraphe), en indices UTF-16, quand le paragraphe porte avant le bloc un objet en ligne ou un émoji, et le style du texte qui l'entoure, inchangé | Premier PVF composé sur le Drive (recette du Lot 2) | §3.1, `services/rendus/executeur_docs.py` |
| 20 | Génération composée d'un Google Slides (GEN-10 à GEN-15) — constats que le faux service ne fait pas : (a) `duplicateObject.objectIds` impose l'identifiant des **éléments** d'une diapositive dupliquée (tableau, cadres, cartes), pas seulement le sien, et celui des **enfants** d'un groupe dupliqué (carte « option ») ; (b) la hauteur rendue d'une ligne de tableau suit la `minRowHeight` posée (le contenu peut l'étirer), y compris **plus basse** que celle du template (lignes tassées), et le tableau reste dans sa zone ; la marge interne verticale d'une cellule est **constatée** (`MARGE_VERTICALE_CELLULE_PT`, 2,4 pt : une ligne de texte à 10 pt se rend à 16,6 pt, sa hauteur minimale posée à 1 pt, et le contenu étire la ligne), l'horizontale reste supposée (0,1 pouce, `MARGE_HORIZONTALE_CELLULE_PT`) : plus grande, un texte passerait à la ligne plus tôt que l'estimation ; (c) le style (police, gras, couleur) du texte inséré dans une ligne produite par `insertTableRows` ; (d) la marge interne d'une zone de texte (0,1 pouce par côté supposé, `MARGE_INTERNE_PT`) et l'estimation des lignes, sur une description réelle ; (e) une taille de police héritée du thème absente de `textRun.style` (le cadre n'est alors pas ajusté) ; (f) les notes lues comme le texte de la seule forme `speakerNotesObjectId` (un `deleteText` décalé sinon) ; (g) **grille** : le texte inséré après la première accolade d'une balise de carte en prend le style ; une translation `RELATIVE` déplace un groupe avec ses enfants ; les cartes se lisent dans l'ordre attendu (rangées de haut en bas, chacune de gauche à droite) ; (h) **échéancier** : largeur minimale d'une colonne (32 pt supposés : un `400` sinon) ; les colonnes insérées par `insertTableColumns` prennent le style de la colonne de référence, cellules vides ; une ligne d'échéancier garde la hauteur que le plan lui donne, celle de la ligne modèle ou une hauteur tassée commune (un libellé qui passe à la ligne décalerait les jalons des lignes suivantes) ; `updatePageElementsZOrder` passe les jalons devant le tableau ; le libellé « S3–S4 » et la date tiennent dans une colonne de 32 pt à la taille de l'en-tête ; (i) **pagination** : `replaceAllText` remplace `{{#page Budget}}` et `{{#continued}}` (accolades et `#` compris) comme une balise ordinaire ; (j) **ligne conditionnelle** (GEN-14) : `deleteText` à `cellLocation` et `FIXED_RANGE` retire la seule marque `{{#if …}}` en tête de la première cellule, indices UTF-16 du texte de la cellule | Première PC et première CE composées sur le Drive (recette du Lot 2) | §3.1, `services/rendus/executeur_slides.py` |
| 21 | Conditions par élément d'une diapositive répétée (GEN-14, cahier §15.28) — constats que le faux service ne fait pas : (a) les indices de texte d'une forme, lus sur le modèle, valent sur la forme d'une copie née de `duplicateObject` dans le même lot ; (b) les `deleteText` `FIXED_RANGE` des blocs `{{#if …}}…{{/if}}`, émis de la fin vers le début avant les `replaceAllText` de la page, ne touchent jamais le dernier retour à la ligne de la forme et peuvent retirer celui d'un paragraphe vidé ; (c) `deleteObject` d'un groupe et `deleteTableRow` sur une copie, aux identifiants imposés, après la duplication — les lignes conditionnelles d'une diapositive répétée sont réglées copie par copie, et non sur le modèle | Première PC ou CE dont la diapositive de phase porte la phrase de recette, composée sur le Drive (recette du Lot 2) | §3.1, `services/rendus/executeur_slides.py`, `services/rendus/texte_conditionnel.py` |
| 22 | Délais et copie incertaine des appels Google — constats que le faux service ne fait pas : (a) **durées réelles** d'une copie, d'un lot de composition de 70 à 105 requêtes et de l'export PDF d'une CE de 40 diapositives, à comparer aux défauts de 20, 20 et 40 s (`GOOGLE_TIMEOUT_*_SECONDS`) — un appel qui en approche la moitié demande de relever le défaut ; (b) `files.copy` garde les `appProperties` passées dans son corps ; (c) une recherche `appProperties has { key='eticdocs_copie' and value='…' }`, `corpora=drive`, voit une copie créée quelques secondes plus tôt (sinon, la copie incertaine n'est trouvée qu'à la deuxième ou troisième recherche, ou pas du tout, et l'avertissement `copie peut-être orpheline` le dit) | Recette du Lot 2 (cahier §13.4, NFR-10) — (a) pendant les générations d'une CE et d'une PC composées, et leur export ; (b) et (c) par une copie dont on lit les `appProperties` puis qu'on recherche | §3.3, `integrations/drive.py` |
| 23 | **LiveConsent** (Lot 3) — à obtenir ou constater, le client n'ayant parlé qu'à l'API simulée : (a) le tarif associatif de 1 € l'envoi vaut-il pour une demande créée par l'API, l'API est-elle comprise dans l'abonnement, et une demande à deux destinataires compte-t-elle pour un envoi ; (b) un compte de test (URL de base, clé développeur) pour la recette sans envoi payant ; (c) origine et unité de `coordinates_type=pdf` (bas-gauche, en points ?), point que désigne `signature_position` (coin ou centre de la signature) et taille par défaut ; (d) `phone`, marqué obligatoire, peut-il être omis avec `code_delivery=email` (le client ne l'envoie que s'il est connu) ; (e) *constaté en production* : `recipients_status` **n'est pas** rendu dans l'ordre de création — l'ordre du suivi se déduit du rôle (`recipient_unique_id`), le président d'abord ; (f) forme de `archive_checksum` (non vérifiée) et nombre de PDF de l'archive des certificats (un seul attendu) ; (g) adresses IP d'où partent les rappels, et autorisation de l'IP du VPS pour la clé (`403` sinon) ; (h) limite de créations par heure : 120 selon la documentation (`createrequest` est une fonction « HigherLevel », les fonctions courantes en ont 1000), à constater ; (i) recherche par référence (`retrouver`) : `request_id_type=unique_submit_id` passé en **en-tête** comme `request_id` (et non en query string), la réponse porte bien `request_id` (la documentation ne le montre pas), une référence inconnue rend bien le `return_code` 21 (la table des codes ne dit pas quelle route le rend ; toute autre réponse laisse le dossier ouvert pour le balayage, §4.5) ; (j) corps des réponses de `/request/abandon` et `/request/addextratime` (le client n'en exige rien, et lit `expire_date` s'il y est) | Avant la recette du Lot 3 — (a) à (d), (g) auprès du support LiveConsent ; (f), (h) sur le compte de test | §4, `integrations/signature/liveconsent.py` |
| 24 | **Version datée `2026-09` de l'API HubSpot** (§1.5) — chemins et champs relevés dans la référence de HubSpot, jamais exercés sur un portail : (a) la lecture des associations sert toujours `toObjectId`, `associationTypes[].label` et `paging.next.after` ; (b) la lecture de la transaction avec `associations=companies` sert toujours `associations.companies.results[].id` (n° 17) ; (c) les libellés d'association et les propriétaires (`userId`) arrivent sous les mêmes champs ; (d) dans les 90 jours qui suivent le déploiement, l'alerte « Fin du support API » de la page du projet dans HubSpot (Développement > Projets > etic-docs) disparaît. **Action pour l'utilisateur** si la carte n'affiche plus les intervenants ou leurs rôles après le déploiement : coller les journaux du backend (erreur HubSpot, statut) | Premier passage de la carte et première génération sur le compte de test 52197696, puis en production | §1.5, `integrations/hubspot.py::VERSION_API_HUBSPOT` |
| 25 | **Lignes de la transaction** (§1.2, §1.5, §1.6, cahier §15.41) — jamais exercées sur un portail, les tests simulant HubSpot : (a) les chemins `…/line_items`, `…/line_items/batch/read`, `…/batch/update`, `…/batch/archive` et `deals/{id}/associations/line_items` existent dans l'API datée `2026-09` sous ces formes ; (b) le **type d'association 20** (ligne → transaction, `HUBSPOT_DEFINED`) crée bien l'association à la création unitaire ; (c) l'effet d'une **remise de 100 %** (`hs_discount_percentage`) sur le `amount` de la ligne (attendu : 0) et sur l'`amount` de la transaction, que ETIC Docs écrit lui-même ; (d) **octroi à constater**, existence tranchée : les scopes granulaires `crm.objects.line_items.read` et `.write` existent pour une app de projet (documentation HubSpot des scopes, « available to all accounts » ; `e-commerce` y est déprécié) ; `hs project validate` ne le prouve pas, il accepte aussi un scope inventé — l'upload, puis l'octroi effectif, restent à constater. **Action pour l'utilisateur** : après `/deployer-carte prod`, faire approuver les deux scopes par un super-administrateur (portail, *Applications connectées*), puis lancer une resynchronisation d'étude (attendu : pas de `403`) ; coller les journaux du backend si elle échoue | Première resynchronisation et première application d'un phasage sur le compte de test 52197696, puis en production | §1.2, §1.5, §1.6, `integrations/hubspot.py::lignes_transaction`, `creer_ligne`, `modifier_lignes`, `supprimer_lignes` |
| 26 | **Slack** (cahier §6.7) — le client n'a parlé qu'à un espace simulé : (a) les sept scopes de §8.2 suffisent, et aucun n'est de trop, `team.info` rendant `email_domain` sous `team:read` ; (b) `conversations.info` d'un canal privé répond `channel_not_found` sous ces scopes (le refus le suppose) ; (c) `conversations.create` avec `is_private: false` dans un JSON accepté tel quel ; (d) `users.lookupByEmail` rend `users_not_found` pour un e-mail inconnu ; un invité multicanal invité par le bot est refusé `user_is_restricted` (**confirmé**), et le jeton d'utilisateur du compte administrateur (§8.1), scope `channels:write`, l'invite ; (e) le lien `https://slack.com/app_redirect?channel=<id>` ouvre le canal depuis la carte ; (f) `chat.postMessage` dans un canal public sans le bot répond `not_in_channel` (et non `channel_not_found`), et les canaux d'étude créés par n8n sont publics ou privés (privés : y inviter l'app). **Action pour l'utilisateur** : créer et installer l'app (`EXPLOITATION.md` §1), poser `SLACK_BOT_TOKEN`, puis cliquer « Canal Slack » sur une transaction de test (attendu : canal `intervenant<n°>` créé, identifiant écrit dans `slack_intervenant_id`, chef de projet et intervenants invités) et une seconde fois (attendu : canal repris, rien créé) ; envoyer en signature un document d'une transaction dont `slack_canal_etude_id` est renseigné (attendu : message « Envoyé en signature » dans le canal d'étude, puis « Signé par toutes les parties » avec le lien du PDF) ; coller les journaux du backend en cas d'échec (`notification Slack non envoyée` et son code) | Mise en service de l'app Slack | §8, `integrations/slack.py` |
| 27 | **Session de l'admin par `etic_auth`** (§2.2) — ETIC Docs est le premier consommateur serveur de la bibliothèque, exercée seulement contre un ETIC Members simulé (tests, démo locale) : (a) connexion, déconnexion et liage de la carte de bout en bout derrière Traefik, cookie `__Host-etic_session` accepté (HTTPS, `Path=/`, sans `Domain`) ; (b) rafraîchissement au bout d'une heure de session (jeton de 3600 s) ; (c) le client HTTP de la bibliothèque, sans le contexte TLS partagé d'`integrations/base.py`, joint `auth.etic-insa.com` depuis le VPS (`SSL_CERT_FILE` n'est lu que si le VPS en dépend) ; (d) `/auth/me` relit `GET /api/ext/v1/me` à chaque chargement de l'admin : charge acceptable pour ETIC Members. **Action pour l'utilisateur** : après le push, se reconnecter à l'admin, rester connecté plus d'une heure, se déconnecter, puis dérouler un liage depuis la carte du compte de test ; coller les journaux du backend en cas d'échec | Premier déploiement après le passage à `etic_auth` | §2.2, `backend/app/auth/sso.py` |
| 28 | **Photo d'un membre** (GEN-19) — le faux service Slides ne télécharge rien : (a) les serveurs de Google joignent `{ADMIN_BASE_URL}/api/v1/photos/{jeton}` (routage `/api` de Traefik, aucun filtre d'IP) dans le délai du `batchUpdate` ; (b) `replaceImage` garde la place, la taille, le texte alternatif et le masque (forme arrondie) de l'image du template ; (c) le texte alternatif saisi dans Slides (« Texte alternatif », champ unique des versions récentes) arrive en `title` ou en `description` — les deux sont lus | Première génération d'un BC ou d'une PC dont le template porte une photo | §2.4, §3.1, `services/generation/photos.py` |
| 29 | **Formats d'erreur non documentés** (§0) — lus ni dans la documentation ni sur une réponse réelle, donc non exploités : (a) Slack : `needed`/`provided` d'un `missing_scope` et `response_metadata.messages` ; (b) Docs et Slides : format `google.rpc` (`status`, `details[]` `ErrorInfo`) et raisons de quota en majuscules (`RATE_LIMIT_EXCEEDED`) ; (c) LiveConsent : `return_code` d'un `412` d'abandon ou de prolongation (130, 135 ?) ; pour une référence inconnue, n° 23 (i) ; (d) Anthropic : liste des `error.details.error_code` ; (e) HubSpot : `207` d'une écriture par lots partiellement appliquée (le client n'envoie pas d'`objectWriteTraceId`) | À relever sur les journaux de production au premier refus de chaque sorte | §0, `integrations/base.py` |
