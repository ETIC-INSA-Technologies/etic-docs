"""Schémas de l'analyse du phasage technique — ce que la carte et l'admin lisent (§5.6).

Un principe traverse ce module : **rien d'affichable n'est laissé à l'écran à reconstituer**.
Chaque code machine (`etat`, `ecart`) voyage avec son libellé, pris dans `core/libelles.py` —
même règle que les statuts de document et les natures d'incohérence. Un écran qui traduirait
lui-même finirait par dire autre chose que l'autre (`test_libelles.py`).

Second principe : l'aperçu de l'admin (PHA-06) **est** le JSON d'étude tel qu'il serait écrit,
pas une seconde représentation du résultat. `ApercuOut.json_etude` porte le modèle courant du
schéma versionné — le même type que `EtudeJsonOut.payload` —, si bien qu'un changement du JSON
d'étude apparaît comme une erreur de compilation côté front, et non comme un `undefined` au
runtime. La carte, elle, n'affiche que les blocs de provenance phasage et reçoit un aperçu à sa
mesure (`schemas/carte.py`, `ApercuCarteOut`) : tout le reste du payload lui serait servi pour
rien. L'état de l'analyse, lui, ne diverge pas — `AnalyseBaseOut` le déclare une fois et
`champs_analyse` le remplit une fois, pour les deux surfaces.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core import libelles
from app.core.constants import ECARTS_PHASAGE, ETAT_ANALYSE_INCOMPLETE
from app.core.typographie import enumeration
from app.integrations.drive import lien_fichier
from app.integrations.ia.base import TAILLE_MAX_CONTEXTE
from app.models import AnalysePhasage
from app.schemas.common import SORTIE_COMPLETE
from app.schemas.etude_json import EtudeJsonV7, IntervenantPhase
from app.schemas.etude_json.v7 import SourceAnalyse
from app.schemas.extraction_phasage import CibleManque, ExtractionPhasage
from app.schemas.incoherence import LigneComparaison

#: États d'une analyse (PHA-03) — miroir de `constants.ETATS_ANALYSE`, et donc du `CHECK` de
#: `analyses_phasage.etat` (`test_analyse_phasage.py` les confronte). Déclarés en `Literal` pour
#: que l'admin et la carte branchent sur une union fermée : un état renommé ici ne compile plus.
EtatAnalyse = Literal[
    "en_cours", "incomplete", "en_attente", "prete", "appliquee", "abandonnee", "echouee"
]

#: Écarts avec la transaction (PHA-04) — miroir de `constants.ECARTS_PHASAGE`.
CodeEcart = Literal[
    "aucun_intervenant",
    "repartition_a_saisir",
    "total_jeh",
    "repartition_jeh_phase",
    "prix_total",
]


class CibleManqueOut(BaseModel):
    """L'élément qu'une ligne « À compléter » ouvre à la correction, et lui seul (PHA-10) :
    `type` désigne l'éditeur, `rang` la position de l'élément dans sa liste, à partir de 0 —
    `null` pour la synthèse et pour une liste entière (« aucune phase »)."""

    type: CibleManque
    rang: int | None


class ManqueOut(BaseModel):
    """Un champ que le document ne dit pas (PHA-02), tel que l'écran le pointe.

    `champ` est le chemin dans le résultat, index compris (`phases[0].date_debut`).

    `bloquant` (PHA-10, classé par le backend) : vrai pour ce sans quoi le JSON ne se calcule
    pas — aucune phase, une phase sans JEH, non située, ou numérotée deux fois —, qui retient
    l'analyse `incomplete` ; faux pour le reste, qui n'empêche pas l'application. Les bloquants
    viennent d'abord. `element_libelle` nomme la ligne « À compléter » en langage métier
    (« Phase 2 - nombre de JEH », `libelles.libelle_element_phasage`) : ni l'admin ni la carte
    ne traduisent le chemin. `cible` dit l'éditeur qu'elle ouvre.
    """

    champ: str
    raison: str
    bloquant: bool
    element_libelle: str
    cible: CibleManqueOut


#: Issues d'une analyse en attente (PHA-05) — miroir de `constants.ISSUES_ECART`.
IssueAnalyse = Literal["repartir", "reverifier", "completer"]


class EcartOut(BaseModel):
    """Un écart entre le résultat et la transaction HubSpot (PHA-04), **rédigé** par
    `redaction_incoherences.rediger_ecart` pour l'admin comme pour la carte, sur le modèle
    d'une incohérence.

    `ecart_libelle` le nomme. `comparaison` n'a de ligne que pour un écart qui oppose deux
    valeurs (totaux de JEH et de prix) : `etic_docs`, ce que dit le phasage ; `hubspot`, ce que
    dit la transaction ; son `libelle` reprend `ecart_libelle`. Les autres disent ce qui manque,
    et ne se mettent pas en tableau. `consigne` dit quoi faire.
    """

    ecart: CodeEcart
    ecart_libelle: str
    comparaison: list[LigneComparaison]
    consigne: str


class PrixJehDefautOut(BaseModel):
    """Le prix du JEH par défaut appliqué aux phases dont le résultat ne donne pas le prix
    (PHA-04, ADM-04) — un avertissement, pas un écart : rien n'attend.

    `message` le dit en une phrase (`redaction_incoherences.rediger_prix_jeh_defaut`), prête à
    afficher ; `phases`, leurs numéros, pour que l'éditeur de l'aperçu laisse vide le prix de
    ces phases ; `prix_jeh`, en euros.
    """

    prix_jeh: float
    phases: list[int]
    message: str


class ErreurAnalyseOut(BaseModel):
    """Ce qui empêche l'analyse d'avancer : message déjà rédigé pour l'utilisateur (NFR-06).

    `code` reste une chaîne libre : il reprend aussi le code d'échec d'une intégration
    (fournisseur d'IA, Drive), ensemble ouvert. Seul `hubspot_indisponible` est lu par les
    écrans (`constants.ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE`).
    """

    code: str
    message: str


BlocAnalyse = Literal[
    "synthese", "phases", "livrables", "elements_client", "acompte", "type_client"
]


class ChampModifieOut(BaseModel):
    """Un champ d'un élément, avant et après l'application (PHA-09) — valeurs **rédigées**,
    prêtes à afficher (« 420,00 € », « 31/03/2027 », « Oui ») ; `null` : vide."""

    champ: str
    libelle: str
    avant: str | None
    apres: str | None


class ElementModifieOut(BaseModel):
    """Un élément d'un bloc — « Phase 3 — Recette », un livrable ou un élément client par son
    nom, ou le bloc lui-même (synthèse, acompte, type de client). Ajouté ou retiré, `champs`
    porte ses valeurs (`avant` nul) ; modifié, les seuls champs qui changent."""

    libelle: str
    champs: list[ChampModifieOut]


class DifferencesBlocOut(BaseModel):
    """Ce qui change dans un bloc du JSON d'étude si l'analyse est appliquée (PHA-09).

    Phases reconnues à leur numéro, livrables et éléments client à leur nom. `inchanges` compte
    les éléments qui ne changent pas, que l'écran replie en une ligne (« 3 phases
    inchangées »)."""

    bloc: BlocAnalyse
    libelle: str
    ajoutes: list[ElementModifieOut]
    modifies: list[ElementModifieOut]
    retires: list[ElementModifieOut]
    inchanges: int


class ProprieteMiseAJourOut(BaseModel):
    """Une propriété de la transaction HubSpot que l'application mettra à jour (§15.46) — ce
    que l'aperçu marque d'un « ! » jaune : son nom interne logique (`montant_total_sans_frais`,
    `date_de_fin`…), son libellé, sa valeur actuelle — reflet de HubSpot à la dernière
    synchronisation, `null` si vide — et la nouvelle, rédigées."""

    propriete: str
    libelle: str
    actuelle: str | None
    nouvelle: str


class ChangementsOut(BaseModel):
    """Ce que l'application d'une analyse prête changera (PHA-09) : les six blocs, dans l'ordre
    de l'écran ; les propriétés HubSpot mises à jour, montants puis dates et garantie ;
    l'avertissement, non bloquant, d'un montant total imprimé par le document qui n'est pas
    celui que l'application écrira — `null` sinon.

    Se lit sur les changements calculés par le service (`analyse_phasage.changements`) :
    `model_validate(..., from_attributes=True)`."""

    differences: list[DifferencesBlocOut]
    proprietes_hubspot: list[ProprieteMiseAJourOut]
    avertissement_montant: str | None = None


class ApercuOut(BaseModel):
    """L'aperçu d'une analyse `prete` (PHA-06) — exactement ce qui serait écrit.

    `json_etude` est le payload complet, champs calculés compris : l'écran y lit la synthèse,
    les phases avec leurs intervenants et leurs JEH, les livrables, les éléments client et les
    totaux. Les intervenants n'y sont que des identifiants de contact : l'écran les nomme comme
    partout ailleurs, depuis HubSpot (MET-18). Rien n'est écrit tant que l'utilisateur n'a pas
    confirmé. `changements` dit ce qui change par rapport au JSON en vigueur et à HubSpot.
    `avertissement_phases_gratuites` : les phases à 0 non offertes, à marquer offertes si elles
    sont gratuites (GEN-16).
    """

    model_config = SORTIE_COMPLETE

    json_etude: EtudeJsonV7
    changements: ChangementsOut | None = None
    avertissement_phases_gratuites: str | None = None


class PhaseResultatOut(BaseModel):
    """Une phase du résultat d'une analyse **incomplète**, telle que l'éditeur « À compléter »
    la pré-remplit (PHA-10) : nombre de JEH, prix et planification peuvent y manquer (`null`).
    `numero` est l'`origine` à renvoyer avec la correction."""

    model_config = ConfigDict(from_attributes=True)

    numero: int
    titre: str
    description: str | None
    nb_jeh: int | None
    prix_jeh: float | None
    semaine_debut: int | None
    semaine_fin: int | None
    date_debut: date | None
    date_fin: date | None
    offerte: bool
    optionnelle: bool


