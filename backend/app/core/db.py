"""Acces base de donnees — contrat `ARCHITECTURE.md` §3.5.

Une session par requete, ouverte par la dependance `get_db` (alias `SessionDb`), committee
**avant l'envoi de la reponse** et annulee sur exception. **Aucune session globale, aucun
`Session` cree dans un routeur.**

Le moteur est construit a l'import : c'est ce qui permet a la suite de tests de pointer sur une
base SQLite en memoire en positionnant `DATABASE_URL` **avant** d'importer l'application
(`ARCHITECTURE.md` §11).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Final

from fastapi import Depends
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.core.errors import conflict


def _translate(texte: str | None, depuis: str, vers: str) -> str | None:
    """`translate()` de PostgreSQL : chaque caractère de `depuis` remplacé par celui de même
    rang dans `vers`, supprimé s'il n'en a pas."""
    if texte is None:
        return None
    table = {ord(c): (vers[rang] if rang < len(vers) else None) for rang, c in enumerate(depuis)}
    return texte.translate(table)


def creer_engine(url: str) -> Engine:
    """Construit un moteur adapte au SGBD vise.

    SQLite recoit un traitement particulier — c'est le prix a payer pour une suite de tests qui
    tourne en quelques secondes sans conteneur Postgres :

    - `StaticPool` + `check_same_thread=False` : une base `:memory:` vit dans **sa** connexion.
      Avec le pool par defaut, chaque session ouvrirait une base vide differente, et `TestClient`
      (qui execute les endpoints dans un threadpool) verrait une base sans tables.
    - Une base **fichier** (demo locale) garde le pool par defaut : une connexion unique partagee
      par des requetes simultanees fait echouer SQLite (« API misuse ») puis tomber le processus.
    - `PRAGMA foreign_keys=ON` : SQLite ignore les cles etrangeres par defaut. Sans ce pragma,
      les tests passeraient sur des violations d'integrite que Postgres refuserait en production.
    """
    if url.startswith("sqlite"):
        en_memoire = (
            ":memory:" in url
            or "mode=memory" in url
            or url.rstrip("/").endswith(("sqlite:", "pysqlite:"))
        )
        moteur = create_engine(
            url,
            connect_args={"check_same_thread": False},
            **({"poolclass": StaticPool} if en_memoire else {}),
        )

        @event.listens_for(moteur, "connect")
        def _activer_cles_etrangeres(dbapi_connection: Any, _record: Any) -> None:
            curseur = dbapi_connection.cursor()
            curseur.execute("PRAGMA foreign_keys=ON")
            curseur.close()
            # `translate()` de PostgreSQL, qu'ignore SQLite : la recherche sans accents
            # (`services/tri.contient`) s'en sert.
            dbapi_connection.create_function("translate", 3, _translate, deterministic=True)

        return moteur

    return create_engine(
        url,
        # Le VPS est mutualise et le proxy Postgres peut couper une connexion inactive :
        # sans `pool_pre_ping`, la premiere requete apres une coupure echoue en 500.
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        # Comme ETIC Members : une erreur franche en 5 s plutot qu'une requete qui attend 30 s
        # (defaut) une connexion du pool, quand la carte abandonne a 15 s.
        pool_timeout=5,
        # Le reseau overlay de Docker Swarm (Dokploy) oublie une connexion TCP inactive au bout
        # d'environ 900 s : une connexion du pool est remplacee avant, et les keepalives TCP
        # l'entretiennent entre-temps (sonde apres 60 s d'inactivite) ou la declarent morte en
        # moins de deux minutes, au lieu de laisser une requete pendre sur une socket morte.
        pool_recycle=600,
        connect_args={
            "connect_timeout": 5,
            "keepalives": 1,
            "keepalives_idle": 60,
            "keepalives_interval": 10,
            "keepalives_count": 5,
        },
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
    """Dependance FastAPI : une session par requete — a injecter **uniquement** via `SessionDb`.

    Commit en sortie nominale, rollback sur exception. Consequence voulue : un service qui leve
    une `AppError` apres avoir ecrit n'ecrit rien du tout — c'est ce qui garantit qu'aucune
    entree d'audit mensongere ne subsiste apres une mutation annulee (`ARCHITECTURE.md` §10).

    Le commit s'execute **avant l'envoi de la reponse** (`scope="function"`, voir `SessionDb`) :
    un commit refuse par la base sort en `500`, jamais en `2xx` sans donnees ni audit.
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


