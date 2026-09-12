# Adaptation d'ETIC Docs au SSO d'ETIC Members — deux phases

> **Mode d'emploi.** Ce fichier est un *prompt* à coller dans une session de travail ouverte sur
> **ETIC Docs** (`/home/linov/etic_docs`). Il accompagne `DEMANDE_ETIC_MEMBERS.md` et `AUDIT_LOT1.md`.
>
> Il est en **trois phases** :
> - **Phase A — maintenant.** ETIC Members a livré `GET /api/ext/v1/authz/permissions` (commit
>   `1778aa6` du dépôt frère). C'est ce qui débloque le lot A de l'audit (B2 → B3 → B1).
> - **Phase B — quand la refonte arrive.** ETIC Members livrera les jetons de rafraîchissement puis
>   `/authorize` côté serveur.
> - **Phase C — quand l'écriture retour arrive.** ETIC Members livrera `PATCH /api/ext/v1/me` pour
>   inscrire l'identifiant HubSpot du membre au moment du liage ; ETIC Docs abandonne alors le
>   rapprochement par e-mail.
>
> Les phases B et C sont indépendantes l'une de l'autre. Ne commence ni l'une ni l'autre avant que
> le chantier correspondant soit visible dans `/home/linov/etic_members` (`git log`), jamais sur la
> seule foi du prompt.

---

## Contexte