class ElementResultatOut(BaseModel):
    """Champs texte d'un livrable ou d'un élément client du résultat (PHA-10)."""

    model_config = ConfigDict(from_attributes=True)

    nom: str
    fonctionnalites: str | None
    utilisation: str | None
    ressources: str | None
    format: str | None


class LivrableResultatOut(ElementResultatOut):
    phase: int | None


class ElementClientResultatOut(ElementResultatOut):
    phases: list[int]


class SyntheseResultatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    description: str | None
    objectifs: str | None
    limites: str | None


class ResultatAnalyseOut(BaseModel):
    """Le résultat d'une analyse **incomplète** (PHA-10), que l'éditeur « À compléter »
    pré-remplit élément par élément : sans aperçu — le JSON ne se calcule pas encore —, il dit
    ce que le document a donné, trous compris."""

    model_config = ConfigDict(from_attributes=True)

    synthese: SyntheseResultatOut
    phases: list[PhaseResultatOut]
    livrables: list[LivrableResultatOut]
    elements_client: list[ElementClientResultatOut]


class RepartitionIn(BaseModel):
    """Répartition des JEH saisie (PHA-05) : pour chaque phase, dans l'ordre, ses intervenants.

    Chaque entrée a la forme même d'un intervenant de phase du JSON d'étude (`IntervenantPhase`),
    qui l'écrira. Les sommes par phase sont contrôlées par le service, qui nomme la phase
    fautive : la forme seule est vérifiée ici.
    """

    model_config = ConfigDict(extra="forbid")

    phases: list[list[IntervenantPhase]]


