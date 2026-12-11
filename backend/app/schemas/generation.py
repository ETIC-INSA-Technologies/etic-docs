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

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core import libelles
from app.schemas.common import SORTIE_COMPLETE
from app.schemas.corrections import (
    CorrectionsIn,
    DemandeElementsClientOut,
    DemandeLivrablesOut,
    DemandePhasesOut,
    DescriptionCc,
    ObjectifCc,
)
from app.schemas.document import DocumentGestionOut, StatutDocument, TypeAvenantOut
from app.schemas.etude import (
    DocumentCarteIn,
    IdentifiantTransaction,
    IncoherencePrevue,
    TransactionHubSpotIn,
)
from app.schemas.etude_json.v7 import PourcentageAcompte, TypeClient
from app.schemas.extraction_convention_cadre import NOMBRE_MAX_OBJECTIFS
from app.schemas.incoherence import DestinationOut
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
    #: L'onglet de la carte où elle se corrige, et le libellé du bouton qui y mène ; `null`
    #: quand elle se corrige dans la fenêtre même ou hors de l'étude (HubSpot, annuaire).
    destination: DestinationOut | None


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
    ne régénère pas celui de Paul. L'accord qu'exige un document envoyé ou signé, et l'avenant
    suggéré à sa place, sont une demande de l'aperçu (`DemandeConfirmationOut`).
    """

    model_config = SORTIE_COMPLETE

    document: DocumentConcerneOut
    issue: IssueRegeneration
    #: Phrase déjà rédigée : ce qui va arriver, et la suggestion d'avenant s'il y en a une.
    message: str


# --- Demandes de la fenêtre (§5.7) ----------------------------------------------------------
#
# Ce que la fenêtre de génération demande, **décidé par le serveur** d'après la nature, la
# cible et les balises du type (`services/generation/demandes.py`) : l'admin et la carte
# rendent chaque demande selon sa `sorte`, sans rien décider. Une désignation se répond dans la
# requête de l'aperçu et de la génération (`hubspot_contact_id`, `livrable_id`), la
# confirmation par `confirmation`. Une fenêtre qui écrit le JSON s'enregistre à part, avant
# la génération, par sa propre route qui rend l'aperçu recalculé (décision du 2026-10-19) :
# le type de client (`TypeClientGenerationIn`, `/generation/type-client`), la synthèse d'une
# convention cadre (`SyntheseCcGenerationIn`, `/generation/synthese-cc`), l'acompte
# (`AcompteGenerationIn`, `/generation/acompte`), les lignes de recette de l'échéancier
# (`RecettesGenerationIn`, `/generation/recettes`) et la correction des phases et des livrables
# (GEN-17, `schemas/corrections.py`, `CorrectionGenerationIn`).


class DemandeIntervenantOut(BaseModel):
    """Quel intervenant le document désigne (MET-16) : RM, RMAV, ou type libre de la famille
    `intervenant`."""

    model_config = SORTIE_COMPLETE

    sorte: Literal["intervenant"] = "intervenant"
    #: Intervenant retenu ; `null` tant qu'il reste à choisir — l'aperçu n'est alors pas allé
    #: plus loin, et `generation_possible` est faux.
    hubspot_contact_id: str | None = None
    #: Faux quand le document d'origine le fixe : un RMAV reprend l'intervenant de son RM.
    modifiable: bool
    #: Intervenants de l'étude (bloc Personnes du JSON) : identifiants de contact seuls, que
    #: l'écran nomme comme ailleurs (MET-18).
    options: list[str] = Field(default_factory=list)


class OptionSignataireOut(BaseModel):
    """Un contact qui porte le libellé « Signataire » : lu dans HubSpot pour l'aperçu, jamais
    conservé (MET-18)."""

    model_config = SORTIE_COMPLETE

    hubspot_contact_id: str
    nom_complet: str | None = None
    email: str | None = None


class DemandeSignataireOut(BaseModel):
    """Quel contact « Signataire » signe le document, quand plusieurs portent le libellé.
    Aucun n'est proposé par défaut ; la génération refuse tant qu'il n'est pas choisi."""

    model_config = SORTIE_COMPLETE

    sorte: Literal["signataire"] = "signataire"
    #: Contact retenu, tel que la requête l'a choisi ; `null` tant qu'il reste à choisir.
    signataire_contact_id: str | None = None
    #: Les contacts qui portent le libellé, dans l'ordre de HubSpot.
    options: list[OptionSignataireOut] = Field(default_factory=list)


