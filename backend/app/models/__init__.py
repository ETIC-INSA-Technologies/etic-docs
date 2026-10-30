"""Modèles SQLAlchemy 2 d'ETIC Docs — persistance uniquement (ARCHITECTURE.md §2.1).

`DATABASE.md` fait foi sur chaque colonne, contrainte et index. Un modèle par fichier,
tous ré-exportés ici : **l'autogénération Alembic en dépend** (`alembic/env.py` importe ce
paquet pour peupler `target_metadata` ; un modèle non importé serait vu comme une table à
supprimer).
"""

from app.models.analyse_phasage import INDEX_ANALYSE_OUVERTE, AnalysePhasage
from app.models.balise import Balise
from app.models.base import (
    NAMING_CONVENTION,
    Base,
    CreatedAtMixin,
    JSONBType,
    TimestampMixin,
    bigint_pk,
    check_in,
)
from app.models.document import Document
from app.models.dossier_signature import INDEX_DOSSIER_OUVERT, DossierSignature
from app.models.empreinte_requete_carte import EmpreinteRequeteCarte
from app.models.etude import Etude
from app.models.etude_json import EtudeJson
from app.models.evenement_audit import EvenementAudit
from app.models.incoherence import Incoherence
from app.models.jeton_depot import JetonDepot
from app.models.jeton_liage import JetonLiage
from app.models.liaison_compte import METHODES_LIAISON, LiaisonCompte
from app.models.parametre import Parametre
from app.models.session_admin import SessionAdmin
from app.models.type_document import TypeDocument
from app.models.type_document_avenant import TypeDocumentAvenant
from app.models.type_document_balise import TypeDocumentBalise
from app.models.type_document_template import TypeDocumentTemplate

__all__ = [
    "INDEX_ANALYSE_OUVERTE",
    "INDEX_DOSSIER_OUVERT",
    "METHODES_LIAISON",
    "NAMING_CONVENTION",
    "AnalysePhasage",
    "Balise",
    "Base",
    "CreatedAtMixin",
    "Document",
    "DossierSignature",
    "EmpreinteRequeteCarte",
    "Etude",
    "EtudeJson",
    "EvenementAudit",
    "Incoherence",
    "JSONBType",
    "JetonDepot",
    "JetonLiage",
    "LiaisonCompte",
    "Parametre",
    "SessionAdmin",
    "TimestampMixin",
    "TypeDocument",
    "TypeDocumentAvenant",
    "TypeDocumentBalise",
    "TypeDocumentTemplate",
    "bigint_pk",
    "check_in",
]
