#!/usr/bin/env bash
# Backend local de la carte HubSpot, pour `hs project dev` sur le compte de test
# (hubspot-card/README.md § 4 ; le pourquoi du relais : backend/scripts/carte_locale.py).
#
#   scripts/carte-locale.sh start [--reinit]  # API + relais, local.json, puis `hs project dev`
#                                             # sur le compte de test ; base gardée sauf --reinit.
#                                             # Prise par un autre checkout : attend son arrêt
#                                             # (CARTE_ATTENTE s, 240 par défaut)
#   scripts/carte-locale.sh stop              # arrête les trois, retire local.json
#
# Oublié sans `stop`, tout s'arrête seul à la fin de la session Claude (ou du terminal) qui a
# lancé `start` : un gardien surveille ce processus.
#   scripts/carte-locale.sh status            # état de chacun
#   scripts/carte-locale.sh mesures           # chronométrage du serveur, par route (la durée
#                                             # vue par la carte est dans la console)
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
HS_PID="$ETAT/hs.pid"

ecoute() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

attendre() { # attendre NOM PORT DELAI
  local nom=$1 port=$2 delai=$3 i
  for ((i = 0; i < delai * 2; i++)); do
    if curl -sf -o /dev/null "http://127.0.0.1:$port/api/health"; then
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
  reserver
  # Dès maintenant : un échec plus loin (hs qui réclame un upload) ne laisse rien sans gardien.
  lancer_gardien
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

  # Avant `hs project dev` : son serveur ne lit local.json qu'au démarrage.
  printf '{ "proxy": { "%s": "http://127.0.0.1:%s" } }\n' "$ORIGINE_PROD" "$PORT_RELAIS" \
    >"$LOCAL_JSON"
  echo "  local.json : $LOCAL_JSON"

  if hs_actif; then
    echo "  hs project dev déjà actif"
  else
    lancer_hs
  fi
  echo "Journaux : $ETAT"
}

occupee() { ecoute "$PORT_API" || ecoute "$PORT_RELAIS" || hs_actif; }

# Une seule carte locale sur le poste (ports fixes, une session `hs project dev` par compte de
# test). Lancée depuis un autre checkout : attendre qu'elle s'arrête, jusqu'à $CARTE_ATTENTE s
# (avec le démarrage qui suit, jusqu'à ~4 min, sous les 10 min d'une commande Bash de Claude),
# plutôt que refuser. Le verrou rend la
# vérification et la réservation atomiques : deux sessions en attente ne démarrent pas ensemble.
reserver() {
  local delai=${CARTE_ATTENTE:-240} debut=$SECONDS autre annonce=
  exec 9>"$ETAT/verrou"
  while :; do
    flock 9
    autre="$(cat "$ETAT/racine" 2>/dev/null || echo '?')"
    if [[ "$autre" == "$RACINE" ]] || ! occupee; then
      echo "$RACINE" >"$ETAT/racine"
      flock -u 9
      return 0
    fi
    flock -u 9
    if ((SECONDS - debut >= delai)); then
      echo "Carte locale toujours prise après ${delai}s (lancée depuis : $autre). Ne pas" \
        "l'arrêter si une autre session s'en sert ; sinon : $0 stop" >&2
      exit 1
    fi
    if [[ -z "$annonce" ]]; then
      echo "  carte locale prise (lancée depuis : $autre) : attente de son arrêt," \
        "${delai}s au plus"
      annonce=1
    fi
    sleep 5
  done
}

# Qui a lancé `start` : la session Claude la plus proche parmi les ancêtres (chaque commande
# Bash d'une session est un shell éphémère), sinon le shell du terminal.
proprietaire() {
  local p=$PPID cmd
  while [[ -n "$p" && "$p" -gt 1 ]]; do
    cmd="$(tr '\0' ' ' <"/proc/$p/cmdline" 2>/dev/null)"
    if [[ "$cmd" == *native-binary/claude* || "$cmd" == claude\ * ||
      "$cmd" == */bin/claude\ * ]]; then
      echo "$p"
      return
    fi
    p="$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ')"
  done
  echo "$PPID"
}

# Gardien : quand le propriétaire disparaît (session fermée ou plantée, terminal fermé) sans
# `stop`, il arrête tout lui-même. Arrêt en ligne plutôt que par ce script, que la suppression du
# worktree a pu emporter. Un seul gardien : un nouveau `start` remplace le précédent.
lancer_gardien() {
  arreter_gardien
  setsid -f bash -c 'echo $$ >"$1"
    while kill -0 "$2" 2>/dev/null; do sleep 15; done
    [[ -f "$3" ]] && kill -TERM -- "-$(cat "$3")" 2>/dev/null
    fuser -k "$4/tcp" "$5/tcp" >/dev/null 2>&1
    rm -f "$3" "$1" "$6" "$(cat "$7" 2>/dev/null)/hubspot-card/src/app/local.json" "$7"' _ \
    "$ETAT/gardien.pid" "$(proprietaire)" "$HS_PID" "$PORT_API" "$PORT_RELAIS" "$LOCAL_JSON" \
    "$ETAT/racine" >/dev/null 2>&1 </dev/null
  # `setsid -f` rend la main avant que le gardien ait écrit son PID : l'attendre, pour qu'un
  # `stop` aussitôt après le trouve.
  for _ in 1 2 3 4 5 6 7 8 9 10; do [[ -s "$ETAT/gardien.pid" ]] && break; sleep 0.1; done
}

