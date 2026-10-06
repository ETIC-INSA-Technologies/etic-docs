"""Contrat public du référentiel des types de documents et de leurs balises (ADM-03).

`role_destinataire` est une **clé de rôle métier** (`client`, `intervenant`, `signataire`,
`payeur`) — jamais un nom interne HubSpot. La traduction vers les libellés d'association
HubSpot appartient exclusivement à `services/roles_hubspot.py` (MET-03, `DATABASE.md` §2).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator

from app.core import libelles
from app.core.libelles import libelle

#: Familles du référentiel (cahier §5.3, MET-04). Miroir de `core/constants.FAMILLES_DOCUMENT`,
#: lui-même miroir du `CHECK` de `types_document.famille`. La correspondance des deux listes
#: est figée par `tests/test_types_document.py`
#: (`test_met04_le_contrat_d_entree_admet_exactement_le_domaine_de_la_base`).
FamilleDocument = Literal["commercial", "contractuel", "intervenant", "tresorerie", "autre"]
RoleMetier = Literal["client", "intervenant", "signataire", "payeur"]

#: Formats de rendu d'une balise (GEN-02, cahier §8.3). Miroir de
#: `core/constants.FORMATS_BALISE`, lui-même miroir du `CHECK` de `balises.format`.
FormatBalise = Literal["texte", "montant", "date", "liste"]

_DESCRIPTION_SOURCE = (
    "Chemin de la donnée dans le contexte de l'étude ou de l'intervenant "
    "(« dates.signature », « phases[1].titre », « intervenant.nom »), choisi dans la liste "
    "servie par « GET /types-document/sources-balises ». Une source qui ne désigne aucune "
    "donnée, ou un format qu'elle n'admet pas, est refusé à l'enregistrement. Nulle tant que "
    "la balise n'est pas configurée : la génération refuse alors le document en la nommant."
)

_DESCRIPTION_TEMPLATE = (
    "Identifiant Drive d'un template, choisi dans la liste servie par "
    "« GET /types-document/templates » — un Google Docs ou un Google Slides du dossier "
    "« Templates » du Drive partagé « ETIC Docs ». Vérifié à l'écriture (422 s'il est "
    "introuvable, à la corbeille, rangé ailleurs ou d'un format non remplissable). Nul pour "
    "n'associer aucun template : le type existe alors, mais rien ne s'en génère. La chaîne "
    "**vide** est refusée — elle contournerait la vérification Drive et laisserait un type "
    "que l'écran dit doté d'un template et que la génération refuse."
)


class BaliseOut(BaseModel):
    """Définition d'une balise de template : sa clé, sa source et son format (§8.3, GEN-02)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    type_document_id: int
    cle: str
    description: str | None = None
    source: str | None = Field(default=None, description=_DESCRIPTION_SOURCE)
    format: FormatBalise
    ordre: int
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def format_libelle(self) -> str:
        """Format tel qu'il s'affiche (`core/libelles.py`)."""
        return libelle(libelles.FORMATS_BALISE, self.format)


class BaliseIn(BaseModel):
    """Balise soumise par l'admin (ADM-03).

    `source` reste optionnelle : une balise peut être déclarée avant qu'on sache quelle donnée
    elle porte, et c'est l'état de toutes celles créées avant le Lot 2. Une balise sans source
    n'est pas pour autant remplie au hasard — la génération refuse le document en la nommant
    (GEN-04). Une source **présente** est en revanche vérifiée à l'enregistrement, avec son
    format : c'est trop tard à la génération, le template est déjà copié sur le Drive.
    """

    model_config = ConfigDict(extra="forbid")

    cle: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    source: str | None = Field(default=None, max_length=200, description=_DESCRIPTION_SOURCE)
    format: FormatBalise = "texte"
    ordre: int = Field(default=0, ge=0)


class SourceBaliseOut(BaseModel):
    """Une source proposable dans l'éditeur des balises d'un type (ADM-03, GEN-02).

    C'est ce que l'écran affiche en liste déroulante : le chemin à enregistrer, le libellé
    lisible de la donnée, sa provenance et les formats qu'elle admet. Les chemins indexés
    (`phases[1].titre`) ne sont pas énumérés — la collection y figure une fois, `indexable`,
    et l'écran demande le rang.
    """

    chemin: str
    libelle: str
    origine: str
    origine_libelle: str
    format_defaut: FormatBalise
    formats_admis: list[FormatBalise]
    #: La donnée est une liste : son rendu occupe autant de lignes qu'il y a d'éléments.
    liste: bool
    #: La donnée n'existe que sur un document intervenant (GEN-07).
    intervenant: bool
    #: Un rang peut être précisé (`phases[1].titre`) pour désigner un élément.
    indexable: bool
    #: Formats admis par **un élément** de la source indexée (`phases[2].prix_phase` →
    #: `montant`) : la liste entière n'admet que `liste`, un élément jamais. Vide si la source
    #: n'est pas indexable.
    formats_admis_element: list[FormatBalise]
    #: Format par défaut d'un élément de la source indexée, `null` si elle n'est pas indexable.
    format_defaut_element: FormatBalise | None


