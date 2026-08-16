"""Environnement Alembic d'ETIC Docs.

L'URL de la base vient des **settings de l'application** (`app.core.config.get_settings`,
`ARCHITECTURE.md` §3.2) : une seule source de configuration pour l'API, le seed et les
migrations, et aucun secret dans un fichier versionné (NFR-02).

`target_metadata` est peuplé en important `app.models`, qui ré-exporte tous les modèles :
un modèle non importé serait vu par l'autogénération comme une table à supprimer.
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool

from alembic import context

# Tous les modèles doivent être importés avant de lire `Base.metadata`.
from app.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

#: Métadonnées de référence pour l'autogénération. Elles portent la convention de
#: nommage `pk_/uq_/fk_/ck_/ix_` (`DATABASE.md` §2) : Alembic la reprend donc pour nommer
#: les contraintes qu'il génère, et les noms restent stables et prévisibles.
target_metadata = Base.metadata


def _url_base_de_donnees() -> str:
    """Rend l'URL de connexion des migrations, en préférant le rôle propriétaire.

    `DATABASE.md` §9 sépare deux rôles PostgreSQL : `eticdocs_owner` porte le DDL des
    migrations, `eticdocs_app` fait tourner l'application avec des droits réduits (dont
    `INSERT`/`SELECT` seuls sur `evenements_audit`, NFR-04). `DATABASE_URL_OWNER` est donc
    utilisée **si elle est définie** ; à défaut, `DATABASE_URL` sert aux deux — c'est le
    cas en développement, où un seul rôle existe.

    Chaque source est lue d'abord dans les settings de l'application
    (`ARCHITECTURE.md` §3.2), puis dans l'environnement : le repli couvre les contextes où
    `app.core.config` n'est pas importable (image d'outillage, migration jouée hors de
    l'application) et n'introduit aucune variable supplémentaire.
    """
    try:
        from app.core.config import get_settings
    except Exception:  # pragma: no cover - dépend de la présence de app/core/config.py
        settings = None
    else:
        settings = get_settings()

    for variable in ("DATABASE_URL_OWNER", "DATABASE_URL"):
        for attribut in (variable, variable.lower()):
            url = getattr(settings, attribut, None)
            if url:
                return str(url)
        url = os.environ.get(variable)
        if url:
            return url

    raise RuntimeError(
        "URL de base de données introuvable : ni app.core.config.get_settings() ni les "
        "variables d'environnement DATABASE_URL_OWNER / DATABASE_URL ne la fournissent."
    )


def _options_communes() -> dict[str, object]:
    """Options partagées par les modes hors-ligne et en ligne."""
    return {
        "target_metadata": target_metadata,
        # Un changement de type de colonne doit apparaître dans l'autogénération :
        # sans cela, une migration silencieuse laisserait la base diverger du modèle.
        "compare_type": True,
        "compare_server_default": True,
        "include_schemas": False,
    }


def run_migrations_offline() -> None:
    """Génère le SQL sans connexion (`alembic upgrade head --sql`)."""
    context.configure(
        url=_url_base_de_donnees(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        **_options_communes(),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Applique les migrations sur une connexion réelle."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = _url_base_de_donnees()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, **_options_communes())
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
