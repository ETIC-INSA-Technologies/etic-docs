"""Contrat public de la génération des documents — GEN-03 à GEN-07 (cahier §5.5).

Deux surfaces le consomment, avec les mêmes formes : l'admin (ADM-06) et la carte (HUB-08 à
HUB-10). Elles ne diffèrent que par la façon de désigner l'étude — clé technique pour l'admin,
identifiant de transaction pour la carte, qui ne connaît que HubSpot — et par ce qu'une écriture
rend : un document pour l'admin, le contexte complet pour la carte (`schemas/carte.py`).

Un principe traverse ce module, celui de `schemas/phasage.py` : **rien d'affichable n'est laissé
à l'écran à reconstituer**. Une donnée manquante arrive avec sa provenance et la phrase qui dit
où la corriger (GEN-04) ; une régénération arrive avec le document concerné, l'issue qui
l'attend et l'avenant suggéré (GEN-06). L'écran affiche, il ne décide pas. La rétribution des
intervenants (GEN-08) a son propre contrat, `schemas/retribution.py`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import SORTIE_COMPLETE
from app.schemas.document import StatutDocument, TypeAvenantOut
from app.schemas.etude import IdentifiantTransaction
from app.schemas.type_document import CibleDocument, FamilleDocument

#: Issue d'une régénération (GEN-06). `remplacement` : le brouillon généré cède sa place, son
#: fichier part à la corbeille du Drive. `confirmation` : le document envoyé ou signé est
#: conservé, et un nouveau document n'est créé qu'après confirmation explicite.
IssueRegeneration = Literal["remplacement", "confirmation"]


class DonneeManquanteOut(BaseModel):
    """Une donnée qu'une balise attendait et que le contexte ne porte pas (GEN-04).

    Servie telle que la résolution la rend (`services/resolution_balises.DonneeManquante`) :
    l'écran n'en reformule rien. `libelle` nomme la donnée, `origine_libelle` sa provenance,
    `message` dit **où la corriger** — propriété HubSpot, phasage technique, fenêtre de
    rétribution, annuaire ou configuration du type de document.

    `from_attributes` : la `DonneeManquante` de la résolution se valide directement, sans que
    ses champs soient recopiés à la main. C'est ce qui garantit l'exigence de GEN-04 — le refus
    de la génération porte **exactement** ce que porte l'aperçu, puisque les deux passent par
    cette seule conversion (`services/generation.py::donnee_manquante_out`).
    """

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    cle: str
    #: Chemin configuré pour la balise ; `null` quand la balise n'en a pas — elle est alors
    #: à configurer dans le référentiel des types (ADM-03).
    source: str | None = None
    libelle: str
    origine: str
    origine_libelle: str
    message: str


class DocumentConcerneOut(BaseModel):
    """Le document déjà présent qu'une régénération remplacerait ou doublerait (GEN-06)."""

    id: int
    nom_fichier: str
    statut: StatutDocument
    statut_libelle: str
    lien_drive: str


class RegenerationOut(BaseModel):
    """Ce que la génération ferait d'un document de même type déjà présent (GEN-06).

    Pour un document intervenant, « même type » vaut **à intervenant égal** : le RM de Jeanne
    ne régénère pas celui de Paul.
    """

    model_config = SORTIE_COMPLETE

    document: DocumentConcerneOut
    issue: IssueRegeneration
    #: Vrai pour un document `envoye` ou `signe` : la génération est refusée tant que
    #: `confirmation` ne l'accompagne pas.
    confirmation_requise: bool
    #: Type d'avenant suggéré par la confirmation (GEN-06) : le premier, par code, des
    #: `types_avenant_possibles` du document — `AV` pour une CE, `ARM` pour un RM. `null` si le
    #: document n'est pas **signé** (seul un signé reçoit un avenant) ou si aucun type d'avenant
    #: générable ne complète son type. Il se génère avec `document_parent_id` = `document.id`.
    avenant: TypeAvenantOut | None = None
    #: Phrase déjà rédigée : ce qui va arriver, et la suggestion d'avenant s'il y en a une.
    message: str


