"""Seed idempotent d'ETIC Docs — joué au démarrage du conteneur `api` (DEP, §12).

**Délibérément minimal** : il ne crée que ce **sans quoi l'application ne fonctionne
pas** — le référentiel des douze types de documents (MET-04, MET-05) et les deux paramètres
applicatifs dont le code porte déjà le repli (MET-08, INT-09). Aucune donnée de
démonstration, aucune étude : une base d'exemple qui se réinstalle à chaque démarrage est
une base qu'on n'ose plus nettoyer.

Il ne **duplique pas** la liste des types : il rejoue les fonctions *create-only* des
migrations de données qui la portent — `0002` pour les six types du Lot 1, `0011` pour les
six du Lot 2. Il y a donc une seule définition du référentiel dans tout le dépôt, et un
redéploiement n'écrase jamais ce qu'un administrateur a modifié (ADM-03).

Usage (depuis `backend/`, après `alembic upgrade head`) :

    python -m seeds.seed
"""

from __future__ import annotations

import argparse
import importlib.util
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType

import sqlalchemy as sa
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine

logger = logging.getLogger("eticdocs.seed")

_VERSIONS = Path(__file__).resolve().parent.parent / "alembic" / "versions"

#: Migrations de données qui font autorité sur le référentiel (DATABASE.md §7), dans l'ordre
#: des révisions : `0002` pose les six types du Lot 1, `0011` les six du Lot 2. Chacune
#: expose une `appliquer_types_document(connexion)` *create-only*. Un type ajouté plus tard
#: viendra avec sa propre migration, à inscrire ici — et nulle part ailleurs.
MIGRATIONS_SEED: tuple[Path, ...] = (
    _VERSIONS / "0002_seed_types_document.py",
    _VERSIONS / "0011_types_lot2_documents_intervenant.py",
)


def _charger_migration_seed(chemin: Path) -> ModuleType:
    """Charge une migration de données par chemin.

    `alembic/versions/` n'est pas un paquet importable (les noms de fichiers commencent
    par un chiffre, et Alembic charge lui-même ses révisions) : le chargement par chemin
    est le seul moyen de **réutiliser** la migration au lieu de la recopier.
    """
    if not chemin.is_file():
        raise RuntimeError(f"Migration de seed introuvable : {chemin}")

    spec = importlib.util.spec_from_file_location(f"eticdocs_seed_{chemin.stem}", chemin)
    if spec is None or spec.loader is None:  # pragma: no cover - défensif
        raise RuntimeError(f"Migration de seed illisible : {chemin}")

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


#: Paramètres applicatifs posés à l'initialisation (ADM-04).
#:
#: **Règle du seed** : il pose les réglages dont le code a déjà une valeur de repli, et
#: n'invente pas ceux qui n'en ont pas.
#:
#: - `seuil.fraicheur_heures` porte le seuil au-delà duquel un JSON d'étude est signalé
#:   périmé (MET-08). 24 h est la valeur de repli du code
#:   (`services/etudes_json.py::SEUIL_FRAICHEUR_SECONDES`) ;
#: - `ia.modele` porte le modèle du fournisseur d'IA (INT-09), lui aussi repli du code
#:   (`services/parametres.py::MODELE_IA_DEFAUT`) ;
#: - `pourcentage.frais_gestion_defaut` et `pourcentage.eco_participation_defaut` portent les
#:   frais par défaut, en % du prix total signé (§5.4.4) : 15 % et 3 %, replis du code
#:   (`services/parametres.py::POURCENTAGE_*_DEFAUT`).
#:
#: Dans tous les cas, le seed rend le réglage **visible et modifiable** sans en changer
#: l'effet. À l'inverse, la **clé API** du fournisseur d'IA n'est pas semée : un secret ne
#: s'invente pas, et l'analyse qui en dépend est refusée tant qu'il n'est pas réglé.
#:
#: Les rendre paramétrables suppose qu'ils **existent** ; sans ce seed, la page Paramètres
#: afficherait « Aucun paramètre enregistré » sur une base neuve et une valeur ne serait
#: modifiable qu'en créant sa clé à la main (ADM-04 exige « modifier au moins un paramètre
#: persisté »). Clés recopiées en littéral : le seed peut tourner hors de l'application, et
#: `tests/test_seed.py` vérifie qu'elles restent celles de `services/parametres.py`.
PARAMETRES_INITIAUX: tuple[tuple[str, object], ...] = (
    ("seuil.fraicheur_heures", 24),
    ("ia.modele", "claude-opus-5"),
    ("pourcentage.frais_gestion_defaut", 15.0),
    ("pourcentage.eco_participation_defaut", 3.0),
)


def appliquer_parametres(connexion: Connection) -> list[str]:
    """Insère les paramètres manquants et rend la liste des clés créées.

    *Create-only*, comme le référentiel des types : une valeur déjà réglée par un
    administrateur n'est **jamais** réécrite par un redéploiement.
    """
    table = sa.table(
        "parametres",
        sa.column("cle", sa.Text),
        sa.column("valeur", sa.JSON),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    existantes = {ligne[0] for ligne in connexion.execute(sa.select(table.c.cle)).fetchall()}
    crees: list[str] = []
    for cle, valeur in PARAMETRES_INITIAUX:
        if cle in existantes:
            continue
        connexion.execute(
            table.insert().values(cle=cle, valeur=valeur, updated_at=datetime.now(UTC))
        )
        crees.append(cle)
    return crees


def executer_seed(connexion: Connection) -> dict[str, list[str]]:
    """Applique le seed sur une connexion ouverte et rend le détail de ce qui a été créé.

    Prend une connexion en paramètre pour rester testable et réutilisable (transaction
    portée par l'appelant, y compris depuis les tests sur SQLite en mémoire).
    """
    types_crees: list[str] = []
    for chemin in MIGRATIONS_SEED:
        types_crees += _charger_migration_seed(chemin).appliquer_types_document(connexion)
    return {
        "types_document_crees": types_crees,
        "parametres_crees": appliquer_parametres(connexion),
    }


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

    suffixe = " (dry-run, annulé)" if arguments.dry_run else ""
    for libelle, cles in (
        ("type(s) de document", resultat["types_document_crees"]),
        ("paramètre(s)", resultat["parametres_crees"]),
    ):
        if cles:
            logger.info("seed : %d %s créé(s) : %s%s", len(cles), libelle, ", ".join(cles), suffixe)
    if not any(resultat.values()):
        logger.info("seed : référentiel et paramètres déjà complets, aucune écriture")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
