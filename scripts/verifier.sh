#!/usr/bin/env bash
# =============================================================================
# Rejoue localement les contrôles de la CI, sans refaire ce qui n'a pas changé.
# =============================================================================
# Chaque étape reprend une commande de `.github/workflows/ci.yml` et déclare ce qu'elle
# lit : des chemins de l'arbre de travail (fichiers suivis, modifiés ou non suivis), et les
# dépendances installées qu'elle utilise (`pip freeze` du venv, lockfiles des node_modules).
# Son empreinte couvre ce contenu et le texte de sa commande : une étape passée au vert sur
# la même empreinte n'est pas relancée.
#
# Les succès sont mis en cache sous le répertoire git commun (`git rev-parse
# --git-common-dir`) : la clé étant un hash de contenu, un worktree profite des succès d'un
# autre (l'orchestrateur ne rejoue rien après fusion d'un code déjà vérifié). Les étapes
# lourdes (pytest, vitest, build, migrations) prennent un verrou commun à tous les worktrees,
# pour que des agents parallèles ne saturent pas la machine. Deux vérifications dans le même
# worktree s'attendent.
#
# Un échec laisse son journal complet dans le répertoire git du worktree — `.git/verifier/`
# sur le checkout principal, `.git/worktrees/<nom>/verifier/` ailleurs ; le chemin exact est
# affiché : le lire plutôt que relancer l'étape pour voir la sortie.
#
# Dernière ligne : `✔ Tout est vert` si tout a été joué sans réserve ; `⚠ Vert, mais : …`
# (code 0) si une étape n'a pas pu être jouée, si openapi.gen.ts vient d'être régénéré (à
# commiter), si le venv est en retard sur les versions que la CI installerait, si des
# node_modules sont en retard sur leur lockfile, ou si `npm audit` (une fois par jour) trouve
# une vulnérabilité qui rendrait le job 3 de la CI rouge ; code 3 si
# l'étape non jouée relève d'une cible demandée explicitement (pas `tout`) ; `✘` (code 1)
# en cas d'échec. Dans un worktree relié à main, des dépendances déclarées différentes de
# celles de main font échouer d'emblée (code 2).
#
# Usage : scripts/verifier.sh [cible…] [--force] [--corriger]
#   cibles   backend  ruff check + ruff format --check, pytest -n <workers>   (job 1)
#            contrat  gen:api — régénère openapi.gen.ts s'il est périmé       (job 2)
#            admin    oxlint, vitest, build (tsc -b + vite build)             (job 4)
#            carte    eslint, tsc, prettier --check, vitest                   (job 3 bis)
#            migrations  cycle PostgreSQL complet (Docker)                    (job 5)
#            tout     toutes les cibles ci-dessus (défaut)
#   `admin` et `carte` sans `backend` rejouent aussi les tests pytest qui lisent leurs sources
#   (marqueur `croise` : contrat de la carte, libellés de l'admin, marqueurs) : ils sont du
#   job 1, mais c'est une modification du front ou de la carte qui les fait échouer. Un pytest
#   complet déjà vert sur le même contenu en tient lieu.
#   Sans Docker, `migrations` est sautée et le bilan le dit ; demandée explicitement, elle fait
#   alors sortir en code 3.
#   --force     ignore les résultats en cache
#   --corriger  applique d'abord `ruff check --fix`, `ruff format` et `prettier --write` ;
#               refusé sur le checkout principal (worktrees seulement)
# Non couverts (propres à la CI) : pip-audit, images Docker. `npm audit` est rejoué au plus une
# fois par jour et par lockfile (cibles `admin`, `carte`), en avertissement.
set -uo pipefail

racine=$(git rev-parse --show-toplevel) || exit 2
# Le premier worktree listé est toujours le checkout principal.
principal=$(git worktree list --porcelain | awk 'NR == 1 { print $2 }')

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

