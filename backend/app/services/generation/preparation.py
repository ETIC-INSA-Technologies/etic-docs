"""Préparation d'une génération : tout ce qui peut la refuser, **avant** la copie du template.

Contrôles en base (étude, type, intervenant, avenant, document déjà présent), lecture du
template et de ses balises, contexte d'étude (GEN-01) et de l'intervenant (GEN-07), propriétés
du portail que les balises désignent (§15.15), résolution des balises (GEN-02, GEN-04). Le
résultat, `Preparation`, est partagé par l'aperçu et l'écriture (`ecriture.generer`) : les deux
passent par les mêmes contrôles.

Rien n'est créé ici. Seule la resynchronisation du JSON d'étude (MET-10) est écrite, et validée
aussitôt (voir `preparer`).
"""

from __future__ import annotations

import asyncio
import dataclasses
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles, natures, references
from app.core.asynchrone import ensemble
from app.core.constants import (
    ORIGINE_DOCUMENT_GENERE,
    ORIGINE_DONNEE_CONFIGURATION,
    ORIGINE_DONNEE_HUBSPOT,
    PERMISSION_MANAGE,
)
from app.core.errors import (
    AppError,
    champ_refuse,
    conflict,
    external_service_unavailable,
    invalid_request,
)
from app.core.references import Designation
from app.integrations.base import SERVICE_HUBSPOT
from app.integrations.docs_slides import DocsSlidesClient, client_docs_slides_partage
from app.integrations.drive import (
    DriveClient,
    FichierDrive,
    client_drive_partage,
    nom_dossier_intervenant,
)
from app.integrations.hubspot import HubSpotClient
from app.models import Balise, Document, Etude, Incoherence, TypeDocument
from app.schemas.contexte import ContexteEtude, ContexteIntervenant
from app.schemas.etude_json import EtudeJsonV7
from app.schemas.generation import TypeGenerableOut
from app.services import (
    avenants,
    contexte_etude,
    documents,
    etudes,
    nommage,
    parametres,
    resolution_balises,
    statuts_document,
    synchronisation_action,
    types_document,
)
from app.services.etudes_json import Resynchronisation
from app.services.generation import demandes
from app.services.generation.demandes import Demande
from app.services.rendus.commun import GeometrieImpossibleError
from app.services.rendus.conditions import (
    DecisionBlocs,
    DonneeConditionManquanteError,
    cles_retirees,
    decider_analyse,
)
from app.services.rendus.elements import ElementManquantError
from app.services.rendus.executeur_docs import requetes_docs
from app.services.rendus.executeur_slides import ParametresEcheancier, requetes_slides
from app.services.rendus.marqueurs import AnalyseDocs, AnalysePresentation, CodeConstat, Constat
from app.services.resolution_balises import (
    ContactsEtic,
    ContexteAvenant,
    ContexteGeneration,
    ContexteLivrable,
    DonneeManquante,
    ElementsTolerants,
    ProprietesPortail,
    Resolution,
)

#: `details.raison` d'une génération demandée pour un type qu'ETIC Docs ne génère jamais :
#: une facture (famille trésorerie, §3.3).
RAISON_TYPE_NON_GENERABLE: Final[str] = "type_non_generable"
#: `details.raison` d'une génération demandée sous un type de contrat que la nature du type
#: exclut : une CC, un BC ou leurs avenants sur une étude CE, etc. (`natures.contrats_admis`).
RAISON_CONTRAT_INCOMPATIBLE: Final[str] = "contrat_incompatible"


# --------------------------------------------------------------------------------------
# Ce que la génération ferait — partagé par l'aperçu et l'écriture
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Regeneration:
    """Le document de même type déjà présent, et ce qui l'attend (GEN-06)."""

    document: Document
    #: `remplacement` (brouillon généré) | `confirmation` (envoyé ou signé).
    issue: str
    #: Type d'avenant que la confirmation suggère plutôt qu'une nouvelle version ; `None` sinon.
    avenant: TypeDocument | None
    message: str

    @property
    def confirmation_requise(self) -> bool:
        return self.issue == "confirmation"


@dataclass(frozen=True, slots=True)
class PhotoAPoser:
    """La photo d'un membre que le template attend (GEN-19)."""

    #: Identifiant ETIC Members : la photo se lit par lui, au moment où Google la demande.
    membre_id: str
    #: Qui c'est, pour un avertissement : « chef de projet », « président ».
    titulaire: str


@dataclass(frozen=True, slots=True)
class Preparation:
    """Tout ce qui précède la copie du template — aperçu et génération le partagent.

    Les deux passent par la même préparation, donc par les mêmes contrôles : l'aperçu ne peut
    pas annoncer une génération que l'écriture refuserait, ni l'inverse. C'est le principe de
    `projeter_phasage` (PHA-06), appliqué ici.
    """

    etude: Etude
    type_document: TypeDocument
    modele: EtudeJsonV7
    hubspot_contact_id: str | None
    contexte: ContexteEtude
    intervenant: ContexteIntervenant | None
    resolution: Resolution
    template: FichierDrive
    #: Clé → formes littérales sous lesquelles le template l'écrit, canonique comprise
    #: (`resolution_balises.formes_du_texte`). Le remplacement les vise toutes, et une forme
    #: de cette table qui n'a été remplacée nulle part refuse la génération.
    formes_template: dict[str, tuple[str, ...]]
    nom_fichier: str
    #: Nom du dossier Drive de l'intervenant (INT-03), calculé une fois à la préparation ;
    #: `None` pour un document d'étude, ou pour un intervenant sans nom — alors donnée
    #: manquante, et la génération est refusée avant la copie.
    nom_dossier: str | None
    regeneration: Regeneration | None
    #: Ce que l'échéancier d'un Slides lit hors des listes (GEN-13) : les durées de recette
    #: lues **une fois** avec les balises `livrable.*` (`ContexteGeneration`), et la date de
    #: signature du JSON d'étude. L'aperçu et la composition lisent les mêmes.
    echeancier: ParametresEcheancier
    #: Document d'origine d'un avenant (§15.14) ; `None` pour tout autre document.
    parent: Document | None = None
    #: Rang de l'avenant (AV1, AV2…) décidé à la préparation et porté par `nom_fichier`.
    rang_avenant: int | None = None
    #: Numéro d'intervenant d'un RM (§15.29), décidé à la préparation et porté par
    #: `nom_fichier` et par sa référence ; `None` pour tout autre document.
    numero_intervenant: int | None = None
    #: Ce que la fenêtre demande, dans l'ordre (`demandes.py`) : les désignations, toutes
    #: répondues ici, le type de client, l'acompte d'une PC, CE ou BC, les corrections, puis
    #: la confirmation si elle est due.
    demandes: tuple[Demande, ...] = ()
    #: Rendus du template, Docs ou Slides (GEN-09), lus avant la copie ; `None` sans rendu.
    rendus: AnalyseDocs | AnalysePresentation | None = None
    #: Livrable désigné par un document de livrable (MET-20), avec son numéro L<n> ; `None`
    #: pour tout autre document.
    livrable: ContexteLivrable | None = None
    #: Balises de photo résolues (GEN-19). Jamais remplacées dans le texte : la génération pose
    #: la photo à la place de l'image qui porte la clé dans son texte alternatif
    #: (`generation/photos.py`).
    photos: dict[str, PhotoAPoser] = dataclasses.field(default_factory=dict)
    #: Contact « Signataire » retenu : choisi dans la fenêtre, ou le seul qui porte le libellé ;
    #: `None` si le document n'en a pas besoin. Le document le garde pour l'envoi en signature.
    signataire_contact_id: str | None = None

    @property
    def livrable_id(self) -> str | None:
        return None if self.livrable is None else self.livrable.livrable.id

    @property
    def donnees_manquantes(self) -> tuple[DonneeManquante, ...]:
        return self.resolution.manquantes

    @property
    def generation_possible(self) -> bool:
        return self.resolution.complete

    @property
    def forcable(self) -> bool:
        """Des données manquent, et la génération peut les laisser en clair (`forcer`) : aucune
        n'est de celles sans lesquelles le document n'a pas où aller — le dossier Drive d'un
        intervenant sans nom (INT-03)."""
        return not self.resolution.complete and all(
            manquante.cle not in CLES_NON_FORCABLES for manquante in self.resolution.manquantes
        )

    @property
    def photos_absentes(self) -> tuple[DonneeManquante, ...]:
        """Photos que le template attend et que les fiches n'ont pas (GEN-19) : la génération
        demande `sans_photo`, puis garde l'image du template."""
        return self.resolution.photos_absentes