#: Session par requete — **seul** point d'injection de `get_db` dans l'application.
#:
#: `scope="function"` : la sortie de `get_db` (donc le commit) s'execute des le retour du
#: handler, **avant** l'envoi de la reponse. Avec le scope `"request"` par defaut des
#: dependances `yield`, elle s'executerait apres : un commit refuse laisserait au client un
#: `2xx` sans donnees ni entree d'audit (un import laisserait un fichier orphelin sur Drive).
#:
#: Alias unique, et non un `Depends(get_db)` par module : FastAPI inclut le scope dans la cle
#: de son cache de dependances. Un `Depends(get_db)` nu ouvrirait une **seconde** session, et
#: l'audit ecrit par les gardes (`auth/deps.py`) quitterait la transaction du handler.
#: Injecte sans valeur par defaut afin que les gardes restent appelables directement —
#: `get_principal_carte(request, db)` — dans les tests.
SessionDb = Annotated[Session, Depends(get_db, scope="function")]


# --------------------------------------------------------------------------------------------
# Violations d'unicite (MET-01, MET-02, ADM-03)
# --------------------------------------------------------------------------------------------

#: Nom de contrainte tel que PostgreSQL le rapporte (`uq_etudes_numero`) — la convention de
#: nommage d'Alembic (`ARCHITECTURE.md` §3.5) garantit ce prefixe.
_MOTIF_CONTRAINTE_PG: Final[re.Pattern[str]] = re.compile(r"\b(uq_[a-z0-9_]+|ix_[a-z0-9_]+)\b")
#: SQLite ne nomme pas ses contraintes dans le message : il cite les colonnes fautives.
_MOTIF_CONTRAINTE_SQLITE: Final[re.Pattern[str]] = re.compile(
    r"UNIQUE constraint failed:\s*(?P<colonnes>[^\n]+)"
)


def nom_contrainte(exc: IntegrityError) -> str | None:
    """Contrainte violee, telle que le SGBD la designe — best effort.

    PostgreSQL la nomme dans `diag.constraint_name` ; SQLite cite les colonnes. Aucun des deux
    n'est garanti, d'ou le `None` possible : le detail enrichit le conflit, il ne le conditionne
    pas. Le texte brut de l'exception n'est **jamais** renvoye a l'appelant — il porte du SQL et
    parfois la valeur inseree (`ARCHITECTURE.md` §3.3).
    """
    origine = getattr(exc, "orig", None)
    nom = getattr(getattr(origine, "diag", None), "constraint_name", None)
    if nom:
        return str(nom)

    texte = str(origine or exc)
    correspondance = _MOTIF_CONTRAINTE_PG.search(texte)
    if correspondance:
        return correspondance.group(1)
    correspondance = _MOTIF_CONTRAINTE_SQLITE.search(texte)
    return correspondance.group("colonnes").strip() if correspondance else None


@contextmanager
def conflit_si_doublon(message: str, **details: Any) -> Iterator[None]:
    """Traduit une violation d'unicite en `409 conflict` citant la valeur fautive.

    Sans ce filet, un doublon de `uq_etudes_numero` ou `uq_etudes_hubspot_deal_id` (MET-01,
    MET-02) sortirait en `internal_error` : l'appelant ne saurait pas qu'il a simplement
    reessaye une valeur deja prise. Le controle prealable en Python reste utile pour un message
    precis, mais il ne suffit pas — deux requetes concurrentes le passent toutes les deux, et
    seule la base tranche.

    L'exception d'origine est chainee (`from`) : la trace complete reste dans les journaux.
    """
    try:
        yield
    except IntegrityError as exc:
        contrainte = nom_contrainte(exc)
        if contrainte:
            details = {**details, "contrainte": contrainte}
        raise conflict(message, **details) from exc
