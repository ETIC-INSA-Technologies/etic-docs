#!/usr/bin/env bash
# =============================================================================
# Rejoue localement les contrôles de la CI, sans refaire ce qui n'a pas changé.
# =============================================================================
# Gabarit du plugin `methode` (dépôt claude-outils). Seul le bloc PROJET ci-dessous est propre
# à ce dépôt ; le moteur qui le suit est commun à tous les projets : pour le mettre à jour,
# recopier le moteur du gabarit plutôt que le modifier ici.
#
# Chaque étape déclare ce qu'elle lit : des chemins de l'arbre de travail (fichiers suivis,
# modifiés ou non suivis) et des marqueurs de dépendances installées (`@nom`, voir MARQUEURS).
# Son empreinte couvre ce contenu et le texte de sa commande : une étape passée au vert sur la
# même empreinte n'est pas relancée.
#
# Les succès sont mis en cache sous le répertoire git commun (`git rev-parse --git-common-dir`) :
# la clé étant un hash de contenu, un worktree profite des succès d'un autre (rien n'est rejoué
# après fusion d'un code déjà vérifié). Les étapes lourdes prennent un verrou commun à tous les
# worktrees, pour que des agents parallèles ne saturent pas la machine. Deux vérifications dans
# le même worktree s'attendent.
#
# Un échec laisse son journal complet dans le répertoire git du worktree — `.git/verifier/` sur
# le checkout principal, `.git/worktrees/<nom>/verifier/` ailleurs ; le chemin exact est
# affiché : le lire plutôt que relancer l'étape pour voir la sortie.
#
# Des contrôles complètent les étapes : ce qui ne fait pas échouer la CI aujourd'hui mais la
# fera mentir ou rougir — dépendances installées en retard sur leur déclaration, vulnérabilité
# publiée depuis le dernier push. Leurs constats sont des avertissements. Un contrôle
# `--quotidien` (réseau) tourne en arrière-plan pendant les étapes, au plus une fois par jour et
# par état de ce qu'il lit.
#
# Dernière ligne et code de sortie :
#   ✔ Tout est vert : …    0
#   ⚠ Vert, mais : …       0 — une étape n'a pas pu être jouée, des fichiers régénérés sont à
#                          commiter, ou un contrôle a des constats ; 3 si l'étape non jouée
#                          relève d'une cible demandée explicitement (pas `tout`)
#   ✘ … en échec …         1
#   usage, préparation du worktree (dépendances différentes de main) : 2
#
# Usage : scripts/verifier.sh [cible…] [--force] [--corriger]
#   cibles      celles du projet (--help les liste) ; `tout` (défaut) les joue toutes
#   --force     ignore les résultats en cache
#   --corriger  applique d'abord les correcteurs (formateurs) des cibles demandées ;
#               refusé sur le checkout principal (worktrees seulement)
set -uo pipefail

# ┌─ PROJET ───────────────────────────────────────────────────────────────────────────────
# Cibles, dans l'ordre d'exécution : « nom  description » (la description sert à --help).
# Noms sans tiret. L'identifiant de chaque étape commence par le nom de sa cible (`tests`,
# `tests-unitaires`…) : c'est ainsi qu'une étape non jouée est rattachée à sa cible.
#
# ETIC Docs : chaque étape reprend une commande de `.github/workflows/ci.yml`, de sorte que
# `✔` sur toutes les cibles implique une CI verte ; `⚠` nomme ce qui la rougirait (audit,
# dépendances installées qui ne sont pas celles des lockfiles, fichier régénéré à commiter) ou
# une étape non jouée. Seuls échappent au poste : un avis de sécurité publié entre ce passage et
# le push, et ce qui ne s'exerce que sur GitHub (résolution des actions, cache, concurrence).
#
# Le pytest du job 1 est joué en deux étapes : les tests qui lisent les sources du front ou de
# la carte (marqueur `croise` : contrat de la carte, libellés de l'admin, marqueurs) à part,
# aussi pour `admin` et `carte` — c'est une modification du front ou de la carte qui les fait
# échouer —, et tous les autres, que seule une modification du backend relance. Sans Docker,
# `migrations` et `images` sont sautées ; demandées explicitement, elles font alors sortir en
# code 3. Les audits du job 3 sont des contrôles (réseau), joués à chaque exécution.
CIBLES=(
  "backend     uv.lock à jour, ruff, pytest -n <workers>               (job 1)"
  "contrat     gen:api — régénère openapi.gen.ts s'il est périmé       (job 2)"
  "admin       oxlint, vitest, build (tsc -b + vite build)             (job 4)"
  "carte       eslint, tsc, prettier --check, vitest                   (job 3 bis)"
  "migrations  cycle PostgreSQL complet (Docker)                       (job 5)"
  "images      versions des images, build et démarrage (Docker)        (job 6)"
)