Tu travailles sur **ETIC Docs**. Applique `CLAUDE.md` : avant tout code qui touche l'auth, va lire
le dépôt frère (`/home/linov/etic_members`, lecture seule) — le contrat fait foi là-bas, pas dans
le miroir `docs/etic-members/`, qui est **en retard** (il n'a pas le §4 de `AUTHENTICATION.md`).
Première action de chaque phase : **resynchroniser le miroir** depuis
`/home/linov/etic_members/docs/etic-members-external/`.

Règles : revérifier chaque constat (les `fichier:ligne` datent de `8cefd89`), ne pas élargir, un
chantier n'est pas fini sans son test, aucun repli permissif.

---

## Phase A — adopter `/authz/permissions` (débloque B2, B3, B1)

### Le contrat livré

```
GET https://auth.etic-insa.com/api/ext/v1/authz/permissions?member_id=<uuid>
X-Application-Code / X-Application-Secret — aucun Authorization
200 → { member_id, status: "active"|"alumni"|"disabled", permissions: [...], is_superadmin }
403 → scope eticmembers.authz.read absent      404 → membre inconnu      422 → member_id invalide
```

Un `disabled` rend **`200` avec `permissions: []`**, pas une erreur : ETIC Docs doit afficher
« compte désactivé », pas une panne. Plafond : 120 req/min par IP, journalisé et dédupliqué par
(application, membre) côté ETIC Members — un cache court côté ETIC Docs est attendu.

### A1 — client

Dans `backend/app/auth/etic_members.py`, à côté d'`introspecter` (`:321`) :

- `async def droits_membre(self, membre_id: str) -> DroitsMembre` → `GET /api/ext/v1/authz/permissions`,
  en-têtes d'application seuls, résultat typé `(permissions: frozenset[str], is_superadmin: bool,
  status: str)`.
- **Cache module** de 30 s par `membre_id`, sur le modèle exact de `_cache_introspection`
  (`:215-245`), avec sa fonction de purge pour les tests. Pas de cache d'instance : le client est
  recréé par requête.
- `404` → erreur applicative explicite (liaison orpheline : le membre a disparu d'ETIC Members),
  pas un `502`.

### A2 — B2 : résoudre les droits de la carte

`backend/app/auth/deps.py:215-240`, `resoudre_droits_carte` :

- remplacer le `return frozenset(), False` par l'appel à `droits_membre(membre_id)` ;
- **supprimer la branche `jeton`** : il n'y a plus qu'un chemin, et il ne dépend plus d'un jeton
  qu'aucune requête de carte ne porte ;
- `status == "disabled"` → refuser avec un code d'erreur dédié que la carte sait afficher ;
  `alumni` → **décision à écrire** dans le code et dans `ARCHITECTURE.md` (recommandation : refuser,
  un ancien membre n'a pas vocation à agir sur des études) ;
- retirer le `TODO(Lot 1 — AUTH-06)` ; la question est tranchée.

Au passage, le rapprochement automatique cherche avec `status="all"`
(`backend/app/integrations/annuaire.py:261,279`) : avec `status` désormais dans la réponse des droits,
un membre `disabled` lié est refusé à la première requête. Laisse la recherche telle quelle, mais
**teste** ce cas.

### A3 — B3 : garder les lectures de la carte

`backend/app/api/v1/carte.py:70,87` — `/carte/contexte` et `/carte/documents` exigent
`PERMISSION_READ`. Corriger `backend/tests/test_carte.py:207-226`, qui entérine aujourd'hui le
contraire, pour asserter le `403`.

### A4 — B1 : exposer `permissions` à la carte

`CarteContexteOut` (`backend/app/schemas/carte.py`) porte `permissions: list[str]` ; le hook
`peutEcrire` (`hubspot-card/src/app/cards/hooks/useCarte.ts:180-183`) fonctionne alors sans autre
changement. Le reste de B1 (fraîcheur, intervenants, documents, `ecart_numero`) suit l'audit.

### A5 — deux corrections indépendantes d'ETIC Members, à faire dans la foulée

- **Retry sur `POST /sso/token`** (`backend/app/integrations/base.py:284-336`) : ce POST n'est pas
  idempotent — ETIC Members brûle le code à la première tentative, volontairement. Exclure les POST
  non idempotents du rejeu ; test : un timeout après consommation ne produit **pas** de second appel.
- **Identité HubSpot depuis le seul proxy (B5)** : `backend/app/auth/hubspot_signature.py:196-231`
  lit `hubspot_user_id` depuis la query string ou le corps JSON. La signature protège en transit,
  pas contre une valeur fabriquée par le code de la carte. N'accepter que la valeur injectée par le
  proxy HubSpot, avec un test qui rejette une identité fournie par le client. **C'est un prérequis
  dur de la phase C** : sans B5, un utilisateur pourrait faire inscrire un identifiant arbitraire
  dans l'annuaire.
- **Popup de liage (B4)** : remplacer `openIframeModal` par une vraie fenêtre. Le SSO ne sera
  **jamais** embarquable en iframe — ETIC Members sert `frame-ancestors 'none'` partout, Google
  refuse d'être framé, et la session ETIC Members vit en `localStorage`, partitionné dans une iframe
  tierce. Ce n'est pas une limitation temporaire ; la refonte de phase B ne la lève pas.

### A6 — documentation

- `docs/etic-members/AUTHENTICATION.md` : recopie fidèle depuis le dépôt frère (§4 inclus).
- `INTEGRATIONS.md:254-255` : ajouter `eticmembers.authz.read` (**requis**) ; corriger
  `eticmembers.directory.contact`, présenté comme conditionnel alors que le code l'exige toujours
  (`backend/app/auth/liaison.py:142-147`) — l'audit le relève, c'est le moment.
- `ARCHITECTURE.md` §5 : « les droits de la carte viennent de `/authz/permissions` ; l'identité vient
  de la signature HubSpot et de la liaison ; les deux sont distincts » — la doc d'ETIC Members insiste
  sur ce point, reprends-le.

### Tests de sortie de phase A

- un `manage` lié déclenche la resynchronisation depuis la carte ; un `read` lié reçoit `403` sur
  l'écriture et ne voit pas le bouton ; un principal sans permission reçoit `403` sur `/contexte` et
  `/documents` ; un `disabled` lié reçoit le code dédié ;
- ETIC Members indisponible (respx) → `502 external_service_unavailable`, aucune écriture, aucun
  audit ;
- le cache de droits est honoré (un seul appel sortant pour deux requêtes à 30 s d'intervalle) et
  purgé entre les tests.

---

## Phase B — s'adapter à la refonte du SSO

Deux livraisons distinctes côté ETIC Members. Chacune se vérifie par `git log` du dépôt frère avant
de commencer.

### B-1 — jetons de rafraîchissement

**Ce qui change dans le contrat.** `POST /api/ext/v1/sso/token` accepte `grant_type`
(`authorization_code` par défaut — l'ancien appel fonctionne toujours — ou `refresh_token`) et rend
en plus `refresh_token` et `refresh_expires_in`. Chaque rafraîchissement **fait tourner** le jeton :
l'ancien est consommé, un nouveau est rendu. Nouveau `POST /api/ext/v1/sso/revoke`. Introspection
inchangée.

**Le piège, à lire avant de coder.** La session ETIC Docs est un cookie signé côté navigateur
(`backend/app/auth/session.py`, `SessionMiddleware`). Deux requêtes parallèles du même onglet
portent le **même** ancien jeton de rafraîchissement. ETIC Members tolère une fenêtre de grâce de
30 s pendant laquelle rejouer le jeton consommé rend la même réponse — mais au-delà, la réutilisation
est traitée comme un **vol** et révoque toute la famille : l'utilisateur est déconnecté partout.
La discipline côté ETIC Docs est donc :

1. **rafraîchir de façon proactive**, dans `get_principal` (`backend/app/auth/deps.py:190-207`),
   quand `exp - now < 5 min` — pas seulement sur `active: false` ;
2. **sous verrou en mémoire** par identifiant de session (`asyncio.Lock`, dictionnaire module), pour
   qu'un seul rafraîchissement parte par processus ;
3. **une seule tentative** par requête ; en cas d'`invalid_grant`, purger la session et renvoyer
   `relancer_authorize` comme aujourd'hui — jamais de boucle.

**Ce qu'il faut faire.**

- Client (`backend/app/auth/etic_members.py`) : `echanger_code` lit les deux nouveaux champs
  (`JetonSSO` les porte) ; `rafraichir(refresh_token) -> JetonSSO` ; `revoquer(refresh_token)`.
  Les deux POST restent **exclus du retry** (A5).
- Session (`backend/app/auth/session.py`) : `CLE_REFRESH` à côté de `CLE_JETON` ; `ouvrir_session`
  et une nouvelle `renouveler_session` écrivent **toujours** le jeton de rafraîchissement le plus
  récent. `DUREE_SESSION_SECONDES` (`backend/app/main.py:47`, 12 h) devient le plafond réel de la
  session ETIC Docs : **décision** à écrire — recommandation : l'aligner sur `refresh_expires_in`
  (30 jours), la borne effective étant désormais le jeton de rafraîchissement, révocable côté
  ETIC Members. Le cookie est déjà `httponly`, `same_site="lax"`, `https_only` hors dev.
- Déconnexion (`/api/v1/auth/logout`) : appeler `revoquer` **avant** de purger la session ; une
  panne d'ETIC Members ne doit pas empêcher la purge locale.
- **La carte reste sur `/authz/permissions`.** Elle n'a pas besoin de jeton de rafraîchissement : la
  liaison porte le `member_id`, la route rend les droits, `status` porte la révocation. Mémoriser un
  jeton de rafraîchissement par liaison serait plus « canonique » (autorité issue du consentement de
  l'utilisateur) mais ajouterait une colonne chiffrée, une rotation persistée et un re-liage à
  expiration, pour un gain nul en sécurité effective. Écris cette décision dans `ARCHITECTURE.md` §5.

**Tests.** Rafraîchissement proactif à `exp - 4 min` ; rafraîchissement réactif sur `active: false` ;
**dix requêtes concurrentes avec le même cookie → un seul appel sortant, aucune déconnexion** ;
`invalid_grant` → session purgée, `relancer_authorize`, un seul appel ; logout → `revoquer` appelé
puis session purgée, y compris si `revoquer` échoue ; l'ancien contrat (réponse sans
`refresh_token`) ouvre toujours une session — ETIC Docs doit tolérer les deux tant que la transition
dure.

### B-2 — `/authorize` côté serveur

**Ce qui change.** L'URL d'autorisation passe de `https://admin.etic-insa.com/authorize` à
`https://auth.etic-insa.com/api/v1/auth/sso/authorize`. **Mêmes paramètres** (`app`, `redirect_uri`,
`state`) — vérifie-le dans le commit d'ETIC Members plutôt que de le supposer. L'ancienne URL est
maintenue une version, réduite à une redirection.

