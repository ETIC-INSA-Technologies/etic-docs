# Audit — authentification par la carte HubSpot, liage de compte, réseau et rendu

**Date** : 2026-09-21 · **Révision auditée** : `36967de` (branche `main`)
**Périmètre** : authentification via la carte HubSpot, liaison d'un compte ETIC Members à un
compte HubSpot, requêtes échangées ; réseau, connexion, authentification, rendu et optimisation.

**Historique** : une première passe a été menée le 2026-09-18 sur `be27e17`. `main` a depuis
intégré quatre commits (`ca20fb7`, `8d040c8`, `eac09ee`, `2e5d76b`) qui **corrigent la majorité
des constats**, dont le seul critique. Ce document remplace le précédent : il repart de la
révision courante, récapitule ce qui a été fermé (§1) et ne détaille que ce qui reste ouvert
(§2). La numérotation `S…` de la première passe est conservée pour que les renvois existants
restent valables — d'où les trous dans la suite.

**Méthode** : relecture des chemins d'authentification des deux surfaces
(`backend/app/auth/*`, `backend/app/api/v1/{auth,carte}.py`,
`backend/app/services/liaisons_compte.py`, `backend/app/integrations/{base,annuaire}.py`,
`backend/app/core/*`, `backend/app/main.py`), de la carte (`hubspot-card/src/app/**`) et du
client de l'admin (`frontend/src/{api,auth,pages}`).

**Limite** : la suite de tests backend n'a **pas** pu être exécutée — l'environnement d'audit
tourne sous Python 3.11 alors que `backend/pyproject.toml` exige `>=3.12`, et l'installation
échoue donc avant tout. La CI du dépôt, elle, est verte sur les sept jobs. Les constats
ci-dessous sont établis par lecture ; les vérifications faites par exécution réelle sont
signalées comme telles.

---

## 1. Constats de la première passe désormais fermés

Vérifié un par un sur `36967de`. Rien ici ne demande d'action.

| # | Constat initial | Ce qui l'a fermé |
|---|---|---|
| **S1** | **Critique** — liage détournable par un lien, sans confirmation ; clé de liage survivant à un SSO abandonné | Table `jetons_liage` (`models/jeton_liage.py`, migration `0006`) : usage unique **garanti par la base** (`UPDATE … WHERE consomme_at IS NULL AND expire_at > now`), échéance propre, purge. Étape de **confirmation** explicite avant écriture (`session.py:304-319`, clés `confirmation` / `confirme`), et `CLE_LIAGE` porte désormais un `debut` horodaté (`session.py:257`) |
| **S5** | `AUTH_MODE=mock` autorisé en `staging` | `config.py:183-190` — propriété `mode_mock_interdit` (`AUTH_MODE == "mock" and not est_dev`), **règle unique** lue par les deux verrous (`check_startup_configuration:256` et `auth.deps.mode_mock_actif`) : le mode mock ne vit plus qu'en `dev` |
| **S6** | Une requête de carte refusée annulait la liaison qu'elle venait de créer | `liaison.py:206` — `_persister_rapprochement` écrit la liaison **et** son audit dans leur propre transaction (`SessionLocal.begin()`), hors du rollback de la requête. La docstring reprend le raisonnement, y compris le coût en appels d'annuaire répétés |
| **S7** | Un `UPDATE` en base à chaque affichage de la carte | `derniere_utilisation_at` n'est plus écrit sur le chemin de lecture |
| **S10** | Jeton de liage rejouable 15 min, usage unique non garanti | Même correctif que S1 : usage unique en base, indépendant du nombre de processus, et un redémarrage n'oublie rien |
| **S11** | La CSP de l'API neutralisait le style de sa seule page HTML | `api/v1/auth.py:98,120` — CSP propre à la route, `style-src 'sha256-…'` sur le bloc inline, `Cache-Control: no-store` |
| **S12** | `AuthCallbackPage` lisait un `retour` que le backend n'émet jamais | Paramètre supprimé |
| **S14** | `/contexte` tronquait les documents en silence | `schemas/carte.py:105` — champ `tronque`, posé par `carte.py:163` ; la carte affiche `AvisDocumentsTronques` et renvoie vers l'admin |

Deux remarques de méthode, à porter au crédit du travail fait : la docstring de
`_persister_rapprochement` **explique pourquoi** le choix de transaction est ce qu'il est, et le
commentaire de `TOLERANCE_SECONDES` porte maintenant un `TODO(Lot 2 — NFR-09)` au lieu d'une
affirmation. C'est exactement ce qui rend un audit suivant possible.

---