@dataclass(frozen=True, slots=True)
class Apercu:
    """Ce que sert l'aperçu (HUB-08, ADM-06) : la préparation complète, ou une préparation
    **arrêtée** à une désignation non répondue (`demandes.py`).

    Arrêtée, elle n'a rien lu hors de la base : ni template, ni contexte, ni document à
    régénérer — tout cela dépend de l'intervenant ou du livrable désigné. La génération, elle,
    ne s'arrête jamais là : elle refuse (MET-16, MET-20).
    """

    etude: Etude
    type_document: TypeDocument
    nom_fichier: str
    demandes: tuple[Demande, ...]
    #: `None` tant qu'une désignation reste à répondre.
    preparation: Preparation | None
    #: La cible examinée (`CibleGenerationOut`) : l'intervenant retenu — repris du document
    #: d'origine pour un RMAV —, le livrable désigné et le document d'origine d'un avenant.
    hubspot_contact_id: str | None = None
    livrable_id: str | None = None
    document_parent_id: int | None = None
    #: Le signataire choisi dans la fenêtre ; `None` tant qu'il n'est pas choisi, ou s'il n'est
    #: pas demandé.
    signataire_contact_id: str | None = None
    #: Incohérences ouvertes qui refusent la génération, tolérées par l'aperçu (MET-10, GEN-17).
    incoherences_ouvertes: tuple[Incoherence, ...] = ()
    #: Le demandeur détient `eticdocs.manage`, seul droit qui force une génération.
    droit_de_forcer: bool = False

    @property
    def generation_possible(self) -> bool:
        return (
            self.preparation is not None
            and self.preparation.generation_possible
            and not self.incoherences_ouvertes
        )

    @property
    def generation_forcable(self) -> bool:
        """Seules des données manquantes refusent la génération, le demandeur peut la forcer, et
        aucune de ces données n'est indispensable au dépôt (`Preparation.forcable`)."""
        return (
            self.droit_de_forcer
            and self.preparation is not None
            and self.preparation.forcable
            and not self.incoherences_ouvertes
            # Le signataire à choisir n'est pas une donnée qu'on laisse en clair.
            and all(
                demande.repondue
                for demande in self.demandes
                if isinstance(demande, demandes.DemandeSignataire)
            )
        )


def types_generables(db: Session, type_contrat: str) -> list[TypeGenerableOut]:
    """Types de documents que la génération accepte pour une étude de `type_contrat` : **non
    archivés, générables, admis sous ce contrat par leur nature (§15.36) et dotés d'un template
    qui s'applique** (GEN-03) — le leur pour ce type de contrat, ou celui du type (MET-04
    amendée) — et qui ne sont pas des types d'avenant.

    Un type d'avenant (§15.14) ne se génère que depuis le document signé qu'il complète : il
    est proposé sur ce document (`types_avenant_possibles`), pas dans le menu général, où la
    génération le refuserait faute de document d'origine.

    Servi avec le contexte de la carte (HUB-08, HUB-09) : le référentiel complet est réservé à
    `eticdocs.manage` (ADM-03), et un utilisateur `eticdocs.write` n'a aucun autre moyen de
    savoir quels types lui sont proposables. Les conditions sont celles que `verifier_type`
    oppose ensuite à la génération : proposer un type que la génération refuserait serait
    proposer un bouton qui échoue.
    """
    return [
        TypeGenerableOut.model_validate(type_document)
        for type_document in types_document.lister(db, archive=False)
        if types_document.est_proposable(type_document, type_contrat)
        and not types_document.est_type_avenant(type_document)
    ]


# --------------------------------------------------------------------------------------
# Contrôles en base
# --------------------------------------------------------------------------------------


def verifier_type(db: Session, type_document_id: int, type_contrat: str) -> TypeDocument:
    """Type non archivé, générable (§3.3, §5.3), admis sous `type_contrat` par sa nature
    (§15.36) et **doté d'un template** pour une étude de ce contrat (GEN-03, MET-04 amendée) —
    la règle de `types_document.est_proposable`, dont
    chaque condition manquée a ici son refus. Partagé par la génération et par les fenêtres qui
    écrivent le JSON avant elle (`correction`, `acompte`)."""
    type_document = types_document.obtenir(db, type_document_id)
    if types_document.est_proposable(type_document, type_contrat):
        return type_document
    if type_document.archive:
        raise invalid_request(
            "Ce type de document est archivé : choisissez-en un autre.",
            type_document_id=type_document_id,
            code=type_document.code,
        )
    if not types_document.est_generable(famille=type_document.famille, nature=type_document.nature):
        raise conflict(
            f"Le type « {type_document.code_affiche} » ne se génère pas : importez le document "
            "déposé sur le Drive.",
            raison=RAISON_TYPE_NON_GENERABLE,
            type_document_id=type_document_id,
            code=type_document.code,
        )
    if type_contrat not in (admis := natures.contrats_admis(type_document.nature)):
        # Refusé, le type n'admet que son propre contrat (`contrats_admis`).
        raise conflict(
            f"Le type « {type_document.code_affiche} » ne se génère que sur une étude "
            f"{admis[0]}, pas sur une étude {type_contrat}.",
            raison=RAISON_CONTRAT_INCOMPATIBLE,
            type_document_id=type_document_id,
            code=type_document.code,
            type_contrat=type_contrat,
        )
    types_document.refuser_sans_template(type_document, type_contrat)
    return type_document


def _est_brouillon_genere(document: Document) -> bool:
    """Un brouillon **qu'ETIC Docs a produit** : le seul qu'une régénération remplace (GEN-06).

    Les deux conditions comptent. Un brouillon **importé** est le fichier d'un membre : le
    mettre à la corbeille parce qu'on régénère son type serait détruire son travail. Un document
    généré mais déjà `envoye` ou `signe` est un engagement : il est conservé, et sa régénération
    exige une confirmation.
    """
    return (
        document.statut == statuts_document.STATUT_BROUILLON
        and document.origine == ORIGINE_DOCUMENT_GENERE
    )


def conditions_meme_cible(
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None,
    document_parent_id: int | None,
    livrable_id: str | None,
) -> tuple[ColumnElement[bool], ...]:
    """Les conditions (sur `Document`) de la **cible** d'une génération (GEN-06) : mêmes étude,
    type, intervenant, document d'origine et livrable. Partagées par la recherche du document à
    régénérer (`_document_de_meme_type`) et le refus d'une génération dont la cible est en
    cours de signature (`ecriture._refuser_si_signature_en_cours`)."""
    return (
        Document.etude_id == etude_id,
        Document.type_document_id == type_document_id,
        # `== None` est compilé en `IS NULL` par SQLAlchemy : un document d'étude, qui ne
        # désigne personne, se retrouve donc bien — un `= NULL` littéral n'aurait jamais
        # rien rendu, et aucune CE ne se serait jamais régénérée.
        Document.hubspot_contact_id == hubspot_contact_id,
        Document.document_parent_id == document_parent_id,
        Document.livrable_id == livrable_id,
    )


