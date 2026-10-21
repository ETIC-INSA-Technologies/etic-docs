#!/usr/bin/env bash
# Backend local de la carte HubSpot, pour `hs project dev` sur le compte de test
# (hubspot-card/README.md § 4 ; le pourquoi du relais : backend/scripts/carte_locale.py).
#
#   scripts/carte-locale.sh start [--reinit]  # API + relais, local.json ; base gardée sauf --reinit
#   scripts/carte-locale.sh stop              # les arrête (par port), retire local.json
#   scripts/carte-locale.sh status            # état de chaque port
#
# Secrets : `.env.carte-test.local` à la racine du checkout principal. Journaux et base dans
# ${CARTE_DIR:-${TMPDIR:-/tmp}/etic-docs-carte}. `ecoute`, `attendre` et l'arrêt par port
# reprennent `scripts/demo-locale.sh`.
set -euo pipefail

PORT_API=8021
PORT_RELAIS=8022
ORIGINE_PROD="https://docs.etic-insa.com"
ETAT="${CARTE_DIR:-${TMPDIR:-/tmp}/etic-docs-carte}"
RACINE="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
# Le premier worktree listé est toujours le checkout principal : les secrets y restent.
PRINCIPAL="$(git -C "$RACINE" worktree list --porcelain | awk 'NR == 1 { print $2 }')"
SECRETS="$PRINCIPAL/.env.carte-test.local"
PYTHON="$RACINE/backend/.venv/bin/python"
SCRIPT="$RACINE/backend/scripts/carte_locale.py"
BASE="$ETAT/carte.db"
LOCAL_JSON="$RACINE/hubspot-card/src/app/local.json"

ecoute() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

attendre() { # attendre NOM PORT DELAI
  local nom=$1 port=$2 delai=$3 i
  for ((i = 0; i < delai * 2; i++)); do
    if curl -sf -o /dev/null "http://127.0.0.1:$port/health"; then
      echo "  $nom prêt sur :$port"
      return 0
    fi
    sleep 0.5
  done
  echo "ÉCHEC : $nom ne répond pas sur :$port après ${delai}s. Fin du journal :" >&2
  tail -n 30 "$ETAT/$nom.log" >&2 || true
  return 1
}

lancer() { # lancer NOM COMMANDE...
  local nom=$1
  shift
  setsid -f nohup "$@" >"$ETAT/$nom.log" 2>&1 </dev/null
}

start() {
  if [[ ! -f "$SECRETS" ]]; then
    echo "Absent : $SECRETS — y mettre HUBSPOT_PORTAL_ID, HUBSPOT_APP_SECRET et" \
      "HUBSPOT_PRIVATE_APP_TOKEN de l'app du compte de test (hubspot-card/README.md § 4)." >&2
    exit 1
  fi
  if [[ ! -x "$PYTHON" ]]; then
    echo "backend/.venv absent dans $RACINE : scripts/preparer-worktree.sh" >&2
    exit 1
  fi
  mkdir -p "$ETAT"
  if ecoute "$PORT_API" || ecoute "$PORT_RELAIS"; then
    local autre
    autre="$(cat "$ETAT/racine" 2>/dev/null || echo '?')"
    if [[ "$autre" != "$RACINE" ]]; then
      echo "Un port de la carte locale (:$PORT_API/:$PORT_RELAIS) est déjà pris (lancée" \
        "depuis : $autre). Faire d'abord : $0 stop" >&2
      exit 1
    fi
  fi
  echo "$RACINE" >"$ETAT/racine"
  # Lu ligne à ligne plutôt que `source` : une valeur n'est jamais interprétée par le shell.
  local cle valeur
  while IFS='=' read -r cle valeur; do
    case "$cle" in
      HUBSPOT_PORTAL_ID | HUBSPOT_APP_SECRET | HUBSPOT_PRIVATE_APP_TOKEN) export "$cle=$valeur" ;;
    esac
  done <"$SECRETS"

  if [[ "${1:-}" == "--reinit" || ! -f "$BASE" ]]; then
    if ecoute "$PORT_API"; then
      echo "L'API tourne déjà : $0 stop avant --reinit." >&2
      exit 1
    fi
    "$PYTHON" "$SCRIPT" init --db "$BASE"
  fi

  if ecoute "$PORT_API"; then
    echo "  api déjà active sur :$PORT_API"
  else
    lancer api "$PYTHON" "$SCRIPT" servir --db "$BASE" --port "$PORT_API"
    attendre api "$PORT_API" 30
  fi

  if ecoute "$PORT_RELAIS"; then
    echo "  relais déjà actif sur :$PORT_RELAIS"
  else
    lancer relais "$PYTHON" "$SCRIPT" relayer --port "$PORT_RELAIS" --amont "127.0.0.1:$PORT_API"
    attendre relais "$PORT_RELAIS" 15
  fi

  printf '{ "proxy": { "%s": "http://127.0.0.1:%s" } }\n' "$ORIGINE_PROD" "$PORT_RELAIS" \
    >"$LOCAL_JSON"
  echo "local.json : $LOCAL_JSON"
  echo "Ensuite, depuis $RACINE/hubspot-card : hs project dev --account $HUBSPOT_PORTAL_ID" \
    "(journaux : $ETAT)"
}

stop() {
  local port
  for port in "$PORT_RELAIS" "$PORT_API"; do
    fuser -k "$port/tcp" >/dev/null 2>&1 || true
  done
  for port in "$PORT_RELAIS" "$PORT_API"; do
    for _ in 1 2 3 4 5 6 7 8 9 10; do ecoute "$port" || break; sleep 0.3; done
    if ecoute "$port"; then fuser -k -KILL "$port/tcp" >/dev/null 2>&1 || true; fi
  done
  # Sans backend, la redirection enverrait la carte de `hs project dev` dans le vide : retirer le
  # `local.json` du checkout qui a lancé la carte, pas seulement celui d'où l'on arrête.
  local lanceur
  lanceur="$(cat "$ETAT/racine" 2>/dev/null || echo "$RACINE")"
  rm -f "$LOCAL_JSON" "$lanceur/hubspot-card/src/app/local.json" "$ETAT/racine"
  echo "Carte locale arrêtée."
}

status() {
  local nom port
  for nom in api:$PORT_API relais:$PORT_RELAIS; do
    port=${nom#*:}
    if ecoute "$port"; then
      echo "  ${nom%%:*} : actif sur :$port"
    else
      echo "  ${nom%%:*} : arrêté"
    fi
  done
  [[ -f "$LOCAL_JSON" ]] && echo "  local.json : $LOCAL_JSON"
  return 0
}

case "${1:-}" in
  start) start "${2:-}" ;;
  stop) stop ;;
  status) status ;;
  *)
    echo "Usage : $0 {start [--reinit]|stop|status}" >&2
    exit 2
    ;;
esac
