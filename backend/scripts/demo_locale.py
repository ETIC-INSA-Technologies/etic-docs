#!/usr/bin/env python3
"""Base de démonstration locale d'ETIC Docs — vérification visuelle de l'admin.

Deux sous-commandes, une seule définition de l'environnement :

    python scripts/demo_locale.py init  [--db CHEMIN]              # (ré)initialise la base
    python scripts/demo_locale.py servir [--db CHEMIN] [--port N]  # lance l'API dessus

L'environnement est celui de la suite de tests (`tests/__init__.py::VARIABLES` : `APP_ENV=dev`,
`AUTH_MODE=mock`, hôtes externes en `.test`), à la base près : un fichier SQLite au lieu de la
mémoire. `servir` remplace le processus par `uvicorn --factory` (`os.execvp`) : tuer le port tue
l'API, sans processus Python orphelin.

Les données sont **fictives et génériques** : numéros d'étude inventés, aucun nom d'entreprise,
contacts réduits à des identifiants HubSpot factices (les personnes vivent dans HubSpot,
NFR-05). Les paramètres viennent du seed réel (`seeds/seed.py`), le référentiel des types de
`TYPES` ; les JSON d'étude passent par la validation réelle (`valider_payload`, MET-06/07).

Tout ce qui interroge HubSpot ou ETIC Members (noms des contacts, contexte d'étude,
resynchronisation) échoue vite, par résolution DNS des hôtes `.test` : c'est attendu.

Orchestration complète (API, proxy d'en-têtes, Vite) : `scripts/demo-locale.sh` à la racine.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

RACINE_BACKEND = Path(__file__).resolve().parents[1]
if str(RACINE_BACKEND) not in sys.path:
    sys.path.insert(0, str(RACINE_BACKEND))

BASE_PAR_DEFAUT = Path(os.environ.get("TMPDIR", "/tmp")) / "etic-docs-demo" / "demo.db"
PORT_API_PAR_DEFAUT = 8011
ORIGINE_ADMIN = "http://127.0.0.1:5183"

#: Membre injecté par le proxy (`scripts/demo_proxy_mock.py`) : auteur des événements d'audit.
MEMBRE_DEMO = "membre-demo"


def poser_environnement(base: Path) -> None:
    """Pose l'environnement de démo **avant** tout import de `app` (moteur construit à l'import).

    `from tests import VARIABLES` a pour effet de bord d'écrire ces variables dans
    `os.environ` : on en surcharge ensuite ce qui diffère de la suite de tests.
    """
    from tests import VARIABLES

    os.environ.update(VARIABLES)
    os.environ.update(
        {
            "DATABASE_URL": f"sqlite+pysqlite:///{base.resolve()}",
            "LOG_LEVEL": "INFO",
            "ADMIN_BASE_URL": ORIGINE_ADMIN,
            "CORS_ORIGINS": ORIGINE_ADMIN,
        }
    )


# --------------------------------------------------------------------------------------
# Jeu de données
# --------------------------------------------------------------------------------------

MAINTENANT = datetime.now(UTC)


def _il_y_a(jours: int = 0, heures: int = 0) -> datetime:
    return MAINTENANT - timedelta(days=jours, hours=heures)


def _jour(delta_jours: int) -> str:
    return (MAINTENANT + timedelta(days=delta_jours)).date().isoformat()


def _phase(
    numero: int,
    titre: str,
    nb_jeh: int,
    prix_jeh: float,
    debut: int,
    fin: int,
    repartition: dict[str, int],
) -> dict[str, Any]:
    return {
        "numero": numero,
        "titre": titre,
        "nb_jeh": nb_jeh,
        "prix_jeh": prix_jeh,
        "date_debut": _jour(debut),
        "date_fin": _jour(fin),
        "intervenants": [{"hubspot_contact_id": c, "nb_jeh": n} for c, n in repartition.items()],
    }


#: Études fictives : (numéro, type, titre, numéro de la convention cadre, JSON?, fraîcheur h).
ETUDES: tuple[dict[str, Any], ...] = (
    {
        "numero": "2601",
        "type": "CE",
        "titre": "Refonte d'un site vitrine",
        "synthese": {
            "description": "Refonte du site vitrine d'une PME du secteur des services.",
            "objectifs": "Moderniser l'image et améliorer le référencement naturel.",
            "limites": "L'hébergement reste à la charge du client.",
        },
        "transaction": {"montant": 5120.0, "montant_frais_gestion": 180.0},
        "dates": {"signature": _jour(-40), "fin_etude": _jour(30)},
        "phases": [
            _phase(1, "Cadrage et maquettes", 5, 380.0, -35, -10, {"C-DEMO-11": 3, "C-DEMO-12": 2}),
            _phase(2, "Intégration", 6, 380.0, -9, 20, {"C-DEMO-11": 4, "C-DEMO-12": 2}),
            _phase(3, "Recette et mise en ligne", 2, 380.0, 21, 30, {"C-DEMO-11": 2}),
        ],
        "intervenants": {"C-DEMO-11": 0.55, "C-DEMO-12": 0.55},
        "clients": ["C-DEMO-01"],
        "fraicheur_heures": 2,
    },
    {
        "numero": "2602",
        "type": "CE",
        "titre": "Étude de marché, secteur agroalimentaire",
        "synthese": {"description": "Étude de marché préalable au lancement d'une gamme."},
        "transaction": {"montant": 3600.0},
        "dates": {"signature": _jour(-12), "fin_etude": _jour(60)},
        "phases": [
            _phase(1, "Recherche documentaire", 4, 360.0, -10, 10, {"C-DEMO-13": 4}),
            _phase(2, "Enquête terrain", 6, 360.0, 11, 50, {"C-DEMO-13": 3, "C-DEMO-14": 3}),
        ],
        "intervenants": {"C-DEMO-13": 0.5, "C-DEMO-14": None},
        "clients": ["C-DEMO-02"],
        # Au-delà du seuil de 24 h : exerce l'indicateur de fraîcheur (MET-08).
        "fraicheur_heures": 24 * 5,
    },
    {
        "numero": "2603",
        "type": "CC",
        "titre": "Accompagnement data sur l'année",
        "synthese": {"description": "Convention cadre pour des missions d'analyse de données."},
        "transaction": {},
        "dates": {"signature": _jour(-90), "fin_etude": _jour(275)},
        "phases": [],
        "intervenants": {},
        "clients": ["C-DEMO-03"],
        "fraicheur_heures": 6,
    },
    {
        "numero": "26031",
        "type": "BC",
        "cadre": "2603",
        "titre": "BC 1 - Tableau de bord des ventes",
        "transaction": {"montant": 2800.0},
        "dates": {"signature": _jour(-60), "fin_etude": _jour(-5)},
        "phases": [
            _phase(1, "Modèle de données", 3, 400.0, -58, -40, {"C-DEMO-15": 3}),
            _phase(2, "Tableau de bord", 4, 400.0, -39, -5, {"C-DEMO-15": 2, "C-DEMO-16": 2}),
        ],
        "intervenants": {"C-DEMO-15": 0.6, "C-DEMO-16": 0.55},
        "clients": ["C-DEMO-03"],
        "fraicheur_heures": 30,
    },
    {"numero": "26032", "type": "BC", "cadre": "2603", "titre": "BC 2 - Prévision de stocks"},
    {"numero": "2604", "type": "CE", "titre": "Application mobile de suivi logistique"},
    {
        "numero": "2519",
        "type": "CE",
        "titre": "Audit énergétique d'un bâtiment tertiaire",
        "transaction": {"montant": 4242.0, "montant_eco_participation": 42.0},
        "dates": {"signature": _jour(-300), "fin_etude": _jour(-200)},
        "phases": [
            _phase(1, "Relevés sur site", 5, 350.0, -290, -260, {"C-DEMO-17": 5}),
            _phase(2, "Rapport et préconisations", 7, 350.0, -259, -200, {"C-DEMO-17": 7}),
        ],
        "intervenants": {"C-DEMO-17": 0.6},
        "clients": ["C-DEMO-04"],
        "fraicheur_heures": 24 * 40,
    },
)

#: Référentiel de démonstration : (code, libellé, famille, rôle destinataire, archivé ?). Le
#: seed n'en pose aucun : le référentiel est entièrement administré.
TYPES: tuple[tuple[str, str, str, str, bool], ...] = (
    ("PC", "Proposition commerciale", "commercial", "client", False),
    ("NDA", "Accord de confidentialité", "contractuel", "signataire", False),
    ("CE", "Convention d'étude", "contractuel", "signataire", False),
    ("CC", "Convention cadre", "contractuel", "signataire", False),
    ("BC", "Bon de commande", "contractuel", "signataire", False),
    ("AV", "Avenant", "contractuel", "signataire", False),
    ("RM", "Récapitulatif de mission", "intervenant", "intervenant", False),
    ("ARM", "Avenant au récapitulatif de mission", "intervenant", "intervenant", False),
    ("FA", "Facture d'acompte", "tresorerie", "payeur", False),
    ("FI", "Facture intermédiaire", "tresorerie", "payeur", True),
    ("FS", "Facture de solde", "tresorerie", "payeur", False),
)

#: Documents : (numéro d'étude, code du type, statut, origine, contact intervenant, PDF ?).
DOCUMENTS: tuple[tuple[str, str, str, str, str | None, bool], ...] = (
    ("2601", "PC", "signe", "importe", None, False),
    ("2601", "CE", "signe", "genere", None, True),
    ("2601", "RM", "envoye", "genere", "C-DEMO-11", True),
    ("2601", "RM", "brouillon", "genere", "C-DEMO-12", False),
    ("2602", "PC", "envoye", "importe", None, False),
    ("2602", "NDA", "signe", "importe", None, False),
    ("2602", "CE", "brouillon", "genere", None, False),
    ("2603", "CC", "signe", "importe", None, False),
    ("26031", "BC", "signe", "genere", None, True),
    ("26031", "RM", "signe", "genere", "C-DEMO-15", True),
    # Une facture n'est jamais générée (§3.3) : elle est déposée par la trésorerie.
    ("26031", "FA", "envoye", "importe", None, False),
    ("2519", "CE", "signe", "importe", None, False),
    ("2519", "RM", "signe", "importe", "C-DEMO-17", False),
    ("2519", "FA", "signe", "importe", None, False),
    ("2519", "FS", "signe", "importe", None, False),
)

#: Types qui reçoivent des avenants (§15.15), et les avenants qui les complètent (§15.14).
ACCEPTENT_AVENANTS: frozenset[str] = frozenset({"CE", "CC", "BC", "RM"})
AVENANTS: dict[str, tuple[str, ...]] = {"AV": ("CE", "CC", "BC"), "ARM": ("RM",)}

#: Référentiel des balises (§15.15) : (clé, source, format, codes des types qui l'emploient).
#: Une balise se définit une fois ; `date_signature` sert la convention et son avenant. Les
#: sources `hubspot.*` désignent une propriété du portail : la démo ne joint pas HubSpot, elles
#: s'affichent à l'écran mais ne se rempliraient pas.
BALISES: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    ("numero_etude", "etude.numero", "texte", ("CE", "CC", "BC", "AV", "PC")),
    ("titre_etude", "etude.titre", "texte", ("CE", "PC")),
    ("montant_ht", "transaction.montant", "montant", ("CE", "BC")),
    ("date_signature", "dates.signature", "date", ("CE", "AV")),
    ("prix_total", "totaux.prix_total", "montant", ("CE",)),
    ("phases", "phases", "liste", ("CE", "PC")),
    ("rang_avenant", "avenant.numero", "texte", ("AV", "ARM")),
    ("raison_sociale", "hubspot.entreprise.name", "texte", ("CE", "CC", "PC")),
    ("poste_signataire", "hubspot.signataire.jobtitle", "texte", ("CE",)),
    ("date_cloture", "hubspot.transaction.closedate", "date", ()),
    ("intervenant", "intervenant.nom_complet", "texte", ("RM", "ARM")),
    ("jeh_intervenant", "intervenant.nb_jeh", "texte", ("RM",)),
    ("phases_intervenant", "intervenant.phases", "liste", ("RM",)),
    ("ecole_intervenant", "hubspot.intervenant.ecole", "texte", ("RM",)),
)


def _creation(spec: dict[str, Any]) -> datetime:
    """Création une semaine avant la signature (la veille à défaut) : dates variées à l'écran."""
    signature = spec.get("dates", {}).get("signature")
    if signature is None:
        return _il_y_a(jours=1)
    jour = datetime.fromisoformat(signature).replace(tzinfo=UTC, hour=9, minute=30)
    return jour - timedelta(days=7)