## 2. Constats ouverts

| # | Sévérité | Constat |
|---|---|---|
| S2 | **Élevée** | Le rapprochement automatique fait confiance à une adresse e-mail qu'ETIC Docs ne vérifie pas |
| S3 | Moyenne | Ni le portail ni l'application HubSpot ne sont vérifiés, alors que `hubspot_user_id` n'est unique que par portail |
| S4 | Moyenne | La fenêtre de rejeu de 5 min couvre deux routes qui mutent, ce que sa justification ne dit pas |
| S8 | Moyenne | L'annulation d'une requête peut faire échouer les requêtes concurrentes |
| S9 | Faible+ | Aucune limitation de débit, sur aucune surface |
| S13 | Faible | Les appels amont de l'ouverture de carte sont strictement séquentiels |
| S15 | Information | L'état partagé en mémoire contraint le déploiement à un seul worker |

---

### S2 — **Élevée** — Le rapprochement automatique fait confiance à une adresse e-mail qu'ETIC Docs ne vérifie pas

**Exigences** : AUTH-04, AUTH-06, NFR-05.

**Constat** — `_chercher_membre` (`backend/app/auth/liaison.py:138-161`) tente `hubspot_id`, puis
retombe sur `chercher_par_email` (`liaison.py:153` →
`backend/app/integrations/annuaire.py:256`). L'e-mail vient du paramètre `userEmail` signé par
HubSpot (`auth/hubspot_signature.py:225, 260`).

La signature v3 prouve que **HubSpot** a envoyé cette valeur ; elle ne prouve pas que
l'utilisateur possède la boîte. Un super-administrateur du portail peut créer ou inviter un
utilisateur portant l'adresse d'un membre ETIC. À la première ouverture de la carte, la liaison
est écrite **sans aucune action ni notification du membre**, et — depuis le correctif S6 —
désormais **dans sa propre transaction**, donc elle survit même à la requête qui l'a déclenchée.
Le membre concerné n'apprend rien ; seul un log `info` en garde trace.

C'est une escalade « administrateur du CRM → droits d'un membre dans ETIC Docs », silencieuse.

Le chemin `hubspot_id` n'a pas ce défaut : cette valeur est inscrite sur la fiche du membre par
ETIC Docs lui-même, avec le jeton du membre, au terme d'un liage SSO (`AUTHENTICATION.md` §3.10).
C'est une correspondance **attestée** ; l'e-mail est une correspondance **déclarée**. Le dépôt
distingue d'ailleurs déjà les deux dans l'audit (`METHODE_RAPPROCHEMENT_HUBSPOT_ID` vs
`METHODE_RAPPROCHEMENT_EMAIL`, `liaison.py:54-61`) — la trace existe, la différence de niveau de
preuve n'est simplement pas tirée en conséquence.

**À confirmer côté HubSpot** : si le portail impose une vérification de boîte à chaque création
ou changement d'adresse d'utilisateur, la sévérité tombe à « moyenne » et le constat devient une
dépendance implicite à documenter. Cette vérification n'a pas pu être faite ici.

