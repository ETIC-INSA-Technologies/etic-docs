# Demande à ETIC Members — refonte du SSO satellite (jetons de rafraîchissement, `/authorize` serveur)

> **Mode d'emploi.** Ce fichier est un *prompt* : son contenu, à partir de « Contexte », est à coller
> tel quel dans une session de travail ouverte sur le dépôt **ETIC Members**
> (`/home/linov/etic_members`). Il est auto-portant : toutes les références sont côté ETIC Members.
>
> **Il remplace la version précédente de ce fichier**, dont le chantier 1 (lecture des droits d'un
> membre par identifiants d'application) a été livré par le commit `1778aa6`
> (`/api/ext/v1/authz/permissions`). Merci — ETIC Docs l'adopte tel quel. Ce prompt porte sur l'étape
> suivante : les deux faiblesses structurelles du SSO identifiées lors de l'audit du Lot 1 d'ETIC Docs.

---

## Contexte

Tu travailles sur **ETIC Members**. Le SSO satellite est **bien fait sur ce qu'il implémente** : code
à usage unique haché et revendiqué atomiquement, `redirect_uri` en correspondance exacte, aucun
oracle d'erreur, `aud` épinglé à l'application, permissions filtrées par application, révocation
réelle via l'introspection. Rien de tout cela ne doit bouger.

Il lui manque en revanche **la moitié « durée » d'OAuth2** et il place son point d'autorisation du
mauvais côté de la frontière. Deux chantiers structurels, séparables, dans cet ordre — puis un
contrat à trancher et une fonctionnalité qui en découle :

| Chantier | Nature | Ce que ça règle |
|---|---|---|
| **1 — Jetons de rafraîchissement** | fonctionnel, bloquant pour l'ergonomie des satellites | la coupure de session toutes les heures |
| **2 — `/authorize` côté serveur** | hygiène d'architecture | dépendance du SSO au SPA, CSP héritée, machine à états en `sessionStorage` |
| **3 — Sémantique et unicité de `hubspot_id`** | contrat + migration | un champ libre utilisé comme clé de rapprochement d'identité |
| **4 — Écriture retour de `hubspot_id` au nom du membre** | fonctionnel | le rapprochement automatique sans saisie admin, et sans lecture d'e-mail |

Règles de travail :

1. **Vérifie chaque constat avant d'agir.** Les `fichier:ligne` datent de la révision `1778aa6` et
   dériveront. Si un constat ne se reproduit pas, dis-le.
2. **Compatibilité ascendante obligatoire** sur `/api/ext/v1`. Un satellite qui n'a pas été mis à
   jour doit continuer à fonctionner à l'identique après chaque commit. Les ajouts sont additifs ;
   les changements de forme passent par une valeur par défaut.
3. **N'élargis pas.** En particulier : ne remplace pas le mécanisme de session de l'admin
   (Bearer en `localStorage`) — le chantier 2 en a besoin d'une *extension* étroite, pas d'une refonte.
4. **`/authz/permissions` reste.** Il répond à un besoin distinct (droits d'un membre sans utilisateur
   présent : carte CRM, webhook, tâche de fond) et il est documenté. Les jetons de rafraîchissement
   n'en font pas un doublon ; la doc doit expliquer la différence (voir chantier 1, § documentation).

---

## Chantier 1 — jetons de rafraîchissement

### Le problème

`APP_TOKEN_TTL_SECONDS = 3600` (`app/core/config.py:132`), sans jeton de rafraîchissement ni
renouvellement (`app/auth/app_tokens.py`, docstring : « no token table, no per-device revocation »).
Un satellite qui introspecte à chaque requête — ce que la doc lui demande — voit sa session mourir
au bout d'une heure et renvoie l'utilisateur en **navigation pleine page** vers `/authorize`. C'est
silencieux quand la session ETIC Members est vivante (`AuthorizePage.tsx` n'a pas d'écran de
consentement), mais ça perd tout travail non enregistré côté satellite.

L'apatridie des jetons d'accès est une propriété voulue — c'est elle qui fait de l'introspection le
point de révocation. **Elle est conservée** : le jeton d'accès reste un JWT d'une heure, introspecté.
Ce qui est ajouté, c'est un second jeton, **opaque et stateful**, dont la seule fonction est d'en
obtenir un nouveau sans repasser par le navigateur.

### Contrat attendu

**`POST /api/ext/v1/sso/token` — deux grants, un seul endpoint** (RFC 6749 §4.1.3 et §6) :

```jsonc
// Grant existant — inchangé, `grant_type` optionnel pour ne pas casser les satellites en place
{ "grant_type": "authorization_code", "code": "...", "redirect_uri": "..." }

// Nouveau grant
{ "grant_type": "refresh_token", "refresh_token": "..." }
```

Réponse, **additive** (`SsoTokenResponse`, `app/schemas/ext.py:38-44`) :

```jsonc
{
  "access_token": "...", "token_type": "Bearer", "expires_in": 3600,
  "refresh_token": "...",          // nouveau — TOUJOURS un nouveau jeton (rotation)
  "refresh_expires_in": 2592000,   // nouveau — secondes avant expiration absolue
  "member": { ... }
}
```

**`POST /api/ext/v1/sso/revoke`** (RFC 7009) : `{ "token": "<refresh_token>" }`, authentifié par
l'application, **toujours `200`** quel que soit l'état du jeton (pas d'oracle), révoque toute la
famille. C'est ce qu'un satellite appelle à la déconnexion.

### Conception

- **Table `sso_refresh_tokens`** (migration `0030_…`), sur le modèle de `SsoAuthorizationCode` :
  `id`, `token_hash` (via `satellite.hash_secret`, jamais le jeton en clair), `application_id`,
  `member_id`, `family_id` (UUID, partagé par toute la chaîne de rotation), `token_version`
  (instantané de `members.token_version` à l'émission), `issued_at`, `expires_at` (absolue),
  `used_at`, `replaced_by_id`, `revoked_at`. Index sur `token_hash` et `family_id`.

- **Émission** : à chaque échange de code réussi (`sso_service.exchange_code`), avec le jeton d'accès.
  Durée absolue `SSO_REFRESH_TOKEN_TTL_SECONDS`, défaut **30 jours** — aligné sur
  `SESSION_REMEMBER_ME_TTL_SECONDS` (`app/core/config.py:123`) : un satellite ne tient pas une
  session plus longtemps que l'admin lui-même. Réglage global d'abord ; une colonne par application
  seulement si un satellite en a un besoin démontré.

- **Rotation à chaque usage** (OAuth 2.1 §4.3.1 / RFC 6819 §5.2.2.3) : un rafraîchissement marque
  l'ancien jeton `used_at`, en émet un nouveau dans la **même famille**, et renvoie les deux jetons
  neufs. **La réutilisation d'un jeton déjà consommé révoque toute la famille** et s'audite
  (`sso.refresh_reuse_detected`) : c'est la détection de vol.

- **Fenêtre de grâce à la réutilisation — obligatoire, pas optionnelle.** Les satellites gardent
  leur session dans un cookie signé côté navigateur ; deux requêtes parallèles du même onglet
  portent le **même** ancien jeton. Sans grâce, la seconde déclenche la détection de vol et
  déconnecte l'utilisateur légitime — c'est le piège classique de la rotation. Pendant
  `SSO_REFRESH_REUSE_GRACE_SECONDS` (défaut **30 s**) après consommation, représenter le jeton
  consommé rend **la même réponse** que la première fois (même nouveau jeton, idempotent), sans
  révocation. Au-delà : révocation de la famille. Écris le test de concurrence correspondant.

- **Vérifications à chaque rafraîchissement**, dans cet ordre, toutes en `invalid_grant` uniforme
  (même hygiène que `exchange_code`, raison réelle au journal d'audit) : jeton connu et non révoqué ;
  non expiré ; `application_id` = application appelante ; membre existant et non `disabled` ;
  **`token_version` du jeton = `members.token_version` courant** — ainsi `POST /api/v1/auth/logout`
  (`app/api/v1/auth.py:185`, `bump_token_version`) et la désactivation coupent aussi les sessions
  satellites, sans nouveau mécanisme. La révocation d'une application est déjà couverte par
  `require_application`.

- **Purge** des lignes expirées ou révoquées depuis plus longtemps que la grâce, à l'occasion d'un
  échange, comme `_purge_stale_codes`.

- **Audit** : `sso.token_refreshed` (dédupliqué par famille, comme `sso.introspection_failed`),
  `sso.refresh_reuse_detected`, `sso.token_revoked`, `sso.refresh_failed` avec raison.

- **Débit** : `/sso/token` est déjà plafonné (`app/main.py`, `_RATE_LIMIT_RULES`). Ajoute
  `/sso/revoke` avec les mêmes valeurs.

- **Introspection et `/authz/permissions` : inchangés.**

### Tests attendus (`tests/test_sso.py` ou nouveau `tests/test_sso_refresh.py`)

- l'échange de code renvoie un `refresh_token` et l'ancien contrat sans `grant_type` fonctionne
  toujours à l'identique ;
- rafraîchissement nominal : nouveau jeton d'accès valide à l'introspection, nouveau jeton de
  rafraîchissement, ancien consommé ;
- **deux rafraîchissements concurrents avec le même jeton dans la fenêtre de grâce rendent la même
  réponse et ne révoquent rien** ;
- réutilisation hors grâce → `invalid_grant` **et** la famille entière est révoquée, y compris le
  jeton le plus récent ;
- jeton d'une autre application, expiré, révoqué, membre `disabled`, `token_version` incrémenté par
  un logout → `invalid_grant`, sans distinction dans la réponse ;
- `/sso/revoke` : `200` sur un jeton valide, inconnu, déjà révoqué ; après révocation, le
  rafraîchissement échoue ;
- purge : les lignes mortes disparaissent.

### Documentation

- `docs/etic-members-external/AUTHENTICATION.md` : §3.3 (l'échange rend désormais un jeton de
  rafraîchissement), **nouveau §3.x « Rafraîchir la session »** avec le piège de concurrence et la
  consigne « rafraîchir de façon proactive avant `exp`, sous verrou, une seule fois », §3.4 (rien ne
  change pour l'introspection), **§4 : ajouter un paragraphe qui positionne `/authz/permissions`
  face au rafraîchissement** — « droits d'un membre sans utilisateur présent » contre « continuer la
  session d'un utilisateur qui s'est authentifié » —, §5 contrats, §7 erreurs.
- `ARCHITECTURE.md`, section « SSO et API externe ».
- `admin-frontend/src/types/openapi.gen.ts` régénéré (`npm run gen:api`), sinon la CI échoue.

### Critère de sortie

Un satellite peut maintenir une session utilisateur pendant 30 jours sans navigation, uniquement par
rafraîchissements serveur-à-serveur ; une déconnexion ETIC Members ou une désactivation la coupe au
prochain rafraîchissement ; deux requêtes parallèles ne déconnectent jamais un utilisateur
légitime ; un jeton volé et rejoué hors grâce révoque tout ; les satellites non mis à jour ne voient
aucune différence.

---

## Chantier 2 — `/authorize` côté serveur

### Le problème

Le point d'autorisation est une **page React** (`admin-frontend/src/pages/AuthorizePage.tsx`) qui
appelle ensuite `POST /api/v1/auth/sso/authorize` (`app/api/v1/auth.py:189-210`). Conséquences :

- le SSO ne fonctionne que si le front admin est en ligne et que JS s'exécute — une dépendance que le
  protocole n'impose pas ;
- la page hérite de la CSP du SPA (`admin-frontend/nginx.conf:52,71`) ;
- la reprise après connexion et l'anti-boucle vivent en `sessionStorage`
  (`AuthorizePage.tsx:15,52`, `AuthCallbackPage.tsx:39-44`, `utils/ssoLoopGuard.ts`) — une machine
  à états côté navigateur là où une redirection serveur suffit.

### La contrainte qui change tout

La session admin ne voyage **qu'en `Authorization: Bearer`** (`app/auth/deps.py:60-72`), lue depuis
`localStorage` par le SPA. **Une navigation de navigateur ne porte aucun Bearer.** Un endpoint
serveur `/authorize` ne peut donc pas savoir qui est connecté — sauf à recevoir un **cookie**.

Il faut donc un cookie, et le choix est le suivant :

| Option | Ce que c'est | Verdict |
|---|---|---|
| **A — cookie SSO étroit** | un cookie HttpOnly posé à la connexion, **lu par le seul endpoint `/authorize`** (attribut `Path` restrictif) ; l'admin continue en Bearer | **retenue** : contenue, aucune surface CSRF nouvelle sur le reste de l'API |
| B — session cookie pour tout l'admin | remplacer le Bearer en `localStorage` par un cookie de session + protection CSRF | la bonne conception au jour zéro, mais c'est une refonte de tout `AuthContext` et de chaque appel — hors périmètre |

### Conception (option A)

- **Pose du cookie** dans la réponse de `POST /api/v1/auth/google/token` (`app/api/v1/auth.py:78`),
  et de son équivalent en `AUTH_MODE=mock`. Contenu : le **même jeton de session** que celui rendu
  dans le corps (aucun second format à maintenir, `verify_session_token` et `check_token_version`
  s'appliquent tels quels). Attributs : `HttpOnly; Secure; SameSite=Lax; Path=/api/v1/auth/sso;
  Max-Age=<TTL du jeton>`. Cookie **hôte** `auth.etic-insa.com` — pas d'attribut `Domain`. Le SPA
  (`admin.etic-insa.com`) est same-site, donc `Lax` suffit ; l'appel `fetch` correspondant doit
  passer `credentials: "include"` et la config CORS `allow_credentials` — vérifie que
  `ALLOWED_ORIGINS` reste une liste d'origines exactes, jamais `*`.
- **Suppression** du cookie dans la réponse de `POST /api/v1/auth/logout`.
- **Nouveau `GET /api/v1/auth/sso/authorize?app=&redirect_uri=&state=`** (navigation, réponses
  `302`) :
  1. validation des paramètres **avant toute redirection** — un `redirect_uri` hors liste blanche
     rend une erreur (page ou JSON), jamais un `302` vers l'URI non validée (règle existante de
     `issue_authorization_code`, à conserver) ;
  2. cookie présent et valide (`verify_session_token` + `check_token_version`, membre non
     `disabled`) → `issue_authorization_code` → `302` vers `redirect_url` ;
  3. cookie absent ou invalide → `302` vers `https://admin.etic-insa.com/login?resume=<URL de cet
     endpoint, complète>`. Côté SPA, `resume` est accepté **uniquement** s'il pointe sur
     `<VITE_API_BASE_URL>/auth/sso/authorize` — comparaison stricte d'origine et de chemin, sinon
     ignoré — puis `AuthCallbackPage` y navigue (`window.location.assign`) après connexion. Ça
     remplace `SSO_RESUME_KEY` et le `sessionStorage` ;
  4. **anti-boucle serveur** : la redirection vers `/login` porte `_sso_attempt=1` ; si l'endpoint est
     rappelé avec ce marqueur et toujours sans cookie (cookies bloqués), rendre une erreur explicite
     au lieu de rediriger à nouveau. `ssoLoopGuard.ts` disparaît ;
  5. **complétion de profil** (`AuthorizePage.tsx`, `needsProfile`) : c'est une règle produit, elle est
     conservée — déplacée en `302` vers la page de profil du SPA avec le même `resume`.
- **Transition** : garder `POST /api/v1/auth/sso/authorize` et la page `/authorize` du SPA **une
  version**, la page réduite à une redirection vers le nouvel endpoint avec les mêmes paramètres.
  Supprimer les deux au commit suivant, une fois les satellites basculés.
- **CSP** : l'endpoint est une réponse API, les en-têtes de `app/main.py:39-46` s'appliquent, y
  compris `frame-ancestors 'none'`. **À ne pas assouplir** — et à ne pas confondre avec un gain :
  ce chantier ne rend pas le SSO embarquable dans une iframe, Google refuse d'être framé de toute
  façon. Le gain est la robustesse, pas le framing.

### Tests attendus

- flux complet au `TestClient` avec cookie, **sans aucun Bearer** : `302` vers `redirect_uri` avec
  `code` et `state` ; le code s'échange ensuite normalement ;
- anonyme → `302` vers `/login?resume=…` avec l'URL exacte ; second passage marqué sans cookie →
  erreur, pas de `302` ;
- `redirect_uri` hors liste blanche → `400`, jamais de redirection ; `app` inconnue ou SSO désactivé →
  `404`/`403` comme aujourd'hui ;
- membre `disabled` → `403` ; `token_version` incrémenté → traité comme anonyme ;
- **le cookie n'est accepté par aucune autre route** : un appel à `/api/v1/me` avec le seul cookie
  → `401` (le `Path` le garantit côté navigateur, le test le garantit côté serveur) ;
- logout supprime le cookie.

### Documentation

- `docs/etic-members-external/AUTHENTICATION.md` §3.2 : l'URL d'autorisation devient
  `https://auth.etic-insa.com/api/v1/auth/sso/authorize` ; §3.1 schéma.
- `ARCHITECTURE.md`, section « SSO et API externe » et section sécurité (le cookie, son `Path`,
  pourquoi il n'ouvre pas de CSRF).
- `.env.example` si une variable apparaît.

### Critère de sortie

Un satellite obtient un code par une navigation vers l'API seule, front admin éteint, tant que le
membre a une session ; aucun état SSO ne subsiste dans `sessionStorage` ; l'ancienne URL fonctionne
encore une version.

---

## Chantier 3 — contrat — définir la sémantique de `hubspot_id`

**Constat.** `Member.hubspot_id` est un `String(64)` libre, réservé aux personnes
(`app/models/member.py:77`), saisi à la main (`admin-frontend/src/pages/members/MemberFormModal.tsx:286`),
**sans contrainte d'unicité** (`alembic/versions/0009_member_technical_ids.py:24`), documenté
seulement comme « identifiant exact / lookup inverse » (`DATABASE.md:78`,
`docs/etic-members-external/DIRECTORY_API.md:131`).

**Pourquoi ça compte.** ETIC Docs y compare le **HubSpot user id** — le siège CRM de l'utilisateur
connecté — via `/directory/members?hubspot_id=` pour lier automatiquement un utilisateur HubSpot à
un membre. Si les fiches contiennent un **contact id** HubSpot (autre espace d'identifiants), le
rapprochement ne matchera jamais et dégradera silencieusement vers l'e-mail, qui coûte le scope
`eticmembers.directory.contact` et laisse une trace de donnée personnelle.

**Attendu.** Le chantier 4 fixe la sémantique de fait : la valeur écrite sera le **HubSpot user
id**, numérique. Il faut donc, **avant** le chantier 4 :

1. l'écrire dans `DATABASE.md` et `DIRECTORY_API.md` — « identifiant d'utilisateur HubSpot (siège
   CRM), numérique, jamais un identifiant de contact » — et, si des fiches contiennent aujourd'hui
   autre chose, le dire et prévoir leur nettoyage ;
2. ajouter une **contrainte d'unicité partielle** (`WHERE hubspot_id IS NOT NULL`), migration
   `0031_…`, et traduire la violation en `409` sur le chemin admin
   (`app/services/members.py:462-465`, aujourd'hui sans capture d'`IntegrityError`) ;
3. valider le format à l'entrée (chiffres seulement — vérifie contre la documentation HubSpot en
   vigueur avant de figer l'expression), sur le chemin admin comme sur celui du chantier 4.

Si la nature du champ ne peut pas être confirmée, **le chantier 4 ne se fait pas** : remonte la
question plutôt que de laisser un satellite écrire dans un champ dont personne ne connaît le sens.

---

## Chantier 4 — écriture retour de `hubspot_id` au nom du membre

### Le besoin

ETIC Docs apprend le lien « utilisateur HubSpot n°X = membre n°Y » au moment du liage SSO depuis sa
carte CRM, et le garde pour lui seul. ETIC Members ne l'apprend jamais, et `hubspot_id` reste vide
tant qu'un admin ne l'a pas saisi à la main. Si ce lien est **réécrit dans l'annuaire** au moment du
liage, le rapprochement par `hubspot_id` devient réel pour tous les satellites, et ETIC Docs peut
**abandonner le rapprochement par e-mail** — donc le scope `eticmembers.directory.contact` et la
lecture d'e-mail qui va avec.

### Le point qui décide de tout : qui écrit

`hubspot_id` n'est pas une donnée de profil, c'est une **clé de rapprochement d'identité** : celui
qui la contrôle contrôle à quel membre un utilisateur HubSpot est attribué, donc ses droits dans
tout satellite qui parle à HubSpot. Une route d'écriture **à identifiants d'application seuls**
serait une escalade de privilège : un secret d'application qui fuit deviendrait un outil
d'usurpation sur tout l'annuaire. **Elle est exclue.**

L'écriture se fait **au nom du membre, sur sa propre fiche**, avec son jeton utilisateur : le
membre ne peut écrire que sur lui-même, et l'autorité vient de sa session SSO, pas du secret de
l'application. C'est le seul moment où le satellite dispose de ce jeton — juste après l'échange du
code — et c'est précisément le moment du liage.

### Contrat attendu

```
PATCH /api/ext/v1/me
X-Application-Code + X-Application-Secret + Authorization: Bearer <jeton utilisateur>
{ "hubspot_id": "12345678" }

200 → ExtMeResponse (la fiche à jour)                    — écrit, ou déjà égal (idempotent)
409 hubspot_id_already_set → ce membre porte déjà une AUTRE valeur ; un admin tranche
409 hubspot_id_taken       → un AUTRE membre porte déjà cette valeur ; anomalie à traiter
403 → l'application n'a pas le scope ; ou compte fonctionnel (champ réservé aux personnes)
422 → format invalide
```

### Conception

- **Dépendance** `get_ext_member` (`app/auth/ext_deps.py:64-88`) — Bearer obligatoire, audience
  épinglée à l'application appelante — **plus** un scope d'application dédié via
  `require_app_permission`, par exemple `eticmembers.directory.link` (nom à confirmer). Les deux
  conditions, pas l'une ou l'autre : le membre prouve qui il est, l'application prouve qu'elle est
  autorisée à relayer une identité HubSpot. Nouveau code de permission = `app/core/constants.py`
  **et** `seeds/seed_rbac.py` (garde-fou de dérive, `seeds/seed_rbac.py:163-170`).
- **Write-once.** `NULL` → écrit. Valeur identique → `200` sans écriture ni audit. Valeur
  différente → `409 hubspot_id_already_set`, **jamais d'écrasement** : l'admin reste seul à pouvoir
  corriger, par l'interface existante. Compte fonctionnel → `403` (`hubspot_id` est dans
  `PERSON_ONLY_FIELDS`).
- **Unicité** : s'appuie sur la contrainte du chantier 3. Capture l'`IntegrityError` au bord de
  l'écriture et traduis en `409 hubspot_id_taken` ; ne fais pas de `SELECT` préalable comme seule
  garde, deux liages concurrents passeraient.
- **Ce n'est pas un élargissement de `profile.update`.** `hubspot_id` reste hors de
  `SELF_EDITABLE_FIELDS` (`app/services/members.py:106`) : un membre ne peut toujours pas le saisir
  lui-même dans l'admin. La valeur n'est pas *choisie* par l'utilisateur, elle est *attestée* par le
  proxy HubSpot et relayée par une application autorisée — c'est ce que le scope représente, et
  c'est pourquoi le service doit être une fonction distincte, pas un cas de plus dans
  `update_own_profile`.
- **Audit** : `member.hubspot_id_linked`, `actor_member_id` = le membre **et** `application_id` =
  l'application, `new_value={"hubspot_id": …}` — même double attribution que `sso.token_issued`.
  Les refus `409` s'auditent aussi (`member.hubspot_id_link_refused`, avec la raison) : un conflit
  d'identifiant est une anomalie qu'un admin doit voir.
- **Débit** : `/api/ext/v1/me` n'est pas plafonné (lacune assumée en `app/main.py:176-178`, la
  route exige un Bearer). Même règle ici ; un appel par liage, ce n'est pas une surface.

### Tests attendus (`tests/test_ext_me.py` ou nouveau `tests/test_ext_me_link.py`)

- sans Bearer → `401` ; Bearer d'une autre application → `401` ; application sans le scope → `403` ;
- `NULL` → écrit, réponse à jour, une entrée d'audit portant membre **et** application ;
- valeur identique → `200`, **aucune** écriture, aucune entrée d'audit ;
- valeur différente → `409 hubspot_id_already_set`, la fiche est intacte, refus audité ;
- valeur portée par un autre membre → `409 hubspot_id_taken`, y compris en **concurrence** (deux
  écritures simultanées, une seule passe) ;
- compte fonctionnel → `403` ; format invalide → `422` ; membre `disabled` → `403` (déjà couvert par
  `get_ext_member`, à asserter quand même) ;
- l'admin peut ensuite modifier ou effacer la valeur par le chemin existant.

### Documentation

`docs/etic-members-external/AUTHENTICATION.md` : nouveau paragraphe en §3 (« Après l'échange :
inscrire l'identifiant HubSpot du membre »), avec le modèle d'autorité expliqué en deux phrases et
les codes `409`. `DIRECTORY_API.md` : renvoi depuis la ligne `hubspot_id`. `ARCHITECTURE.md`.
`openapi.gen.ts` régénéré.

### Critère de sortie

Un satellite porteur du scope et du jeton d'un membre inscrit son identifiant HubSpot une fois ;
la même requête rejouée ne change rien ; aucune requête ne peut écraser une valeur existante ni en
attribuer une déjà prise ; tout est audité avec les deux acteurs ; aucune route n'écrit ce champ
avec les seuls identifiants d'application.

---

## Exploitation (aucun code, mais bloquant pour ETIC Docs)

1. Application `eticdocs` (`POST /api/v1/applications`), `sso_enabled`, `redirect_uri` **exact**
   `https://docs.etic-insa.com/api/v1/auth/callback`.
2. Permissions `eticdocs.read` / `eticdocs.manage` (`POST /api/v1/permissions`), rattachées aux
   groupes. **Pas de seed** (`seeds/seed_rbac.py`, docstring) ; visibles de l'application par la règle
   du préfixe propre (`app/services/rbac.py:106-118`).
3. Scopes à rattacher à `eticdocs` : `eticmembers.directory.read`, `eticmembers.authz.read` (livré
   par `1778aa6`) et le scope du chantier 4. `eticmembers.directory.contact` **n'est plus requis**
   une fois le chantier 4 livré et ETIC Docs adapté ; le rattacher seulement pendant la transition,
   puis le retirer.

---

## Ce qu'il ne faut **pas** faire

- **Aucune exception `frame-ancestors`**, ni sur le SPA ni sur le nouvel endpoint. Voir chantier 2.
- **Ne pas rendre le code d'autorisation rejouable.** Sa consommation atomique reste ; le
  rafraîchissement est *la* voie pour obtenir un nouveau jeton, pas un rejeu du code.
- **Ne pas retirer ni modifier `/authz/permissions`.** Il est consommé.
- **Aucune route d'écriture de `hubspot_id` — ni d'aucun identifiant de rapprochement — à
  identifiants d'application seuls.** Voir chantier 4 : c'est une escalade de privilège, pas une
  commodité.
- **Ne pas allonger `APP_TOKEN_TTL_SECONDS`** pour « simplifier » : la courte durée du jeton d'accès
  est ce qui borne un vol ; c'est le jeton de rafraîchissement qui porte la durée.

---

## Vérifications

```bash
# backend/
python -m pytest -q tests/test_sso.py tests/test_sso_refresh.py tests/test_auth.py tests/test_ext_me_link.py   # itération
python -m pytest -q                                                                   # fin de tâche
ruff check app tests

# admin-frontend/
npm run gen:api && git diff --exit-code -- src/types/openapi.gen.ts
npm test && npm run lint && npx tsc -b
```

## Découpage en commits

1. **Chantier 1**, un commit : migration + modèle + service + les deux grants + `/sso/revoke` + audit
   + débit + tests + docs + `openapi.gen.ts`.
2. **Chantier 2**, deux commits : (a) cookie + nouvel endpoint + page SPA réduite à une redirection +
   tests + docs ; (b) plus tard, suppression de l'ancien endpoint et de la page.
3. **Chantier 3** : un commit (doc + migration d'unicité + `409` admin + validation de format), ou
   note d'arbitrage si la nature du champ ne peut pas être confirmée.
4. **Chantier 4** : un commit, **après** le chantier 3 (il s'appuie sur la contrainte d'unicité) :
   route + scope (constants **et** seed) + service + audit + tests + docs + `openapi.gen.ts`.
