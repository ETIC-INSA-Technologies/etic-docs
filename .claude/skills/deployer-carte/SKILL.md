---
name: deployer-carte
description: Déployer la carte HubSpot d'ETIC Docs — `prod` (défaut) sur le portail de production 8632125, `dev` sur le compte de test développeur. Garde-fous (en prod : checkout principal sur main, arbre commité, contrat backend déjà poussé), contrôles, `hs project upload`, numéro de build. À utiliser quand l'utilisateur demande de « déployer », « uploader » ou « mettre en prod » la carte, ou après fusion dans main d'une branche qui modifie `hubspot-card/` ; `dev` quand il demande de la mettre sur le compte de test. « Mettre à jour la carte » seul est d'abord une demande de code, pas de déploiement.
argument-hint: "[prod|dev]"
model: sonnet
---

# Déployer la carte HubSpot

Argument reçu : `$ARGUMENTS` — `prod` ou rien : production ; `dev` : compte de test. Toute autre
valeur : s'arrêter et demander à l'utilisateur laquelle des deux.

| | `prod` | `dev` |
|---|---|---|
| Compte | `etic-insa-technologies`, **8632125** | compte de test développeur (étape 0) |
| Effet de l'upload | **production directe** (auto-deploy, pas un sandbox) | le compte de test seul |
| Depuis | checkout principal, `main`, tout commité | n'importe quelle branche, worktree compris |
| Garde-fous bloquants (§ 1) | 1 à 4 | 4 seulement |

Autorisé sans redemander, dans les deux modes, sauf si un garde-fou bloque. Jamais
`hs project delete` ni suppression de build. L'autorisation tient à la règle
`Bash(hs project upload:*)` de `.claude/settings.json`, résolue avant le classifieur du mode
auto (qui refuse sinon tout déploiement en production) : ce texte seul n'accorde rien. Elle
vaut hors de ce skill aussi — les garde-fous du § 1 ne tiennent qu'à leur application ici.

## 0. Compte visé

