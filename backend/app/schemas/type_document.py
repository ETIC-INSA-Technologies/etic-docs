"""Contrat public du référentiel des types de documents (ADM-03).

`role_destinataire` est une **clé de rôle métier** (`client`, `intervenant`, `signataire`,
`payeur`) — jamais un nom interne HubSpot. La traduction vers les libellés d'association
HubSpot appartient exclusivement à `services/roles_hubspot.py` (MET-03, `DATABASE.md` §2).

Les balises ont leur propre contrat (`schemas/balise.py`) : elles se définissent une fois et se
rattachent aux types qui les emploient (§15.15).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
)
from pydantic_core import PydanticCustomError

from app.core import libelles
from app.core.constants import TYPES_CONTRAT
from app.core.libelles import libelle
from app.integrations.drive import lien_fichier
from app.schemas.common import SORTIE_COMPLETE
from app.schemas.etude import TypeContrat

#: Familles du référentiel (cahier §5.3, MET-04). Miroir de `core/constants.FAMILLES_DOCUMENT`,
#: lui-même miroir du `CHECK` de `types_document.famille`. La correspondance des deux listes
#: est figée par `tests/test_types_document.py`
#: (`test_met04_le_contrat_d_entree_admet_exactement_le_domaine_de_la_base`).
FamilleDocument = Literal["commercial", "contractuel", "intervenant", "tresorerie", "autre"]
RoleMetier = Literal["client", "intervenant", "signataire", "payeur"]
#: Ce qu'un document désigne en plus de son étude (`core/natures.CIBLE_*`, MET-04 amendée).
CibleDocument = Literal["etude", "intervenant", "livrable"]

#: Code d'un type libre, une fois mis en majuscules (ADM-03, §15.29) : 2 à 6 lettres ou
#: chiffres. Les types libres déjà créés gardent le leur : le code ne se modifie pas.
_MOTIF_CODE_LIBRE = re.compile(r"[A-Z0-9]{2,6}")

#: Espaces retirés avant contrôle : un identifiant blanc n'est pas un template, qu'il soit celui
#: du type ou celui d'un contrat (`types_document.template_pour`).
_TemplateDrive = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]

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
    l'identifiant à enregistrer, le format — Google Docs ou Google Slides — et le lien qui
    l'ouvre, déduit de l'identifiant. Aucune autre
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

    @computed_field  # type: ignore[prop-decorator]
    @property
    def lien_drive(self) -> str:
        """Lien d'ouverture du template, déduit de son identifiant : aucun appel Drive (INT-04)."""
        return lien_fichier(self.drive_file_id)


class DossierTemplatesOut(BaseModel):
    """Dossier `ETIC Docs/Templates`, où les membres déposent et retouchent les templates."""

    drive_file_id: str

    @computed_field  # type: ignore[prop-decorator]
    @property
    def lien_drive(self) -> str:
        """Lien d'ouverture du dossier, construit comme celui d'un template."""
        return lien_fichier(self.drive_file_id)


class TypeDocumentOut(BaseModel):
    """Type de document du référentiel configurable (MET-04, MET-05).

    Ses balises y sont désignées par leurs identifiants (`balises_ids`) : leur définition se lit
    dans le référentiel des balises (`GET /balises`), une fois pour tous les types. Un champ à
    valeur par défaut est toujours servi (`SORTIE_COMPLETE`) : l'écran n'a pas d'absence à
    distinguer de `null`.
    """

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    id: int
    code: str
    #: Le code tel qu'un humain le lit (§15.29) : `CE AV` pour CEAV ; tout autre code tel quel.
    code_affiche: str
    libelle: str
    famille: FamilleDocument
    #: Nature d'un **type de référence** (MET-04 amendée) — `null` pour un type libre. Elle fixe
    #: son code, sa famille et sa cible ; un type de référence ne se supprime pas.
    nature: str | None = None
    role_destinataire: RoleMetier
    template_drive_file_id: str | None = None
    #: Template propre à chaque type de contrat d'étude qui en a un (MET-04 amendée) : retenu à
    #: la génération pour une étude de ce type de contrat, à la place de `template_drive_file_id`.
    #: Modifiable par `PATCH` (`templates_contrat`).
    templates_contrat: dict[TypeContrat, str] = Field(default_factory=dict)
    archive: bool
    #: Le type peut recevoir des avenants (§15.15) — modifiable par `PUT …/{id}/avenants`.
    accepte_avenants: bool
    created_at: datetime
    updated_at: datetime
    #: Types que ce type **complète** (§5.3, §15.14) : non vide, c'est un type d'avenant — CEAV
    #: et CERU complètent CE ; RMAV et RMRU, RM. Modifiable par `PUT …/{id}/avenants`.
    types_parents_ids: list[int]
    #: Types d'avenant qui complètent ce type — l'inverse de `types_parents_ids`.
    types_avenant_ids: list[int]
    #: Balises que ce type emploie (§15.15) — modifiables par `PUT …/{id}/balises`.
    balises_ids: list[int]
    #: Type de référence (une nature) plutôt que type libre — lu sur le modèle.
    reference: bool
    #: Ce que les documents du type désignent en plus de l'étude : rien (`etude`), un
    #: intervenant ou un livrable — par sa nature, ou par sa famille pour un type libre. Lue sur
    #: le modèle (`TypeDocument.cible`), seul à appliquer la règle.
    cible: CibleDocument
    #: L'**autre document** (§15.59), hors de toute catégorie : il ne fait que s'importer, sous
    #: un nom saisi obligatoirement, et ne reçoit ni template ni lien d'avenant.
    hors_categorie: bool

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
        """La génération accepte ce type pour au moins une étude : non archivé, générable (pas
        une facture) et doté d'un template, le sien ou un par contrat
        (`types_document.est_proposable`) — l'écran n'a pas à recopier la règle."""
        # Import local : le service importe ce module (schémas d'entrée).
        from app.services.types_document import est_proposable

        return est_proposable(self)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def contrats_generables(self) -> list[TypeContrat]:
        """Types de contrat d'étude pour lesquels la génération accepte ce type : ceux que sa
        nature admet — son seul contrat pour une CE, une CC, un BC et leurs avenants (§15.36) —
        et dont un template s'applique, le sien pour ce contrat ou celui du type
        (`types_document.est_proposable`). Ce que l'écran de génération filtre, sans recopier
        la règle."""
        from app.services.types_document import est_proposable

        return [contrat for contrat in TYPES_CONTRAT if est_proposable(self, contrat)]