# Le venv du backend (celui de main dans un worktree, par lien) porte python, ruff et pytest.
export PATH="$(git rev-parse --show-toplevel)/backend/.venv/bin:$PATH"
carte=hubspot-card/src/app/cards

# Workers pytest-xdist : `-n auto` en lance un par thread logique (16 sur le poste de Lino, dont
# la moitié en hyperthreading), alors que chaque test mobilise déjà 2 ou 3 threads (portail
# anyio du TestClient, pool des routes synchrones). Mesuré : 4 à 8 workers donnent 8 à 9 s,
# 16 en donnent 12 — les tests ralentissent plus vite qu'ils ne se répartissent. En mémoire,
# 8 workers prennent 1,5 Go, 4 en prennent 0,9 (2026-10-20, même durée de 12 s) : la VM WSL
# a gelé sous ce pic. Moitié des threads logiques, entre 2 et 4.
workers=$(($(nproc) / 2))
((workers < 2)) && workers=2
((workers > 4)) && workers=4

# Marqueurs de dépendances installées : une commande, lancée depuis la racine, dont la sortie
# entre dans l'empreinte des étapes qui citent le marqueur (une mise à jour des dépendances
# invalide leur cache). Évaluée une fois par exécution ; elle peut appeler les aides du moteur
# (`npm_versions`…). Une sortie vide est une erreur : le cache ne reposerait sur rien.
# `pip freeze` plutôt que la liste des `*.dist-info` : il suit aussi une installation depuis une
# URL ou un chemin, que le seul nom de version ne distingue pas. Sans la ligne éditable : pip y
# écrit le commit courant, qui changerait à chaque commit.
declare -A MARQUEURS=(
  [@venv]="python -m pip freeze --all --exclude-editable"
  [@node-admin]="npm_versions frontend"
  [@node-carte]="npm_versions $carte"
)

# Code Python que ruff vérifie (étape backend-lint) et corrige (--corriger).
python_lu="backend .github/scripts scripts"

# Correcteurs appliqués par --corriger, avant toute empreinte, pour les cibles demandées.
corriger_projet() {
  if veut backend; then
    ruff check --fix --quiet $python_lu > /dev/null 2>&1
    ruff format --quiet $python_lu
  fi
  if veut carte; then (cd "$carte" && npx --no-install prettier --write --log-level warn .); fi
}

# Étapes : etape [options] <id> <libellé> <motif du résumé> <commande> -- <lus…>
#   <motif>  regex étendue : la dernière ligne du journal qui y répond sert de résumé
#   <lus>    chemins (fichiers ou dossiers) et marqueurs `@…` que la commande lit
#   --lourd                 prend le verrou commun à tous les worktrees pendant l'exécution
#   --si <test> <raison>    jouée seulement si la commande <test> réussit ; sinon ⚠, sauf si
#                           un succès est déjà en cache pour la même empreinte
#   --ecrit <chemin>        la commande régénère ce chemin suivi, qu'elle lit aussi (code
#                           généré) : s'il change, c'est l'état qu'elle laisse qui est mis en
#                           cache, et il est signalé (à commiter)
#   --couverte-par <id> <commande>
#                           étape incluse dans une autre, qui lit les mêmes entrées : un succès
#                           de celle-ci pour la même empreinte vaut succès
# Contrôles : controle [options] <id> <libellé> <commande> -- <lus…>
#   <commande>  chaque ligne de sa sortie est un constat, aucune = rien à signaler ; un code non
#               nul = contrôle impossible. Évaluée dans le script : elle peut appeler les aides
#               du moteur. Sa sortie d'erreur va au journal `<id>.log`.
#   <lus>       comme pour une étape ; n'entrent que dans la clé d'un contrôle `--quotidien`
#   --quotidien  au plus une fois par jour et par empreinte de <lus> (commande réseau) ; un
#                échec est silencieux et retenu une heure. Sans cette option, joué à chaque
#                exécution, et un échec est signalé.
#   --conseil <texte>  affiché sous les constats (la commande qui y remédie)
# Aides du moteur (voir « Aides ») : npm_versions <dossier>, npm_retard <dossier>,
# npm_audit <dossier> [niveau], pip_audit <python>.
#
# Venv différent du lock : la CI et l'image installent backend/uv.lock. Une synchronisation à
# blanc (`uv sync --dry-run`, rien n'est installé ni téléchargé) liste ce qu'il faudrait changer
# au venv ; les paquets qui diffèrent sont des constats — le paquet du projet excepté, éditable
# et installé depuis un autre chemin dans un worktree relié. Un lock en retard sur
# pyproject.toml est aussi un constat (l'étape backend-lock le fait échouer).
venv_ecart() {
  local sortie
  sortie=$(cd backend && timeout 90 uv sync --locked --extra dev --dry-run --offline 2>&1) || {
    if grep -q 'needs to be updated' <<< "$sortie"; then
      echo "uv.lock en retard sur pyproject.toml : cd backend && uv lock, puis commiter uv.lock"
      return 0
    fi
    echo "$sortie" >&2
    return 1
  }
  python -I -c '
import re, sys

avant, apres = {}, {}
for ligne in sys.stdin:
    trouve = re.match(r"^ ([-+~]) ([A-Za-z0-9._-]+)(?:==| @ )(\S+)", ligne)
    if trouve and trouve[2] != "etic-docs-backend":
        (avant if trouve[1] == "-" else apres)[trouve[2]] = trouve[3]
for nom in sorted(avant.keys() | apres.keys()):
    installe, cible = avant.get(nom, "absent"), apres.get(nom, "à retirer")
    print(f"{nom} {installe} → {cible}")
' <<< "$sortie"
}