**Correction attendue** — réserver le rapprochement **silencieux** au critère `hubspot_id`. Pour
l'e-mail, au choix : exiger le liage SSO explicite — le parcours existe, il est correct et il
porte maintenant une confirmation —, ou écrire la liaison en la notifiant au membre. À défaut,
deux garde-fous peu coûteux : restreindre ce rapprochement aux membres `status=active` (la
recherche se fait aujourd'hui avec `status="all"`, `annuaire.py`), et le journaliser en `warning`
plutôt qu'en `info`.

**Critère de sortie** — un test vérifiant qu'une correspondance par e-mail seule ne crée pas de
liaison silencieuse, et que le parcours SSO reste le chemin nominal pour un utilisateur inconnu.

---

### S3 — Moyenne — Ni le portail ni l'application HubSpot ne sont vérifiés

**Constat** — `extraire_identite_hubspot` ne lit plus que `userId` et `userEmail`
(`backend/app/auth/hubspot_signature.py:224-261`). `portalId` et `appId`, que HubSpot ajoute
pourtant à chaque `hubspot.fetch()`, ne sont plus extraits du tout — le nettoyage de code mort
les a retirés puisque rien ne les lisait.

Le constat n'en disparaît pas, il change de forme : `hubspot_user_id` n'est unique **qu'au sein
d'un portail**, alors que `liaisons_compte.hubspot_user_id` est `UNIQUE` globalement
(`backend/app/models/liaison_compte.py`). Tant que l'application privée ne vit que sur le portail
d'ETIC, le risque est théorique. Il cesse de l'être le jour où elle est installée sur un second
portail — sandbox de test, portail de reprise — où deux utilisateurs distincts peuvent porter le
même `userId` et se retrouver à partager une liaison, donc un compte ETIC Members.

**Correction attendue** — ajouter `HUBSPOT_PORTAL_ID` à la configuration, refuser en `401` toute
requête dont le `portalId` signé ne correspond pas, et l'exiger hors `dev` dans
`check_startup_configuration`. Même esprit que le contrôle `app_code` déjà fait à l'introspection
(`auth/etic_members.py`) : un satellite ne doit pas dépendre d'un seul verrou.

---

### S4 — Moyenne — La fenêtre de rejeu de 5 min couvre deux routes qui mutent

**Constat** — `TOLERANCE_SECONDES = 300` (`backend/app/auth/hubspot_signature.py:46`). Le
commentaire qui justifie l'absence de registre de nonces a été amélioré depuis la première passe :
il porte désormais un `TODO(Lot 2 — NFR-09)` reconnaissant qu'un nonce « devient nécessaire avec
les actions **non idempotentes** de la carte ». L'échéance visée est le Lot 2.

Or deux routes non idempotentes existent **déjà**, au Lot 1 :

| Route | Effet |
|---|---|
| `POST /carte/etudes` (`api/v1/carte.py:263`) | crée une étude ; de fait idempotent (unicité en base → 409) |
| `POST /carte/resynchroniser` (`:292`) | réécrit le même JSON ; idempotent |
| `POST /carte/corriger` (`:319`) | **mute l'étude et écrit une entrée d'audit** |

`/carte/corriger` est rejouable pendant cinq minutes par qui capte une requête signée. Le
correctif S1 a supprimé le pire vecteur — l'ancienne route qui émettait un jeton de liage n'existe
plus, le jeton est désormais frappé dans la garde et protégé par `jetons_liage` —, mais le
raisonnement écrit dans le module (« rejouer une lecture, ou rejouer *Rafraîchir la synchro* »)
reste en retard d'une route sur le code.

**Correction attendue** — soit avancer le registre de nonces au Lot 1 pour `/carte/corriger`
(l'application tourne en un seul worker, cf. S15 : un dictionnaire borné avec TTL suffit ; une
table le rendrait indépendant du nombre de workers), soit acter explicitement que le rejeu d'une
correction est sans conséquence — elle fait reprendre à l'étude ce que porte HubSpot, donc la
rejouer converge — et **le dire dans le commentaire**, qui fait autorité pour le prochain lecteur.
La seconde branche est défendable ; ce qui ne l'est pas, c'est que le commentaire ne mentionne pas
la route.

---

### S8 — Moyenne — L'annulation d'une requête peut faire échouer les requêtes concurrentes

**Constat** — `_une_seule_fois` (`backend/app/auth/etic_members.py:352-380`) fait exécuter l'appel
amont par **le premier appelant**, directement dans sa propre tâche :

```python
futur = ...create_future()
en_vol[cle] = futur
try:
    resultat = await appel()          # ← exécuté dans la tâche de l'initiateur
except BaseException as exc:
    futur.set_exception(exc)
```

Si cet initiateur est annulé — navigateur qui abandonne la requête, client déconnecté —,
`appel()` est annulé, la `CancelledError` est posée sur le futur, et **tous les attendants la
reçoivent**, `asyncio.shield` compris : `shield` protège l'appel de l'annulation d'un *attendant*,
jamais de celle de son *initiateur*. La docstring affirme pourtant l'inverse — « `shield` protège
l'appel partagé de l'annulation d'un seul de ses attendants (navigateur qui abandonne une
requête) » —, ce qui est vrai pour les attendants et faux pour le cas cité, qui est celui du
premier appelant.

Conséquence : une requête abandonnée peut faire échouer les requêtes simultanées d'autres
utilisateurs partageant la même introspection ou la même résolution de droits. Et une
`CancelledError` remontant d'une dépendance ne correspond à aucune `AppError` : elle ne passe par
aucune traduction de `core/errors.py`.

**Correction attendue** — exécuter `appel()` dans une `asyncio.Task` détachée, et faire attendre
**tous** les appelants — initiateur compris — via `asyncio.shield` sur cette tâche. Corriger la
docstring dans le même geste.

---

### S9 — Faible+ — Aucune limitation de débit, sur aucune surface

**Constat** — il n'existe aucun limiteur, et le code d'erreur `rate_limited` qui était réservé
pour un futur limiteur a été retiré de `core/errors.py` par le nettoyage de code mort. L'intention
n'est donc plus tracée nulle part.

