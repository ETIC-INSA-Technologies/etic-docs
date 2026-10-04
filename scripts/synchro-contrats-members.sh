#!/usr/bin/env bash
# =============================================================================
# Compare (et au besoin met à jour) les contrats d'ETIC Members recopiés ici.
# =============================================================================
# `docs/etic-members/` et `docs/etic-data/` sont des copies des documents qu'ETIC Members
# publie pour ses applications clientes. La source fait foi : ce dépôt ne les modifie
# jamais, il les recopie.
#
#   docs/etic-members/*.md  ←  $MEMBERS/docs/etic-members-external/*.md
#   docs/etic-data/*.md     ←  $MEMBERS/docs/etic-data/*.md
#
# Usage : scripts/synchro-contrats-members.sh [--appliquer]
#   sans option   affiche les écarts (code 1 s'il y en a)
#   --appliquer   recopie les fichiers qui diffèrent, supprime ceux que la source a retirés
# MEMBERS : chemin du dépôt ETIC Members (défaut : /home/linov/etic_members).
set -euo pipefail

racine=$(git rev-parse --show-toplevel)
members=${MEMBERS:-/home/linov/etic_members}
appliquer=0
[[ "${1:-}" == "--appliquer" ]] && appliquer=1
[[ -d "$members/docs" ]] || { echo "✘ ETIC Members introuvable : $members" >&2; exit 2; }

declare -A miroirs=(
  ["docs/etic-members"]="docs/etic-members-external"
  ["docs/etic-data"]="docs/etic-data"
)

ecarts=0
for local in "${!miroirs[@]}"; do
  source="$members/${miroirs[$local]}"
  for fichier in "$source"/*.md; do
    nom=$(basename "$fichier")
    copie="$racine/$local/$nom"
    if cmp -s "$fichier" "$copie"; then
      continue
    fi
    ecarts=$((ecarts + 1))
    if ((appliquer)); then
      cp "$fichier" "$copie"
      echo "✔ $local/$nom mis à jour"
    else
      echo "≠ $local/$nom ($(diff "$copie" "$fichier" 2> /dev/null | grep -c '^[<>]') lignes)"
    fi
  done
  # Une copie dont la source a disparu : le contrat a été retiré par ETIC Members. La garder
  # laisserait ce dépôt s'appuyer sur un document que plus personne ne tient à jour.
  for copie in "$racine/$local"/*.md; do
    [[ -e "$copie" ]] || continue
    nom=$(basename "$copie")
    [[ -e "$source/$nom" ]] && continue
    ecarts=$((ecarts + 1))
    if ((appliquer)); then
      rm "$copie"
      echo "✔ $local/$nom supprimé (retiré d'ETIC Members)"
    else
      echo "− $local/$nom n'existe plus dans ETIC Members (${miroirs[$local]})"
    fi
  done
done

source_rev=$(git -C "$members" log -1 --format='%h %ad' --date=short -- docs 2> /dev/null || true)
if ((ecarts == 0)); then
  echo "✔ Contrats à jour (ETIC Members $source_rev)"
elif ((!appliquer)); then
  echo "$ecarts fichier(s) en retard sur ETIC Members $source_rev — relire avec diff, puis --appliquer"
  exit 1
fi