# uv_ecart : le uv qui écrit le lock sur le poste n'est pas celui qui le lit en CI et dans
# l'image (version de backend/Dockerfile) — un autre uv peut l'écrire autrement.
uv_ecart() {
  local poste ci
  ci=$(bash .github/scripts/version-uv.sh) || return 1
  poste=$(uv --version | cut -d ' ' -f 2) || return 1
  [[ "$poste" == "$ci" ]] || echo "uv $poste sur le poste, $ci dans backend/Dockerfile"
}

# pip_audit_lock : l'audit du job 3 — `pip-audit --strict` de backend/uv.lock exporté (extra
# `dev` compris, sans le paquet du projet), et non du venv : l'export porte aussi les paquets
# d'autres plateformes (Windows, emscripten), que la CI audite. Même sortie que `pip_audit` du
# moteur : une vulnérabilité par ligne ; code 1 si l'audit n'a pas abouti.
pip_audit_lock() {
  local gel rapport
  gel=$(mktemp)
  (cd backend && uv export --locked --extra dev --no-emit-project --format requirements-txt \
    --quiet --output-file "$gel") &&
    rapport=$(timeout 180 python -m pip_audit --strict --progress-spinner off --disable-pip \
      -r "$gel" -f json 2> /dev/null)
  rm -f "$gel"
  python -I -c '
import json, sys

try:
    paquets = json.load(sys.stdin)["dependencies"]
except (ValueError, KeyError):
    sys.exit(1)
for paquet in paquets:
    nom, version = paquet["name"], paquet["version"]
    for avis in paquet.get("vulns", []):
        ident, correctif = avis["id"], ", ".join(avis.get("fix_versions", [])) or "aucun"
        print(f"{nom} {version} : {ident} (corrigé en {correctif})")
' <<< "${rapport:-}"
}

# controle_node <cible> <dossier> <@marqueur> : node_modules en retard sur leur lockfile ; le
# conseil vise la vraie installation (celle de main par le lien, ou celle du worktree).
controle_node() {
  local installe
  installe=$(dirname "$(readlink -f "$2/node_modules")")
  controle --conseil "Réinstaller depuis le lockfile : cd $installe && npm ci" \
    "$1-node" "$1 : node_modules en retard sur le lockfile" "npm_retard $2" \
    -- "$2/package-lock.json" "$3"
}

# Les audits sont joués à chaque exécution, pas `--quotidien` : un échec réseau est alors
# signalé (⚠) au lieu d'être tu une heure, et un avis publié depuis la veille est vu — `✔` ne
# doit pas pouvoir s'afficher sans que l'audit de la CI ait été rejoué. Quelques secondes.
# controle_npm_audit <cible> <dossier> : `npm audit --audit-level=high` du job 3.
controle_npm_audit() {
  controle --conseil "Dans un worktree : cd $2 && npm audit fix --package-lock-only" \
    "$1-audit" "$1 : npm audit (job 3)" "npm_audit $2 high" -- "$2/package-lock.json"
}

