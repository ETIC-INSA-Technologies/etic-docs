---
name: demo-locale
description: Lancer l'admin ETIC Docs en local avec des données de démo fictives (SQLite, AUTH_MODE=mock, sans PostgreSQL ni SSO) pour voir un écran avec des données, faire une capture Playwright ou vérifier visuellement un changement d'UI du frontend. À utiliser dès qu'il faut « voir » l'admin, pas pour les tests automatisés.
---

# Démo locale de l'admin

Navigateur → Vite `:5183` → proxy d'en-têtes `:8012` (`scripts/demo_proxy_mock.py`, ajoute
`X-Mock-*` : membre de démo avec `eticdocs.manage/write/read`) → API `:8011` sur une base
SQLite de démo (`backend/scripts/demo_locale.py`). Marche aussi depuis un worktree (vérifié :
`start` y sert le code du worktree, `status` affiche sa racine).

## Procédure

1. `scripts/demo-locale.sh start` (depuis la racine du dépôt ou du worktree) : réinitialise la
   base (7 études fictives 2519–2604 dont une CC et deux BC, 16 documents, 3 incohérences,
   balises, audit), lance les trois serveurs, attend qu'ils répondent, affiche l'URL.
   Idempotent : relancé, il garde ce qui tourne (et la base de l'API déjà active).
2. Vérification rapide sans navigateur :
   `curl -s http://127.0.0.1:5183/api/v1/etudes?limit=3` → 200 avec les études de démo.
3. Captures avec le MCP Playwright. Ses outils sont **différés** : les charger d'abord en un seul
   appel, `ToolSearch` `select:mcp__playwright__browser_navigate,mcp__playwright__browser_wait_for,mcp__playwright__browser_snapshot,mcp__playwright__browser_take_screenshot,mcp__playwright__browser_click,mcp__playwright__browser_close`
   (appelés sans ce chargement, ils échouent). Puis naviguer sur
   `http://127.0.0.1:5183/<page>` : `etudes`, `etudes/1`, `documents`, `incoherences`, `types-document`, `parametres`, `audit`.
   Attendre la fin du chargement avant de capturer (`browser_wait_for` sur un texte de la page,
   par ex. « éléments » pour une liste) : la première seconde n'affiche que des squelettes.
   Le fichier de capture doit être sous `.playwright-mcp/` (ex.
   `filename: ".playwright-mcp/etudes.png"`) ; le relire avec `Read` pour le voir.
4. Fin : `mcp__playwright__browser_close`, `scripts/demo-locale.sh stop`,
   `rm -rf .playwright-mcp/` (déjà ignoré par `.gitignore`, mais inutile à garder).

`scripts/demo-locale.sh status` donne l'état des ports et la racine qui a lancé la démo.
Journaux, PID et base : `${TMPDIR:-/tmp}/etic-docs-demo/` (`api.log`, `proxy.log`,
`vite.log`, `demo.db`).

## Pièges

- Port 5173 = ETIC Members : la démo est sur **5183** (`--strictPort`).
- Arrêter par port (`stop`, ou `fuser -k 5183/tcp`), **jamais** `pkill -f vite` : tue le shell.
- Une seule démo à la fois (ports fixes) : depuis un autre worktree, `stop` d'abord.
- `backend/.venv` ou `frontend/node_modules` absents : `start` appelle
  `scripts/preparer-worktree.sh` s'il existe, sinon indique les commandes d'installation.
- Tout ce qui interroge HubSpot ou ETIC Members (noms des contacts, contexte d'étude,
  resynchronisation, génération, liste des templates Drive) échoue : hôtes `.test`
  injoignables. Un encart d'erreur sur ces zones est normal, pas une régression.
- Modifier les données : éditer `ETUDES`/`DOCUMENTS` dans `backend/scripts/demo_locale.py`,
  puis `stop` + `start` (la base n'est recréée que si l'API était arrêtée).
- Pas de rechargement de l'API : un changement backend impose `stop` + `start` ; Vite, lui,
  recharge le front à chaud.
