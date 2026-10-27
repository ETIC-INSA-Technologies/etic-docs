#!/usr/bin/env bash
# =============================================================================
# Installe ce qu'il faut pour travailler sur ETIC Docs, sur un poste qui vient de cloner le dépôt.
# =============================================================================
# Vérifie les outils du poste, puis installe les dépendances aux emplacements que lisent
# `verifier.sh` et `preparer-worktree.sh` (table DEPENDANCES) : `backend/.venv`,
# `frontend/node_modules`, `hubspot-card/src/app/cards/node_modules`. Crée aussi `.env` depuis
# `.env.example`, le réseau Docker de la stack, uv et le CLI HubSpot s'ils manquent.
#
# Idempotent : à relancer sans risque, par exemple après un `git pull`. Le venv suit uv.lock
# (`uv sync`, quasi instantané s'il est à jour, Python téléchargé par uv s'il manque) ; un
# node_modules n'est réinstallé que si son package-lock.json est plus récent que sa dernière
# installation réussie (marqueur `.installe-poste`). N'installe aucun paquet système (pas de sudo)
# et ne touche à aucun secret ni à aucune connexion (HubSpot, Claude Code) : il dit ce qu'il reste
# à faire à la main. Checkout principal seulement : un worktree se prépare par
# `preparer-worktree.sh`.
#
# Code de sortie : 0 si tout est installé, 1 si un prérequis manque ou qu'une installation échoue.
# Usage : scripts/installer-poste.sh
set -uo pipefail

RACINE="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
cd "$RACINE" || exit 1

# Versions : celles que lisent la CI et l'image, seules sources (Python : backend/.python-version,
# appliqué par uv lui-même) ; Compose 2.24 pour docker-compose.yml.
NODE_MIN="$(sed -nE "s/^ *NODE_VERSION: [\"']?([0-9]+).*/\1/p" .github/workflows/ci.yml)"
UV_VERSION="$(.github/scripts/version-uv.sh)" || exit 1
if [[ -z "$NODE_MIN" ]]; then
  echo "NODE_VERSION illisible dans .github/workflows/ci.yml : adapter ce script." >&2
  exit 1
fi
COMPOSE_MIN=2.24
COMPTE_TEST_HUBSPOT=52197696

echec=0
a_faire=()