# Les correcteurs réécrivent des arborescences entières : sur le checkout principal, partagé
# entre sessions, ils toucheraient aussi le chantier des autres. Refus avant toute action.
if ((corriger)) && [[ "$racine" == "$principal" ]]; then
  echo "✘ --corriger réécrit tout backend/, scripts/ et la carte, y compris les fichiers" >&2
  echo "  d'autres sessions : réservé aux worktrees. Sur le checkout principal, corriger ses" >&2
  echo "  propres fichiers (ruff format <fichiers>)." >&2
  exit 2
fi

((${#cibles[@]})) || cibles=(tout)
veut() { [[ " ${cibles[*]} " == *" $1 "* || " ${cibles[*]} " == *" tout "* ]]; }

cd "$racine" || exit 2
# Journaux et verrou du worktree ; cache des succès, verrou lourd et dérive : communs.
etat="$(git rev-parse --absolute-git-dir)/verifier"
commun="$(git rev-parse --path-format=absolute --git-common-dir)/verifier"
mkdir -p "$etat" "$commun/ok"

# Dans un worktree : relier venv et node_modules de main, et refuser des dépendances déclarées
# différentes de celles de main (le script le dit sur la sortie d'erreur).
scripts/preparer-worktree.sh --silencieux || exit 2
export PATH="$racine/backend/.venv/bin:$PATH"

# Workers pytest-xdist : `-n auto` en lance un par thread logique (16 sur le poste de Lino, dont
# la moitié en hyperthreading), alors que chaque test mobilise déjà 2 ou 3 threads (portail
# anyio du TestClient, pool des routes synchrones). Mesuré : 4 à 8 workers donnent 8 à 9 s,
# 16 en donnent 12 — les tests ralentissent plus vite qu'ils ne se répartissent. En mémoire,
# 8 workers prennent 1,5 Go, 4 en prennent 0,9 (2026-10-20, même durée de 12 s) : la VM WSL
# a gelé sous ce pic. Moitié des threads logiques, entre 2 et 4.
workers=$(($(nproc) / 2))
((workers < 2)) && workers=2
((workers > 4)) && workers=4

# Une seule vérification à la fois par worktree.
exec 9> "$etat/verrou"
if ! flock -n 9; then
  echo "… une autre vérification tourne dans ce worktree : attente de sa fin"
  flock 9
fi

# Les succès de plus de deux semaines ne servent plus : on les oublie.
find "$commun/ok" -type f -mtime +14 -delete 2> /dev/null
find "$commun" -maxdepth 1 \( -name 'derive.*' -o -name 'audit.*' \) -mtime +2 -delete \
  2> /dev/null

declare -a avertissements=()
carte=hubspot-card/src/app/cards

# Venv réellement utilisé : celui de main quand le worktree le relie.
venv_reel=$(readlink -f backend/.venv)
# État du venv, lu par le marqueur `@venv` des empreintes. Toute cible planifie au moins une
# étape qui le lit (`admin` et `carte` seules : les tests croisés), d'où un calcul sans
# condition. `pip freeze` (~0,2 s) plutôt que la liste des `*.dist-info` : il suit aussi une
# installation depuis une URL ou un chemin, que le seul nom de version ne distingue pas. Sans la
# ligne éditable : pip y écrit le commit courant, qui changerait à chaque commit.
gel=$(python -m pip freeze --all --exclude-editable 2> /dev/null)

# --- Dérive du venv ----------------------------------------------------------------------
# La CI installe les dernières versions permises par backend/pyproject.toml (pas de lockfile,
# choix documenté dans ce fichier). Une résolution à blanc (`pip install --dry-run`, rien
# n'est installé) donne ces versions ; les paquets locaux en retard sont signalés. Réseau
# requis : au plus une résolution par jour et par état du venv, en arrière-plan pendant les
# étapes ; un échec réseau est silencieux.
pid_derive=""
derive=""
if { veut backend || veut contrat || veut migrations; } && [[ -n "$gel" ]]; then
  derive="$commun/derive.$(date +%F).$({
    echo "$gel"
    cat backend/pyproject.toml
  } | sha256sum | cut -c1-16)"
  if [[ ! -f "$derive" ]]; then
    (
      rapport=$(mktemp)
      trap 'rm -f "$rapport" "$derive.$$"' EXIT
      if timeout 90 python -m pip install --dry-run --quiet --no-input \
        --disable-pip-version-check --retries 1 --timeout 10 \
        --upgrade --upgrade-strategy eager --report "$rapport" \
        -e "$racine/backend[dev]" > /dev/null 2>&1; then
        python - "$rapport" > "$derive.$$" << 'EOF' && mv "$derive.$$" "$derive"
import json, sys
from importlib.metadata import PackageNotFoundError, version

for paquet in json.load(open(sys.argv[1]))["install"]:
    if (paquet["download_info"].get("dir_info") or {}).get("editable"):
        continue
    nom, cible = paquet["metadata"]["name"], paquet["metadata"]["version"]
    try:
        installe = version(nom)
    except PackageNotFoundError:
        installe = "absent"
    if installe != cible:
        print(f"{nom} {installe} → {cible}")
EOF
      else
        echo "# résolution impossible (réseau ?)" > "$derive"
      fi
    ) 8>&- 9>&- &
    pid_derive=$!
  fi
fi

# --- Audit npm -----------------------------------------------------------------------------
# Le job 3 de la CI passe chaque lockfile à `npm audit` : un avis de sécurité publié le rend
# rouge sans qu'aucun fichier ait changé, ce que le cache par contenu ne peut pas voir. Même
# commande, au plus une fois par jour et par état du lockfile, en arrière-plan pendant les
# étapes. Un échec réseau est silencieux et retenu une heure seulement : retenu pour la
# journée, il masquerait un avis publié dans l'après-midi. Seules les sévérités qui font
# échouer la CI (`--audit-level=high`) sont retenues.
declare -a audit_libelles=() audit_dossiers=() audit_fichiers=() audit_pids=()
lancer_audit() { # <libellé> <dossier du lockfile>
  local fichier
  fichier="$commun/audit.$(date +%F).$(git hash-object "$2/package-lock.json" | cut -c1-16)"
  audit_libelles+=("$1") audit_dossiers+=("$2") audit_fichiers+=("$fichier")
  if [[ -f "$fichier" || -n $(find "$fichier.echec" -mmin -60 2> /dev/null) ]]; then
    audit_pids+=("")
    return
  fi
  (
    rapport=$(mktemp)
    trap 'rm -f "$rapport" "$fichier.$$"' EXIT
    # Code 1 quand une vulnérabilité est trouvée : seul le JSON dit si l'audit a abouti.
    (cd "$2" && timeout 60 npm audit --audit-level=high --package-lock-only --json) \
      > "$rapport" 2> /dev/null
    if python - "$rapport" > "$fichier.$$" << 'EOF'; then
import json, sys

try:
    rapport = json.load(open(sys.argv[1]))
except ValueError:
    sys.exit(1)
if "error" in rapport or "vulnerabilities" not in rapport:
    sys.exit(1)
for nom, avis in sorted(rapport["vulnerabilities"].items()):
    if avis["severity"] in ("high", "critical"):
        print(f"{nom} {avis['range']} ({avis['severity']})")
EOF
      mv "$fichier.$$" "$fichier"
    else
      touch "$fichier.echec"
    fi
  ) 8>&- 9>&- &
  audit_pids+=("$!")
}
if veut admin; then lancer_audit admin frontend; fi
if veut carte; then lancer_audit carte "$carte"; fi

# --- Empreinte -----------------------------------------------------------------------------
# empreinte <commande> <chemin ou marqueur…>
# Texte de la commande, liste triée des fichiers (suivis + non suivis non ignorés, hors
# node_modules) puis hash de leur contenu courant : une suppression, un ajout ou une
# modification change l'empreinte. Marqueurs des dépendances installées : `@venv` (pip
# freeze), `@node-admin` et `@node-carte` (lockfile installé dans node_modules).
empreinte() {
  local commande=$1 a f
  shift
  local -a chemins=() marqueurs=() fichiers=() presents=()
  for a in "$@"; do
    if [[ "$a" == @* ]]; then marqueurs+=("$a"); else chemins+=("$a"); fi
  done
  # node_modules filtré en sortie, pas par un pathspec `:(exclude)` : avec `-c -o`, git 2.43
  # rend une liste VIDE pour la carte dès qu'un motif d'exclusion est donné — l'empreinte ne
  # couvrait plus aucun fichier, et l'étape restait « inchangé » quoi qu'on modifie.
  mapfile -d '' fichiers < <(git ls-files -z -c -o --exclude-standard -- "${chemins[@]}" |
    grep -zEv '(^|/)node_modules(/|$)' | LC_ALL=C sort -zu)
  for f in "${fichiers[@]}"; do [[ -f "$f" ]] && presents+=("$f"); done
  {
    printf '%s\n' "$commande"
    printf '%s\n' "${fichiers[@]}"
    ((${#presents[@]})) && printf '%s\n' "${presents[@]}" | git hash-object --stdin-paths
    for a in "${marqueurs[@]}"; do
      case "$a" in
        @venv) printf '%s\n' "$gel" ;;
        @node-admin) git hash-object frontend/node_modules/.package-lock.json 2> /dev/null ;;
        @node-carte) git hash-object "$carte/node_modules/.package-lock.json" 2> /dev/null ;;
      esac
    done
  } | sha256sum | cut -c1-16
}

# --- Exécution d'une étape ------------------------------------------------------------------
# etape [--lourd] [--si <test> <raison>] <id> <libellé> <motif du résumé> <commande> -- <lus…>
#   --lourd  prend le verrou commun à tous les worktrees pendant l'exécution
#   --si     condition d'exécution : faute de quoi l'étape n'est pas jouée (avertissement),
#            sauf si un succès est déjà en cache pour la même empreinte
#   --couverte-par <id> <commande>
#            étape incluse dans une autre, qui lit les mêmes entrées : un succès de celle-ci
#            pour la même empreinte vaut succès (affiché en cache)
declare -i en_cache=0 executees=0 echecs=0
declare -a non_jouees=() # identifiants des étapes sautées faute de leur condition --si
etape() {
  local lourd=0 si="" raison="" id_large="" commande_large=""
  while [[ "$1" == --* ]]; do
    case "$1" in
      --lourd) lourd=1 && shift ;;
      --si) si=$2 raison=$3 && shift 3 ;;
      --couverte-par) id_large=$2 commande_large=$3 && shift 3 ;;
    esac
  done
  local id=$1 libelle=$2 motif=$3 commande=$4
  shift 5
  local avant succes large
  # Un succès par empreinte, conservé : revenir à un état déjà vérifié (retrait d'un
  # essai, bascule de branche, fusion) ne relance rien non plus.
  en_cache_pour() {
    avant=$(empreinte "$commande" "$@")
    succes="$commun/ok/$id.$avant"
    ((!force)) || return 1
    [[ -f "$succes" ]] && return 0
    [[ -n "$id_large" ]] || return 1
    large="$commun/ok/$id_large.$(empreinte "$commande_large" "$@")"
    [[ -f "$large" ]] && succes=$large
  }
  afficher_cache() {
    printf '✔ %-26s inchangé, vert à %s — %s\n' "$libelle" \
      "$(sed -n 1p "$succes")" "$(sed -n 2p "$succes")"
    en_cache+=1
  }
  if en_cache_pour "$@"; then
    afficher_cache
    return 0
  fi
  if [[ -n "$si" ]] && ! bash -c "$si" > /dev/null 2>&1 8>&- 9>&-; then
    printf '⚠ %-26s non jouée : %s\n' "$libelle" "$raison"
    avertissements+=("$libelle non jouée ($raison)")
    non_jouees+=("$id")
    return 0
  fi
  if ((lourd)); then
    exec 8> "$commun/verrou-lourd"
    if ! flock -n 8; then
      echo "… $libelle : une étape lourde tourne déjà (autre worktree ou session) —" \
        "attente du verrou commun"
      flock 8
      # L'autre vérification portait peut-être sur le même contenu.
      if en_cache_pour "$@"; then
        exec 8>&-
        afficher_cache
        return 0
      fi
    fi
  fi
  local debut=${EPOCHREALTIME%.*} journal="$etat/$id.log" code
  bash -c "$commande" > "$journal" 2>&1 8>&- 9>&-
  code=$?
  ((lourd)) && exec 8>&-
  executees+=1
  local duree=$((${EPOCHREALTIME%.*} - debut)) resume apres
  resume=$(grep -E -- "$motif" "$journal" | tail -1 |
    sed -E 's/\x1b\[[0-9;]*m//g; s/^[[:space:]=]+//; s/[[:space:]=]+$//')
  [[ -n "$resume" ]] || resume="ok"
  [[ "$id" == contrat ]] && resume="openapi.gen.ts conforme au backend"
  if ((code == 0)); then
    apres=$(empreinte "$commande" "$@")
    # L'étape `contrat` écrit le fichier qu'elle vérifie : c'est l'état qu'elle laisse
    # qui est vert. Pour les autres, un fichier modifié pendant l'exécution (autre
    # session, autre agent) rend le résultat douteux : il n'est pas mis en cache.
    [[ "$id" == contrat ]] && succes="$commun/ok/$id.$apres"
    if [[ "$id" == contrat || "$apres" == "$avant" ]]; then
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

