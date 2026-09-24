"""Contrat public du référentiel des types de documents et de leurs balises (ADM-03).

`role_destinataire` est une **clé de rôle métier** (`client`, `intervenant`, `signataire`,
`payeur`) — jamais un nom interne HubSpot. La traduction vers les libellés d'association
HubSpot appartient exclusivement à `services/roles_hubspot.py` (MET-03, `DATABASE.md` §2).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.core import libelles
from app.core.libelles import libelle

#: Familles du référentiel (cahier §5.3, MET-04). Miroir de `core/constants.FAMILLES_DOCUMENT`,
#: lui-même miroir du `CHECK` de `types_document.famille`. La correspondance des deux listes
#: est figée par `tests/test_types_document.py`
#: (`test_met04_le_contrat_d_entree_admet_exactement_le_domaine_de_la_base`).
FamilleDocument = Literal["commercial", "contractuel", "intervenant", "tresorerie", "autre"]
RoleMetier = Literal["client", "intervenant", "signataire", "payeur"]

_DESCRIPTION_TEMPLATE = (
    "Identifiant Drive d'un fichier du dossier « Templates » du Drive partagé « ETIC Docs », "
    "vérifié à l'écriture (422 s'il est introuvable, à la corbeille ou rangé ailleurs)."
)


class BaliseOut(BaseModel):
    """Définition d'une balise de template (Lot 1 : définition seule, §8.3)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    type_document_id: int
    cle: str
    description: str | None = None
    ordre: int
    created_at: datetime


class BaliseIn(BaseModel):
    """Balise soumise par l'admin. La sémantique d'exécution relève du Lot 2 (GEN-02)."""

    model_config = ConfigDict(extra="forbid")

    cle: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    ordre: int = Field(default=0, ge=0)


class BalisesRemplacementIn(BaseModel):
    """Remplacement intégral de la liste des balises d'un type (ADM-03).

    Remplacement plutôt que CRUD unitaire : l'admin édite une liste, et un remplacement
    atomique évite les états intermédiaires incohérents entre deux appels.
    """

    model_config = ConfigDict(extra="forbid")

    balises: list[BaliseIn] = Field(default_factory=list)


class TypeDocumentOut(BaseModel):
    """Type de document du référentiel configurable (MET-04, MET-05).

    Sans ses balises : l'éditeur les lit à part (`GET /types-document/{id}/balises`), et les
    embarquer ici les faisait charger à chaque liste des types pour n'être jamais lues.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    libelle: str
    famille: FamilleDocument
    role_destinataire: RoleMetier
    template_drive_file_id: str | None = None
    actif: bool
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def famille_libelle(self) -> str:
        """Famille telle qu'elle s'affiche (`core/libelles.py`)."""
        return libelle(libelles.FAMILLES_DOCUMENT, self.famille)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def role_destinataire_libelle(self) -> str:
        """Rôle métier tel qu'il s'affiche (`core/libelles.py`)."""
        return libelle(libelles.ROLES_METIER, self.role_destinataire)


class TypeDocumentCreationIn(BaseModel):
    """Création d'un type de document (ADM-03)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=20)
    libelle: str = Field(min_length=1, max_length=200)
    famille: FamilleDocument
    role_destinataire: RoleMetier
    template_drive_file_id: str | None = Field(
        default=None, max_length=128, description=_DESCRIPTION_TEMPLATE
    )


class TypeDocumentMajIn(BaseModel):
    """Modification partielle d'un type de document (ADM-03).

    `code` est absent : le changer romprait les références des documents déjà classés.
    `actif=False` est la **désactivation logique** — jamais de suppression d'un type
    référencé (`DATABASE.md` §4.3).
    """

    model_config = ConfigDict(extra="forbid")

    libelle: str | None = Field(default=None, min_length=1, max_length=200)
    famille: FamilleDocument | None = None
    role_destinataire: RoleMetier | None = None
    template_drive_file_id: str | None = Field(
        default=None, max_length=128, description=_DESCRIPTION_TEMPLATE
    )
    actif: bool | None = None