class AvenantsTypeIn(BaseModel):
    """Place d'un type parmi les avenants, réglée en une fois (§5.3, §15.14, §15.15).

    Trois cas, exclusifs : le type **reçoit des avenants** (`accepte_avenants`, et
    `types_avenant_ids` dit lesquels le complètent) ; il **est un avenant**
    (`types_parents_ids` non vide : les types qu'il complète, qui tous reçoivent des avenants) ;
    ou ni l'un ni l'autre. Un avenant qui a l'intervenant pour cible complète un type de même
    cible, et seulement lui.
    """

    model_config = ConfigDict(extra="forbid")

    accepte_avenants: bool = False
    types_parents_ids: list[int] = Field(default_factory=list, max_length=200)
    types_avenant_ids: list[int] = Field(default_factory=list, max_length=200)


class TypeDocumentCreationIn(BaseModel):
    """Création d'un **type libre** (ADM-03) : le code d'une nature est réservé à son type de
    référence, semé au démarrage (`409 code_reserve`, MET-04 amendée)."""

    model_config = ConfigDict(extra="forbid")

    #: 2 à 6 lettres ou chiffres, sans espace ni tiret (§15.29) : il entre tel quel dans les
    #: références (`3732/CR`) et les noms de fichier. Mis en majuscules à l'enregistrement.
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

    @field_validator("code")
    @classmethod
    def _format_du_code(cls, code: str) -> str:
        # Une erreur nommée plutôt qu'un `ValueError`, que Pydantic préfixe de « Value error, » :
        # l'admin affiche ce message tel quel sous le champ.
        if _MOTIF_CODE_LIBRE.fullmatch(code.strip().upper()) is None:
            raise PydanticCustomError(
                "code_invalide",
                "Le code compte de 2 à 6 caractères, lettres ou chiffres, sans espace ni tiret "
                "(par exemple « CR »).",
            )
        return code


class TypeDocumentMajIn(BaseModel):
    """Modification partielle d'un type de document (ADM-03).

    `code` est absent : le changer romprait les références des documents déjà classés.
    `archive=True` retire le type de la génération et de l'import sans l'effacer : c'est ce
    qui reste possible à un type que des documents utilisent (`DATABASE.md` §4.3). La place du
    type parmi les avenants se règle à part (`AvenantsTypeIn`), avec ses liens.

    Un champ absent n'est pas modifié ; seul `template_drive_file_id` admet `null` (détacher
    le template), et chaque entrée de `templates_contrat` (retirer ce template). `null` sur un
    autre champ est refusé en `422` : il ne veut rien dire, et la colonne ne l'accepte pas.

    La famille d'un type de référence ne se modifie pas (`409 famille_type_reference`).
    """

    model_config = ConfigDict(extra="forbid")

    libelle: str | None = Field(default=None, min_length=1, max_length=200)
    famille: FamilleDocument | None = None
    role_destinataire: RoleMetier | None = None
    template_drive_file_id: str | None = Field(
        default=None, min_length=1, max_length=128, description=_DESCRIPTION_TEMPLATE
    )
    templates_contrat: dict[TypeContrat, _TemplateDrive | None] | None = Field(
        default=None,
        description=(
            "Templates propres à un type de contrat d'étude, à modifier : pour chaque type de "
            "contrat cité, l'identifiant Drive du template à retenir pour une étude de ce type "
            "de contrat — vérifié comme `template_drive_file_id` —, ou `null` pour le retirer. "
            "Un type de contrat absent garde son template."
        ),
    )
    archive: bool | None = None

    @field_validator("libelle", "famille", "role_destinataire", "templates_contrat", "archive")
    @classmethod
    def _non_nul(cls, valeur: Any) -> Any:
        # Ne s'exécute que sur une valeur fournie : le défaut `None` veut dire « absent ».
        if valeur is None:
            raise ValueError("Ce champ ne peut pas être vidé : omettez-le pour le garder.")
        return valeur
