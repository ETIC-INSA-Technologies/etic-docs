"""Demandes d'une génération : ce que la fenêtre demande, **décidé par le serveur** (§5.7).

« Ce que la fenêtre demande, c'est le serveur qui le décide, d'après la nature, la cible et les
balises du type ; la carte et l'admin ne font que l'afficher » (cahier §5.7, après le tableau des
natures). L'aperçu sert donc une **liste ordonnée de demandes typées** ; chaque écran rend une
demande selon sa sorte, sans jamais comparer un code, une famille ou une cible.

Les sortes, dans l'ordre de la liste :

1. les **désignations**, d'après la cible du type (MET-04 amendée, `core/natures.cible`) :
   `intervenant` (MET-16 : un RM, un RMAV — qui reprend celui de son RM, `avenants.verifier_parent`
   —, ou un type libre de la famille `intervenant`) et `livrable` (MET-20 : le PVFR), puis
   `signataire` : le contact « Signataire » qui signe, quand plusieurs portent le libellé et
   que le document en a besoin (`signataire_attendu`). Elle se lit dans HubSpot, donc après
   le contexte, et n'arrête pas l'aperçu ;
2. les **fenêtres qui écrivent le JSON** : le type de client (GEN-14, `type_client`), quand une
   condition du template l'interroge, et la synthèse d'une convention cadre (GEN-20,
   `synthese_cc`), quand son template en imprime la description ou les objectifs — les deux
   seules qui dépendent du template, donc établies après sa lecture —, puis, d'après la nature
   du type, l'acompte (GEN-18, `acompte` : PC,
   CE et BC, `core/natures.demande_acompte`), les lignes de recette de l'échéancier (GEN-13,
   `recettes`, enregistrées sur l'étude), quand le template en porte un, et la correction
   des phases, des livrables et des
   éléments à fournir par le client (GEN-17, `phases`, `livrables` et `elements_client` :
   `core/natures.listes_corrigees`) ;
3. l'accord pour générer **sans la photo** d'un membre dont la fiche ETIC Members n'en a pas
   (GEN-19, `sans_photo`) : l'image du template reste ;
4. la **confirmation** d'une régénération qui doublerait un document envoyé ou signé (GEN-06),
   en dernier : c'est l'ultime accord avant « Générer ».

Une désignation se **répond dans la requête** de l'aperçu et de la génération
(`hubspot_contact_id`, `livrable_id`, `signataire_contact_id`), comme les deux accords
(`sans_photo`, `confirmation`).
Une fenêtre qui écrit le JSON, elle, **s'enregistre à part, avant la génération**, par sa
propre route, qui renvoie l'aperçu recalculé : un échec de la génération qui suit ne perd
jamais une correction déjà enregistrée (décision du 2026-10-19, cahier §5.7). Elle n'a donc
aucun champ dans la requête de génération.

Une désignation **non répondue** arrête l'aperçu avant toute lecture externe
(`preparation.apercu`) : sans intervenant, ni contexte d'intervenant, ni dossier, ni document
de même type à régénérer. La demande de confirmation n'apparaît donc qu'une fois les
désignations répondues.

Ce module est pur : il lit ce que la préparation a déjà établi, sans base ni réseau.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from app.core import natures
from app.core.constants import PROVENANCE_SIGNATAIRE, TYPES_AVEC_PHASAGE
from app.models import Balise, Etude, TypeDocument
from app.schemas.etude_json import EtudeJsonV7
from app.schemas.etude_json.v7 import ElementClient, Livrable, Phase
from app.services import acompte, etudes_json, roles_hubspot, type_client
from app.services.acompte import MontantsAcompte, SansMontants
from app.services.rendus.marqueurs import AnalyseDocs, AnalysePresentation
from app.services.resolution_balises import (
    SOURCE_TYPE_CLIENT,
    SOURCES_SYNTHESE_CC,
    DonneeManquante,
    livrables_numerotes,
    provenance,
)


@dataclass(frozen=True, slots=True)
class DemandeIntervenant:
    """Quel intervenant le document désigne (MET-16)."""

    #: Intervenant retenu ; `None` tant qu'il reste à choisir.
    hubspot_contact_id: str | None
    #: Faux quand le document d'origine le fixe : un RMAV reprend celui de son RM.
    modifiable: bool
    #: Intervenants de l'étude (bloc Personnes du JSON), identifiants seuls (MET-18).
    options: tuple[str, ...]

    @property
    def repondue(self) -> bool:
        return self.hubspot_contact_id is not None


@dataclass(frozen=True, slots=True)
class OptionSignataire:
    """Un contact qui porte le libellé « Signataire » : de quoi le reconnaître, lu dans HubSpot
    au moment de l'aperçu et jamais conservé (MET-18)."""

    hubspot_contact_id: str
    nom_complet: str | None
    email: str | None