class OptionLivrableOut(BaseModel):
    """Un livrable désignable (MET-20)."""

    model_config = SORTIE_COMPLETE

    id: str
    #: `L<n>`, sa position dans la liste des livrables du JSON.
    numero: str
    nom: str


class DemandeLivrableOut(BaseModel):
    """Quel livrable le document désigne (MET-20) : le PVFR."""

    model_config = SORTIE_COMPLETE

    sorte: Literal["livrable"] = "livrable"
    #: Livrable retenu ; `null` tant qu'il reste à choisir.
    livrable_id: str | None = None
    #: Les livrables du JSON qui portent un identifiant, dans leur ordre.
    options: list[OptionLivrableOut] = Field(default_factory=list)


class JehAcompteOut(BaseModel):
    """Des JEH d'un même prix que l'acompte facture (GEN-18)."""

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    nb_jeh: int
    #: Prix facturé du JEH, en euros.
    prix_jeh: float


class MontantsAcompteOut(BaseModel):
    """Acompte et solde du choix affiché, en euros (GEN-18) : ceux que le document imprimera.

    Base : le montant total hors taxe de l'étude, frais compris. L'acompte facture tous les
    frais, puis le nombre entier de JEH qui atteint le pourcentage demandé. Sans acompte, il
    vaut zéro et le solde porte le total. Les montants TTC (TVA à 20 %) sont indicatifs.
    """

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    total_ht: float
    acompte_ht: float
    solde_ht: float
    acompte_ttc: float
    solde_ttc: float
    #: Ce que l'acompte représente du total, au centième : 30.06 pour 30,06 %. 0 sans acompte.
    pourcentage_reel: float
    #: Frais de gestion et éco-participation, facturés en entier par l'acompte. 0 sans acompte.
    frais_ht: float
    #: Les JEH que l'acompte facture, par prix. Vide sans acompte.
    jeh: list[JehAcompteOut]


class DemandeAcompteOut(BaseModel):
    """Acompte de la PC, CE ou BC (GEN-18) : activé ou non, et le pourcentage **visé** du
    montant total hors taxe de l'étude, frais compris.

    Pré-remplie avec le dernier choix enregistré, sinon active au pourcentage par défaut des
    Paramètres. Elle **s'enregistre** par sa route (`/generation/acompte`, et `/carte/generation/
    acompte`), qui rend l'aperçu recalculé ; tant qu'elle ne l'est pas, une balise d'acompte du
    type est une donnée manquante.
    """

    model_config = SORTIE_COMPLETE

    sorte: Literal["acompte"] = "acompte"
    actif: bool
    #: Part visée du montant total hors taxe : 30 pour 30 %. Conservée même désactivée.
    pourcentage: float
    #: Vrai si ce choix est celui du JSON d'étude ; faux s'il n'est encore que proposé.
    enregistre: bool
    #: `null` quand le montant total de l'étude n'est pas connu, ou quand l'acompte, actif,
    #: n'a aucun JEH facturé à retenir.
    montants: MontantsAcompteOut | None = None
    #: La phrase à afficher à la place des montants d'un acompte actif qui n'en a pas ; `null`
    #: sinon.
    sans_montants: str | None = None


