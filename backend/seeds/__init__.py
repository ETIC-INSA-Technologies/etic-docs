"""Seed idempotent d'ETIC Docs (`ARCHITECTURE.md` §2, §12).

Point d'entrée : `python -m seeds.seed` depuis `backend/`, après `alembic upgrade head`.

Ce module reste volontairement vide de tout import : importer `seeds.seed` ici
déclencherait un `RuntimeWarning` de `runpy` à chaque `python -m seeds.seed`.
"""