class ApercuGenerationOut(BaseModel):
    """Ce que la génération produirait, **sans rien créer** (GEN-04, GEN-06).

    C'est l'aperçu de HUB-08 et d'ADM-06, et le seul aller-retour dont l'écran a besoin avant
    de générer : il y lit ce qui manque et ce qui sera remplacé. Un taux de rétribution manquant
    y est une donnée manquante comme une autre : il se règle dans la fenêtre « Rétribution » de
    la carte (`schemas/retribution.py`, GEN-08), pas ici.

    Comme la simulation d'une édition du JSON (MET-17), l'aperçu **resynchronise** d'abord
    (MET-10) : ce qu'il annonce est ce que la génération ferait à l'instant, pas ce qu'elle
    aurait fait sur un JSON périmé.
    """

    model_config = SORTIE_COMPLETE

    etude_id: int
    type_document_id: int
    type_code: str
    type_libelle: str
    famille: FamilleDocument
    famille_libelle: str
    #: Intervenant du document (MET-16) ; `null` pour un document d'étude.
    hubspot_contact_id: str | None = None
    #: Nom sous lequel le fichier sera déposé sur le Drive (INT-03). Aucun nom de personne :
    #: c'est le dossier de l'intervenant qui le porte, pas le fichier (MET-18, NFR-05).
    nom_fichier: str
    #: Vrai si rien ne manque : la génération aboutirait (une confirmation pouvant rester due).
    generation_possible: bool
    donnees_manquantes: list[DonneeManquanteOut] = Field(default_factory=list)
    #: `null` si l'étude n'a pas encore de document de ce type (et de cet intervenant).
    regeneration: RegenerationOut | None = None
    #: Sources externes qui n'ont pas répondu, hors HubSpot — son indisponibilité refuse
    #: l'action (MET-10). Une donnée d'annuaire manquante s'explique par cette liste.
    sources_indisponibles: list[str] = Field(default_factory=list)


class TypeGenerableOut(BaseModel):
    """Un type de document que la carte peut générer : non archivé et doté d'un template (GEN-03).

    Servi avec le contexte de la carte (HUB-08, HUB-09) : le référentiel complet est réservé à
    `eticdocs.manage` (ADM-03), et un utilisateur `write` n'a aucun autre moyen de connaître la
    liste des types proposables.
    """

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    libelle: str
    #: Famille du type (§5.3) : elle classe le type à l'affichage.
    famille: FamilleDocument
    #: Ce que les documents du type désignent en plus de l'étude (MET-04 amendée) : ce par quoi
    #: la carte doit ranger le type — sous un intervenant pour la cible `intervenant` (HUB-09),
    #: comme document d'étude sinon (HUB-08).
    cible: CibleDocument


# --- Entrées ----------------------------------------------------------------------------

_DESCRIPTION_PARENT = (
    "Document signé de l'étude que l'avenant complète. Obligatoire pour un type "
    "d'avenant — choisi parmi `types_avenant_possibles` du document —, refusé pour les autres. "
    "Un avenant qui désigne un intervenant reprend celui de ce document : "
    "`hubspot_contact_id` peut alors être omis."
)


class GenerationIn(BaseModel):
    """Génération demandée depuis l'admin (ADM-06)."""

    model_config = ConfigDict(extra="forbid")

    etude_id: int = Field(ge=1)
    type_document_id: int = Field(ge=1)
    #: Intervenant du document (MET-16) : obligatoire pour un type qui a l'intervenant pour
    #: cible, refusé pour tout autre.
    hubspot_contact_id: str | None = Field(default=None, max_length=128)
    document_parent_id: int | None = Field(default=None, ge=1, description=_DESCRIPTION_PARENT)


class GenerationConfirmeeIn(GenerationIn):
    """Génération, avec la confirmation qu'exige la régénération d'un document envoyé ou signé.

    `confirmation` ne sert **qu'**à ce cas (GEN-06) : le remplacement d'un brouillon généré
    n'en demande pas, et la poser sans qu'elle soit due ne change rien.
    """

    confirmation: bool = False


class ApercuGenerationCarteIn(BaseModel):
    """Aperçu demandé depuis la carte : l'étude est désignée par sa transaction."""

    model_config = ConfigDict(extra="forbid")

    hubspot_deal_id: IdentifiantTransaction
    type_document_id: int = Field(ge=1)
    hubspot_contact_id: str | None = Field(default=None, max_length=128)
    document_parent_id: int | None = Field(default=None, ge=1, description=_DESCRIPTION_PARENT)


class GenerationCarteIn(ApercuGenerationCarteIn):
    """Génération depuis la carte (HUB-08, HUB-09)."""

    confirmation: bool = False


class ExportPdfCarteIn(BaseModel):
    """Export PDF demandé depuis la carte (HUB-10).

    La transaction accompagne le document : la carte d'une transaction n'agit que sur les
    documents de **son** étude, et c'est le serveur qui le vérifie.
    """

    model_config = ConfigDict(extra="forbid")

    hubspot_deal_id: IdentifiantTransaction
    document_id: int = Field(ge=1)
