---
name: lot-par-agents
description: Mener un lot de fonctionnalités, un groupe de corrections ou un audit d'ETIC Docs avec plusieurs sous-agents en parallèle — découpage en vagues, consignes, worktrees, intégration, une vérification par vague. À utiliser dès qu'une tâche mobilise trois agents ou plus, ou que plusieurs agents doivent modifier du code en même temps.
---

# Lot par agents

Ce qui a coûté cher dans le Lot 2 et l'audit du Lot 1 : des agents dans le même arbre qui cassaient
les tests des autres, ~140 suites complètes lancées par les agents (jusqu'à 17 pour un seul), des
consignes de 5 000 à 10 000 caractères réécrites à la main 25 fois, des fichiers temporaires laissés
(`test_zz_*`, `print("DBG")`), un index git mélangé, des tours entiers passés à répondre à des
notifications déjà traitées, un constat d'audit faux faute d'avoir lu le README. Ce skill fixe la
façon de faire qui évite tout cela.

## 0. Préalables

- **Lot ou corrections : l'orchestrateur travaille dans un worktree** (`EnterWorktree`, puis
  `scripts/preparer-worktree.sh`) : il y fusionne les branches de ses agents et commite. Rien ne se
  commite sur `main` ; Lino relira et fusionnera la branche de l'orchestrateur. **Audit sans
  correction** : pas de worktree, l'orchestrateur reste sur `main` pour auditer l'arbre réel.
- Les agents partent du **dernier commit** de l'orchestrateur (`worktree.baseRef: "head"`). Si le
  lot dépend de travail non commité de `main`, demander d'abord à Lino de le commiter.
- Des **sous-agents** (outil Agent), pas une équipe d'agents.
- État du lot dans `$(git rev-parse --absolute-git-dir)/lot/ETAT.md` (propre au worktree, non
  versionné, survit à une reprise de session ; pour un audit sur `main`, voir « Variante audit ») :
  vagues, agents lancés avec leur branche, statut, prochaine migration libre. Le mettre à jour **à
  chaque** lancement et intégration, pas en fin de groupe. Un `ETAT.md` déjà présent au démarrage :
  c'est une reprise, repartir de son contenu.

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
- **`openapi.gen.ts` revient à l'orchestrateur** : les agents de V1 ne le régénèrent ni ne le
  commitent (le dire dans leur consigne) ; l'orchestrateur lance `verifier.sh contrat` après
  l'intégration de V1 et commite le fichier régénéré.
- **Au plus 3 `implementeur` en même temps** : au-delà, les suites de tests parallèles saturent la
  machine (agents tués le 27/09). Plus de travail : une vague de plus.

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
openapi.gen.ts revient à l'orchestrateur : ne pas lancer la cible contrat.   (V1)
Attendu : <comportement>, <tests à écrire>. Cibles de vérification : <backend|admin|carte|…>.
```

## 3. Suivre

- Chaque agent rend son rapport (message), puis sa fin arrive en notification : traiter le
  rapport, mettre à jour `ETAT.md` ; la notification qui suit ne demande qu'une ligne, sans relire
  ni relancer quoi que ce soit.
- Agent arrêté sans rapport : `SendMessage` à son identifiant pour qu'il reprenne, plutôt que de
  refaire son travail. Vérifier sa branche depuis son propre worktree (`git log --oneline -3
  <branche-agent>`) : depuis un worktree, le harnais refuse `git -C <autre worktree>`.
- Ne pas lancer soi-même de tests pendant qu'une vague tourne : le rapport de l'agent donne la
  dernière ligne de `verifier.sh`.

## 4. Intégrer une vague

```bash
git merge --no-ff <branche-agent>        # une par une, dans le worktree de l'orchestrateur
scripts/verifier.sh                      # UNE fois pour la vague ; le cache saute l'inchangé
git commit …                             # correctifs d'intégration éventuels
```
Conflit ou échec dans les fichiers d'un agent : le lui renvoyer par `SendMessage` avec le journal
(chemin donné par `verifier.sh`), sans corriger à sa place — son worktree doit donc encore exister.
Seulement quand la vague est verte : `git worktree remove <chemin-agent>` puis `git branch -d
<branche-agent>`, une commande git simple par appel (le harnais refuse les boucles et les
redirections vers un autre worktree) ; `--force` si seuls restent les liens `.venv` et
`node_modules`. Puis vague suivante.

## Variante audit

- Sur `main`, sans worktree. Dossier de l'audit, durable et commun à tous les worktrees :
  `$(git rev-parse --path-format=absolute --git-common-dir)/audit/<AAAA-MM-JJ>-<sujet>/` — y
  ranger `ETAT.md`, un rapport par agent (`<domaine>.md`) et la synthèse (`SYNTHESE.md`), jamais
  dans le scratchpad (vidé le 27/09) ni dans l'arbre de travail. Les audits passés sont là :
  `ls .git/audit/` avant d'en lancer un sur le même sujet.
- Agents `subagent_type: "auditeur"` (lecture seule ; il porte les exigences sur les constats :
  preuve, gravité, justification cherchée avant tout retrait). La consigne ne donne que le
  domaine, les fichiers à couvrir, les questions précises et le chemin du rapport. Domaines
  usuels : sécurité et authentification, API et contrats, modèle et migrations, admin, carte,
  tests-CI-outillage, documentation. `scripts/verifier.sh` : l'orchestrateur seul, une fois.
- L'orchestrateur **revérifie à la main chaque bloquant et chaque majeur** avant de le retenir,
  puis écrit la synthèse dans `SYNTHESE.md` du dossier de l'audit et en donne le chemin à Lino :
  il décide de la suite. Les corrections se font ensuite comme un lot (worktree, vagues d'`implementeur`).

## Fin

Rapport à Lino :
- la branche de l'orchestrateur et ses commits (`git log --oneline main..`) ;
- la dernière ligne de `scripts/verifier.sh` ;
- ce qui reste (TODO, points hors périmètre) ;
- la suite : `/code-review` dans le worktree, puis fusion dans `main` ;
- l'ordre de déploiement : un push sur `main` redéploie le backend (Dokploy, migrations
  comprises) ; `/deployer-carte` depuis `main` ensuite, une fois le backend en ligne.

Proposer aussi le message de commit de fusion.
