---
name: deployer-carte
description: Déployer la carte HubSpot d'ETIC Docs en production (portail 8632125) — garde-fous (checkout principal sur main, arbre commité, contrat backend déjà poussé), contrôles, `hs project upload`, numéro de build. À utiliser quand Lino demande de « déployer », « uploader » ou « mettre en prod » la carte, ou après fusion dans main d'une branche qui modifie `hubspot-card/`. « Mettre à jour la carte » seul est d'abord une demande de code, pas de déploiement.
---

# Déployer la carte HubSpot

L'upload met **directement en production** (auto-deploy actif, portail `etic-insa-technologies`
8632125, pas un sandbox). Autorisé sans redemander, sauf si un garde-fou ci-dessous bloque.
Jamais `hs project delete` ni suppression de build.

## 1. Garde-fous — s'arrêter et le dire à Lino si l'un d'eux bloque

1. **Checkout principal, sur `main`** : les deux à la fois.
   ```bash
   git rev-parse --show-toplevel     # = premier chemin de `git worktree list`
   git branch --show-current         # = main
   ```
   Dans un worktree, la branche n'est pas encore relue ni fusionnée : ne pas uploader, écrire dans le
   rapport « carte à déployer après fusion dans main (`/deployer-carte`) ».
2. **On n'expédie que du commité** : l'upload envoie le dossier tel qu'il est sur le disque, pas le
   commit (le build n° 17 a embarqué du code non commité). Doit être vide :
   ```bash
   git status --porcelain -- hubspot-card/
   ```
   Sinon, ne pas uploader et le dire à Lino (on ne commite pas sur `main` : c'est lui qui fusionne
   ou écarte ces modifications, qu'elles viennent de cette session ou d'une autre).
3. **Contrat backend** : un push sur `main` est redéployé en production par Dokploy dans la minute
   (backend et migrations) — `origin/main` est donc l'état de la prod. Si la carte lit un champ ou
   appelle une route que `origin/main` ne sert pas encore, elle casse en prod (aucun code de
   compatibilité, par principe). La route de la carte sert des schémas répartis dans tout
   `schemas/` (`carte`, `etude`, `generation`, `phasage`, et par import `document`, `etude_json`,
   `incoherence`…) :
   ```bash
   git fetch origin main
   git diff --quiet origin/main -- backend/app/api/v1/carte.py backend/app/schemas/ \
     || echo "contrat de la carte modifié depuis origin/main"
   ```
   S'il a changé, ne pas uploader : dire à Lino l'ordre — pousser `main` d'abord (le backend est en
   prod une minute après), carte ensuite.
4. **Rien d'interne dans l'UI** : aucun code d'exigence ni renvoi au cahier dans le texte affiché.
   ```bash
   grep -rnE '\b(ADM|NFR|MET|GEN|PHA|AUTH|DEP|INT|HUB)-[0-9]{2}\b|§ ?[0-9]' \
     hubspot-card/src/app/cards --include='*.tsx' --include='*.ts' --exclude-dir=node_modules \
     | grep -vE ':[0-9]+:\s*(//|\*|/\*|\{/\*)' | grep -v '\*/'
   ```
   Les commentaires sont filtrés (les codes y sont permis) : tout résultat restant est a priori une
   chaîne affichée, à corriger (dans une tâche de code, pas ici) avant l'upload.

## 2. Contrôles

```bash
scripts/verifier.sh backend carte   # eslint + tsc + prettier --check de la carte ; pytest, dont
                                    # test_contrat_carte qui confronte le client de la carte à l'API
cd hubspot-card
hs project lint --install-missing-deps=false   # linter officiel HubSpot, n'installe rien
hs project validate --account 8632125          # validation de schéma côté HubSpot, ne crée rien
```
Les deux commandes `hs` ne modifient aucun fichier et ne créent pas de build.
Si `verifier.sh` annonce `backend : pytest` inchangé alors que la carte a changé (son empreinte
peut ne couvrir que `backend/`), rejouer le test du contrat à part :
`(cd backend && .venv/bin/python -m pytest tests/test_contrat_carte.py | tail -1)`.
Si le SDK installé ne correspond pas au lockfile (`npm ls @hubspot/ui-extensions` en erreur) :
`(cd hubspot-card/src/app/cards && npm ci)` puis relancer.

## 3. Upload

Appel Bash avec le paramètre **`timeout: 330000`** de l'outil (il coupe à 120 s par défaut ; un
`timeout 300` dans la commande ne l'empêche pas) :
```bash
cd hubspot-card && hs project upload --account 8632125 -m "$(git rev-parse --short HEAD)"
```
Le message `-m` rattache le build au commit. Toujours depuis `hubspot-card/` (là où est
`hsproject.json`), jamais depuis `src/app/cards/`. `hs project deploy` ne sert qu'à redéployer un
ancien build. Relever dans la sortie le numéro de build et le statut de déploiement (`--json` rend
`buildId`/`deployId` si besoin) ; en cas d'échec de build, la cause est dans la sortie
(`hs project logs` ne couvre pas les extensions d'interface).

## 4. Rapport

Une ligne : « Build n° N déployé (commit `<hash>`), portail 8632125 — rendu non vérifié
visuellement », ou la raison du report et l'ordre à suivre. Ne jamais affirmer un rendu non vu :
le SDK accepte des propriétés que HubSpot ignore au rendu (build n° 15, `imageWidth`). « Rendu
vérifié » seulement si Lino l'a vu sur une fiche Transaction.
