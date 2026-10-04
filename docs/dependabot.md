# Gérer les PR Dependabot

Ce guide s'adresse à un administrateur du dépôt GitHub `ETIC-INSA-Technologies`. Il
explique comment accepter ou refuser les mises à jour de dépendances proposées par Dependabot.

> **À retenir avant tout :** fusionner une PR dans `main`, c'est **mettre en production**. Dokploy
> redéploie l'application dans la minute qui suit chaque mise à jour de `main`. Une PR ne se fusionne
> donc que si sa CI est verte.

---

## 1. Ce que fait Dependabot ici

Dependabot surveille les dépendances du projet. Quand une nouvelle version sort, il crée une
**branche** `dependabot/…` et ouvre une **pull request** qui fait la mise à jour. Le réglage est
dans [`.github/dependabot.yml`](../.github/dependabot.yml) :

| Partie du projet | Branches | Fréquence | Max de PR ouvertes |
|---|---|---|---|
| Backend Python (`/backend`) | `dependabot/pip/…` | le lundi | 5 |
| Admin web (`/frontend`) | `dependabot/npm_and_yarn/frontend/…` | le lundi | 5 |
| Carte HubSpot | `dependabot/npm_and_yarn/hubspot-card/…` | le lundi | 3 |
| Actions GitHub de la CI | `dependabot/github_actions/…` | mensuelle | 3 |
| Images Docker (`Dockerfile`) | `dependabot/docker/…` | mensuelle | 3 |
| PostgreSQL (`docker-compose.yml`) | `dependabot/docker_compose/…` | mensuelle | 2 |

`npm_and_yarn` est simplement le nom que Dependabot donne aux dépendances JavaScript.

Les PR se lisent d'après leur titre :

- **`bump the …-mineur group`** : un **lot** de petites mises à jour (versions *minor* et *patch*)
  regroupées en une seule PR. Sans risque en général.
- **`bump <paquet> from X to Y`** avec un premier chiffre qui change (ex. `vitest from 4.1 to
  5.0`) : une **montée de version majeure**. Elle peut casser le code et demande une vraie
  vérification.
- Les **correctifs de sécurité** arrivent en PR séparées, sans attendre le lundi. Ils sont
  prioritaires.

Ces PR portent toutes le label `dependencies`, plus un label qui indique la partie concernée
(`frontend`, `backend`, `hubspot-card`, `docker`, `ci`).

**On ne supprime jamais une branche `dependabot/…` à la main** : c'est la PR qui se traite. Quand
une PR est fusionnée ou fermée, Dependabot supprime sa branche lui-même.

---

## 2. Trier une PR

Pour chaque PR, ouvrir l'onglet **Checks** (ou le bas de la PR). La CI y lance sept contrôles :
backend, contrat d'API, vulnérabilités, carte HubSpot, frontend, migrations, images Docker.

```
CI verte ?
├── non ─────────────────────────────► refuser (§4) ou confier à un développeur (§5)
└── oui
    ├── lot mineur ou correctif de sécurité ──────────────► accepter (§3)
    ├── montée majeure ─► lire le « Release notes » de la PR
    │                     ├── rien qui concerne le projet ─► accepter (§3)
    │                     └── doute ───────────────────────► demander à un développeur
    └── cas particulier (ci-dessous) ─────────────────────► suivre la règle du cas
```

**Cas particuliers :**

- **PostgreSQL (`postgres-XX-alpine`) qui change de version majeure** (ex. 17 → 18) : **toujours
  refuser**. La base de production tourne sur une version précise ; la changer est une opération
  de migration du serveur, pas une mise à jour de dépendance.
- **Image Python (`python-X.Y-slim`)** : la CI teste sur Python 3.12. Une montée de l'image change
  la version qui tourne en production, ce que les tests ne couvrent pas entièrement. À faire
  valider par un développeur.
- **Image Node ou nginx du frontend** : acceptable si le job « 6 · Images Docker » est vert.

---

## 3. Accepter une PR

1. Vérifier que la CI est **verte** sur le dernier commit de la PR.
2. Si GitHub signale que la branche est en retard sur `main` ou en conflit, commenter
   `@dependabot rebase` et attendre que la CI repasse.
