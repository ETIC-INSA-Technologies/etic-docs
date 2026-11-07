#!/usr/bin/env python3
"""Import des balises de référence d'ETIC Docs — à lancer dans le conteneur de l'API.

    python scripts/importer_balises.py --simulation   # ce que l'import ferait, rien d'écrit
    python scripts/importer_balises.py                # importe

Depuis le répertoire de travail de l'image (`/srv/eticdocs`), ou `backend/` en local. Lit
`seeds/balises_reference.json` et applique `services/import_balises.py` : balises absentes
créées, rattachements manquants ajoutés, rien de modifié ni de détaché. `--simulation` joue
tout — vérification des propriétés sur le portail HubSpot comprise, en lecture — puis annule la
transaction : le rapport est le même. Code de sortie : `0` si l'import a abouti (refus et écarts
compris, ils sont rapportés), `1` si une erreur l'a empêché — rien n'est alors écrit. Le rapport
sort sur stdout ; les avertissements (HubSpot qui n'a pas répondu), en JSON sur stderr.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Iterable
from pathlib import Path

RACINE_BACKEND = Path(__file__).resolve().parents[1]
if str(RACINE_BACKEND) not in sys.path:
    sys.path.insert(0, str(RACINE_BACKEND))

from app.core.logging import JsonFormatter  # noqa: E402
from app.integrations.base import fermer_clients_partages  # noqa: E402
from app.services.import_balises import (  # noqa: E402
    BaliseReference,
    BilanImport,
    charger_liste,
    importer,
)


def _section(
    titre: str, lignes: Iterable[str], *, vide: str = "aucune", nombre: int | None = None
) -> list[str]:
    lignes = list(lignes)
    if not lignes:
        return [f"{titre} : {vide}"]
    total = len(lignes) if nombre is None else nombre
    return [f"{titre} ({total}) :", *(f"  {ligne}" for ligne in lignes)]


def rapport(bilan: BilanImport, liste: list[BaliseReference], *, simulation: bool) -> str:
    """Le rapport lisible de l'import — rien que des clés, des sources et des codes de type."""
    total = sum(len(entree.types) for entree in liste)
    ecrit = "seraient" if simulation else "ont été"
    if simulation:
        fin = " — simulation, rien n'a été écrit."
    elif not bilan.ecrit:
        fin = " — rien à écrire."
    else:
        fin = "."
    lignes = [
        "Import des balises de référence"
        + (" — SIMULATION, rien n'est écrit" if simulation else ""),
        f"Liste : {len(liste)} balises, {total} rattachements à des types",
        "",
        *_section(f"Balises qui {ecrit} créées", bilan.creees),
        *_section(
            f"Rattachements qui {ecrit} ajoutés",
            (
                f"{code} ({len(cles)}) : {', '.join(cles)}"
                for code, cles in sorted(bilan.rattachements.items())
            ),
            vide="aucun",
            nombre=bilan.nb_rattachements - bilan.nb_remises,
        ),
        *_section(
            "Balises rattachées de nouveau après un retrait par l'admin",
            (
                f"{code} ({len(cles)}) : {', '.join(cles)}"
                for code, cles in sorted(bilan.remises.items())
            ),
            nombre=bilan.nb_remises,
        ),
        f"Balises déjà présentes : {len(bilan.deja_presentes)}",
        *_section(
            "Écarts, laissés tels qu'en base",
            (
                f"{e.cle} — {e.champ} en base « {e.en_base} », dans la liste « {e.liste} »"
                for e in bilan.ecarts
            ),
        ),
        *_section(
            "Libellés différents, laissés tels qu'en base",
            (
                f"{e.cle} — {e.champ} en base « {e.en_base or ''} », "
                f"dans la liste « {e.liste or ''} »"
                for e in bilan.libelles_differents
            ),
        ),
        *_section(
            "Refus",
            (
                f"{r.cle}{f' sur {r.type_code}' if r.type_code else ''} : {r.motif}"
                for r in bilan.refus
            ),
            vide="aucun",
        ),
        *_section(
            "Types absents de la base",
            (
                f"{code} ({len(cles)} balises non rattachées)"
                for code, cles in sorted(bilan.types_absents.items())
            ),
            vide="aucun",
        ),
        "",
        f"Bilan : {len(bilan.creees)} créée(s), {bilan.nb_rattachements} rattachement(s) "
        f"ajouté(s) dont {bilan.nb_remises} après un retrait, {len(bilan.ecarts)} écart(s), "
        f"{len(bilan.refus)} refus{fin}",
    ]
    return "\n".join(lignes)


async def executer(*, simulation: bool) -> BilanImport:
    """Une transaction : validée après l'import, annulée en simulation. Sur erreur, rien n'est
    validé : la session se ferme sans `commit`, ce qui l'annule. Le pool HTTP partagé de
    HubSpot, que l'API ferme à son arrêt (`lifespan`), est fermé ici avant la fin de la boucle."""
    from app.core.db import SessionLocal

    liste = charger_liste()
    try:
        with SessionLocal() as db:
            bilan = await importer(db, liste)
            if simulation:
                db.rollback()
            else:
                db.commit()
    finally:
        await fermer_clients_partages()
    print(rapport(bilan, liste, simulation=simulation))
    return bilan


def _journaliser_sur_stderr() -> None:
    """Les avertissements de l'import — HubSpot qui n'a pas répondu, avec son service, son code
    et l'objet lu (`extra`) — en JSON sur stderr, par le formatter de l'API (masquage compris) :
    le rapport sort seul sur stdout. Sans effet si la journalisation est déjà configurée, comme
    `logging.basicConfig`."""
    racine = logging.getLogger()
    if racine.handlers:
        return
    sortie = logging.StreamHandler(sys.stderr)
    sortie.setFormatter(JsonFormatter())
    racine.addHandler(sortie)
    racine.setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--simulation",
        action="store_true",
        help="Joue l'import puis annule la transaction : même rapport, rien d'écrit.",
    )
    arguments = parser.parse_args(argv)
    _journaliser_sur_stderr()
    try:
        asyncio.run(executer(simulation=arguments.simulation))
    except Exception as erreur:
        print(
            f"Import interrompu, rien n'a été écrit : {type(erreur).__name__} : {erreur}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