class TemplateDriveOut(BaseModel):
    """Un template proposable pour un type de document (ADM-03, §8.3).

    Ce que l'écran affiche pour choisir, et rien de plus : le nom tel qu'il est sur le Drive,
    l'identifiant à enregistrer, et le format — Google Docs ou Google Slides. Aucune autre
    métadonnée Drive ne sort d'ici (dossier parent, propriétaire, dates) : elle n'aiderait pas
    à choisir, et le moindre privilège vaut aussi pour ce qu'on expose (INT-05).

    La liste vient du **Drive**, qui en fait autorité : elle change dès qu'un membre dépose ou
    retire un template, sans qu'ETIC Docs l'apprenne autrement qu'en la relisant.
    """

    drive_file_id: str
    nom: str
    mime_type: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def type_libelle(self) -> str:
        """Format tel qu'il s'affiche : « Google Docs », « Google Slides »."""
        return libelle(libelles.TYPES_TEMPLATE, self.mime_type)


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
    archive: bool
    created_at: datetime
    updated_at: datetime
    #: Types que ce type **complète** (§5.3, §15.14) : non vide, c'est un type d'avenant — AV
    #: complète CE, CC et BC ; ARM complète RM. Modifiable par `PUT …/{id}/parents`.
    types_parents_ids: list[int] = Field(default_factory=list)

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

    @computed_field  # type: ignore[prop-decorator]
    @property
    def generable(self) -> bool:
        """La génération accepte ce type : non archivé, générable (pas une facture) et doté d'un
        template (`types_document.est_proposable`) — l'écran n'a pas à recopier la règle."""
        # Import local : le service importe ce module (schémas d'entrée).
        from app.services.types_document import est_proposable

        return est_proposable(self)


class TypesParentsIn(BaseModel):
    """Types qu'un type d'avenant complète, en remplacement intégral (§5.3, §15.14).

    Liste vide : le type n'est plus un avenant. Un avenant complète un document d'origine, jamais
    un autre avenant ; un avenant de la famille `intervenant` complète un document de la même
    famille, et seulement lui.
    """

    model_config = ConfigDict(extra="forbid")

    type_parent_ids: list[int] = Field(default_factory=list, max_length=50)


class TypeDocumentCreationIn(BaseModel):
    """Création d'un type de document (ADM-03)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=20)
    libelle: str = Field(min_length=1, max_length=200)
    famille: FamilleDocument
    role_destinataire: RoleMetier
    template_drive_file_id: str | None = Field(
        default=None, min_length=1, max_length=128, description=_DESCRIPTION_TEMPLATE
    )


class TypeDocumentMajIn(BaseModel):
    """Modification partielle d'un type de document (ADM-03).

    `code` est absent : le changer romprait les références des documents déjà classés.
    `archive=True` retire le type de la génération et de l'import sans l'effacer : c'est ce
    qui reste possible à un type que des documents utilisent (`DATABASE.md` §4.3).

    Un champ absent n'est pas modifié ; seul `template_drive_file_id` admet `null` (détacher
    le template). `null` sur un autre champ est refusé en `422` : il ne veut rien dire, et la
    colonne ne l'accepte pas.
    """

    model_config = ConfigDict(extra="forbid")

    libelle: str | None = Field(default=None, min_length=1, max_length=200)
    famille: FamilleDocument | None = None
    role_destinataire: RoleMetier | None = None
    template_drive_file_id: str | None = Field(
        default=None, min_length=1, max_length=128, description=_DESCRIPTION_TEMPLATE
    )
    archive: bool | None = None

    @field_validator("libelle", "famille", "role_destinataire", "archive")
    @classmethod
    def _non_nul(cls, valeur: Any) -> Any:
        # Ne s'exécute que sur une valeur fournie : le défaut `None` veut dire « absent ».
        if valeur is None:
            raise ValueError("Ce champ ne peut pas être vidé : omettez-le pour le garder.")
        return valeur