- `prod` : `COMPTE=8632125`.
- `dev` : le compte de test est celui que `hs account list` marque `[test account]`
  (aujourd'hui `compte-de-test-etic-docs`, 52197696).
  ```bash
  hs account list | grep '\[test account\]'
  ```
  Exactement une ligne : `COMPTE=<son identifiant>`. Aucune (compte expiré après 90 jours sans
  appel d'API, ou CLI non authentifié dessus) ou plusieurs : s'arrêter et le dire à l'utilisateur. Ne
  jamais retomber sur 8632125, qui est le compte par défaut du CLI : `--account` est toujours
  passé explicitement.

## 1. Garde-fous — s'arrêter et le dire à l'utilisateur si l'un d'eux bloque

En `dev`, les garde-fous 1 à 3 ne s'appliquent pas : on y essaie justement ce qui n'est ni relu ni
fusionné, et la carte du compte de test ne parle pas au backend de production (§ 4).

1. **`prod` — checkout principal, sur `main`** : les deux à la fois.
   ```bash
   git rev-parse --show-toplevel     # = premier chemin de `git worktree list`
   git branch --show-current         # = main
   ```
   Dans un worktree, la branche n'est pas encore relue ni fusionnée : ne pas uploader en prod,
   écrire dans le rapport « carte à déployer après fusion dans main (`/deployer-carte`) ».
2. **`prod` — on n'expédie que du commité** : l'upload envoie le dossier tel qu'il est sur le
   disque, pas le commit (le build n° 17 a embarqué du code non commité). Doit être vide :
   ```bash
   git status --porcelain -- hubspot-card/
   ```
   Sinon, ne pas uploader et le dire à l'utilisateur (on ne commite pas sur `main` : c'est lui qui fusionne
   ou écarte ces modifications, qu'elles viennent de cette session ou d'une autre).
3. **`prod` — contrat backend** : un push sur `main` est redéployé en production par Dokploy dans
   la minute (backend et migrations) — `origin/main` est donc l'état de la prod. Si la carte lit
   un champ ou appelle une route que `origin/main` ne sert pas encore, elle casse en prod (aucun
   code de compatibilité, par principe). La route de la carte sert des schémas répartis dans tout
   `schemas/` (`carte`, `etude`, `generation`, `phasage`, et par import `document`, `etude_json`,
   `incoherence`…) :
   ```bash
   git fetch origin main
   git diff --quiet origin/main -- backend/app/api/v1/carte.py backend/app/schemas/ \
     || echo "contrat de la carte modifié depuis origin/main"
   ```
   S'il a changé, ne pas uploader : dire à l'utilisateur l'ordre — pousser `main` d'abord (le backend est en
   prod une minute après), carte ensuite.
4. **Rien d'interne dans l'UI** : aucun code d'exigence ni renvoi au cahier dans le texte affiché.
   ```bash
   grep -rnE '\b(ADM|NFR|MET|GEN|PHA|AUTH|DEP|INT|HUB)-[0-9]{2}\b|§ ?[0-9]' \
     hubspot-card/src/app/cards --include='*.tsx' --include='*.ts' --exclude-dir=node_modules \
     --exclude='*.test.ts' --exclude='*.test.tsx' --exclude-dir=test-utils \
     | grep -vE ':[0-9]+:\s*(//|\*|/\*|\{/\*)' | grep -v '\*/'
   ```
   Les commentaires et les tests sont filtrés (les codes y sont permis) : tout résultat restant est
   a priori une chaîne affichée, à corriger (dans une tâche de code, pas ici) avant l'upload.

## 2. Contrôles

```bash
scripts/verifier.sh backend carte   # eslint, tsc, prettier --check, vitest de la carte ; pytest, dont
                                    # test_contrat_carte qui confronte le client de la carte à l'API
cd hubspot-card
hs project lint --install-missing-deps=false   # linter officiel HubSpot, n'installe rien
hs project validate --account "$COMPTE"        # validation de schéma côté HubSpot, ne crée rien
```
Les deux commandes `hs` ne modifient aucun fichier et ne créent pas de build. L'empreinte de
`backend : pytest` couvre `hubspot-card/src` : une carte modifiée rejoue bien `test_contrat_carte`.
Si le SDK installé ne correspond pas au lockfile (`npm ls @hubspot/ui-extensions` en erreur) :
`(cd hubspot-card/src/app/cards && npm ci)` puis relancer — dans un worktree relié à main, le dire
à l'utilisateur plutôt que d'installer (`scripts/preparer-worktree.sh`).

## 3. Upload

Appel Bash avec le paramètre **`timeout: 330000`** de l'outil (il coupe à 120 s par défaut ; un
`timeout 300` dans la commande ne l'empêche pas) :
```bash
cd hubspot-card && hs project upload --account "$COMPTE" -m "$MESSAGE"
```
- `prod` : `MESSAGE=$(git rev-parse --short HEAD)` — le build est rattaché au commit.
- `dev` : `MESSAGE="dev $(git rev-parse --short HEAD) $(git branch --show-current)"`, suivi de
  ` +modifs` si `git status --porcelain -- hubspot-card/` n'est pas vide : le build dit ce qu'il
  contient vraiment.

Toujours depuis `hubspot-card/` (là où est `hsproject.json`), jamais depuis `src/app/cards/`.
`hs project deploy` ne sert qu'à redéployer un ancien build. Relever dans la sortie le numéro de
build et le statut de déploiement (`--json` rend `buildId`/`deployId` si besoin) ; en cas d'échec
de build, la cause est dans la sortie (`hs project logs` ne couvre pas les extensions
d'interface).

## 4. `dev` — ce que le build permet, et ce qu'il ne permet pas

La carte appelle `BASE_API_CARTE` (`config.ts`), c'est-à-dire **le backend de production**, qui
refuse une requête signée par l'app du compte de test (401, signature invalide) : déployée seule
sur le compte de test, la carte s'affiche en erreur. Ce n'est pas un échec du déploiement.

Le build sert de préalable à `hs project dev` (HubSpot exige un upload avant), que lance
`scripts/carte-locale.sh start` : la carte locale y est servie dans le compte de test, et ses
appels vont au backend local (`hubspot-card/README.md` § 4). Pour la voir rendue : `/voir-carte`.

Au premier upload sur un compte de test, l'app y est créée : l'installer et poser la carte sur la
fiche Transaction (`hubspot-card/README.md` § 6 et 7) — action de l'utilisateur, dans l'interface HubSpot
du compte de test.

## 5. Rapport

Une ligne : « Build n° N déployé (commit `<hash>`), portail 8632125 — rendu non vérifié
visuellement » en `prod` ; « Build n° N sur le compte de test `<COMPTE>` (`<message>`) —
préalable à `hs project dev`, la carte seule y appelle la production et s'y affiche en erreur »
en `dev` ; ou la raison du report et l'ordre à suivre. Ne jamais affirmer un rendu non vu :
le SDK accepte des propriétés que HubSpot ignore au rendu (build n° 15, `imageWidth`). « Rendu
vérifié » seulement si l'utilisateur l'a vu sur une fiche Transaction.