ok() { echo "✔ $*"; }
avertir() { echo "⚠ $*"; }
ko() { echo "✘ $*" >&2; echec=1; }
etape() { echo; echo "── $*"; }
# essayer LIBELLÉ COMMANDE… : lance la commande, dit ✔ ou ✘ selon son résultat.
essayer() { local libelle=$1; shift; if "$@"; then ok "$libelle"; else ko "$libelle : échec"; fi; }
version_ge() { [[ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | head -n1)" == "$2" ]]; }

# ─── Contexte ────────────────────────────────────────────────────────────────────────────────
# Le premier worktree listé est toujours le checkout principal (comme preparer-worktree.sh).
if [[ "$RACINE" != "$(git worktree list --porcelain | sed -n '1s/^worktree //p')" ]]; then
  echo "Ce script s'exécute dans le checkout principal, pas dans un worktree :" >&2
  echo "dans un worktree, lancer scripts/preparer-worktree.sh." >&2
  exit 1
fi
case "$RACINE" in
  /mnt/*) avertir "Dépôt sur un disque Windows ($RACINE) : le cloner sous ~ côté WSL, \
c'est bien plus rapide et les binaires de node_modules y fonctionnent." ;;
esac

# ─── Outils du poste ─────────────────────────────────────────────────────────────────────────
etape "Outils du poste"

if ((BASH_VERSINFO[0] >= 4)); then ok "bash $BASH_VERSION"; else ko "bash 4+ requis"; fi
for outil in git flock sha256sum curl; do
  if command -v "$outil" >/dev/null; then ok "$outil"; else ko "$outil manquant"; fi
done

# uv (et par lui Python) : installé dans ~/.local/bin, sans sudo, à la version de l'image.
export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv >/dev/null; then
  curl -LsSf "https://astral.sh/uv/$UV_VERSION/install.sh" | sh -s -- --quiet \
    || ko "uv : installation en échec (https://docs.astral.sh/uv/)"
fi
if command -v uv >/dev/null; then
  uv_installe="$(uv --version | cut -d' ' -f2)"
  if [[ "$uv_installe" == "$UV_VERSION" ]]; then
    ok "uv $uv_installe"
  else
    avertir "uv $uv_installe, l'image et la CI utilisent $UV_VERSION : uv self update $UV_VERSION"
  fi
fi

if ! command -v npm >/dev/null; then
  ko "Node.js $NODE_MIN+ manquant : par nvm (https://github.com/nvm-sh/nvm), nvm install $NODE_MIN"
elif [[ "$(command -v npm)" == /mnt/* ]]; then
  ko "npm vient de Windows ($(command -v npm)) : installer Node par nvm dans WSL"
elif (($(node -p 'process.versions.node.split(".")[0]') < NODE_MIN)); then
  ko "Node.js $(node --version) trop ancien : nvm install $NODE_MIN"
else
  ok "Node.js $(node --version)"
fi

DOCKER=0
if command -v docker >/dev/null && docker info >/dev/null 2>&1; then
  compose="$(docker compose version --short 2>/dev/null)"
  if [[ -n "$compose" ]] && version_ge "${compose#v}" "$COMPOSE_MIN"; then
    ok "Docker, Compose $compose"; DOCKER=1
  else
    avertir "Docker Compose ${compose:-absent} : $COMPOSE_MIN+ attendu"
  fi
else
  avertir "Docker absent ou arrêté : la stack locale et l'étape « migrations » de verifier.sh \
ne tourneront pas"
fi

if command -v gh >/dev/null; then ok "GitHub CLI"; else avertir "GitHub CLI absent (gh)"; fi
if command -v claude >/dev/null; then ok "Claude Code"; else avertir "Claude Code absent"; fi

if ((echec)); then
  echo; echo "✘ Prérequis manquants (ci-dessus) : les installer, puis relancer ce script." >&2
  exit 1
fi

# ─── Dépendances ─────────────────────────────────────────────────────────────────────────────
# installer DOSSIER DÉCLARATION MARQUEUR COMMANDE… : lance la commande dans DOSSIER si le marqueur
# manque ou est plus ancien que la déclaration, et ne pose le marqueur qu'après un succès.
installer() {
  local dossier=$1 declaration=$1/$2 marqueur=$1/$3; shift 3
  if [[ -f "$marqueur" && ! "$declaration" -nt "$marqueur" ]]; then
    ok "$dossier : déjà à jour"
  elif (cd "$dossier" && "$@"); then
    touch "$marqueur"; ok "$dossier : installé"
  else
    ko "$dossier : installation en échec"
  fi
}

etape "Backend : backend/.venv"
essayer "backend : venv conforme à uv.lock" \
  bash -c 'cd backend && uv sync --locked --extra dev --quiet'

etape "Admin et carte HubSpot : node_modules"
for dossier in frontend hubspot-card/src/app/cards; do
  installer "$dossier" package-lock.json node_modules/.installe-poste npm ci --no-audit --no-fund
done
# Utile à la seule carte : un échec n'empêche pas de travailler sur le reste.
if command -v hs >/dev/null; then
  ok "CLI HubSpot"
elif npm install -g --no-audit --no-fund @hubspot/cli@latest; then
  ok "CLI HubSpot installé"
else
  avertir "CLI HubSpot non installé : npm install -g @hubspot/cli@latest (hubspot-card/README.md)"
fi

# ─── Configuration locale ────────────────────────────────────────────────────────────────────
etape "Configuration locale"
if [[ -f .env ]]; then
  ok ".env présent"
else
  essayer ".env créé depuis .env.example" install -m 600 .env.example .env
fi
if grep -q 'CHANGEME_' .env 2>/dev/null; then
  a_faire+=("compléter .env comme le dit README.md, « Démarrage rapide » : CHANGEME_…, lignes \
« DEV », APP_ENV=dev, CORS_ORIGINS — valeurs à demander à Lino")
fi

if ((DOCKER)); then
  if docker network inspect dokploy-network >/dev/null 2>&1; then
    ok "réseau Docker dokploy-network"
  else
    essayer "réseau Docker dokploy-network créé" docker network create dokploy-network
  fi
fi

if command -v hs >/dev/null && ! hs account list 2>/dev/null | grep -q "$COMPTE_TEST_HUBSPOT"; then
  a_faire+=("hs account auth — compte de test $COMPTE_TEST_HUBSPOT \
(hubspot-card/README.md, étape 2)")
fi
# Actif ici : installé pour l'utilisateur, ou pour ce checkout.
if ! backend/.venv/bin/python - "$RACINE" <<'EOF' 2>/dev/null; then
import json, pathlib, sys
registre = pathlib.Path.home() / ".claude/plugins/installed_plugins.json"
installs = json.loads(registre.read_text())["plugins"].get("methode@claude-outils", [])
sys.exit(not any(i.get("scope") == "user" or i.get("projectPath") == sys.argv[1]
                 for i in installs))
EOF
  a_faire+=("dans Claude Code : /plugin install methode@claude-outils, puis \
/methode:installer-navigateur (ONBOARDING.md, étape 6)")
fi

# ─── Bilan ───────────────────────────────────────────────────────────────────────────────────
echo
if ((${#a_faire[@]})); then
  echo "Reste à faire à la main :"
  printf '  • %s\n' "${a_faire[@]}"
  echo
fi
if ((echec)); then
  echo "✘ Installation incomplète : voir les erreurs ci-dessus."
  exit 1
fi
echo "✔ Dépendances installées. Pour tout vérifier : scripts/verifier.sh"
