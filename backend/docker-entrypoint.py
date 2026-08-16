#!/usr/bin/env python3
"""Entrypoint du conteneur `api` : **migrer, seeder, puis servir** (ARCHITECTURE.md §12).

POURQUOI ICI, ET NULLE PART AILLEURS
------------------------------------
Les migrations doivent être jouées par **un seul endroit clairement identifié**. Deux candidats
existaient, et le squelette avait retenu les deux en même temps — c'est-à-dire aucun : le
`Dockerfile` supposait que Compose s'en chargeait, `docker-compose.yml` supposait que l'entrypoint
de l'image s'en chargeait, et le `CMD` lançait `uvicorn` directement. Résultat : **rien ne
migrait**.

L'entrypoint de l'image l'emporte sur une commande Compose pour trois raisons :

1. **L'image est autoportante.** Elle migre où qu'elle tourne — Compose, un `docker run` de
   secours, une exécution manuelle sur le VPS — sans dépendre d'un fichier d'orchestration que
   l'exploitant pourrait avoir adapté.
2. **Le contrat « prêt à servir » est tenu par le processus lui-même.** Aucune fenêtre pendant
   laquelle l'API répondrait sur un schéma en retard : `uvicorn` n'est lancé qu'après le succès
   des migrations, par `exec` (PID 1, signaux transmis, pas de processus superflu).
3. **Un échec de migration empêche le démarrage**, bruyamment (code de sortie non nul), au lieu
   de laisser une API servir sur un schéma inconnu. C'est la même philosophie que
   `check_startup_configuration` (NFR-02) : échouer fort plutôt que dégrader en silence.

Ce que cet entrypoint ne fait PAS : contourner l'absence de base. Il attend qu'elle réponde, puis
il migre ; si elle ne répond pas, il sort en erreur et le conteneur est redémarré par sa politique
`restart`.

PLUSIEURS RÉPLIQUES
-------------------
`alembic upgrade head` n'est pas sûr en concurrence : deux répliques qui démarrent ensemble
constatent la même révision courante et tentent le même DDL. La seconde échoue (« relation
already exists ») — ou pire, réussit à moitié sur une migration en plusieurs étapes. Un
**verrou consultatif PostgreSQL** (`pg_advisory_lock`) sérialise donc la séquence complète
migration + seed : la première réplique migre, les autres attendent puis constatent qu'il n'y a
rien à faire. Le verrou est tenu par une connexion dédiée pendant toute la séquence et libéré à sa
fermeture — y compris si le processus meurt, puisque PostgreSQL libère les verrous de session avec
la connexion.

Équivalent manuel, depuis `backend/` (README.md « Migrations de base de données ») :

    alembic upgrade head
    python -m seeds.seed
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from typing import Final

import sqlalchemy as sa

logger = logging.getLogger("eticdocs.entrypoint")

#: Clé du verrou consultatif. Deux entiers 32 bits : `0x45544943` = « ETIC » en ASCII, puis `1`
#: pour « migrations ». Une clé stable et lisible, propre à ETIC Docs — l'instance PostgreSQL est
#: mutualisée avec ETIC Members (cahier §10.1), une collision de clé bloquerait l'autre projet.
VERROU_MIGRATIONS: Final[tuple[int, int]] = (0x45544943, 1)

#: Attente maximale de la base au démarrage. La stack ne déclare plus de `depends_on` rigide vers
#: le conteneur `postgres` (il est réservé au développement, ARCHITECTURE.md §12) : c'est donc ici
#: qu'on tolère une base qui met quelques secondes à accepter les connexions.
ATTENTE_BASE_SECONDES: Final[float] = 60.0
INTERVALLE_ATTENTE_SECONDES: Final[float] = 2.0


def _url_migrations() -> str:
    """URL de connexion des migrations — même règle qu'`alembic/env.py`.

    `DATABASE_URL_OWNER` (rôle `eticdocs_owner`, DDL) est préférée ; à défaut `DATABASE_URL`.
    Lecture directe de l'environnement, sans importer `app.core.config` : cet entrypoint doit
    pouvoir diagnostiquer une base injoignable même si l'application, elle, refuse de se
    configurer.
    """
    for variable in ("DATABASE_URL_OWNER", "DATABASE_URL"):
        url = os.environ.get(variable, "").strip()
        if url:
            return url
    raise SystemExit(
        "DATABASE_URL_OWNER et DATABASE_URL sont toutes deux absentes : impossible de migrer. "
        "Voir .env.example §2."
    )


def _attendre_base(moteur: sa.Engine) -> sa.Connection:
    """Rend une connexion ouverte, en réessayant tant que la base n'accepte pas les connexions."""
    echeance = time.monotonic() + ATTENTE_BASE_SECONDES
    derniere: Exception | None = None
    while True:
        try:
            return moteur.connect()
        except Exception as exc:  # toute erreur de connexion est reessayable ici
            derniere = exc
            if time.monotonic() >= echeance:
                break
            logger.info("base de donnees indisponible, nouvelle tentative...")
            time.sleep(INTERVALLE_ATTENTE_SECONDES)
    raise SystemExit(
        f"Base de donnees injoignable apres {ATTENTE_BASE_SECONDES:.0f}s : "
        f"{type(derniere).__name__}. Verifier DATABASE_URL / DATABASE_URL_OWNER."
    )