def _deal(numero: str) -> str:
    return f"9{numero.ljust(9, '0')}"


def _payload(spec: dict[str, Any]) -> dict[str, Any]:
    """JSON d'étude validé et recalculé par le schéma réel (MET-06, MET-07)."""
    from app.schemas.etude_json import (
        SCHEMA_VERSION_COURANTE,
        payload_normalise,
        valider_payload,
    )

    brut = {
        "schema_version": SCHEMA_VERSION_COURANTE,
        "etude": {
            "numero": spec["numero"],
            "hubspot_deal_id": _deal(spec["numero"]),
            "type_contrat": spec["type"],
            "titre": spec["titre"],
        },
        "synthese": spec.get("synthese", {}),
        "transaction": spec.get("transaction", {}),
        "dates": spec.get("dates", {}),
        "phases": spec.get("phases", []),
        "personnes": {
            "intervenants": [
                {"hubspot_contact_id": c, "taux_retribution": t}
                for c, t in spec.get("intervenants", {}).items()
            ],
            "clients": [{"hubspot_contact_id": c} for c in spec.get("clients", [])],
        },
        "sync": {"synchronise_le": _il_y_a(heures=spec["fraicheur_heures"]).isoformat()},
    }
    return payload_normalise(valider_payload(brut, version=SCHEMA_VERSION_COURANTE))


