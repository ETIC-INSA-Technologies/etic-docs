"""Acces base de donnees — contrat `ARCHITECTURE.md` §3.5.

Une session par requete, ouverte par la dependance `get_db`, committee en fin de requete et
annulee sur exception. **Aucune session globale, aucun `Session` cree dans un routeur.**

Le moteur est construit a l'import : c'est ce qui permet a la suite de tests de pointer sur une
base SQLite en memoire en positionnant `DATABASE_URL` **avant** d'importer l'application
(`ARCHITECTURE.md` §11).
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings


def creer_engine(url: str, **options: Any) -> Engine:
    """Construit un moteur adapte au SGBD vise.

    SQLite recoit un traitement particulier — c'est le prix a payer pour une suite de tests qui
    tourne en quelques secondes sans conteneur Postgres :

    - `StaticPool` + `check_same_thread=False` : une base `:memory:` vit dans **sa** connexion.
      Avec le pool par defaut, chaque session ouvrirait une base vide differente, et `TestClient`
      (qui execute les endpoints dans un threadpool) verrait une base sans tables.
    - `PRAGMA foreign_keys=ON` : SQLite ignore les cles etrangeres par defaut. Sans ce pragma,
      les tests passeraient sur des violations d'integrite que Postgres refuserait en production.
    """
    if url.startswith("sqlite"):
        moteur = create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
            **options,
        )

        @event.listens_for(moteur, "connect")
        def _activer_cles_etrangeres(dbapi_connection: Any, _record: Any) -> None:
            curseur = dbapi_connection.cursor()
            curseur.execute("PRAGMA foreign_keys=ON")
            curseur.close()

        return moteur

    return create_engine(
        url,
        # Le VPS est mutualise et le proxy Postgres peut couper une connexion inactive :
        # sans `pool_pre_ping`, la premiere requete apres une coupure echoue en 500.
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_recycle=1800,
        **options,
    )


engine: Engine = creer_engine(get_settings().DATABASE_URL)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    # Les objets restent lisibles apres le commit de fin de requete : sans cela, toute lecture
    # d'attribut apres commit declencherait un SELECT sur une session en cours de fermeture.
    expire_on_commit=False,
)


def get_db() -> Iterator[Session]:
    """Dependance FastAPI : une session par requete.

    Commit en sortie nominale, rollback sur exception. Consequence voulue : un service qui leve
    une `AppError` apres avoir ecrit n'ecrit rien du tout — c'est ce qui garantit qu'aucune
    entree d'audit mensongere ne subsiste apres une mutation annulee (`ARCHITECTURE.md` §10).
    """
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
