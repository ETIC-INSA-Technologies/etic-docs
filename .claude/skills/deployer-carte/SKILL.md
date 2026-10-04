---
name: deployer-carte
description: Déployer la carte HubSpot d'ETIC Docs en production (portail 8632125) après une modification de `hubspot-card/` — contrôles de la CI, garde-fous (branche, contrat backend, travail d'autres sessions), `hs project upload`, numéro de build. À utiliser en fin de tâche dès que la carte a changé, ou quand Lino demande de « mettre à jour la carte ».
---

# Déployer la carte HubSpot

L'upload met **directement en production** (auto-deploy actif, portail `etic-insa-technologies`
8632125, pas un sandbox). Autorisé sans redemander, sauf si un garde-fou ci-dessous bloque.
Jamais `hs project delete` ni suppression de build.

## 1. Garde-fous — s'arrêter et le dire à Lino si l'un d'eux bloque

1. **Branche** : on ne déploie que depuis le checkout principal, sur `main`.
   `git rev-parse --show-toplevel` doit être le checkout principal (premier de `git worktree list`).
   Dans un worktree, la branche n'est pas encore relue ni fusionnée : ne pas uploader, écrire dans le
   rapport « carte à déployer après fusion (`/deployer-carte`) ».
2. **Travail d'autres sessions** : `git status --porcelain -- hubspot-card/` ne doit lister que des
   fichiers modifiés par cette session. L'upload expédie tout le dossier, y compris le chantier d'un
   autre : sinon, demander.
3. **Contrat backend** : si la carte lit un champ ou appelle une route que le backend de prod ne sert
   pas encore, elle casse en prod (aucun code de compatibilité, par principe). Les routes de la
   carte (`api/v1/carte.py`) servent des schémas de **plusieurs** modules (`carte`, `etude`,
   `generation`, `phasage`…), et un schéma partagé change sans que `schemas/carte.py` bouge : le
   test couvre donc tout le dossier. Test :
   ```bash
   git fetch --quiet origin main
   git diff --stat origin/main -- backend/app/api/v1/carte.py backend/app/schemas/
   ```
   Sortie vide : le contrat n'a pas bougé. Sinon, lire le diff : s'il touche un champ ou une route
   que la carte lit (`hubspot-card/src/app/cards/api/types.ts`, `client.ts`), ne pas uploader et
   dire à Lino l'ordre — pousser et redéployer le backend dans Dokploy d'abord, carte ensuite. Un
   changement de schéma que la carte ne lit pas (admin seul) ne bloque pas : le dire en une ligne.
4. **Rien d'interne dans l'UI** : aucun code d'exigence ni renvoi au cahier dans le texte affiché.
   ```bash
   grep -rnE '\b(ADM|NFR|MET|GEN|PHA|AUTH|DEP|INT|HUB)-[0-9]{2}\b|§ ?[0-9]' \
     hubspot-card/src/app/cards --include='*.tsx' --include='*.ts' --exclude-dir=node_modules \
     | grep -vE ':[0-9]+:\s*(//|\*|/\*|\{/\*)' | grep -v '\*/'
   ```
   Les commentaires sont filtrés (les codes y sont permis) : tout résultat restant est a priori une
   chaîne affichée, à corriger avant l'upload.

## 2. Contrôles (ceux de la CI)

```bash
scripts/verifier.sh carte     # eslint + tsc + prettier --check, en cache si rien n'a changé
```
La cible `carte` rejoue aussi les tests backend qui lisent la carte (`test_contrat_carte.py` : le
miroir `types.ts` contre l'OpenAPI, `app-hsmeta.json` ; `test_stubs.py`) : un échec y signale une
carte qui ne correspond plus au backend du dépôt.
Si le SDK installé ne correspond pas au lockfile (`npm ls @hubspot/ui-extensions` en erreur) :
`(cd hubspot-card/src/app/cards && npm ci)` puis relancer.

## 3. Upload

```bash
cd hubspot-card && timeout 300 hs project upload --account 8632125
```
Toujours depuis `hubspot-card/` (là où est `hsproject.json`), jamais depuis `src/app/cards/`.
`hs project deploy` ne sert qu'à redéployer un ancien build. Relever dans la sortie le numéro de
build et le statut de déploiement ; en cas d'échec de build, la cause est dans la sortie (sinon
`hs project logs` n'aide pas : il ne couvre pas les extensions d'interface).

## 4. Rapport

Une ligne : « Carte déployée — build #N, portail 8632125 » ou la raison du report et l'ordre à suivre.