# --- Corrections automatiques (avant toute empreinte) ------------------------------------
if ((corriger)); then
  if veut backend; then
    ruff check --fix --quiet backend .github/scripts scripts > /dev/null 2>&1
    ruff format --quiet backend .github/scripts scripts
  fi
  if veut carte; then (cd "$carte" && npx --no-install prettier --write --log-level warn .); fi
fi

# --- Étapes, dans l'ordre de dépendance --------------------------------------------------
# Ce que pytest lit hors de `backend/` : le miroir de la carte et `app-hsmeta.json`
# (`test_contrat_carte.py`), les libellés de l'admin (`test_libelles.py`), les marqueurs des deux
# (`test_stubs.py`), le contrôle des listes du job 5 (`test_migrations_postgres.py`).
lus_par_pytest=(backend .github/scripts frontend/src hubspot-card/src @venv)
pytest_complet="cd backend && python -m pytest -n $workers --disable-warnings"
if veut backend; then
  python_lu="backend .github/scripts scripts"
  etape backend-lint "backend : ruff" 'All checks passed|files? (would be|already|left)|error' \
    "ruff check $python_lu && ruff format --check $python_lu" \
    -- backend .github/scripts 'scripts/*.py' scripts/ruff.toml @venv
  etape --lourd backend-tests "backend : pytest" '[0-9]+ (passed|failed|error)' \
    "$pytest_complet" -- "${lus_par_pytest[@]}"