def _document_de_meme_type(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None,
    document_parent_id: int | None = None,
    livrable_id: str | None = None,
) -> Document | None:
    """Le document à régénérer : même étude, même type et, pour un intervenant, même personne —
    pour un document de livrable, même livrable (MET-20).

    Requête filtrée plutôt que parcours de `Etude.documents` : le filtre est exactement celui
    de GEN-06, et charger tous les documents d'une étude pour en garder un serait payer la
    liste entière à chaque génération.

    Priorité au **brouillon généré**, qui se remplace sans confirmation, avant un document
    envoyé ou signé, qui en exige une : une étude peut porter les deux — une CE signée et le
    brouillon de sa refonte —, et c'est bien le brouillon que la régénération reprend.
    Un brouillon **importé** n'est jamais candidat : ETIC Docs ne met pas à la corbeille le
    fichier qu'un membre a déposé (`origine`, `DATABASE.md` §4.5).

    À égalité, le plus récent : c'est celui que la carte et l'explorateur montrent en tête.

    Un **avenant** (§15.14) ne se compare qu'aux avenants du même document d'origine, et seul
    un brouillon généré l'attend : un avenant déjà envoyé ou signé n'appelle aucune
    confirmation — en refaire un, c'est faire le suivant (AV2 après AV1).
    """
    requete = (
        select(Document)
        .where(
            *conditions_meme_cible(
                etude_id=etude_id,
                type_document_id=type_document_id,
                hubspot_contact_id=hubspot_contact_id,
                document_parent_id=document_parent_id,
                livrable_id=livrable_id,
            )
        )
        # Les avenants que `_regeneration` suggère (`avenants.types_possibles`), templates par
        # contrat compris : lus ici, dans l'exécuteur, plutôt que paresseusement sur la boucle
        # d'événements de `preparer`.
        .options(
            selectinload(Document.type_document)
            .selectinload(TypeDocument.types_avenant)
            .selectinload(TypeDocument.templates_par_contrat)
        )
    )
    lignes = list(
        db.execute(requete.order_by(Document.created_at.desc(), Document.id.desc())).scalars()
    )
    brouillons = [ligne for ligne in lignes if _est_brouillon_genere(ligne)]
    if brouillons:
        return brouillons[0]
    if document_parent_id is not None:
        return None
    engages = [ligne for ligne in lignes if ligne.statut != statuts_document.STATUT_BROUILLON]
    return engages[0] if engages else None


def _regeneration(document: Document | None) -> Regeneration | None:
    """Ce qui attend un document de même type déjà présent (GEN-06)."""
    if document is None:
        return None
    if _est_brouillon_genere(document):
        return Regeneration(
            document=document,
            issue="remplacement",
            avenant=None,
            # Le brouillon remplacé est montré à côté, titre et fichier compris : le message ne
            # les redit pas, mais se lit seul.
            message="Le brouillon existant sera mis à la corbeille du Drive.",
        )

    # Suggestion tirée des liens du référentiel (§15.14) : les avenants et le rectificatif
    # générables sur ce document, qui ne le sont que s'il est signé — jamais une rupture, qui
    # met fin au contrat au lieu de le refaire.
    suggerables = [
        type_avenant
        for type_avenant in avenants.types_possibles(document)
        if natures.modification(type_avenant.nature) != natures.MODIFICATION_RUPTURE
    ]
    return Regeneration(
        document=document,
        issue="confirmation",
        avenant=suggerables[0] if suggerables else None,
        message=(
            "Ce document a déjà été "
            f"{libelles.libelle(libelles.STATUTS_DOCUMENT, document.statut).lower()}. "
            "Il sera conservé, et un nouveau document sera créé." + _suggestion(suggerables)
        ),
    )


def _suggestion(suggerables: Sequence[TypeDocument]) -> str:
    """« Un avenant (BC AV) ou un rectificatif (BC RE) est en général préférable… » : les
    codes tels que l'interface les affiche (`code_affiche`), un rectificatif nommé comme tel."""
    rectificatifs = [
        t.code_affiche
        for t in suggerables
        if natures.modification(t.nature) == natures.MODIFICATION_RECTIFICATIF
    ]
    avenants_ = [t.code_affiche for t in suggerables if t.code_affiche not in rectificatifs]
    voies = [
        f"{sorte} ({', '.join(codes)})"
        for sorte, codes in (("un avenant", avenants_), ("un rectificatif", rectificatifs))
        if codes
    ]
    if not voies:
        return ""
    phrase = " ou ".join(voies)
    return f" {phrase[0].upper()}{phrase[1:]} est en général préférable à une nouvelle version."


@dataclass(frozen=True, slots=True)
class _ControlesBase:
    """Ce que la base a à dire sur une génération, lu en une fois."""

    etude: Etude
    type_document: TypeDocument
    hubspot_contact_id: str | None
    balises: Sequence[Balise]
    existant: Document | None
    parent: Document | None
    #: Avenant à produire (§15.14) — son rang (`numero`, AV1, AV2…) et son document d'origine ;
    #: `None` hors avenant.
    avenant: ContexteAvenant | None
    #: Ce qui nomme le document à produire (§15.29) : sa référence et son nom de fichier.
    nomme: Designation
    #: Désignations du type, répondues (`demandes.designations`).
    designations: tuple[Demande, ...]
    #: Paramètres et dernier avenant signé que les balises lisent
    #: (`contexte_etude.lire_contexte_generation`).
    generation: ContexteGeneration
    #: Livrable désigné (MET-20) ; `None` hors document de livrable.
    livrable: ContexteLivrable | None = None
    #: Fenêtre d'acompte d'une PC, CE ou BC (`demandes.demande_acompte`, GEN-18).
    acompte: tuple[Demande, ...] = ()


@dataclass(frozen=True, slots=True)
class _Designation:
    """Le type et ce qu'il désigne, avant l'invariant de MET-16 — première moitié des
    contrôles, celle où l'aperçu peut s'arrêter."""

    etude: Etude
    type_document: TypeDocument
    parent: Document | None
    #: Intervenant fourni, ou repris du document d'origine (un RMAV, celui de son RM).
    contact: str | None
    livrable_id: str | None
    #: Les désignations telles que la requête les répond — avant tout contrôle.
    designations: tuple[Demande, ...]


def sans_blanc(valeur: str | None) -> str | None:
    """Une désignation reçue, sans blanc autour — `None` si elle est vide."""
    return (valeur or "").strip() or None


def _designation(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None,
    modele: EtudeJsonV7,
    document_parent_id: int | None,
    livrable_id: str | None,
) -> _Designation:
    """Étude, type non archivé doté d'un template, document d'origine d'un avenant (§15.14) —
    un RMAV reprend l'intervenant de son RM —, et les désignations que le type attend."""
    etude = etudes.obtenir(db, etude_id)
    type_document = verifier_type(db, type_document_id, etude.type_contrat)
    parent, contact = avenants.verifier_parent(
        db,
        etude=etude,
        type_document=type_document,
        document_parent_id=document_parent_id,
        hubspot_contact_id=hubspot_contact_id,
    )
    contact, livrable_id = sans_blanc(contact), sans_blanc(livrable_id)
    return _Designation(
        etude=etude,
        type_document=type_document,
        parent=parent,
        contact=contact,
        livrable_id=livrable_id,
        designations=demandes.designations(
            type_document,
            modele=modele,
            hubspot_contact_id=contact,
            intervenant_du_parent=parent is not None,
            livrable_id=livrable_id,
        ),
    )


