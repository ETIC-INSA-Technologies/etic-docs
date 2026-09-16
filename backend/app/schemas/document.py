"""Contrat public des documents (cahier §8.1, §8.2 — ADM-01, ADM-02, DATA-03)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

StatutDocument = Literal["brouillon", "envoye", "signe"]

#: Clés de tri de l'explorateur (`?tri=`). Miroir de `services.documents.TRIS`. `etude_numero`
#: et `type_code` trient sur les libellés affichés, pas sur les clés techniques.
TriDocuments = Literal[
    "nom_fichier", "etude_numero", "type_code", "statut", "created_at", "updated_at"
]


class DocumentOut(BaseModel):
    """Un document référencé — métadonnées seules, jamais de contenu (INT-04)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    etude_id: int
    type_document_id: int
    drive_file_id: str
    nom_fichier: str
    statut: StatutDocument
    created_at: datetime
    updated_at: datetime

    #: Lien d'ouverture du fichier sur le Drive partagé (HUB-01, ADM-01). Calculé par
    #: `services/documents.py::lien_drive`, pas stocké : `DATABASE.md` §4.5 ne prévoit
    #: aucune colonne de lien, et le déduire évite un appel Drive par ligne listée.
    lien_drive: str | None = None

    #: Code du type (`CE`, `FA`, …), résolu quand la relation est chargée — confort
    #: d'affichage pour l'explorateur et la carte.
    type_code: str | None = None

    #: Identifiant d'étude (MET-13, §5.1.1), dénormalisé comme `type_code`. Les membres
    #: identifient une étude par « 0421 », jamais par sa clé technique : sans ce champ,
    #: l'explorateur (ADM-01) afficherait `#42` ou imposerait une requête par ligne listée.
    etude_numero: str | None = None


class DocumentImportIn(BaseModel):
    """Métadonnées accompagnant l'import manuel d'un fichier (ADM-02, multipart).

    Le fichier lui-même arrive en `UploadFile`, hors de ce modèle.
    """

    model_config = ConfigDict(extra="forbid")

    etude_id: int = Field(ge=1)
    type_document_id: int = Field(ge=1)

    #: Statut à l'import. Absent, le serveur applique le paramètre applicatif
    #: `documents.statut_import_defaut` (ADM-04), dont le défaut est le statut initial de la
    #: machine à états. Le statut « métier » des documents importés reste ouvert (§15.3) :
    #: il est **paramétrable** plutôt que deviné, cf. `services/documents.py`.
    statut: StatutDocument | None = None


class DocumentStatutIn(BaseModel):
    """Changement de statut d'un document (DATA-03).

    Transitions contrôlées par `services/statuts_document.py` ; une transition non listée
    est rejetée avec `invalid_status_transition` (409).
    """

    model_config = ConfigDict(extra="forbid")

    statut: StatutDocument