elif veut admin || veut carte; then
  # Sans `backend`, les seuls tests du job 1 qu'une modification du front ou de la carte peut
  # faire échouer — en particulier le garde-fou de contrat de la carte : ceux qui portent le
  # marqueur `croise` (backend/pyproject.toml). Un pytest complet vert sur le même contenu les
  # a déjà joués.
  etape --couverte-par backend-tests "$pytest_complet" \
    backend-croises "backend : tests croisés" '[0-9]+ (passed|failed|error)' \
    "cd backend && python -m pytest --disable-warnings -m croise" \
    -- "${lus_par_pytest[@]}"
fi

if veut contrat; then
  # Le fichier généré est commité : régénéré ici s'il est périmé, il rejoint le diff.
  genere=frontend/src/types/openapi.gen.ts
  avant_gen=$(git hash-object "$genere")
  etape contrat "contrat : gen:api" 'openapi.gen.ts' \
    'cd frontend && npm run -s gen:api' \
    -- backend/app backend/scripts backend/pyproject.toml frontend/scripts "$genere" \
    @venv @node-admin
  if [[ $(git hash-object "$genere") != "$avant_gen" ]]; then
    echo "  ⚠ $genere était périmé : régénéré, à inclure dans le diff"
    avertissements+=("openapi.gen.ts régénéré, à commiter")
  fi
