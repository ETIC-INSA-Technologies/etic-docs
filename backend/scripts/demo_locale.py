#!/usr/bin/env python3
"""Base de démonstration locale d'ETIC Docs — vérification visuelle de l'admin.

Deux sous-commandes, une seule définition de l'environnement :

    python scripts/demo_locale.py init  [--db CHEMIN]              # (ré)initialise la base
    python scripts/demo_locale.py servir [--db CHEMIN] [--port N]  # lance l'API dessus

L'environnement est celui de la suite de tests (`tests/__init__.py::VARIABLES` : `APP_ENV=dev`,
`AUTH_MODE=mock`, hôtes externes en `.test`), à deux différences près : un fichier SQLite au
lieu de la mémoire, et ETIC Members, qui est le faux serveur de la démo
(`scripts/faux_etic_members.py`) — l'admin s'y connecte par le vrai SSO d'`etic_auth`. `servir`
remplace le processus par `uvicorn --factory` (`os.execvp`) : tuer le port tue l'API, sans
processus Python orphelin.

Les données sont **fictives et génériques** : numéros d'étude inventés, aucun nom d'entreprise,
contacts réduits à des identifiants HubSpot factices (les personnes vivent dans HubSpot,
NFR-05). Les paramètres et les types de référence viennent du seed réel (`seeds/seed.py`), les
types libres de `TYPES_LIBRES` ; les JSON d'étude passent par la validation réelle
(`valider_payload`, MET-06/07). Le jeu montre aussi : un envoi en signature en cours (RM de
2601, 1 signataire sur 2), trois erreurs du journal (dont un avertissement Slack corrélé à un
événement d'audit de 2601) et le montant sans frais des études dont les phases le totalisent.

Tout ce qui interroge HubSpot ou l'annuaire d'ETIC Members (noms des contacts, contexte d'étude,
resynchronisation) échoue vite — hôtes `.test`, annuaire absent du faux serveur : c'est attendu.

Orchestration complète (API, faux ETIC Members, Vite) : `scripts/demo-locale.sh` à la racine.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

RACINE_BACKEND = Path(__file__).resolve().parents[1]
if str(RACINE_BACKEND) not in sys.path:
    sys.path.insert(0, str(RACINE_BACKEND))

# Le faux ETIC Members de la démo vit dans `scripts/` à la racine du dépôt.
sys.path.insert(0, str(RACINE_BACKEND.parent / "scripts"))
from faux_etic_members import (  # noqa: E402 — après le chemin qui le rend importable
    CODE_APPLICATION,
    MEMBRES,
    PORT_PAR_DEFAUT,
    SECRET_APPLICATION,
)

BASE_PAR_DEFAUT = Path(os.environ.get("TMPDIR", "/tmp")) / "etic-docs-demo" / "demo.db"
PORT_API_PAR_DEFAUT = 8011
ORIGINE_ADMIN = "http://127.0.0.1:5183"
#: Faux ETIC Members de la démo (`scripts/faux_etic_members.py`), où l'admin se connecte.
ORIGINE_MEMBERS = f"http://127.0.0.1:{PORT_PAR_DEFAUT}"

#: Membre connecté par défaut au faux ETIC Members, et lié à la carte locale : auteur des
#: événements d'audit.
MEMBRE_DEMO = MEMBRES["gestion"].id


def poser_environnement(base: Path) -> None:
    """Pose l'environnement de démo **avant** tout import de `app` (moteur construit à l'import).

    `from tests import VARIABLES` a pour effet de bord d'écrire ces variables dans
    `os.environ` : on en surcharge ensuite ce qui diffère de la suite de tests — la base, les
    adresses vues par le navigateur, et ETIC Members, qui est le faux serveur de la démo.
    """
    from tests import VARIABLES

    os.environ.update(VARIABLES)
    os.environ.update(
        {
            "DATABASE_URL": f"sqlite+pysqlite:///{base.resolve()}",
            "LOG_LEVEL": "INFO",
            "ADMIN_BASE_URL": ORIGINE_ADMIN,
            "CORS_ORIGINS": ORIGINE_ADMIN,
            "ETIC_MEMBERS_API": ORIGINE_MEMBERS,
            "ETIC_MEMBERS_AUTHORIZE_URL": f"{ORIGINE_MEMBERS}/api/v1/auth/sso/authorize",
            "ETIC_APP_CODE": CODE_APPLICATION,
            "ETIC_APP_SECRET": SECRET_APPLICATION,
        }
    )


# --------------------------------------------------------------------------------------
# Jeu de données
# --------------------------------------------------------------------------------------

MAINTENANT = datetime.now(UTC)


def _il_y_a(jours: int = 0, heures: int = 0) -> datetime:
    return MAINTENANT - timedelta(days=jours, hours=heures)


def _empreinte(graine: str) -> str:
    """Empreinte fictive du jeu de démo (SHA-256 hex, comme les empreintes réelles)."""
    return hashlib.sha256(graine.encode()).hexdigest()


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
        "transaction": {
            "montant": 5120.0,
            "montant_frais_gestion": 180.0,
            "montant_total_sans_frais": 4940.0,
        },
        "dates": {"signature": _jour(-40), "fin_etude": _jour(30)},
        "phases": [
            _phase(1, "Cadrage et maquettes", 5, 380.0, -35, -10, {"C-DEMO-11": 3, "C-DEMO-12": 2}),
            _phase(2, "Intégration", 6, 380.0, -9, 20, {"C-DEMO-11": 4, "C-DEMO-12": 2}),
            _phase(3, "Recette et mise en ligne", 2, 380.0, 21, 30, {"C-DEMO-11": 2}),
        ],
        # Le deuxième livrable n'a pas de phase : « Rattacher aux phases » dans « À traiter ».
        "livrables": [
            {"id": "d0000001", "nom": "Maquettes validées", "phase": 1},
            {"id": "d0000002", "nom": "Site en ligne"},
            {"id": "d0000003", "nom": "Guide d'administration", "phase": 3},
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
        "transaction": {"montant": 3600.0, "montant_total_sans_frais": 3600.0},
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
        "transaction": {"montant": 2800.0, "montant_total_sans_frais": 2800.0},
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
        "transaction": {
            "montant": 4242.0,
            "montant_eco_participation": 42.0,
            "montant_total_sans_frais": 4200.0,
        },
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

#: Types libres de démonstration : (code, libellé, famille, rôle destinataire, archivé ?). Les
#: seize types de référence et leurs liens d'avenant viennent du seed réel (MET-04 amendée) ;
#: les factures restent des types libres.
TYPES_LIBRES: tuple[tuple[str, str, str, str, bool], ...] = (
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

#: Référentiel des balises (§15.15) : (clé, titre, source, format, codes des types qui
#: l'emploient). Une balise se définit une fois ; `date_signature` sert la convention et son
#: avenant. Les sources `hubspot.*` désignent une propriété du portail : la démo ne joint pas
#: HubSpot, elles s'affichent à l'écran mais ne se rempliraient pas.
BALISES: tuple[tuple[str, str, str, str, tuple[str, ...]], ...] = (
    ("numero_etude", "Numéro d'étude", "etude.numero", "texte", ("CE", "CC", "BC", "CEAV", "PC")),
    ("titre_etude", "Titre de l'étude", "etude.titre", "texte", ("CE", "PC")),
    ("montant_ht", "Montant HT", "transaction.montant", "montant", ("CE", "BC")),
    ("date_signature", "Date de signature", "dates.signature", "date", ("CE", "CEAV")),
    ("prix_total", "Prix total", "totaux.prix_total", "montant", ("CE",)),
    ("phases", "Phases", "phases", "liste", ("CE", "PC")),
    ("rang_avenant", "Numéro de l'avenant", "avenant.numero", "texte", ("CEAV", "RMAV")),
    ("raison_sociale", "Raison sociale", "hubspot.entreprise.name", "texte", ("CE", "CC", "PC")),
    ("poste_signataire", "Poste du signataire", "hubspot.signataire.jobtitle", "texte", ("CE",)),
    ("date_cloture", "Date de clôture", "hubspot.transaction.closedate", "date", ()),
    ("intervenant", "Intervenant", "intervenant.nom_complet", "texte", ("RM", "RMAV")),
    ("jeh_intervenant", "JEH de l'intervenant", "intervenant.nb_jeh", "texte", ("RM",)),
    ("phases_intervenant", "Phases de l'intervenant", "intervenant.phases", "liste", ("RM",)),
    ("ecole_intervenant", "École de l'intervenant", "hubspot.intervenant.ecole", "texte", ("RM",)),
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
        "livrables": spec.get("livrables", []),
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


def creer_base(base: Path) -> None:
    """Recrée la base : schéma et seed (paramètres, types de référence), sans donnée de démo.

    La base est **effacée**, pas vidée : `drop_all` ne connaît que les tables du modèle courant,
    et échouait sur une base laissée par un schéma antérieur (clés étrangères de tables qu'il
    ne sait plus nommer). Rien d'autre que la démo (ou la carte locale) ne lit ce fichier.
    """
    base.unlink(missing_ok=True)
    from app.core.db import engine
    from app.models.base import Base
    from seeds.seed import executer_seed

    Base.metadata.create_all(engine)
    with engine.begin() as connexion:
        executer_seed(connexion)


def lancer_api(base: Path, port: int) -> int:
    """Remplace le processus par l'API (`uvicorn --factory`) sur `base` ; `1` si elle manque."""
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
        str(port),
    ]
    os.execvp(commande[0], commande)
    return 0  # pragma: no cover - execvp ne revient pas