def _suite_des_controles(
    db: Session, designation: _Designation, *, modele: EtudeJsonV7
) -> _ControlesBase:
    """Invariants du document intervenant (MET-16) et du document de livrable (MET-20), balises
    déclarées pour le type (GEN-02) et document de même type déjà présent (GEN-06)."""
    etude, type_document, parent = designation.etude, designation.type_document, designation.parent
    # Invariant de MET-16, partagé avec l'import : il refuse un intervenant manquant, étranger à
    # l'étude ou posé sur un type d'une autre cible.
    intervenant = documents.verifier_intervenant(
        db,
        etude=etude,
        type_document=type_document,
        hubspot_contact_id=designation.contact,
        modele=modele,
    )
    # Invariant de MET-20, partagé avec l'import : il refuse un livrable manquant, absent du JSON
    # d'étude ou posé sur un type d'une autre cible.
    livrable = documents.verifier_livrable(
        db,
        etude=etude,
        type_document=type_document,
        livrable_id=designation.livrable_id,
        modele=modele,
    )
    existant = _document_de_meme_type(
        db,
        etude_id=etude.id,
        type_document_id=type_document.id,
        hubspot_contact_id=intervenant,
        document_parent_id=None if parent is None else parent.id,
        livrable_id=None if livrable is None else livrable.livrable.id,
    )
    numero_intervenant, nomme = nommage.designation_a_produire(
        db,
        etude_id=etude.id,
        type_document=type_document,
        intervenant=intervenant,
        parent=parent,
        numero_livrable=None if livrable is None else livrable.numero,
        existant=existant,
    )
    # Les réglages de la génération, lus ensemble : contexte des balises et acompte proposé.
    reglages = parametres.valeurs(db, parametres.CLES_GENERATION)
    generation = dataclasses.replace(
        contexte_etude.lire_contexte_generation(db, etude, lus=reglages),
        reference_document=_reference(etude, nomme),
        numero_intervenant=numero_intervenant,
    )
    return _ControlesBase(
        etude=etude,
        type_document=type_document,
        hubspot_contact_id=intervenant,
        balises=types_document.balises_du_type(db, type_document),
        existant=existant,
        parent=parent,
        avenant=None if parent is None else _contexte_avenant(etude, parent, nomme),
        nomme=nomme,
        # Celles de la désignation : l'invariant de MET-16 rend l'intervenant qu'elle porte, ou
        # refuse.
        designations=designation.designations,
        livrable=livrable,
        acompte=demandes.demande_acompte(
            type_document,
            modele=modele,
            pourcentage_defaut=parametres.pourcentage_acompte_defaut(db, lus=reglages),
        )
        if type_document.demande_acompte
        else (),
        generation=generation,
    )


def _reference(etude: Etude, designation: Designation) -> str:
    return references.reference(designation, numero=etude.numero, type_contrat=etude.type_contrat)


def _contexte_avenant(etude: Etude, parent: Document, designation: Designation) -> ContexteAvenant:
    """Ce qu'un avenant lit de son document d'origine (§15.14) : son rang, le document complété
    et sa référence, et celle de l'avenant précédent de sa nature (§15.29) — aucune pour un
    premier avenant ni pour une rupture, unique."""
    numero = designation.rang or 1
    rupture = natures.modification(designation.nature) == natures.MODIFICATION_RUPTURE
    precedent = (
        None
        if numero == 1 or rupture
        else _reference(etude, dataclasses.replace(designation, rang=numero - 1))
    )
    return ContexteAvenant(
        numero=numero,
        code_origine=parent.type_document.code,
        type_origine=parent.type_document.libelle,
        fichier_origine=parent.nom_fichier,
        date_origine=parent.signe_le,
        reference_origine=_reference(etude, nommage.designation(parent)),
        reference_precedente=precedent,
    )


def _controles(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None,
    modele: EtudeJsonV7,
    document_parent_id: int | None,
    livrable_id: str | None,
    arreter_si_non_repondue: bool,
) -> _ControlesBase | _Designation:
    """Tout ce que la génération lit ou décide en base, en **une seule** étape.

    `modele` : le JSON d'étude que la resynchronisation vient d'écrire — l'invariant de MET-16
    y cherche l'intervenant sans relire la ligne.

    Étude, type non archivé doté d'un template, invariants du document intervenant (MET-16) et
    du document de livrable (MET-20), balises déclarées pour le type (GEN-02) et document de même
    type déjà présent (GEN-06) : des lectures qui ne dépendent que des identifiants reçus, donc
    un seul passage dans l'exécuteur. Ce paquet est asynchrone de bout en bout
    (`api/v1/generation.py`) : chaque accès synchrone laissé sur la boucle d'événements la
    bloquerait le temps d'un aller-retour PostgreSQL.

    L'ordre des refus est celui de `preparer` : l'étude, puis le type, puis le document
    d'origine, puis l'intervenant, puis le livrable. Les deux dernières lectures ne refusent
    rien — elles rendent ce que la suite interprète.

    `arreter_si_non_repondue` (l'aperçu) : une désignation non répondue arrête les contrôles,
    qui rendent la `_Designation` à demander au lieu de la refuser. La génération, elle, la
    refuse (MET-16, MET-20).
    """
    designation = _designation(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        hubspot_contact_id=hubspot_contact_id,
        modele=modele,
        document_parent_id=document_parent_id,
        livrable_id=livrable_id,
    )
    if arreter_si_non_repondue and not demandes.toutes_repondues(designation.designations):
        return designation
    return _suite_des_controles(db, designation, modele=modele)


# --------------------------------------------------------------------------------------
# Lectures externes
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Sources:
    """Ce que la préparation a lu hors de la base, avant la résolution : le template, et ce que
    `_lire_contexte` a lu pendant ce temps (`lu`)."""

    template: FichierDrive
    formes_template: dict[str, tuple[str, ...]]
    rendus: AnalyseDocs | AnalysePresentation | None
    lu: _Contexte


async def _lire_intervenant(
    base: _ControlesBase,
    modele: EtudeJsonV7,
    *,
    noms_portail: tuple[str, ...],
    hubspot: HubSpotClient,
) -> contexte_etude.IntervenantLu | None:
    """L'intervenant du document (GEN-07), s'il y en a un, et les propriétés du portail que les
    balises désignent sur son contact — une seule lecture groupée pour les deux."""
    if base.hubspot_contact_id is None:
        return None
    return await contexte_etude.agreger_intervenant(
        modele,
        hubspot_contact_id=base.hubspot_contact_id,
        hubspot=hubspot,
        noms_portail=noms_portail,
    )


@dataclass(frozen=True, slots=True)
class _Contexte:
    """Ce que la préparation lit dans HubSpot et l'annuaire, avant la résolution."""

    contexte: ContexteEtude
    intervenant: ContexteIntervenant | None
    portail: ProprietesPortail
    contacts_etic: ContactsEtic