arreter_gardien() {
  [[ -f "$ETAT/gardien.pid" ]] && kill "$(cat "$ETAT/gardien.pid")" 2>/dev/null
  rm -f "$ETAT/gardien.pid"
}

hs_actif() { [[ -f "$HS_PID" ]] && kill -0 "$(cat "$HS_PID")" 2>/dev/null; }

lancer_hs() {
  if ! command -v hs >/dev/null; then
    echo "CLI HubSpot absente (hs) : hubspot-card/README.md § 1." >&2
    exit 1
  fi
  # Les dépendances viennent du lockfile, posées ici sur un poste neuf. `hs project dev` les
  # vérifie puis lance `npm install`, qui bute sur une dépendance pair optionnelle (le SDK
  # attend TypeScript 5, la carte est en 6) et, contourné, réécrirait le lockfile et
  # remplacerait le lien `node_modules` d'un worktree : son installation est rendue inoffensive
  # (`legacy-peer-deps`, `dry-run`) par les variables npm passées à hs.
  local cartes="$RACINE/hubspot-card/src/app/cards"
  if [[ ! -e "$cartes/node_modules" ]]; then
    echo "  dépendances de la carte absentes : npm ci"
    npm ci --prefix "$cartes" >"$ETAT/npm-ci.log" 2>&1 || {
      echo "ÉCHEC de npm ci : $ETAT/npm-ci.log" >&2
      exit 1
    }
  fi
  # Sinon hs ouvre sa page de développement local dans le navigateur à chaque démarrage. Aucune
  # option de `hs project dev` ne l'empêche : réglage global de la CLI, posé à chaque poste.
  hs config set --auto-open-browser=false >/dev/null 2>&1 || true
  # Session à part : `stop` arrête tout le groupe (ce shell, script, hs et son esbuild) par le
  # PID que le shell écrit. L'app a deux cartes : hs demande, sur un terminal, lesquelles servir.
  # `script` lui en donne un, et l'entrée répond « toutes » (a, Entrée) dès que la question
  # paraît dans le journal ; elle reste ensuite ouverte, sinon hs s'arrête.
  setsid -f bash -c 'echo $$ >"$1" && cd "$2" || exit 1
    {
      for ((i = 0; i < 180; i++)); do
        if grep -q "would you like to run" "$4" 2>/dev/null; then
          printf a && sleep 0.5 && printf "\r" && break
        fi
        grep -q "Running extension" "$4" 2>/dev/null && break
        sleep 1
      done
      exec sleep infinity
    } | npm_config_legacy_peer_deps=true npm_config_dry_run=true \
      script -qfec "hs project dev --project-account $3 --testing-account $3" /dev/null' _ \
    "$HS_PID" "$RACINE/hubspot-card" "$HUBSPOT_PORTAL_ID" "$ETAT/hs.log" \
    >"$ETAT/hs.log" 2>&1 </dev/null
  local i
  for ((i = 0; i < 180; i++)); do
    if grep -q "Running extension" "$ETAT/hs.log" 2>/dev/null; then
      echo "  hs project dev prêt sur le compte $HUBSPOT_PORTAL_ID"
      return 0
    fi
    # Sans terminal, une question de hs (upload à faire, compte à choisir) le fait échouer.
    if ((i > 2)) && ! hs_actif; then break; fi
    sleep 1
  done
  # Bloqué mais vivant : l'arrêter, sinon le prochain `start` le croirait prêt.
  arreter_hs
  echo "ÉCHEC : hs project dev n'a pas démarré. Fin du journal :" >&2
  sed 's/\x1b\[[0-9;]*[a-zA-Z]//g' "$ETAT/hs.log" | tail -n 20 >&2 || true
  echo "Si HubSpot réclame un upload : /deployer-carte dev, puis relancer start." >&2
  return 1
}

arreter_hs() {
  hs_actif || {
    rm -f "$HS_PID"
    return 0
  }
  local pid
  pid="$(cat "$HS_PID")"
  kill -TERM -- "-$pid" 2>/dev/null || true
  for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$pid" 2>/dev/null || break; sleep 0.3; done
  kill -KILL -- "-$pid" 2>/dev/null || true
  rm -f "$HS_PID"
}

stop() {
  arreter_gardien
  arreter_hs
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
  if hs_actif; then echo "  hs project dev : actif"; else echo "  hs project dev : arrêté"; fi
  if [[ -f "$ETAT/gardien.pid" ]] && kill -0 "$(cat "$ETAT/gardien.pid")" 2>/dev/null; then
    echo "  gardien : actif (arrêt automatique à la fin de la session qui a lancé start)"
  fi
  [[ -f "$LOCAL_JSON" ]] && echo "  local.json : $LOCAL_JSON"
  return 0
}

case "${1:-}" in
  start) start "${2:-}" ;;
  stop) stop ;;
  status) status ;;
  mesures) "$PYTHON" "$SCRIPT" mesures --journal "$ETAT/api.log" ;;
  *)
    echo "Usage : $0 {start [--reinit]|stop|status|mesures}" >&2
    exit 2
    ;;
esac
