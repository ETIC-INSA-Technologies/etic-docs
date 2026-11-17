#!/usr/bin/env bash
# =============================================================================
# Rejoue localement le job « 6 · Images Docker » de la CI.
# =============================================================================
# Même séquence que `.github/workflows/ci.yml` (job `images`) : Python de l'image aligné sur
# `backend/.python-version`, construction des deux images, scan Trivy, base PostgreSQL 18 jetable
# provisionnée comme ETIC Data, démarrage du conteneur backend (migrations, seed, contrôle de
# configuration) et sonde `/api/health`, démarrage du conteneur frontend, sonde
# `/healthz` et refus de `/api/…`. Les
# cycles de vie des images de base, aussi joués par ce job, ne demandent pas Docker : ils sont le
# contrôle `images-cycles` de `scripts/verifier.sh`.
#
# Différence voulue avec la CI : un réseau Docker jetable et des ports publiés au hasard sur la
# boucle locale, plutôt que `--network host` et des ports fixes — un uvicorn ou un front lancé
# sur le poste ne gêne pas. Conteneurs (volume de postgres compris), réseau et images sont
# supprimés à la sortie, avec les images Trivy plus anciennes que l'épinglée.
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
  # `--volumes` : l'image postgres déclare un VOLUME, dont le volume anonyme resterait sinon.
  docker rm --force --volumes "$api" "$front" "$base" > /dev/null 2>&1 || true
  docker network rm "$suffixe" > /dev/null 2>&1 || true
  docker image rm "$api" "$front" > /dev/null 2>&1 || true
  retirer_anciennes_trivy || true
}

# Retire les images aquasec/trivy plus anciennes que celle épinglée (laissées par les montées
# Dependabot). Par référence (`@digest`, `:tag`), jamais par identifiant ; une plus récente,
# épinglée par un autre dépôt, est gardée.
retirer_anciennes_trivy() {
  local epinglee reference_s ligne etiquette digest refs ref cree
  epinglee=$(sed -n 's|^FROM aquasec/trivy:[^@ ]*@\(sha256:[0-9a-f]*\)$|\1|p' \
    "$racine/.github/trivy/Dockerfile")
  [[ -n "$epinglee" ]] || return 0
  cree=$(docker image inspect --format '{{.Created}}' "aquasec/trivy@$epinglee" 2> /dev/null) ||
    return 0
  # En secondes : `Created` peut venir en `Z` ou en heure locale.
  reference_s=$(date -d "$cree" +%s)
  while read -r ligne; do
    read -r etiquette digest <<< "$ligne"
    [[ "$digest" != "$epinglee" ]] || continue
    refs=()
    [[ "$digest" == "<none>" ]] || refs+=("aquasec/trivy@$digest")
    [[ "$etiquette" == "<none>" ]] || refs+=("aquasec/trivy:$etiquette")
    ((${#refs[@]})) || continue
    cree=$(docker image inspect --format '{{.Created}}' "${refs[0]}" 2> /dev/null) || continue
    (($(date -d "$cree" +%s) < reference_s)) || continue
    for ref in "${refs[@]}"; do
      docker image rm "$ref" > /dev/null 2>&1 || true
    done
  done < <(docker images aquasec/trivy --digests --format '{{.Tag}} {{.Digest}}')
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
  --build-context carte-commun=hubspot-card/src/app/cards/commun frontend > /dev/null

etape "Scan Trivy des deux images"
code=0
bash .github/scripts/scanner-images.sh "$api" "$front" || code=$?
((code != 1)) || echec "faille corrigible dans une image (tableau ci-dessus)"
((code == 0)) || echec "scan Trivy non abouti (réseau, base de failles) : relancer"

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

etape "Le conteneur backend migre, seede et répond sur /api/health"
docker run --detach --name "$api" --network "$suffixe" --publish 127.0.0.1::8000 \
  --env APP_ENV=dev \
  --env SESSION_SECRET="$(openssl rand -hex 32)" \
  --env ENCRYPTION_KEY="$(openssl rand -hex 32)" \
  --env ETIC_APP_SECRET="$(openssl rand -hex 32)" \
  --env DATABASE_URL_OWNER="postgresql+psycopg://eticdocs_owner:owner-ci@$base:5432/eticdocs" \
  --env DATABASE_URL="postgresql+psycopg://eticdocs_app:app-ci@$base:5432/eticdocs" \
  "$api" > /dev/null
port_api=$(docker port "$api" 8000/tcp | head -1 | sed 's/.*://')
sonder "http://127.0.0.1:$port_api/api/health" 90 ||
  echec "le conteneur backend n'a pas répondu sur /api/health en 90 s" "$api"
# Le chemin public de la supervision (EXPLOITATION.md §1), avec le mot-clé qu'elle attend.
[[ $(curl --fail --silent "http://127.0.0.1:$port_api/api/health") == *'"status":"ok"'* ]] ||
  echec "/api/health ne répond pas \"status\":\"ok\"" "$api"

etape "Le conteneur frontend démarre, répond sur /healthz et refuse /api/…"
docker run --detach --name "$front" --publish 127.0.0.1::8080 "$front" > /dev/null
port_front=$(docker port "$front" 8080/tcp | head -1 | sed 's/.*://')
sonder "http://127.0.0.1:$port_front/healthz" 30 ||
  echec "le conteneur frontend n'a pas répondu sur /healthz en 30 s" "$front"
# Réponse attendue du frontend à un chemin : statut et type, puis un extrait du corps.
attendre_front() {
  local chemin=$1 attendu=$2 extrait=$3 corps entete
  corps=$(curl --silent --write-out '\n%{http_code} %{content_type}' \
    "http://127.0.0.1:$port_front$chemin")
  entete=${corps##*$'\n'}
  corps=${corps%$'\n'*}
  [[ $entete == "$attendu" && $corps == *"$extrait"* ]] ||
    echec "le frontend répond « $entete » à $chemin : ${corps:0:200}" "$front"
}
# Une requête d'API mal routée vers le frontend : 404 JSON `api_non_routee`, jamais l'admin.
for chemin in /api /api/route-inexistante; do
  attendre_front "$chemin" "404 application/json" '"code":"api_non_routee"'
done
# L'ancien chemin de santé : 404 JSON `not_found`, ni l'admin ni `api_non_routee`.
for chemin in /health /health/; do
  attendre_front "$chemin" "404 application/json" '"code":"not_found"'
done
attendre_front /healthz "200 text/plain" ok
# L'admin et son repli SPA sur une route profonde.
for chemin in / /parametres; do
  attendre_front "$chemin" "200 text/html" '<div id="root">'
done

echo "✔ Images : construites, démarrées et sondées comme dans la CI"