class DemandeTypeClientOut(BaseModel):
    """Le client est-il un particulier ou une entreprise (GEN-14) ? Demandée quand le template
    porte une condition sur le type de client.

    Pré-remplie avec le dernier choix enregistré, sinon `entreprise` si une entreprise est
    associée à la transaction, `particulier` sinon. Elle **s'enregistre** par sa route
    (`/generation/type-client`, et `/carte/generation/type-client`), qui rend l'aperçu
    recalculé ; non enregistrée, c'est la valeur affichée que la génération retient.
    """

    model_config = SORTIE_COMPLETE

    sorte: Literal["type_client"] = "type_client"
    type_client: TypeClient
    #: Vrai si ce choix est celui du JSON d'étude ; faux s'il n'est que déduit.
    enregistre: bool


class DemandeRecettesOut(BaseModel):
    """L'échéancier dessine-t-il les lignes de recette (GEN-13) ? Demandée quand le template
    porte un échéancier.

    Pré-remplie avec le dernier choix fait pour l'étude, sinon `true`. Elle **s'enregistre** par
    sa route (`/generation/recettes`, et `/carte/generation/recettes`), qui rend l'aperçu
    recalculé ; non enregistrée, c'est la valeur affichée que la génération retient. Sans
    recettes, la durée de l'étude s'arrête à la fin de la dernière phase.
    """

    model_config = SORTIE_COMPLETE

    sorte: Literal["recettes"] = "recettes"
    recettes: bool
    #: Vrai si ce choix est celui de l'étude ; faux s'il n'est que proposé.
    enregistre: bool


class DemandeSyntheseCcOut(BaseModel):
    """Description et objectifs d'une convention cadre (GEN-20), qui n'a pas de phasage :
    demandée quand l'étude est une CC et que le template retenu en imprime l'un ou l'autre.

    Pré-remplie avec la synthèse du JSON d'étude. Elle **s'enregistre** par sa route
    (`/generation/synthese-cc`, et `/carte/generation/synthese-cc`), qui rend l'aperçu
    recalculé ; tant qu'elle ne l'est pas, la génération manque de ces données (GEN-04).
    """

    model_config = SORTIE_COMPLETE

    sorte: Literal["synthese_cc"] = "synthese_cc"
    description: str | None
    #: Un objectif par élément, dans l'ordre : chacun devient une puce du document.
    objectifs: list[str]
    #: Vrai si le JSON d'étude porte déjà une description et des objectifs.
    enregistre: bool
    #: Consignes de rédaction, à afficher telles quelles au-dessus des champs.
    consignes: list[str] = Field(default_factory=lambda: list(libelles.CONSIGNES_SYNTHESE_CC))


class DemandeConfirmationOut(BaseModel):
    """Accord explicite avant de doubler un document envoyé ou signé (GEN-06) : la génération
    est refusée tant que `confirmation` ne l'accompagne pas. Le message est celui de
    `regeneration`."""

    model_config = SORTIE_COMPLETE

    sorte: Literal["confirmation"] = "confirmation"
    #: Le document conservé (`regeneration.document`), que l'avenant suggéré compléterait.
    document_id: int
    #: Type d'avenant suggéré plutôt qu'une nouvelle version : le premier, par code, des
    #: `types_avenant_possibles` du document — `CEAV` pour une CE, `RMAV` pour un RM. `null` si le
    #: document n'est pas **signé** (seul un signé reçoit un avenant) ou si aucun type d'avenant
    #: générable ne complète son type. Il se génère avec `document_parent_id` = `document_id`.
    avenant: TypeAvenantOut | None = None


class DemandeSansPhotoOut(BaseModel):
    """Accord explicite avant de générer sans la photo d'un membre (GEN-19) : le template
    attend sa photo, sa fiche ETIC Members n'en a pas. La génération est refusée tant que
    `sans_photo` ne l'accompagne pas ; confirmée, elle garde l'image du template."""

    model_config = SORTIE_COMPLETE

    sorte: Literal["sans_photo"] = "sans_photo"
    #: Une par photo absente : `libelle` nomme le membre, `message` dit où l'ajouter.
    photos: list[DonneeManquanteOut]