def _executer(commande: list[str], etape: str) -> None:
    """Lance une commande du dépôt et fait échouer le démarrage si elle échoue."""
    logger.info("%s : %s", etape, " ".join(commande))
    # Commandes fixes du dépôt, sans aucune entrée utilisateur.
    resultat = subprocess.run(commande, check=False)
    if resultat.returncode != 0:
        raise SystemExit(
            f"{etape} a echoue (code {resultat.returncode}) : l'API ne demarre pas sur un "
            "schema incertain."
        )


def preparer_base() -> None:
    """Applique `alembic upgrade head` puis le seed idempotent, sous verrou si PostgreSQL."""
    url = _url_migrations()
    moteur = sa.create_engine(url, pool_pre_ping=True, future=True)
    verrouillable = moteur.dialect.name == "postgresql"

    connexion = _attendre_base(moteur)
    try:
        if verrouillable:
            # Verrou de SESSION : tenu jusqu'à la fermeture de cette connexion, donc pendant
            # toute la séquence migration + seed. `pg_advisory_lock` attend son tour plutôt que
            # d'échouer : une réplique en retard démarre, elle ne meurt pas.
            logger.info("acquisition du verrou de migration...")
            connexion.exec_driver_sql(
                "SELECT pg_advisory_lock(%s, %s)",
                VERROU_MIGRATIONS,
            )
        else:
            logger.warning(
                "dialecte %r : pas de verrou de migration disponible, "
                "ne pas demarrer plusieurs repliques simultanement",
                moteur.dialect.name,
            )

        _executer(["alembic", "upgrade", "head"], "migrations")
        _executer([sys.executable, "-m", "seeds.seed"], "seed")
    finally:
        # La fermeture libère le verrou de session, y compris sur un chemin d'erreur.
        connexion.close()
        moteur.dispose()


def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="[entrypoint] %(levelname)s %(message)s")

    if not argv:
        raise SystemExit(
            "Aucune commande a executer : cet entrypoint attend le serveur en argument "
            "(voir CMD du Dockerfile)."
        )

    preparer_base()

    logger.info("base prete, demarrage du serveur : %s", " ".join(argv))
    # `exec` : le serveur remplace ce processus et devient PID 1. Sans cela, il ne recevrait ni
    # SIGTERM ni SIGINT de Docker et l'arret se ferait par SIGKILL apres timeout.
    os.execvp(argv[0], argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
