# Image de l'API ETIC Docs.
#
# Contexte de build attendu : `backend/` (cf. `docker-compose.yml`, service `api`).
#
# MIGRATIONS : un seul endroit, l'ENTRYPOINT de cette image (`docker-entrypoint.py`).
# Il joue `alembic upgrade head` puis le seed idempotent (`python -m seeds.seed`), et n'exec le
# CMD qu'en cas de succes. Le choix et ses raisons sont argumentes en tete de ce script ; en
# resume : l'image est autoportante (elle migre aussi hors compose), l'API ne sert jamais sur un
# schema en retard, et un echec de migration empeche le demarrage au lieu de le degrader.
# Le risque « plusieurs repliques migrent en concurrence » est traite par un verrou consultatif
# PostgreSQL pris par l'entrypoint ; un shell de maintenance se lance sans migrer en
# court-circuitant l'entrypoint : `docker compose run --rm --entrypoint sh api`.

# uv ne sert qu'a lire `uv.lock` au build, dans l'etage `export` : ni uv ni son cache n'entrent
# dans l'image finale, qui n'en recoit que la liste des dependances. Pas de `RUN --mount` : le
# build ne depend pas de BuildKit. Versions suivies par Dependabot (ecosysteme docker) ; la CI
# lit le lock avec ce meme uv (`.github/scripts/version-uv.sh`).
FROM ghcr.io/astral-sh/uv:0.13.11 AS uv

# Majeure.mineure de Python alignee sur `backend/.python-version`, celle de la CI, dans les deux
# etages (exige par le job 6 : `.github/scripts/python-image.sh`).
FROM python:3.12-slim AS export
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /src
# Versions et hashes de `uv.lock`, sans l'extra `dev`. `--locked` : un lock en retard sur
# `pyproject.toml` fait echouer le build, comme la CI — le deploiement ne depend pas encore du
# verdict de celle-ci, et l'ancien conteneur reste alors en service. Le paquet lui-meme n'est PAS
# exporte (`--no-emit-project`) : il serait copie une seconde fois dans site-packages, et c'est la
# copie de /srv qui doit servir.
COPY pyproject.toml uv.lock ./
RUN uv export --locked --no-emit-project --format requirements-txt --quiet --no-cache \
        --output-file /requirements.txt

# Correctifs Debian publies depuis la derniere reconstruction de `python:3.12-slim` : sans eux, le
# scan Trivy du job 6 reste rouge tant que l'amont n'a pas republie. Etage a part, pour qu'un
# build local le rejoue seul (`--no-cache-filter systeme`, scripts/tester-images.sh).
FROM python:3.12-slim AS systeme
RUN apt-get update \
    && apt-get upgrade --yes --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

FROM systeme AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

# Utilisateur non-root cree avant toute copie : les fichiers arrivent directement avec le bon
# proprietaire, sans `chown -R` recursif (une couche d'image dupliquee pour rien).
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin eticdocs

WORKDIR /srv/eticdocs

# Aucun compilateur, aucun `libpq-dev` : `psycopg[binary]` embarque ses propres wheels. Moins de
# paquets systeme, c'est moins de CVE a suivre (job `pip-audit` de la CI, ARCHITECTURE.md §11).

# Etape 1 — dependances seules, exportees de `uv.lock` par l'etage `export` : l'arbre installe
# est, octet pour octet, celui que la CI a teste et audite, hashes verifies. Cette couche ne
# depend que du lock, donc le cache Docker survit a toute modification du code.
COPY --from=export /requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes --no-deps -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

# Etape 2 — le code (app/, alembic/, seeds/, scripts/ ; tests exclus par .dockerignore).
# `app` s'importe depuis le repertoire de travail : `python -m seeds.seed` y met le cwd dans
# sys.path, `alembic.ini` le fait par `prepend_sys_path = .`, et uvicorn par son `--app-dir`
# (le cwd par defaut).
COPY --chown=eticdocs:eticdocs . .

USER eticdocs

EXPOSE 8000

# Sonde interne : `/api/health`, le chemin même de la supervision externe, ne touche ni la base ni les services externes (DEP-01), donc elle
# mesure bien la vivacite du processus et pas celle de Postgres.
# `start-period` genereux : l'entrypoint attend la base, migre et seede AVANT que le serveur
# n'ecoute. Une periode courte declarerait le conteneur malsain pendant une migration longue.
# Seule declaration de la sonde : `docker-compose.yml` n'en redeclare pas. `python` plutot que
# curl ou wget, absents de l'image slim.
HEALTHCHECK --interval=30s --timeout=10s --start-period=90s --retries=5 \
    CMD python -c "import urllib.request as u, sys; \
sys.exit(0 if u.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"

# ENTRYPOINT : migre, seede, puis `exec` le CMD ci-dessous (qui devient PID 1).
ENTRYPOINT ["python", "/srv/eticdocs/docker-entrypoint.py"]

# `--factory` : `create_app()` lit la configuration a l'appel, ce qui laisse le lifespan (et donc
# `check_startup_configuration`) decider si le processus a le droit de servir.
# `--proxy-headers` : TLS et routage sont assures par le reverse proxy du VPS (DEP-01) ; sans
# cela, l'application se croirait en HTTP et genererait des URLs de redirection SSO erronees.
# `--forwarded-allow-ips=*` : tout emetteur atteignant le conteneur est cru sur ses en-tetes
# `X-Forwarded-*`. Le reseau `dokploy-network` est PARTAGE avec les autres projets du VPS
# (docker-compose.yml) : ce n'est donc pas « un reseau interne ou seul le proxy entre », et la
# valeur est un choix assume, pas une deduction. Ce qu'un voisin malveillant pourrait en faire
# reste borne : la signature HubSpot reconstruit l'URI depuis ces en-tetes
# (`auth/hubspot_signature.py::uri_signee`), donc les falsifier ne peut que FAIRE ECHOUER une
# verification, jamais la faire reussir. Le jour ou le proxy expose une IP stable, la restreindre
# est une amelioration a faire.
# Pas de `--no-access-log` : l'application n'a pas de log de requete propre, et le log d'acces
# d'uvicorn est le seul qui dise quelle route a repondu quoi. `create_app()` le fait passer par le
# formatter JSON de `app/core/logging.py`, qui en masque les valeurs de query string (`code` et
# `state` du retour SSO, `userEmail` des appels de la carte) — en local comme dans cette image.
# Pas de `--workers` : UN SEUL processus, contrainte et non oubli (ARCHITECTURE.md, « un seul
# worker uvicorn »). Verrous de session, caches, limitation de debit et taches de fond de
# l'analyse du phasage vivent en memoire ; au demarrage, le lifespan ferme toute analyse
# `en_cours`, tenue pour orpheline. Un second worker -- ou un deploiement qui demarre le nouveau
# conteneur avant d'arreter l'ancien (« start-first ») -- ferait echouer les analyses en vol.
CMD ["uvicorn", "app.main:create_app", "--factory", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