DemandeOut = Annotated[
    DemandeIntervenantOut
    | DemandeLivrableOut
    | DemandeSignataireOut
    | DemandeTypeClientOut
    | DemandeSyntheseCcOut
    | DemandeAcompteOut
    | DemandeRecettesOut
    | DemandePhasesOut
    | DemandeLivrablesOut
    | DemandeElementsClientOut
    | DemandeSansPhotoOut
    | DemandeConfirmationOut,
    Field(discriminator="sorte"),
]


class CibleGenerationOut(BaseModel):
    """Ce que l'aperçu a examiné : le type, ses désignations répondues — l'intervenant retenu,
    repris du document d'origine pour un RMAV —, et le document d'origine d'un avenant. Les
    clients la renvoient telle quelle, sans rien recalculer des demandes."""

    model_config = SORTIE_COMPLETE

    type_document_id: int
    hubspot_contact_id: str | None
    livrable_id: str | None
    signataire_contact_id: str | None
    document_parent_id: int | None


class ApercuGenerationOut(BaseModel):
    """Ce que la génération produirait, **sans rien créer** (GEN-04, GEN-06).

    C'est l'aperçu de HUB-08 et d'ADM-06, et le seul aller-retour dont l'écran a besoin avant
    de générer : il y lit ce que la fenêtre demande, ce qui manque et ce qui sera remplacé. Un
    taux de rétribution manquant y est une donnée manquante comme une autre : il se règle dans
    la fenêtre « Rétribution » de la carte (`schemas/retribution.py`, GEN-08), pas ici.

    Comme la simulation d'une édition du JSON (MET-17), l'aperçu **resynchronise** d'abord
    (MET-10) : ce qu'il annonce est ce que la génération ferait à l'instant, pas ce qu'elle
    aurait fait sur un JSON périmé.
    """

    model_config = SORTIE_COMPLETE

    etude_id: int
    #: La cible examinée, désignations répondues comprises : la génération, une revérification
    #: et l'enregistrement d'une fenêtre la renvoient telle quelle, complétée de la réponse à
    #: une désignation encore ouverte.
    cible: CibleGenerationOut
    type_document_id: int
    type_code: str
    #: Le code tel qu'un humain le lit (§15.29) : `CE AV` pour CEAV.
    type_code_affiche: str
    type_libelle: str
    famille: FamilleDocument
    famille_libelle: str
    #: Nom sous lequel le fichier sera déposé sur le Drive (INT-03). Aucun nom de personne :
    #: c'est le dossier de l'intervenant qui le porte, pas le fichier (MET-18, NFR-05).
    nom_fichier: str
    #: Ce que la fenêtre demande, dans l'ordre : désignations, type de client (GEN-14),
    #: acompte, corrections (GEN-17), puis confirmation.
    demandes: list[DemandeOut] = Field(default_factory=list)
    #: Vrai si rien ne manque, que chaque désignation est répondue et qu'aucune incohérence
    #: ouverte ne la refuse : la génération aboutirait (une confirmation pouvant rester due).
    generation_possible: bool
    #: Vrai si seules des données manquantes refusent la génération et que le demandeur
    #: (`eticdocs.manage`) peut la forcer (GEN-21) : `donnees_manquantes` est alors la liste
    #: des balises qui resteront en clair.
    generation_forcable: bool = False
    donnees_manquantes: list[DonneeManquanteOut] = Field(default_factory=list)
    #: Incohérences ouvertes qui refusent la génération et que l'aperçu tolère (MET-10, GEN-17) —
    #: un contenu incohérent : la fenêtre s'ouvre pour servir la correction qui le répare, et
    #: dit ici pourquoi la génération est refusée.
    incoherences_ouvertes: list[IncoherencePrevue] = Field(default_factory=list)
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
    #: Le code tel qu'un humain le lit (§15.29) : `CE AV` pour CEAV.
    code_affiche: str
    libelle: str
    #: Ce que les documents du type désignent en plus de l'étude (MET-04 amendée) : ce par quoi
    #: la carte range le type — comme document d'étude pour la cible `etude` (HUB-08), sous un
    #: intervenant pour la cible `intervenant` (HUB-09), avec les livrables pour la cible
    #: `livrable` (MET-20). La famille ne décide plus rien.
    cible: CibleDocument


