#!/bin/sh
# Configuration à l'EXÉCUTION du front (ARCHITECTURE.md §8, §12).
#
# Écrit /env.js depuis les variables d'environnement du conteneur, puis passe
# la main à nginx. C'est ce qui permet à la MÊME IMAGE de servir dev, staging
# et prod : rien de spécifique à un environnement n'est figé au build.
#
# Ne jamais exposer ici un secret : ce fichier est servi tel quel au navigateur.
# Le secret d'application ETIC Members, le jeton HubSpot et les identifiants
# Google restent côté backend, exclusivement.
set -eu

CIBLE="/usr/share/nginx/html/env.js"

echappe() {
  # Neutralise les guillemets, antislashs et fins de ligne : une valeur mal
  # échappée casserait le parsing de env.js et l'application entière.
  printf '%s' "$1" | sed -e 's/\\/\\\\/g' -e 's/"/\\"/g' | tr -d '\n\r'
}

cat > "$CIBLE" <<EOF
// Généré au démarrage du conteneur par docker-entrypoint.sh — NE PAS ÉDITER.
window.__ENV__ = {
  "API_BASE_URL": "$(echappe "${API_BASE_URL:-}")",
  "APP_ENV": "$(echappe "${APP_ENV:-prod}")"
};
EOF

echo "[entrypoint] env.js généré (APP_ENV=${APP_ENV:-prod}, API_BASE_URL=${API_BASE_URL:-<même origine>})"

# `connect-src` de la CSP (nginx.conf) : 'self', plus l'ORIGINE exacte de l'API
# quand elle est servie ailleurs. Jamais un joker : épinglée, la CSP ne laisse
# aucune destination d'exfiltration à un script injecté. Une API_BASE_URL qui
# n'est pas une URL http(s) arrête le conteneur plutôt que d'élargir la CSP.
CONF="/etc/nginx/conf.d/eticdocs.conf"
CONNECT_SRC="'self'"
if [ -n "${API_BASE_URL:-}" ]; then
  ORIGINE_API="$(printf '%s' "$API_BASE_URL" | sed -nE 's#^(https?://[A-Za-z0-9.-]+(:[0-9]+)?)(/.*)?$#\1#p')"
  if [ -z "$ORIGINE_API" ]; then
    echo "[entrypoint] API_BASE_URL invalide pour la CSP : « $API_BASE_URL »" >&2
    exit 1
  fi
  CONNECT_SRC="'self' $ORIGINE_API"
fi
sed -i "s#__ETICDOCS_CONNECT_SRC__#$CONNECT_SRC#" "$CONF"
echo "[entrypoint] CSP connect-src : $CONNECT_SRC"

# Main passée à l'entrypoint de l'image nginx officielle, qui exécute ses
# propres scripts d'initialisation avant de lancer la commande.
exec /docker-entrypoint.sh "$@"