**Ce qu'il faut faire.**

- `ETIC_MEMBERS_AUTHORIZE_URL` (`backend/app/core/config.py:122`) : nouvelle valeur par défaut,
  `.env.example`, `README.md`, `INTEGRATIONS.md`. `url_authorize`
  (`backend/app/auth/etic_members.py:291`) ne change que si les noms de paramètres changent.
- Le `state` reste généré et vérifié côté ETIC Docs (`session.demarrer_flux_sso` /
  `verifier_state`) : rien à toucher.
- La popup de liage (A5) pointe sur `/api/v1/auth/login` d'ETIC Docs, qui redirige : aucun changement
  côté carte.

**Test.** Le `302` de `/api/v1/auth/login` vise la nouvelle URL avec les trois paramètres ; le
`callback` fonctionne à l'identique.

### B-3 — documentation

Resynchroniser le miroir `docs/etic-members/` ; `ARCHITECTURE.md` §5.1 (schéma du flux avec le
rafraîchissement) ; `INTEGRATIONS.md` (nouveaux appels, plafonds de débit) ; retirer toute mention
de la coupure horaire si elle existe.

---

## Phase C — inscrire `hubspot_id` dans l'annuaire au liage, et abandonner l'e-mail

**Prérequis, tous vérifiés avant de commencer :** B5 fait (A5) ; le liage par état à usage unique de
B4 en place (c'est lui qui rend l'identifiant HubSpot disponible au retour de la popup) ; et, dans
le dépôt frère, le chantier « écriture retour de `hubspot_id` » livré **avec** sa contrainte
d'unicité (`git log`, puis `docs/etic-members-external/AUTHENTICATION.md`).