# --- Entrées ----------------------------------------------------------------------------

_DESCRIPTION_PARENT = (
    "Document signé de l'étude que l'avenant complète. Obligatoire pour un type "
    "d'avenant — choisi parmi `types_avenant_possibles` du document —, refusé pour les autres. "
    "Un avenant qui désigne un intervenant reprend celui de ce document : "
    "`hubspot_contact_id` peut alors être omis."
)


class _EtudeAdminIn(BaseModel):
    """L'étude d'une demande de l'admin, désignée par son identifiant."""

    model_config = ConfigDict(extra="forbid")

    etude_id: int = Field(ge=1)


class _CibleIn(BaseModel):
    """La cible d'une génération, de son aperçu et de ses fenêtres : le type, et ce qu'il
    désigne. Déclarée une fois pour l'admin et la carte ; les routes la passent d'un bloc
    (`cible`)."""

    model_config = ConfigDict(extra="forbid")

    type_document_id: int = Field(ge=1)
    #: Intervenant du document (MET-16) : obligatoire pour un type qui a l'intervenant pour
    #: cible, refusé pour tout autre. L'aperçu le **demande** quand il manque.
    hubspot_contact_id: str | None = Field(default=None, max_length=128)
    #: Livrable du document (MET-20) : obligatoire pour un type qui a le livrable pour cible,
    #: refusé pour tout autre. L'aperçu le **demande** quand il manque.
    livrable_id: str | None = Field(default=None, max_length=64)
    #: Contact « Signataire » qui signe, quand plusieurs portent le libellé : l'aperçu le
    #: **demande** (`DemandeSignataireOut`), la génération le refuse s'il manque.
    signataire_contact_id: str | None = Field(default=None, max_length=128)
    document_parent_id: int | None = Field(default=None, ge=1, description=_DESCRIPTION_PARENT)

    @property
    def cible(self) -> dict[str, Any]:
        """Les champs de la cible, en arguments nommés des services de génération : tous ceux de
        `_CibleIn`, sans liste à tenir à jour."""
        return self.model_dump(include=set(_CibleIn.model_fields))


class GenerationIn(_CibleIn, _EtudeAdminIn):
    """Génération demandée depuis l'admin (ADM-06)."""


class GenerationConfirmeeIn(GenerationIn):
    """Génération, avec la confirmation qu'exige la régénération d'un document envoyé ou signé.

    `confirmation` ne sert **qu'**à ce cas (GEN-06) : le remplacement d'un brouillon généré
    n'en demande pas, et la poser sans qu'elle soit due ne change rien.

    `sans_photo` : l'accord de la demande `sans_photo` (GEN-19), générer en gardant l'image du
    template à la place des photos absentes. Posé sans être dû, il ne change rien.

    `forcer` : générer malgré les données manquantes, leurs balises laissées en clair (GEN-21,
    `eticdocs.manage` seul). Posé sans être dû, il ne change rien.
    """

    confirmation: bool = False
    sans_photo: bool = False
    forcer: bool = False


class AvertissementGenerationOut(BaseModel):
    """Ce qu'une génération aboutie signale sans refuser : le document est produit, mais une
    partie est à reprendre à la main — une diapositive dont le texte déborde de son cadre, même
    à la taille minimale (GEN-12). L'écran affiche `message` tel quel."""

    model_config = ConfigDict(from_attributes=True)

    #: Code machine stable : `texte_deborde`, `photo_non_posee`.
    code: str
    #: Phrase qui nomme ce qu'il faut reprendre (« Diapositive 7 (phase 3) : … »).
    message: str