class PhaseRepartitionOut(BaseModel):
    """Une phase à répartir : ce que la saisie montre, et la répartition déjà connue."""

    model_config = SORTIE_COMPLETE

    numero: int
    titre: str
    nb_jeh: int
    #: Un intervenant par colonne de `RepartitionOut.intervenants`, dans le même ordre : la
    #: saisie précédente, à défaut la répartition établie au dernier contrôle, sinon 0.
    intervenants: list[IntervenantPhase]


class RepartitionOut(BaseModel):
    """De quoi saisir la répartition des JEH (PHA-05) quand la transaction a plusieurs
    intervenants — `null` sinon : un seul intervenant réalise tous les JEH, sans saisie.

    `intervenants` : les contacts « Intervenant.e » au dernier contrôle, désignés par leur
    identifiant ; l'écran les nomme depuis HubSpot, comme partout ailleurs (MET-18).
    """

    intervenants: list[str]
    phases: list[PhaseRepartitionOut]


class AnalyseBaseOut(BaseModel):
    """État d'une analyse de phasage, **hors aperçu** (PHA-03).

    Déclaré à part parce que deux surfaces le servent avec le même contenu : l'admin et la page
    de dépôt (`AnalyseOut`), la carte (`carte.py`, `AnalyseCarteOut`). Seul l'aperçu diffère —
    le payload complet d'un côté, les blocs de provenance phasage de l'autre. Un champ d'état
    ajouté ici l'est pour les deux, et ne peut pas diverger.
    """

    model_config = ConfigDict(**SORTIE_COMPLETE, from_attributes=True)

    id: int
    etude_id: int
    etat: EtatAnalyse
    etat_libelle: str
    #: Source de l'analyse (PHA-08) et son libellé (« Convention d'étude »).
    source: SourceAnalyse
    source_libelle: str
    #: Document de l'étude analysé, quand la source en est un ; `null` pour un fichier déposé.
    document_id: int | None = None
    #: Nom du fichier analysé : standardisé au dépôt, ou celui du document de l'étude.
    fichier: str
    #: Lien d'ouverture du fichier sur le Drive, déduit de son identifiant sans appel Drive
    #: (INT-04). Un fichier déposé n'est pas un document d'étude (§15.11) : c'est ici, et non
    #: dans la liste des documents, que l'écran le propose.
    lien_drive: str
    #: Manques classés par le backend (PHA-10) : les bloquants d'abord, puis les facultatifs.
    manques: list[ManqueOut] = Field(default_factory=list)
    #: Le résultat d'une analyse `incomplete`, que l'éditeur « À compléter » pré-remplit
    #: (PHA-10) ; `null` dans tout autre état — une analyse prête a son aperçu.
    resultat: ResultatAnalyseOut | None = None
    #: Écarts avec la transaction ; vide hors de l'état `en_attente`, et vide aussi en attente
    #: d'un HubSpot indisponible (rien n'a pu être confronté, voir `erreur`).
    ecarts: list[EcartOut] = Field(default_factory=list)
    #: Issues qui lèvent l'attente, la principale d'abord — celle que l'admin et la carte
    #: mettent en avant (`redaction_incoherences.issues_analyse`). Vide hors des états
    #: `incomplete` et `en_attente`.
    issues: list[IssueAnalyse] = Field(default_factory=list)
    #: Prix du JEH par défaut appliqué à des phases, quand il l'est — en attente, prête ou
    #: appliquée (`phasage_resultat.prix_par_defaut`) ; `null` sinon.
    prix_jeh_defaut: PrixJehDefautOut | None = None
    #: Ce qui bloque, quand quelque chose bloque : panne du fournisseur, CRM injoignable.
    erreur: ErreurAnalyseOut | None = None
    #: Contexte complémentaire de l'étude (PHA-01, PHA-05), que l'écran pré-remplit au dépôt
    #: suivant comme à « compléter » ; `null` sans contexte.
    contexte: str | None = None
    #: Saisie de la répartition des JEH, quand la transaction a plusieurs intervenants (PHA-05).
    repartition: RepartitionOut | None = None
    #: Traçabilité des appels au fournisseur (PHA-07) ; `modele` est celui du dernier appel.
    modele: str | None = None
    nb_appels_ia: int = 0
    #: Durée de la dernière analyse en secondes, du dépôt (ou de « compléter ») à son résultat
    #: (NFR-10). Nulle tant qu'elle court, et pour une analyse échouée ou abandonnée avant son
    #: résultat : il n'y a pas de résultat dont dire le temps (`analyse_phasage.duree_analyse_s`).
    duree_analyse_s: float | None = None
    applique_le: datetime | None = None
    #: Rendu par l'application seule (§15.39) : le phasage est appliqué et écrit dans HubSpot,
    #: mais la resynchronisation qui suit n'a pas abouti. `None` partout ailleurs.
    avertissement: str | None = None
    created_at: datetime
    updated_at: datetime


