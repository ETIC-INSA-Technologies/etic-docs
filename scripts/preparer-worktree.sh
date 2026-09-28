#!/usr/bin/env bash
# =============================================================================
# Prépare un worktree git d'ETIC Docs pour les tests et les vérifications.
# =============================================================================
# Un worktree ne contient que les fichiers suivis : ni le venv du backend, ni les
# `node_modules` de l'admin et de la carte. Plutôt que de tout réinstaller (plusieurs
# minutes et ~1 Go par worktree), ce script les relie par lien symbolique à ceux du
# checkout principal. Sans effet dans le checkout principal ; idempotent ailleurs.
#
# Limite assumée : un lien partage les dépendances avec main. Une branche qui change
# un lockfile doit remplacer le lien par une vraie installation (le script le signale) :
#   rm frontend/node_modules && (cd frontend && npm ci)
#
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

for chemin in "${!dependances[@]}"; do
  cible="$racine/$chemin"
  source="$principal/$chemin"
  verrou="${dependances[$chemin]}"
  if [[ -e "$cible" || -L "$cible" ]]; then
    dire "✔ $chemin déjà présent"
  elif [[ -d "$source" ]]; then
    ln -s "$source" "$cible"
    dire "✔ $chemin → lien vers le checkout principal"
  else
    echo "✘ $chemin absent du checkout principal : l'installer d'abord dans $principal" >&2
    continue
  fi
  if [[ -L "$cible" ]] && ! cmp -s "$racine/$verrou" "$principal/$verrou"; then
    echo "⚠ $verrou diffère de celui de main : $chemin est partagé avec main." >&2
    echo "  Remplacer le lien par une installation propre avant de tester :" >&2
    echo "  rm $chemin puis réinstaller (npm ci, ou python -m venv + pip install -e '.[dev]')" >&2
  fi
done
