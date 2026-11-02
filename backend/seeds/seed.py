"""Seed idempotent d'ETIC Docs — joué au démarrage du conteneur `api` (DEP, §12).

**Délibérément minimal**, et *create-only* : il pose les paramètres applicatifs dont le code
porte déjà le repli (ADM-04) et les seize **types de référence** (MET-04 amendée, §15.19), un par
nature de `core/natures.py`, avec leurs liens d'avenant de départ. Rien d'autre : ni balise, ni
template, ni donnée de démonstration, ni étude — une base d'exemple qui se réinstalle à chaque
démarrage est une base qu'on n'ose plus nettoyer.

Usage (depuis `backend/`, après `alembic upgrade head`) :

    python -m seeds.seed
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import UTC, datetime

import sqlalchemy as sa
from sqlalchemy import create_engine
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session

from app.core.natures import NATURES

logger = logging.getLogger("eticdocs.seed")


#: Paramètres applicatifs posés à l'initialisation (ADM-04).
#:
#: **Règle du seed** : il pose les réglages dont le code a déjà une valeur de repli, et
#: n'invente pas ceux qui n'en ont pas.
#:
#: - `seuil.fraicheur_heures` porte le seuil au-delà duquel un JSON d'étude est signalé
#:   périmé (MET-08). 24 h est la valeur de repli du code
#:   (`services/etudes_json.py::SEUIL_FRAICHEUR_SECONDES`) ;
#: - `ia.modele` et `ia.effort` portent le modèle et l'effort du fournisseur d'IA (INT-09),
#:   eux aussi replis du code (`services/parametres.py::MODELE_IA_DEFAUT`, `EFFORT_IA_DEFAUT`) ;
#: - `pourcentage.frais_gestion_defaut` et `pourcentage.eco_participation_defaut` portent les
#:   frais par défaut, en % du prix total signé (§5.4.4) : 15 % et 3 %, replis du code
#:   (`services/parametres.py::POURCENTAGE_*_DEFAUT`) ;
#: - `montant.prix_jeh_defaut` porte le prix du JEH d'une phase dont le phasage ne donne pas le
#:   prix (PHA-04) : 450 €, repli du code (`services/parametres.py::PRIX_JEH_DEFAUT`).
#:
#: Dans tous les cas, le seed rend le réglage **visible et modifiable** sans en changer
#: l'effet. Seule exception, la **correspondance HubSpot** du montant total sans frais
#: (`hubspot.propriete_transaction.total_signe_sans_frais`, §15.12) : le portail d'ETIC a
#: renommé la propriété `montant_total_sans_frais`, le seed pose ce nom à la place du repli du
#: code. À l'inverse, la **clé API** du fournisseur d'IA n'est pas semée : un secret ne
#: s'invente pas, et l'analyse qui en dépend est refusée tant qu'il n'est pas réglé.
#:
#: Les rendre paramétrables suppose qu'ils **existent** ; sans ce seed, la page Paramètres
#: afficherait « Aucun paramètre enregistré » sur une base neuve et une valeur ne serait
#: modifiable qu'en créant sa clé à la main (ADM-04 exige « modifier au moins un paramètre
#: persisté »). Clés recopiées en littéral : le seed peut tourner hors de l'application, et
#: `tests/test_seed.py` vérifie qu'elles restent celles de `services/parametres.py`.
PARAMETRES_INITIAUX: tuple[tuple[str, object], ...] = (
    ("seuil.fraicheur_heures", 24),
    ("ia.modele", "claude-sonnet-5-5"),
    ("ia.effort", "low"),
    ("pourcentage.frais_gestion_defaut", 15.0),
    ("pourcentage.eco_participation_defaut", 3.0),
    ("pourcentage.acompte_defaut", 30.0),
    ("montant.prix_jeh_defaut", 450.0),
    ("duree_recette_intermediaire_semaines", 1),
    ("duree_recette_finale_semaines", 2),
    ("delai_validite_proposition_jours", 30),
    ("hubspot.propriete_transaction.total_signe_sans_frais", "montant_total_sans_frais"),
)


def appliquer_parametres(connexion: Connection) -> list[str]:
    """Insère les paramètres manquants et rend la liste des clés créées.

    *Create-only* : une valeur déjà réglée par un administrateur n'est **jamais** réécrite
    par un redéploiement.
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