def peupler(base: Path) -> dict[str, int]:
    """Recrée le schéma et insère le jeu de démo ; rend le nombre de lignes par table.

    La base est **effacée**, pas vidée : `drop_all` ne connaît que les tables du modèle courant,
    et échouait sur une base laissée par un schéma antérieur (clés étrangères de tables qu'il
    ne sait plus nommer). Rien d'autre que la démo ne lit ce fichier.
    """
    base.unlink(missing_ok=True)
    from sqlalchemy import func, select

    from app.core.constants import (
        INCOHERENCE_NUMERO_DIVERGENT,
        INCOHERENCE_TRANSACTION_INTROUVABLE,
    )
    from app.core.db import SessionLocal, engine
    from app.models import (
        Balise,
        Document,
        Etude,
        EtudeJson,
        EvenementAudit,
        Incoherence,
        TypeDocument,
    )
    from app.models.base import Base
    from app.services import audit, generation, statuts_document
    from seeds.seed import executer_seed

    Base.metadata.create_all(engine)
    with engine.begin() as connexion:
        executer_seed(connexion)

    with SessionLocal() as db:
        types = {
            code: TypeDocument(
                code=code,
                libelle=libelle,
                famille=famille,
                role_destinataire=role,
                archive=archive,
                accepte_avenants=code in ACCEPTENT_AVENANTS,
            )
            for code, libelle, famille, role, archive in TYPES
        }
        db.add_all(types.values())
        db.flush()
        types["CE"].template_drive_file_id = "demo-template-ce"
        types["RM"].template_drive_file_id = "demo-template-rm"
        for code_avenant, codes_parents in AVENANTS.items():
            types[code_avenant].types_parents = [types[code] for code in codes_parents]
        for cle, source, format_, codes in BALISES:
            db.add(
                Balise(
                    cle=cle,
                    source=source,
                    format=format_,
                    types_document=[types[code] for code in codes],
                )
            )

        etudes: dict[str, Etude] = {}
        for spec in ETUDES:
            cadre = etudes.get(spec.get("cadre", ""))
            etude = Etude(
                numero=spec["numero"],
                hubspot_deal_id=_deal(spec["numero"]),
                type_contrat=spec["type"],
                titre=spec["titre"],
                convention_cadre_id=None if cadre is None else cadre.id,
                created_at=_creation(spec),
            )
            db.add(etude)
            db.flush()
            etudes[spec["numero"]] = etude
            audit.enregistrer(
                db,
                acteur_type="membre",
                acteur_id=MEMBRE_DEMO,
                action=audit.ACTION_ETUDE_CREATION,
                cible_type="etude",
                cible_id=str(etude.id),
                details={"numero": etude.numero},
            )
            if "fraicheur_heures" in spec:
                payload = _payload(spec)
                db.add(
                    EtudeJson(
                        etude_id=etude.id,
                        payload=payload,
                        schema_version=payload["schema_version"],
                        sync_at=_il_y_a(heures=spec["fraicheur_heures"]),
                    )
                )

        for rang, (numero, code, statut, origine, contact, pdf) in enumerate(DOCUMENTS, 1):
            # Un document généré porte le nom que lui donne la génération — sans extension, un
            # Google Docs n'en a pas, ni donnée personnelle (`generation.nom_fichier_genere`) ;
            # un document importé garde celui du fichier déposé.
            if origine == "genere":
                nom_fichier = generation.nom_fichier_genere(etudes[numero], types[code])
            else:
                suffixe = f"-{contact.lower()}" if contact else ""
                nom_fichier = f"{numero} - {code}{suffixe}.pdf"
            document = Document(
                etude_id=etudes[numero].id,
                type_document_id=types[code].id,
                drive_file_id=f"demo-drive-{rang:03d}",
                nom_fichier=nom_fichier,
                statut=statut,
                signe_le=statuts_document.signe_le(statut),
                origine=origine,
                hubspot_contact_id=contact,
                pdf_drive_file_id=f"demo-pdf-{rang:03d}" if pdf else None,
            )
            db.add(document)
            db.flush()
            audit.enregistrer(
                db,
                acteur_type="membre",
                acteur_id=MEMBRE_DEMO,
                action=(
                    audit.ACTION_DOCUMENT_GENERATION
                    if origine == "genere"
                    else audit.ACTION_DOCUMENT_IMPORT
                ),
                cible_type="document",
                cible_id=str(document.id),
                details={"etude": numero, "type": code},
            )

        db.add_all(
            [
                Incoherence(
                    nature=INCOHERENCE_NUMERO_DIVERGENT,
                    hubspot_deal_id=_deal("2602"),
                    etude_id=etudes["2602"].id,
                    details={"numero_en_base": "2602", "numero_derive": "2605"},
                    detectee_at=_il_y_a(jours=2),
                ),
                Incoherence(
                    nature=INCOHERENCE_TRANSACTION_INTROUVABLE,
                    hubspot_deal_id=_deal("2604"),
                    etude_id=etudes["2604"].id,
                    details={},
                    detectee_at=_il_y_a(heures=5),
                ),
                Incoherence(
                    nature=INCOHERENCE_NUMERO_DIVERGENT,
                    hubspot_deal_id=_deal("2519"),
                    etude_id=etudes["2519"].id,
                    details={"numero_en_base": "2519", "numero_derive": "2591"},
                    detectee_at=_il_y_a(jours=150),
                    levee_at=_il_y_a(jours=149),
                ),
            ]
        )
        db.commit()

        return {
            modele.__tablename__: db.scalar(select(func.count()).select_from(modele)) or 0
            for modele in (
                Etude,
                EtudeJson,
                Document,
                TypeDocument,
                Balise,
                Incoherence,
                EvenementAudit,
            )
        }