fi

if veut admin; then
  etape admin-lint "admin : oxlint" 'Found|warning|error' \
    'cd frontend && npx --no-install oxlint' -- frontend @node-admin
  etape --lourd admin-tests "admin : vitest" '^ +Tests ' \
    'cd frontend && npm test' -- frontend @node-admin
  etape --lourd admin-build "admin : build" 'built in|error' \
    'cd frontend && npm run -s build' -- frontend @node-admin
fi

if veut carte; then
  etape carte "carte : lint/tsc/prettier" 'All matched|Code style issues|error' \
    "cd $carte && npm run -s lint && npm run -s typecheck && npm run -s format:check" \
    -- "$carte" @node-carte
  etape --lourd carte-tests "carte : vitest" '^ +Tests ' \
    "cd $carte && npm test" -- "$carte" @node-carte
fi

if veut migrations; then
  etape --lourd --si 'docker info' 'Docker indisponible' \
    migrations "migrations : PostgreSQL" '✔|✘' 'scripts/tester-migration.sh' \
    -- backend/alembic backend/alembic.ini backend/app/models backend/app/core backend/seeds \
    backend/app/schemas/etude_json \
    backend/pyproject.toml .github/scripts/migrations_postgres.py scripts/tester-migration.sh \
    @venv
fi