@dataclass(frozen=True, slots=True)
class DemandeSignataire:
    """Quel contact « Signataire » signe le document, quand plusieurs portent le libellé.

    Établie après la lecture de HubSpot, elle n'arrête pas l'aperçu : non répondue, les balises
    du signataire sont des données manquantes, et la génération la refuse
    (`preparation._signataire_retenu`)."""

    signataire_contact_id: str | None
    options: tuple[OptionSignataire, ...]

    @property
    def repondue(self) -> bool:
        return self.signataire_contact_id is not None


@dataclass(frozen=True, slots=True)
class OptionLivrable:
    """Un livrable désignable : son identifiant (MET-20), son numéro et son nom."""

    id: str
    #: `L<n>`, sa position dans la liste du JSON (MET-20).
    numero: str
    nom: str


@dataclass(frozen=True, slots=True)
class DemandeLivrable:
    """Quel livrable le document désigne (MET-20, le PVFR).

    Le contrôle du livrable désigné (existant, refusé hors de cette cible) appartient à la
    préparation de la génération ; cette demande ne fait que l'annoncer.
    """

    livrable_id: str | None
    options: tuple[OptionLivrable, ...]

    @property
    def repondue(self) -> bool:
        return self.livrable_id is not None


@dataclass(frozen=True, slots=True)
class DemandeAcompte:
    """Acompte de la PC, de la CE ou du BC (GEN-18) : activé ou non, et son pourcentage.

    Pré-remplie avec le dernier choix enregistré (bloc `acompte` du JSON), sinon active au
    pourcentage par défaut des Paramètres (ADM-04). Elle s'enregistre par sa propre route,
    avant la génération ; tant qu'elle ne l'est pas, une balise d'acompte est une donnée
    manquante (`resolution_balises`), et la génération est refusée là, pas ici.
    """

    actif: bool
    pourcentage: float
    #: Vrai si le choix affiché est celui du JSON ; faux s'il n'est que proposé.
    enregistre: bool
    #: Montants du choix affiché ; `None` s'il n'en a pas (`acompte.SansMontants`).
    montants: MontantsAcompte | None
    #: La phrase qui dit pourquoi le choix n'a pas de montants ; `None` quand il en a.
    sans_montants: str | None


@dataclass(frozen=True, slots=True)
class DemandeTypeClient:
    """Le client est-il un particulier ou une entreprise (GEN-14) ?

    Demandée quand le template porte une condition sur le type de client. Pré-remplie avec le
    dernier choix enregistré (`type_client` du JSON), sinon d'après l'entreprise associée à la
    transaction (`services/type_client`). Elle s'enregistre par sa propre route, avant la
    génération ; non enregistrée, c'est la valeur affichée que la génération retient.
    """

    type_client: str
    #: Vrai si le choix affiché est celui du JSON ; faux s'il n'est que déduit.
    enregistre: bool


@dataclass(frozen=True, slots=True)
class DemandeRecettes:
    """L'échéancier dessine-t-il les lignes de recette (GEN-13) ?

    Demandée quand le template porte un échéancier (`{{#timeline}}`). Pré-remplie avec le
    dernier choix fait pour l'étude (`Etude.recettes_echeancier`), sinon « avec ». Elle
    s'enregistre par sa propre route, avant la génération ; non enregistrée, c'est la valeur
    affichée que la génération retient.
    """

    recettes: bool
    #: Vrai si le choix affiché est celui de l'étude ; faux s'il n'est que proposé.
    enregistre: bool