class AnalyseOut(AnalyseBaseOut):
    """État d'une analyse, tel que l'admin et la page de dépôt l'affichent (PHA-03, ADM-06).

    C'est la forme servie par toutes les routes de phasage de ces deux surfaces — dépôt, suivi,
    sortie d'attente, application : un écran qui l'applique une fois l'applique partout, et une
    action rend l'état qui en résulte sans second aller-retour.

    `apercu` n'est renseigné que dans l'état `prete` : ailleurs, il n'y a rien à montrer
    puisqu'il n'y a rien à appliquer.
    """

    apercu: ApercuOut | None = None


class DocumentAnalysableOut(BaseModel):
    """Un document de l'étude qui peut être la source d'une analyse (PHA-08) : une PC, une CE
    ou un BC admis sous le type de contrat de l'étude, ou la CC d'une étude CC, généré (Google
    Docs ou Slides) ou importé en PDF. `id` est le `document_id` à envoyer pour lancer l'analyse."""

    model_config = SORTIE_COMPLETE

    id: int
    nature: Literal["PC", "CE", "CC", "BC"]
    nature_libelle: str
    nom_fichier: str
    lien_drive: str
    statut: str
    statut_libelle: str
    created_at: datetime


class EtatPhasageOut(BaseModel):
    """Ce qu'une étude a comme analyse — ou rien (PHA-03, ADM-06 ; la carte a sa forme, cf.
    `carte.py`, `EtatPhasageCarteOut`).

    `analyse: null` n'est **pas** une erreur : une étude qui n'a jamais reçu de phasage est le
    cas de départ, et l'écran y affiche une invitation à déposer, pas un message d'échec.
    """

    model_config = SORTIE_COMPLETE

    analyse: AnalyseOut | None = None
    #: Vrai si l'étude peut recevoir un phasage : une convention cadre n'en a pas (§5.6).
    phasage_attendu: bool = True
    #: Natures d'un fichier déposé que l'étude admet (PHA-08, `analyse_phasage.natures_admises`),
    #: seules proposées au dépôt — les mêmes que la page de dépôt (`ContexteDepotOut`).
    natures: list[SourceAnalyse] = Field(default_factory=list)
    #: Vrai si un dépôt est admis sans reprise de zéro : aucune analyse ouverte (§15.40).
    depot_possible: bool = True
    #: Documents de l'étude dont l'analyse peut se lancer (PHA-08), les plus récents d'abord.
    documents_analysables: list[DocumentAnalysableOut] = Field(default_factory=list)


