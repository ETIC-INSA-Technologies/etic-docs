---
name: demo-locale
description: Lancer l'admin ETIC Docs en local avec des données de démo fictives (SQLite, faux ETIC Members, sans PostgreSQL ni vrai SSO) pour voir un écran avec des données, faire une capture Playwright ou vérifier visuellement un changement d'UI du frontend. À utiliser dès qu'il faut « voir » l'admin, pas pour les tests automatisés.
model: sonnet
---

# Démo locale de l'admin

Navigateur → Vite `:5183` → API `:8011` sur une base SQLite de démo
(`backend/scripts/demo_locale.py`). La connexion est le vrai SSO d'`etic_auth`, contre un faux
ETIC Members `:8013` (`scripts/faux_etic_members.py`) qui accepte aussitôt le membre courant :
« Membre de démo », avec `eticdocs.manage/write/read`. Marche aussi depuis un worktree (vérifié :
`start` y sert le code du worktree, `status` affiche sa racine).

## Procédure

1. `scripts/demo-locale.sh start` (depuis la racine du dépôt ou du worktree) : réinitialise la
   base (7 études fictives 2519–2604 dont une CC et deux BC, 15 documents dont un en cours de
   signature, 3 incohérences, 3 erreurs du journal, balises, audit), lance les trois serveurs, attend qu'ils répondent, dit quelle bibliothèque
   est servie, affiche l'URL et le bouton à cliquer (« Se connecter avec ETIC Members »).
   Idempotent : relancé, il garde ce qui tourne (et la base de l'API déjà active).
2. Vérification rapide sans navigateur (cookie dans un fichier, redirections suivies) :
   `curl -s -c /tmp/j -b /tmp/j -L -o /dev/null -w '%{url_effective}\n'
   'http://127.0.0.1:5183/api/v1/auth/login?suivant=/etudes'` → `…/etudes`, puis
   `curl -s -b /tmp/j http://127.0.0.1:5183/api/v1/auth/me` → le membre de démo.
3. Captures par le sous-agent `navigateur` (outil Agent, `subagent_type: "navigateur"` ; la
   session n'a pas de MCP Playwright). Lui donner les URL `http://127.0.0.1:5183/<page>` —
   `etudes`, `etudes/1`, `documents`, `incoherences`, `types-document`, `balises`,
   `parametres`, `audit`, `erreurs` —,
   et lui dire de cliquer d'abord « Se connecter avec ETIC Members » sur l'écran de connexion
   (le faux serveur répond sans écran), ce qu'il faut regarder, et le texte qui signale la fin
   du chargement (par ex. « éléments » pour une liste : la première seconde n'affiche que des
   squelettes). Il rend les chemins de ses captures sous `.playwright-mcp/` ; les relire avec
   `Read`. Plusieurs pages : un seul appel.
4. Fin : `scripts/demo-locale.sh stop`, puis `rm -rf .playwright-mcp/` une fois les captures lues
   (le navigateur, lui, est déjà fermé et nettoyé par l'agent).

`scripts/demo-locale.sh status` donne l'état des ports et la racine qui a lancé la démo.
Journaux, PID et base : `${TMPDIR:-/tmp}/etic-docs-demo/` (`api.log`, `members.log`,
`vite.log`, `demo.db`).

## Contre les sources locales d'etic-packages

Vite sert par défaut les **sources** du checkout d'etic-packages (`@etic-insa/ui` et
`@etic-insa/auth` ; mécanisme dans `frontend/vite.config.ts`) : une modification de la
bibliothèque se voit aussitôt, sans publication. Checkout cherché dans `ETIC_UI_SOURCES` (chemin
de `packages/ui/src`, comme pour ETIC Members), sinon `../etic-packages` à côté du dépôt (aussi
depuis un worktree). Il faut ses `node_modules` (`npm install` à sa racine) : sans eux, Vite
sert les paquets installés. `start` affiche la source retenue (« Bibliothèque : sources locales
… (branche commit) » ou « paquets npm installés (raison) »). `ETIC_UI_SOURCES=npm` force les
paquets ; changer de source impose `stop` puis `start`. `ETIC_AUTH_PYTHON=local` fait lire
`etic_auth` à l'API dans `packages/auth/python` (`PYTHONPATH`, rien d'installé dans le venv).
Build, tests et CI : toujours les paquets installés.

## Autres membres

Le faux ETIC Members change de membre courant à la demande, pour la connexion suivante :
`curl http://127.0.0.1:8013/_demo/membre/sans-droit` (page de profil, AUTH-08) ou `alumni`
(`/login?erreur=account_alumni`), `gestion` pour revenir. Se déconnecter puis se reconnecter.

## Pièges

- Port 5173 = ETIC Members : la démo est sur **5183** (`--strictPort`).
- Arrêter par port (`stop`, ou `fuser -k 5183/tcp`), **jamais** `pkill -f vite` : tue le shell.
- Une seule démo à la fois (ports fixes) : depuis un autre worktree, `stop` d'abord.
- `backend/.venv` ou `frontend/node_modules` absents : `start` appelle
  `scripts/preparer-worktree.sh` s'il existe, sinon indique les commandes d'installation.
- Un redémarrage du faux ETIC Members oublie toutes ses sessions : se reconnecter.
- Tout ce qui interroge HubSpot ou l'annuaire d'ETIC Members (noms des contacts, contexte
  d'étude, resynchronisation, génération, liste des templates Drive) échoue : hôtes `.test`
  injoignables, annuaire absent du faux serveur. Un encart d'erreur sur ces zones est normal,
  pas une régression.
- Modifier les données : éditer `ETUDES`/`DOCUMENTS` dans `backend/scripts/demo_locale.py`,
  puis `stop` + `start` (la base n'est recréée que si l'API était arrêtée).
- Pas de rechargement de l'API : un changement backend impose `stop` + `start` ; Vite, lui,
  recharge le front à chaud.
