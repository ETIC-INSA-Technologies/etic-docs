"""Suite de tests du backend ETIC Docs — `ARCHITECTURE.md` §11.

⚠️ **Ce module pose l'environnement de test, et il le fait AVANT tout import de `app.*`.**

Ce n'est pas une commodité : `app/core/db.py` construit son moteur SQLAlchemy **à l'import**
depuis `DATABASE_URL`, et `app/core/config.py::get_settings` est un singleton `lru_cache`
capturé au premier appel. Un seul module applicatif importé avant ces variables, et la suite
entière tournerait sur la base de développement — ou refuserait de démarrer.

Pourquoi ici et pas en tête de `conftest.py` : `ruff`/isort réordonne librement les blocs
d'import d'un module, et ferait remonter `from app... import ...` au-dessus de l'amorçage.
Il ne réordonne en revanche jamais l'initialisation d'un paquet : Python exécute
`tests/__init__.py` **avant** `tests.conftest`, `tests.aides` et chaque `tests.test_*`.
L'ordre est donc garanti par la structure, pas par une convention fragile.

Choix de configuration (`ARCHITECTURE.md` §11) :

- `DATABASE_URL` en **SQLite mémoire** — aucun PostgreSQL requis, suite complète en quelques
  secondes ;
- `AUTH_MODE=mock` — les droits sont injectés par en-têtes, jamais par un vrai SSO. Ce mode
  ne désactive **jamais** la vérification de signature HubSpot (NFR-01), ce que la suite
  vérifie explicitement ;
- `APP_ENV=dev` — `mock` est catégoriquement refusé en `prod` par la garde de démarrage ;
- `EXTERNAL_MAX_RETRIES=0` — aucun test ne doit payer un backoff ; les tests de NFR-07
  remontent cette valeur eux-mêmes ;
- des hôtes externes en `.test` (RFC 2606) : une requête qui échapperait aux mocks `respx`
  échouerait en résolution DNS au lieu de sortir sur Internet.
"""

from __future__ import annotations

import os
from typing import Final

# --- Secrets de test -------------------------------------------------------------------
# Aucune de ces valeurs ne doit être reconnue comme placeholder par
# `core/config.py::_est_placeholder`, sinon la garde de démarrage les traiterait comme
# absentes et `check_startup_configuration` refuserait de démarrer hors `dev`.

#: Secret de signature v3 de la carte HubSpot (AUTH-03).
SECRET_HUBSPOT: Final[str] = "hs-app-secret-suite-de-tests-0421"

#: Secret d'un *autre* portail : sert à prouver qu'une signature calculée avec un mauvais
#: secret est rejetée (AUTH-03).
SECRET_HUBSPOT_ETRANGER: Final[str] = "hs-app-secret-portail-etranger-9999"

#: Portail HubSpot d'ETIC (`HUBSPOT_PORTAL_ID`) : `portalId` que HubSpot ajoute à chaque
#: requête de la carte (`requete_carte`). Un autre portail est refusé (AUTH-03).
PORTAIL_HUBSPOT: Final[str] = "424242"

# --- Hôtes externes --------------------------------------------------------------------

#: Origine que `TestClient` présente ; c'est elle que HubSpot signerait (`uri_signee`).
BASE_TEST: Final[str] = "http://testserver"

BASE_ETIC_MEMBERS: Final[str] = "https://members.test"
HOTE_ETIC_MEMBERS: Final[str] = "members.test"
BASE_HUBSPOT: Final[str] = "https://hubspot.test"
HOTE_HUBSPOT: Final[str] = "hubspot.test"

VARIABLES: Final[dict[str, str]] = {
    "APP_ENV": "dev",
    "AUTH_MODE": "mock",
    "LOG_LEVEL": "CRITICAL",
    "DATABASE_URL": "sqlite+pysqlite:///:memory:",
    "SESSION_SECRET": "cle-de-session-de-la-suite-de-tests-0421",
    "ENCRYPTION_KEY": "0421" * 16,
    "ADMIN_BASE_URL": "https://docs.test",
    "CORS_ORIGINS": "http://localhost:5173",
    "ETIC_MEMBERS_API": BASE_ETIC_MEMBERS,
    "ETIC_MEMBERS_AUTHORIZE_URL": "https://auth.members.test/api/v1/auth/sso/authorize",
    "ETIC_APP_CODE": "eticdocs",
    "ETIC_APP_SECRET": "application-secret-de-la-suite-de-tests",
    "HUBSPOT_APP_SECRET": SECRET_HUBSPOT,
    "HUBSPOT_PRIVATE_APP_TOKEN": "jeton-app-privee-de-la-suite-de-tests",
    "HUBSPOT_API_BASE": BASE_HUBSPOT,
    "HUBSPOT_PORTAL_ID": PORTAIL_HUBSPOT,
    "GOOGLE_SERVICE_ACCOUNT_JSON": "{}",
    "GOOGLE_SHARED_DRIVE_ID": "drive-partage-de-la-suite-de-tests",
    "EXTERNAL_TIMEOUT_SECONDS": "2",
    "EXTERNAL_MAX_RETRIES": "0",
    # Pas de balayage des dossiers de signature en tâche de fond : un test l'appelle lui-même.
    "SIGNATURE_BALAYAGE_MINUTES": "0",
}

# Écrasement volontaire (et non `setdefault`) : l'environnement du poste de développement ne
# doit pas pouvoir modifier le comportement de la suite.
os.environ.update(VARIABLES)