# --- Dérive du venv : résultat ------------------------------------------------------------
if [[ -n "$derive" ]]; then
  if [[ -n "$pid_derive" ]] && kill -0 "$pid_derive" 2> /dev/null; then
    echo "… dérive du venv : résolution des dernières versions permises (réseau, une fois par jour)"
  fi
  [[ -n "$pid_derive" ]] && wait "$pid_derive"
  if [[ -f "$derive" ]] && grep -qv '^#' "$derive"; then
    retard=$(grep -cv '^#' "$derive")
    echo "⚠ venv en retard sur les versions que la CI installerait (backend/pyproject.toml) :"
    grep -v '^#' "$derive" | head -8 | sed 's/^/    /'
    ((retard > 8)) && echo "    … et $((retard - 8)) autre(s) : liste complète dans $derive"
    echo "  Rien n'est installé automatiquement. Mettre à jour, depuis le checkout principal :"
    echo "  cd $(dirname "$venv_reel") && .venv/bin/pip install -U \\"
    echo "    --upgrade-strategy eager -e '.[dev]'"
    avertissements+=("venv en retard de $retard paquet(s) sur la CI")
  fi
fi

# --- node_modules en retard sur leur lockfile ---------------------------------------------
# Version de chaque paquet du lockfile commité, lue dans son package.json installé : un `git
# pull` qui change le lockfile ne réinstalle rien, et les étapes jouaient alors d'autres
# versions que la CI. Pas node_modules/.package-lock.json : constaté le 2026-10-27, il annonçait
# vitest 5.0.3 sur un vitest 4.1.11 installé. Un paquet optionnel absent n'est pas un écart :
# npm n'installe que ceux de la plateforme. Dans un worktree, les node_modules sont ceux de main
# (lien) ou les siens.
node_en_retard() { # <libellé> <dossier du lockfile>
  local ecarts nombre
  [[ -d "$2/node_modules" ]] || return 0
  ecarts=$(python - "$2" << 'EOF'
import json, sys
from pathlib import Path

dossier = Path(sys.argv[1])
paquets = json.load(open(dossier / "package-lock.json"))["packages"]
racine = paquets.pop("", {})
directs = {f"node_modules/{nom}" for cle in ("dependencies", "devDependencies")
           for nom in racine.get(cle, {})}
ecarts = []
for chemin, paquet in paquets.items():
    if paquet.get("link"):
        continue
    try:
        present = json.load(open(dossier / chemin / "package.json"))["version"]
    except FileNotFoundError:
        if paquet.get("optional"):
            continue
        present = "absent"
    if present != paquet["version"]:
        ecarts.append((chemin not in directs, chemin, present, paquet["version"]))
# Les dépendances directes d'abord : ce sont elles que les étapes appellent.
for _, chemin, present, attendu in sorted(ecarts):
    print(f"{chemin.removeprefix('node_modules/')} {present} → {attendu}")
EOF
  )
  [[ -n "$ecarts" ]] || return 0
  nombre=$(wc -l <<< "$ecarts")
  echo "⚠ $2/node_modules en retard sur son package-lock.json ($1 : les étapes ne jouent pas" \
    "les versions de la CI) :"
  head -8 <<< "$ecarts" | sed 's/^/    /'
  ((nombre > 8)) && echo "    … et $((nombre - 8)) autre(s)"
  echo "  Rien n'est installé automatiquement. Réinstaller depuis le lockfile :"
  echo "  cd $(dirname "$(readlink -f "$2/node_modules")") && npm ci"
  avertissements+=("node_modules $1 en retard de $nombre paquet(s) sur le lockfile")
}
if veut admin || veut contrat; then node_en_retard admin frontend; fi
if veut carte; then node_en_retard carte "$carte"; fi

