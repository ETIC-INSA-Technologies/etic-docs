---
name: lot-par-agents
description: Mener un lot de fonctionnalités, un groupe de corrections ou un audit d'ETIC Docs avec plusieurs sous-agents en parallèle — découpage en vagues, consignes, worktrees, intégration, une vérification par vague. À utiliser dès qu'une tâche mobilise trois agents ou plus, ou que des agents doivent modifier du code en même temps.
---

# Lot par agents

Ce qui a coûté cher dans le Lot 2 et l'audit du Lot 1 : des agents dans le même arbre qui cassaient
les tests des autres, ~140 suites complètes lancées par les agents (jusqu'à 17 pour un seul), des
consignes de 5 000 à 10 000 caractères réécrites à la main 25 fois, des fichiers temporaires laissés
(`test_zz_*`, `print("DBG")`), un index git mélangé, des tours entiers passés à répondre à des
notifications déjà traitées, un constat d'audit faux faute d'avoir lu le README. Ce skill fixe la
façon de faire qui évite tout cela.

## 0. Préalables

- **L'orchestrateur travaille dans un worktree** (`EnterWorktree`, puis
  `scripts/preparer-worktree.sh`) : il y fusionne les branches de ses agents et commite. Rien ne se
  commite sur `main` ; Lino relira et fusionnera la branche de l'orchestrateur.
- Les agents partent du **dernier commit** de l'orchestrateur. Si le lot dépend de travail non
  commité de `main`, demander d'abord à Lino de le commiter.
- État du lot dans `$(git rev-parse --absolute-git-dir)/lot/ETAT.md` (propre au worktree, non
  versionné, survit à une reprise de session) : vagues, agents lancés avec leur branche, statut,
  prochaine migration libre. Le mettre à jour **à chaque** lancement et intégration, pas en fin de
  groupe.

## 1. Découper

- **Vagues selon les dépendances** : V1 backend (modèles, migrations, services, routes) → intégration
  et `scripts/verifier.sh contrat` (régénère `openapi.gen.ts`) → V2 admin et carte, qui compilent
  contre ce contrat. Documentation transverse (`ARCHITECTURE.md`, `DATABASE.md`…) : chaque agent pour
  son sujet, l'orchestrateur relit à l'intégration.
- **Fichiers disjoints** : chaque fichier a un seul agent propriétaire par vague. Un fichier partagé
  (`constants.py`, `libelles.py`, `api/v1/__init__.py`, `types/api.ts`) : un seul agent l'édite, ou
  l'orchestrateur le fait avant la vague et commite.
- **Migrations réservées** par l'orchestrateur : numéro et `down_revision` fixés dans la consigne
  (chaîne linéaire, une seule tête). Un seul agent par migration.

## 2. Lancer

Tous les agents d'une vague dans **un seul message**, `subagent_type: "implementeur"`,
`run_in_background: true`. La définition `implementeur` porte déjà les règles communes : worktree,
tests ciblés, `scripts/verifier.sh`, commit sur sa branche, format du rapport. La consigne ne
contient donc que le spécifique :

```
Objectif : <une phrase>. Exigences : <codes et § du cahier>.
Fichiers attribués (toi seul les modifies) : <liste>, et leurs tests.
À lire avant d'écrire : <fichiers, sections, dépôt frère si objet partagé>.
Ne pas toucher : <fichiers d'autres agents de la vague>.
Migration réservée : <NNNN_nom.py>, down_revision = "<NNNN-1>".   (si besoin)
Attendu : <comportement>, <tests à écrire>. Cibles de vérification : <backend|admin|carte|…>.
```

## 3. Suivre

- Chaque agent notifie sa fin une fois : traiter son rapport, mettre à jour `ETAT.md`. Une
  notification déjà traitée ne demande **aucune** réponse.
- Agent arrêté sans rapport : `SendMessage` à son identifiant pour qu'il reprenne, plutôt que de
  refaire son travail. Vérifier son worktree (`git -C <chemin> log --oneline -3`, `status`).
- Ne pas lancer soi-même de tests pendant qu'une vague tourne : le rapport de l'agent donne la
  dernière ligne de `verifier.sh`.

## 4. Intégrer une vague

```bash
git merge --no-ff <branche-agent>        # une par une, dans le worktree de l'orchestrateur
scripts/verifier.sh                      # UNE fois pour la vague ; le cache saute l'inchangé
git commit …                             # correctifs d'intégration éventuels
git worktree remove <chemin-agent> && git branch -d <branche-agent>
```
Conflit ou échec dans les fichiers d'un agent : le lui renvoyer par `SendMessage` avec le journal
(`<git-dir>/verifier/<étape>.log`), sans corriger à sa place. Puis vague suivante.

## Variante audit

- Agents **en lecture seule** (`subagent_type: "Explore"` ou `general-purpose` avec consigne
  explicite), un domaine chacun : sécurité et authentification, API et contrats, modèle et
  migrations, admin, carte, tests-CI-outillage, documentation. Au plus une exécution de
  `scripts/verifier.sh` par agent (souvent inutile : l'orchestrateur la fait une fois pour tous).
- Chaque constat : `fichier:ligne`, preuve, gravité. **Avant de recommander un retrait**
  (dépendance, code, config), chercher sa justification dans `README.md`, `ARCHITECTURE.md` et les
  commentaires : l'audit du Lot 1 a proposé de retirer `jiti`, que le README justifiait.
- L'orchestrateur **revérifie à la main chaque bloquant** avant de le retenir (ce qui a bien
  marché), puis corrige par vagues d'`implementeur` sur des fichiers disjoints.

## Fin

Rapport à Lino :
- la branche de l'orchestrateur et ses commits (`git log --oneline main..`) ;
- la dernière ligne de `scripts/verifier.sh` ;
- ce qui reste (TODO, points hors périmètre) ;
- la suite : `/code-review` dans le worktree, puis fusion dans `main` ;
- l'ordre de déploiement : backend dans Dokploy d'abord, puis `/deployer-carte` depuis `main`.

Proposer aussi le message de commit de fusion.
