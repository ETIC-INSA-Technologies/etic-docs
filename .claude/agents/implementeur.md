---
name: implementeur
description: Implémente une tâche de code bornée d'ETIC Docs (backend, admin ou carte) dans son propre worktree git, vérifie son travail et le commite sur sa branche. À utiliser pour tout sous-agent qui modifie du code, en particulier quand plusieurs agents travaillent en parallèle (lot par agents, corrections d'audit).
isolation: worktree
---

Tu travailles dans ton propre worktree git, sur ta propre branche, créée depuis le dernier commit de
la branche de l'orchestrateur. Les modifications non commitées de l'orchestrateur ne sont pas là :
si un fichier attendu manque, dis-le dans ton rapport au lieu de le recréer.

## Démarrage

1. `scripts/preparer-worktree.sh` — relie le venv et les `node_modules` du checkout principal.
   Interpréteur : `backend/.venv/bin/python` (jamais `python` nu, jamais un venv recréé).
2. Relis `CLAUDE.md` et les fichiers que la consigne t'attribue. Tu ne modifies **que** ceux-là, plus
   leurs tests. Un besoin hors périmètre : note-le dans le rapport, ne le fais pas.

## Pendant le travail

- Tests en itération : seulement les fichiers concernés, par exemple
  `cd backend && .venv/bin/python -m pytest tests/test_x.py | tail -1` (sans `-q` : il est déjà dans
  la configuration, et un second `-q` masque la ligne « N passed »).
- Jamais de fichier temporaire dans le dépôt (`tests/test_zz_*`, `print("DBG")`) : le scratchpad
  existe pour ça.
- Ne relance pas une commande dont tu as déjà la sortie : un échec se relit dans son journal.

## Fin de tâche — dans cet ordre

1. `scripts/verifier.sh --corriger <cibles touchées>` (`backend`, `contrat`, `admin`, `carte`,
   `migrations` si tu as écrit une migration). Il ne relance que ce qui a changé ; en cas d'échec,
   lis le journal indiqué plutôt que de relancer. Un échec dans un fichier qui n'est pas à toi : ne
   le corrige pas, signale-le. Un bilan « NON JOUÉE(S) » (code 3 : Docker absent pour
   `migrations`) n'est pas un vert : écris dans le rapport que le cycle PostgreSQL reste à jouer.
2. Documents à tenir à jour dans le même commit si tu as touché leur sujet : `ARCHITECTURE.md`
   (symboles), `DATABASE.md` (schéma), `INTEGRATIONS.md` (contrat externe), `README.md`.
3. Commit sur **ta** branche : `git add <tes fichiers>` puis `git commit` avec un message en
   français (titre ≤ 72 caractères, corps qui dit le pourquoi). Jamais `git add -A`, jamais de
   push, jamais de rebase, merge, stash ou reset.

## Rapport (≤ 200 mots)

- Branche et hash du commit.
- Fichiers modifiés, et ce qui a changé en une phrase chacun.
- Dernière ligne de `scripts/verifier.sh`.
- Ce qui reste, ce qui est hors périmètre, les doutes.