controles_projet() {
  if veut backend || veut contrat || veut migrations; then
    # Le conseil vise la vraie installation : celle de main par le lien, ou celle du worktree
    # (lock différent de main, installée par preparer-worktree.sh). Sans réseau : à chaque
    # exécution, car des tests joués sur un autre venv que le lock ne prédisent pas la CI.
    local venv
    venv=$(dirname "$(readlink -f backend/.venv)")
    controle \
      --conseil "Rien n'est installé automatiquement : cd $venv && uv sync --locked --extra dev" \
      backend-venv "backend : venv différent de uv.lock" venv_ecart \
      -- backend/uv.lock backend/pyproject.toml @venv
  fi
  if veut backend; then
    controle --conseil "uv self update <la version de backend/Dockerfile>" \
      backend-uv "backend : uv du poste différent de la CI" uv_ecart -- backend/Dockerfile
    controle --conseil "Dans un worktree : cd backend && uv lock --upgrade-package <paquet> \
(et la borne de pyproject.toml si le correctif la dépasse)." \
      backend-audit "backend : pip-audit (job 3)" pip_audit_lock \
      -- backend/uv.lock backend/pyproject.toml
  fi
  if veut admin || veut contrat; then controle_node admin frontend @node-admin; fi
  if veut admin; then controle_npm_audit admin frontend; fi
  if veut carte; then
    controle_node carte "$carte" @node-carte
    controle_npm_audit carte "$carte"
  fi
}

# pytest en deux étapes, pour qu'une modification du front ou de la carte ne relance pas toute la
# suite : seuls les tests `croise` lisent leurs sources — le miroir de la carte et
# `app-hsmeta.json` (`test_contrat_carte.py`), les libellés de l'admin (`test_libelles.py`), les
# marqueurs des deux (`test_stubs.py`). Hors de `backend/`, les autres ne lisent que le contrôle
# des listes du job 5 (`test_migrations_postgres.py`). Un test qui lirait le front sans le
# marqueur échapperait à l'empreinte ici, pas à la CI, qui joue toute la suite d'un coup.
lus_par_pytest=(backend .github/scripts @venv)
lus_par_croises=("${lus_par_pytest[@]}" frontend/src hubspot-card/src)

etapes_projet() {
  if veut backend; then
    # Chaque job de la CI installe le backend par `uv sync --locked` : un lock en retard sur
    # pyproject.toml les fait tous échouer (et le build de l'image). Sans réseau.
    etape backend-lock "backend : uv.lock à jour" 'Resolved|needs to be updated|error' \
      'cd backend && uv lock --check --offline' -- backend/pyproject.toml backend/uv.lock
    etape backend-lint "backend : ruff" 'All checks passed|files? (would be|already|left)|error' \
      "ruff check $python_lu && ruff format --check $python_lu" \
      -- backend .github/scripts 'scripts/*.py' scripts/ruff.toml @venv
    etape --lourd backend-tests "backend : pytest" '[0-9]+ (passed|failed|error)' \
      "cd backend && python -m pytest -n $workers --disable-warnings -m 'not croise'" \
      -- "${lus_par_pytest[@]}"
  fi
  if veut backend || veut admin || veut carte; then
    # Collecte bornée aux fichiers qui citent le marqueur : collecter toute la suite pour en
    # garder 50 coûtait 3 s de plus que les tests eux-mêmes.
    etape backend-croises "backend : tests croisés" '[0-9]+ (passed|failed|error)' \
      "cd backend && python -m pytest --disable-warnings -m croise \
\$(grep -l 'mark\.croise' tests/test_*.py)" \
      -- "${lus_par_croises[@]}"
  fi

  if veut contrat; then
    # Le fichier généré est commité : régénéré ici s'il est périmé, il rejoint le diff. Lourde :
    # gen:api passe par frontend/node_modules/.tmp, celui de main dans tout worktree relié.
    etape --lourd --ecrit frontend/src/types/openapi.gen.ts contrat "contrat : gen:api" \
      'openapi-typescript [0-9]' \
      'cd frontend && npm run -s gen:api' \
      -- backend/app backend/scripts backend/pyproject.toml frontend/scripts \
      frontend/src/types/openapi.gen.ts @venv @node-admin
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
      backend/pyproject.toml .github/scripts/migrations_postgres.py scripts/tester-migration.sh \
      @venv
  fi

  if veut images; then
    # Sans Docker : ce que l'action `installer-backend` lit dans backend/Dockerfile (version de
    # uv, par le même script) et l'alignement du Python de l'image, que le job 6 exige.
    etape images-versions "images : versions de uv et Python" 'python [0-9]|error' \
      'uv=$(bash .github/scripts/version-uv.sh) || exit 1
       echo "uv $uv"
       bash .github/scripts/python-image.sh' \
      -- backend/Dockerfile backend/.python-version .github/scripts/version-uv.sh \
      .github/scripts/python-image.sh
    # Ce que lisent les deux contextes Docker (tests exclus par .dockerignore) et le script.
    etape --lourd --si 'docker info' 'Docker indisponible' \
      images "images : build et démarrage" '✔|✘' 'scripts/tester-images.sh' \
      -- backend/Dockerfile backend/.dockerignore backend/pyproject.toml backend/uv.lock \
      backend/.python-version backend/app backend/alembic backend/alembic.ini backend/seeds \
      backend/scripts backend/docker-entrypoint.py frontend .github/scripts/migrations_postgres.py \
      .github/scripts/python-image.sh scripts/tester-images.sh @venv
  fi
}
# └─ fin du bloc PROJET ─────────────────────────────────────────────────────────────────