def peupler(base: Path) -> dict[str, int]:
    """Recrée la base (`creer_base`) et insère le jeu de démo ; rend le nombre de lignes par
    table."""
    creer_base(base)
    from sqlalchemy import func, select

    from app.core.constants import (
        INCOHERENCE_NUMERO_DIVERGENT,
        INCOHERENCE_PHASAGE_INCOHERENT,
        INCOHERENCE_TRANSACTION_INTROUVABLE,
    )
    from app.core.db import SessionLocal
    from app.models import (
        Balise,
        Document,
        DossierSignature,
        Erreur,
        Etude,
        EtudeJson,
        EvenementAudit,
        Incoherence,
        TypeDocument,
        TypeDocumentTemplate,
    )
    from app.models.dossier_signature import STATUT_DOSSIER_OUVERT
    from app.services import audit, coherence_json, nommage, statuts_document

    with SessionLocal() as db:
        db.add_all(
            TypeDocument(
                code=code, libelle=libelle, famille=famille, role_destinataire=role, archive=archive
            )
            for code, libelle, famille, role, archive in TYPES_LIBRES
        )
        db.flush()
        types = {type_document.code: type_document for type_document in db.query(TypeDocument)}
        types["CE"].template_drive_file_id = "demo-template-ce"
        types["RM"].template_drive_file_id = "demo-template-rm"
        # Template selon le contrat (MET-04 amendée) : le RM d'une étude sous BC a le sien.
        types["RM"].templates_par_contrat = [
            TypeDocumentTemplate(type_contrat="BC", template_drive_file_id="demo-template-rm-bc")
        ]
        for cle, titre, source, format_, codes in BALISES:
            db.add(
                Balise(
                    cle=cle,
                    titre=titre,
                    source=source,
                    format=format_,
                    types_document=[types[code] for code in codes],
                )
            )

        etudes: dict[str, Etude] = {}
        payloads: dict[str, dict[str, Any]] = {}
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
                payloads[spec["numero"]] = payload
                db.add(
                    EtudeJson(
                        etude_id=etude.id,
                        payload=payload,
                        schema_version=payload["schema_version"],
                        sync_at=_il_y_a(heures=spec["fraicheur_heures"]),
                    )
                )

        rm_envoye: Document | None = None
        for rang, (numero, code, statut, origine, contact, pdf) in enumerate(DOCUMENTS, 1):
            # Le nom standard (`nommage.nom_fichier_document`), sans donnée personnelle : sans
            # extension pour un document généré — un Google Docs n'en a pas —, suivi de celle du
            # fichier déposé pour un document importé.
            nom_fichier = nommage.nom_fichier_document(etudes[numero], types[code])
            if origine != "genere":
                nom_fichier += ".pdf"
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
            if (numero, code, statut) == ("2601", "RM", "envoye"):
                rm_envoye = document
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
                # Les clés que les vraies routes écrivent, et que le journal affiche.
                details={"etude_numero": numero, "type_code": code},
            )

        # Un envoi en signature en cours sur le RM envoyé de 2601 : deux signataires, le
        # président a signé. Le suivi ne porte aucune donnée de contact (MET-18) ; l'identifiant
        # externe est fictif et aucun appel n'est fait (le fournisseur `factice` n'est jamais
        # interrogé tant qu'on ne relance ni n'annule). Le statut et les signataires se servent
        # sans réglage ; seules les actions dépendent de `signature_disponible`.
        assert rm_envoye is not None, "DOCUMENTS doit garder le RM envoyé de 2601"
        db.add(
            DossierSignature(
                document_id=rm_envoye.id,
                fournisseur="factice",
                dossier_externe_id="demo-signature-001",
                statut=STATUT_DOSSIER_OUVERT,
                suivi=[
                    {
                        "ordre": 1,
                        "role": "president",
                        "statut": "signe",
                        "horodatage": _il_y_a(heures=20).isoformat(),
                    },
                    {"ordre": 2, "role": "signataire", "statut": "envoye", "horodatage": None},
                ],
                jeton_retour_empreinte=_empreinte("demo-signature-001"),
                envoye_par=MEMBRE_DEMO,
                envoye_le=_il_y_a(jours=1),
                expire_le=_il_y_a(jours=-13),
            )
        )
        audit.enregistrer(
            db,
            acteur_type="membre",
            acteur_id=MEMBRE_DEMO,
            action=audit.ACTION_DOCUMENT_SIGNATURE_ENVOI,
            cible_type="document",
            cible_id=str(rm_envoye.id),
            details={"etude_numero": "2601", "type_code": "RM"},
        )

        # Journal des erreurs : un avertissement Slack ouvert dont la corrélation est celle d'un
        # événement d'audit de 2601 (le détail de l'erreur affiche cet événement), une erreur
        # ouverte au message long, une erreur déjà traitée. L'empreinte est un condensé fictif :
        # seule compte son unicité parmi les erreurs ouvertes.
        correlation = "demo-corr-0001"
        # Ligne écrite directement : `audit.enregistrer` ne reçoit ni corrélation ni date.
        db.add(
            EvenementAudit(
                horodatage=_il_y_a(heures=4),
                acteur_type="membre",
                acteur_id=MEMBRE_DEMO,
                action=audit.ACTION_SLACK_CANAL_INTERVENANTS,
                cible_type="etude",
                cible_id=str(etudes["2601"].id),
                # Les clés que la vraie action écrit : le journal nomme l'étude par `numero`.
                details={"numero": "2601", "canal": "etude-2601", "cree": True},
                correlation_id=correlation,
            )
        )
        db.add_all(
            [
                Erreur(
                    empreinte=_empreinte("demo-slack-invitation"),
                    niveau="warning",
                    domaine="slack",
                    service="slack",
                    code="user_is_restricted",
                    logger="app.services.canal_intervenants",
                    source="canal_intervenants:212",
                    message="invitation au canal Slack refusée",
                    details={"code": "user_is_restricted", "service": "slack"},
                    correlation_id=correlation,
                    occurrences=2,
                    premiere_occurrence=_il_y_a(heures=26),
                    derniere_occurrence=_il_y_a(heures=4),
                ),
                Erreur(
                    empreinte=_empreinte("demo-hubspot-synchronisation"),
                    niveau="error",
                    domaine="synchronisation",
                    service="hubspot",
                    code="rate_limited",
                    logger="app.integrations.hubspot.client",
                    source="client:318",
                    message=(
                        "la synchronisation de la transaction a échoué : HubSpot a répondu "
                        "429 après trois tentatives espacées, la limite de requêtes du portail "
                        "est atteinte et la mise à jour du JSON d'étude est reportée"
                    ),
                    details={"service": "hubspot", "statut_http": 429},
                    trace=(
                        "Traceback (most recent call last):\n"
                        '  File "client.py", line 318, in _requete\n'
                        "    raise IntegrationError(service, code)\n"
                        "app.integrations.base.IntegrationError: rate_limited"
                    ),
                    occurrences=1,
                    premiere_occurrence=_il_y_a(heures=9),
                    derniere_occurrence=_il_y_a(heures=9),
                ),
                Erreur(
                    empreinte=_empreinte("demo-drive-export"),
                    niveau="error",
                    domaine="generation",
                    service="google",
                    code="drive_quota",
                    logger="app.integrations.drive",
                    source="drive:204",
                    message="export PDF impossible : quota Drive dépassé",
                    details={"service": "google"},
                    occurrences=3,
                    premiere_occurrence=_il_y_a(jours=4),
                    derniere_occurrence=_il_y_a(jours=3),
                    traitee_le=_il_y_a(jours=2),
                    traitee_par=MEMBRE_DEMO,
                ),
            ]
        )

        # Le livrable sans phase de 2601, nommé comme la détection le nomme (GEN-16).
        rattachement = coherence_json.controles_rattachement_en_echec(payloads["2601"])
        db.add_all(
            [
                Incoherence(
                    nature=INCOHERENCE_PHASAGE_INCOHERENT,
                    hubspot_deal_id=_deal("2601"),
                    etude_id=etudes["2601"].id,
                    details={
                        "numero": "2601",
                        "controles": list(rattachement),
                        "valeurs": rattachement,
                    },
                    detectee_at=_il_y_a(heures=3),
                ),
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
                DossierSignature,
                Erreur,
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

    return lancer_api(base, arguments.port)


if __name__ == "__main__":
    sys.exit(main())