@dataclass(frozen=True, slots=True)
class DemandeSyntheseCc:
    """Description et objectifs d'une convention cadre (GEN-20), qui n'a pas de phasage.

    Pré-remplie avec la synthèse du JSON ; elle s'enregistre par sa propre route, avant la
    génération. Tant qu'elle ne l'est pas, la balise est une donnée manquante
    (`resolution_balises`), et la génération est refusée là, pas ici.
    """

    description: str | None
    #: Un objectif par ligne du JSON, lignes vides écartées.
    objectifs: tuple[str, ...]
    #: Vrai si le JSON porte déjà une description et des objectifs.
    enregistre: bool


@dataclass(frozen=True, slots=True)
class DemandeConfirmation:
    """Accord explicite avant de doubler un document envoyé ou signé (GEN-06)."""

    #: Le document conservé, que l'avenant suggéré compléterait.
    document_id: int
    #: Type d'avenant suggéré plutôt qu'une nouvelle version ; `None` s'il n'y en a pas.
    avenant: TypeDocument | None


@dataclass(frozen=True, slots=True)
class DemandeSansPhoto:
    """Accord explicite avant de générer sans la photo d'un membre (GEN-19) : le template
    attend sa photo, sa fiche ETIC Members n'en a pas. Confirmée (`sans_photo`), la génération
    garde l'image du template."""

    #: Une par photo absente : qui, et où l'ajouter.
    photos: tuple[DonneeManquante, ...]


@dataclass(frozen=True, slots=True)
class DemandePhases:
    """Corriger les phases du JSON d'étude (GEN-17), pré-remplies — PC, CE, BC."""

    phases: tuple[Phase, ...]
    #: Intervenants entre qui répartir les JEH : ceux de l'étude, puis ceux qu'une phase cite
    #: encore sans l'être plus — une correction ne les fait pas disparaître en silence.
    intervenants: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DemandeLivrables:
    """Corriger les livrables du JSON d'étude (GEN-17), pré-remplis — PC, CE, BC, PVF."""

    livrables: tuple[Livrable, ...]
    #: Phases auxquelles rattacher un livrable (GEN-16).
    phases: tuple[Phase, ...]


@dataclass(frozen=True, slots=True)
class DemandeElementsClient:
    """Corriger les éléments à fournir par le client (GEN-17, 2026-10-20), pré-remplis — PC,
    CE, BC."""

    elements_client: tuple[ElementClient, ...]
    #: Phases auxquelles rattacher un élément (GEN-16).
    phases: tuple[Phase, ...]


Demande = (
    DemandeIntervenant
    | DemandeLivrable
    | DemandeSignataire
    | DemandeTypeClient
    | DemandeSyntheseCc
    | DemandeAcompte
    | DemandeRecettes
    | DemandePhases
    | DemandeLivrables
    | DemandeElementsClient
    | DemandeSansPhoto
    | DemandeConfirmation
)


def options_livrables(modele: EtudeJsonV7) -> tuple[OptionLivrable, ...]:
    """Les livrables du JSON qui portent un identifiant, numérotés par leur position."""
    return tuple(
        OptionLivrable(id=lu.livrable.id, numero=f"L{lu.numero}", nom=lu.livrable.nom)
        for lu in livrables_numerotes(modele)
        if lu.livrable.id is not None
    )