class DocumentGenereOut(DocumentGestionOut):
    """Le document généré depuis l'admin, et les avertissements de sa composition — vides le
    plus souvent."""

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    avertissements: list[AvertissementGenerationOut] = []
    #: Génération forcée (GEN-21) : les données manquantes dont la balise est restée en clair.
    balises_non_remplacees: list[DonneeManquanteOut] = []


class ApercuGenerationCarteIn(_CibleIn, TransactionHubSpotIn):
    """Aperçu demandé depuis la carte : l'étude est désignée par sa transaction."""


class GenerationCarteIn(ApercuGenerationCarteIn):
    """Génération depuis la carte (HUB-08, HUB-09) : mêmes accords que `GenerationConfirmeeIn`."""

    confirmation: bool = False
    sans_photo: bool = False
    forcer: bool = False


_DESCRIPTION_POURCENTAGE_ACOMPTE = (
    "Part du montant total hors taxe de l'étude, frais compris (30 pour 30 %), de 1 à 99 "
    "inclus, au centième, que l'acompte soit actif ou non — la plage du bloc `acompte` du JSON "
    "d'étude et du pourcentage par défaut des Paramètres. Refus : `pourcentage_hors_plage`, "
    "`pourcentage_au_centieme`. Désactivé, le pourcentage est conservé pour être proposé de "
    "nouveau."
)


class ChoixAcompteIn(BaseModel):
    """Le choix d'acompte (GEN-18), commun à la fenêtre de génération et à l'onglet
    Trésorerie de la carte."""

    actif: bool
    pourcentage: PourcentageAcompte = Field(description=_DESCRIPTION_POURCENTAGE_ACOMPTE)


class ChoixTypeClientIn(BaseModel):
    """Le choix du type de client (GEN-14), commun à la fenêtre de génération et à l'onglet
    Trésorerie de la carte."""

    type_client: TypeClient


class AcompteGenerationIn(GenerationIn, ChoixAcompteIn):
    """Fenêtre d'acompte enregistrée depuis l'admin (GEN-18) : la cible de l'aperçu, et le choix.

    La cible (type, désignations, document d'origine) est celle de l'aperçu que la route rend
    recalculé ; le type doit être de ceux qui demandent l'acompte (PC, CE, BC).
    """


class AcompteGenerationCarteIn(ApercuGenerationCarteIn, ChoixAcompteIn):
    """Fenêtre d'acompte enregistrée depuis la carte (GEN-18)."""


class TypeClientGenerationIn(GenerationIn, ChoixTypeClientIn):
    """Type de client enregistré depuis l'admin (GEN-14) : la cible de l'aperçu, et le choix.

    La cible est celle de l'aperçu que la route rend recalculé ; le choix vaut pour l'étude,
    quel que soit le type de document.
    """


class TypeClientGenerationCarteIn(ApercuGenerationCarteIn, ChoixTypeClientIn):
    """Type de client enregistré depuis la carte (GEN-14)."""


class _ChoixRecettes(BaseModel):
    recettes: bool


class RecettesGenerationIn(GenerationIn, _ChoixRecettes):
    """Lignes de recette de l'échéancier enregistrées depuis l'admin (GEN-13) : la cible de
    l'aperçu, et le choix, qui vaut pour l'étude."""


class RecettesGenerationCarteIn(ApercuGenerationCarteIn, _ChoixRecettes):
    """Lignes de recette de l'échéancier enregistrées depuis la carte (GEN-13)."""


class AcompteCarteIn(TransactionHubSpotIn, ChoixAcompteIn):
    """Acompte enregistré depuis l'onglet Trésorerie de la carte (GEN-18) : il vaut pour
    l'étude, sans type de document."""


class TypeClientCarteIn(TransactionHubSpotIn, ChoixTypeClientIn):
    """Type de client enregistré depuis l'onglet Trésorerie de la carte (GEN-14)."""


class AcompteClientCarteOut(BaseModel):
    """L'acompte et le type de client de l'étude, tels que les fenêtres de la génération les
    proposent (GEN-18, GEN-14) : l'onglet Trésorerie de la carte les affiche et les règle."""

    model_config = SORTIE_COMPLETE

    acompte: DemandeAcompteOut
    type_client: DemandeTypeClientOut


