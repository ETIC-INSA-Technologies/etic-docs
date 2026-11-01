#!/usr/bin/env bash
# =============================================================================
# Rejoue localement le job « 5 · Migrations PostgreSQL » de la CI.
# =============================================================================
# Même séquence que `.github/workflows/ci.yml` (job `migrations`), sur un PostgreSQL 18
# jetable lancé par Docker : provisionnement comme ETIC Data, une seule tête, upgrade,
# contrôles du catalogue, seed idempotent, downgrade base, schéma vide, upgrade rejoué.
# Le conteneur est supprimé à la sortie, succès ou échec, avec son volume de données.
#
# Usage : scripts/tester-migration.sh
set -euo pipefail

racine=$(git rev-parse --show-toplevel)
python="$racine/backend/.venv/bin/python"
alembic="$racine/backend/.venv/bin/alembic"
[[ -x "$python" ]] || "$racine/scripts/preparer-worktree.sh" --silencieux

command -v docker > /dev/null || { echo "✘ Docker est introuvable" >&2; exit 2; }

conteneur="eticdocs-migrations-$$"
# `--volumes` : l'image postgres déclare un VOLUME, dont le volume anonyme resterait sinon.
nettoyer() { docker rm --force --volumes "$conteneur" > /dev/null 2>&1 || true; }
trap nettoyer EXIT

etape() { echo "── $*"; }

etape "PostgreSQL 18 jetable"
docker run --detach --name "$conteneur" --publish 127.0.0.1::5432 \
  --env POSTGRES_USER=postgres --env POSTGRES_PASSWORD=postgres-local \
  --env POSTGRES_DB=postgres --env POSTGRES_INITDB_ARGS="--encoding=UTF8 --locale=C" \
  postgres:18-alpine > /dev/null
port=$(docker port "$conteneur" 5432/tcp | head -1 | sed 's/.*://')

# `pg_isready` répond parfois pendant le redémarrage qui suit l'initdb : on exige deux
# réponses consécutives.
pret=0
for _ in $(seq 1 60); do
  if docker exec "$conteneur" pg_isready -U postgres -d postgres -q; then
    pret=$((pret + 1))
    ((pret >= 2)) && break
  else
    pret=0
  fi
  sleep 1
done
((pret >= 2)) || { echo "✘ PostgreSQL n'a pas démarré" >&2; docker logs "$conteneur" >&2; exit 1; }

export ADMIN_DATABASE_URL="postgresql://postgres:postgres-local@127.0.0.1:$port/postgres"
export DATABASE_URL_OWNER="postgresql+psycopg://eticdocs_owner:owner-ci@127.0.0.1:$port/eticdocs"
export DATABASE_URL="postgresql+psycopg://eticdocs_app:app-ci@127.0.0.1:$port/eticdocs"
export APP_ENV=dev

cd "$racine/backend"
controles="$racine/.github/scripts/migrations_postgres.py"

etape "Provisionnement (comme ETIC Data)"
"$python" "$controles" provisionner

etape "Une seule tête de révision"
tetes=$("$alembic" heads)
[[ $(wc -l <<< "$tetes") -eq 1 ]] || { echo "✘ plusieurs têtes :" >&2; echo "$tetes" >&2; exit 1; }

etape "JSON d'étude semés dans la version précédente, migrés aller-retour"
"$python" "$controles" cycle-json

etape "alembic upgrade head"
"$alembic" upgrade head
"$python" "$controles" verifier-tete

etape "Seed idempotent (deux passes)"
"$python" -m seeds.seed
"$python" -m seeds.seed

etape "alembic downgrade base"
"$alembic" downgrade base
"$python" "$controles" verifier-vide

etape "alembic upgrade head (rejeu)"
"$alembic" upgrade head
"$python" "$controles" verifier-tete

echo "✔ Migrations : upgrade, downgrade et rejeu conformes à la CI"