class LienDepotOut(BaseModel):
    """Le lien de dépôt rendu à la carte (AUTH-09) : à usage unique et de courte durée.

    La page qu'il ouvre dit elle-même un lien expiré : la carte, qui l'ouvre aussitôt dans une
    fenêtre HubSpot, n'a pas d'échéance à afficher.
    """

    url: str


class ContexteIn(BaseModel):
    """Contexte complémentaire de PHA-05 — 4000 caractères au plus.

    Borné ici **et** par le service : le schéma refuse la saisie au bord (`422`), le service
    refuse la chaîne vide après nettoyage, et l'abstraction du fournisseur borne une dernière
    fois — un appel sortant ne peut pas dépasser la limite, quel que soit le chemin.
    """

    contexte: Annotated[str, Field(min_length=1, max_length=TAILLE_MAX_CONTEXTE)]


class JetonDepotIn(BaseModel):
    """Le jeton du lien de dépôt, présenté sans être consommé (AUTH-09) — dans le corps, et
    non dans l'URL, pour qu'il n'entre dans aucun journal d'accès."""

    jeton: Annotated[str, Field(max_length=200)]


class LancementDocumentIn(BaseModel):
    """Lancer l'analyse d'un document de l'étude (PHA-08) : le document, le contexte de
    l'étude — mêmes règles qu'au dépôt (PHA-01) : il remplace le contexte en vigueur, et absent,
    vide ou blanc, il l'efface ; 4000 caractères au plus — et la reprise de zéro (PHA-05), qui
    remplace une analyse ouverte au lieu d'être refusée."""

    model_config = ConfigDict(extra="forbid")

    document_id: int = Field(ge=1)
    contexte: str | None = None
    reprise: bool = False