### Le contrat livré

```
PATCH https://auth.etic-insa.com/api/ext/v1/me
X-Application-Code / X-Application-Secret + Authorization: Bearer <jeton utilisateur>
{ "hubspot_id": "<HubSpot user id>" }
200 → écrit, ou déjà égal (idempotent)
409 hubspot_id_already_set → ce membre porte une AUTRE valeur
409 hubspot_id_taken       → un AUTRE membre porte cette valeur
403 → scope absent, ou compte fonctionnel        422 → format invalide
```

L'écriture se fait **au nom du membre**, avec le jeton obtenu à l'échange du code. C'est voulu : un
satellite n'écrit jamais une clé de rapprochement avec son seul secret. Ne demande pas à ETIC Members
de variante à identifiants d'application ; elle a été refusée pour une raison de sécurité, pas de
commodité.

### C1 — client

`backend/app/auth/etic_members.py` : `async def inscrire_hubspot_id(self, jeton: str,
hubspot_user_id: str) -> None`, Bearer + en-têtes d'application. Les deux `409` deviennent deux
`IntegrationError` distinctes, typées, que le liage sait distinguer. La requête est idempotente
côté ETIC Members (même valeur → `200`) : elle **peut** rester dans la politique de retry,
contrairement à `POST /sso/token`.

### C2 — le liage écrit dans l'annuaire

Dans le flux de liage (`backend/app/auth/liaison.py`, `lier_par_sso` et le service
`liaisons_compte.lier_apres_sso` appelé par `backend/app/api/v1/carte.py:140-155`), à l'endroit où
le jeton d'accès et l'identifiant HubSpot sont tous deux connus :

1. **appeler `inscrire_hubspot_id` d'abord**, persister la liaison locale **ensuite** — jamais
   l'inverse : si l'annuaire refuse, ETIC Docs ne doit pas avoir déjà écrit une liaison qu'il
   devra défaire ;
2. `hubspot_id_taken` → **refuser le liage**. Deux membres pour un siège HubSpot, c'est une
   anomalie humaine, pas un cas à arbitrer en code. Code d'erreur dédié, message clair dans la
   carte, entrée d'audit ;
3. `hubspot_id_already_set` → **refuser aussi**, avec un code distinct. La fiche du membre dit un
   autre siège que celui qu'il utilise ; soit la saisie admin est fausse, soit la personne a deux
   comptes HubSpot — dans les deux cas un admin corrige la fiche, puis l'utilisateur relance le
   liage. C'est une **décision** : l'alternative (lier localement quand même) laisserait les deux
   systèmes en désaccord, ce que `CLAUDE.md` qualifie de bug. Écris-la dans `ARCHITECTURE.md` §5 ;
4. ETIC Members indisponible → `502`, aucune liaison persistée, l'utilisateur relance (NFR-06).

