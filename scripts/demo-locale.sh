#!/usr/bin/env bash
# Démo locale de l'admin ETIC Docs : API (SQLite), faux ETIC Members, Vite.
#
#   scripts/demo-locale.sh start    # (ré)initialise la base de démo et lance les trois serveurs
#   scripts/demo-locale.sh stop     # les arrête (par port)
#   scripts/demo-locale.sh status   # état de chaque port
#
# Navigateur -> Vite :5183 -> API :8011. La connexion est le vrai SSO d'etic_auth, contre le faux
# ETIC Members :8013 (scripts/faux_etic_members.py), qui accepte aussitôt le membre de démo.
# Logs, PID et base dans ${DEMO_DIR:-${TMPDIR:-/tmp}/etic-docs-demo}. Une seule démo à la fois
# (ports fixes) : `start` depuis un autre worktree exige d'abord un `stop`.
#
# Bibliothèque : Vite sert par défaut les sources du checkout local d'etic-packages
# (`@etic-insa/ui` et `@etic-insa/auth`, voir frontend/vite.config.ts), cherchées dans
# ETIC_UI_SOURCES (chemin de packages/ui/src), sinon à côté du dépôt ; ETIC_UI_SOURCES=npm force
# les paquets installés. `start` dit laquelle est servie. Côté Python, ETIC_AUTH_PYTHON=local
# fait lire etic_auth dans packages/auth/python (PYTHONPATH, jamais d'installation dans le venv,
# partagé avec main).
set -euo pipefail

PORT_API=8011
PORT_MEMBERS=8013
PORT_VITE=5183
ETAT="${DEMO_DIR:-${TMPDIR:-/tmp}/etic-docs-demo}"
RACINE="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
PYTHON="$RACINE/backend/.venv/bin/python"
BASE="$ETAT/demo.db"
URL="http://127.0.0.1:$PORT_VITE"

ecoute() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

# Checkout d'etic-packages : celui que désigne ETIC_UI_SOURCES (packages/ui/src), sinon celui
# d'à côté du dépôt, comme frontend/vite.config.ts.
etic_packages() {
  if [[ -n "${ETIC_UI_SOURCES:-}" && "$ETIC_UI_SOURCES" != npm ]]; then
    realpath -m "$ETIC_UI_SOURCES/../../.."
  else
    realpath -m "$(dirname "$(git -C "$RACINE" rev-parse --path-format=absolute \
      --git-common-dir)")/../etic-packages"
  fi
}

# PYTHONPATH de l'API : etic_auth local avec ETIC_AUTH_PYTHON=local, sinon celui du venv.
pythonpath_api() {
  [[ "${ETIC_AUTH_PYTHON:-}" == local ]] || return 0
  local chemin
  chemin="$(etic_packages)/packages/auth/python"
  if [[ ! -d "$chemin/etic_auth" ]]; then
    echo "ETIC_AUTH_PYTHON=local : $chemin/etic_auth introuvable" >&2
    exit 1
  fi
  echo "$chemin"
}

# Source de la bibliothèque, annoncée par Vite au démarrage (« Bibliothèque : … »).
annoncer_bibliotheque() {
  local ligne
  ligne="$(grep -m1 -o 'Bibliothèque : .*' "$ETAT/vite.log" 2>/dev/null || true)"
  echo "  ${ligne:-Bibliothèque : inconnue (voir $ETAT/vite.log)}"
  if [[ -n "$PYTHONPATH_API" ]]; then
    echo "  etic_auth (Python) : $PYTHONPATH_API"
  fi
}

attendre() { # attendre NOM PORT CHEMIN DELAI
  local nom=$1 port=$2 chemin=$3 delai=$4 i
  for ((i = 0; i < delai * 2; i++)); do
    if curl -sf -o /dev/null "http://127.0.0.1:$port$chemin"; then
      echo "  $nom prêt sur :$port"
      return 0
    fi
    sleep 0.5
  done
  echo "ÉCHEC : $nom ne répond pas sur :$port après ${delai}s. Fin du journal :" >&2
  tail -n 30 "$ETAT/$nom.log" >&2 || true
  return 1
}

lancer() { # lancer NOM REPERTOIRE COMMANDE...
  local nom=$1 dossier=$2
  shift 2
  (cd "$dossier" && setsid -f nohup "$@" >"$ETAT/$nom.log" 2>&1 </dev/null)
}