class ContexteDepotOut(BaseModel):
    """Ce que la page de dépôt lit de l'étude : son contexte commun (PHA-01), pour pré-remplir
    son champ — `null` sans contexte —, et les natures que l'étude admet (PHA-08), seules
    proposées : une nature refusée consommerait le lien."""

    model_config = SORTIE_COMPLETE

    contexte: str | None
    natures: list[SourceAnalyse]


def _manques_out(classes: Sequence[Any]) -> list[ManqueOut]:
    """Manques classés par le backend (`phasage_resultat.manques_classes`, PHA-10) : bloquants,
    puis facultatifs."""
    return [
        ManqueOut(
            champ=classe.manque.champ,
            raison=classe.manque.raison,
            bloquant=classe.bloquant,
            element_libelle=libelles.libelle_element_phasage(classe.manque.champ),
            cible=CibleManqueOut(type=classe.cible, rang=classe.rang),
        )
        for classe in classes
    ]


def changements_out(changements: Any) -> ChangementsOut:
    """`ChangementsOut` des changements calculés par le service (`analyse_phasage.changements`)."""
    return ChangementsOut.model_validate(changements, from_attributes=True)


def document_analysable_out(document: Any) -> DocumentAnalysableOut:
    """`DocumentAnalysableOut` d'un document de l'étude analysable (PHA-08)."""
    return DocumentAnalysableOut(
        id=document.id,
        nature=document.type_document.nature,
        nature_libelle=document.type_document.libelle,
        nom_fichier=document.nom_fichier,
        lien_drive=lien_fichier(document.drive_file_id),
        statut=document.statut,
        statut_libelle=libelles.libelle(libelles.STATUTS_DOCUMENT, document.statut),
        created_at=document.created_at,
    )


def analyse_out(analyse: AnalysePhasage, apercu: ApercuOut | None = None) -> AnalyseOut:
    """`AnalyseOut` d'une ligne d'analyse, pour l'admin et la page de dépôt (PHA-03)."""
    return AnalyseOut(**champs_analyse(analyse), apercu=apercu)