Le `hubspot_user_id` inscrit est **celui de la requête signée**, jamais une valeur du corps ni de
la session — B5 le garantit, ce chantier en dépend.

### C3 — supprimer le rapprochement par e-mail

Une fois l'écriture retour en place, un membre lie son compte **une fois**, puis
`/directory/members?hubspot_id=` le retrouve partout. Le rapprochement par e-mail
(`backend/app/auth/liaison.py:146-148`, `annuaire.chercher_par_email`, `CHAMPS_RAPPROCHEMENT_EMAIL`)
n'a plus de raison d'être, et il coûtait une lecture d'e-mail et une trace RGPD à chaque tentative.

- Retirer la branche e-mail de `_chercher_membre` et ses helpers ; `rapprocher_automatiquement`
  ne rapproche plus que par `hubspot_id`. Un utilisateur inconnu reçoit `account_link_required` et
  la popup — c'est le chemin nominal, pas un échec.
- **Retirer `eticmembers.directory.contact` de la configuration**, de `INTEGRATIONS.md:254-255`
  et de `.env.example`. Après bascule, demander à ETIC Members de le détacher de l'application.
- `INTEGRATIONS.md:395` (question ouverte n°4 sur la fiabilité de `hubspot_id`) : la fermer en
  renvoyant à ce chantier.

C'est une décision de périmètre : le prompt la prend par défaut parce que c'est ce qui rend
l'écriture retour utile. Si l'e-mail doit être conservé comme repli, dis-le explicitement et garde
le scope — mais alors un membre rapproché par e-mail n'aura jamais son `hubspot_id` inscrit (il n'y a
pas de jeton utilisateur sur ce chemin), et l'incohérence restera.

### C4 — tests de sortie

- liage nominal : `PATCH /me` reçoit le `hubspot_user_id` **de la requête signée**, puis la liaison
  locale est persistée ; audit `compte.liage` ;
- `hubspot_id_taken` et `hubspot_id_already_set` → codes distincts, **aucune** liaison persistée,
  audit du refus ;
- `502` d'ETIC Members à l'inscription → aucune liaison persistée ;
- valeur déjà égale côté annuaire → liage normal (l'idempotence est côté ETIC Members, mais le
  test le prouve de bout en bout) ;
- rapprochement automatique : un membre dont `hubspot_id` est renseigné est lié sans popup ; un
  inconnu reçoit `account_link_required` ; **aucun appel sortant ne porte `search=`** ni ne demande
  le champ `email` (garde de non-régression sur la suppression de C3) ;
- une identité HubSpot fournie dans le corps ou la query, et non par le proxy, est rejetée avant
  toute inscription (B5).

### C5 — documentation

Miroir `docs/etic-members/` resynchronisé ; `ARCHITECTURE.md` §5 (le liage inscrit l'identifiant,
les deux refus, l'abandon de l'e-mail) ; `INTEGRATIONS.md` (scopes, appels, question n°4 fermée) ;
`DATABASE.md` §RGPD si la revue mentionnait la lecture d'e-mail.

---

## Ce qu'il ne faut **pas** faire

- **Aucun repli permissif** : une panne de `/authz/permissions` est un `502`, pas des droits vides
  ni des droits devinés.
- **Ne pas stocker de jeton de rafraîchissement pour la carte** (voir B-1) sans avoir d'abord
  renversé la décision écrite.
- **Ne pas rafraîchir sans verrou ni sans seuil proactif** : c'est la garantie contre la
  déconnexion en cascade.
- **Ne pas rétablir `openIframeModal`** sous prétexte que `/authorize` devient une route API.
- **Ne pas inscrire `hubspot_id` avant B5**, ni depuis une valeur qui ne vient pas du proxy HubSpot.
- **Ne pas persister la liaison locale avant la réponse de l'annuaire**, ni sur un `409`.

## Vérifications

```bash
# backend/
python -m pytest -q tests/test_auth_carte_liaison.py tests/test_carte.py tests/test_auth_admin.py
python -m pytest -q && ruff check app tests && ruff format --check .

# frontend/
npm test && npm run typecheck && npm run lint
PYTHON=<interpréteur du backend> npm run gen:api && git diff --exit-code

# hubspot-card/src/app/cards/
npm run lint && npm run typecheck
```