# --------------------------------------------------------------------------------------
# Point d'entrée
# --------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parseur = argparse.ArgumentParser(prog="demo_locale", description=__doc__.splitlines()[0])
    sous = parseur.add_subparsers(dest="commande", required=True)
    for nom, aide in (
        ("init", "Crée ou réinitialise la base de démo."),
        ("servir", "Lance l'API (uvicorn --factory) sur la base de démo."),
    ):
        commande = sous.add_parser(nom, help=aide)
        commande.add_argument("--db", type=Path, default=BASE_PAR_DEFAUT, help="Fichier SQLite.")
        if nom == "servir":
            commande.add_argument("--port", type=int, default=PORT_API_PAR_DEFAUT)
    arguments = parseur.parse_args(argv)

    base: Path = arguments.db.expanduser().resolve()
    base.parent.mkdir(parents=True, exist_ok=True)
    poser_environnement(base)

    if arguments.commande == "init":
        comptes = peupler(base)
        print(f"Base de démo : {base}")
        print(", ".join(f"{table} {n}" for table, n in comptes.items()))
        return 0

    if not base.is_file():
        print(f"Base absente : {base} — lancer d'abord `init`.", file=sys.stderr)
        return 1
    os.chdir(RACINE_BACKEND)
    commande = [
        sys.executable,
        "-m",
        "uvicorn",
        "--factory",
        "app.main:create_app",
        "--host",
        "127.0.0.1",
        "--port",
        str(arguments.port),
    ]
    os.execvp(commande[0], commande)
    return 0  # pragma: no cover - execvp ne revient pas


if __name__ == "__main__":
    sys.exit(main())