async def _lire_contexte(
    db: Session,
    base: _ControlesBase,
    resynchronisation: Resynchronisation,
    *,
    hubspot: HubSpotClient,
) -> _Contexte:
    """Contexte d'étude et intervenant ensemble, puis propriétés du portail et contacts ETIC
    ensemble — qui dépendent des deux premiers. Les refus dans cet ordre : le contexte, la panne
    de HubSpot qu'il a relevée — le `502` normalisé —, l'intervenant, le portail, les contacts ;
    sans cet ordre, une panne de HubSpot sortirait en erreur brute de la lecture de
    l'intervenant, lue en même temps."""
    requises = resolution_balises.proprietes_requises(base.balises)
    noms_portail = contexte_etude.noms_portail_intervenant(requises)
    lu_contexte, lu_intervenant = await asyncio.gather(
        contexte_etude.agreger(
            db, etude_id=base.etude.id, hubspot=hubspot, resynchronisation=resynchronisation
        ),
        _lire_intervenant(
            base, resynchronisation.modele, noms_portail=noms_portail, hubspot=hubspot
        ),
        return_exceptions=True,
    )
    if isinstance(lu_contexte, BaseException):
        raise lu_contexte
    if SERVICE_HUBSPOT in lu_contexte.sources_indisponibles:
        raise external_service_unavailable(service=SERVICE_HUBSPOT)
    if isinstance(lu_intervenant, BaseException):
        raise lu_intervenant
    contexte, intervenant = lu_contexte, lu_intervenant
    portail, contacts_etic = await ensemble(
        contexte_etude.proprietes_portail(
            contexte,
            requises,
            hubspot_contact_id=base.hubspot_contact_id,
            hubspot=hubspot,
            contacts_lus=(
                {base.hubspot_contact_id: intervenant.portail}
                if intervenant is not None and noms_portail
                else None
            ),
        ),
        contexte_etude.lire_contacts_etic(
            contexte,
            resolution_balises.contacts_etic_requis(base.balises),
            hubspot=hubspot,
        ),
    )
    return _Contexte(
        contexte=contexte,
        intervenant=None if intervenant is None else intervenant.contexte,
        portail=portail,
        contacts_etic=contacts_etic,
    )


async def _lire_sources(
    db: Session,
    base: _ControlesBase,
    resynchronisation: Resynchronisation,
    *,
    hubspot: HubSpotClient,
    drive: DriveClient,
    docs_slides: DocsSlidesClient,
) -> _Sources:
    """Template, contexte d'étude (GEN-01), intervenant (GEN-07) et propriétés du portail
    (§15.15) — lectures **parallèles**.

    Le template est lu pendant tout le reste (`_lire_contexte`) : contexte et intervenant,
    indépendants — l'intervenant ne dépend que du JSON d'étude, déjà resynchronisé, et de son
    contact —, puis le portail et les contacts ETIC, qui en dépendent. L'échec du template est
    relevé en premier, le refus d'un template absent passant avant tout le reste.

    Le template est lu sur lui-même, pas sur sa copie : un refus ici ne laisse rien à
    nettoyer. C'est celui du type de contrat de l'étude s'il existe, sinon celui du type
    (MET-04 amendée) : le commercial n'a rien à choisir. Ses balises relevées
    (`types_document.lire_template`) donnent les **clés**, dans l'ordre du texte, que la
    résolution confronte au référentiel — un `{{…}}` que le type n'emploie pas est refusé par
    elle (GEN-04) —, et les **formes littérales**, canonique comprise, que le remplacement vise
    puis contrôle.

    HubSpot indisponible **après** la resynchronisation — il vient de répondre, il ne répond
    plus — sort en `502`, pas en liste de données manquantes : « le CRM est en panne » et « la
    donnée n'est pas renseignée » ne se corrigent pas au même endroit (NFR-06). L'annuaire,
    lui, reste dans `sources_indisponibles` : la résolution a déjà rédigé le message qui va
    avec, et une génération peut légitimement échouer sur un poste non pourvu.

    Après le contexte : les propriétés du portail que les balises désignent — lues seulement si
    l'une en désigne, sous leur nom du portail, jamais conservées (NFR-05, MET-18) —, qui
    dépendent du contexte (entreprise, contacts tenant un rôle). Celles de l'intervenant ont
    été lues avec lui, et ne sont pas relues. En parallèle, les contacts ETIC que les balises
    emploient (GEN-19) : propriétaire HubSpot puis membre de l'annuaire, lus seulement si une
    balise les désigne, jamais conservés.
    """
    (template, formes_template, rendus), lu = await ensemble(
        types_document.lire_template(
            base.type_document,
            type_contrat=base.etude.type_contrat,
            drive=drive,
            docs_slides=docs_slides,
        ),
        _lire_contexte(db, base, resynchronisation, hubspot=hubspot),
    )
    return _Sources(template=template, formes_template=formes_template, rendus=rendus, lu=lu)


# --------------------------------------------------------------------------------------
# Résolution
# --------------------------------------------------------------------------------------


#: Un intervenant sans prénom ni nom n'a pas de dossier Drive possible (INT-03, GEN-07) :
#: donnée manquante constatée **à la préparation**, donc annoncée par l'aperçu et refusée par
#: GEN-04 avant toute copie — jamais un refus au clic après un aperçu favorable.
_MANQUANTE_INTERVENANT_SANS_NOM: Final[DonneeManquante] = DonneeManquante(
    cle="intervenant.dossier",
    source=None,
    libelle="Nom de l'intervenant",
    origine=ORIGINE_DONNEE_HUBSPOT,
    message=documents.message_intervenant_sans_nom("de générer"),
)

#: Données manquantes qu'une génération forcée ne contourne pas : sans elles, le document n'a
#: pas de dossier où être déposé.
CLES_NON_FORCABLES: Final[frozenset[str]] = frozenset({_MANQUANTE_INTERVENANT_SANS_NOM.cle})


def _nom_dossier(intervenant: ContexteIntervenant) -> str | None:
    """Nom du dossier Drive de l'intervenant (INT-03), ou `None` s'il n'a ni prénom ni nom.

    Le nom vient du contexte déjà agrégé : rien n'en est journalisé (MET-18, NFR-05).
    """
    try:
        return nom_dossier_intervenant(intervenant.prenom, intervenant.nom)
    except ValueError:
        return None


async def _avec_les_photos(base: _ControlesBase, sources: _Sources) -> _Sources:
    """Les sources, les contacts ETIC complétés de `a_photo` pour les seuls membres dont le
    **template** porte la photo (GEN-19) — lu une fois le template relevé : un template sans
    photo n'interroge pas l'annuaire sur les photos, et n'exige pas son scope."""
    proprietaires = {
        resolution_balises.proprietaire_photo(balise.source or "")
        for balise in base.balises
        if resolution_balises.est_source_photo(balise.source)
        and balise.cle in sources.formes_template
    }
    if not proprietaires:
        return sources
    contacts = await contexte_etude.lire_photos(sources.lu.contacts_etic, proprietaires)
    return dataclasses.replace(sources, lu=dataclasses.replace(sources.lu, contacts_etic=contacts))


def _photos_dans_le_texte(
    base: _ControlesBase, formes_template: dict[str, tuple[str, ...]]
) -> tuple[DonneeManquante, ...]:
    """Une balise de photo écrite dans le **texte** du template, qu'elle y imprimerait en
    identifiant : elle se pose dans le texte alternatif d'une image (GEN-19)."""
    return tuple(
        DonneeManquante(
            cle=balise.cle,
            source=balise.source,
            libelle=f"Balise « {balise.cle} »",
            origine=ORIGINE_DONNEE_CONFIGURATION,
            message=(
                f"La balise « {balise.cle} » est une photo : écrivez-la dans le texte "
                "alternatif d'une image du template, pas dans son texte."
            ),
        )
        for balise in base.balises
        if resolution_balises.est_source_photo(balise.source) and formes_template.get(balise.cle)
    )


@dataclass(frozen=True, slots=True)
class _Signataire:
    """Le contact « Signataire » du document : retenu, et la demande s'il reste à choisir."""

    #: Choisi, ou le seul qui porte le libellé ; `None` sinon, ou si le document n'en a pas
    #: besoin.
    retenu: str | None
    demandes: tuple[Demande, ...]
    #: Le contexte d'étude, le rôle « Signataire » réduit au contact choisi.
    contexte: ContexteEtude


