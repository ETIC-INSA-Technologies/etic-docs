#!/usr/bin/env bash
# Connexion unique de l'agent `navigateur-hubspot` (.claude/agents/navigateur-hubspot.md) :
# ouvre, en fenêtre visible (WSLg), le Chromium du MCP Playwright de l'agent sur la page de
# connexion du compte de test. Se connecter avec l'utilisateur dédié au compte de test (jamais un
# compte qui voit la production), cocher « Remember me » si proposé, attendre l'affichage du
# portail, puis fermer la fenêtre : Playwright enregistre alors l'état de session (cookies de
# session compris, qu'un profil Chrome perd à la fermeture) dans un fichier que l'agent recharge.
# À relancer quand l'agent signale « session expirée ».
set -euo pipefail

dossier="$HOME/.cache/etic-docs/navigateur-hubspot"
session="$dossier/session.json"
# Même paquet que l'agent (dernière version) : même Playwright, donc même Chromium, installé
# ci-dessous s'il manque.
mcp="@playwright/mcp@latest"
ua="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/154.0.0.0 Safari/537.36"

mkdir -p "$dossier"
chmod 700 "$dossier"
umask 077
# Sortie montrée en cas d'échec seulement : Playwright avertit à chaque appel par npx hors d'un
# projet qui en dépend (« npx playwright install without first installing… »), sans effet ici.
echo "Chromium de Playwright : vérification (téléchargement au premier lancement)…"
if ! sortie=$(npx -y -p "$mcp" playwright-core install chromium 2>&1); then
  echo "$sortie" >&2
  exit 1
fi
npx -y -p "$mcp" playwright-core open --browser chromium --user-agent "$ua" \
  --viewport-size "1600, 1000" --save-storage "$session" \
  "https://app.hubspot.com/login?loginPortalId=52197696"

if [[ -s "$session" ]]; then
  chmod 600 "$session"
  echo "Session enregistrée : $session"
else
  echo "Aucune session enregistrée (fenêtre fermée avant la connexion ?)" >&2
  exit 1
fi
