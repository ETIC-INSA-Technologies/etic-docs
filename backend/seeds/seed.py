"""Seed idempotent d'ETIC Docs — joué au démarrage du conteneur `api` (DEP, §12).

**Délibérément minimal** : il ne crée que ce **sans quoi l'application ne fonctionne
pas**, c'est-à-dire le référentiel des six types de documents (MET-04, MET-05). Aucune
donnée de démonstration, aucune étude, aucun paramètre : une base d'exemple qui se
réinstalle à chaque démarrage est une base qu'on n'ose plus nettoyer.

Il ne **duplique pas** la liste des types : il rejoue la fonction *create-only* de la
migration de données `0002_seed_types_document`. Il y a donc une seule définition du
référentiel dans tout le dépôt, et un redéploiement n'écrase jamais ce qu'un
administrateur a modifié (ADM-03).

Usage (depuis `backend/`, après `alembic upgrade head`) :

    python -m seeds.seed
"""

from __future__ import annotations

import argparse
import importlib.util
import logging
import os
import sys
from pathlib import Path
from types import ModuleType

from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine

logger = logging.getLogger("eticdocs.seed")

#: Migration de données qui fait autorité sur le référentiel initial (DATABASE.md §7).
MIGRATION_SEED = (
    Path(__file__).resolve().parent.parent / "alembic" / "versions" / "0002_seed_types_document.py"
)


def _charger_migration_seed() -> ModuleType:
    """Charge la migration de données par chemin.

    `alembic/versions/` n'est pas un paquet importable (les noms de fichiers commencent
    par un chiffre, et Alembic charge lui-même ses révisions) : le chargement par chemin
    est le seul moyen de **réutiliser** la migration au lieu de la recopier.
    """
    if not MIGRATION_SEED.is_file():
        raise RuntimeError(f"Migration de seed introuvable : {MIGRATION_SEED}")

    spec = importlib.util.spec_from_file_location("eticdocs_seed_0002", MIGRATION_SEED)
    if spec is None or spec.loader is None:  # pragma: no cover - défensif
        raise RuntimeError(f"Migration de seed illisible : {MIGRATION_SEED}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def executer_seed(connexion: Connection) -> dict[str, list[str]]:
    """Applique le seed sur une connexion ouverte et rend le détail de ce qui a été créé.

    Prend une connexion en paramètre pour rester testable et réutilisable (transaction
    portée par l'appelant, y compris depuis les tests sur SQLite en mémoire).
    """
    migration = _charger_migration_seed()
    codes_crees = migration.appliquer_types_document(connexion)
    return {"types_document_crees": codes_crees}


def _moteur() -> Engine:
    """Rend le moteur de l'application, ou le construit depuis `DATABASE_URL`.

    Le moteur de `app.core.db` (`ARCHITECTURE.md` §3.5) est préféré : une seule
    configuration de connexion pour l'API et le seed. Le repli couvre le cas où le seed
    est joué hors de l'application (image d'outillage, exécution manuelle).
    """
    try:
        from app.core.db import engine
    except Exception:  # pragma: no cover - dépend de la présence de app/core/db.py
        pass
    else:
        return engine

    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError(
            "URL de base de données introuvable : ni app.core.db.engine "
            "ni la variable d'environnement DATABASE_URL ne la fournissent."
        )
    return create_engine(url, pool_pre_ping=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Calcule ce qui serait créé puis annule la transaction.",
    )
    arguments = parser.parse_args(argv)

    # Seul le journal du seed est en INFO : au démarrage du conteneur, la sortie utile
    # est « ce qui a été créé », pas les logs internes de SQLAlchemy et d'Alembic.
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
    logger.setLevel(logging.INFO)

    moteur = _moteur()
    with moteur.connect() as connexion:
        transaction = connexion.begin()
        try:
            resultat = executer_seed(connexion)
        except Exception:
            transaction.rollback()
            raise
        if arguments.dry_run:
            transaction.rollback()
        else:
            transaction.commit()

    crees = resultat["types_document_crees"]
    if crees:
        logger.info(
            "seed : %d type(s) de document créé(s) : %s%s",
            len(crees),
            ", ".join(crees),
            " (dry-run, annulé)" if arguments.dry_run else "",
        )
    else:
        logger.info("seed : référentiel déjà complet, aucune écriture")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