def _signataire_retenu(
    base: _ControlesBase,
    sources: _Sources,
    *,
    signataire_contact_id: str | None,
    exiger: bool,
) -> _Signataire:
    """Le signataire du document, quand plusieurs contacts portent le libellé « Signataire » :
    celui que la fenêtre a choisi, jamais un choix par défaut.

    À la génération (`exiger`), refus `422` sur `signataire_contact_id` : un contact choisi qui
    ne porte pas le libellé (`signataire_inconnu`), ou un choix qui manque
    (`signataire_obligatoire`) — y compris forcée : le document irait au mauvais contact.
    L'aperçu, lui, tient un tel choix pour non répondu, et redemande."""
    contexte = sources.lu.contexte
    candidats = resolution_balises.candidats_signataire(contexte.contacts)
    fourni = sans_blanc(signataire_contact_id)
    identifiants = [candidat.hubspot_contact_id for candidat in candidats]
    if fourni is not None and fourni not in identifiants:
        if exiger:
            raise champ_refuse(
                "signataire_contact_id",
                "Ce contact ne porte plus le libellé « Signataire » sur la transaction : "
                "choisissez de nouveau celui qui signe.",
                type_="signataire_inconnu",
            )
        fourni = None
    attendu = demandes.signataire_attendu(base.type_document, sources.formes_template, base.balises)
    if not attendu:
        return _Signataire(retenu=None, demandes=(), contexte=contexte)
    demande = demandes.demande_signataire(
        tuple(
            demandes.OptionSignataire(
                hubspot_contact_id=candidat.hubspot_contact_id,
                nom_complet=etudes.nom_contact(candidat.proprietes),
                email=sans_blanc(candidat.proprietes.get("email")),
            )
            for candidat in candidats
        ),
        signataire_contact_id=fourni,
    )
    if exiger and fourni is None and demande:
        raise champ_refuse(
            "signataire_contact_id",
            "Plusieurs contacts associés à la transaction portent le libellé « Signataire » : "
            + resolution_balises.CONSIGNE_CHOISIR_SIGNATAIRE,
            type_="signataire_obligatoire",
        )
    if fourni is not None:
        contexte = contexte.model_copy(
            update={"contacts": resolution_balises.avec_le_signataire(contexte.contacts, fourni)}
        )
    retenu = fourni or (identifiants[0] if len(identifiants) == 1 else None)
    return _Signataire(retenu=retenu, demandes=demande, contexte=contexte)


def _resoudre(base: _ControlesBase, sources: _Sources) -> tuple[Resolution, str | None]:
    """Résolution des balises (GEN-02) et dossier de l'intervenant : ce qui manque, et où le
    corriger (GEN-04) — un intervenant sans nom compris."""
    lu = sources.lu
    resolution = resolution_balises.resoudre(
        lu.contexte,
        base.balises,
        intervenant=lu.intervenant,
        avenant=base.avenant,
        portail=lu.portail,
        cles_template=list(sources.formes_template),
        livrable=base.livrable,
        contacts_etic=lu.contacts_etic,
        generation=base.generation,
    )
    resolution = resolution.avec_manquantes(*_photos_dans_le_texte(base, sources.formes_template))
    if lu.intervenant is None:
        return resolution, None
    nom_dossier = _nom_dossier(lu.intervenant)
    if nom_dossier is None:
        resolution = resolution.avec_manquantes(_MANQUANTE_INTERVENANT_SANS_NOM)
    return resolution, nom_dossier


def sans_les_balises_retirees(
    resolution: Resolution,
    rendus: AnalyseDocs | AnalysePresentation | None,
) -> Resolution:
    """La résolution, sans les données manquantes des balises que seuls des blocs retirés
    portent (GEN-04, GEN-14) — le SIRET d'un particulier dans une ligne réservée aux
    entreprises, et la donnée d'une condition posée dans un tel bloc, que la décision ne lit
    pas. Décidé **avant la copie**, dès l'aperçu : les conditions ne lisent que des données de
    l'étude, jamais la géométrie (`conditions.cles_retirees`).

    La décision est celle de la composition (`conditions.decider_analyse`, même fournisseur),
    en mode **tolérant** : une condition qui ne se décide pas — sa donnée est déjà manquante —
    garde son bloc, et n'empêche pas d'écarter ce que les autres retirent. Seule une liste
    illisible laisse la résolution telle quelle. Un bloc décidé pour chaque élément
    (`{{#if phase.livrables not empty}}`) n'écarte ce qu'il porte que s'il est retiré de chaque
    copie.
    """
    if rendus is None or not rendus.portees or resolution.complete or resolution.vue is None:
        return resolution
    try:
        _, decision = decider_analyse(
            rendus, resolution.fournisseur(), resolution.valeurs, tolerer_indecidables=True
        )
    except ElementManquantError:
        return resolution
    retirees = cles_retirees(rendus.portees, decision.retires_partout())
    gardees = tuple(m for m in resolution.manquantes if m.cle not in retirees)
    if len(gardees) == len(resolution.manquantes):
        return resolution
    return dataclasses.replace(resolution, manquantes=gardees)


def manquante_condition(erreur: DonneeConditionManquanteError) -> DonneeManquante:
    """Donnée qu'une condition de bloc interroge et qui n'a pas de valeur (GEN-14, GEN-04)."""
    return DonneeManquante(
        cle=erreur.cible,
        source=None,
        libelle=f"Condition sur « {erreur.cible} »",
        origine=ORIGINE_DONNEE_CONFIGURATION,
        message=(
            f"Un bloc du template dépend de « {erreur.cible} », qui n'a pas de valeur : "
            "renseignez-la, ou retirez la condition du template."
        ),
    )


def refus_zone_trop_petite(
    type_document: TypeDocument, erreur: GeometrieImpossibleError
) -> AppError:
    """`409 template_mal_forme` : l'étude ne tient pas dans la zone de l'échéancier, même au
    mois (GEN-13) — le template ne laisse pas la place de cette étude-ci, ce que son contrôle
    ne pouvait pas savoir."""
    constat = Constat(CodeConstat.ZONE_TROP_PETITE, str(erreur))
    return types_document.refus_template_mal_forme(type_document, [constat])


def parametres_echeancier(
    generation: ContexteGeneration, modele: EtudeJsonV7
) -> ParametresEcheancier:
    """Ce que l'échéancier lit hors des listes (GEN-13) : les durées de recette réglées
    (ADM-04), lues une fois avec les balises (`contexte_etude.lire_contexte_generation`), la
    date de signature du JSON d'étude, origine des semaines, et les recettes retenues."""
    return ParametresEcheancier(
        duree_recette_intermediaire=generation.duree_recette_intermediaire_semaines,
        duree_recette_finale=generation.duree_recette_finale_semaines,
        date_signature=modele.dates.signature,
        avec_recettes=generation.recettes_echeancier,
    )