def designations(
    type_document: TypeDocument,
    *,
    modele: EtudeJsonV7,
    hubspot_contact_id: str | None,
    intervenant_du_parent: bool,
    livrable_id: str | None,
) -> tuple[Demande, ...]:
    """Les désignations qu'attend le type, d'après sa **cible** — rien pour un document d'étude.

    `hubspot_contact_id` : l'intervenant retenu, fourni ou repris du document d'origine
    (`intervenant_du_parent`, qui le rend non modifiable).
    """
    if type_document.cible == natures.CIBLE_INTERVENANT:
        return (
            DemandeIntervenant(
                hubspot_contact_id=hubspot_contact_id,
                modifiable=not intervenant_du_parent,
                options=tuple(
                    intervenant.hubspot_contact_id for intervenant in modele.personnes.intervenants
                ),
            ),
        )
    if type_document.cible == natures.CIBLE_LIVRABLE:
        return (DemandeLivrable(livrable_id=livrable_id, options=options_livrables(modele)),)
    return ()


def signataire_attendu(
    type_document: TypeDocument, cles_template: Iterable[str], balises: Iterable[Balise]
) -> bool:
    """Vrai si le document a besoin du contact « Signataire » : il s'envoie en signature et le
    lui destine (`roles_hubspot.role_contrepartie`), ou son template en imprime une donnée."""
    nature = type_document.nature
    if (
        natures.nature_signable(nature)
        and roles_hubspot.role_contrepartie(nature) == roles_hubspot.ROLE_SIGNATAIRE
    ):
        return True
    portees = set(cles_template)
    return any(
        balise.cle in portees and provenance((balise.source or "").strip()) == PROVENANCE_SIGNATAIRE
        for balise in balises
    )


def demande_signataire(
    candidats: tuple[OptionSignataire, ...], *, signataire_contact_id: str | None
) -> tuple[Demande, ...]:
    """Le choix du signataire d'un document qui en a besoin (`signataire_attendu`), si plusieurs
    contacts portent le libellé — jamais de choix par défaut."""
    if len(candidats) < 2:
        return ()
    return (DemandeSignataire(signataire_contact_id=signataire_contact_id, options=candidats),)


def intervenants_a_repartir(modele: EtudeJsonV7) -> tuple[str, ...]:
    """Intervenants de l'étude, puis ceux que ses phases citent sans qu'ils le soient plus."""
    connus = [intervenant.hubspot_contact_id for intervenant in modele.personnes.intervenants]
    for phase in modele.phases:
        for intervenant in phase.intervenants:
            if intervenant.hubspot_contact_id not in connus:
                connus.append(intervenant.hubspot_contact_id)
    return tuple(connus)


def listes_demandees(type_document: TypeDocument, *, a_des_phases: bool) -> tuple[str, ...]:
    """Les listes que la génération du type fait corriger (`corrections`) — et les seules que
    sa correction accepte : celles de sa nature, aucune si elle corrige les phases d'une étude
    qui n'en a pas."""
    listes = natures.listes_corrigees(type_document.nature)
    if natures.LISTE_PHASES in listes and not a_des_phases:
        return ()
    return listes


def corrections(type_document: TypeDocument, *, modele: EtudeJsonV7) -> tuple[Demande, ...]:
    """Les listes que la génération du type fait corriger, d'après sa **nature** (GEN-17) —
    pré-remplies du JSON d'étude. Rien pour un type libre.

    Les phases et les livrables d'une PC, d'une CE ou d'un BC viennent du phasage technique
    (PHA-06) : une étude sans phase n'en a pas reçu, et il n'y a rien à corriger — la fenêtre
    ne crée pas de phase. Les livrables d'un PVF, eux, se demandent toujours : la mission a pu
    en ajouter.
    """
    demandes: list[Demande] = []
    for liste in listes_demandees(type_document, a_des_phases=bool(modele.phases)):
        if liste == natures.LISTE_PHASES:
            demandes.append(
                DemandePhases(
                    phases=tuple(modele.phases), intervenants=intervenants_a_repartir(modele)
                )
            )
        elif liste == natures.LISTE_LIVRABLES:
            demandes.append(
                DemandeLivrables(livrables=tuple(modele.livrables), phases=tuple(modele.phases))
            )
        elif liste == natures.LISTE_ELEMENTS_CLIENT:
            demandes.append(
                DemandeElementsClient(
                    elements_client=tuple(modele.elements_client), phases=tuple(modele.phases)
                )
            )
    return tuple(demandes)


