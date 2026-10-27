#!/usr/bin/env bash
# =============================================================================
# Rejoue localement le job « 6 · Images Docker » de la CI.
# =============================================================================
# Même séquence que `.github/workflows/ci.yml` (job `images`) : Python de l'image aligné sur
# `backend/.python-version`, construction des deux images, scan Trivy, cycles de vie, base PostgreSQL 18 jetable
# provisionnée comme ETIC Data, démarrage du conteneur backend (migrations, seed, contrôle de
# configuration) et sonde `/health`, démarrage du conteneur frontend et sonde `/healthz`.
#
# Différence voulue avec la CI : un réseau Docker jetable et des ports publiés au hasard sur la
# boucle locale, plutôt que `--network host` et des ports fixes — un uvicorn ou un front lancé
# sur le poste ne gêne pas. Conteneurs, réseau et images sont supprimés à la sortie.
#
# Usage : scripts/tester-images.sh
set -euo pipefail

racine=$(git rev-parse --show-toplevel)
python="$racine/backend/.venv/bin/python"
[[ -x "$python" ]] || "$racine/scripts/preparer-worktree.sh" --silencieux

command -v docker > /dev/null || { echo "✘ Docker est introuvable" >&2; exit 2; }

suffixe="eticdocs-images-$$"
api="$suffixe-api" front="$suffixe-front" base="$suffixe-pg"
nettoyer() {
  docker rm --force "$api" "$front" "$base" > /dev/null 2>&1 || true
  docker network rm "$suffixe" > /dev/null 2>&1 || true
  docker image rm "$api" "$front" > /dev/null 2>&1 || true
}
trap nettoyer EXIT

etape() { echo "── $*"; }
echec() {
  echo "✘ $1" >&2
  [[ -n "${2:-}" ]] && docker logs "$2" 2>&1 | tail -n 40 >&2
  exit 1
}

# sonder <url> <secondes> : la sonde de la CI, `curl --retry` jusqu'au délai (sans les erreurs
# des tentatives, attendues tant que le conteneur démarre : l'échec affiche ses journaux).
sonder() {
  curl --fail --silent --output /dev/null --retry "$2" --retry-delay 1 \
    --retry-max-time "$2" --retry-all-errors "$1"
}

cd "$racine"

etape "L'image backend tourne sur le Python de la CI"
bash .github/scripts/python-image.sh > /dev/null || echec "Python de l'image désaligné"

# Comme sur le runner de la CI, qui n'a aucun cache : `--pull`, l'image de base du jour ;
# `--no-cache-filter systeme`, la mise à jour des paquets système (`apt-get upgrade`,
# `apk upgrade`) rejouée plutôt que reprise d'un build ancien ; `npm ci` et `vite build`, dans
# l'étage de build du front, gardent leur cache.
etape "docker build — backend"
docker build --pull --no-cache-filter systeme --quiet --file backend/Dockerfile --tag "$api" \
  backend > /dev/null

etape "docker build — frontend"
docker build --pull --no-cache-filter systeme --quiet --file frontend/Dockerfile --tag "$front" \
  frontend > /dev/null

etape "Scan Trivy des deux images"
code=0
bash .github/scripts/scanner-images.sh "$api" "$front" || code=$?
((code != 1)) || echec "faille corrigible dans une image (tableau ci-dessus)"
((code == 0)) || echec "scan Trivy non abouti (réseau, base de failles) : relancer"

etape "Cycles de vie : dernière version du cycle dans chaque image"
code=0
bash .github/scripts/cycles-images.sh backend/Dockerfile="$api" frontend/Dockerfile="$front" ||
  code=$?
((code != 1)) || echec "image en fin de vie ou en retard sur son cycle (lignes ✘ ci-dessus)"
((code == 0)) || echec "contrôle des cycles non abouti (réseau, endoflife.date) : relancer"

etape "PostgreSQL 18 jetable"
docker network create "$suffixe" > /dev/null
docker run --detach --name "$base" --network "$suffixe" --publish 127.0.0.1::5432 \
  --env POSTGRES_USER=postgres --env POSTGRES_PASSWORD=postgres-local \
  --env POSTGRES_DB=postgres --env POSTGRES_INITDB_ARGS="--encoding=UTF8 --locale=C" \
  postgres:18-alpine > /dev/null
port=$(docker port "$base" 5432/tcp | head -1 | sed 's/.*://')

# `pg_isready` répond parfois pendant le redémarrage qui suit l'initdb : deux réponses de suite.
pret=0
for _ in $(seq 1 60); do
  # En TCP (`-h`) : le serveur temporaire de l'initdb ne répond que sur la socket Unix.
  if docker exec "$base" pg_isready -h 127.0.0.1 -U postgres -d postgres -q; then
    pret=$((pret + 1))
    ((pret >= 2)) && break
  else
    pret=0
  fi
  sleep 1
done
((pret >= 2)) || echec "PostgreSQL n'a pas démarré" "$base"

etape "Provisionnement (comme ETIC Data)"
ADMIN_DATABASE_URL="postgresql://postgres:postgres-local@127.0.0.1:$port/postgres" \
  DATABASE_URL_OWNER="postgresql+psycopg://eticdocs_owner:owner-ci@127.0.0.1:$port/eticdocs" \
  DATABASE_URL="postgresql+psycopg://eticdocs_app:app-ci@127.0.0.1:$port/eticdocs" \
  "$python" .github/scripts/migrations_postgres.py provisionner > /dev/null

etape "Le conteneur backend migre, seede et répond sur /health"
docker run --detach --name "$api" --network "$suffixe" --publish 127.0.0.1::8000 \
  --env APP_ENV=dev \
  --env SESSION_SECRET="$(openssl rand -hex 32)" \
  --env ENCRYPTION_KEY="$(openssl rand -hex 32)" \
  --env DATABASE_URL_OWNER="postgresql+psycopg://eticdocs_owner:owner-ci@$base:5432/eticdocs" \
  --env DATABASE_URL="postgresql+psycopg://eticdocs_app:app-ci@$base:5432/eticdocs" \
  "$api" > /dev/null
port_api=$(docker port "$api" 8000/tcp | head -1 | sed 's/.*://')
sonder "http://127.0.0.1:$port_api/health" 90 ||
  echec "le conteneur backend n'a pas répondu sur /health en 90 s" "$api"

etape "Le conteneur frontend démarre et répond sur /healthz"
docker run --detach --name "$front" --publish 127.0.0.1::8080 "$front" > /dev/null
port_front=$(docker port "$front" 8080/tcp | head -1 | sed 's/.*://')
sonder "http://127.0.0.1:$port_front/healthz" 30 ||
  echec "le conteneur frontend n'a pas répondu sur /healthz en 30 s" "$front"

echo "✔ Images : construites, démarrées et sondées comme dans la CI"