# ═══ Moteur commun (gabarit methode) ═════════════════════════════════════════════════════

racine=$(git rev-parse --show-toplevel) || exit 2
# Le premier worktree listé est toujours le checkout principal.
principal=$(git worktree list --porcelain | awk 'NR == 1 { print $2 }')

noms=()
for c in "${CIBLES[@]}"; do noms+=("${c%% *}"); done

force=0
corriger=0
cibles=()
for argument in "$@"; do
  case "$argument" in
    --force) force=1 ;;
    --corriger) corriger=1 ;;
    -h | --help)
      sed -n '2,/^set -uo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
      echo
      echo "Cibles de ce projet :"
      printf '  %s\n' "${CIBLES[@]}" "tout  toutes les cibles (défaut)"
      exit 0
      ;;
    *)
      if [[ "$argument" == tout || " ${noms[*]} " == *" $argument "* ]]; then
        cibles+=("$argument")
      else
        echo "Argument inconnu : $argument (voir --help)" >&2
        exit 2
      fi
      ;;
  esac
done

# Les correcteurs réécrivent des arborescences entières : sur le checkout principal, partagé
# entre sessions, ils toucheraient aussi le chantier des autres. Refus avant toute action.
if ((corriger)) && [[ "$racine" == "$principal" ]]; then
  echo "✘ --corriger réécrit des arborescences entières, y compris les fichiers d'autres" >&2
  echo "  sessions : réservé aux worktrees. Sur le checkout principal, corriger ses propres" >&2
  echo "  fichiers un par un." >&2
  exit 2
fi

