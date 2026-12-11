"""Contrat public du référentiel des balises (ADM-03, décision §15.15).

Une balise se définit **une fois** — clé, source, format — et se rattache aux types de
documents qui l'emploient (`PUT /types-document/{id}/balises`).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.core import libelles
from app.core.libelles import libelle
from app.services import resolution_balises

#: Formats de rendu d'une balise (GEN-02, cahier §8.3). Miroir de
#: `core/constants.FORMATS_BALISE`, lui-même miroir du `CHECK` de `balises.format`.
FormatBalise = Literal[
    "texte", "montant", "montant_court", "montant_lettres", "date", "liste", "siret"
]

#: Provenances d'une balise (`core/constants.PROVENANCES_BALISE`).
ProvenanceBalise = Literal[
    "transaction",
    "entreprise",
    "client",
    "signataire",
    "payeur",
    "intervenant",
    "etude",
    "phasage",
    "annuaire",
    "contacts_etic",
    "avenant",
    "livrable",
]

#: Provenances dont une balise peut lire une propriété du portail HubSpot.
ProvenanceHubSpot = Literal[
    "transaction", "entreprise", "client", "signataire", "payeur", "intervenant"
]

#: Longueur admise d'un titre (recopiée dans la migration 0050).
LONGUEUR_TITRE = 200

_DESCRIPTION_SOURCE = (
    "Donnée que la balise affiche : un chemin des données préparées par ETIC Docs, choisi dans "
    "« GET /balises/sources » (« dates.signature », « phases[1].titre »), ou une propriété du "
    "portail HubSpot, « hubspot.<provenance>.<nom interne> », choisie dans "
    "« GET /balises/proprietes-hubspot/{provenance} ». Une source qui ne désigne rien, une "
    "propriété inconnue du portail ou un format qu'elle n'admet pas est refusé (422)."
)


class BaliseIn(BaseModel):
    """Création ou modification d'une balise (remplacement intégral de sa définition)."""

    model_config = ConfigDict(extra="forbid")

    cle: str = Field(
        min_length=1,
        max_length=100,
        description="Clé telle qu'écrite dans le template, sans accolades : « date_signature » "
        "pour « {{date_signature}} ». Unique dans tout le référentiel.",
    )
    titre: str = Field(
        min_length=1,
        max_length=LONGUEUR_TITRE,
        description="Nom lisible de la balise (« Acompte - montant HT »).",
    )
    description: str | None = Field(
        default=None, max_length=1000, description="Explication facultative de la balise."
    )
    source: str = Field(min_length=1, max_length=200, description=_DESCRIPTION_SOURCE)
    format: FormatBalise = "texte"


class BaliseOut(BaseModel):
    """Une balise du référentiel, prête à afficher."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    cle: str
    titre: str
    description: str | None = None
    source: str = Field(description=_DESCRIPTION_SOURCE)
    format: FormatBalise
    #: Types de documents qui emploient la balise, triés par code.
    types_document_ids: list[int]
    created_at: datetime
    updated_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def format_libelle(self) -> str:
        return libelle(libelles.FORMATS_BALISE, self.format)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def provenance(self) -> ProvenanceBalise | None:
        """D'où vient l'information ; `null` pour une source que le code ne connaît plus."""
        return resolution_balises.provenance(self.source)  # type: ignore[return-value]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def source_libelle(self) -> str | None:
        """Libellé lisible de la donnée ; `null` pour une source que le code ne connaît plus."""
        return resolution_balises.libelle_source(self.source)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def propriete_hubspot(self) -> str | None:
        """Nom interne de la propriété du portail, si la source en désigne une."""
        designee = resolution_balises.propriete_designee(self.source)
        return None if designee is None else designee.nom

    @computed_field  # type: ignore[prop-decorator]
    @property
    def intervenant(self) -> bool:
        """Ne se remplit que sur un document intervenant (GEN-07)."""
        return resolution_balises.source_intervenant(self.source)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def avenant(self) -> bool:
        """Ne se remplit que sur un avenant : la donnée lit son document d'origine (§15.14)."""
        return resolution_balises.source_avenant(self.source)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def livrable(self) -> bool:
        """Ne se remplit que sur un document de livrable : la donnée lit le livrable désigné."""
        return resolution_balises.source_livrable(self.source)