_TYPES = sa.table(
    "types_document",
    sa.column("id", sa.BigInteger),
    sa.column("code", sa.Text),
    sa.column("libelle", sa.Text),
    sa.column("famille", sa.Text),
    sa.column("role_destinataire", sa.Text),
    sa.column("accepte_avenants", sa.Boolean),
    sa.column("nature", sa.Text),
)
_LIENS = sa.table(
    "types_document_avenants",
    sa.column("type_avenant_id", sa.BigInteger),
    sa.column("type_parent_id", sa.BigInteger),
)
_DOCUMENTS = sa.table("documents", sa.column("type_document_id", sa.BigInteger))


def _a_des_documents(db: Connection | Session, type_id: int) -> bool:
    return (
        db.execute(
            sa.select(_DOCUMENTS.c.type_document_id)
            .where(_DOCUMENTS.c.type_document_id == type_id)
            .limit(1)
        ).first()
        is not None
    )


def semer_types_reference(db: Connection | Session) -> dict[str, list[str]]:
    """Crée les types de référence manquants (MET-04 amendée, §15.19) ; rend ce qui a changé.

    *Create-only*, comme les paramètres : un type de référence **existant** n'est jamais
    réécrit — libellé, rôle destinataire, archivage et liens restent ceux que l'admin a réglés
    (MET-05, ADM-03). Pour chaque nature :

    - **aucun type de ce code** : le type est créé avec les valeurs de sa nature (code, libellé
      par défaut, famille, rôle destinataire, `accepte_avenants`), sans template ni balise —
      un type de référence supprimé hors de l'application est ainsi recréé au démarrage ;
    - **un type libre porte déjà ce code** (base de développement d'avant les natures) : il
      est **adopté** — il prend la nature, donc sa cible, et la famille de sa nature ; le reste
      est gardé, liens et `accepte_avenants` compris.

    Les **liens d'avenant de départ** (CEAV et CERU → CE, CCAV → CC, BCAV, BCRE et BCRU → BC,
    RMAV et RMRU → RM) ne sont posés que pour un lien dont l'un des deux types **vient
    d'être créé** : un lien que l'admin a retiré entre deux types existants n'est pas recréé.
    Un lien n'est posé que si le parent reçoit des avenants et que l'avenant n'en reçoit pas
    (§15.15) — la règle de `services/avenants.py::configurer_avenants`, qu'un type adopté peut
    ne pas suivre.

    Accepte une connexion (démarrage du conteneur, instantané de la fixture de test
    `types_reference`) comme une session ORM : seules des instructions SQLAlchemy Core y
    passent. La transaction est portée par l'appelant.
    """
    existants = {
        ligne.code: ligne
        for ligne in db.execute(
            sa.select(
                _TYPES.c.id,
                _TYPES.c.code,
                _TYPES.c.famille,
                _TYPES.c.nature,
                _TYPES.c.accepte_avenants,
            ).where(_TYPES.c.code.in_(list(NATURES)))
        )
    }
    # Par code de nature : identifiant du type et `accepte_avenants`, ce que les liens lisent.
    types: dict[str, tuple[int, bool]] = {}
    crees: list[str] = []
    adoptes: list[str] = []
    for code, definition in NATURES.items():
        existant = existants.get(code)
        if existant is None:
            type_id = db.execute(
                _TYPES.insert()
                .values(
                    code=code,
                    libelle=definition.libelle,
                    famille=definition.famille,
                    role_destinataire=definition.role_destinataire,
                    accepte_avenants=definition.accepte_avenants,
                    nature=code,
                )
                .returning(_TYPES.c.id)
            ).scalar_one()
            types[code] = (type_id, definition.accepte_avenants)
            crees.append(code)
            continue
        types[code] = (existant.id, existant.accepte_avenants)
        if existant.nature is None:
            if existant.famille != definition.famille and _a_des_documents(db, existant.id):
                # Base de développement seulement (la production part d'une base vide, §15.19) :
                # changer la famille d'un type déjà employé peut défaire l'invariant de ses
                # documents (MET-16) — on le dit plutôt que de le taire.
                logger.warning(
                    "Type « %s » adopté comme type de référence : sa famille passe de « %s » à "
                    "« %s » alors que des documents l'emploient — à vérifier.",
                    code,
                    existant.famille,
                    definition.famille,
                )
            db.execute(
                _TYPES.update()
                .where(_TYPES.c.id == existant.id)
                .values(nature=code, famille=definition.famille)
            )
            adoptes.append(code)

    liens: list[str] = []
    nouveaux = set(crees)
    for code, definition in NATURES.items():
        avenant_id, avenant_accepte = types[code]
        for code_parent in definition.avenant_de:
            parent_id, parent_accepte = types[code_parent]
            if (code in nouveaux or code_parent in nouveaux) and (
                parent_accepte and not avenant_accepte
            ):
                db.execute(
                    _LIENS.insert().values(type_avenant_id=avenant_id, type_parent_id=parent_id)
                )
                liens.append(f"{code} → {code_parent}")
    _journaliser(db, types, crees=crees, adoptes=adoptes, liens=liens)
    return {"types_crees": crees, "types_adoptes": adoptes, "liens_crees": liens}


