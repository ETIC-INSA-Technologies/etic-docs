# INTEGRATIONS.md — Contrats des services externes d'ETIC Docs

> **Document vivant.** Il décrit **comment ETIC Docs parle aux services externes** : ce qui est
> demandé, pourquoi, et ce qui reste à confirmer. Un changement de contrat externe met ce document
> à jour **dans le même commit** que le code (`ARCHITECTURE.md` §13).

| Sujet | Source de vérité |
|---|---|
| Décisions et exigences d'intégration (INT-01 à INT-09, AUTH-03 à AUTH-07, AUTH-09) | `CAHIER_DES_CHARGES.md` §4, §6 |
| Modules, signatures, politique de retries | `ARCHITECTURE.md` §5, §6 |
| Variables d'environnement et secrets | `.env.example` |
| SSO ETIC Members | `docs/etic-members/AUTHENTICATION.md` — **non dupliqué ici** |
| Annuaire ETIC Members | `docs/etic-members/DIRECTORY_API.md` — **non dupliqué ici** |

**Règle de rédaction de ce document.** Rien n'y est supposé (`CAHIER_DES_CHARGES.md` §1.1). Ce qui
n'est pas vérifié porte la mention **« À CONFIRMER »**, avec la raison et le moment où la
confirmation doit avoir lieu. Les éléments repris d'une documentation éditeur portent l'URL et la
date de consultation, parce qu'ils peuvent changer sans nous prévenir.

---

## 0. Ce qui vaut pour toutes les intégrations

- **Un seul endroit parle HTTP vers l'extérieur** : `backend/app/integrations/`. Un service
  externe ne s'appelle jamais depuis un routeur ni depuis un service métier
  (`ARCHITECTURE.md` §2.1, §6).
- **Aucun appel sans timeout** (NFR-07) : `EXTERNAL_TIMEOUT_SECONDS`, défaut `10`. Google a en
  plus un délai par appel lourd (copie, lot, export : §3.3).
- **Retries bornés** (NFR-07) : `EXTERNAL_MAX_RETRIES`, défaut `2` tentatives supplémentaires,
  backoff exponentiel avec jitter, respect de `Retry-After`. On retente sur **timeout, erreur
  réseau, 429 et 5xx** ; **jamais** sur un 4xx métier — retenter un 403 ne le transforme pas en 200,
  cela ne fait qu'aggraver un éventuel rate limit.
- **Dégradation lisible** (NFR-06) : toute défaillance externe devient une `IntegrationError`
  portant le nom du service, traduite au bord en `AppError("external_service_unavailable", 502)`.
  L'admin et la carte affichent un état dégradé explicite ; **aucune écriture partielle** n'est
  laissée derrière.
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
| Références d'implémentation | Exemples officiels : [github.com/HubSpot/ui-extensions-examples](https://github.com/HubSpot/ui-extensions-examples) (consulté le 18 août 2026 — 18 projets, `platformVersion 2026.03`) — correspondance exigence par exigence dans `hubspot-card/README.md` | — |

### 1.2 Scopes demandés — lecture seule, moindre privilège (INT-02, NFR-03)

Les Lots 1 et 2 ne **lisent** que le CRM (INT-02). Aucun scope d'écriture n'est demandé : ETIC Docs
ne modifie jamais une transaction, un contact ni une entreprise, et ne génère aucune facture (§6.5).

