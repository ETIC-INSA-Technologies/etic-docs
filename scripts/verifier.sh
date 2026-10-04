#!/usr/bin/env bash
# =============================================================================
# Rejoue localement les contrôles de la CI, sans refaire ce qui n'a pas changé.
# =============================================================================
# Chaque étape reprend une commande de `.github/workflows/ci.yml` et déclare les
# chemins qu'elle lit. Son empreinte couvre le contenu de ces chemins dans l'arbre de
# travail (fichiers suivis, modifiés ou non suivis) : une étape passée au vert sur la
# même empreinte n'est pas relancée. C'est ce qui évite qu'une session, ou chacun de
# ses agents, relance la suite complète trois fois sur un code qui n'a pas bougé.
#
# L'état (empreintes, journaux) vit dans le répertoire git du worktree courant : deux
# worktrees ne partagent rien. Deux vérifications simultanées dans le même worktree
# s'attendent, et la seconde profite des résultats de la première.
#
# Un échec laisse son journal complet dans `<git-dir>/verifier/<étape>.log` : le lire
# plutôt que relancer l'étape pour voir la sortie.
#
# Usage : scripts/verifier.sh [cible…] [--force] [--corriger]
#   cibles   backend  ruff check + ruff format --check, pytest -n <workers>   (job 1)
#            contrat  gen:api — régénère openapi.gen.ts s'il est périmé       (job 2)
#            admin    oxlint, vitest, build (tsc -b + vite build)             (job 4)
#            carte    eslint, tsc, prettier --check                           (job 3 bis)
#            migrations  cycle PostgreSQL complet (Docker)                    (job 5)
#            tout     toutes les cibles ci-dessus (défaut)
#   `admin` et `carte` sans `backend` rejouent aussi les tests pytest qui lisent leurs sources
#   (contrat de la carte, libellés de l'admin, marqueurs) : ils sont du job 1, mais c'est une
#   modification du front ou de la carte qui les fait échouer.
#   Sans Docker, `migrations` est sautée et le bilan le dit ; demandée explicitement, elle fait
#   alors sortir en code 3.
#   --force     ignore les résultats en cache
#   --corriger  applique d'abord `ruff check --fix`, `ruff format` et `prettier --write`
# Non couverts (réseau ou lents, propres à la CI) : pip-audit / npm audit, images Docker.
set -uo pipefail

VERSION=3 # à incrémenter quand une commande d'étape change : invalide tout le cache

racine=$(git rev-parse --show-toplevel)
etat="$(git rev-parse --absolute-git-dir)/verifier"
mkdir -p "$etat"
cd "$racine" || exit 2

force=0
corriger=0
cibles=()
for argument in "$@"; do
  case "$argument" in
    --force) force=1 ;;
    --corriger) corriger=1 ;;
    backend | contrat | admin | carte | migrations | tout) cibles+=("$argument") ;;
    -h | --help)
      sed -n '2,/^set -uo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Argument inconnu : $argument (voir --help)" >&2
      exit 2
      ;;
  esac