class ProvenanceOut(BaseModel):
    """Une provenance proposée à la création d'une balise."""

    cle: ProvenanceBalise
    libelle: str
    #: La provenance désigne un objet HubSpot dont toute propriété du portail peut être lue.
    hubspot: bool


class SourceBaliseOut(BaseModel):
    """Une donnée préparée par ETIC Docs, proposable comme source d'une balise (ADM-03).

    Les chemins indexés (`phases[1].titre`) ne sont pas énumérés — la collection y figure une
    fois, `indexable`, et l'écran demande le rang.
    """

    chemin: str
    libelle: str
    provenance: ProvenanceBalise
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


class SourcesBalisesOut(BaseModel):
    """Ce qu'il faut pour configurer la source d'une balise : provenances et données préparées.

    Les formats admis par une propriété du portail sont `formats_propriete` ; celui qui
    convient à son type HubSpot est `ProprieteHubSpotOut.format_conseille`.
    """

    provenances: list[ProvenanceOut]
    sources: list[SourceBaliseOut]
    formats_propriete: list[FormatBalise]


class ProprieteHubSpotOut(BaseModel):
    """Une propriété du portail HubSpot, proposable comme source d'une balise (§15.15)."""

    #: Nom interne — celui que la source enregistre (`hubspot.<provenance>.<nom>`).
    nom: str
    #: Libellé tel que HubSpot l'affiche.
    libelle: str
    #: Groupe de propriétés HubSpot (« Informations sur le contact »…), pour ranger la liste.
    groupe: str | None = None
    #: Type HubSpot (`string`, `number`, `date`, `datetime`, `enumeration`, `bool`).
    type: str
    #: Format de rendu qui convient à ce type : `date` pour une date, `texte` sinon.
    format_conseille: FormatBalise
    #: Propriété à liste de choix : le document imprime le libellé de l'option choisie.
    liste_de_choix: bool


class CleTemplateOut(BaseModel):
    """Une balise écrite dans le template d'un type, confrontée au référentiel."""

    cle: str
    #: Balise du référentiel qui porte cette clé, `null` s'il n'y en a aucune.
    balise_id: int | None


class ConstatTemplateOut(BaseModel):
    """Ce qui manque ou est mal formé dans les marqueurs de rendu d'un template (GEN-09)."""

    #: Code machine stable (`bloc_non_ferme`, `condition_inconnue`, `zone_absente`…).
    code: str
    #: Phrase pour qui prépare le template : ce qui ne va pas, et où.
    message: str


class BalisesTemplateOut(BaseModel):
    """Balises écrites dans le template d'un type, dans l'ordre du texte. Ce que le type en
    emploie se lit sur `TypeDocumentOut.balises_ids` : l'écran confronte les deux.

    Seules les balises **ordinaires** y figurent : ni les balises de bloc (`{{#if …}}`), ni les
    balises d'élément d'une ligne modèle (`{{livrable.nom}}`), qui ne sont pas au référentiel."""

    cles: list[CleTemplateOut]
    #: Marqueurs de rendu mal formés ou incomplets ; vide pour un template sans rendu. Un
    #: template qui en porte s'associe, mais sa génération est refusée tant qu'ils restent.
    constats: list[ConstatTemplateOut] = []
    #: Directives de signature manquantes au template d'un type signable (SIG-03, code
    #: `signature_absente`) ; vide pour un type non signable. **Non bloquants** : la génération
    #: passe, seul l'envoi en signature est refusé.
    constats_signature: list[ConstatTemplateOut] = []


class BalisesTypeIn(BaseModel):
    """Balises qu'un type emploie, en remplacement intégral (§15.15)."""

    model_config = ConfigDict(extra="forbid")

    balise_ids: list[int] = Field(default_factory=list, max_length=1000)