def composer_a_blanc(
    type_document: TypeDocument,
    resolution: Resolution,
    rendus: AnalyseDocs | AnalysePresentation | None,
    echeancier: ParametresEcheancier,
) -> Resolution:
    """La composition rejouée **à blanc** sur le template, avant la copie (GEN-04, HUB-08).

    Les requêtes de la composition (`requetes_docs`, `requetes_slides`) sont pures : elles
    lisent les éléments des listes — phases, livrables, éléments client, intervenants, phases de
    l'intervenant — tels que les lignes modèles, les diapositives répétées, les grilles et
    l'échéancier les emploieront, et décident les blocs comme la copie les décidera. Ce
    qu'elles refusent devient une donnée manquante de la préparation : l'aperçu l'annonce, et
    la génération refuse **sans créer de fichier** — un livrable sans utilisation, une liste
    obligatoire vide, une semaine de phase manquante. Une étude trop longue pour la zone de son
    échéancier refuse le template (`409 template_mal_forme`), avant la copie elle aussi.

    Sur une résolution complète, rejouée stricte, pour savoir s'il faut refuser. Dès qu'une donnée
    manque, rejouée **tolérante** (`relever_a_blanc`) : tout ce que la composition laisserait en
    clair s'ajoute à la liste, qui est alors celle d'une génération forcée. La composition de la
    copie reste le garde-fou, sur le même fournisseur et les mêmes valeurs.
    """
    if rendus is None or resolution.vue is None:
        return resolution
    if not resolution.complete:
        return relever_a_blanc(resolution, rendus, echeancier)
    fournisseur = resolution.fournisseur()
    try:
        if isinstance(rendus, AnalysePresentation):
            requetes_slides(rendus, fournisseur, resolution.valeurs, echeancier)
        else:
            requetes_docs(rendus, fournisseur, resolution.valeurs)
    except ElementManquantError as erreur:
        # `manquante` est une `DonneeManquante` de la résolution (`rendus/elements.py`).
        manquante: Any = erreur.manquante
    except DonneeConditionManquanteError as erreur:
        manquante = manquante_condition(erreur)
    except GeometrieImpossibleError as erreur:
        raise refus_zone_trop_petite(type_document, erreur) from erreur
    else:
        return resolution
    # Le refus est acquis : la liste dit tout ce qui manque, pas la seule première donnée. Celle
    # qui a refusé y reste toujours, même si la composition tolérante ne l'a pas relevée.
    relevee = relever_a_blanc(resolution, rendus, echeancier)
    if (manquante.cle, manquante.source) in {(m.cle, m.source) for m in relevee.manquantes}:
        return relevee
    return relevee.avec_manquantes(manquante)


def manquantes_composees(
    resolution: Resolution, fournisseur: ElementsTolerants, decision: DecisionBlocs | None
) -> tuple[DonneeManquante, ...]:
    """Ce qu'une composition tolérante a relevé et que la résolution ne disait pas déjà : les
    éléments de liste, puis les conditions qui ne se décident pas (une donnée déjà manquante
    n'est pas répétée)."""
    connues = {(m.cle, m.source) for m in resolution.manquantes}
    cles = {m.cle for m in resolution.manquantes}
    nouvelles = [m for cle, m in fournisseur.manquantes.items() if cle not in connues]
    if decision is not None:
        nouvelles += [
            manquante_condition(DonneeConditionManquanteError(cible))
            for cible in decision.indecidables
            if cible not in cles
        ]
    return tuple(nouvelles)


def relever_a_blanc(
    resolution: Resolution,
    rendus: AnalyseDocs | AnalysePresentation,
    echeancier: ParametresEcheancier,
) -> Resolution:
    """La composition rejouée à blanc **en tolérant** (`ElementsTolerants`) : la résolution,
    complétée de tout ce que la composition laisserait en clair — la liste entière d'une
    génération forcée, et non plus la première donnée manquante.

    Une géométrie impossible n'y est pas un refus : la liste est déjà un refus ; la composition
    de la copie, si la génération est forcée, refusera le template comme d'habitude.
    """
    fournisseur = resolution.fournisseur_tolerant()
    try:
        _, decision = decider_analyse(
            rendus, fournisseur, resolution.valeurs, tolerer_indecidables=True
        )
        if isinstance(rendus, AnalysePresentation):
            requetes_slides(rendus, fournisseur, resolution.valeurs, echeancier)
        else:
            requetes_docs(rendus, fournisseur, resolution.valeurs)
    except (ElementManquantError, GeometrieImpossibleError):
        # Un garde-fou des exécuteurs (livrable rattaché à une phase absente), ou une étude
        # trop longue pour son échéancier : ce qui a été relevé jusque-là suffit à l'aperçu.
        decision = None
    return resolution.avec_manquantes(*manquantes_composees(resolution, fournisseur, decision))


# --------------------------------------------------------------------------------------
# Préparation
# --------------------------------------------------------------------------------------


async def _resynchroniser(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient,
    request: Any,
    action: str = synchronisation_action.ACTION_GENERATION,
) -> Resynchronisation:
    """Resynchronisation du JSON d'étude ou refus de l'action (MET-10), **validée aussitôt**.

    Son JSON rafraîchi et son entrée d'audit (MET-09) survivent ainsi à n'importe quel refus ou
    panne qui suit — dans la préparation comme après la copie —, une seule règle, comme
    `synchronisation_action._refuser_si_incoherente`. La génération, elle, n'a encore rien
    écrit. `action` : la génération, ou l'aperçu, qui tolère un contenu incohérent seul.
    """
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=action,
        principal=principal,
        hubspot=hubspot,
        request=request,
    )
    await run_in_threadpool(db.commit)
    return resynchronisation


async def preparer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None,
    principal: Principal,
    document_parent_id: int | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Preparation:
    """Tout ce qui précède la copie du template — **sans rien créer** (GEN-03, GEN-04, GEN-06).

    `document_parent_id` : document signé qu'un **avenant** complète (§15.14) — obligatoire
    pour un type d'avenant, refusé pour les autres (`services/avenants.py::verifier_parent`).
    `hubspot_contact_id` et `livrable_id` répondent aux désignations du type (`demandes.py`) :
    ici, une désignation non répondue est **refusée** — seul l'aperçu la demande.

    Séquence, dans cet ordre strict :

    1. **resynchronisation** du JSON d'étude, ou refus de l'action (MET-10) — `502` si HubSpot
       est indisponible, `409` si l'étude reste incohérente avec sa transaction
       (`_resynchroniser`) ;
    2. tout ce qui se lit en base, en une étape (`_controles`) : étude, **type non archivé
       doté d'un template**, invariants du document intervenant (MET-16) et du document de
       livrable (MET-20), balises déclarées pour le type, et document de même type déjà présent ;
    3. template lu dans le Drive — présent, remplissable, et ses balises relevées —, **contexte
       d'étude** (GEN-01), contexte de l'intervenant (GEN-07) et propriétés du portail
       (`_lire_sources`) ;
    4. **résolution des balises** (GEN-02) : ce qui manque, et où le corriger (GEN-04)
       (`_resoudre`) — sauf les balises que seuls des blocs retirés portent (GEN-14,
       `sans_les_balises_retirees`) ;
    5. l'issue qui attend le document déjà présent (GEN-06), et les demandes de la fenêtre.
    """
    # Un client HubSpot pour toute la préparation : le contexte reprend la transaction et les
    # associations que la resynchronisation vient de lire — rien ne les a écrites depuis.
    hubspot = HubSpotClient()
    resynchronisation = await _resynchroniser(
        db, etude_id=etude_id, principal=principal, hubspot=hubspot, request=request
    )
    base = await run_in_threadpool(
        _controles,
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        hubspot_contact_id=hubspot_contact_id,
        modele=resynchronisation.modele,
        document_parent_id=document_parent_id,
        livrable_id=livrable_id,
        arreter_si_non_repondue=False,
    )
    # Sans arrêt, les contrôles vont au bout, ou refusent.
    assert isinstance(base, _ControlesBase)
    return await _completer(
        db,
        base,
        resynchronisation,
        hubspot=hubspot,
        drive=drive,
        docs_slides=docs_slides,
        signataire_contact_id=signataire_contact_id,
        exiger=True,
    )