def champs_analyse(analyse: AnalysePhasage) -> dict[str, Any]:
    """Champs d'état d'une analyse — point unique de mise en forme (PHA-03).

    Toutes les routes passent par ici, carte comprise (`carte.analyse_carte_out`) : l'état
    affiché par la carte et celui affiché par l'admin ne peuvent pas diverger, et un champ
    ajouté l'est pour les deux. Le résultat est relu une fois, pour les manques comme pour la
    répartition.

    Import local : le service d'analyse importe les schémas de l'API pour ses réponses, et
    l'inverse au niveau du module ferait un cycle.
    """
    from app.services import analyse_phasage, phasage_resultat
    from app.services.redaction_incoherences import (
        issues_analyse,
        rediger_ecart,
        rediger_prix_jeh_defaut,
    )

    lu = analyse_phasage.resultat_lu(analyse)
    classes = [] if lu is None else phasage_resultat.manques_classes(lu)
    # Une convention cadre n'a pas de phase (§5.6) : rien de ce qui suit les phases ne la
    # concerne.
    extraction = lu if isinstance(lu, ExtractionPhasage) else None
    complement = analyse_phasage.complement_conserve(analyse)
    # Un écart retiré du contrat qu'une analyse en attente porterait encore n'est pas servi :
    # sans écart, l'issue est de revérifier, ce qui le recalcule.
    redactions = [
        (brut["ecart"], rediger_ecart(brut["ecart"], brut["valeurs"]))
        for brut in analyse.ecarts or []
        if brut["ecart"] in ECARTS_PHASAGE
    ]
    defaut = (
        phasage_resultat.prix_par_defaut(extraction, complement)
        if extraction is not None and analyse.etat in analyse_phasage.ETATS_COMPLEMENT_COURANT
        else None
    )
    repartition = _repartition_out(
        analyse_phasage.repartition_proposee(analyse, extraction, complement), extraction
    )
    return {
        "id": analyse.id,
        "etude_id": analyse.etude_id,
        "etat": analyse.etat,
        "etat_libelle": libelles.libelle(libelles.ETATS_ANALYSE, analyse.etat),
        "source": analyse.source,
        "source_libelle": libelles.libelle(libelles.SOURCES_ANALYSE, analyse.source),
        "document_id": analyse.document_id,
        "fichier": analyse.nom_fichier,
        "lien_drive": lien_fichier(analyse.drive_file_id),
        "manques": _manques_out(classes),
        "resultat": ResultatAnalyseOut.model_validate(extraction)
        if extraction is not None and analyse.etat == ETAT_ANALYSE_INCOMPLETE
        else None,
        "ecarts": [
            EcartOut(
                ecart=code,
                ecart_libelle=redaction.libelle,
                comparaison=redaction.comparaison,
                consigne=redaction.consigne,
            )
            for code, redaction in redactions
        ],
        "issues": issues_analyse(
            analyse.etat,
            [redaction for _, redaction in redactions],
            repartition_possible=repartition is not None,
            bloquants=lu is None or any(classe.bloquant for classe in classes),
        ),
        "prix_jeh_defaut": None
        if defaut is None
        else PrixJehDefautOut(
            prix_jeh=defaut.prix_jeh,
            phases=defaut.phases,
            message=rediger_prix_jeh_defaut(defaut.prix_jeh, defaut.phases),
        ),
        "erreur": ErreurAnalyseOut.model_validate(analyse.erreur) if analyse.erreur else None,
        "contexte": analyse.contexte,
        "repartition": repartition,
        "modele": analyse.modele,
        "nb_appels_ia": analyse.nb_appels_ia,
        "duree_analyse_s": analyse_phasage.duree_analyse_s(analyse),
        "applique_le": analyse.applique_le,
        "created_at": analyse.created_at,
        "updated_at": analyse.updated_at,
    }


def avertissement_phases_gratuites(modele: EtudeJsonV7) -> str | None:
    """L'avertissement d'un phasage qui porte des phases **gratuites** sans les marquer
    offertes (GEN-16) : à 0 JEH ou à un prix du JEH nul. Rien n'est refusé — une phase gratuite
    s'imprime « OFFERT » —, mais un 0 saisi par erreur ferait baisser le montant écrit dans
    HubSpot : l'avertissement propose de la marquer offerte. `None` s'il n'y en a aucune."""
    numeros = [str(phase.numero) for phase in modele.phases if phase.gratuite]
    if not numeros:
        return None
    if len(numeros) == 1:
        return (
            f"La phase {numeros[0]} est à 0 € : si elle est gratuite, marquez-la offerte. "
            "Sinon, donnez ses JEH et son prix."
        )
    return (
        f"Les phases {enumeration(numeros)} sont à 0 € : si elles sont gratuites, marquez-les "
        "offertes. Sinon, donnez leurs JEH et leur prix."
    )


def apercu_out(modele: EtudeJsonV7, changements: ChangementsOut | None = None) -> ApercuOut:
    """Aperçu servi à l'écran, à partir du payload projeté (PHA-06), et ce qui change (PHA-09)."""
    return ApercuOut(
        json_etude=modele,
        changements=changements,
        avertissement_phases_gratuites=avertissement_phases_gratuites(modele),
    )


def _repartition_out(proposee: Any, extraction: Any) -> RepartitionOut | None:
    """La saisie de la répartition proposée par le service (`repartition_proposee`), mise en
    forme avec les phases du résultat — ou `None`."""
    if proposee is None:
        return None
    intervenants, lignes = proposee
    return RepartitionOut(
        intervenants=intervenants,
        phases=[
            PhaseRepartitionOut(
                numero=phase.numero, titre=phase.titre, nb_jeh=phase.nb_jeh or 0, intervenants=ligne
            )
            for phase, ligne in zip(extraction.phases, lignes, strict=True)
        ],
    )