def demande_acompte(
    type_document: TypeDocument, *, modele: EtudeJsonV7, pourcentage_defaut: float
) -> tuple[Demande, ...]:
    """La fenêtre d'acompte (GEN-18), si la nature du type la demande — la PC, la CE et le BC,
    qui lisent et écrivent le même bloc `acompte` : un choix fait à l'une pré-remplit l'autre.

    `pourcentage_defaut` : celui des Paramètres (ADM-04), proposé actif tant que rien n'est
    enregistré. Un acompte désactivé garde son pourcentage, pour le proposer de nouveau.
    """
    if not type_document.demande_acompte:
        return ()
    return (acompte_propose(modele, pourcentage_defaut=pourcentage_defaut),)


#: Ce que la fenêtre et l'onglet Trésorerie affichent à la place des montants d'un acompte qui
#: n'en a pas.
_PHRASES_SANS_MONTANTS: Final[Mapping[SansMontants, str]] = MappingProxyType(
    {
        SansMontants.SANS_TOTAL: (
            "Montant total de l'étude inconnu : appliquez l'analyse d'un document, ou fixez "
            "les frais."
        ),
        SansMontants.SANS_JEH: (
            "L'acompte facture les frais, puis un nombre entier de JEH : l'étude n'en a pas "
            "encore assez. Appliquez l'analyse d'un document."
        ),
        SansMontants.DEMESURE: "Trop de JEH pour composer l'acompte : corrigez les phases.",
    }
)


def acompte_propose(modele: EtudeJsonV7 | None, *, pourcentage_defaut: float) -> DemandeAcompte:
    """L'acompte que la fenêtre propose (GEN-18) : le choix enregistré, sinon actif au
    pourcentage par défaut. Partagé avec l'onglet Trésorerie de la carte (`acompte_client`) ;
    sans JSON d'étude, rien d'enregistré ni de montant connu."""
    choix = None if modele is None else modele.acompte
    if choix is None:
        actif, pourcentage = True, pourcentage_defaut
    else:
        actif, pourcentage = choix.actif, choix.pourcentage
    calcul = (
        SansMontants.SANS_TOTAL
        if modele is None
        else acompte.montants(modele, actif=actif, pourcentage=pourcentage)
    )
    sans_montants = isinstance(calcul, SansMontants)
    return DemandeAcompte(
        actif=actif,
        pourcentage=pourcentage,
        enregistre=choix is not None,
        montants=None if sans_montants else calcul,
        # Désactivé, l'acompte n'a pas besoin de montants : rien à expliquer.
        sans_montants=_PHRASES_SANS_MONTANTS[calcul] if sans_montants and actif else None,
    )


def type_client_demande(
    rendus: AnalyseDocs | AnalysePresentation | None, balises: Iterable[Balise]
) -> bool:
    """Vrai si le type demande le type de client (GEN-14) : une condition de son template
    interroge une balise de source `etude.type_client` (`{{#if type_client is Particulier}}`)
    — un document qui n'imprime le type qu'en texte ne le demande pas. Seule règle : la demande
    de l'aperçu et le refus de l'enregistrement (`type_client.enregistrer`) la partagent."""
    if rendus is None:
        return False
    interrogees = set(rendus.cles_conditions)
    return any(
        balise.cle in interrogees and balise.source == SOURCE_TYPE_CLIENT for balise in balises
    )


def demande_type_client(
    modele: EtudeJsonV7,
    *,
    rendus: AnalyseDocs | AnalysePresentation | None,
    balises: Iterable[Balise],
    entreprise_associee: bool,
) -> tuple[Demande, ...]:
    """La fenêtre du type de client (GEN-14), si le type la demande (`type_client_demande`).

    Affiche le type que la génération retient (`services/type_client.retenu`)."""
    if not type_client_demande(rendus, balises):
        return ()
    return (type_client_propose(modele, entreprise_associee=entreprise_associee),)