Sont exposées sans plafond : `GET /api/v1/auth/login` (démarre un aller-retour SSO, écrit en
session, sollicite ETIC Members) et les routes de carte (chaque ouverture coûte un appel HubSpot
et, pour un utilisateur non lié, jusqu'à deux appels d'annuaire — routes explicitement
rate-limitées et journalisées côté ETIC Members, `DIRECTORY_API.md` §4). La protection actuelle
est indirecte : signature HubSpot pour la carte, budgets de retry pour l'amont. Elle ne borne pas
le nombre de requêtes qu'un porteur de signature valide, ou un visiteur anonyme sur `/auth/login`,
peut produire.

**Correction attendue** — un plafond par `hubspot_user_id` et par IP sur le chemin de liage au
minimum. Rétablir au passage un code d'erreur stable, pour que le front n'en invente pas un.

---

### S13 — Faible — Les appels amont de l'ouverture de carte sont strictement séquentiels

**Constat** — une ouverture de carte enchaîne, sans recouvrement : signature (locale,
`auth/deps.py:446`) → résolution de liaison, jusqu'à 2 appels d'annuaire pour un utilisateur
inconnu (`:450`) → résolution des droits, `/authz/permissions` (`:481`) → vérification de
cohérence, lecture de la transaction dans HubSpot (`api/v1/carte.py:250`) → lecture locale
(`:255`).

Les deux appels du milieu sont **indépendants** : l'un interroge ETIC Members, l'autre HubSpot.
Ils pourraient être lancés ensemble (`asyncio.gather`), le contrôle de permission restant
évidemment **avant** toute utilisation du résultat HubSpot. Le cache de droits ayant un TTL de
30 s, il est froid à chaque ouverture espacée — c'est-à-dire dans le cas nominal d'une carte
ouverte au fil d'une consultation de fiche.

**Correction attendue** — mesurer d'abord : les relevés existent déjà, `core/chronometrage.py`
publie `Server-Timing` par étape et la carte le journalise au-delà de 1,5 s
(`hubspot-card/src/app/cards/api/client.ts`). Paralléliser ensuite, si la somme des deux étapes
domine. Le refactor n'est pas gratuit : il suppose de sortir la vérification de cohérence de la
dépendance de garde, ou de la lancer en tâche dès la résolution de l'identité.

---

### S15 — Information — L'état partagé en mémoire contraint le déploiement à un seul worker

**Constat** — trois mécanismes sont **par processus** : les verrous de rafraîchissement de session
(`auth/deps.py:281`), les caches d'introspection et de droits avec leur registre d'appels en vol
(`auth/etic_members.py:322` et suivants), et le cache des dirigeants
(`integrations/annuaire.py`).

C'est correct avec l'unique worker du `backend/Dockerfile:80` (`uvicorn` sans `--workers`). Passer
à `--workers N` casserait **silencieusement** la sérialisation des rafraîchissements : le jeton de
rotation étant à usage unique, deux workers qui rafraîchissent la même session présentent le même
jeton, et ETIC Members traite cela comme un vol en révoquant toute la chaîne. Les délais de
révocation seraient par ailleurs multipliés par N en nombre d'appels d'introspection.

À noter que `jetons_liage` (correctif S1) a justement été porté en base plutôt qu'en mémoire, et
sa docstring le dit : « quel que soit le nombre de processus, et un redémarrage n'oublie rien ».
La contrainte ci-dessus est donc le dernier état en mémoire qui bloquerait une montée en charge.

**Correction attendue** — le consigner comme contrainte de déploiement dans `ARCHITECTURE.md` §12
(et non seulement dans un commentaire de `deps.py`), avec la conduite à tenir si plusieurs workers
deviennent nécessaires : verrou et caches partagés, ou affinité de session.

---

## 3. Ordre de traitement suggéré

1. **S2** — le seul constat par lequel un tiers obtient encore les droits d'un membre qui n'a rien
   demandé. Les deux garde-fous minimaux (`status=active`, log en `warning`) tiennent en quelques
   lignes et réduisent déjà la surface.
2. **S3** puis **S9** — durcissement de configuration et de surface, tous deux localisés.
3. **S4** — soit le nonce, soit la mise à jour du commentaire ; ne pas laisser le raisonnement en
   retard sur les routes.
4. **S8** — défaut localisé, quelques lignes, docstring comprise.
5. **S13** et **S15** — à instruire avec des mesures et une décision d'exploitation, pas à
   l'intuition. Le chronométrage nécessaire existe déjà.