#: Le journal d'audit, en SQLAlchemy Core comme le reste du seed. Action, cible et acteur sont
#: ceux de `services/audit.py` (`type.modification`, `type_document`, `systeme`), recopiés en
#: littéral : le seed n'importe pas les services ; `tests/test_seed.py` vérifie l'entrée.
_AUDIT = sa.table(
    "evenements_audit",
    sa.column("horodatage", sa.DateTime(timezone=True)),
    sa.column("acteur_type", sa.Text),
    sa.column("acteur_id", sa.Text),
    sa.column("action", sa.Text),
    sa.column("cible_type", sa.Text),
    sa.column("cible_id", sa.Text),
    sa.column("details", sa.JSON),
)


def _journaliser(
    db: Connection | Session,
    types: dict[str, tuple[int, bool]],
    *,
    crees: list[str],
    adoptes: list[str],
    liens: list[str],
) -> None:
    """Journalise chaque type créé ou adopté (NFR-04 : modification du référentiel des types),
    par l'acteur système : un type de référence recréé au démarrage laisse ainsi une trace."""
    maintenant = datetime.now(UTC)
    for operation, codes in (("creation", crees), ("adoption", adoptes)):
        for code in codes:
            db.execute(
                _AUDIT.insert().values(
                    horodatage=maintenant,
                    acteur_type="systeme",
                    acteur_id=None,
                    action="type.modification",
                    cible_type="type_document",
                    cible_id=str(types[code][0]),
                    details={
                        "operation": operation,
                        "code": code,
                        "origine": "seed",
                        "liens": [lien for lien in liens if lien.startswith(f"{code} → ")],
                    },
                )
            )


def executer_seed(connexion: Connection) -> dict[str, list[str]]:
    """Applique le seed sur une connexion ouverte et rend le détail de ce qui a été créé.

    Prend une connexion en paramètre pour rester testable et réutilisable (transaction
    portée par l'appelant, y compris depuis les tests sur SQLite en mémoire).
    """
    return {
        "parametres_crees": appliquer_parametres(connexion),
        **semer_types_reference(connexion),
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
    cles = resultat["parametres_crees"]
    if cles:
        logger.info("seed : %d paramètre(s) créé(s) : %s%s", len(cles), ", ".join(cles), suffixe)
    else:
        logger.info("seed : paramètres déjà complets, aucune écriture")
    for cle, quoi in (
        ("types_crees", "type(s) de référence créé(s)"),
        ("types_adoptes", "type(s) libre(s) adopté(s) comme type de référence"),
        ("liens_crees", "lien(s) d'avenant de départ posé(s)"),
    ):
        if resultat[cle]:
            logger.info(
                "seed : %d %s : %s%s", len(resultat[cle]), quoi, ", ".join(resultat[cle]), suffixe
            )
    if not (resultat["types_crees"] or resultat["types_adoptes"]):
        logger.info("seed : types de référence déjà complets, aucune écriture")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