#: Les objectifs d'une convention cadre (`ObjectifCc`, partagé avec la correction de l'aperçu de
#: son analyse) : au moins un, quinze au plus.
ObjectifsCc = Annotated[list[ObjectifCc], Field(min_length=1, max_length=NOMBRE_MAX_OBJECTIFS)]


class _ChoixSyntheseCc(BaseModel):
    description: DescriptionCc
    objectifs: ObjectifsCc


class SyntheseCcGenerationIn(_ChoixSyntheseCc, GenerationIn):
    """Synthèse d'une convention cadre enregistrée depuis l'admin (GEN-20) : la cible de
    l'aperçu, la description et les objectifs."""


class SyntheseCcGenerationCarteIn(_ChoixSyntheseCc, ApercuGenerationCarteIn):
    """Synthèse d'une convention cadre enregistrée depuis la carte (GEN-20)."""


class ExportPdfCarteIn(DocumentCarteIn):
    """Export PDF demandé depuis la carte (HUB-10) ; appartenance contrôlée (`DocumentCarteIn`)."""


# --- Correction des phases et des livrables (GEN-17) ------------------------------------
#
# La fenêtre de correction écrit le JSON d'étude : elle s'enregistre **avant** la génération,
# par sa route, qui rend l'aperçu recalculé. Les incohérences que la correction crée sont
# enregistrées avec elle et annoncées (MET-17) ; un contenu incohérent refuse ensuite la
# génération (MET-10), ce que l'aperçu recalculé dit déjà.


class CorrectionGenerationIn(CorrectionsIn):
    """Correction confirmée depuis l'admin : l'étude, le type dont la fenêtre est ouverte, et
    ce qui a changé. Les listes envoyées doivent être celles que le type fait corriger."""

    etude_id: int = Field(ge=1)
    type_document_id: int = Field(ge=1)
    #: Les désignations de l'aperçu, reprises par l'aperçu recalculé comme le document
    #: d'origine : l'intervenant (MET-16) et le livrable (MET-20) du document.
    hubspot_contact_id: str | None = Field(default=None, max_length=128)
    livrable_id: str | None = Field(default=None, max_length=64)
    #: Le signataire choisi dans l'aperçu, repris par l'aperçu recalculé.
    signataire_contact_id: str | None = Field(default=None, max_length=128)
    #: Le document d'origine de l'aperçu, pour un avenant qui fait corriger les listes (le BC
    #: d'un BC rectificatif) : contrôlé avant toute écriture, repris par l'aperçu recalculé.
    document_parent_id: int | None = Field(default=None, ge=1, description=_DESCRIPTION_PARENT)
    #: Accord donné après l'avertissement : sans lui, rien n'est écrit (`422`).
    confirmation: bool = False


class CorrectionGenerationCarteIn(CorrectionsIn):
    """Correction confirmée depuis la carte : l'étude est désignée par sa transaction."""

    hubspot_deal_id: IdentifiantTransaction
    type_document_id: int = Field(ge=1)
    hubspot_contact_id: str | None = Field(default=None, max_length=128)
    livrable_id: str | None = Field(default=None, max_length=64)
    signataire_contact_id: str | None = Field(default=None, max_length=128)
    document_parent_id: int | None = Field(default=None, ge=1, description=_DESCRIPTION_PARENT)
    confirmation: bool = False


class CorrectionGenerationOut(BaseModel):
    """Ce que rend l'enregistrement d'une correction (GEN-17) : l'aperçu recalculé, et les
    incohérences que l'écriture a créées."""

    model_config = SORTIE_COMPLETE

    apercu: ApercuGenerationOut
    #: Établies sur la transaction que la resynchronisation préalable vient de lire (MET-10) :
    #: HubSpot muet, la correction est refusée avant toute écriture, comme la génération.
    incoherences_creees: list[IncoherencePrevue] = Field(default_factory=list)