done
((${#cibles[@]})) || cibles=(tout)
veut() { [[ " ${cibles[*]} " == *" $1 "* || " ${cibles[*]} " == *" tout "* ]]; }

# Dans un worktree, relier venv et node_modules du checkout principal.
if [[ ! -e backend/.venv || ! -e frontend/node_modules ]]; then
  scripts/preparer-worktree.sh --silencieux
fi
export PATH="$racine/backend/.venv/bin:$PATH"

# Workers pytest-xdist : `-n auto` en lance un par thread logique (16 sur le poste de Lino, dont
# la moitié en hyperthreading), alors que chaque test mobilise déjà 2 ou 3 threads (portail
# anyio du TestClient, pool des routes synchrones). Mesuré : 4 à 8 workers donnent 8 à 9 s,
# 16 en donnent 12 — les tests ralentissent plus vite qu'ils ne se répartissent. Moitié des
# threads logiques, entre 2 et 8.
workers=$(($(nproc) / 2))
((workers < 2)) && workers=2
((workers > 8)) && workers=8

# Une seule vérification à la fois par worktree.
exec 9> "$etat/verrou"
if ! flock -n 9; then
  echo "… une autre vérification tourne dans ce worktree : attente de sa fin"
  flock 9
fi

# Les succès de plus de deux semaines ne servent plus : on les oublie.
find "$etat/ok" -type f -mtime +14 -delete 2> /dev/null

# --- Empreinte -----------------------------------------------------------------
# Liste triée des fichiers (suivis + non suivis non ignorés) puis hash de leur contenu
# courant : une suppression, un ajout ou une modification change l'empreinte.
empreinte() {
  local -a fichiers presents=()
  mapfile -d '' fichiers < <(git ls-files -z -c -o --exclude-standard -- "$@" | LC_ALL=C sort -zu)
  local f
  for f in "${fichiers[@]}"; do [[ -f "$f" ]] && presents+=("$f"); done
  {
    echo "v$VERSION"
    printf '%s\n' "${fichiers[@]}"
    ((${#presents[@]})) && printf '%s\n' "${presents[@]}" | git hash-object --stdin-paths
    # Dépendances installées : une réinstallation invalide les étapes qui les utilisent.
    for f in frontend/node_modules/.package-lock.json \
      hubspot-card/src/app/cards/node_modules/.package-lock.json; do
      [[ "$*" == *"${f%%/node_modules*}"* && -f "$f" ]] && git hash-object "$f"
    done
  } | sha256sum | cut -c1-16
}

# --- Exécution d'une étape ----------------------------------------------------------
# etape <id> <libellé> <motif du résumé> <commande> -- <chemins lus…>
declare -i en_cache=0 executees=0 echecs=0 sautees=0
etape() {
  local id=$1 libelle=$2 motif=$3 commande=$4
  shift 5
  local avant
  avant=$(empreinte "$@")
  # Un succès par empreinte, conservé : revenir à un état déjà vérifié (retrait d'un
  # essai, bascule de branche) ne relance rien non plus.
  local succes="$etat/ok/$id.$avant"
  if ((!force)) && [[ -f "$succes" ]]; then
    printf '✔ %-26s inchangé, vert à %s — %s\n' "$libelle" \
      "$(sed -n 1p "$succes")" "$(sed -n 2p "$succes")"
    en_cache+=1
    return 0
  fi
  local debut=${EPOCHREALTIME%.*} journal="$etat/$id.log" code
  bash -c "$commande" > "$journal" 2>&1
  code=$?
  executees+=1
  local duree=$((${EPOCHREALTIME%.*} - debut)) resume apres
  resume=$(grep -E -- "$motif" "$journal" | tail -1 |
    sed -E 's/\x1b\[[0-9;]*m//g; s/^[[:space:]=]+//; s/[[:space:]=]+$//')
  [[ -n "$resume" ]] || resume="ok"
  [[ "$id" == contrat ]] && resume="openapi.gen.ts conforme au backend"
  if ((code == 0)); then
    apres=$(empreinte "$@")
    # L'étape `contrat` écrit le fichier qu'elle vérifie : c'est l'état qu'elle laisse
    # qui est vert. Pour les autres, un fichier modifié pendant l'exécution (autre
    # session, autre agent) rend le résultat douteux : il n'est pas mis en cache.
    [[ "$id" == contrat ]] && succes="$etat/ok/$id.$apres"
    if [[ "$id" == contrat || "$apres" == "$avant" ]]; then
      mkdir -p "$etat/ok"
      printf '%s\n%s\n' "$(date '+%d/%m %H:%M')" "$resume" > "$succes"
      printf '✔ %-26s %3ss — %s\n' "$libelle" "$duree" "$resume"
    else
      printf '✔ %-26s %3ss — %s (fichiers modifiés pendant l’étape : non mis en cache)\n' \
        "$libelle" "$duree" "$resume"
    fi
  else
    echecs+=1
    printf '✘ %-26s %3ss — journal complet : %s\n' "$libelle" "$duree" "$journal"
    tail -n 30 "$journal" | sed -E 's/\x1b\[[0-9;]*m//g; s/^/    /'
  fi
}

carte=hubspot-card/src/app/cards

# Ce que pytest lit hors de `backend/` : le miroir de la carte et `app-hsmeta.json`
# (`test_contrat_carte.py`), les libellés de l'admin (`test_libelles.py`), les marqueurs des deux
# (`test_stubs.py`), le contrôle des listes du job 5 (`test_migrations_postgres.py`). Sans eux
# dans l'empreinte, une carte modifiée laissait `backend : pytest` « inchangé, vert ».
lus_par_pytest=(backend .github/scripts frontend/src hubspot-card/src)

# --- Corrections automatiques (avant toute empreinte) ------------------------------------
if ((corriger)); then
  # Les correcteurs réécrivent des arborescences entières : sur le checkout principal, partagé
  # entre sessions, ils toucheraient aussi le chantier des autres. Réservé aux worktrees.
  principal=$(git worktree list --porcelain | awk 'NR == 1 { print $2 }')
  if [[ "$racine" == "$principal" ]] && ((!force)); then
    echo "✘ --corriger réécrit tout backend/ et la carte, y compris les fichiers d'autres" >&2
    echo "  sessions : réservé aux worktrees. Sur main, corriger ses propres fichiers" >&2
    echo "  (ruff format <fichiers>), ou ajouter --force si l'arbre n'est pas partagé." >&2
    exit 2
  fi
  if veut backend; then
    ruff check --fix --quiet backend .github/scripts > /dev/null 2>&1
    ruff format --quiet backend .github/scripts
  fi
  if veut carte; then (cd "$carte" && npx --no-install prettier --write --log-level warn .); fi
fi

# --- Étapes, dans l'ordre de dépendance --------------------------------------------------
if veut backend; then
  etape backend-lint "backend : ruff" 'All checks passed|files? (would be|already|left)|error' \
    'ruff check backend .github/scripts && ruff format --check backend .github/scripts' \
    -- backend .github/scripts
  etape backend-tests "backend : pytest" '[0-9]+ (passed|failed|error)' \
    "cd backend && python -m pytest -n $workers -p no:warnings" \
    -- "${lus_par_pytest[@]}"
elif veut admin || veut carte; then
  # Sans `backend`, les seuls tests du job 1 qu'une modification du front ou de la carte peut
  # faire échouer — en particulier le garde-fou de contrat de la carte.
  croises="tests/test_contrat_carte.py tests/test_libelles.py tests/test_stubs.py"
  etape backend-croises "backend : tests croisés" '[0-9]+ (passed|failed|error)' \
    "cd backend && python -m pytest -p no:warnings $croises" \
    -- "${lus_par_pytest[@]}"
fi

if veut contrat; then
  # Le fichier généré est commité : régénéré ici s'il est périmé, il rejoint le diff.
  genere=frontend/src/types/openapi.gen.ts
  avant_gen=$(git hash-object "$genere")
  etape contrat "contrat : gen:api" 'openapi.gen.ts' \
    'cd frontend && npm run -s gen:api' \
    -- backend/app backend/scripts backend/pyproject.toml frontend/scripts "$genere"
  if [[ $(git hash-object "$genere") != "$avant_gen" ]]; then
    echo "  ⚠ $genere était périmé : régénéré, à inclure dans le diff"
  fi
fi

if veut admin; then
  etape admin-lint "admin : oxlint" 'Found|warning|error' \
    'cd frontend && npx --no-install oxlint' -- frontend
  etape admin-tests "admin : vitest" '^ +Tests ' \
    'cd frontend && npm test' -- frontend
  etape admin-build "admin : build" 'built in|error' \
    'cd frontend && npm run -s build' -- frontend
fi

if veut carte; then
  etape carte "carte : lint/tsc/prettier" 'All matched|Code style issues|error' \
    "cd $carte && npm run -s lint && npm run -s typecheck && npm run -s format:check" \
    -- "$carte"
fi

if veut migrations; then
  if docker info > /dev/null 2>&1; then
    # `app/core` : `env.py` lit la configuration, les modèles importent `constants`, que le
    # contrôle des listes fermées compare à la base ; `pyproject.toml` fixe Alembic et SQLAlchemy.
    etape migrations "migrations : PostgreSQL" '✔|✘' \
      'scripts/tester-migration.sh' \
      -- backend/alembic backend/alembic.ini backend/app/models backend/app/core backend/seeds \
      backend/pyproject.toml .github/scripts/migrations_postgres.py scripts/tester-migration.sh
  else
    sautees+=1
    echo "⚠ migrations : Docker indisponible, cycle PostgreSQL NON JOUÉ"
  fi
fi

# --- Bilan ------------------------------------------------------------------------------
total=$((en_cache + executees))
if ((echecs)); then
  echo "✘ $echecs étape(s) en échec sur $total ($en_cache en cache)"
  exit 1
fi
if ((sautees)); then
  echo "⚠ Vert sur $total étape(s), dont $en_cache en cache — $sautees étape(s) NON JOUÉE(S)"
  # Demandée explicitement (un agent qui a écrit une migration), l'étape sautée n'est pas un
  # succès : le code de sortie le dit à qui ne lit que lui.
  [[ " ${cibles[*]} " == *" migrations "* ]] && exit 3
  exit 0
fi
echo "✔ Tout est vert : $total étape(s), dont $en_cache en cache"