async def _completer(
    db: Session,
    base: _ControlesBase,
    resynchronisation: Resynchronisation,
    *,
    hubspot: HubSpotClient,
    drive: DriveClient | None,
    docs_slides: DocsSlidesClient | None,
    signataire_contact_id: str | None,
    exiger: bool,
) -> Preparation:
    """Étapes 3 à 5 de `preparer`, une fois la base lue et les désignations répondues.

    `exiger` (la génération) : le choix du signataire, s'il est demandé, est refusé quand il
    manque (`_signataire_retenu`) ; l'aperçu le demande."""
    sources = await _lire_sources(
        db,
        base,
        resynchronisation,
        hubspot=hubspot,
        drive=drive or client_drive_partage(),
        docs_slides=docs_slides or client_docs_slides_partage(),
    )
    signataire = _signataire_retenu(
        base, sources, signataire_contact_id=signataire_contact_id, exiger=exiger
    )
    sources = dataclasses.replace(
        sources, lu=dataclasses.replace(sources.lu, contexte=signataire.contexte)
    )
    sources = await _avec_les_photos(base, sources)
    # Les recettes de l'échéancier dépendent du template, lu seulement maintenant : un seul
    # choix pour le dessin, la durée de l'étude et la balise qui le dit.
    base = dataclasses.replace(
        base,
        generation=dataclasses.replace(
            base.generation,
            recettes_echeancier=demandes.recettes_retenues(base.etude, sources.rendus),
        ),
    )
    resolution, nom_dossier = _resoudre(base, sources)
    resolution = sans_les_balises_retirees(resolution, sources.rendus)
    echeancier = parametres_echeancier(base.generation, resynchronisation.modele)
    resolution = composer_a_blanc(base.type_document, resolution, sources.rendus, echeancier)
    rang = None if base.avenant is None else base.avenant.numero
    regeneration = _regeneration(base.existant)
    return Preparation(
        etude=base.etude,
        type_document=base.type_document,
        modele=resynchronisation.modele,
        hubspot_contact_id=base.hubspot_contact_id,
        contexte=sources.lu.contexte,
        intervenant=sources.lu.intervenant,
        resolution=resolution,
        template=sources.template,
        formes_template=sources.formes_template,
        rendus=sources.rendus,
        nom_fichier=nommage.nom_fichier_document(base.etude, base.type_document, base.nomme),
        nom_dossier=nom_dossier,
        regeneration=regeneration,
        parent=base.parent,
        rang_avenant=rang,
        numero_intervenant=base.nomme.numero_intervenant,
        signataire_contact_id=signataire.retenu,
        demandes=base.designations
        + signataire.demandes
        + demandes.demande_type_client(
            resynchronisation.modele,
            rendus=sources.rendus,
            balises=base.balises,
            entreprise_associee=sources.lu.contexte.entreprise is not None,
        )
        + demandes.demande_synthese_cc(
            resynchronisation.modele,
            type_contrat=base.etude.type_contrat,
            cles_template=sources.formes_template,
            balises=base.balises,
        )
        + base.acompte
        + demandes.demande_recettes(base.etude, rendus=sources.rendus)
        + demandes.corrections(base.type_document, modele=resynchronisation.modele)
        + demandes.sans_photo(resolution.photos_absentes)
        + (
            ()
            if regeneration is None
            else demandes.confirmation(
                document_id=regeneration.document.id,
                confirmation_requise=regeneration.confirmation_requise,
                avenant=regeneration.avenant,
            )
        ),
        livrable=base.livrable,
        echeancier=echeancier,
        photos={
            balise.cle: PhotoAPoser(
                membre_id=resolution.photos[balise.cle],
                titulaire=resolution_balises.titulaire_photo((balise.source or "").strip()),
            )
            for balise in base.balises
            if balise.cle in resolution.photos
        },
    )


async def apercu(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    hubspot_contact_id: str | None = None,
    principal: Principal,
    document_parent_id: int | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    hubspot: HubSpotClient | None = None,
    resynchronisation: Resynchronisation | None = None,
    request: Any = None,
) -> Apercu:
    """Ce que la génération produirait, sans copier le template (HUB-08, ADM-06).

    La **resynchronisation a lieu** (MET-10) : l'aperçu annonce ce que la génération ferait
    maintenant, pas ce qu'elle aurait fait sur un JSON périmé. Elle est donc validée, comme
    pour la génération, même si l'aperçu ne crée rien.

    Mêmes contrôles que `preparer`, à une différence près : une désignation non répondue
    (`demandes.py`) n'est pas refusée mais **demandée** — l'aperçu s'arrête alors avant toute
    lecture externe, et ne sert que ses demandes.

    Et à une tolérance près (MET-10, GEN-17) : un contenu incohérent **seul** n'empêche pas
    l'aperçu, qui sert la correction capable de le réparer ; il le sert dans
    `Apercu.incoherences_ouvertes`, et la génération reste impossible. Toute autre incohérence
    ouverte le refuse, comme elle refuse la génération.

    `resynchronisation` et `hubspot` : ceux d'une fenêtre qui vient de resynchroniser puis
    d'écrire le JSON — la correction (GEN-17), l'acompte (GEN-18) —, reconstruite sur la ligne et
    le modèle écrits. L'aperçu recalculé ne rejoue alors que le contrôle d'incohérence, que
    l'écriture a pu changer (`synchronisation_action.admettre`), sans relire la transaction.
    """
    hubspot = hubspot or HubSpotClient()
    if resynchronisation is None:
        resynchronisation = await _resynchroniser(
            db,
            etude_id=etude_id,
            principal=principal,
            hubspot=hubspot,
            request=request,
            action=synchronisation_action.ACTION_APERCU,
        )
    else:
        resynchronisation = await synchronisation_action.admettre(
            db, resynchronisation, action=synchronisation_action.ACTION_APERCU
        )
    # Celles qui refusent la génération : un document dont le livrable a disparu, qui ne refuse
    # que sa propre régénération, est jugé avec la désignation du livrable (MET-20).
    ouvertes = tuple(
        incoherence
        for incoherence in resynchronisation.incoherences_tolerees
        if synchronisation_action.refuse(
            incoherence.nature, synchronisation_action.ACTION_GENERATION
        )
    )
    base = await run_in_threadpool(
        _controles,
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        hubspot_contact_id=hubspot_contact_id,
        modele=resynchronisation.modele,
        document_parent_id=document_parent_id,
        livrable_id=livrable_id,
        arreter_si_non_repondue=True,
    )
    if isinstance(base, _Designation):
        return Apercu(
            etude=base.etude,
            type_document=base.type_document,
            nom_fichier=nommage.nom_fichier_document(base.etude, base.type_document),
            demandes=base.designations,
            preparation=None,
            hubspot_contact_id=base.contact,
            livrable_id=base.livrable_id,
            document_parent_id=None if base.parent is None else base.parent.id,
            signataire_contact_id=sans_blanc(signataire_contact_id),
            incoherences_ouvertes=ouvertes,
        )
    preparation = await _completer(
        db,
        base,
        resynchronisation,
        hubspot=hubspot,
        drive=drive,
        docs_slides=docs_slides,
        signataire_contact_id=signataire_contact_id,
        exiger=False,
    )
    return Apercu(
        etude=preparation.etude,
        type_document=preparation.type_document,
        nom_fichier=preparation.nom_fichier,
        demandes=preparation.demandes,
        preparation=preparation,
        hubspot_contact_id=preparation.hubspot_contact_id,
        livrable_id=preparation.livrable_id,
        document_parent_id=None if preparation.parent is None else preparation.parent.id,
        # Le choix de la fenêtre, s'il est encore valable : jamais le signataire unique, qui
        # n'a pas été demandé.
        signataire_contact_id=next(
            (
                demande.signataire_contact_id
                for demande in preparation.demandes
                if isinstance(demande, demandes.DemandeSignataire)
            ),
            None,
        ),
        incoherences_ouvertes=ouvertes,
        droit_de_forcer=principal.a_permission(PERMISSION_MANAGE),
    )
