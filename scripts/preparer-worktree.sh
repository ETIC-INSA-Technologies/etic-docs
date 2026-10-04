#!/usr/bin/env bash
# =============================================================================
# Prépare un worktree git d'ETIC Docs pour les tests et les vérifications.
# =============================================================================
# Un worktree ne contient que les fichiers suivis : ni le venv du backend, ni les
# `node_modules` de l'admin et de la carte. Plutôt que de tout réinstaller (plusieurs
# minutes et ~1 Go par worktree), ce script les relie par lien symbolique à ceux du
# checkout principal. Sans effet dans le checkout principal ; idempotent ailleurs.
#
# Un lien partage les dépendances avec main : on n'installe jamais rien à travers lui (un
# `pip install` ou un `npm install` dans le worktree écrirait dans les dépendances de main).
# À chaque exécution, les déclarations de dépendances du worktree sont comparées à celles de
# main (`[project]` de backend/pyproject.toml, les deux package-lock.json) : une divergence
# rend la vérification impossible avec les dépendances partagées, et le script échoue.
# `scripts/verifier.sh` l'appelle à chaque démarrage.
#
# Code de sortie : 0 si tout est relié et conforme, 1 sinon.
# Usage : scripts/preparer-worktree.sh [--silencieux]
set -euo pipefail

silencieux=0
[[ "${1:-}" == "--silencieux" ]] && silencieux=1
dire() { ((silencieux)) || echo "$@"; }

racine=$(git rev-parse --show-toplevel)
# Le premier worktree listé est toujours le checkout principal.
principal=$(git worktree list --porcelain | awk 'NR == 1 { print $2 }')

if [[ "$racine" == "$principal" ]]; then
  dire "Checkout principal : rien à préparer."
  exit 0
fi

# Répertoire relié → fichier dont une divergence interdit le partage.
declare -A dependances=(
  ["backend/.venv"]="backend/pyproject.toml"
  ["frontend/node_modules"]="frontend/package-lock.json"
  ["hubspot-card/src/app/cards/node_modules"]="hubspot-card/src/app/cards/package-lock.json"
)

# Ce qui, dans un fichier de dépendances, détermine ce qui est installé. Pour pyproject.toml,
# seule la table `[project]` (dépendances, extras, version de Python) compte : une règle ruff
# ou pytest modifiée dans le worktree ne change pas le venv.
declarations() {
  local fichier=$1
  if [[ "$fichier" == *pyproject.toml ]]; then
    "$principal/backend/.venv/bin/python" - "$fichier" << 'EOF'
import json, sys, tomllib

projet = tomllib.load(open(sys.argv[1], "rb")).get("project", {})
cles = ("requires-python", "dependencies", "optional-dependencies")
print(json.dumps({cle: projet.get(cle) for cle in cles}, sort_keys=True))
EOF
  else
    cat "$fichier"
  fi
}

code=0
for chemin in "${!dependances[@]}"; do
  cible="$racine/$chemin"
  source="$principal/$chemin"
  verrou="${dependances[$chemin]}"
  if [[ -L "$cible" && ! -e "$cible" ]]; then
    echo "✘ $chemin : lien cassé (cible absente : $(readlink "$cible"))" >&2
    code=1
    continue
  elif [[ -e "$cible" ]]; then
    dire "✔ $chemin déjà présent"
  elif [[ -d "$source" ]]; then
    if ! ln -s "$source" "$cible"; then
      echo "✘ $chemin : lien vers $source impossible à créer" >&2
      code=1
      continue
    fi
    dire "✔ $chemin → lien vers le checkout principal"
  else
    echo "✘ $chemin absent du checkout principal : à installer d'abord dans $principal" >&2
    code=1
    continue
  fi
  # Une vraie installation locale (pas un lien) a le droit de différer de main.
  [[ -L "$cible" ]] || continue
  if ! cmp -s <(declarations "$racine/$verrou") <(declarations "$principal/$verrou"); then
    echo "✘ $verrou : dépendances différentes de main." >&2
    echo "  Impossible de vérifier avec $chemin partagé (lien vers main) ;" >&2
    echo "  ne rien installer dans le worktree : demander à Lino." >&2
    code=1
  fi
done
exit "$code"