| Scope | Pourquoi il est nécessaire |
|---|---|
| `crm.objects.deals.read` | Lire la transaction qui porte l'étude : `dealname` et `type_de_contrat` (qui dérivent ensemble l'**identifiant d'étude**, MET-13/14, cahier §5.1.1), montant, dates. Couvre aussi la **recherche** de transactions (`POST /crm/objects/2026-09/deals/search`, lecture malgré le verbe), qui retrouve la convention cadre d'un bon de commande, et la **lecture groupée** (`POST /crm/objects/2026-09/deals/batch/read`, lecture elle aussi) qui vérifie que la transaction de chaque étude existe encore (§5.1.1), puis lit à la génération les propriétés de la transaction que désignent les balises (§1.5). C'est enfin l'objet sur la fiche duquel la carte s'affiche. |
| `crm.objects.contacts.read` | Lire les contacts **associés** à la transaction et leurs **libellés d'association**, d'où sont dérivés les rôles métier `client` / `intervenant` / `signataire` / `payeur` (MET-03) — bloc « Personnes » du JSON d'étude. Sert aussi à lire les propriétés de contact de l'intervenant à la génération (GEN-07, §1.5) et à désigner les intervenants d'un phasage parmi les contacts « Intervenant.e » (PHA-04). Couvre enfin la lecture groupée (`POST /crm/objects/2026-09/contacts/batch/read`) des propriétés de contact que désignent les balises — client, signataire, payeur, intervenant (§1.5). |
| `crm.objects.companies.read` | Lire l'entreprise cliente associée à la transaction (raison sociale, coordonnées de facturation) pour le JSON d'étude et l'affichage de la carte. Depuis §15.15 du cahier, lire aussi les **définitions** des propriétés d'entreprise (`GET /crm/properties/2026-09/companies`) — liste proposée à l'admin pour une balise, vérification à l'enregistrement, libellé d'une option — et, à la génération, les propriétés d'entreprise que désignent les balises (`POST /crm/objects/2026-09/companies/batch/read`). |
| `crm.objects.owners.read` | **Contacts ETIC** (GEN-19, cahier §5.7, livré le 2026-10-19). Les propriétés de transaction `charge_de_qualite` (chef de projet) et `responsable_ua` (responsable suivi d'étude) contiennent un **identifiant de propriétaire** HubSpot, pas un identifiant d'utilisateur. Or l'annuaire ETIC Members retrouve un membre par son identifiant d'utilisateur (`hubspot_id`). La conversion passe par `GET /crm/owners/2026-09/{ownerId}` (`HubSpotClient.proprietaire`), qui sert le `userId` (§1.5). Refusé (`403`) : la génération qui emploie une balise de contact ETIC est refusée avec une donnée manquante qui renvoie à un administrateur. |

Soit **quatre** scopes. Deux précisions qui évitent d'en demander un de plus par erreur :

- Il n'existe **pas** de scope `crm.associations.read` : les libellés d'association sont servis en
  ligne avec les associations et couverts par les scopes de lecture des objets concernés.
- L'app privée de la carte déclare en outre `oauth`, requis par la plateforme des projets
  développeur HubSpot — ce n'est pas un accès aux données CRM.

**Scopes délibérément NON demandés** — la liste des refus vaut la liste des demandes :

| Scope écarté | Raison |
|---|---|
| Tout scope `*.write` | ETIC Docs ne modifie rien dans HubSpot (§6.1, §6.5). |
| `crm.objects.*.sensitive.read`, `*.highly_sensitive.read` | Non demandés ; minimisation RGPD (NFR-05). **À CONSTATER EN RECETTE** (cahier §13.4) : la génération d'un document intervenant lit des propriétés de contact (§1.5, GEN-07) dont certaines — `date_of_birth`, `nationalite`, `n__de_securite_social` — **peuvent** être classées sensibles dans le portail d'ETIC. Le code les lit déjà ; ce que personne n'a encore vu, c'est la réponse du **vrai** portail : les tests simulent HubSpot, et un scope manquant s'y voit rendu, pas refusé. Si la génération d'un RM sur un contact réel les rend vides ou répond `403`, le scope correspondant est demandé et justifié (INT-02) — et l'absence de propriété continue de faire refuser la génération avec sa liste de manques (GEN-04), jamais produire un document à trous. Même réserve pour une **balise** que l'admin pose sur une propriété sensible du portail (§15.15 du cahier) : à constater, §7 n° 14. |
| `crm.objects.line_items.read`, `crm.objects.quotes.read` | Les devis et lignes de devis relèvent du **Lot 3** (cahier §7.4). À demander à ce moment-là, et seulement s'il les utilise (INT-02). |
| `crm.schemas.deals.read`, `crm.schemas.contacts.read`, `crm.schemas.companies.read` | Ces scopes résolvent les **définitions de propriétés** (libellés, options des listes), utiles pour ne pas stocker des valeurs internes non interprétables. **Correspondance HubSpot** (§1.5) : l'enregistrement d'un nom propre au portail lit les définitions des propriétés de l'objet (`GET /crm/properties/2026-09/{deals\|contacts}`, options comprises — même famille d'endpoints, mêmes scopes que la lecture d'une seule propriété) et les libellés d'association (`GET /crm/associations/2026-09/deals/contacts/labels`) ; la documentation HubSpot de ces deux endpoints (consultée le 2026-10-05) les ouvre à **l'un** d'une liste de scopes qui comprend `crm.objects.deals.read` et `crm.objects.contacts.read`, déjà accordés — aucun scope de schéma n'est donc demandé pour cela (à constater en recette, §7 n° 13). La resynchronisation (MET-09) est livrée et **ne les utilise pas**. Elle écrit le bloc Personnes, déduit des **libellés d'association** que l'API des associations sert en ligne, et — HubSpot en faisant foi (cahier §5.4) — l'identité de l'étude et les blocs `transaction` et `dates`, lus dans des propriétés numériques et de date (§1.5) dont la **valeur brute** suffit : aucune option de liste à traduire en libellé. Seul `type_de_contrat` est une liste, et ses valeurs internes (`CE`, `CC`, `BC`) sont précisément ce que le code compare. **Balises** (décision §15.15 du cahier, 2026-10-06) : une propriété à libellé s'affiche désormais — une balise sur une liste de choix imprime le libellé de l'option. Les définitions sont lues par le même endpoint que la correspondance, étendu aux entreprises (`GET /crm/properties/2026-09/{deals\|companies\|contacts}`), sous la même hypothèse : les scopes `crm.objects.*.read` l'ouvrent (§7 n° 13 et 14). Si le portail refuse (`403`), la génération imprime la **valeur interne** de l'option plutôt que de bloquer, et l'admin ne peut pas lister les propriétés (`502`) — le serveur accepte alors une balise sur la seule forme du nom. Non demandés : INT-02 exige qu'aucun scope ne soit demandé sans être utilisé. |

*Critère d'acceptation d'INT-02 : revue de la liste ci-dessus face au code — aucun scope non
utilisé.* Cette table est donc à relire **à chaque ajout d'appel HubSpot**.

### 1.3 Vérification de la signature v3 (AUTH-03, NFR-01)

Toute requête arrivant sur `/api/v1/carte/*` est rejetée en **401** si sa signature est absente ou
invalide, **avant tout traitement métier**. Il n'existe **aucun interrupteur** de désactivation :
`AUTH_MODE=mock` ne touche pas à cette vérification (`ARCHITECTURE.md` §3.2).

Éléments repris de la documentation HubSpot
([validating-requests](https://developers.hubspot.com/docs/guides/apps/authentication/validating-requests),
consultée le **2026-08-15**) :

| Élément | Valeur documentée |
|---|---|
| En-tête de signature | `X-HubSpot-Signature-v3` |
| En-tête d'horodatage | `X-HubSpot-Request-Timestamp` |
| Chaîne signée | `requestMethod + requestUri + requestBody + timestamp` (concaténation UTF-8) |
| Décodage de `requestUri` avant HMAC | HubSpot signe l'URI **après décodage** de ces 12 séquences, et d'elles seules : `%3A` `%2F` `%3F` `%40` `%21` `%24` `%27` `%28` `%29` `%2A` `%2C` `%3B` (insensible à la casse, une seule passe — `%20`, `%25`, `%2B` restent encodés, `%2540` reste `%2540`). La query string reçue doit être décodée de même avant de recalculer la signature : `hubspot.fetch()` ajoute `userEmail=…%40…` à **chaque** appel, et signer la query brute rejette toutes les requêtes de la carte (`hubspot_signature.py::decoder_comme_hubspot`) |
| Algorithme | `base64(HMAC-SHA256(client_secret, chaîne))` |
| Fenêtre de rejeu | rejeter si l'horodatage a plus de **5 minutes** (300 000 ms) |

Implémentation : `backend/app/auth/hubspot_signature.py::verifier_signature_v3`
(`ARCHITECTURE.md` §5.2), comparaison en **temps constant** (`hmac.compare_digest`).

**Deux pièges d'exploitation, à traiter explicitement :**

1. **`requestUri` derrière le reverse proxy.** HubSpot signe l'URL **publique** qu'il a appelée
   (schéma, hôte, chemin **et chaîne de requête**). Le backend, lui, voit l'URL réécrite par le
   reverse proxy du VPS. La reconstruction doit s'appuyer sur les en-têtes `X-Forwarded-Proto` /
   `X-Forwarded-Host` posés par ce proxy — et donc sur la garantie que ce proxy les **écrase** au
   lieu de recopier ceux du client. **À CONFIRMER** avec l'exploitant du VPS lors de la mise en
   place du routage (`EXPLOITATION.md` §1, « Routage Traefik »).
2. **Corps brut.** La signature porte sur les **octets reçus**, pas sur un JSON re-sérialisé. Le
   corps doit être lu tel quel avant tout parsing.

En **développement local** de la carte, la documentation HubSpot indique que les requêtes proxifiées
« ne sont pas signées et ne comportent pas les métadonnées en paramètres de requête » par défaut, et
qu'on peut injecter la variable `CLIENT_SECRET` au lancement de `hs project dev`
([fetching-data](https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/fetching-data),
consultée le 2026-08-15). **Conséquence pour nous** : le développement local de la carte ne doit pas
conduire à ajouter un mode « signature optionnelle » côté backend. Le contournement légitime est
l'injection du secret côté HubSpot, pas l'affaiblissement du serveur.

### 1.4 ✅ POINT TRANCHÉ — identité de l'utilisateur HubSpot

**Ce que HubSpot envoie**, et que le backend lit : `hubspot.fetch()` ajoute lui-même à **la chaîne
de requête** de chaque appel les paramètres `userId`, `portalId`, `userEmail` et `appId`
([fetching-data](https://developers.hubspot.com/docs/apps/developer-platform/add-features/ui-extensions/fetching-data),
consultée le **2026-09-06**). Ils sont donc dans `requestUri`, donc **couverts par la signature
v3** (§1.3) — à la condition que la vérification porte sur l'URI complète, chaîne de requête
comprise (piège n° 1 ci-dessus).

**La règle qui a présidé au choix, et qui reste absolue** : l'identité n'est lue **que** d'une
source à la fois couverte par la signature et **posée par HubSpot**. Le corps de la requête, lui,
est rédigé par la carte — signé ou non, ce n'est pas une identité, c'est une suggestion. Le
backend ne lit donc **ni les en-têtes ni le corps** : `extraire_identite_hubspot` lit la query
string, et rien d'autre.

**Unicité des paramètres d'identité** : l'extension choisit l'URL qu'elle passe à
`hubspot.fetch()`, query string comprise. Elle peut donc y poser elle-même un `userId=…` (ou
`portalId`, `userEmail`), que HubSpot signe avec ses propres paramètres. La valeur retenue
dépendrait alors de l'ordre où HubSpot ajoute les siens. Le backend exige donc que `userId`,
`portalId` et `userEmail` figurent **chacun une seule fois** : un doublon, même de valeur
identique, donne `401 unauthenticated` (`raison="identite_hubspot_ambigue"`, journalisé en
`warning` avec les noms des paramètres, sans leurs valeurs). Ce refus a lieu avant la garde de
portail et avant toute lecture en base : ni jeton de liage, ni empreinte d'anti-rejeu. La carte
n'envoie jamais ces paramètres, le cas nominal n'est pas touché. `appId` n'est pas lu, il n'est
pas contrôlé.

**Où cela vit** : un **point d'extraction unique**,
`backend/app/auth/hubspot_signature.py::extraire_identite_hubspot` (`ARCHITECTURE.md` §5.2), dont
les constantes `PARAM_USER_ID` / `PARAM_PORTAL_ID` / `PARAM_EMAIL` portent les noms **de HubSpot**.
Ce ne sont pas des noms choisis par ETIC Docs : les renommer casse l'authentification de la carte,
qui répond alors `401 unauthenticated` (`raison="identite_hubspot_absente"`) — l'utilisateur voit
« Session non reconnue ».

**Portail** : `userId` n'est unique **qu'au sein d'un portail**, alors que
`liaisons_compte.hubspot_user_id` est unique tout court. Le `portalId` signé est donc comparé à
`HUBSPOT_PORTAL_ID` (Hub ID du portail d'ETIC, exigé hors `dev` par la garde de démarrage) avant
toute lecture de l'identité : absent ou différent ⇒ `401 unauthenticated`
(`raison="portail_inattendu"`, journalisé en `warning` avec le portail reçu). La carte n'a rien à
envoyer : `hubspot.fetch()` ajoute `portalId` lui-même. À renseigner dans l'environnement du
déploiement — sans quoi le backend refuse de démarrer hors `dev`.

**Ce qui reste interdit** : aucun repli permissif. Pas de lecture d'un en-tête « probable », pas de
valeur par défaut, pas de mode dégradé qui laisserait passer une requête sans identité résolue.
Identité absente ou illisible ⇒ `401`.

> **Lié — tranché** (`CAHIER_DES_CHARGES.md` §4.3, décision §15.4 du 2026-09-18) : un utilisateur
> HubSpot **sans** compte ETIC Members (liage refusé ou échoué) voit une carte bloquée — message
> explicite et bouton pour relancer le liage, aucune donnée d'étude. C'est le comportement livré :
> le socle lève `account_link_required` (401) et la carte propose la popup SSO (AUTH-05).

### 1.5 Lecture du CRM (INT-01)

`backend/app/integrations/hubspot.py` expose `HubSpotClient` (`ARCHITECTURE.md` §6) : transaction,
contacts **avec leurs libellés d'association**, entreprise. **Lecture seule.**

- **Version de l'API** : la version datée `2026-09` de HubSpot, dans tous les chemins
  (`/crm/objects/2026-09/…`, `/crm/associations/2026-09/…`, `/crm/properties/2026-09/…`,
  `/crm/owners/2026-09/…`), réglée en un seul endroit (`VERSION_API_HUBSPOT`, `integrations/hubspot.py`).
  Les anciennes versions ne sont plus prises en charge après mars 2027 (`v4`) et septembre 2027
  (`v3`) ; ETIC Docs les a quittées le 2026-10-30. Les chemins et les champs lus ont été relevés
  dans la référence 2026-09 de HubSpot (consultée le 2026-10-30) : les champs que le client lit
  y figurent sous les mêmes noms, et les scopes de lecture des objets y suffisent toujours (§1.2)
  — à constater sur le portail (§7 n° 24). Passer à une version plus récente : lire le journal
  des changements de HubSpot, changer `VERSION_API_HUBSPOT`, puis les chemins écrits en toutes lettres
  dans les tests.

- **Noms propres au portail** (décision §15.12 du cahier, 2026-10-05) : les noms cités dans cette
  section sont ceux du portail d'ETIC et valent **par défaut**. La page « Correspondance HubSpot »
  de l'admin règle, pour un autre portail, le nom interne des propriétés **personnalisées** de
  transaction (`type_de_contrat`, `total_signe_sans_frais`, `frais_de_gestion`, `eco_participation`,
  `nombre_de_jeh`, `date_signature`, `date_de_fin`, `charge_de_qualite`, `responsable_ua`) et de contact (`civilite_contact`, `adresse`,
  `code_postal`, `date_of_birth`, `nationalite`, `n__de_securite_social`), les **valeurs** de la
  propriété type de contrat qui désignent `CE`, `CC` et `BC`, et le **libellé d'association** de
  chaque rôle (clés `hubspot.*` de `parametres`, `DATABASE.md` §4.8). Les propriétés standard
  (`dealname`, `amount`, `closedate`, `firstname`, `email`, `name`…) ne se règlent pas. Le client
  **demande** les noms réglés et **rend tout sous sa forme canonique** — propriétés sous leur nom,
  type de contrat en code `CE`/`CC`/`BC`, libellés d'association sous le libellé d'ETIC qu'ils
  remplacent (un libellé d'ETIC remplacé, encore employé sur le portail, est écarté) ; la recherche
  de CC filtre sur la propriété et la valeur réglées. `services/roles_hubspot.py` et
  `services/numero_etude.py` gardent leurs tables fixes. Un type de contrat qui ne se traduit pas
  (vide, inconnu, ou code remplacé) vaut `None`, et l'objet transaction porte sous
  `type_contrat_portail` le nom de la propriété, la valeur brute et les valeurs attendues du
  portail : le refus `invalid_contract_type` les cite tels quels. À l'enregistrement, seuls les
  noms modifiés sont vérifiés sur le portail (§1.2), en **une lecture par nature, en parallèle** :
  `GET /crm/properties/2026-09/deals` et `GET /crm/properties/2026-09/contacts` (toutes les propriétés de
  l'objet, options comprises — seulement pour les objets dont un nom change) et
  `GET /crm/associations/2026-09/deals/contacts/labels`. Propriété absente de la liste, option absente
  de la liste type de contrat ou libellé d'association absent → refus sur le champ ; accès refusé
  (`403`) → enregistré avec un avertissement ; HubSpot injoignable → `502`, rien d'enregistré.

- **Propriétés désignées par les balises** (décision §15.15 du cahier, 2026-10-06). Une balise peut
  afficher **n'importe quelle propriété du portail** de la transaction (`deals`), de son entreprise
  (`companies`), ou d'un contact — client, signataire, payeur, tenus par leur rôle sur la
  transaction, et intervenant du document (`contacts`) : source `hubspot.<provenance>.<nom
  interne>` (`DATABASE.md` §4.4).
  - **Choix et vérification** : l'admin choisit la propriété dans la liste que sert
    `GET /api/v1/balises/proprietes-hubspot/{provenance}`, lue à chaque appel par
    `GET /crm/properties/2026-09/{objet}` (propriétés masquées de l'interface HubSpot écartées). À
    l'enregistrement, le nom est revérifié par la même lecture : absent → refus `422` sur la
    source ; HubSpot injoignable ou accès refusé → balise acceptée sur la forme du nom, incident
    journalisé (objet HubSpot et code d'erreur, sans valeur).
  - **Lecture à la génération** (`services/contexte_etude.py::proprietes_portail`) : seulement les
    propriétés que désignent les balises du type généré, **sous leur nom du portail** — la
    correspondance (puce précédente) ne s'y applique pas, puisque l'admin a choisi le nom dans la
    liste du portail lui-même. Une lecture groupée par objet
    (`POST /crm/objects/2026-09/{deals|companies|contacts}/batch/read`, lots de 100), plus les
    définitions des objets concernés pour imprimer le **libellé** d'une option de liste de choix
    (valeurs multiples `a;b` → `A, B`) ; définitions refusées (`403`) → valeur interne imprimée,
    génération non bloquée. Les définitions lues avec succès sont gardées **5 minutes** par le
    processus (`TTL_CACHE_DEFINITIONS_SECONDES`, `integrations/hubspot.py`) : une option créée
    dans HubSpot s'imprime sous son libellé au plus tard 5 minutes après ; la liste servie à
    l'admin et les vérifications d'enregistrement lisent toujours le portail. Les propriétés qui
    désignent l'**intervenant** sont lues avec son identité (GEN-07), dans la même lecture
    groupée de son contact ; le reste est lancé en parallèle, après le contexte d'étude.
  - **Formats** : texte, montant, montant en lettres (même lecture que montant) (une propriété numérique arrive en chaîne, lue comme un nombre),
    date (`AAAA-MM-JJ`, ISO 8601 ou millisecondes depuis l'époque, ramenés à la date UTC). Jamais
    `liste`.
  - **Minimisation** (NFR-05, MET-18) : ces valeurs ne sont **ni persistées ni journalisées**, ni
    servies par `GET /api/v1/etudes/{id}/contexte` — elles vivent hors du contexte d'étude
    (`ProprietesPortail`), le temps de la génération, puis seulement dans le document produit
    (`DATABASE.md` §10). Une propriété absente ou vide est une **donnée manquante** (GEN-04).

- **Contacts ETIC** (GEN-19, livré le 2026-10-19). Balises `contacts.chef_projet.<champ>` et
  `contacts.responsable_suivi.<champ>`, champs `prenom`, `nom`, `nom_complet`, `poste`, `email`,
  `telephone`, `civilite`, `civilite_longue` (provenance « Contacts ETIC » ; **pas de photo**,
  §7 n° 16).
  - **Désignation** : `charge_de_qualite` (chef de projet) et `responsable_ua` (responsable suivi
    d'étude), propriétés de transaction lues avec elle (`PROPRIETES_TRANSACTION`, aucun appel de
    plus), réglables dans la Correspondance HubSpot. Elles contiennent un identifiant de
    **propriétaire**. Elles ne sont écrites ni dans le JSON d'étude ni dans l'audit ; le contexte
    d'étude servi à l'admin (`GET /api/v1/etudes/{id}/contexte`) les montre comme les autres
    propriétés lues, identifiants seulement.
  - **Propriétaire → utilisateur** : `GET /crm/owners/2026-09/{ownerId}?idProperty=id&archived=false`
    (`HubSpotClient.proprietaire`). **Tranché** : un appel par propriétaire plutôt que la liste
    paginée `GET /crm/owners/2026-09`, qui servirait nom et e-mail de tous les utilisateurs du portail
    pour en garder deux (NFR-05). Seul `userId` est lu de la réponse, et gardé **5 minutes** par
    le processus (`TTL_CACHE_PROPRIETAIRES_SECONDES`). `404` → propriétaire inconnu (supprimé,
    archivé) ; réponse sans `userId` → utilisateur désactivé ; identifiant non numérique →
    inconnu, sans appel ; `403` → accès refusé ; autre erreur → `502`.
  - **Utilisateur → membre** : `AnnuaireClient.chercher_par_hubspot_id(userId,
    champs=CHAMPS_CONTACT_ETIC)` — nom, civilité (`gender`), poste, **e-mail et téléphone**,
    d'où le scope `eticmembers.directory.contact` (§2.4).
  - **Seulement si une balise du type les emploie** (`resolution_balises.contacts_etic_requis`) :
    seul le contact employé est lu, et une même personne tenant les deux rôles ne l'est qu'une
    fois.
  - **Refus nommé** (GEN-04) pour chaque manque, avec l'endroit où corriger : propriété vide ou
    utilisateur supprimé ou désactivé (la transaction, dans HubSpot), utilisateur rattaché à
    aucun membre (le membre lie son compte par la carte, ce qui inscrit son `hubspot_id`), champ
    vide sur la fiche du membre, téléphone et civilité compris (ETIC Members), accès refusé par HubSpot ou
    l'annuaire (un administrateur), annuaire injoignable (réessayer).
  - **Minimisation** (NFR-05, MET-18) : ces données vivent hors du contexte d'étude
    (`resolution_balises.ContactsEtic`), le temps de la génération ; ni persistées ni
    journalisées.

- **Appels d'une génération** (et de son aperçu, `services/generation/preparation.py`), une
  instance de `HubSpotClient` pour toute la préparation, qui garde la transaction et les
  associations qu'elle a lues :
  1. resynchronisation (MET-10) : `GET /crm/objects/2026-09/deals/{id}?associations=companies` — la
     transaction **et** les identifiants de ses entreprises associées — et, en parallèle,
     `GET /crm/objects/2026-09/deals/{id}/associations/contacts` (libellés) ;
  2. en parallèle : contexte d'étude — `POST /crm/objects/2026-09/contacts/batch/read` des contacts
     associés (`PROPRIETES_CONTACT`), `GET /crm/objects/2026-09/companies/{id}` (l'entreprise, sans
     relire son association), l'annuaire (§2.4) — et, pour un document intervenant,
     `POST /crm/objects/2026-09/contacts/batch/read` de son seul contact
     (`PROPRIETES_CONTACT_GENERATION`, plus les propriétés du portail qui le désignent) ;
  3. seulement si une balise désigne une propriété du portail (§15.15) : une lecture groupée par
     objet encore à lire, plus les définitions absentes du cache ;
  4. en parallèle du 3, seulement si une balise désigne un **contact ETIC** (GEN-19, puce
     suivante) : par propriétaire distinct, `GET /crm/owners/2026-09/{id}` puis
     `GET /directory/members?hubspot_id=…` (§2.4).

  Soit **4 appels HubSpot** pour un document d'étude (5 avec l'annuaire), **5** pour un document
  intervenant ; un template qui emploie les deux contacts ETIC en ajoute au plus **2 HubSpot**
  (aucun quand les propriétaires sont en cache) et **2 annuaire**, un de chaque s'ils désignent
  la même personne. Avant le 2026-10-19 : un de plus chacun — l'entreprise passait par
  `GET /crm/v4/objects/deals/{id}/associations/companies` puis `GET …/companies/{id}`, **en
  série** —, et une lecture groupée de plus quand une balise désignait l'intervenant. Les
  lectures de contacts du contexte et de l'intervenant restent **deux** : une lecture groupée
  demande un seul jeu de propriétés pour tous ses contacts, et les fusionner ferait lire
  l'adresse ou le numéro de sécurité sociale de chaque contact de la transaction (NFR-05). Sur
  les chemins qui lisent l'entreprise sans avoir lu la transaction avant (`GET
  /api/v1/etudes/{id}/contexte`, où les deux partent ensemble), l'association reste lue.
- Les libellés d'association sont la source des rôles métier (MET-03). L'API sert le libellé
  **affiché** (`associationTypes[].label` : « Client.e », « Intervenant.e », « Signataire »,
  « payeur »), jamais le nom interne (`signataire`, `signataire_decideur`…), que seuls les
  paramètres de HubSpot montrent : c'est donc le libellé affiché, tel quel (casse et ponctuation
  comprises), que le mapping compare (corrigé le 2026-10-14 : comparer les noms internes ne
  reconnaissait aucun contact). La base ne stocke **jamais** de libellé : elle stocke des clés de
  rôle métier (`client`, `intervenant`, `signataire`, `payeur`), la traduction se fait dans le
  module de mapping unique (`DATABASE.md` §2, `services/roles_hubspot.py`).
- **Transport** : pool HTTP partagé (`integrations/base.py::client_http_partage`), jeton d'app
  privée porté par chaque appel et jamais par le pool ; rien à fermer côté appelant. Chaque appel
  est borné par le budget de rejeu de 8 s des appels interactifs : ces lectures bloquent une
  requête de la carte, qui abandonne à 15 s.
- **Rate limits** : HubSpot renvoie `429` avec `Retry-After` ; la politique commune (§0) s'applique.
  Les seuils dépendent de l'abonnement et ne sont **pas recopiés ici** pour ne pas vieillir dans le
  document — se reporter à la documentation HubSpot en vigueur.
- **Convention de nommage et type de contrat** (risque 14.7, cahier §5.1.1) : l'identifiant d'étude
  est dérivé de deux propriétés de la transaction.
  - `type_de_contrat` (propriété **obligatoire**, valeurs internes `CE`, `CC`, `BC`) : absente ou
    inconnue, elle produit `invalid_contract_type` (400).
  - `dealname` : les 4 premiers caractères pour une CE ou une CC (`3732 - Audit …` → `3732`), et
    pour un BC la forme **stricte** `NNNN - BC n` (`4117 - BC 1 - …` → `41171`). Un nom non conforme
    produit `invalid_deal_name` (400) ; un type qui contredit la forme du nom, `contract_type_mismatch`
    (409).
  - **Convention cadre d'un BC** : recherchée par `POST /crm/objects/2026-09/deals/search`, filtres
    `dealname CONTAINS_TOKEN <NNNN>` et `type_de_contrat EQ CC`. `CONTAINS_TOKEN` ratisse large :
    le service ne retient qu'une transaction dont le nom et le type dérivent **exactement** `NNNN`.
    Aucune → `framework_agreement_unresolved` (`introuvable`) ; plusieurs → même code (`ambigue`).
  - **Aucune renumérotation, jamais** : un renommage ou un changement de type après création devient
    une incohérence (`incoherences`, écran de l'admin, bandeau de la carte), levée d'elle-même dès que
    la transaction est corrigée dans HubSpot. Si HubSpot est déjà juste, l'étude peut **le suivre**
    depuis la carte : `POST /api/v1/carte/corriger` applique la correction que le serveur recalcule —
    **aligner** (redériver identifiant, type et convention cadre de la transaction) ou **rattacher**
    l'étude à la transaction affichée quand la sienne est supprimée (404), fusionnée (HubSpot rend la
    transaction survivante, sous un autre `id`) ou renommée. Le dossier Drive suit (`files.update`, `supportsAllDrives`).

  Une vérification des transactions existantes (nom et `type_de_contrat` renseigné) est à mener
  avant la mise en service.

- **Propriétés de transaction lues** (`PROPRIETES_TRANSACTION`, `integrations/hubspot.py`), et les
  propriétés de contact des intervenants (deux dernières lignes). Toute
  propriété ajoutée est une donnée de plus copiée hors du CRM (NFR-05). **HubSpot fait foi** sur
  celles que la resynchronisation écrit (cahier §5.4) : elles se corrigent dans HubSpot, puis se
  resynchronisent. Un administrateur les **corrige librement** depuis l'éditeur JSON (MET-17), jusqu'à la
  resynchronisation suivante qui les réécrit ; l'écart qu'une correction crée est annoncé avant
  confirmation, puis listé en incohérence `json_divergent` et levé dès qu'il disparaît.

  **Frais de gestion et éco-participation : des montants dans le JSON** (décision §15.8 du cahier,
  amendée le 2026-10-04). `frais_de_gestion` et `eco_participation` portent des **montants en
  euros**. Par priorité : le montant **fixé depuis la carte** (HUB-11, bloc `frais_saisis`, conservé
  par la resynchronisation) ; la propriété de la transaction ; le **pourcentage par défaut** des
  paramètres (ADM-04, `pourcentage.frais_gestion_defaut` et `pourcentage.eco_participation_defaut`,
  15 % et 3 % à défaut de réglage), appliqué au **prix total signé**, frais compris :
  `T = (total_signe_sans_frais + Σ frais fixes) / (1 − Σ %)`. La base est `total_signe_sans_frais`,
  à défaut le prix des phases ; sans l'un ni l'autre, le frais reste vide et la génération refuse
  la donnée manquante (GEN-04). Le repli se décide sur l'absence de propriété, jamais sur la
  valeur : un `frais_de_gestion` à `0` est un montant négocié à zéro, que le défaut n'écrase pas.

  **Relation entre les montants** (vérifiée sur huit transactions, dont la 1850 : 2945, 2740, 200,
  5) : `amount = total_signe_sans_frais + frais_de_gestion + eco_participation`.
  `total_signe_sans_frais` vaut nombre de JEH × prix du JEH, donc **le prix des phases** : c'est à
  lui, et non à `amount`, que le contrôle de cohérence du phasage compare `totaux.prix_total`
  (cahier §5.6). L'écart admis couvre l'arrondi du prix unitaire du JEH : **un euro par JEH**, au
  moins un euro (transaction 1779 : 4 JEH à 338 € = 1352 € calculés contre 1350 € signés).

  | Propriété HubSpot | Sens | Écrite dans |
  |---|---|---|
  | `dealname` | nom de la transaction | identifiant d'étude et `etudes.titre` (dérivés, §5.1.1), bloc `etude` du JSON |
  | `type_de_contrat` | `CE`, `CC` ou `BC` | `etudes.type_contrat`, bloc `etude` |
  | `amount` | montant de la transaction (€), frais compris | `transaction.montant` ; avec les frais et `nombre_de_jeh`, le **prix du JEH** d'un phasage qui ne l'écrit pas, faute de `total_signe_sans_frais` (cahier §5.6, PHA-04, amendement du 2026-10-05 — `coherence_json.prix_jeh_transaction`) |
  | `total_signe_sans_frais` | total signé hors frais (€) = nombre de JEH × prix du JEH, soit le prix des phases | `transaction.total_signe_sans_frais` ; c'est à lui que le contrôle de cohérence du phasage compare `totaux.prix_total` (cahier §5.6) |
  | `frais_de_gestion` | montant des frais de gestion (€) | `transaction.montant_frais_gestion`, sauf montant fixé depuis la carte (`frais_saisis`, qui prime) ; propriété vide → **pourcentage par défaut** des paramètres (`pourcentage.frais_gestion_defaut`, ADM-04) appliqué au prix total signé |
  | `eco_participation` | montant de l'éco-participation (€) | `transaction.montant_eco_participation`, même règle ; propriété vide → `pourcentage.eco_participation_defaut` |
  | `nombre_de_jeh` | nombre de JEH vendus | nulle part : comparé à `totaux.nb_jeh_total` par le contrôle de cohérence du phasage (cahier §5.6), et diviseur du prix du JEH déduit de la transaction (PHA-04). Le total du JSON reste **calculé** depuis les phases (MET-06) |
  | `date_signature` | date de signature (`AAAA-MM-JJ`) | `dates.signature` ; c'est d'elle que se calculent les dates des phases planifiées en semaines (MET-06, amendement du 2026-10-05) |
  | `date_de_fin` | date de fin d'étude (`AAAA-MM-JJ`) | `dates.fin_etude` |
  | `charge_de_qualite`, `responsable_ua` | propriétaire HubSpot du chef de projet et du responsable suivi d'étude | nulle part : traduits à la génération en contacts ETIC (GEN-19, puce « Contacts ETIC » ci-dessus) |
  | `hs_object_id`, `dealstage`, `pipeline`, `closedate`, `createdate`, `hs_lastmodifieddate` | métadonnées | nulle part : servies telles quelles par le contexte d'étude (GEN-01), **jamais persistées**. `dealstage` l'était : l'empreinte d'audit de `json.resynchronisation` en gardait une copie, alors que l'étape du pipeline ne fait pas partie du JSON (cahier §5.4.1) et que le Lot 2 ne lui a trouvé aucun usage. Retirée de l'audit à la clôture (NFR-05 porte sur ce qui est **conservé**) ; la lecture reste, du même statut que les autres métadonnées |
  | `firstname`, `lastname` — propriétés de **contact**, des intervenants cités par les JSON d'étude | prénom et nom | nulle part : lus en direct à chaque appel de `GET /api/v1/etudes/intervenants` (`PROPRIETES_NOM_CONTACT`, `services/etudes.py`), qui nomme les options du filtre intervenant de la liste des études ; le JSON ne garde que l'identifiant de contact. HubSpot indisponible ou lent (5 s), la liste est servie sans les noms |
  | `firstname`, `lastname` — propriétés de **contact**, des intervenants affichés par la carte | prénom et nom | nulle part : lus en direct (lecture groupée) à chaque contexte servi à la carte — `/carte/contexte`, en parallèle de la relecture de la transaction, et les écritures qui rendent le contexte — pour nommer les intervenants de « Gestion intervenants », de la fenêtre de rétribution et de l'aperçu du phasage (HUB-03, `services/noms_intervenants.py`). Ni stockés, ni journalisés ; HubSpot indisponible ou lent (2,5 s), la carte désigne chaque intervenant par son identifiant |
  | `civilite_contact` (« Civilité contact ») — propriété de **contact** à liste de choix, options `M.` (Monsieur) et `Mme.` (Madame), des contacts associés à la transaction | civilité du client, du signataire, du payeur et des intervenants (décision du 2026-10-20) | nulle part : lue avec les autres propriétés des contacts du contexte d'étude (`PROPRIETES_CONTACT`, même lecture groupée, aucun appel de plus), imprimée par les balises `<personne>.civilite` (« M. », « Mme ») et `<personne>.civilite_longue` (« Monsieur », « Madame »). Valeur vide ou autre option → donnée manquante (GEN-04) qui demande de la choisir sur la fiche du contact. `civilite`, texte libre du portail, n'est plus lue. Réglable dans la Correspondance HubSpot |
  | `firstname`, `lastname`, `email`, `adresse`, `code_postal`, `date_of_birth`, `nationalite`, `n__de_securite_social` — propriétés de **contact** de l'intervenant, avec `civilite_contact` | identité de l'intervenant dans un document intervenant | **Livré** (GEN-07, `services/contexte_etude.py`) : lues au moment de la génération et **jamais persistées** (MET-18, NFR-05) ; elles ne figurent que dans les documents générés, sur le Drive. Noms internes relevés sur le portail ; classement « sensible » **à constater en recette** (§1.2, §7 n° 9) |
  | **Toute propriété** de la transaction, de son entreprise ou d'un contact (client, signataire, payeur, intervenant) qu'une **balise** désigne (§15.15) | ce que l'admin a choisi d'imprimer | **nulle part** : lue à chaque génération d'un type dont une balise la désigne, sous son nom du portail, jamais persistée ni journalisée ; elle ne figure que dans le document produit, sur le Drive. La liste n'est pas fixée par le code : c'est l'admin qui l'étend, balise par balise |

  Une propriété vide **vide** le champ correspondant à la resynchronisation suivante ; une valeur
  illisible (montant non numérique, date mal formée) le laisse vide et est journalisée, sans bloquer
  le reste. Une fin d'étude antérieure à la signature vide les deux dates : rien ne dit laquelle est
  fausse. **Date de signature** : deux propriétés coexistent dans le portail ; **`date_signature`
  fait foi** (tranché par Lino le 2026-09-18, §7 n° 8). `date_de_signature_de_la_ce` n'est pas lue.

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

Flux et endpoints : `AUTHENTICATION.md` §3, résumé de l'implémentation dans `ARCHITECTURE.md` §5.1.
Points d'attention propres à ETIC Docs :

- **`redirect_uri` identique octet pour octet** entre `/authorize`, `POST /sso/token` et l'URL
  **enregistrée dans l'admin ETIC Members** — ETIC Members la compare caractère par caractère
  (`AUTHENTICATION.md` §2.1, §5). ETIC Docs la construit en un seul endroit,
  `app/api/v1/auth.py` :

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
  chiffrés au repos ; le cookie `eticdocs_session` n'en contient aucun — il est signé, pas chiffré.
- **Rafraîchissement proactif** 5 min avant l'échéance, sous verrou, une seule fois par jeton
  (§3.8) ; **révocation** du jeton de rafraîchissement à la déconnexion (§3.9).
- **`alumni` refusé** (`account_alumni`, 403) côté admin comme côté carte : ETIC Members rend un
  jeton actif à un ancien membre, la décision appartient au satellite.
- **Sobriété** : client HTTP partagé (keep-alive), un seul appel amont pour des requêtes
  concurrentes sur le même jeton, budget de 8 s par appel bloquant une requête utilisateur.
- **URL d'autorisation** : `https://auth.etic-insa.com/api/v1/auth/sso/authorize` — la seule
  depuis le contrat 2.0 ; l'ancienne page `https://admin.etic-insa.com/authorize` a été supprimée.
- **Traduction des erreurs sur le code amont** (`error.code`, §7) : `invalid_grant` (échange ou
  rafraîchissement) → `401 relancer_authorize` ; `invalid_request` (jeton ou code en query string
  sur n'importe quelle route `/sso/*`, PKCE mal formé) → `502` + log `error`, jamais une
  déconnexion ; `401` d'application (message uniforme : code inconnu ou secret faux) et `403
  application_revoked` → `502` + alerte `critical` ; `403 member_disabled` à l'échange → `403`
  « compte désactivé » ; `500 server_misconfigured` → `502` + alerte `critical`, session
  conservée ; `rate_limited`, autre `5xx`, timeout → `502`, session conservée.
- **Limites de débit d'ETIC Members** (`AUTHENTICATION.md` §2.3, par IP / global par minute) :
  `/sso/introspect` 600 / 3000, `/sso/token` et `/sso/revoke` 30 / 200, `/authz/permissions`
  120 / 600. Toutes les instances d'ETIC Docs sortent par la même IP. Un `429` (`error.code =
  "rate_limited"`, `details.retry_after_seconds`, en-tête `Retry-After`) est rejoué par
  `integrations/base.py` en respectant `Retry-After` (plafonné à 60 s, dans le budget de 8 s des
  appels bloquants), puis sort en `502` : **jamais** une déconnexion, la session est conservée.
  L'échange de code et le rafraîchissement ne sont pas rejoués (usage unique). Le vrai levier
  contre le `429` est la coalescence des introspections et leur cache.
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
  d'ETIC Docs, `ARCHITECTURE.md` §5.1) ; deux codes distincts pour deux messages distincts.
- **Un `disabled` est un `200` avec `permissions: []`**, pas une erreur : la carte doit pouvoir
  dire « compte désactivé » plutôt que ressembler à une panne.
- **`404` → `account_link_stale` (409)**, pas un `502` : le `member_id` vient de notre propre
  table, donc un membre inconnu signale une liaison orpheline, qu'un rejeu ne corrigerait pas.
- **Cache mémoire de 30 s par membre**, comme le recommande le contrat : l'ouverture de la carte
  puis les écritures qui la suivent coûtent un seul appel sortant. ETIC Members plafonne
  cette route (120 req/min par IP) et dédoublonne ses traces d'audit par (application, membre).
- **Aucun repli permissif** : une panne sort en `502`, jamais en droits vides. « Service
  indisponible » et « aucun droit » ne doivent pas se confondre.

### 2.4 Annuaire (AUTH-07)

`backend/app/integrations/annuaire.py` est le **seul module qui parle à l'annuaire**
(`ARCHITECTURE.md` §6) — aucune autre couche ne refait ces appels. Même transport que le SSO : le
pool HTTP partagé vers ETIC Members, les deux en-têtes d'application portés par chaque appel, et
le budget de rejeu de 8 s — le rapprochement de compte bloque une requête de la carte.

| Méthode | Usage | Exigence |
|---|---|---|
| `AnnuaireClient.officiers()` | Président, secrétaire général, trésorier de l'année en cours, avec leur civilité (`gender`), via `GET /directory/officers` (`DIRECTORY_API.md` §3.1), avec **cache court** (ces données changent une fois par mandat ; les lectures sont rate-limitées et journalisées côté ETIC Members) | AUTH-07 |
| `AnnuaireClient.officiers(champs=CHAMPS_CONTACT_ETIC)` | Coordonnées du président (`president.email`, `president.telephone`, GEN-19). `GET /directory/officers` appliquant ses `fields` à chaque siège renvoyé, il est lu avec `seats=president` (`DIRECTORY_API.md` v1.1.0, §3.1) : **un** appel, et ni l'annuaire ne sert, ni le cache (5 min) ne garde, les coordonnées du secrétaire général et du trésorier (NFR-05, minimisation). Ces deux sièges, absents de la réponse, sont rendus non demandés (`Officiers.sieges_lus`), pas vacants | GEN-19, NFR-05 | GEN-19, NFR-05 |
| `AnnuaireClient.chercher_par_hubspot_id()` | Lookup inverse par `hubspot_id`, **seul critère** du rapprochement de `auth/liaison.py` : correspondance exacte et attestée, aucune donnée de contact lue (champs par défaut `CHAMPS_RAPPROCHEMENT`) | AUTH-04 |
| `AnnuaireClient.chercher_par_hubspot_id(…, champs=CHAMPS_CONTACT_ETIC)` | Contact ETIC d'une génération : le membre dont `hubspot_id` est l'utilisateur HubSpot désigné sur la transaction, avec nom, civilité (`gender`), poste, **e-mail et téléphone** (§1.5, « Contacts ETIC ») ; `status=all`, comme le rapprochement. `403` → donnée manquante qui renvoie à un administrateur, autre échec → annuaire indisponible | GEN-19 |

**Scopes annuaire à rattacher à l'application** (`DIRECTORY_API.md` §2) :

| Scope | Statut pour ETIC Docs | Justification |
|---|---|---|
| `eticmembers.directory.read` | **Requis** | Socle des champs annuaire : `id`, `first_name`, `last_name`, `display_name`, `gender`, `position`, `pole`, `mandate_year`, **`hubspot_id`**. Sert AUTH-07 (dirigeants), le rapprochement AUTH-04 par `hubspot_id`, et la civilité des dirigeants et des contacts ETIC (`gender` : `male` → « M. », `female` → « Mme » ; vide → donnée manquante qui renvoie à la fiche du membre, champ « Civilité » d'ETIC Members). |
| `eticmembers.directory.contact` | **Requis** (de nouveau depuis le 2026-10-19) | Ouvre `email` et `phone`, que les contacts ETIC de la génération impriment (GEN-19, `CHAMPS_CONTACT_ETIC`), et depuis le 2026-10-20 le président (`president.email`, `president.telephone` : `GET /directory/officers?seats=president&fields=…,email,phone`, seulement si une balise les emploie — jamais `officers` avec ces champs sans `seats`, qui les lirait pour les trois sièges) — et eux seuls : le rapprochement de compte n'en lit aucun. Le repli par email de `auth/liaison.py` reste retiré (2026-09-21) : un `userEmail` signé par HubSpot ne prouve pas que l'utilisateur possède la boîte. **Action pour Lino** : rattacher ce scope à l'application `eticdocs` dans l'admin d'ETIC Members (carte « Droits rattachés » ; exige `eticmembers.access.manage` et `eticmembers.critical.manage`) ; sans lui, toute génération qui emploie une balise de contact ETIC est refusée (`403`, journalisé par `annuaire.refus_de_configuration`). |

> **Tranché (2026-09-21).** Le rapprochement silencieux ne se fait plus que par `hubspot_id`. Un
> membre dont la fiche ne le porte pas encore se lie une fois par le SSO (AUTH-05), qui inscrit
> ensuite `hubspot_id` sur sa fiche (`PATCH /me`, ci-dessous) : le champ se remplit de lui-même.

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
| Stockage des fichiers | **Drive partagé Google « ETIC Docs »** (100 To) | §6.3 |
| Accès | **Compte de service** Google, membre de ce seul Drive partagé | INT-05 |
| Identifiants | `GOOGLE_SERVICE_ACCOUNT_JSON`, `GOOGLE_SHARED_DRIVE_ID` — variables d'environnement | NFR-02 |
| Racine de l'arborescence | `GOOGLE_DRIVE_ROOT_FOLDER_ID` — dossier du Drive partagé, vide = sa racine | INT-03 |
| Client Drive | `backend/app/integrations/drive.py` — `DriveClient` | `ARCHITECTURE.md` §6 |
| Client de remplissage | `backend/app/integrations/docs_slides.py` — `DocsSlidesClient` (balises d'un template Google Docs ou Slides ; lecture structurée et lots de composition, §5.7) | GEN-03, GEN-09, §5.5, §5.7 |
| Socle commun | `ClientGoogle` (dans `drive.py`) : clé de service, service **par thread et par délai**, construit dans le thread qui exécute l'appel (un `httplib2.Http` n'est pas sûr entre threads), exécuteur réservé aux appels Google, délai par sorte d'appel (§3.3), traduction des pannes. Un seul compte de service pour les trois API | NFR-02, NFR-06, NFR-07 |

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

Sous le dossier d'une étude, `Intervenants/<Prénom Nom>/` reçoit les documents d'un intervenant
(INT-03 amendée le 2026-09-18) : `DriveClient.dossier_intervenant()` le crée au besoin. Ce nom vient
du prénom et du nom du contact HubSpot, qu'ETIC Docs **ne persiste pas** (MET-18) — conséquence
directe : le dossier d'un document intervenant n'est pas reconstructible depuis la base, et
`exporter_pdf` le retrouve dans les `parents` du document lui-même.

**Nom d'un document généré** (cahier §15.29) : `<identifiant> - <code> - <libellé du type>`, sans
extension ni donnée personnelle ; dans le code, une espace sépare l'origine du bloc « sorte +
numéro », et une rupture n'a pas de numéro — `3732 - CE - Convention d'étude`, `3732 - CE AV1 -
Avenant à la convention d'étude`, `3732 - CE RU - …`, `39851 - BC RE1 - Bon de commande
rectificatif`, `…/Intervenants/Jeanne Martin/3732 - RM2 AV1 - Avenant au récapitulatif de
mission` (RM2 : le numéro de l'intervenant), `3732 - PVFR L2 - Procès-verbal de fin de recette`.
Le PDF exporté porte le même nom suivi de `.pdf`. L'identifiant d'un BC (`39851`) reste celui du
dossier ; un document déjà produit garde son nom.

Le niveau `ETIC Docs TEMPORARY/` est un **confinement provisoire** : le temps de la mise en
service, tout ce que l'application crée y reste, et la racine du Drive partagé n'est pas touchée.
Vider `GOOGLE_DRIVE_ROOT_FOLDER_ID` remet `Etudes/` et `Templates/` directement à la racine —
c'est la cible. Les documents déjà déposés gardent alors leur identifiant Drive : un déplacement à
la main dans Drive suffit, il ne casse aucun lien.

`DriveClient.dossier_etude(numero, type_contrat)` crée le dossier de l'étude sous `Etudes/` s'il est
absent et renvoie son identifiant. Son nom vient de `nom_dossier_etude` (cahier §5.1.1, qui amende
INT-03) : l'identifiant d'étude, ` - `, puis le type de contrat — `3732 - CE`, `4117 - CC` — ou, pour
un bon de commande, `BC` suivi de son numéro (`41171 - BC1`, `411712 - BC12`). L'identifiant ouvre
toujours le nom : une recherche Drive sur `41171` retrouve le dossier quel que soit son type. Quand
une étude est alignée sur sa transaction (§1.5), le dossier est renommé plutôt que doublé
(`renommer_dossier_etude`).

**Répartition des responsabilités (INT-04)** : PostgreSQL porte les **métadonnées et références**
(identifiant Drive, type, étude, statut) ; le Drive porte les **fichiers**. Le modèle `documents`
ne comporte **aucune colonne de contenu binaire**, et l'ouverture d'un document passe par son lien
Drive.

**Appels Drive émis par le client**, et rien d'autre :

| Appel | Usage | Remarque |
|---|---|---|
| `files.list` | Résoudre un dossier par son nom sous un parent (INT-03) | `corpora=drive`, `driveId`, `supportsAllDrives` |
| `files.create` (dossier) | Créer un niveau manquant de l'arborescence | |
| `files.create` (média, `resumable`) | Téléverser un fichier importé ou déposé (ADM-02, PHA-01) | **En flux**, par blocs de 5 Mio : le contenu ne devient jamais un `bytes` en mémoire |
| `files.get` | Métadonnées d'un fichier — vérification d'un template (ADM-03), et dossier parent d'un document dont on exporte le PDF (GEN-05) | `404` ⇒ identifiant faux ou hors du Drive partagé, rendu comme « absent », pas comme une panne |
| `files.get_media` | **Relire le PDF d'un phasage déjà déposé** pour le renvoyer au fournisseur d'IA avec un contexte complémentaire (PHA-05) | Rendu **en un bloc**, contrairement au téléversement : une API d'IA reçoit le document encodé dans le corps de sa requête, et la taille est déjà bornée au dépôt (20 Mio) |
| `files.copy` | **Copier le template** dans le dossier de l'étude ou de l'intervenant — premier geste de la génération (GEN-03) | Copie **côté serveur** : le contenu ne passe ni par le backend ni par PostgreSQL. La copie garde le `mimeType` de sa source, qui désigne ensuite l'API de remplissage |
| `files.export` | **Exporter un document en PDF** (GEN-05, « à la demande ») | Rend des octets, que le client reverse aussitôt en fichier dans le même dossier : Drive n'écrit pas un export dans le Drive. Plafond **imposé par l'API : 10 Mio**. Un fichier non natif Google (PDF importé) répond `403 fileNotExportable` |
| `files.update` | Renommer le dossier d'une étude alignée sur sa transaction (§1.5) ; **mettre un fichier ou le dossier d'une étude supprimée à la corbeille** (`trashed`) | Corbeille et non `files.delete` : voir §3.2 |

**Pas de `files.delete`.** Un brouillon régénéré (GEN-06), la compensation d'une génération
interrompue (NFR-06) et la suppression d'une étude, quand l'administrateur le demande
(`DriveClient.corbeille_dossier_etude`, tout le dossier de l'étude), mettent à la **corbeille**
(`files.update trashed=true`).
`files.delete` — suppression définitive — exige le rôle *organizer* sur le Drive partagé, que le
compte de service n'a délibérément pas (§3.2) ; et une compensation irréversible serait un mauvais
échange. Un fichier à la corbeille sort des listages (`trashed = false`) et reste récupérable
30 jours.

**Appels Docs et Slides émis par `DocsSlidesClient`** — les deux méthodes de chaque API, et rien
d'autre :

| Appel | Usage | Remarque |
|---|---|---|
| `documents.get` (`includeTabsContent=true`) | `lire_entier` : lire un **template** Docs, une fois, pour relever les balises qu'il porte réellement (GEN-04) et, si son texte annonce des marqueurs de rendu, analyser sa structure, tirée de la même réponse (`types_document.examiner_template`) ; relire le texte de la **copie composée** dont un bloc conditionnel retiré (GEN-14) a emporté des balises que le remplacement n'a plus à trouver | **Avant** la copie : le refus de GEN-04 ne doit laisser aucun fichier (NFR-06). Tous les onglets, enfants compris — la portée de `replaceAllText` ; corps, cellules de tableau, sommaire, en-têtes, pieds et notes de bas de page. Aucun masque `fields` : un masque silencieusement incomplet ferait manquer une balise |
| `presentations.get` | Idem pour un template Slides, dont la structure est **toujours** analysée — ses directives sont dans les notes, que le texte relevé ignore | Texte relevé : diapositives seules : formes, cellules de tableau, éléments groupés (récursif). Ni masters, ni layouts, ni **notes du présentateur** — une balise laissée dans une note est un commentaire de rédaction, pas une donnée du document. Asymétrie volontaire : `pageObjectIds` ne faisant que *restreindre*, le remplacement atteint quand même les notes, donc une balise **déclarée** y est remplie (pas de trou) et seule une balise **inconnue du référentiel** y survivrait en clair |
| `documents.batchUpdate` (`replaceAllText`) | Remplacer les balises `{{cle}}` d'un Google Docs copié (GEN-03) | Un **seul** lot pour N balises |
| `presentations.batchUpdate` (`replaceAllText`) | Idem pour un Google Slides | Même corps de requête ; seuls la collection et le nom du paramètre d'identifiant changent |
| `presentations.get` / `documents.get` (`includeTabsContent=true`), **avec masque `fields`** | `lire_structure` : lire une copie avec ses identifiants d'objets, indices, tailles et tableaux, pour la composer (§5.7, génération composée ; `types_document.analyser_structure`). Le **template** n'est pas lu ainsi : sa structure vient du `get` entier de `lire_entier`, le masque ne faisant que restreindre la réponse | Masques `MASQUE_PRESENTATION` / `MASQUE_DOCUMENT` (`integrations/docs_slides_structure.py`) : ni masters, ni layouts, ni la plupart des styles ; groupes, tableaux imbriqués et onglets enfants décrits sur une profondeur fixe, puis demandés entiers. Les **notes du présentateur sont lues** ici (consignes de composition), contrairement à `texte()` |
| `presentations.batchUpdate` / `documents.batchUpdate` (requêtes ci-dessous) | `appliquer` : un lot de requêtes de composition en **un** appel, atomique | Réponses rendues par requête, dans l'ordre (`duplicateObject.objectId`, `replaceAllText.occurrencesChanged` lu par `occurrences_remplacees`…). La composition d'une copie tient en **un** lot (`services/rendus/executeur_docs.py`, `executeur_slides.py`), envoyé **avant** le lot `replaceAllText` des balises ordinaires |

**Requêtes de composition** (`integrations/docs_slides_requetes.py`, constructeurs purs ; noms et
champs vérifiés contre la référence le 2026-10-19) :

| API | Requête | Constructeur | Usage (§5.7) |
|---|---|---|---|
| Slides | `duplicateObject` (`objectIds` imposés : 5 à 50 caractères, `[A-Za-z0-9_]` puis aussi `-` et `:`) | `dupliquer_objet` | Diapositive répétée, diapositive de suite, page de grille, carte « option », jalon (GEN-10 à GEN-13) |
| Slides | `deleteObject` | `supprimer_objet` | Variante ou carte inutilisée, zone, bloc conditionnel (GEN-10, GEN-11, GEN-14) |
| Slides | `insertTableRows` (**20 lignes au plus** par requête), `deleteTableRow` | `inserer_lignes_tableau`, `supprimer_ligne_tableau` | Tableau à lignes répétées, échéancier (GEN-10, GEN-13) |
| Slides | `insertTableColumns` (**20 colonnes au plus** par requête, style de la colonne de référence), `deleteTableColumn` | `inserer_colonnes_tableau`, `supprimer_colonne_tableau` | Colonnes de temps de l'échéancier (GEN-13) |
| Slides | `updateTableColumnProperties` (`columnWidth`, **32 pt au moins**) | `regler_largeur_colonnes` | Colonnes de temps de même largeur, qui remplissent la zone (GEN-13) |
| Slides | `updateTableRowProperties` (`minRowHeight`) | `regler_hauteur_min_lignes` | Lignes étirées pour remplir la zone (GEN-10) |
| Slides | `updateTableCellProperties` (`tableCellBackgroundFill.solidFill.color`) | `colorer_cellules` | Barres de l'échéancier (GEN-13) |
| Slides | `updateTextStyle` (`fontSize`, `textRange` `ALL` / `FIXED_RANGE` / `FROM_START_INDEX` ; `cellLocation` obligatoire pour un tableau) | `changer_taille_texte` | Texte ajusté à son cadre (GEN-12) |
| Slides | `replaceAllText` limité par `pageObjectIds` | `remplacer_tout_texte` | Balises d'élément d'une diapositive dupliquée (GEN-12), « (1/2) » d'une diapositive de suite ; sans restriction : numéros du sommaire (GEN-15) |
| Slides | `updatePageElementTransform` (`ABSOLUTE` / `RELATIVE`) | `transformer_element` | Position des cartes « option » et des jalons (`RELATIVE`, translation pure) (GEN-11, GEN-13) |
| Slides | `updatePageElementsZOrder` (`BRING_TO_FRONT` ; éléments d'une même page, hors groupe) | `mettre_au_premier_plan` | Jalons posés devant le tableau (GEN-13) |
| Slides | `insertText`, `deleteText` | `inserer_texte`, `supprimer_texte` | Remplir une cellule d'une ligne insérée, qui naît vide (GEN-10) ; balises d'une carte remplacées en place, en-tête de l'échéancier (GEN-11, GEN-13) |
| Docs | `insertTableRow` (**une** ligne ; tableau désigné par l'indice de son début), `deleteTableRow` | `inserer_ligne_tableau_docs`, `supprimer_ligne_tableau_docs` | Tableau des livrables d'un PVF (GEN-10) |
| Docs | `pinTableHeaderRows` (`pinnedHeaderRowsCount`) | `epingler_entete_tableau_docs` | En-tête répété en haut de chaque page (GEN-10) |
| Docs | `deleteContentRange` | `supprimer_intervalle_docs` | Paragraphe conditionnel (GEN-14) |
| Docs | `insertText` | `inserer_texte_docs` | Remplir une ligne insérée (GEN-10) |

Pièges relevés dans la référence, à connaître avant d'écrire un rendu :

- Slides insère **des** lignes (`insertTableRows`) dans un tableau désigné par son **identifiant** ;
  Docs en insère **une** (`insertTableRow`) dans un tableau désigné par l'**indice de son début**.
  Les deux naissent **vides** : on les remplit par `insertText`. Dans Docs, le contenu de la
  première cellule commence à « début du tableau + 3 » (un caractère pour le tableau, un pour la
  ligne, un pour la cellule), et toute insertion **décale** les indices de ce qui suit ;
- Docs `deleteContentRange` refuse (`400`) le dernier retour à la ligne d'un segment ou d'une
  cellule, **une partie** de tableau, et « the newline before a table » sans le tableau : un
  paragraphe conditionnel placé juste avant un tableau ne se supprime pas d'un bloc ;
- Docs : sans `tabId`, une requête vise le **premier** onglet ;
- `updateTableRowStyle.tableHeader` n'est documenté que comme un état ; l'en-tête répété passe
  par `pinTableHeaderRows` ;
- **composer un Google Docs en un seul lot** (`executeur_docs`) : toutes les positions viennent
  d'une seule lecture de la copie, et les opérations sont émises **de la fin du document vers
  son début** — chacune ne touche que sa position et ce qui la suit. Seules les cellules des
  lignes insérées dépendent d'une requête du même lot : une ligne vide de `C` cellules occupe
  `1 + 2C` indices, et le contenu de sa cellule `k` commence à `début de ligne + 2 + 2k`. Une
  balise de bloc qui précède un tableau, ou qui clôt le corps, perd son texte mais garde son
  retour à la ligne (un paragraphe vide reste) ;
- **à constater sur un vrai template** : le style (police, gras) du texte inséré dans une ligne
  produite par `insertTableRow` sous la ligne modèle. La référence ne dit pas ce qu'une ligne
  insérée hérite de sa ligne de référence ;
- **composer un Google Slides en un seul lot** (`executeur_slides`) : `duplicateObject` place la
  copie **juste après** l'original, d'où des copies créées de la dernière à la première ; leurs
  identifiants (diapositive, tableau, cadres de texte) sont **imposés** par `objectIds` pour que
  la suite du lot les vise sans attendre de réponse. Ce qui doit valoir pour toutes les copies
  se fait sur le modèle **avant** de le dupliquer : directives retirées des notes par
  `deleteText` sur `speakerNotesObjectId` — jamais par un `replaceAllText` limité à une page de
  notes, que l'API refuse —, zone et groupes conditionnels faux supprimés. Les balises d'élément
  d'une diapositive répétée se remplissent par `replaceAllText` limité à la page de **chaque**
  copie ; un `occurrencesChanged` nul y refuse la génération (balise coupée par la mise en forme) ;
- **grille de cartes** : plusieurs cartes d'une même page portent les mêmes balises, qu'aucun
  `replaceAllText` ne distingue (sa seule restriction est la page). Chaque balise d'une carte se
  remplace donc **en place**, aux indices lus dans la copie, de la dernière à la première : le
  texte est inséré **après la première accolade** de la balise, puis la balise est retirée de part
  et d'autre (trois requêtes). La référence dit que le texte inséré prend le style de son voisin
  (« generally preserving the styling of neighboring text ») : inséré dans la balise, il prend
  celui de la balise, qu'on retienne le fragment qui le précède ou celui où il tombe. La carte
  d'un élément optionnel est une copie de la carte « option » (`duplicateObject` d'un groupe, ses
  enfants aux identifiants imposés), décalée par une translation `RELATIVE` de la différence des
  deux positions ;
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
  identifiants imposés ; le coût d'une génération se compte en appels (copie, lecture
  structurée, lot de composition, relecture du texte si un retrait a eu lieu, lot de
  remplacement), pas en requêtes ;
- **à constater sur un vrai Slides** (§7 n° 20) : que `objectIds` impose bien l'identifiant des
  éléments d'une diapositive dupliquée, pas seulement le sien, et des enfants d'un groupe
  dupliqué ; que la hauteur rendue d'une ligne suive la `minRowHeight` posée (le contenu peut
  l'étirer) ; les marges internes d'une zone de texte (0,1 pouce supposé par côté,
  `MARGE_INTERNE_PT`) ; qu'une taille de police héritée du thème soit absente de
  `textRun.style` (le cadre n'est alors pas ajusté) ; le texte des notes lu comme celui de la
  seule forme `speakerNotesObjectId` ; le style du texte inséré dans une balise de carte ; la
  largeur minimale d'une colonne (32 pt supposés) ; qu'un groupe se déplace d'une translation
  `RELATIVE` de ses enfants compris ; le style des colonnes insérées ;
- un lot reste atomique, quel qu'en soit le contenu : une requête invalide fait échouer le lot
  entier. Une composition en **plusieurs** lots, elle, ne l'est pas : un échec au deuxième laisse
  la copie à moitié composée, et c'est la copie entière qui doit partir à la corbeille (NFR-06,
  GEN-09).

Ce que la référence des deux API garantit réellement, vérifié le 2026-09-26 — c'est ce qui justifie
le lot unique, l'économie d'appels n'en étant que le bénéfice visible :

- « Each request is validated before being applied. If any request is not valid, then the entire
  request will fail and nothing will be applied. » ;
- « The updates in your request are guaranteed to be applied together atomically. » — les N
  remplacements sont **une seule** transaction côté Google : jamais de document à moitié rempli ;
- portée : sans `tabsCriteria` (Docs) ni `pageObjectIds` (Slides), le remplacement couvre **tous
  les onglets** / **toutes les diapositives**. `matchCase` est posé à `true` : `{{Client}}` et
  `{{client}}` sont deux balises ;
- portée, précisément : `tabsCriteria` omis (Docs) → « When omitted, the replacement applies to all
  tabs » ; `pageObjectIds` omis (Slides) → « If non-empty, limits the matches to page elements only
  on the given pages », donc aucune restriction de page, et le critère cherche « text in a shape »
  et « in the shape or table » (formes **et** tableaux) ;
- les réponses arrivent **dans l'ordre des requêtes** et portent `occurrencesChanged` : le client
  le rend par texte cherché. **`0` occurrence n'est pas une erreur** — c'est une balise déclarée au
  référentiel (§8.3) que le template ne contient pas, et l'appel réussit.

Ce que les deux références **ne** disent pas, et qu'on ne promet donc pas : le sort d'une balise
coupée en deux fragments de mise en forme dans le template (une lettre passée en gras). Cela se
constate sur un vrai template, pas dans un test. En revanche, la **lecture** compense ce découpage :
`texte()` recolle les `textRun` d'un même paragraphe avant de rendre le texte, donc une balise
fragmentée est bien **relevée** ; si elle n'était pas remplacée, son `occurrencesChanged` nul le
dirait.

**Où vit la convention `{{cle}}`** : dans `services/resolution_balises.py` (`marqueur`,
`MOTIF_BALISE`, `cles_du_texte`), qui en a besoin de toute façon pour relever les balises réellement
présentes dans un document copié. `DocsSlidesClient.remplacer_balises` reçoit un dictionnaire
**texte cherché → texte de remplacement** — exactement ce que rend `ResolutionBalises.remplacements()`
— et ne connaît donc pas les accolades. Une couche d'intégration transporte, elle n'interprète pas ;
et une convention rendue à deux endroits finit par diverger.

Enfin, une balise **sans valeur** n'est pas l'affaire de ce client : GEN-04 refuse de générer
plutôt que de produire un document à trous, et ce refus se décide **avant** la copie du template,
là où la provenance de la donnée manquante est connue.

### 3.2 Moindre privilège (INT-05, NFR-03)

La vraie frontière de privilège n'est pas le scope OAuth, c'est **le périmètre d'accès du compte de
service** : il est membre du **seul** Drive partagé « ETIC Docs » et d'aucune autre ressource
Google. Aucune délégation à l'échelle du domaine (*domain-wide delegation*) n'est nécessaire ni
demandée — un compte de service avec délégation pourrait usurper n'importe quel utilisateur du
domaine, ce qui est sans commune mesure avec le besoin.

| Point | Décision |
|---|---|
| Rôle sur le Drive partagé | Le **minimum permettant de créer des dossiers et de téléverser** dans `Etudes/`, de **lire** `Templates/`, et — pour la génération — de **copier**, **modifier** et **mettre à la corbeille** un fichier. **À CONFIRMER** au paramétrage : « Gestionnaire de contenu » suffit *a priori* ; « Gestionnaire » (qui peut modifier les membres du Drive) est à éviter. C'est cette borne qui a fixé la corbeille plutôt que `files.delete` (§3.1), lequel exige *organizer*, c'est-à-dire « Gestionnaire ». |
| Scope OAuth | **Décidé : `https://www.googleapis.com/auth/drive`** (`backend/app/integrations/drive.py`). `drive.file`, plus restrictif, ne donne accès qu'aux fichiers créés ou ouverts par l'application : il ne couvre pas la lecture des templates **déposés par un humain** dans `ETIC Docs/Templates`, dont ADM-03 a besoin — ce besoin est confirmé par le référentiel des types, qui associe un `template_drive_file_id` choisi parmi ces fichiers. Google n'offre aucun scope limité à un Drive partagé : le privilège est borné par l'**appartenance au seul Drive « ETIC Docs »**, et par l'absence de délégation à l'échelle du domaine. C'est cette configuration que documente INT-05. |
| Scopes de la génération (Docs et Slides) | **Décidé : aucun scope supplémentaire.** `documents.batchUpdate` et `presentations.batchUpdate` acceptent tous deux `https://www.googleapis.com/auth/drive`, déjà demandé. La génération composée (§5.7) n'y change rien : un scope s'accorde **par méthode**, pas par sorte de requête, et ses requêtes (`duplicateObject`, `insertTableRows`, `deleteObject`…) passent par ces deux mêmes `batchUpdate` ; sa lecture, par les deux mêmes `get`. Ajouter `auth/documents` et `auth/presentations` n'aurait **rien restreint** : ces scopes s'**ajoutent**, ils ne remplacent pas celui du Drive, dont la génération a besoin de bout en bout (copier, exporter, téléverser). Le moindre privilège commandait donc de n'en demander aucun. `SCOPES_DOCS_SLIDES == SCOPES_DRIVE`, et un test le fige. |
| API à activer dans le projet Google Cloud | **API Google Docs** et **API Google Slides**, en plus de l'API Drive. Ce n'est **pas** une affaire de scope : une API non activée répond `403 accessNotConfigured` même avec le bon scope — traduit en `502 service=drive` lisible, mais dont la cause est une case à cocher dans la console. **Action de paramétrage** avant la première génération. |

### 3.3 Quotas et résilience (risque 14.3)

- Les quotas de l'API Drive sont **par projet Google Cloud** et se relèvent dans la console
  (IAM & Admin → Quotas). Ils ne sont **pas recopiés ici** : une valeur recopiée devient fausse
  sans prévenir. À relever au paramétrage et à surveiller.
- **Minimiser les appels** : les listages de l'explorateur (ADM-01) et de la carte sont servis
  **depuis PostgreSQL** (INT-04), jamais en interrogeant le Drive. Le Drive n'est appelé que pour
  téléverser, créer un dossier ou produire un lien.
- **Retries** : la politique commune (§0) s'applique ; Google renvoie `403` avec des raisons de type
  quota (`userRateLimitExceeded`, `rateLimitExceeded`) qui, contrairement à un 403 de permission,
  **doivent** être retentées avec backoff. Le client distingue les deux — un 403 de permission
  retenté trois fois reste un 403 de permission. Ces rejeux sont ceux de `googleapiclient`
  (`num_retries`), et ils ne valent **que pour les appels idempotents** : lectures, création de
  dossier, corbeille, téléversement.
- **Trois appels ne sont jamais rejoués** (`num_retries=0`) :
  - `files.copy` (audit V1, G-10) : un rejeu après une copie réussie en ferait une seconde ;
  - **`batchUpdate`** (décidé le 2026-10-21, audit des intégrations M2) : `googleapiclient`
    rejoue aussi après un délai dépassé ou un `5xx`, quand Google a pu appliquer le lot. Rejoué,
    un lot de composition Slides échoue en `400` (identifiants déjà pris), un lot Docs insère ou
    supprime une seconde fois à des indices décalés, et un remplacement rend
    `occurrencesChanged = 0`, donc un faux `409 balise_non_remplacee`. L'autre voie, rendre le
    rejeu sûr par `writeControl.requiredRevisionId`, coûterait une lecture de plus par lot et un
    rejeu à interpréter (`400` de révision : appliqué ou non ?), pour un gain qu'un utilisateur
    obtient en relançant ; elle n'est pas retenue. Un lot en échec fait échouer la génération,
    compensée (copie à la corbeille, NFR-06) ;
  - `files.export` : il ne modifie rien, mais trois exports à 40 s dépasseraient les 90 s de la
    carte. Un export en échec se relance.
- **Délais par sorte d'appel** (NFR-07). `httplib2` fixe le délai d'une connexion à son
  ouverture : chaque délai a son service, par thread (`ClientGoogle._service_du_thread`).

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
  restent à **mesurer en recette** (§7, point 22), et les défauts à ajuster d'après elles.
  **Aucune échéance ne borne la chaîne entière** : des lectures rejouées jusqu'au bout et des
  appels lourds tous bloqués dépassent les 90 s ; la carte abandonne alors, et le serveur
  termine (document créé, ou copie compensée) sans que l'utilisateur le voie — dette connue.
- **Copie incertaine** : une copie dont l'appel échoue par délai dépassé, erreur réseau ou
  `5xx` a pu être faite par Google, sans que l'appelant en ait l'identifiant. Chaque copie porte
  une marque aléatoire, propriété privée de l'application (`appProperties.eticdocs_copie`) ;
  `DriveClient.copier` la cherche dans le dossier cible (`appProperties has { key=… and
  value=… }`, trois recherches à 0, 2 et 7 s) et met ce qu'il trouve à la corbeille, avant de
  relever l'erreur d'origine. La marque, et non le nom : le brouillon qu'une régénération
  remplace porte le même nom, dans le même dossier, et reste le document de l'étude tant que la
  nouvelle copie n'est pas référencée. Introuvable, ou recherche en panne : un avertissement
  donne le dossier et la marque pour une reprise à la main (`copie peut-être orpheline`), sans le
  nom du fichier (NFR-05). Une copie que Google achève après la dernière recherche reste
  orpheline : le cas est journalisé, pas résolu.
- **Exécuteur réservé** : les appels Google passent par un `ThreadPoolExecutor` de
  `TAILLE_EXECUTEUR_GOOGLE` (8) threads, et non par l'exécuteur par défaut de la boucle, qui
  sert aussi la résolution DNS des clients httpx (HubSpot, ETIC Members) : des appels Google
  lents ne retardent plus les autres intégrations. Au-delà de 8 appels simultanés, les suivants
  attendent leur tour, attente que leur délai ne compte pas.
- **Dette connue — attentes de rejeu** : `googleapiclient` attend au plus 2 s puis 4 s entre
  deux tentatives, alors que les quotas Docs et Slides se comptent par minute et par
  utilisateur (le compte de service en est un seul, pour toute l'association). Un vrai `429` de
  quota ne se lève pas en 6 s ; l'attendre ne tiendrait pas dans les 90 s de la carte. Hors
  d'atteinte au volume actuel (deux écritures par génération) : à reprendre si les quotas se
  rapprochent, par un rejeu manuel du seul `429` des lots (refusé avant traitement, donc sûr).
- **Appels sur Drive partagé** : les requêtes Drive doivent porter les paramètres de prise en charge
  des Drives partagés (`supportsAllDrives`, `includeItemsFromAllDrives`) ; sans eux, l'API se
  comporte comme si le contenu n'existait pas — panne silencieuse et déroutante.
- **Ce qu'une génération coûte** (`services/generation/`, GEN-03), une fois les dossiers en
  cache mémoire : `files.get` sur le template, **un** `documents.get`/`presentations.get` pour
  relever ses balises et, s'il porte des marqueurs, analyser sa structure (`lire_entier`, sans
  masque : texte et structure tirés de la même réponse), `files.copy`, puis **un seul** `batchUpdate` — quatre appels, quel que soit le nombre de
  balises. Une régénération y ajoute un `files.update` (corbeille de l'ancien fichier, et un second
  pour son PDF s'il en avait un, lancés ensemble après le `commit`) ; un export PDF coûte `files.export` + `files.create`, plus un
  `files.update` si un PDF précédent doit partir à la corbeille, et un `files.get` quand le dossier
  n'est pas fourni. Un aperçu (GEN-04) s'arrête aux deux premiers : **aucune copie** n'est faite
  avant que la génération ne soit décidée. L'enregistrement d'une fenêtre de la génération — la
  correction (GEN-17), l'acompte (GEN-18) — rend l'aperçu recalculé au même prix : une seule
  resynchronisation, donc **une** lecture de la transaction et **une** des contacts associés dans
  HubSpot, le client et la ligne écrite étant repris par l'aperçu (épinglé par
  `test_gen17_la_correction_ne_resynchronise_qu_une_fois` et
  `test_gen18_l_enregistrement_ne_resynchronise_qu_une_fois`). Le premier appel d'un processus paie en plus la
  résolution des dossiers de l'arborescence (un `files.list`, et un `files.create` par niveau
  absent), mise en cache ensuite. Une génération **composée** (§5.7) coûte en plus une lecture
  structurée de la copie, **un** `batchUpdate` de composition — Docs comme Slides, grille et
  échéancier paginés compris : les identifiants imposés évitent d'attendre une réponse — et une
  relecture du texte quand un retrait (bloc, diapositive, variante, carte) a pu emporter des
  balises : le nombre de lots, et non le nombre de requêtes, fait le coût (NFR-10).
- **Analyse des templates en cache** (`services/types_document.examiner_template`) : le
  `files.get` du template demande aussi sa `version` — monotone, changée par toute modification
  du fichier selon la référence Drive v3 ; ni `modifiedTime`, réinscriptible par un client, ni
  `headRevisionId`, absent des fichiers Google natifs. Balises, rendus et constats tirés du
  `documents.get`/`presentations.get` sont gardés **par processus** sous la clé
  `file_id|version|type MIME|cible` (`TTL_CACHE_TEMPLATES_SECONDES` = 5 min,
  `TAILLE_CACHE_TEMPLATES` = 64 entrées). Un template inchangé ne coûte donc que son `files.get`
  : un aperçu repris (choix du type, désignation, acompte, correction) passe de deux appels à
  **un**, et la génération qui le suit de quatre à **trois**. Un template modifié change de
  version et est relu dès l'examen suivant ; un processus redémarré, ou une entrée expirée, relit
  aussi. La **copie** n'est jamais en cache : sa lecture structurée a lieu à chaque génération
  composée (épinglé par `test_gen04_un_second_apercu_ne_relit_pas_un_template_inchange`,
  `test_gen04_un_template_modifie_est_relu_des_l_apercu_suivant` et
  `test_gen10_la_copie_est_toujours_relue_meme_quand_le_template_est_en_cache`).
- **Ordre des gestes, et ce qu'il garantit** (NFR-06) : la copie du template est le **premier**
  geste irréversible, et tout échec postérieur la met à la corbeille. La corbeille du fichier
  **remplacé** (GEN-06) et celle du **PDF précédent** (GEN-05) viennent, elles, *après* le `commit`
  de la nouvelle référence : tant qu'elle n'est pas validée, l'ancien fichier est le seul que le
  document possède. Un `commit` refusé ne laisse donc rien du tout ; une corbeille refusée après le
  `commit` laisse un fichier non référencé dans le dossier de l'étude, journalisé avec son
  identifiant — l'action, elle, a bien eu lieu, et la faire échouer produirait une copie de plus.

---

## 4. Signature électronique — LiveConsent

**Lot 3** (cahier §3.4, §6.4), premier volet : l'envoi en signature. Le **client** est livré et
testé sur l'API simulée (`respx`, d'après la documentation `https://liveconsent.readme.io/`) ; le
service (`services/signature/`), les routes, le rappel et le balayage sont livrés et testés sur le
fournisseur factice ; l'interface de la carte et de l'admin est en cours. Aucun appel au service
réel n'a encore été fait : les constats sont au §7 (n° 23).

### 4.1 Dispositif (INT-06)

| Élément | Rôle |
|---|---|
| `integrations/signature/base.py` | `FournisseurSignature` — Protocol **neutre** : `envoyer`, `retrouver`, `statut`, `annuler`, `relancer`, `telecharger_signe` —, `StatutSignature`, `StatutSignataire`, `ROLES_SIGNATAIRE`, `SignataireSignature` (rôle métier, ordre, emplacements), `SuiviSignataire` (rôle `None` si le fournisseur n'en rend pas un connu), `DossierSignature.expire_le` (échéance de la demande) |
| `integrations/signature/liveconsent.py` | `FournisseurSignatureLiveConsent` — seul module qui parle à LiveConsent |
| `integrations/signature/factice.py` | Double **sans réseau**, celui du développement et des tests |
| `integrations/signature/__init__.py` | `fournisseur_signature()` : choisit l'un ou l'autre selon `SIGNATURE_FOURNISSEUR` |
| `services/statuts_document.py` | Machine à états `brouillon` → `envoye` → `signe` (DATA-03), valeurs stockées en ASCII sans accent |

Le domaine ne connaît que l'interface neutre : changer de prestataire reste l'affaire d'une
classe (risque 14.6). Configuration : `SIGNATURE_FOURNISSEUR` (`liveconsent` ; `aucun`, défaut
hors dev, désactive l'envoi ; le double `factice`, défaut en dev, est refusé ailleurs au
démarrage), `LIVECONSENT_API_BASE`, `LIVECONSENT_USERNAME`,
`LIVECONSENT_DEVELOPER_KEY`, `LIVECONSENT_SECRET_KEY` (`EXPLOITATION.md` §1, `.env.example`).

### 4.2 Authentification

`POST {LIVECONSENT_API_BASE}/account/auth/api-secret-key`, corps `{username, developer_key,
secret_key}` → `{authorization_token, expires_at}` (ISO 8601). Chaque appel porte ensuite deux
**en-têtes**, `developer_key` et `authorization_token`.

- Le jeton vaut **1 heure**. Il est gardé en mémoire du processus (jamais en base), partagé par les
  instances, sous un verrou asyncio : des appels simultanés ne déclenchent qu'une authentification.
- Renouvelé **4 minutes** avant `expires_at` : LiveConsent rend le **même** jeton tant qu'il lui
  reste plus de 5 minutes, et recommande de se réauthentifier environ 4 minutes avant l'échéance.
- Un `401` sur un appel jette le jeton et rejoue l'appel **une** fois avec un jeton neuf — sûr même
  pour une création, un `401` n'ayant rien consommé.
- Un `403` à l'authentification est un refus d'adresse IP pour la clé : code `acces_refuse`,
  message qui dit de faire autoriser l'IP du VPS par le support LiveConsent.

### 4.3 Opérations

| Opération | Appel LiveConsent | Rejeu |
|---|---|---|
| `envoyer` | `POST /createrequest` — `request` : `request_name`, `signatures_order=true`, `unique_submit_id` (référence du dossier côté ETIC Docs), `request_callback_url` (HTTPS, 240 caractères au plus), `request_custom` (id du document) ; `documents` : un PDF en `base64` ; `recipients` : `firstname`, `lastname`, `email`, `phone` s'il est connu, `code_delivery=email`, `recipient_unique_id` = **rôle métier** (`president`, `signataire`, `intervenant` — jamais l'e-mail), `order` ; `signatures` : une par emplacement, `signature_page_number`, `coordinates_type=pdf`, `signature_position` `"x,y"` en points arrondis → `201 {request_id}` | **jamais** : une création est facturée |
| `retrouver` | `GET /request/status`, en-têtes `request_id` = référence du dossier et `request_id_type=unique_submit_id` → `request_id`, puis `statut()` ; `404` → absente (`None`) ; toute autre défaillance lève — l'absence n'est jamais présumée | oui (lectures) |
| `statut` | `GET /request/status` et `GET /request/recipientsstatus`, lancés ensemble, identifiant en en-tête `request_id` | oui (lectures) |
| `annuler` | `POST /request/abandon` `{request_id, send_notification: true}` — le motif reste chez ETIC Docs. Succès HTTP = abandon fait ; l'état rendu est relu par `statut()` (la réponse n'est pas tenue de porter `request_status`), ou vaut `annule` si la relecture échoue | jamais |
| `relancer` | `POST /request/addextratime` `{request_id, send_notification: true}` : prolonge la demande et renotifie les signataires. Succès HTTP = prolongation faite ; `expire_date`, si la réponse le porte, devient `expire_le` ; état relu par `statut()` | jamais : chaque appel renvoie un e-mail |
| `telecharger_signe` | `GET /request/documents`, en-têtes `request_id`, `download_type=base64` → `archive_content` (zip en base64) : le **seul** PDF de l'archive est extrait par blocs, 50 Mo au plus | oui |
| `telecharger_certificat` (hors Protocol) | `GET /request/certificates`, mêmes en-têtes, `language=fr` → certificat de preuve, extrait de même | oui |

Délai des appels qui transportent un PDF (création, archives) : 30 s ; les autres gardent
`EXTERNAL_TIMEOUT_SECONDS`. Tous sont bornés par le budget de rejeu des appels interactifs.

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

`request_status_date` devient `DossierSignature.horodatage` (pour `3`, la date de la dernière
signature). Un statut inconnu est une `IntegrationError` `invalid_response`, jamais un statut
deviné. Le suivi par signataire (`SuiviSignataire`) garde l'ordre, le rôle, le statut et la date,
**jamais l'e-mail** que LiveConsent renvoie (MET-18) ; l'ordre est le rang dans la réponse, qui ne
porte pas de champ `order` (§7 n° 23). Le rôle est le `recipient_unique_id` s'il est l'un des
rôles métier, sinon `None` : le service le rattache alors, par l'ordre, au rôle enregistré à
l'envoi (`services/signature/suivi.normaliser`), ou écarte le signataire du suivi — jamais un
rôle inventé en base.

### 4.5 Rappel (callback) et sa sécurité

LiveConsent appelle `request_callback_url` en **GET** à chaque événement, avec `requestId`,
`status`, `recipientEmail`, `eventDate`… en query string, et attend la réponse exacte `OK`. Sans
elle, il réessaie après 5, 15, 30, 60 puis 90 minutes, puis abandonne ce rappel **et les suivants**
de la demande. Le rappel **n'est ni signé ni authentifié** (seule une restriction par IP est
proposée). D'où deux règles :

- **Jeton dans l'URL** : chaque dossier a sa propre adresse de rappel,
  `{ADMIN_BASE_URL}/api/v1/signature/retour/{jeton}` — l'API est servie sous le domaine de l'admin
  (`EXPLOITATION.md` §1, routage `/api`) —, avec un jeton aléatoire (`secrets.token_urlsafe(32)`,
  43 caractères) dont seule l'**empreinte SHA-256** est stockée
  (`dossiers_signature.jeton_retour_empreinte`). Un jeton inconnu est ignoré.
- **Relecture du statut** : le contenu du rappel n'est jamais cru. Il ne sert que de signal : le
  service relit l'état par `statut()` (`GET /request/status`), qui seul fait foi. Un rappel forgé
  avec un jeton valide ne peut donc que déclencher une relecture.

La route (`api/v1/signature.py`) répond `OK` en `text/plain` **tout de suite et quel que soit le
jeton**, puis traite en tâche de fond (`BackgroundTasks` → `services/signature/suivi.py::
traiter_rappel` → `appliquer_statut`) : un rappel n'attend ni le prestataire ni le Drive, et la
réponse ne dit pas si un jeton existe. Débit limité (`core/limitation_debit.py::REGLES_DEBIT`) :
30 par minute et par IP ; 120 au total, mais **pour les jetons connus seuls** — un jeton inconnu
est décompté à part, 5 par minute et par IP, et ne consomme rien du global : une rafale de
jetons au hasard, même depuis plusieurs IP, ne fait pas refuser les vrais rappels.

**Balayage de secours** (`suivi.boucle_balayage`) : une tâche asyncio lancée par
`main.py::lifespan` relit toutes les `SIGNATURE_BALAYAGE_MINUTES` (60 par défaut) chaque dossier
ouvert du fournisseur câblé, par le même `appliquer_statut`. Elle rattrape un rappel perdu ou
abandonné par LiveConsent, et un dépôt Drive en panne (le dossier reste ouvert jusqu'au dépôt
réussi). Annulée à l'arrêt ; absente quand la signature est désactivée (`aucun`) et dans la suite
de tests (`0`). Le service tourne en un seul processus (Dockerfile) : une seule boucle. Un rappel
et le balayage simultanés ne closent le dossier qu'une fois — clôture par `UPDATE` conditionnel
sur `statut = 'envoye'` ; le perdant met à la corbeille les fichiers qu'il a déposés.

**Envoi au sort incertain** (`services/signature/envoi.py`) : la création échoue sans refus net
(délai dépassé, erreur réseau, `5xx`) — la demande a pu être créée, et facturée. Le service la
cherche par sa référence (`retrouver`, l'`id` du dossier passé en `unique_submit_id`) : trouvée,
l'envoi se termine normalement ; absente, le dossier est supprimé ; recherche en échec, le
dossier reste ouvert sans identifiant externe, et l'utilisateur lit un `502` qui lui dit de ne
pas renvoyer. Un refus net (`4xx`, dont `credits_insuffisants`) supprime le dossier sans
recherche. **Envoi interrompu** : un dossier ouvert resté sans identifiant au-delà de 10 minutes
(arrêt du service pendant l'envoi, recherche en échec, compensation ratée) est repris par le
balayage, par la même recherche — trouvé, il est rattaché (document `envoye`, audit système
`document.signature_envoi` marqué `repris`) puis suivi ; absent, il est clos `annule`, motif
« Envoi interrompu », document au brouillon, audit système. L'annulation d'un tel dossier fait
de même, plutôt qu'un `409` sans fin. **Prestataire changé** (`SIGNATURE_FOURNISSEUR` modifié
avec des dossiers ouverts) : la relance d'un dossier de l'ancien prestataire est refusée
(`409 fournisseur_change`) ; son annulation le clôt localement, sans appel, et rend le document
au brouillon — la demande reste à vérifier chez l'ancien prestataire.

**Issue appliquée** (`appliquer_statut`) : dossier encore ouvert → suivi par signataire mis à
jour s'il a changé ; `signe` → PDF signé (`telecharger_signe`) et certificat (`telecharger_certificat`,
propre à LiveConsent : aucun échec, au téléchargement ou au dépôt, n'empêche la clôture — il est
journalisé), téléchargés ensemble puis déposés
ensemble dans le dossier Drive du document sous
`<nom> - signé.pdf` et `<nom> - certificat.pdf`, puis document `envoye → signe` daté de la
dernière signature (§4.7), audit `document.signature_signe` (acteur système) ; `refuse`,
`expire`, `annule` → document `envoye → brouillon`, `motif_fin` rédigé, audit
`document.signature_echec`.

### 4.6 Erreurs, journalisation

Toute défaillance est une `IntegrationError(service="signature")` (`SERVICE_SIGNATURE`),
traduite au bord en `502` (NFR-06), sauf deux que le service d'envoi traduit en `409` métier :
`credits_insuffisants` (`details.raison`, message du client) et `statut_incompatible` sur une
annulation ou une relance (`409 signature_terminee`, après application de l'issue relue). Une
création au sort incertain n'est rendue en erreur qu'après la recherche par référence (§4.5).
Codes propres à la signature :

| Code | Cause |
|---|---|
| `credits_insuffisants` | `412` à la création : crédits épuisés — message explicite, rien n'est créé |
| `statut_incompatible` | `412` à l'abandon ou à la prolongation : la demande n'est plus en cours (le fournisseur factice rend le même code) |
| `acces_refuse` | `403` à l'authentification : IP non autorisée pour la clé |
| `configuration_absente` | identifiants `LIVECONSENT_*` absents (dev), aucun appel |
| `invalid_request` | demande refusée avant tout appel : aucun signataire, rôle en double, document non PDF, rappel non HTTPS ou trop long |
| `invalid_response` | réponse hors contrat : statut inconnu, archive illisible, zéro ou plusieurs PDF, PDF trop volumineux |

**Jamais journalisés** : corps de requête ou de réponse, PDF, e-mails, jeton, clés. Les journaux ne
portent que méthode, chemin, statut et code (`appeler_json`) ; l'identifiant de la demande voyage
en en-tête, pas dans le chemin.

### 4.7 Date de signature

Cahier §15.16 : `documents.signe_le` est aujourd'hui **présumée** — date du passage à `signe` ou
de l'import déjà signé (`services/statuts_document.py::signe_le`, `DATABASE.md` §4.5) —, et c'est
elle qu'impriment les avenants (`avenant.date_origine`). Un document signé par LiveConsent la
reçoit de `DossierSignature.horodatage` (date de la dernière signature) à la place de cette
présomption, dans le même `UPDATE` que le statut. Les documents signés avant restent datés par
présomption.

---

## 5. Pennylane

**Non intégré, et ce n'est pas un oubli** (§6.5). La comptabilité et la **génération des factures**
sont gérées par Pennylane, qui dispose de sa propre extension HubSpot.

- **ETIC Docs ne génère aucune facture** et **n'appelle pas l'API Pennylane.** Aucun endpoint,
  aucun écran de génération de facture, aucune variable d'environnement Pennylane.
- ETIC Docs se limite au **référencement et à la visualisation** des documents de trésorerie
  (FA / FI / FS) rattachés à une étude, **comme tout autre document** (INT-07) : import manuel
  (ADM-02), stockage Drive (INT-03), affichage dans l'explorateur (ADM-01) et dans la section
  « Gestion trésorerie » de la carte (HUB-02), avec son lien Drive.

Le jour où une synchronisation Pennylane serait souhaitée, c'est une **décision de cahier des
charges**, pas une évolution technique : elle passe par `CAHIER_DES_CHARGES.md` avant d'arriver ici.

---

## 6. Anthropic (Claude) — Lot 2

**Livré** (2026-09-24) : `backend/app/integrations/ia/`. Dépendance `anthropic>=2.3,<3` et `httpx2`
(`backend/pyproject.toml`) ; le SDK 2.x parle la version d'API `2026-10-21` et envoie la clé en
`Authorization: Bearer` (plus en `x-api-key`). Le SDK embarque son propre client HTTP, **`httpx2`**, distinct du
`httpx` 0.28 des autres intégrations ; les deux paquets coexistent, aucun code n'est partagé — et
le filet `respx` de la suite de tests, qui intercepte `httpx`, **ne voit pas** le trafic du SDK
(la simulation se fait au niveau du client du SDK, `ARCHITECTURE.md` §6).

### 6.1 Usage et abstraction (INT-08)

L'analyse du phasage technique (cahier §5.6) : extraction structurée d'un PDF, conforme à un
schéma imposé, avec **déclaration des manques plutôt qu'inférence** (PHA-02).

Le backend ne connaît que l'interface neutre de `integrations/ia/base.py` — entrée : PDF, schéma
attendu, contextes complémentaires éventuels — dès le premier appel quand le dépôt en porte
(PHA-01, 2026-10-28) — et résultat précédent éventuel ; sortie : résultat conforme au
schéma et liste des manques. Deux implémentations : `claude.py` (réelle) et `factice.py` (double
des tests, sans réseau). La prise en charge d'OpenAI relève du Lot 3 : elle s'écrira comme une
troisième classe, sans toucher à l'appelant.

### 6.2 Contrat d'API exercé

Points repris de la documentation Anthropic et du SDK `anthropic` **1.11.0**, consultés le
**2026-10-04** :

| Point | Ce qui est utilisé |
|---|---|
| Endpoint | `POST /v1/messages` en flux, via `AsyncAnthropic().messages.stream(...)` puis `get_final_message()` |
| Document PDF | bloc `{"type": "document", "source": {"type": "base64", "media_type": "application/pdf", …}}`, placé **avant** le texte qui l'accompagne |
| Sortie structurée | `output_config={"format": {"type": "json_schema", "schema": …}}`, schéma dérivé du modèle Pydantic par `anthropic.transform_schema` |
| Réflexion | `thinking={"type": "adaptive"}` — le modèle décide de la profondeur de son raisonnement |
| Effort | `output_config.effort`, réglage `ia.effort` (§6.3, `low` par défaut), toujours envoyé : le défaut du fournisseur varie selon le modèle (`high` sur Opus 5), un changement de modèle ne change pas l'effort |
| Plafond de réponse | `max_tokens = 16 000`, réflexion comprise |
| Consommation | `usage.input_tokens` / `usage.output_tokens` / `usage.cache_read_input_tokens` |
| Erreurs | exceptions typées du SDK (`APITimeoutError`, `AuthenticationError`, `NotFoundError`, `APIStatusError`…) |
| Catalogue des modèles | `GET /v1/models`, via `Anthropic().models.list()` (paginé par le SDK) : alimente la liste déroulante du réglage `ia.modele` (`claude.py::lister_modeles`). Seuls les modèles dont `capabilities` déclare `thinking.types.adaptive` **et** `structured_outputs` sont proposés ; un modèle sans `capabilities` est gardé. Pages de 1 000, délai de lecture 10 s, un rejeu au plus ; l'admin ne relit la liste qu'au changement de clé |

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

**Ce que ce tableau n'a pas prouvé — à constater en recette (cahier §13.4).** Il est lu dans la
documentation et dans le SDK, et exercé contre un **double** du client (`FournisseurIAClaude._client`) :
aucun test ne sort sur le réseau, donc aucun test ne dit ce que l'API répond. Quatre points attendent
un appel réel — les trois premiers sur une étude de test, le dernier sur la page Paramètres :

- **réflexion adaptative et sortie structurée dans le même appel** — `thinking={"type": "adaptive"}`
  et `output_config` sont documentés séparément ; leur combinaison n'a pas été vue passer. Un refus
  de l'API sortirait en `http_400` explicite, pas en dégradation silencieuse, et se corrigerait en
  renonçant à l'un des deux ;
- **`max_tokens = 16 000` face à un long phasage** — une réponse coupée est bien **détectée**
  (`stop_reason == "max_tokens"` ⇒ panne `reponse_tronquee`, analyse `echouee`, PHA-03), donc elle ne
  se lira jamais comme un résultat partiel ; ce qu'on ignore, c'est si un phasage réel de trente
  pages tient dans ce plafond ;
- **la consommation et la durée réelles** d'une analyse courante, que NFR-10 borne à 120 s. Un banc
  hors dépôt (2026-10-27, phasage de 4 pages, prompt, schéma et plafond d'`_analyser`) a mesuré
  l'appel seul : 28,6 s sur `claude-opus-5` à l'effort de production (`medium`), ~16 000 jetons
  en entrée et ~3 000 en sortie, la rédaction du JSON pesant l'essentiel ; 14,3 s sur
  `claude-sonnet-5-5` à l'effort `low`, défaut retenu depuis (§6.3), pour une extraction
  équivalente : mêmes 79 champs, chiffres et semaines compris, textes à peine plus courts. En
  production, la durée de chaque analyse est servie à l'écran (§6.3) et se détaille dans
  `ia.analyse` (`duree_ms`), `phasage.depot` et `phasage.analyse.terminee` ;
- **l'arbre `capabilities` du catalogue des modèles** — lu dans les types du SDK, pas dans une
  réponse réelle : la liste déroulante du réglage du modèle doit proposer les modèles courants. Une
  liste vide trahirait un filtre trop strict.

### 6.3 Clé, modèle, coûts (INT-09, PHA-07)

- **Clé API et modèle** réglés dans les paramètres de l'admin (ADM-04), pas en variable
  d'environnement. La clé est stockée **chiffrée au repos**, en **écriture seule** : ni l'API, ni
  l'admin, ni les logs, ni le journal d'audit ne la restituent ; seuls ses premiers caractères sont
  affichés (NFR-02). Son unique point de déchiffrement est `services/parametres.py::cle_api_ia`,
  qui **refuse l'action avec un message invitant un administrateur à la renseigner** quand aucune
  clé n'est enregistrée. Une clé vide n'atteint jamais le SDK : il se rabattrait sinon sur la
  variable d'environnement `ANTHROPIC_API_KEY` ou sur un profil d'authentification local.
- **Modèle** : repli sur `claude-sonnet-5-5` à défaut de réglage (`claude-opus-5` jusqu'au
  2026-10-27 : deux fois plus lent au banc, §6.2, pour une extraction équivalente). Le seed ne
  pose ce défaut que sur une base neuve : une base existante garde son réglage, qui se change dans
  la page Paramètres. Aucun alias « dernier Sonnet » n'existe chez le fournisseur ; la version
  reste donc figée, et passer à un modèle plus récent est un choix explicite. Le modèle réglé doit appartenir à la
  génération courante : la réflexion adaptative est rejetée par les modèles plus anciens, ce qui
  sort en `http_400` explicite plutôt qu'en comportement dégradé silencieux. L'admin le choisit
  dans la liste que rend `GET /api/v1/parametres/ia/modeles` — le catalogue du fournisseur pour la
  clé enregistrée, filtré sur ces capacités (§6.2) ; sans clé (`404`) ou clé refusée (`502`),
  l'identifiant se saisit à la main.
- **Effort** : réglage `ia.effort`, l'un de `low`, `medium`, `high` (`parametres.EFFORTS_IA`),
  repli sur `low` (`EFFORT_IA_DEFAUT`, 2026-10-27 ; `medium` figé dans le code avant). Une valeur
  hors liste est refusée à la saisie (`422`) ; écrite hors API, elle laisse le défaut. `xhigh` et
  `max` ne sont pas proposés : tous les modèles de la liste ne les acceptent pas, et réglés sur
  l'un d'eux, chaque analyse sortirait en `http_400`. Contrairement au modèle, le seed **crée** ce
  réglage sur une base existante, qui ne l'avait pas : elle passe donc à `low` au déploiement.
- **Journal** : chaque appel écrit `ia.analyse` avec le modèle demandé, le modèle servi, l'effort, la
  consommation de jetons et la durée de l'appel (`duree_ms`, rejeux compris ; aussi sur
  `ia.analyse.echec`) — **avant** l'exploitation de la réponse, pour qu'un appel payé puis
  rejeté laisse quand même sa trace de coût. Jamais le contenu du document, le contexte, le
  résultat ni la clé. Les clés de log sont nommées `consommation_*` : le formatter masque toute clé
  contenant « jeton » ou « token » (`core/logging.py`).
- **Durée de l'analyse (NFR-10)** : servie à l'admin et à la carte (`duree_analyse_s`, « analysé
  en 1 min 23 s »), du début du service de dépôt ou de « compléter » (`analyses_phasage.
  analyse_lancee_le`) à l'état qui suit `en_cours` (`analyse_terminee_le`, posé dans la même
  transaction : la carte, qui cesse alors d'interroger, la lit du même coup). Seul un résultat
  (`incomplete`, `en_attente`, `prete`) date la fin : la durée est nulle pendant l'analyse, et
  pour une analyse échouée — un échec constaté au redémarrage n'en mesurerait que l'attente — ou
  abandonnée avant son résultat. Restent hors mesure l'envoi du fichier par le navigateur et au
  plus la cadence de suivi de la carte (6 s).
- **Où passe ce temps** : deux lignes de `services/analyse_phasage.py`, reliées par
  `analyse_id`. `phasage.depot` donne la durée du service de dépôt et de ses étapes
  (`etapes_ms` : `verifications`, `resynchronisation`, `drive`, `referencement`) ;
  `phasage.analyse.terminee`, l'état où la tâche laisse l'analyse et la durée de la tâche de fond
  et de ses étapes (`preparation`, `drive` — seulement pour « compléter » : après un dépôt, le
  document est transmis à la tâche sans être relu sur le Drive, et reste en mémoire jusqu'à sa
  fin —, `ia`, `evaluation`).

### 6.4 Données transmises (NFR-05)

Le PDF du phasage, les contextes complémentaires (du dépôt et de « compléter »), le résultat
précédent, le prompt système et la
consigne d'analyse — **et rien d'autre**. Aucune donnée issue de HubSpot ni de l'annuaire. La
lecture du catalogue des modèles (§6.2) n'envoie que la clé : une requête `GET` sans corps.

Ce n'est pas une intention mais une propriété de structure, vérifiée à trois niveaux :
la structure d'entrée (`DemandeAnalyse`) n'a pas de champ où loger une donnée du CRM ; le schéma
d'extraction ne connaît **aucune personne** — les intervenants sont pris en aval parmi les
contacts de la transaction (PHA-04, amendement du 2026-10-05) — et refuse toute clé inconnue ;
et `tests/test_ia_claude.py` relit le **corps réellement émis** pour vérifier qu'il ne contient que
les blocs attendus.

### 6.5 Timeout et retries (NFR-07)

- **Appel streamé** : sans flux, l'API n'envoie rien avant la fin de la génération et le délai de
  lecture borne la durée totale — une analyse simplement lente échouait, était rejouée et facturée
  plusieurs fois. En flux, le délai de lecture (120 s) sépare deux fragments, l'**échéance**
  `ECHEANCE_ANALYSE_SECONDES` (300 s) borne l'appel entier, rejeux compris, et 5 s bornent
  l'établissement de la connexion. Les 120 s de NFR-10 (`CIBLE_ANALYSE_SECONDES`) sont une cible
  mesurée en recette, pas un seuil de coupure.
- **Retries : ceux du SDK**, avec `EXTERNAL_MAX_RETRIES` tentatives supplémentaires — backoff
  exponentiel, respect de `Retry-After`, rejeu sur 408/409/429/5xx et erreurs réseau, jamais sur un
  4xx métier. **Un délai dépassé n'est jamais rejoué** (middleware `_sans_rejeu_des_delais`) : la
  demande a pu être traitée, donc facturée. Aucun second étage de `tenacity` : même raison que pour
  Drive (§3.3).
- **Indisponibilité** → `IntegrationError(service="claude", …)` → analyse à l'état `echouee`,
  relançable (NFR-06, PHA-03). Une réponse reçue mais rejetée (tronquée, refusée, hors schéma) sort
  en `ReponseRejeteeError`, qui porte modèle et consommation : l'appel est compté sur l'analyse et
  journalisé (PHA-07). Chaque échec écrit une ligne `ia.analyse.echec` (modèle, code).

**À CONFIRMER — avant la mise en service du Lot 2** : les conditions de traitement des données du
fournisseur (conservation, usage des contenus transmis), à vérifier et consigner ici (risque 14.11).

---

## 7. Récapitulatif des points à confirmer

| # | Point | Quand | Où il est consigné |
|---|---|---|---|
| ~~1~~ | ~~Emplacement de l'identité dans une requête `hubspot.fetch()`~~ — **tranché** : query string (`userId`, `portalId`, `userEmail`), couverte par la signature | Fait (2026-09-06) | §1.4 — `extraire_identite_hubspot` |
| 2 | Reconstruction de `requestUri` derrière le reverse proxy (`X-Forwarded-*` écrasés par le proxy) | Mise en place du routage | §1.3 |
| ~~3~~ | ~~Scopes `crm.schemas.deals.read` / `contacts.read` / `companies.read` nécessaires ou non~~ — **tranché** : non demandés ; la resynchronisation livrée lit des valeurs brutes (libellés d'association, montants, dates, valeurs internes de `type_de_contrat`) | Fait (2026-09-18) | §1.2, §1.5 |
| ~~4~~ | ~~Fiabilité du champ `hubspot_id` dans ETIC Members → retrait possible du repli par email~~ — **tranché** : repli retiré pour raison de sécurité, quel que soit l'état du champ ; un membre sans `hubspot_id` se lie par le SSO. Le scope `eticmembers.directory.contact` n'est plus exercé par le rapprochement (il l'est de nouveau, depuis le 2026-10-19, par les contacts ETIC de la génération, GEN-19) | Fait (2026-09-21) | §2.4 |
| 5 | Rôle exact du compte de service sur le Drive partagé (« Gestionnaire de contenu » *a priori*). Le scope OAuth, lui, est **décidé** : `https://www.googleapis.com/auth/drive`. La génération ne relève pas la barre : copier, modifier et mettre à la corbeille tiennent dans ce rôle — `files.delete`, qui exigerait « Gestionnaire », n'est pas utilisé (§3.1) | Paramétrage Google | §3.2 |
| ~~6~~ | ~~Format de `GOOGLE_SERVICE_ACCOUNT_JSON` : JSON brut sur une ligne ou base64~~ — **tranché** : le JSON brut sur une ligne **ou** le chemin d'un fichier lisible ; pas de base64 | Fait | `.env.example` §6, `DriveClient._identifiants_service_account` |
| ~~7~~ | ~~Comportement de la carte pour un utilisateur HubSpot sans compte ETIC Members~~ — **tranché** (cahier §4.3, décision §15.4) : carte bloquée, relance du liage, aucune donnée ; comportement déjà livré | Fait (2026-09-18) | §1.4 |
| ~~8~~ | ~~Propriété qui fait foi pour la date de signature : `date_signature` ou `date_de_signature_de_la_ce`, qui coexistent dans le portail~~ — **tranché par Lino** : `date_signature` ; `date_de_signature_de_la_ce` n'est pas lue | Fait (2026-09-18) | §1.5 — `PROPRIETES_TRANSACTION`, `_PROPRIETES_DATES` |
| 9 | Classement « sensible » des propriétés de contact lues à la génération (GEN-07), et donc besoin d'un scope `sensitive.read` — le code les lit, les tests simulent HubSpot : rien ne l'a constaté sur le portail. Même incertitude pour la correspondance HubSpot : une propriété de contact sensible que l'API properties rendrait en `404` serait **refusée** à l'enregistrement (décision : ETIC Docs ne la lirait pas non plus) | **Recette du Lot 2** (cahier §13.4) | §1.2, §1.5 |
| ~~10~~ | ~~Scopes OAuth des API Google Docs et Slides pour la génération (INT-05)~~ — **tranché** : **aucun scope supplémentaire**, `auth/drive` autorise déjà les deux `batchUpdate` ; reste à **activer les API Docs et Slides** dans le projet Google Cloud (paramétrage, pas scope) | Fait (2026-09-26) | §3.2 |
| 11 | Conditions de traitement des données par Anthropic (risque 14.11) | Avant la mise en service du Lot 2 | §6 |
| 12 | Page de dépôt dans une fenêtre HubSpot (`openIframeModal`, AUTH-09) : la fenêtre est hébergée sous `https://app.hubspot.com` (seule origine du `frame-ancestors` de `frontend/nginx.conf`) ; le fragment `#jeton=…` parvient à la page ; `permittedUrls.iframe` accepte un chemin (repli : l'origine seule) ; à la fermeture de la fenêtre de dépôt, l'onglet « Phasage » de la carte d'étude relit l'état de l'analyse. Fenêtre blanche = l'un des deux premiers | Déploiement de la carte, recette du Lot 2 (cahier §13.4, étape 2) | `hubspot-card/README.md` § « `permittedUrls` », `CarteEtude.tsx` |
| 13 | Vérification de la correspondance HubSpot sous les seuls scopes `crm.objects.*.read` : la documentation dit que `GET /crm/properties/2026-09/…` et `GET /crm/associations/2026-09/deals/contacts/labels` les acceptent ; à constater sur le portail. **Action pour Lino** si la page affiche « n'ont pas pu être vérifiées » après un enregistrement : dans HubSpot (paramètres de l'app privée du projet), ajouter `crm.schemas.deals.read` et `crm.schemas.contacts.read`, puis les justifier au §1.2. Sans cela, la page enregistre sans vérifier | Premier enregistrement sur le portail (recette) | §1.2, §1.5 |
| 14 | **Balises sur une propriété du portail** (cahier §15.15) — trois constats que les tests, qui simulent HubSpot, ne peuvent pas faire : (a) `GET /crm/properties/2026-09/companies` sous le seul `crm.objects.companies.read`, jamais exercé avant (la correspondance ne lit que `deals` et `contacts`) ; (b) `POST /crm/objects/2026-09/companies/batch/read` sous ce même scope ; (c) une propriété **sensible** choisie pour une balise : absente de la liste servie à l'admin, ou rendue vide à la lecture groupée — dans les deux cas, la génération la refuse comme donnée manquante (GEN-04), jamais un document à trous. **Action pour Lino** si la liste des propriétés d'entreprise ne s'affiche pas (« HubSpot indisponible ») alors que celles de la transaction s'affichent : ajouter `crm.schemas.companies.read` dans l'app privée du projet HubSpot et le justifier au §1.2 ; pour (c), même conduite qu'au n° 9 | Recette du Lot 2 (cahier §13.4, étape 6) | §1.2, §1.5 |
| 15 | `closeOverlay(id)` sur une **`Modal`** (génération d'un document ou d'un avenant) : « Annuler » et « Enregistrer » / « Générer » la referment, et son `onClose` est appelé (il réinitialise la génération et relit le contexte après un refus pour incohérence) | Premier déploiement de la carte qui le porte | §1.1, `milieu/generation/FenetreUnique.tsx`, `FenetreGeneration.tsx` |
| 16 | `crm.objects.owners.read` (GEN-19, livré le 2026-10-19) : (a) le déploiement de l'app qui l'ajoute demande-t-il qu'un super-administrateur du portail approuve de nouveau l'installation ? (b) `GET /crm/owners/2026-09/{ownerId}` sert-il bien le `userId` qu'attend l'annuaire ETIC Members ? (c) une API sert-elle la photo de l'utilisateur ? **(b) et (c) constatés le 2026-10-19** sur le portail, par le connecteur HubSpot en lecture : le propriétaire 83890687 a aussi l'identifiant d'utilisateur 83890687, et l'API des propriétaires sert `userId`. Aucune propriété de l'objet utilisateur ni aucune réponse des propriétaires ne porte d'avatar : GEN-19 est livré **sans photo** (cahier GEN-19). Reste à constater sur le vrai portail : (d) un utilisateur **désactivé** rend-il son propriétaire sans `userId` (le code le suppose, d'après la documentation) ou en `404` (le refus dit alors « n'est plus un utilisateur ») ? | (a) au déploiement de la carte qui le déclare ; (b) et (d) à la première génération réelle qui emploie une balise de contact ETIC | §1.2, §1.5, `hubspot-card/src/app/app-hsmeta.json` |
| 17 | Entreprises associées rapportées par `GET /crm/objects/2026-09/deals/{id}?associations=companies` (§1.5, « Appels d'une génération ») : forme `associations.companies.results[].id`, clé `associations` **omise** quand la transaction n'a pas d'entreprise (le code conclut alors « aucune entreprise », HUB-06), une même entreprise citée une fois par type d'association (principale, sans libellé). Les tests simulent cette forme d'après la documentation de HubSpot ; à constater sur le portail. Si plusieurs entreprises sont associées, le code retient la première servie, comme il retenait la première de l'API v4 : l'ordre des deux API reste à comparer sur une transaction qui en porte deux | Recette du Lot 2 (cahier §13.4) — une génération sur une étude dont la transaction a une entreprise, puis une sans | §1.5, `HubSpotClient._garder_entreprises` |
| 18 | ~~**Insertion d'une image** (photo d'un contact ETIC, GEN-19)~~ — **sans objet** : GEN-19 est livré sans photo (§7 n° 16, aucune API HubSpot ne la sert), aucune image n'est insérée, et les constructeurs d'image sont retirés. Reste le constat sur le masque `fields` de la lecture structurée d'une copie (§3.1), que seuls les tests ont analysé | Première composition sur un vrai template | §3.1, `integrations/docs_slides_structure.py` |
| 19 | Génération composée d'un Google Docs (GEN-10, GEN-14) — trois constats que le faux service ne fait pas : (a) le **style** du texte inséré dans une ligne produite par `insertTableRow` sous la ligne modèle (hérite-t-il de la police et du gras de la ligne modèle ?) ; (b) l'**en-tête épinglé** (`pinTableHeaderRows`) répété en haut de la seconde page d'un tableau de 12 livrables ; (c) le calcul `1 + 2C` des indices d'une ligne insérée, sur un vrai tableau dont des cellules portent plusieurs paragraphes | Premier PVF composé sur le Drive (recette du Lot 2) | §3.1, `services/rendus/executeur_docs.py` |
| 20 | Génération composée d'un Google Slides (GEN-10 à GEN-15) — constats que le faux service ne fait pas : (a) `duplicateObject.objectIds` impose l'identifiant des **éléments** d'une diapositive dupliquée (tableau, cadres, cartes), pas seulement le sien, et celui des **enfants** d'un groupe dupliqué (carte « option ») ; (b) la hauteur rendue d'une ligne de tableau suit la `minRowHeight` posée, et le tableau reste dans sa zone ; (c) le style (police, gras, couleur) du texte inséré dans une ligne produite par `insertTableRows` ; (d) la marge interne d'une zone de texte (0,1 pouce par côté supposé) et l'estimation des lignes, sur une description réelle ; (e) une taille de police héritée du thème absente de `textRun.style` ; (f) les notes lues comme le texte de la seule forme `speakerNotesObjectId` (un `deleteText` décalé sinon) ; (g) **grille** : le texte inséré après la première accolade d'une balise de carte en prend le style ; une translation `RELATIVE` déplace un groupe avec ses enfants ; les cartes se lisent dans l'ordre attendu (rangées de haut en bas, chacune de gauche à droite) ; (h) **échéancier** : largeur minimale d'une colonne (32 pt supposés : un `400` sinon) ; les colonnes insérées par `insertTableColumns` prennent le style de la colonne de référence, cellules vides ; une ligne d'échéancier garde la hauteur de la ligne modèle (un libellé qui passe à la ligne décalerait les jalons des lignes suivantes) ; `updatePageElementsZOrder` passe les jalons devant le tableau ; le libellé « S3–S4 » et la date tiennent dans une colonne de 32 pt à la taille de l'en-tête ; (i) **pagination** : `replaceAllText` remplace `{{#page Budget}}` et `{{#continued}}` (accolades et `#` compris) comme une balise ordinaire ; (j) **ligne conditionnelle** (GEN-14, 2026-10-20) : `deleteText` à `cellLocation` et `FIXED_RANGE` retire la seule marque `{{#if …}}` en tête de la première cellule, indices UTF-16 du texte de la cellule ; un `deleteTableRow` posé sur le modèle d'une diapositive répétée avant son `duplicateObject` vaut pour les copies | Première PC et première CE composées sur le Drive (recette du Lot 2) | §3.1, `services/rendus/executeur_slides.py` |
| 21 | Conditions par élément d'une diapositive répétée (GEN-14, cahier §15.28) — constats que le faux service ne fait pas : (a) les indices de texte d'une forme, lus sur le modèle (`texte_conditionnel.indice_api`), valent sur la forme d'une copie née de `duplicateObject` dans le même lot ; (b) les `deleteText` `FIXED_RANGE` des blocs `{{#if …}}…{{/if}}`, émis de la fin vers le début avant les `replaceAllText` de la page, ne touchent jamais le dernier retour à la ligne de la forme et peuvent retirer celui d'un paragraphe vidé ; (c) `deleteObject` d'un groupe et `deleteTableRow` sur une copie, aux identifiants imposés, après la duplication — les lignes conditionnelles d'une diapositive répétée sont désormais réglées copie par copie, et non plus sur le modèle (point 20) | Première PC ou CE dont la diapositive de phase porte la phrase de recette, composée sur le Drive (recette du Lot 2) | §3.1, `services/rendus/executeur_slides.py`, `services/rendus/texte_conditionnel.py` |
| 22 | Délais et copie incertaine des appels Google (audit des intégrations du 2026-10-21) — constats que le faux service ne fait pas : (a) **durées réelles** d'une copie, d'un lot de composition de 70 à 105 requêtes et de l'export PDF d'une CE de 40 diapositives, à comparer aux défauts de 20, 20 et 40 s (`GOOGLE_TIMEOUT_*_SECONDS`) — un appel qui en approche la moitié demande de relever le défaut ; (b) `files.copy` garde les `appProperties` passées dans son corps ; (c) une recherche `appProperties has { key='eticdocs_copie' and value='…' }`, `corpora=drive`, voit une copie créée quelques secondes plus tôt (sinon, la copie incertaine n'est trouvée qu'à la deuxième ou troisième recherche, ou pas du tout, et l'avertissement `copie peut-être orpheline` le dit) | Recette du Lot 2 (cahier §13.4, NFR-10) — (a) pendant les générations d'une CE et d'une PC composées, et leur export ; (b) et (c) par une copie dont on lit les `appProperties` puis qu'on recherche | §3.3, `integrations/drive.py` |
| 23 | **LiveConsent** (Lot 3) — à obtenir ou constater, le client n'ayant parlé qu'à l'API simulée : (a) le tarif associatif de 1 € l'envoi vaut-il pour une demande créée par l'API, l'API est-elle comprise dans l'abonnement, et une demande à deux destinataires compte-t-elle pour un envoi ; (b) un compte de test (URL de base, clé développeur) pour la recette sans envoi payant ; (c) origine et unité de `coordinates_type=pdf` (bas-gauche, en points ?), point que désigne `signature_position` (coin ou centre de la signature) et taille par défaut ; (d) `phone`, marqué obligatoire, peut-il être omis avec `code_delivery=email` (le client ne l'envoie que s'il est connu) ; (e) `recipients_status` rendu dans l'ordre de création (l'ordre du suivi en dépend) ; (f) forme de `archive_checksum` (non vérifiée) et nombre de PDF de l'archive des certificats (un seul attendu) ; (g) adresses IP d'où partent les rappels, et autorisation de l'IP du VPS pour la clé (`403` sinon) ; (h) limite de créations par heure ; (i) recherche par référence (`retrouver`) : `request_id_type=unique_submit_id` passé en **en-tête** comme `request_id` (et non en query string), la réponse porte bien `request_id`, une référence inconnue rend `404` (tout autre code est traité comme une recherche en échec, le dossier restant ouvert pour le balayage) ; (j) corps des réponses de `/request/abandon` et `/request/addextratime` (le client n'en exige rien, et lit `expire_date` s'il y est) | Avant la recette du Lot 3 — (a) à (d), (g) auprès du support LiveConsent ; (e), (f), (h) sur le compte de test | §4, `integrations/signature/liveconsent.py` |
| 24 | **Version datée `2026-09` de l'API HubSpot** (§1.5, 2026-10-30) — chemins et champs relevés dans la référence de HubSpot, jamais exercés sur un portail : (a) la lecture des associations sert toujours `toObjectId`, `associationTypes[].label` et `paging.next.after` ; (b) la lecture de la transaction avec `associations=companies` sert toujours `associations.companies.results[].id` (n° 17) ; (c) les libellés d'association et les propriétaires (`userId`) arrivent sous les mêmes champs ; (d) dans les 90 jours qui suivent le déploiement, l'alerte « Fin du support API » de la page du projet dans HubSpot (Développement > Projets > etic-docs) disparaît. **Action pour Lino** si la carte n'affiche plus les intervenants ou leurs rôles après le déploiement : coller les journaux du backend (erreur HubSpot, statut) | Premier passage de la carte et première génération sur le compte de test 52197696, puis en production | §1.5, `integrations/hubspot.py::VERSION_API_HUBSPOT` |

---

## Historique du document

| Date | Changement |
|---|---|
| 2026-08-15 | Version initiale — Lot 1 : HubSpot (dispositif, scopes, signature v3, point à confirmer sur l'identité), ETIC Members (SSO, annuaire, scopes), Google Drive, abstraction signature, non-intégration Pennylane |
| 2026-09-14 | Contrat ETIC Members `AUTHENTICATION.md` 2.0.0 : URL d'autorisation unique, PKCE, `state` à durée de vie courte, erreurs traduites sur le code amont, limites de débit, rotation du secret, `PATCH /me` au liage et scope `eticmembers.directory.link` |
| 2026-09-18 | §1.5 : propriétés de transaction lues et écrites (décision partielle de §15.5 : HubSpot fait foi sur l'identité, le bloc Personnes, les montants et les dates) ; §1.2 : la resynchronisation écrit aussi `transaction` et `dates`, toujours sans `crm.schemas.*` ; §3.1 : nommage des dossiers d'étude de §5.1.1 (`0421 - CE`, `41171 - BC1`) ; §7 (alors §6) : points 3 et 6 tranchés, scope Drive décidé, point 8 ajouté |
| 2026-09-18 | §7 (alors §6) : point 8 tranché par Lino (`date_signature` fait foi) ; §1.5 : lecture de `firstname` / `lastname` des intervenants par `GET /api/v1/etudes/intervenants`, sans stockage |
| 2026-09-18 | Renvois alignés sur le cahier réécrit (Lot 2 cadré, Lot 3 ; §15 entièrement tranchée). §1.2 : lecture seule aux Lots 1 et 2, devis et lignes de produit au Lot 3 (§7.4) ; §1.4 : §15.4 tranchée ; §1.5 : renvois §5.4, propriétés de contact de l'intervenant lues à la génération sans persistance (GEN-07) ; §3 : Docs et Slides au Lot 2, sous-dossier `Intervenants/` ; §4 : LiveConsent au Lot 3 ; **§6 nouvelle** : Anthropic (Claude) ; l'ancien §6 devient **§7**, points 9 à 11 ajoutés |
| 2026-09-24 | §6 réécrite : l'abstraction « fournisseur d'IA » et son implémentation Claude sont livrées (`app/integrations/ia/`, dépendance `anthropic>=1.8,<2`). Contrat d'API réellement exercé (bloc `document` base64, sortie structurée `output_config.format`, réflexion adaptative, consommation de jetons), limites de taille, ce que la sortie structurée ne garantit pas, timeout de 120 s propre à l'analyse et retries du SDK, revue exécutable des données transmises (NFR-05). Le point 11 de §7 reste ouvert |
| 2026-09-23 | §1.5 : décision §15.8 du cahier amendée — les frais de gestion et l'éco-participation sont des **montants en euros** négociés au cas par cas, jamais des taux (relevé du portail) ; `total_signe_sans_frais` ajouté aux propriétés lues, c'est lui qui porte le prix des phases et auquel `totaux.prix_total` se compare (cahier §5.6), avec une tolérance d'un euro par JEH ; repli sur les paramètres `montant.frais_gestion_defaut` / `montant.eco_participation_defaut` quand la propriété est vide |
| 2026-09-26 | **Clôture documentaire du Lot 2** : les renvois qui l'annonçaient à venir décrivent ce qui est livré. §1.2 : lecture des propriétés de contact de l'intervenant et rapprochement du phasage au présent ; ligne des scopes sensibles requalifiée en **constat de recette** (le code les lit, les tests simulent HubSpot). §1.5 : propriétés de contact de l'intervenant **livrées** (GEN-07) ; `dealstage` rejoint la ligne des métadonnées — la copie qu'en gardait l'empreinte d'audit est retirée (NFR-05), la lecture reste. §6.2 : ce que le contrat d'API n'a pas prouvé — réflexion adaptative **avec** sortie structurée, `max_tokens = 16 000` sur un long phasage, consommation et durée réelles. §7 : point 9 requalifié (recette, cahier §13.4) ; points 2, 5 et 11 inchangés et ouverts |
| 2026-09-26 | §3 renommée « Google Drive, Docs et Slides » : fondations de la génération livrées. §3.1 : `files.copy` (copie du template, GEN-03), `files.export` (PDF « à la demande », GEN-05, plafond de 10 Mio imposé par l'API), `files.update trashed` **et pas `files.delete`** (GEN-06 et compensation NFR-06), `documents.batchUpdate` / `presentations.batchUpdate` et ce que `replaceAllText` garantit réellement (validation préalable, atomicité, portée, `occurrencesChanged`)  ; `documents.get` / `presentations.get` pour **lire le texte d'un template** et relever ses balises avant la copie (GEN-04), fragments d'un paragraphe recollés ; la convention `{{cle}}` reste dans `services/resolution_balises.py`, le client d'intégration reçoit « texte cherché → remplacement » ; sous-dossier `Intervenants/` livré, et pourquoi le dossier d'un document intervenant se relit dans le Drive. §3.2 : **point 10 de §7 tranché** — aucun scope supplémentaire, `auth/drive` autorise les deux `batchUpdate` ; il reste à **activer les API Docs et Slides** dans le projet Google Cloud |
| 2026-10-04 | §1.5 : décision §15.8 du cahier amendée — frais saisis depuis la carte (HUB-11) en % du prix total signé ou en euros, figés en euros dans `frais_saisis` et prioritaires sur la transaction ; défaut en **pourcentage** (`pourcentage.*_defaut`, 15 % et 3 %) au lieu d'un montant |
| 2026-10-05 | §1.5 : HUB-03 amendée le 2026-10-04 — la carte **nomme** les intervenants : `firstname` / `lastname` lus à chaque contexte servi à la carte, sans stockage ni journalisation |
| 2026-10-04 | §6 (audit du Lot 2) : appel **streamé** (`messages.stream`), échéance globale de 300 s, délai de lecture entre fragments, aucun rejeu d'un délai dépassé ; NFR-10 requalifié en cible mesurée, non en coupure ; `ReponseRejeteeError` porte la consommation d'un appel facturé puis rejeté ; tous les contextes complémentaires sont transmis, dans l'ordre |
| 2026-10-05 | §6.2, §6.3, §6.4 : catalogue des modèles (`GET /v1/models`) lu avec la clé enregistrée pour proposer le modèle en liste déroulante dans l'admin, filtré sur la réflexion adaptative et la sortie structurée ; seule la clé part |
| 2026-10-05 | §7 : point 12 ajouté — page de dépôt du phasage ouverte dans une fenêtre HubSpot (`openIframeModal`), quatre comportements à constater sur le portail |
| 2026-10-05 | §1.2, §1.5, §6.4 : cahier §5.6 amendé — l'IA ne lit plus de noms dans le phasage ; `amount`, les frais et `nombre_de_jeh` donnent le prix du JEH qu'un phasage n'écrit pas, `date_signature` date les phases planifiées en semaines ; les intervenants sont les contacts « Intervenant.e », lus sans leurs propriétés |
| 2026-10-06 | Décision §15.15 du cahier — balises centralisées. §1.2 : définitions des propriétés d'entreprise (`GET /crm/v3/properties/companies`) et lectures groupées `batch/read` des trois objets pour les balises, sans nouveau scope ; ligne `crm.schemas.*` : une option de liste s'imprime désormais sous son libellé, `403` → valeur interne. §1.5 : propriétés désignées par les balises, lues à la génération sous leur nom du portail, hors correspondance, jamais persistées ni journalisées. §7 : point 14 ajouté (entreprises sous `crm.objects.companies.read`, propriétés sensibles) |
| 2026-10-14 | §1.1 : les fenêtres de la carte se referment par `closeOverlay` — `reactions.closeModal` est sans effet sur la plateforme 2026.03 ; §7 : point 15 ajouté |
| 2026-10-14 | §1.5 : `associationTypes[].label` est le libellé **affiché** ; le mapping des rôles le compare tel quel (« Intervenant.e »), et non plus le nom interne, qui ne reconnaissait aucun contact. La correspondance HubSpot affiche ces libellés pour défauts |
| 2026-10-19 | §4 : décision §15.16 du cahier — `documents.signe_le`, date de signature présumée que le fournisseur de signature remplacera au Lot 3 |
| 2026-10-19 | §1.2 : `crm.objects.owners.read` demandé d'avance pour les contacts ETIC (GEN-19), exception à INT-02 jusqu'à sa livraison ; §7 : point 16 ajouté |
| 2026-10-19 | §1.5 : appels HubSpot d'une génération — entreprise rapportée par la lecture de la transaction (`associations=companies`), propriétés du portail de l'intervenant lues avec son identité, définitions en cache court (5 min) ; §3.3 : corbeilles d'après `commit` en parallèle ; §7 : point 17 ajouté |
| 2026-10-19 | §3.1 : opérations de la génération composée (§5.7) — lecture structurée avec masque `fields`, lot de composition `appliquer`, requêtes Slides et Docs et leurs pièges relevés dans la référence ; §3.2 : aucun scope de plus ; §3.3 : coût d'une composition ; §7 : point 18 ajouté (URL d'image joignable par Google) |
| 2026-10-19 | §3.1 : composition d'un Google Docs branchée (un lot, indices de la fin vers le début, paragraphe vide résiduel avant un tableau) ; lecture structurée du template à marqueurs avant la copie ; §7 : point 19 ajouté |
| 2026-10-19 | §3.1 : la copie composée d'un template à blocs conditionnels est relue (`documents.get`, texte) avant le remplacement — un bloc retiré emporte ses balises |
| 2026-10-19 | Contacts ETIC livrés (GEN-19) : §1.2 `crm.objects.owners.read` exercé, fin de l'exception à INT-02 ; §1.5 `charge_de_qualite` et `responsable_ua` lus avec la transaction et réglables, `GET /crm/v3/owners/{id}` un par propriétaire (cache 5 min), appels d'une génération ; §2.4 `eticmembers.directory.contact` de nouveau requis ; §7 n° 16 (d) ajouté, n° 18 sans objet |
| 2026-10-19 | §3.1 : composition d'un Google Slides branchée (tableau dans une zone, diapositive répétée, diapositive et groupe conditionnels : un lot, identifiants des copies imposés, notes nettoyées avant duplication) ; tout template Slides lu structuré avant la copie ; §7 : point 20 ajouté |
| 2026-10-19 | §3.1 : grille de cartes, échéancier, sommaire et pagination composés (GEN-11, GEN-13, GEN-15) — balises d'une carte remplacées en place, requêtes `insertTableColumns`, `deleteTableColumn`, `updateTableColumnProperties`, `updatePageElementsZOrder` ; toujours un seul lot (NFR-10) ; §7 n° 20 complété (g, h, i) |
| 2026-10-20 | Civilité des personnes (cahier §15.21) : §1.5 `civilite_contact` (liste `M.` / `Mme.`) lue avec les contacts du contexte, sans appel de plus, et réglable dans la correspondance à la place de `civilite`, texte libre qui n'est plus lu ; §2.4 `gender` lu pour les dirigeants et les contacts ETIC (`CHAMPS_CONTACT_ETIC`) |
| 2026-10-20 | §7 point 21 : conditions par élément d'une diapositive répétée (cahier §15.28) — `deleteText` des blocs du texte aux indices du modèle sur chaque copie, groupes et lignes retirés copie par copie. |
| 2026-10-20 | §3 : nom d'un document généré selon le cahier §15.29 (`3732 - CE AV1 - …`, `3732 - CE RU - …`, `3732 - RM2 - …`) ; les dossiers ne changent pas |
| 2026-10-20 | §2.4 : le scope `eticmembers.directory.contact` sert aussi l'e-mail et le téléphone du président (`GET /directory/officers` avec `email`, `phone`), lus à la génération seulement quand une balise les emploie |
| 2026-10-21 | Audit des intégrations : §0 et §3.3 délais Google par sorte d'appel (`GOOGLE_TIMEOUT_COPIE_SECONDS`, `…_LOT_…`, `…_EXPORT_…`), `batchUpdate` et export jamais rejoués, copie incertaine retrouvée par sa marque `appProperties`, exécuteur réservé ; §3.1 service construit dans le thread qui l'exécute ; §2.4 coordonnées du président lues par `GET /directory/members/{id}`, plus par `officers` ; §7 : point 22 ajouté |
| 2026-10-21 | §2.4 : annuaire v1.1.0 — coordonnées du président lues en un appel, `GET /directory/officers?seats=president` ; `GET /directory/members/{id}` (et `AnnuaireClient.membre()`) n'est plus appelé |
| 2026-10-27 | §6 : SDK `anthropic` 2.x (`>=2.3,<3`) — version d'API `2026-10-21`, clé en `Authorization: Bearer` ; types employés par l'analyse et le catalogue inchangés |
| 2026-10-27 | §6.2, §6.3 : modèle par défaut `claude-sonnet-5-5` (au lieu de `claude-opus-5`), d'après un banc de latence ; durée de l'appel (`duree_ms`) dans `ia.analyse` et `ia.analyse.echec`, lignes `phasage.depot` et `phasage.analyse.terminee` (NFR-10) ; après un dépôt, le document n'est plus relu sur le Drive. Effort réglable (`ia.effort`, `low` par défaut), durée de l'analyse servie à l'écran (`duree_analyse_s`) |
| 2026-10-29 | §4 : contrat LiveConsent du Lot 3 — authentification par clé secrète et jeton d'une heure, opérations (création, statuts, abandon, prolongation, archives), correspondance des statuts, rappel et sa sécurité (jeton dans l'URL, relecture du statut), codes d'erreur ; §7 n° 23 : points à confirmer avec LiveConsent |
| 2026-10-29 | §4 (relecture de code) : `retrouver` par `unique_submit_id` pour un envoi incertain et la reprise des envois interrompus ; abandon et prolongation sans exiger `request_status`, état relu ; échéance neutre `expire_le` ; rôle d'un signataire jamais inventé ; certificat toléré quelle que soit l'erreur ; prestataire changé ; global du rappel réservé aux jetons connus ; §7 n° 23 (i), (j) |
| 2026-10-30 | §1.5 : API HubSpot en version datée `2026-09` (`VERSION_API_HUBSPOT`), à la place de `v3` et `v4`, dont HubSpot cesse la prise en charge en 2027 ; chemins mis à jour aux §1.2, §1.5 et §7 (sauf l'historique) ; scopes inchangés ; §7 n° 24 ajouté |
