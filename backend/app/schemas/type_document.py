"""Contrat public du référentiel des types de documents (ADM-03).

`role_destinataire` est une **clé de rôle métier** (`client`, `intervenant`, `signataire`,
`payeur`) — jamais un nom interne HubSpot. La traduction vers les libellés d'association
HubSpot appartient exclusivement à `services/roles_hubspot.py` (MET-03, `DATABASE.md` §2).

Les balises ont leur propre contrat (`schemas/balise.py`) : elles se définissent une fois et se
rattachent aux types qui les emploient (§15.15).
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

_DESCRIPTION_TEMPLATE = (
    "Identifiant Drive d'un template, choisi dans la liste servie par "
    "« GET /types-document/templates » — un Google Docs ou un Google Slides du dossier "
    "« Templates » du Drive partagé « ETIC Docs ». Vérifié à l'écriture (422 s'il est "
    "introuvable, à la corbeille, rangé ailleurs ou d'un format non remplissable). Nul pour "
    "n'associer aucun template : le type existe alors, mais rien ne s'en génère. La chaîne "
    "**vide** est refusée — elle contournerait la vérification Drive et laisserait un type "
    "que l'écran dit doté d'un template et que la génération refuse."
)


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


class TypeDocumentOut(BaseModel):
    """Type de document du référentiel configurable (MET-04, MET-05).

    Ses balises y sont désignées par leurs identifiants (`balises_ids`) : leur définition se lit
    dans le référentiel des balises (`GET /balises`), une fois pour tous les types.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    libelle: str
    famille: FamilleDocument
    role_destinataire: RoleMetier
    template_drive_file_id: str | None = None
    archive: bool
    #: Le type peut recevoir des avenants (§15.15) — modifiable par `PUT …/{id}/avenants`.
    accepte_avenants: bool
    created_at: datetime
    updated_at: datetime
    #: Types que ce type **complète** (§5.3, §15.14) : non vide, c'est un type d'avenant — AV
    #: complète CE, CC et BC ; ARM complète RM. Modifiable par `PUT …/{id}/avenants`.
    types_parents_ids: list[int]
    #: Types d'avenant qui complètent ce type — l'inverse de `types_parents_ids`.
    types_avenant_ids: list[int]
    #: Balises que ce type emploie (§15.15) — modifiables par `PUT …/{id}/balises`.
    balises_ids: list[int]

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


class AvenantsTypeIn(BaseModel):
    """Place d'un type parmi les avenants, réglée en une fois (§5.3, §15.14, §15.15).

    Trois cas, exclusifs : le type **reçoit des avenants** (`accepte_avenants`, et
    `types_avenant_ids` dit lesquels le complètent) ; il **est un avenant**
    (`types_parents_ids` non vide : les types qu'il complète, qui tous reçoivent des avenants) ;
    ou ni l'un ni l'autre. Un avenant de la famille `intervenant` complète un document de la même
    famille, et seulement lui.
    """

    model_config = ConfigDict(extra="forbid")

    accepte_avenants: bool = False
    types_parents_ids: list[int] = Field(default_factory=list, max_length=200)
    types_avenant_ids: list[int] = Field(default_factory=list, max_length=200)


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
    #: Le type pourra recevoir des avenants (§15.15) ; ceux qui le complèteront se règlent
    #: ensuite, par `PUT …/{id}/avenants`.
    accepte_avenants: bool = False
    #: Non vide : le type est un avenant de ces types, qui reçoivent des avenants — lié dès sa
    #: création, dans la même transaction (mêmes refus que `PUT …/{id}/avenants`).
    types_parents_ids: list[int] = Field(default_factory=list, max_length=200)


class TypeDocumentMajIn(BaseModel):
    """Modification partielle d'un type de document (ADM-03).

    `code` est absent : le changer romprait les références des documents déjà classés.
    `archive=True` retire le type de la génération et de l'import sans l'effacer : c'est ce
    qui reste possible à un type que des documents utilisent (`DATABASE.md` §4.3). La place du
    type parmi les avenants se règle à part (`AvenantsTypeIn`), avec ses liens.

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