# --- Audit npm : résultat -----------------------------------------------------------------
for i in "${!audit_libelles[@]}"; do
  libelle=${audit_libelles[i]} fichier=${audit_fichiers[i]} pid=${audit_pids[i]}
  if [[ -n "$pid" ]]; then
    if kill -0 "$pid" 2> /dev/null; then
      echo "… audit npm $libelle : avis de sécurité du jour (réseau, une fois par jour)"
    fi
    wait "$pid"
  fi
  [[ -f "$fichier" ]] && grep -qv '^#' "$fichier" || continue
  nombre=$(grep -cv '^#' "$fichier")
  echo "⚠ npm audit $libelle : $nombre paquet(s) vulnérable(s), le job 3 de la CI sera rouge :"
  grep -v '^#' "$fichier" | sed 's/^/    /'
  echo "  Corriger dans un worktree : cd ${audit_dossiers[i]} && npm audit fix --package-lock-only"
  avertissements+=("npm audit $libelle : $nombre paquet(s) vulnérable(s)")
done

# --- Bilan ------------------------------------------------------------------------------
total=$((en_cache + executees))
if ((echecs)); then
  echo "✘ $echecs étape(s) en échec sur $total ($en_cache en cache)"
  exit 1
fi
if ((${#avertissements[@]})); then
  liste=$(printf '%s ; ' "${avertissements[@]}")
  echo "⚠ Vert, mais : ${liste% ; } — $total étape(s), dont $en_cache en cache"
  # Une étape sautée d'une cible demandée explicitement (un agent qui a écrit une migration)
  # n'est pas un succès : le code de sortie le dit à qui ne lit que lui. La cible d'une étape
  # est le préfixe de son identifiant.
  for id in "${non_jouees[@]}"; do
    [[ " ${cibles[*]} " == *" ${id%%-*} "* ]] && exit 3
  done
  exit 0
fi
echo "✔ Tout est vert : $total étape(s), dont $en_cache en cache"