((${#cibles[@]})) || cibles=(tout)
veut() { [[ " ${cibles[*]} " == *" $1 "* || " ${cibles[*]} " == *" tout "* ]]; }

cd "$racine" || exit 2
# Journaux et verrou du worktree ; cache des succès et verrou lourd : communs.
etat="$(git rev-parse --absolute-git-dir)/verifier"
commun="$(git rev-parse --path-format=absolute --git-common-dir)/verifier"
mkdir -p "$etat" "$commun/ok" "$commun/controles"

# Une seule vérification à la fois par worktree.
exec 9> "$etat/verrou"
if ! flock -n 9; then
  echo "… une autre vérification tourne dans ce worktree : attente de sa fin"
  flock 9
fi

# Dans un worktree : relier les dépendances installées de main, et refuser des dépendances
# déclarées différentes de celles de main (le script le dit sur la sortie d'erreur). Sous le
# verrou : le script peut installer une copie propre au worktree, deux à la fois la casseraient.
if [[ -x scripts/preparer-worktree.sh ]]; then
  scripts/preparer-worktree.sh --silencieux 9>&- || exit 2
fi

# Les succès de plus de deux semaines ne servent plus, ni les contrôles de plus de deux jours.
find "$commun/ok" -type f -mtime +14 -delete 2> /dev/null
find "$commun/controles" -type f -mtime +2 -delete 2> /dev/null

declare -a avertissements=()

# --- Aides ---------------------------------------------------------------------------------
# Pour les marqueurs et les contrôles du bloc PROJET.

# npm_versions <dossier> : chaque paquet de <dossier>/package-lock.json et sa version installée,
# lue dans son package.json (« absent » sinon). Pas node_modules/.package-lock.json : npm peut
# le laisser annoncer une version que node_modules n'a pas (constaté : vitest 5 annoncé, 4
# installé), et un cache fondé sur lui ne verrait pas une réinstallation.
# npm_retard <dossier> : les paquets dont la version installée n'est pas celle du lockfile,
# dépendances directes d'abord ; un optionnel absent n'est pas un écart (npm n'installe que
# ceux de la plateforme).
npm_versions() { _npm_installes "$1" versions; }
npm_retard() { _npm_installes "$1" retard; }
_npm_installes() {
  node -e '
const fs = require("fs"), path = require("path");
const [dossier, mode] = process.argv.slice(1);
// Pas de node_modules : aucune version (le marqueur vide arrête le script), un seul constat.
if (!fs.existsSync(path.join(dossier, "node_modules"))) {
  if (mode !== "versions") console.log("node_modules absent");
  process.exit(0);
}
const paquets = JSON.parse(fs.readFileSync(path.join(dossier, "package-lock.json"))).packages;
const racine = paquets[""] || {};
const directs = new Set(["dependencies", "devDependencies", "optionalDependencies"]
  .flatMap((cle) => Object.keys(racine[cle] || {})).map((nom) => "node_modules/" + nom));
const ecarts = [];
for (const [chemin, paquet] of Object.entries(paquets)) {
  if (!chemin || paquet.link) continue;
  let installe;
  try {
    installe = JSON.parse(fs.readFileSync(path.join(dossier, chemin, "package.json"))).version;
  } catch (erreur) {
    if (erreur.code !== "ENOENT") throw erreur;
    installe = "absent";
  }
  if (mode === "versions") console.log(chemin, installe);
  else if (installe !== paquet.version && !(installe === "absent" && paquet.optional))
    ecarts.push([directs.has(chemin) ? 0 : 1, chemin.replace(/^node_modules\//, ""),
      `${installe} → ${paquet.version}`]);
}
ecarts.sort((a, b) => a[0] - b[0] || a[1].localeCompare(b[1]));
for (const [, nom, versions] of ecarts) console.log(nom, versions);
' "$1" "$2"
}

# npm_audit <dossier> [niveau] : `npm audit --package-lock-only` du lockfile, un paquet
# vulnérable par ligne, au niveau donné (défaut high, celui de `--audit-level`) et au-dessus.
# Code 1 si l'audit n'a pas abouti (réseau) ; npm, lui, sort en 1 dès qu'il trouve.
npm_audit() {
  local rapport
  rapport=$(cd "$1" && timeout 60 npm audit --package-lock-only --json 2> /dev/null)
  node -e '
const niveaux = ["info", "low", "moderate", "high", "critical"];
const seuil = niveaux.indexOf(process.argv[1]);
let rapport;
try { rapport = JSON.parse(require("fs").readFileSync(0, "utf8")); } catch { process.exit(1); }
if (rapport.error || !rapport.vulnerabilities) process.exit(1);
for (const [nom, avis] of Object.entries(rapport.vulnerabilities).sort())
  if (niveaux.indexOf(avis.severity) >= seuil)
    console.log(`${nom} ${avis.range} (${avis.severity})`);
' "${2:-high}" <<< "$rapport"
}

# pip_audit <python> : `pip-audit --strict` de l'environnement figé (`pip freeze
# --exclude-editable` : le paquet du projet, installé en éditable, n'est pas sur PyPI), une
# vulnérabilité par ligne ; pip-audit doit être installé dans cet environnement. Le gel est
# complet : `--no-deps --disable-pip` évite à pip-audit un venv temporaire et une résolution
# (0,4 s au lieu de 8). Code 1 si l'audit n'a pas abouti.
pip_audit() {
  local gel rapport
  gel=$(mktemp)
  "$1" -m pip freeze --exclude-editable > "$gel" 2> /dev/null &&
    rapport=$(timeout 180 "$1" -m pip_audit --strict --progress-spinner off --no-deps \
      --disable-pip -r "$gel" -f json 2> /dev/null)
  rm -f "$gel"
  "$1" -I -c '
import json, sys

try:
    paquets = json.load(sys.stdin)["dependencies"]
except (ValueError, KeyError):
    sys.exit(1)
for paquet in paquets:
    nom, version = paquet["name"], paquet["version"]
    for avis in paquet.get("vulns", []):
        ident, correctif = avis["id"], ", ".join(avis.get("fix_versions", [])) or "aucun"
        print(f"{nom} {version} : {ident} (corrigé en {correctif})")
' <<< "${rapport:-}"
}

# État des dépendances installées : évalué à la première étape ou au premier contrôle qui cite
# le marqueur, puis gardé ; un marqueur qu'aucune cible demandée ne cite ne coûte rien.
declare -A etat_marqueurs=()

# lus_valides <id> <lus…> : chaque marqueur cité existe et a rendu quelque chose.
lus_valides() {
  local id=$1 a
  shift
  for a in "$@"; do
    [[ "$a" == @* ]] || continue
    if [[ ! -v "MARQUEURS[$a]" ]]; then
      echo "✘ $id : marqueur $a absent de MARQUEURS" >&2
      exit 2
    fi
    [[ -v "etat_marqueurs[$a]" ]] ||
      etat_marqueurs[$a]=$(eval "${MARQUEURS[$a]}" 2> /dev/null 8>&- 9>&-)
    if [[ -z "${etat_marqueurs[$a]}" ]]; then
      echo "✘ $id : le marqueur $a ne rend rien (${MARQUEURS[$a]}) — dépendances installées ?" >&2
      exit 2
    fi
  done
}

# --- Empreinte -----------------------------------------------------------------------------
# empreinte <commande> <chemin ou marqueur…>
# Texte de la commande, liste triée des fichiers (suivis + non suivis non ignorés, hors
# node_modules) puis hash de leur contenu courant : une suppression, un ajout ou une
# modification change l'empreinte ; puis l'état des marqueurs cités.
empreinte() {
  local commande=$1 a f
  shift
  local -a chemins=() marqueurs=() fichiers=() presents=()
  for a in "$@"; do
    if [[ "$a" == @* ]]; then marqueurs+=("$a"); else chemins+=("$a"); fi
  done
  # node_modules filtré en sortie, pas par un pathspec `:(exclude)` : avec `-c -o`, git 2.43
  # rend une liste VIDE dès qu'un motif d'exclusion est donné — l'empreinte ne couvrirait
  # plus aucun fichier.
  if ((${#chemins[@]})); then
    mapfile -d '' fichiers < <(git ls-files -z -c -o --exclude-standard -- "${chemins[@]}" |
      grep -zEv '(^|/)node_modules(/|$)' | LC_ALL=C sort -zu)
  fi
  for f in "${fichiers[@]}"; do [[ -f "$f" ]] && presents+=("$f"); done
  {
    printf '%s\n' "$commande"
    printf '%s\n' "${fichiers[@]}"
    ((${#presents[@]})) && printf '%s\n' "${presents[@]}" | git hash-object --stdin-paths
    for a in "${marqueurs[@]}"; do printf '%s\n' "$a" "${etat_marqueurs[$a]}"; done
  } | sha256sum | cut -c1-16
}

# --- Exécution d'une étape ------------------------------------------------------------------
# Options : voir le bloc PROJET.
declare -i en_cache=0 executees=0 echecs=0
declare -a non_jouees=() # identifiants des étapes sautées faute de leur condition --si
etape() {
  local lourd=0 ecrit="" si="" raison="" id_large="" commande_large=""
  while [[ "$1" == --* ]]; do
    case "$1" in
      --lourd) lourd=1 && shift ;;
      --ecrit) ecrit=$2 && shift 2 ;;
      --si) si=$2 raison=$3 && shift 3 ;;
      --couverte-par) id_large=$2 commande_large=$3 && shift 3 ;;
      *)
        echo "✘ etape : option inconnue $1" >&2
        exit 2
        ;;
    esac
  done
  local id=$1 libelle=$2 motif=$3 commande=$4 a
  if [[ "${5:-}" != -- ]]; then
    echo "✘ etape $id : « -- » attendu avant les chemins lus" >&2
    exit 2
  fi
  shift 5
  lus_valides "etape $id" "$@"
  local avant succes large
  # Un succès par empreinte, conservé : revenir à un état déjà vérifié (retrait d'un essai,
  # bascule de branche, fusion) ne relance rien non plus.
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
  local debut=${EPOCHREALTIME%.*} journal="$etat/$id.log" code genere_avant=""
  [[ -z "$ecrit" ]] || genere_avant=$(empreinte "" "$ecrit")
  bash -c "$commande" > "$journal" 2>&1 8>&- 9>&-
  code=$?
  ((lourd)) && exec 8>&-
  executees+=1
  local duree=$((${EPOCHREALTIME%.*} - debut)) resume apres note="" regenere=0
  resume=$(grep -E -- "$motif" "$journal" | tail -1 |
    sed -E 's/\x1b\[[0-9;]*m//g; s/^[[:space:]=]+//; s/[[:space:]=]+$//')
  [[ -n "$resume" ]] || resume="ok"
  if ((code == 0)); then
    apres=$(empreinte "$commande" "$@")
    if [[ -n "$ecrit" && "$(empreinte "" "$ecrit")" != "$genere_avant" ]]; then
      # L'étape a régénéré ce qu'elle vérifie : c'est l'état qu'elle laisse qui est vert.
      regenere=1
      succes="$commun/ok/$id.$apres"
      note=" (fichiers régénérés : à inclure dans le diff)"
      avertissements+=("$libelle : fichiers régénérés, à commiter")
    fi
    # Un autre fichier lu, modifié pendant l'exécution (autre session, autre agent), rend le
    # résultat douteux : il n'est pas mis en cache.
    if ((regenere)) || [[ "$apres" == "$avant" ]]; then
      printf '%s\n%s\n' "$(date '+%d/%m %H:%M')" "$resume" > "$succes"
      printf '✔ %-26s %3ss — %s%s\n' "$libelle" "$duree" "$resume" "$note"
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

# --- Contrôles ------------------------------------------------------------------------------
# Options : voir le bloc PROJET. Tous tournent en arrière-plan pendant les étapes ; leurs
# constats sont affichés après elles, dans l'ordre de déclaration.
# Un contrôle déclaré par élément : identifiant, libellé, conseil, sortie, pid, quotidien,
# séparés par \x1f (aucun champ ne contient de saut de ligne).
declare -a controles=()
controle() {
  local quotidien=0 conseil=""
  while [[ "$1" == --* ]]; do
    case "$1" in
      --quotidien) quotidien=1 && shift ;;
      --conseil) conseil=$2 && shift 2 ;;
      *)
        echo "✘ controle : option inconnue $1" >&2
        exit 2
        ;;
    esac
  done
  local id=$1 libelle=$2 commande=$3 sortie pid=""
  if [[ "${4:-}" != -- ]]; then
    echo "✘ controle $id : « -- » attendu avant les chemins lus" >&2
    exit 2
  fi
  shift 4
  lus_valides "controle $id" "$@"
  if ((quotidien)); then
    sortie="$commun/controles/$id.$(date +%F).$(empreinte "$commande" "$@")"
  else
    sortie="$etat/controle-$id"
    rm -f "$sortie"
  fi
  # Un contrôle quotidien est rejoué faute de résultat du jour et d'échec de moins d'une heure :
  # retenu pour la journée, un échec réseau masquerait un avis publié dans l'après-midi.
  if ((!quotidien || force)) ||
    [[ ! -f "$sortie" && -z $(find "$sortie.echec" -mmin -60 2> /dev/null) ]]; then
    # --force : un échec ne doit pas laisser afficher le résultat d'avant comme s'il était neuf.
    ((force)) && rm -f "$sortie"
    (
      # Un autre lancement (autre worktree, autre agent) fait peut-être le même contrôle :
      # l'attendre, puis reprendre son résultat plutôt que refaire l'audit.
      flock 7
      ((quotidien && !force)) && [[ -f "$sortie" ]] && exit 0
      if eval "$commande" > "$sortie.$BASHPID" 2> "$etat/$id.log"; then
        mv "$sortie.$BASHPID" "$sortie"
      else
        rm -f "$sortie.$BASHPID"
        ((quotidien)) && touch "$sortie.echec"
      fi
    ) 7> "$sortie.lock" 8>&- 9>&- &
    pid=$!
  fi
  local s=$'\x1f'
  controles+=("$id$s$libelle$s$conseil$s$sortie$s$pid$s$quotidien")
}

constats_controles() {
  local c id libelle conseil sortie pid quotidien nombre
  for c in "${controles[@]}"; do
    IFS=$'\x1f' read -r id libelle conseil sortie pid quotidien <<< "$c"
    if [[ -n "$pid" ]]; then
      if ((quotidien)) && kill -0 "$pid" 2> /dev/null; then
        echo "… $libelle : contrôle quotidien en cours (réseau)"
      fi
      wait "$pid"
    fi
    if [[ ! -f "$sortie" ]]; then
      # Un contrôle quotidien échoue faute de réseau : silencieux. Les autres ne doivent pas
      # échouer, et un contrôle muet passerait pour un contrôle sans constat.
      ((quotidien)) && continue
      echo "⚠ $libelle : contrôle impossible — journal : $etat/$id.log"
      avertissements+=("$libelle : contrôle impossible")
      continue
    fi
    [[ -s "$sortie" ]] || continue
    nombre=$(wc -l < "$sortie")
    echo "⚠ $libelle : $nombre constat(s)"
    head -8 "$sortie" | sed 's/^/    /'
    ((nombre > 8)) && echo "    … et $((nombre - 8)) autre(s) : $sortie"
    [[ -z "$conseil" ]] || echo "  $conseil"
    avertissements+=("$libelle : $nombre constat(s)")
  done
}

# --- Exécution ------------------------------------------------------------------------------
# Un bloc PROJET d'avant les contrôles : aucun contrôle.
declare -F controles_projet > /dev/null || controles_projet() { :; }
((corriger)) && corriger_projet
controles_projet
etapes_projet
constats_controles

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
  # n'est pas un succès : le code de sortie le dit à qui ne lit que lui.
  for id in "${non_jouees[@]}"; do
    [[ " ${cibles[*]} " == *" ${id%%-*} "* ]] && exit 3
  done
  exit 0
fi
echo "✔ Tout est vert : $total étape(s), dont $en_cache en cache"
