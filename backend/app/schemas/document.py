"""Contrat public des documents (cahier §8.1, §8.2 — ADM-01, ADM-02, DATA-03)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, computed_field

from app.core import libelles
from app.core.libelles import libelle

StatutDocument = Literal["brouillon", "envoye", "signe"]

#: Clés de tri de l'explorateur (`?tri=`). Miroir de `services.documents.TRIS`. `etude_numero`
#: et `type_code` trient sur les libellés affichés, pas sur les clés techniques.
TriDocuments = Literal[
    "nom_fichier", "etude_numero", "type_code", "statut", "created_at", "updated_at"
]


class DocumentGestionOut(BaseModel):
    """Un document tel que le sert l'explorateur de l'admin (`eticdocs.manage`, DATA-03) —
    métadonnées seules, jamais de contenu (INT-04).

    Porte les statuts atteignables depuis le statut courant, pour que l'admin ne propose que
    des transitions admissibles **sans recopier** la machine à états : la table reste en un
    seul endroit (`services/statuts_document.py::TRANSITIONS`). Le serveur revérifie de toute
    façon chaque transition à l'écriture (409 `invalid_status_transition`). La carte HubSpot,
    qui ne change pas de statut, a son propre schéma (`schemas/carte.py::DocumentCarteOut`).
    """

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
    #: d'affichage pour l'explorateur.
    type_code: str | None = None

    #: Identifiant d'étude (MET-13, §5.1.1), dénormalisé comme `type_code`. Les membres
    #: identifient une étude par « 0421 », jamais par sa clé technique : sans ce champ,
    #: l'explorateur (ADM-01) afficherait `#42` ou imposerait une requête par ligne listée.
    etude_numero: str | None = None

    #: Intervenant désigné par le document (MET-16), par son identifiant de contact HubSpot —
    #: renseigné pour les seuls documents de la famille `intervenant`, nul pour les autres.
    #: **Jamais de nom** : l'explorateur affiche le nom en le lisant dans HubSpot, comme la
    #: liste des études (`GET /etudes/intervenants`), et ETIC Docs n'en persiste aucun
    #: (MET-18, NFR-05).
    hubspot_contact_id: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def statut_libelle(self) -> str:
        """Statut tel qu'il s'affiche (`core/libelles.py`)."""
        return libelle(libelles.STATUTS_DOCUMENT, self.statut)

    #: Statuts d'arrivée admissibles, triés ; vide pour un état final (`signe`).
    transitions_possibles: list[StatutDocument]


class DocumentStatutIn(BaseModel):
    """Changement de statut d'un document (DATA-03).

    Transitions contrôlées par `services/statuts_document.py` ; une transition non listée
    est rejetée avec `invalid_status_transition` (409).
    """

    model_config = ConfigDict(extra="forbid")

    statut: StatutDocument