preparer() {
  if [[ -x "$PYTHON" && -d "$RACINE/frontend/node_modules" ]]; then
    return 0
  fi
  if [[ -x "$RACINE/scripts/preparer-worktree.sh" ]]; then
    echo "Dépendances absentes : scripts/preparer-worktree.sh…"
    "$RACINE/scripts/preparer-worktree.sh"
    return 0
  fi
  echo "Dépendances absentes dans $RACINE :" >&2
  [[ -x "$PYTHON" ]] || echo "  - backend/.venv : cd backend && uv sync --locked --extra dev" >&2
  [[ -d "$RACINE/frontend/node_modules" ]] || echo "  - frontend/node_modules :" \
    "cd frontend && npm ci" >&2
  exit 1
}

start() {
  mkdir -p "$ETAT"
  if ecoute "$PORT_API" || ecoute "$PORT_MEMBERS" || ecoute "$PORT_VITE"; then
    local autre
    autre="$(cat "$ETAT/racine" 2>/dev/null || echo '?')"
    if [[ "$autre" != "$RACINE" ]]; then
      echo "Un port de la démo (:$PORT_API/:$PORT_MEMBERS/:$PORT_VITE) est déjà pris" \
        "(démo lancée depuis : $autre). Faire d'abord : $0 stop" >&2
      exit 1
    fi
  fi
  preparer
  echo "$RACINE" >"$ETAT/racine"
  # Chemin absolu : Vite le lit depuis frontend/, pas depuis le dossier de l'appel.
  if [[ -n "${ETIC_UI_SOURCES:-}" && "$ETIC_UI_SOURCES" != npm ]]; then
    ETIC_UI_SOURCES="$(realpath -m "$ETIC_UI_SOURCES")"
    export ETIC_UI_SOURCES
  fi
  PYTHONPATH_API="$(pythonpath_api)"
  local avec_auth=()
  if [[ -n "$PYTHONPATH_API" ]]; then
    avec_auth=(env "PYTHONPATH=$PYTHONPATH_API${PYTHONPATH:+:$PYTHONPATH}")
  fi

  if ecoute "$PORT_API"; then
    echo "  api déjà active sur :$PORT_API (base conservée)"
  else
    "$PYTHON" "$RACINE/backend/scripts/demo_locale.py" init --db "$BASE"
    lancer api "$RACINE/backend" "${avec_auth[@]}" \
      "$PYTHON" scripts/demo_locale.py servir --db "$BASE" --port "$PORT_API"
    attendre api "$PORT_API" /api/health 30
  fi

  if ecoute "$PORT_MEMBERS"; then
    echo "  members déjà actif sur :$PORT_MEMBERS"
  else
    lancer members "$RACINE" "$PYTHON" scripts/faux_etic_members.py --port "$PORT_MEMBERS"
    attendre members "$PORT_MEMBERS" /api/health 15
  fi

  if ecoute "$PORT_VITE"; then
    echo "  vite déjà actif sur :$PORT_VITE"
  else
    lancer vite "$RACINE/frontend" env VITE_DEV_API_PROXY="http://127.0.0.1:$PORT_API" \
      npm run dev -- --host 127.0.0.1 --port "$PORT_VITE" --strictPort
    attendre vite "$PORT_VITE" / 60
  fi
  annoncer_bibliotheque

  echo "Admin de démo : $URL/etudes"
  echo "  Cliquer « Se connecter avec ETIC Members » : le faux serveur connecte aussitôt le" \
    "« Membre de démo » (journaux : $ETAT)."
}

stop() {
  local port
  for port in "$PORT_VITE" "$PORT_MEMBERS" "$PORT_API"; do
    fuser -k "$port/tcp" >/dev/null 2>&1 || true
  done
  for port in "$PORT_VITE" "$PORT_MEMBERS" "$PORT_API"; do
    for _ in 1 2 3 4 5 6 7 8 9 10; do ecoute "$port" || break; sleep 0.3; done
    if ecoute "$port"; then fuser -k -KILL "$port/tcp" >/dev/null 2>&1 || true; fi
  done
  rm -f "$ETAT/racine"
  echo "Démo arrêtée."
}

status() {
  local nom port actif=0
  for nom in api:$PORT_API members:$PORT_MEMBERS vite:$PORT_VITE; do
    port=${nom#*:}
    if ecoute "$port"; then
      echo "  ${nom%%:*} : actif sur :$port"
      actif=1
    else
      echo "  ${nom%%:*} : arrêté"
    fi
  done
  if ((actif)); then
    echo "Racine : $(cat "$ETAT/racine" 2>/dev/null || echo '?') — $URL/etudes"
  fi
}

case "${1:-}" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  *)
    echo "Usage : $0 {start|stop|status}" >&2
    exit 2
    ;;
esac