def type_client_propose(
    modele: EtudeJsonV7 | None, *, entreprise_associee: bool
) -> DemandeTypeClient:
    """Le type de client que la fenêtre affiche (GEN-14) : celui que la génération retient
    (`services/type_client.retenu`). Partagé avec l'onglet Trésorerie de la carte."""
    return DemandeTypeClient(
        type_client=type_client.retenu(modele, entreprise_associee=entreprise_associee),
        enregistre=modele is not None and modele.type_client is not None,
    )


def recettes_demandees(rendus: AnalyseDocs | AnalysePresentation | None) -> bool:
    """Vrai si le type demande les lignes de recette (GEN-13) : son template porte un
    échéancier. Seule règle : la demande de l'aperçu, le refus de l'enregistrement
    (`recettes.enregistrer`) et le choix retenu (`recettes_retenues`) la partagent."""
    return isinstance(rendus, AnalysePresentation) and rendus.porte_un_echeancier


def recettes_retenues(etude: Etude, rendus: AnalyseDocs | AnalysePresentation | None) -> bool:
    """Le document dessine-t-il les recettes de son échéancier, et les compte-t-il dans la durée
    de l'étude ? Faux seulement si son template porte un échéancier et que l'étude a choisi
    « sans » : un document sans échéancier garde la durée recettes comprises."""
    return not recettes_demandees(rendus) or etude.recettes_echeancier is not False


def demande_recettes(
    etude: Etude, *, rendus: AnalyseDocs | AnalysePresentation | None
) -> tuple[Demande, ...]:
    """La question des lignes de recette (GEN-13), si le template porte un échéancier."""
    if not recettes_demandees(rendus):
        return ()
    return (
        DemandeRecettes(
            recettes=etude.recettes_echeancier is not False,
            enregistre=etude.recettes_echeancier is not None,
        ),
    )


def synthese_cc_demandee(
    type_contrat: str, cles_template: Iterable[str], balises: Iterable[Balise]
) -> bool:
    """Vrai si le document demande la synthèse d'une convention cadre (GEN-20) : l'étude est
    une CC, et son template retenu porte une balise de description ou d'objectifs. Seule règle :
    la demande de l'aperçu et le refus de l'enregistrement (`synthese_cc.enregistrer`) la
    partagent."""
    if type_contrat in TYPES_AVEC_PHASAGE:
        return False
    portees = set(cles_template)
    return any(
        balise.cle in portees and (balise.source or "").strip() in SOURCES_SYNTHESE_CC
        for balise in balises
    )


def demande_synthese_cc(
    modele: EtudeJsonV7,
    *,
    type_contrat: str,
    cles_template: Iterable[str],
    balises: Iterable[Balise],
) -> tuple[Demande, ...]:
    """La fenêtre de synthèse d'une convention cadre (GEN-20), si le document la demande."""
    if not synthese_cc_demandee(type_contrat, cles_template, balises):
        return ()
    synthese = modele.synthese
    objectifs = tuple(etudes_json.objectifs_en_lignes(synthese.objectifs))
    description = (synthese.description or "").strip() or None
    return (
        DemandeSyntheseCc(
            description=description,
            objectifs=objectifs,
            enregistre=description is not None and bool(objectifs),
        ),
    )


def toutes_repondues(demandes: tuple[Demande, ...]) -> bool:
    """Vrai si chaque désignation est répondue — la confirmation, elle, se donne à la
    génération et ne compte pas ici."""
    return all(
        demande.repondue
        for demande in demandes
        if isinstance(demande, DemandeIntervenant | DemandeLivrable)
    )


def sans_photo(photos_absentes: tuple[DonneeManquante, ...]) -> tuple[Demande, ...]:
    """La demande d'accord pour générer sans les photos absentes, s'il en manque (GEN-19)."""
    return (DemandeSansPhoto(photos=photos_absentes),) if photos_absentes else ()


def confirmation(
    *, document_id: int, confirmation_requise: bool, avenant: TypeDocument | None
) -> tuple[Demande, ...]:
    """La demande de confirmation d'une régénération, si elle est due (GEN-06)."""
    if not confirmation_requise:
        return ()
    return (DemandeConfirmation(document_id=document_id, avenant=avenant),)