3. Cliquer sur **Squash and merge**. L'application est redéployée dans la minute. Ce bouton est
   sur github.com, pas dans VS Code : onglet **Pull requests** du dépôt, ouvrir la PR, puis en bas
   de l'onglet « Conversation », flèche ▾ à côté du bouton vert « Merge pull request ».
4. Dependabot supprime la branche, puis met à jour les autres PR ouvertes si nécessaire.

**Une PR à la fois.** Plusieurs PR d'une même partie (par ex. deux PR du frontend) modifient le
même `package-lock.json`. Après la fusion de l'une, attendre que Dependabot remette les autres à
jour et que leur CI repasse au vert avant de fusionner la suivante.

Après une série de fusions, prévenir les développeurs : ils doivent faire `git pull` sur leur
`main` local avant de pousser leur propre travail.

---

## 4. Refuser une PR

On ne refuse pas une PR en la fermant simplement : Dependabot la reproposerait la semaine
suivante. On lui répond par un **commentaire** sur la PR, qui commence par `@dependabot` :

| Commentaire | Effet |
|---|---|
| `@dependabot ignore this major version` | ne plus proposer cette version majeure ; les suivantes le seront |
| `@dependabot ignore this minor version` | idem pour une version mineure |
| `@dependabot ignore this dependency` | ne plus jamais proposer ce paquet (à éviter) |
| `@dependabot close` | fermer sans rien ignorer : le cas se reposera à la prochaine version |

Pour une montée majeure qui casse la CI, la bonne réponse est presque toujours
`@dependabot ignore this major version`. La version majeure suivante sera reproposée, et le
problème aura peut-être disparu entre-temps.

Pour revenir en arrière : `@dependabot unignore <nom du paquet>`. Pour voir ce qui est ignoré :
`@dependabot show <nom du paquet> ignore conditions`.

Dans une PR de lot (`…-mineur group`), un paquet peut être retiré du lot avec
`@dependabot ignore <nom du paquet>`.

---

## 5. Quand un développeur corrige une PR

Parfois une montée de version est utile mais demande d'adapter le code. Un développeur peut alors
pousser ses corrections directement sur la branche `dependabot/…`. Dès que quelqu'un d'autre a
modifié la branche, **Dependabot ne la met plus à jour** : la PR est alors suivie comme une PR
ordinaire. `@dependabot recreate` repart de zéro, mais efface ces corrections.

---

## 6. Autres commandes utiles

| Commentaire | Effet |
|---|---|
| `@dependabot rebase` | remettre la PR à jour par rapport à `main` |
| `@dependabot recreate` | recréer la PR de zéro (efface les modifications manuelles) |
| `@dependabot merge` | fusionner automatiquement dès que la CI est verte |

`@dependabot merge` est pratique pour les lots mineurs, mais il fusionne, donc **déploie**, sans
attendre personne. À réserver aux lots dont on est sûr.

---

## 7. Réglages du dépôt conseillés

Dans **Settings → General → Pull Requests**, cocher **Automatically delete head branches**. Toute
branche est alors supprimée de GitHub après la fusion de sa PR.

Les alertes de sécurité sont dans l'onglet **Security → Dependabot alerts**. Chaque alerte renvoie
vers la PR de correctif quand elle existe.

---

## 8. Montées majeures déjà refusées

Ces montées ont été essayées le 4 octobre 2026 et refusées, car elles cassent la CI. Elles
pourront être reprises quand leur blocage sera levé :

| Montée | Blocage |
|---|---|
| TypeScript 7 (frontend) | `openapi-typescript`, qui génère `openapi.gen.ts`, ne fonctionne pas avec TypeScript 7 |
| TypeScript 7 (carte) | `typescript-eslint` n'accepte que TypeScript < 6.1 |
| `@eslint/js` 10 (carte) | exige ESLint 10, alors que la configuration ESLint de HubSpot exige ESLint 9 |
| PostgreSQL 18 (compose) | version majeure de la base de production : voir §2 |

Si Dependabot repropose l'une d'elles, vérifier d'abord dans les notes de version que le paquet
bloquant a bien été mis à jour.
