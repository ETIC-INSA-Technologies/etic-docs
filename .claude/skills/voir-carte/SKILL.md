---
name: voir-carte
description: Vérifier dans une vraie fiche HubSpot (compte de test 52197696, navigateur headless) une fonctionnalité de la carte ETIC Docs une fois terminée — rendu, parcours cliqué, console. Contrôle final, après verifier.sh vert, avant la relecture et la question de fusion, puis recontrôle ciblé de chaque défaut corrigé ; pas pour développer la fonctionnalité (vitest couvre la logique). À utiliser quand une tâche a modifié l'interface de la carte ou le contrat qu'elle appelle, ou quand l'utilisateur demande de « voir la carte ».
model: sonnet
---

# Voir la carte dans HubSpot

Navigateur headless (agent `navigateur-hubspot`, session HubSpot enregistrée) → fiche Transaction
du compte de test → carte servie par `hs project dev` depuis le checkout courant → `local.json` →
relais signant `:8022` → API locale `:8021` (SQLite, `hubspot-card/README.md` § 4).

## Quand, et combien

Playwright est lent (~30 s et ~55 k jetons par passage d'agent, plus chaque capture) : c'est un
**contrôle de fin de fonctionnalité**, pas l'outil pour la construire.

- Avant : la fonctionnalité est **terminée**, ses tests vitest écrits, `scripts/verifier.sh` vert.
  Ce que vitest vérifie (textes, états, appels, erreurs) ne se revérifie pas ici : ne regarder que
  ce qu'il ne voit pas (mise en page réelle, rendu des composants HubSpot, enchaînement dans la
  fiche, console).
- **Premier passage complet** : tous les contrôles dans la même consigne.
- **Défaut trouvé : le corriger, puis le recontrôler**, autant de fois que nécessaire pour que la
  fonctionnalité soit juste — c'est le but du contrôle. Chaque recontrôle est **ciblé** sur ce
  qui a été corrigé (et ce que la correction a pu déplacer), pas un passage complet. Si le défaut
  peut s'écrire en test vitest, ajouter ce test d'abord : il le gardera corrigé sans navigateur.
  La carte locale est **arrêtée après chaque passage** et relancée pour le suivant : il n'y en a
  qu'une sur le poste, et une autre session attend peut-être son tour (~1 min de plus par
  recontrôle, plutôt qu'une carte gardée pendant toute la correction).
- Pas pour : l'admin (`/demo-locale`), un changement backend sans effet visible sur la carte, un
  changement de texte que vitest couvre déjà.

## Procédure

1. **Démarrer, depuis la racine du worktree** (une seule commande, ~1 min) :
   `scripts/carte-locale.sh start` — API, relais, `local.json`, puis `hs project dev` détaché sur
   le compte de test, qui sert la carte **de ce checkout**. `start --reinit` repart d'une base
   vide. Prérequis et échecs :
   - `.env.carte-test.local` absent ou incomplet → `hubspot-card/README.md` § 4 (action de l'utilisateur).
   - « HubSpot réclame un upload » (nouveau composant, `*-hsmeta.json` modifié) →
     `/deployer-carte dev`, puis relancer `start`.
   - Carte locale prise par un autre checkout (une seule à la fois sur le poste) : `start`
     **attend** qu'elle s'arrête, 4 min au plus (`CARTE_ATTENTE`, en secondes) — lancer la
     commande avec `timeout: 600000`. Ne jamais l'arrêter par `stop` : une autre session s'en
     sert. Toujours prise à l'échéance → `scripts/carte-locale.sh status`, et demander à l'utilisateur
     plutôt que forcer.
   - La carte affiche « Session non reconnue » et le relais ne reçoit rien (`relais.log`) :
     HubSpot sert la carte déployée. La version locale n'est servie qu'à l'utilisateur HubSpot
     propriétaire de la clé `hs` du compte 52197696 (constaté le 2026-10-22) : cette clé doit
     être celle de l'utilisateur dédié au compte de test, celui de la session du navigateur
     (`hs account auth --account=52197696 --name=compte-de-test-etic-docs`, sans `--default` ;
     `hs auth` est refusé avec la configuration globale ; action de l'utilisateur).
   - Pas d'onglet ouvert chez l'utilisateur : `start` pose lui-même `hs config set
     --auto-open-browser=false` (réglage global de la CLI, propre à chaque poste).
2. **La fiche** : transaction(s) de test du compte 52197696, par le MCP `hubspot-test`
   (`search_crm_objects`, `DEAL`, requête « Transaction de test carte » ; créée le 2026-10-22, id
   66572312369). URL : `https://app.hubspot.com/contacts/52197696/record/0-3/<id>`. Introuvable :
   proposer à l'utilisateur d'en créer une (l'outil d'écriture du MCP exige sa confirmation).
3. **Un seul agent** `subagent_type: "navigateur-hubspot"`, `model: "sonnet"`, consigne complète
   d'un coup :
   - l'URL de la fiche et le répertoire de travail (racine du worktree) ;
   - chaque contrôle, dans l'ordre : texte attendu, bouton à cliquer, état attendu après ;
   - les captures voulues, **peu** (2 à 4), cadrées sur la carte, avec leur nom ;
   - « vérifier le badge « Developing locally » sous le titre de la carte » : sans lui, c'est la
     carte déployée qui s'affiche (prérequis de l'étape 1) ;
   - « relever les erreurs de la console » ; « ne rien créer hors de la carte ».
4. **Arrêter dès le rapport de l'agent**, avant de lire ou de corriger quoi que ce soit :
   `scripts/carte-locale.sh stop` (arrête aussi `hs project dev`, retire `local.json`). Puis
   **lire** les captures rendues (`Read`), supprimer `.playwright-mcp/` et lancer
   `bash ~/.claude/scripts/nettoyer-playwright.sh` : il arrête tout serveur MCP ou Chromium
   resté orphelin (agent mort sans fermer son navigateur), même si l'agent l'a déjà lancé.
5. **Défauts** : corriger, `scripts/verifier.sh`, puis `start` (étape 1) et recontrôle ciblé
   (étape 3, consigne réduite à ce qui a changé), et de nouveau l'étape 4 ; recommencer jusqu'à
   ce qu'il n'en reste plus.

## Bon à savoir

- Rien ne reste derrière : le serveur Playwright de l'agent s'arrête avec lui, le nettoyage de
  l'étape 4 rattrape un navigateur orphelin, et si `stop` est oublié (session fermée ou plantée),
  un gardien lancé par `start` arrête la carte locale à la fin de la session Claude qui l'a
  lancée. `scripts/carte-locale.sh status` montre ce qui tourne.

- Le code de la carte est rechargé à chaud par `hs project dev` ; le backend non : après un
  changement backend, `stop` puis `start`.
- Données : la base locale part de `carte_locale.py init` (liaison de l'utilisateur 1 au membre
  de démo, aucune étude). Les actions faites dans la carte (créer une étude…) écrivent dans cette
  base, et le backend local n'appelle que l'API HubSpot du compte de test (jeton de son app),
  jamais la production.
- Session HubSpot expirée (l'agent le rapporte, il ne saisit jamais d'identifiants) : l'utilisateur relance
  `scripts/connexion-navigateur-hubspot.sh` (depuis la racine du dépôt), se connecte avec l'utilisateur dédié au
  compte de test, attend le portail, ferme la fenêtre.
- MCP : `hubspot-test` = 52197696 ; `claude_ai_HubSpot` = production 8632125, jamais pour ces
  essais.
