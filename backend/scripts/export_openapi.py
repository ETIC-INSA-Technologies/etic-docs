#!/usr/bin/env python3
"""Exporte le schema OpenAPI d'ETIC Docs **sans demarrer de serveur**.

Deux consommateurs (`ARCHITECTURE.md` §8 et §11) :

- le front, qui derive `src/types/openapi.gen.ts` de ce schema (`npm run gen:api`) ;
- la CI, qui regenere le fichier et exige `git diff --exit-code` — un champ Pydantic renomme
  devient alors une erreur de compilation TypeScript, pas un `undefined` au runtime.

Le schema est serialise avec `sort_keys=True` : sans ordre stable, un diff de CI signalerait des
changements la ou seul l'ordre d'iteration a bouge, et le job de contrat deviendrait du bruit.

Usage :

    python scripts/export_openapi.py                     # stdout
    python scripts/export_openapi.py openapi.json        # fichier
    python scripts/export_openapi.py --indent 0 -        # compact, sur stdout

Aucun secret n'est requis : `create_app()` verifie la configuration et construit la session de
l'admin, qui exigent `SESSION_SECRET`, `ENCRYPTION_KEY` et `ETIC_APP_SECRET` ; ce script pose
des valeurs **factices** (`SECRETS_FACTICES`) avant de l'appeler, et seulement ici — jamais
dans `Settings`. Le schema ne depend d'aucune d'elles. En revanche, ce script doit tourner avec
`APP_ENV=dev` (ce que fait `npm run gen:api`) : la production desactive `/openapi.json`, et hors
dev la garde de demarrage exige les vrais secrets des integrations.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Final

# Permet `python scripts/export_openapi.py` depuis `backend/` sans installation prealable du
# paquet — c'est ainsi que la CI et le script npm du front l'invoquent.
RACINE_BACKEND = Path(__file__).resolve().parents[1]
if str(RACINE_BACKEND) not in sys.path:
    sys.path.insert(0, str(RACINE_BACKEND))

#: Secrets sans lesquels `create_app()` refuse de construire l'application. Factices : rien
#: n'est servi, signe ni chiffre pendant l'export.
SECRETS_FACTICES: Final[dict[str, str]] = {
    "SESSION_SECRET": "secret-factice-de-l-export-openapi-0000",
    "ENCRYPTION_KEY": "0e" * 32,
    "ETIC_APP_SECRET": "secret-application-factice-de-l-export",
}


def construire_schema() -> dict[str, Any]:
    """Retourne le schema OpenAPI de l'application."""
    os.environ.update(SECRETS_FACTICES)
    # Import tardif : le `sys.path` doit etre complete avant de toucher au paquet `app`.
    from app.main import create_app

    return create_app().openapi()


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(
        prog="export_openapi",
        description="Ecrit le schema OpenAPI d'ETIC Docs sur stdout ou dans un fichier.",
    )
    parseur.add_argument(
        "sortie",
        nargs="?",
        default="-",
        help="Fichier de destination ; « - » ou omis pour stdout.",
    )
    parseur.add_argument(
        "--indent",
        type=int,
        default=2,
        help="Indentation JSON (0 pour une sortie compacte). Defaut : 2.",
    )
    arguments = parseur.parse_args(argv)

    schema = construire_schema()
    contenu = json.dumps(
        schema,
        indent=arguments.indent or None,
        ensure_ascii=False,
        sort_keys=True,
    )

    if arguments.sortie == "-":
        print(contenu)
        return 0

    destination = Path(arguments.sortie)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Newline finale : sans elle, `git diff` signale « \ No newline at end of file » a chaque
    # regeneration et le job de contrat de la CI devient illisible.
    destination.write_text(contenu + "\n", encoding="utf-8")
    print(f"OpenAPI ecrit dans {destination}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
