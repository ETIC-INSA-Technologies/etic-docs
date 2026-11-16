"""Contrat public de la carte HubSpot (HUB-01 à HUB-07, cahier §7).

Schémas **propres à la carte**, distincts de ceux de l'admin : ils ne portent que ce que la carte
lit, et `tests/test_contrat_carte.py` le vérifie dans les deux sens — tout champ déclaré par la
carte est servi, tout champ servi est déclaré par la carte. Deux raisons à cette séparation :
chaque ouverture de carte ne transporte que ce qu'elle affiche, et une donnée qu'elle n'affiche
pas — un JSON d'étude non conforme au schéma — ne la fait plus échouer entière.

Les valeurs contrôlées arrivent avec leur libellé (`core/libelles.py`) : la carte n'a aucune table
de traduction à tenir.

Un champ à valeur par défaut est toujours sérialisé : `SORTIE_COMPLETE` (`schemas/common.py`) le
déclare **requis** dans l'OpenAPI, pour que la carte n'ait pas à prévoir l'absence d'un champ qui
ne manque jamais.

Règle structurante : **une transaction sans étude n'est pas une erreur** (HUB-06) — `etude` vaut
`null` et la carte affiche une invitation, pas une erreur rouge.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, computed_field
from pydantic.json_schema import SkipJsonSchema

from app.core import libelles
from app.core.constants import ValiditeIntervenant
from app.core.libelles import libelle
from app.integrations.ia.base import TAILLE_MAX_CONTEXTE
from app.models import AnalysePhasage
from app.schemas.common import SORTIE_COMPLETE
from app.schemas.corrections import (
    CorrectionAnalyseIn,
    CorrectionsContenuIn,
    CorrectionsContenuOut,
)
from app.schemas.document import (
    AvenantsOut,
    DocumentLivrableIn,
    OrigineDocument,
    StatutDocument,
)
from app.schemas.etude import (
    IncoherencePrevue,
    TransactionHubSpotIn,
    VerificationMontantsOut,
)
from app.schemas.etude_json import EtudeJsonV7
from app.schemas.etude_json.v7 import TypeClient
from app.schemas.frais import MontantsHubSpotOut
from app.schemas.generation import AvertissementGenerationOut, TypeGenerableOut
from app.schemas.incoherence import ActionMet10, LigneComparaison, ReparationContenuOut
from app.schemas.phasage import (
    AnalyseBaseOut,
    ChangementsOut,
    DocumentAnalysableOut,
    LancementDocumentIn,
    RepartitionIn,
    avertissement_phases_gratuites,
    champs_analyse,
)
from app.schemas.signature import SignatureDocumentOut


class EtudeCarteOut(BaseModel):
    """Étude rattachée à la transaction : la carte n'en affiche que l'identifiant."""

    model_config = ConfigDict(from_attributes=True)

    #: Identifiant dérivé du nom et du type de contrat de la transaction : `3732`, `41171`.
    numero: str


class FraicheurCarteOut(BaseModel):
    """Fraîcheur du JSON d'étude (MET-08), affichée par HUB-04 : la date de la dernière
    synchronisation HubSpot.

    Lue sur la colonne de la ligne, jamais dans le payload. Le verdict de péremption, que la
    carte n'affiche pas, n'est pas calculé : il coûterait la lecture du seuil paramétré.
    """

    sync_at: datetime


class DocumentCarteOut(AvenantsOut):
    """Document référencé, tel que la carte l'affiche (HUB-01, HUB-02 ; le fichier vit sur le
    Drive, INT-04)."""

    model_config = SORTIE_COMPLETE

    id: int
    nom_fichier: str
    #: Code du type : `CE`, `FA`… La famille a déjà servi à répartir le document par section.
    type_code: str
    #: Le même, tel qu'un humain le lit (§15.29) : `CE AV` pour CEAV — ce que la carte affiche.
    type_code_affiche: str
    #: Code du statut, lu par la carte pour choisir la couleur de l'étiquette.
    statut: StatutDocument
    #: Lien d'ouverture Drive, déduit de l'identifiant de fichier (`services/documents.py`).
    lien_drive: str

    #: Lien d'ouverture du **PDF exporté** (GEN-05, HUB-10), déduit de son identifiant comme
    #: `lien_drive` ; `null` tant qu'aucun export n'a été demandé. GEN-05 veut que la carte
    #: propose « l'ouverture des deux fichiers » : les deux liens arrivent donc ensemble.
    lien_pdf: str | None = None

    #: Ce qui a fait entrer le fichier dans ETIC Docs. Seul un document `genere` s'exporte en
    #: PDF (GEN-05) : c'est ce champ qui décide de l'action « Exporter en PDF » de HUB-10.
    origine: OrigineDocument

    #: Signature électronique (SIG-09) : dernier envoi, suivi par signataire, lien du PDF signé
    #: et actions possibles — « Envoyer en signature », « Annuler l'envoi », « Relancer ». Nul
    #: pour un document qui ne s'envoie pas en signature et n'a jamais été envoyé.
    signature: SignatureDocumentOut | None

    #: « Supprimer » dans le menu « … » (HUB-13, DATA-04) : ni signé, ni en cours de signature
    #: électronique, ni avenant ou RM envoyé — que seul l'admin supprime (§15.38). Comme les
    #: actions de signature, la carte ne le montre qu'avec `write`.
    supprimable: bool

    @computed_field  # type: ignore[prop-decorator]
    @property
    def statut_libelle(self) -> str:
        """Statut tel qu'il s'affiche (`core/libelles.py`)."""
        return libelle(libelles.STATUTS_DOCUMENT, self.statut)


class IntervenantCarteOut(BaseModel):
    """Intervenant tel que la section « Gestion intervenants » l'affiche (HUB-03).

    **Nommé, sans rien stocker** (MET-18, NFR-05) : le JSON d'étude ne porte que l'identifiant
    de contact ; prénom et nom sont lus dans HubSpot au moment de servir la carte
    (`services/noms_intervenants.py`), et aucune autre donnée personnelle n'est servie.

    L'entrée vient du bloc Personnes du JSON d'étude (MET-11) ; s'y ajoute, en fin de liste, tout
    contact qu'un document intervenant désigne (MET-16) sans qu'il figure (ou ne figure plus)
    dans le JSON : un document référencé ne doit disparaître d'aucune vue, et la carte n'a pas à
    rapprocher deux listes pour l'afficher.
    """

    model_config = SORTIE_COMPLETE

    hubspot_contact_id: str
    #: « Prénom Nom » lu dans HubSpot à l'instant. `null` si HubSpot n'a pas répondu à temps,
    #: ou si le contact n'y a ni prénom ni nom : la carte le désigne alors par son identifiant.
    nom: str | None = None
    #: Validité tirée du type de contact HubSpot, lu avec le nom : `valide`, `alumni`, ou
    #: `invalide` pour toute autre valeur. `null` si HubSpot n'a pas répondu à temps ou ne
    #: connaît plus le contact : la carte n'affiche alors rien.
    validite: ValiditeIntervenant | None = None
    #: JEH de l'intervenant, tous phases confondues (`totaux.jeh_par_intervenant`, MET-06).
    #: `null` tant qu'aucun phasage n'est analysé, ou pour un intervenant qu'aucune phase ne
    #: cite : la carte n'affiche alors **rien**, plutôt qu'un zéro qui se lirait comme une
    #: répartition connue et nulle.
    nb_jeh: int | None
    #: Documents intervenants de cette personne (RM, RMAV — MET-16), les plus récents d'abord.
    #: Vide tant qu'elle n'en a aucun.
    documents: list[DocumentCarteOut]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def validite_libelle(self) -> str | None:
        """Validité telle qu'elle s'affiche (`core/libelles.py`) ; `null` sans validité lue."""
        return (
            None
            if self.validite is None
            else libelle(libelles.VALIDITES_INTERVENANT, self.validite)
        )


class LivrableSectionCarteOut(BaseModel):
    """Une ligne de la section « Livrables » (MET-20) : un livrable du JSON d'étude et ses
    documents de livrable (le PVFR).

    `numero` et `nom` sont nuls pour un livrable que des documents désignent encore mais que le
    JSON ne porte plus : la ligne garde ses documents, et la carte n'y propose aucune
    génération — elle serait refusée.
    """

    model_config = SORTIE_COMPLETE

    #: Identifiant du livrable, envoyé tel quel à la génération (`livrable_id`) ; jamais affiché.
    id: str
    #: Numéro L<n> : la position du livrable dans le JSON. `null` : livrable disparu.
    numero: int | None
    nom: str | None
    #: Documents de livrable qui désignent ce livrable, les plus récents d'abord.
    documents: list[DocumentCarteOut]


class CarteDocumentsOut(BaseModel):
    """Documents d'**étude** prêts pour les sections de la carte (§7.1).

    Répartis par famille pour que la carte n'ait aucune règle métier à appliquer :
    « Documents d'étude » lit `commerciaux` + `contractuels` + `autres` (HUB-01),
    « Gestion trésorerie » lit `tresorerie` (HUB-02). La famille vient du référentiel des types
    (`DATABASE.md` §4.3), pas d'une heuristique sur le nom de fichier. Listes vides sans étude.

    Les documents de la famille `intervenant` n'y figurent pas : ils s'affichent **sous leur
    intervenant** (HUB-03, MET-16) et sont donc portés par `CarteContexteOut.intervenants`.
    Ils comptent en revanche dans `total`.
    """

    commerciaux: list[DocumentCarteOut]
    contractuels: list[DocumentCarteOut]
    tresorerie: list[DocumentCarteOut]
    autres: list[DocumentCarteOut]
    #: Nombre de documents référencés pour l'étude, **avant** la limite d'affichage, familles
    #: intervenant comprises.
    total: int
    #: Vrai quand la carte ne reçoit qu'une partie des `total` documents — les plus récents,
    #: bornés par `LIMITE_DOCUMENTS_CARTE`. Elle le signale et renvoie vers l'admin plutôt que
    #: de présenter une liste coupée comme complète.
    tronque: bool


class ContactCiteOut(BaseModel):
    """Un contact HubSpot cité par une incohérence, et son nom lu à l'affichage."""

    hubspot_contact_id: str
    nom: str | None = None


class IncoherenceCarteOut(BaseModel):
    """Incohérence ouverte entre l'étude et sa transaction (§5.1.1), telle que le bandeau de la
    carte l'affiche : un titre (la nature), l'écart côte à côte et la conduite à tenir."""

    id: int
    nature_libelle: str
    comparaison: list[LigneComparaison]
    message: str
    #: Actions que l'incohérence, ouverte, refuse (MET-10, `synchronisation_action.refuse`) : la
    #: carte ferme les fenêtres correspondantes avant même de les ouvrir. Vide pour un livrable
    #: à rattacher, qui se signale sans retirer aucun bouton ; un phasage incohérent n'y met ni
    #: le phasage ni les fenêtres de la génération (aperçu, correction, acompte).
    actions_fermees: list[ActionMet10]
    #: Phasage incohérent qui se répare dans l'onglet Contenu — répartition des JEH, éléments
    #: rattachés à aucune phase (GEN-16) : le bandeau propose son bouton. `null` sinon.
    reparation_contenu: ReparationContenuOut | None
    #: Une correction faite dans HubSpot ne la lève qu'à la synchronisation suivante : le bandeau
    #: propose « Rafraîchir la synchro » dans son alerte.
    resynchronisable: bool
    #: Contacts cités dans les phases sans être associés à la transaction, nommés depuis HubSpot
    #: à l'affichage (MET-18) — `nom` nul si la lecture n'a pas abouti. Vide sinon.
    contacts_a_associer: list[ContactCiteOut]


class CorrectionOut(BaseModel):
    """Correction d'incohérence qu'un utilisateur `eticdocs.write` peut déclencher (§5.1.1).

    L'étude reprend ce que porte HubSpot — elle ne le contredit jamais. `libelle` est le texte
    du bouton, rédigé par le serveur ; `POST /carte/corriger` recalcule la correction et
    l'applique, la carte n'a donc rien d'autre à connaître.
    """

    libelle: str
    #: Identifiants des incohérences ouvertes qu'elle lève : le bandeau place son bouton dans
    #: l'alerte de la première, sous toutes à défaut.
    incoherences_levees: list[int]


class CarteContexteOut(BaseModel):
    """Contexte affiché par la carte pour une transaction (HUB-01, HUB-03 à HUB-06).

    Réponse de l'ouverture de la carte **et** de ses écritures (création d'étude,
    resynchronisation, correction) : la carte applique l'état rendu sans relire le contexte.
    """

    model_config = SORTIE_COMPLETE

    #: `null` si la transaction n'est associée à aucune étude ETIC Docs (HUB-06).
    etude: EtudeCarteOut | None

    #: Fraîcheur du JSON d'étude (MET-08), affichée par l'en-tête (HUB-04). `null` si l'étude
    #: n'a jamais été synchronisée — pas de JSON, ou un JSON sans synchronisation HubSpot —, ou
    #: s'il n'y a pas d'étude : la carte affiche alors « Jamais synchronisée ».
    fraicheur: FraicheurCarteOut | None

    #: Intervenants de la section « Gestion intervenants » (HUB-03), **JEH et documents
    #: compris** : le JSON d'étude donne les personnes et les JEH, la base les documents, et le
    #: serveur les assemble ici pour que la carte n'ait aucun rapprochement à faire. Vide sans
    #: étude, et tant que le JSON ne porte ni intervenant ni document intervenant.
    #:
    #: **Payload non conforme au schéma.** Le payload n'est pas revalidé pour la carte : il est
    #: relu défensivement, et seuls les intervenants qui portent un identifiant de contact
    #: lisible — et les JEH lisibles — sont servis. La carte reste donc entière (documents,
    #: incohérences, fraîcheur) ; la non-conformité se signale et se corrige dans l'admin, qui
    #: valide le payload à chaque lecture (MET-07).
    intervenants: list[IntervenantCarteOut]

    #: Section « Livrables » (MET-20) : une ligne par livrable identifié du JSON d'étude, dans
    #: son ordre, avec ses documents de livrable ; puis les livrables que des documents désignent
    #: encore sans que le JSON les porte. Payload lu défensivement, comme pour `intervenants`.
    #: Vide sans étude.
    livrables: list[LivrableSectionCarteOut]

    #: Lien profond vers la vue de l'étude dans l'admin (HUB-05). Servi aux seuls comptes
    #: `eticdocs.manage` (AUTH-08) — un `read` ou un `write` n'y verrait que sa page de profil —
    #: et `null` sans étude.
    lien_admin: str | None

    #: Droits ETIC Docs du compte ETIC Members lié (AUTH-06), résolus par
    #: `/authz/permissions`, implications comprises (`manage ⇒ write ⇒ read`). Sert **uniquement**
    #: à masquer côté carte les actions d'écriture (sans `write`) : le serveur fait autorité et
    #: refuse de toute façon (`ARCHITECTURE.md` §5.1). Jamais vide : la route exige déjà
    #: `eticdocs.read`.
    permissions: list[str]

    #: Incohérences **ouvertes** entre ETIC Docs et cette transaction (§5.1.1, MET-15) :
    #: identifiant en double, transaction renommée, type de contrat contradictoire. Tant que la
    #: liste n'est pas vide, la carte affiche un bandeau et désactive ses actions d'écriture ;
    #: la correction se fait dans HubSpot, ou par la `correction` proposée. Une vérification qui
    #: n'a pas pu aboutir ne lève rien.
    incoherences: list[IncoherenceCarteOut]

    #: Vérification des montants impossible (§15.37) : ce que HubSpot ne renseigne pas et
    #: qu'un contrôle des montants compare. La carte l'affiche près du bandeau des
    #: incohérences, sans rien désactiver : ce n'est pas une incohérence. `null` si rien ne
    #: manque, sans étude, et pour une convention cadre.
    verification_montants: VerificationMontantsOut | None = None

    #: Correction proposée quand HubSpot est juste et que l'étude doit le suivre : identifiant ou
    #: type de contrat à reprendre, ou étude à rattacher à cette transaction. Servie aux seuls
    #: comptes `eticdocs.write`, qui peuvent l'appliquer ; `null` sinon.
    correction: CorrectionOut | None

    #: Documents d'étude, déjà répartis par section (HUB-01, HUB-02) — ceux des intervenants
    #: sont portés par `intervenants` (HUB-03). Embarqués ici pour que
    #: l'ouverture de la carte tienne en **un seul** aller-retour : chaque appel
    #: `hubspot.fetch()` est relayé par les serveurs de HubSpot et coûte à lui seul une
    #: fraction de seconde, avant même que le backend ne réponde.
    documents: CarteDocumentsOut

    #: Types de documents que la carte peut proposer de générer : **non archivés et dotés d'un
    #: template** (GEN-03, HUB-08, HUB-09). Servis avec le contexte parce qu'un utilisateur
    #: `eticdocs.write` n'a pas accès au référentiel, réservé à `eticdocs.manage` (ADM-03) — et
    #: pour que le menu s'ouvre sans second aller-retour relayé par HubSpot. La `famille` de
    #: chaque type dit quelle section le propose : « Documents d'étude » (HUB-08) ou « Gestion
    #: intervenants » (HUB-09). Vide sans étude : il n'y a alors rien à générer.
    types_generables: list[TypeGenerableOut]

    #: Vrai si le type de contrat de l'étude attend un phasage technique (CE, BC — §5.6). Faux
    #: pour une convention cadre et sans étude : l'onglet Analyse d'une CC suit le parcours
    #: réduit de son analyse, qui ne lit que sa CC, et son onglet Contenu n'en montre que la
    #: synthèse. La carte ne lit `/carte/phasage` qu'au premier affichage de l'onglet.
    phasage_attendu: bool

    #: Vrai si l'app Slack est configurée : l'onglet Intervenants lit alors le lien du canal
    #: des intervenants (`GET /carte/canal-slack`) et propose « Canal Slack » (HUB-14).
    canal_slack_disponible: bool = False

    #: Faux pour le contexte lu en base seule (`GET /carte/contexte?verifier=false`), que la
    #: carte affiche en attendant la vérification de cohérence (§5.1.1) : les incohérences sont
    #: celles déjà connues, sans correction proposée, et les intervenants sans nom. La carte y
    #: masque toute écriture jusqu'au contexte vérifié, qu'elle lit en même temps. Vrai sinon,
    #: écritures comprises : chacune a resynchronisé l'étude, ce qui contrôle sa cohérence.
    verifie: bool = True

    #: Avertissements de la génération que cette réponse conclut (GEN-12) : une diapositive à
    #: reprendre à la main. Vide pour toute autre réponse.
    avertissements: list[AvertissementGenerationOut] = []


class DocumentResumeOut(BaseModel):
    """Document tel que l'aperçu le liste (§7.1) : sa désignation au lieu de son nom et de son
    code, et de `DocumentCarteOut` seulement ce que l'aperçu affiche — ni origine (export), ni
    types d'avenant."""

    model_config = SORTIE_COMPLETE

    id: int
    #: Le document tel que son nom de fichier le désigne, numéro compris (§15.29) : `CE`, `RM2`,
    #: `PVFR L2`, `CE AV1`, `RM2 RU` (`nommage.bloc_affiche`) — le texte du lien de l'aperçu, à la
    #: place du nom de fichier, toujours formé de même. Le numéro de livrable est sa place
    #: actuelle dans le JSON d'étude, comme dans la carte d'étude.
    designation: str
    #: Code du statut, lu par la carte pour choisir la couleur de l'étiquette.
    statut: StatutDocument
    #: Lien d'ouverture Drive, déduit de l'identifiant de fichier (`services/documents.py`).
    lien_drive: str
    #: Lien d'ouverture du PDF exporté (GEN-05) ; `null` tant qu'aucun export n'a été demandé.
    lien_pdf: str | None = None
    #: Document d'origine d'un avenant, pour le ranger dessous (§15.14) ; `null` sinon.
    document_parent_id: int | None = None
    #: Rang de l'avenant parmi ceux de son type au même document d'origine (§15.27) ; `null`
    #: hors avenant, pour une rupture, ou sans parent.
    rang_avenant: int | None = None
    #: Nom (`display_name`) du membre qui a importé ou généré le fichier, lu dans l'annuaire au
    #: moment de servir l'aperçu, jamais stocké (NFR-05) ; `null` sans auteur connu, ou si
    #: l'annuaire ne l'a pas dit : la carte n'affiche rien.
    cree_par_nom: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def statut_libelle(self) -> str:
        """Statut tel qu'il s'affiche (`core/libelles.py`)."""
        return libelle(libelles.STATUTS_DOCUMENT, self.statut)


class DossierDriveCarteOut(BaseModel):
    """Dossier Drive de l'étude (INT-03), ouvert depuis l'onglet Documents de la carte."""

    model_config = SORTIE_COMPLETE

    #: Lien d'ouverture du dossier `Etudes/<identifiant> - <type>` ; `null` tant qu'aucun
    #: document n'y a été déposé — le dossier naît avec le premier dépôt, pas avant.
    lien: str | None


class LienCanalSlackCarteOut(BaseModel):
    """Canal Slack des intervenants désigné par la transaction (HUB-14), lu sans appel à Slack."""

    model_config = SORTIE_COMPLETE

    #: Lien qui ouvre le canal dans Slack ; `null` tant que la transaction n'en désigne aucun.
    lien: str | None


class CanalSlackCarteOut(BaseModel):
    """Bilan de « Canal Slack » (HUB-14) : le canal, créé ou repris, et qui n'a pas pu y entrer.

    Les personnes sont nommées pour que la carte dise qui inviter à la main ; ces noms sont lus
    à l'instant dans HubSpot et ne sont pas conservés (MET-18)."""

    model_config = SORTIE_COMPLETE

    #: Nom du canal, sans `#`.
    nom: str
    #: Lien qui ouvre le canal dans Slack.
    lien: str
    #: Vrai si le canal vient d'être créé ; faux s'il existait déjà.
    cree: bool
    #: Personnes invitées par cette action.
    invites: int
    #: Personnes trouvées déjà membres du canal.
    deja_membres: int
    #: Personnes sans e-mail dans HubSpot, ou qu'aucun membre de l'espace Slack ne porte.
    introuvables: list[str]
    #: Personnes trouvées dont Slack a refusé l'invitation (compte invité, restreint…).
    non_invites: list[str]


class ResumeCarteOut(BaseModel):
    """Aperçu des documents de l'étude, carte de la barre latérale (§7.1, §15.31).

    **Sans HubSpot** : ni vérification de cohérence, ni noms d'intervenants (MET-18) — cette
    carte ne montre ni incohérence ni intervenant, et ne double pas les appels HubSpot de la carte
    d'étude ouverte au même instant. Seuls les noms des auteurs sont lus hors de la base, dans
    l'annuaire ETIC Members (`services/noms_membres.py`).
    """

    model_config = SORTIE_COMPLETE

    #: `null` si la transaction n'est associée à aucune étude ETIC Docs (HUB-06).
    etude: EtudeCarteOut | None

    #: Documents de l'étude, **à plat et plus récents d'abord** : documents d'étude, de chaque
    #: intervenant et de chaque livrable. Ceux de trésorerie (FA, FI, FS), importés de la
    #: comptabilité, n'y sont pas — la borne ne compte qu'eux. Au plus `LIMITE_DOCUMENTS_CARTE`
    #: (`api/v1/carte.py`). Vide sans étude.
    documents: list[DocumentResumeOut]

    #: Lien Drive du PDF du phasage technique (§15.40) : celui de l'unique analyse de l'étude,
    #: quel qu'en soit l'état, que l'aperçu ne dit pas. `null` sans étude, ou tant qu'aucun
    #: phasage n'a été déposé.
    lien_phasage: str | None = None


class RattachementCarteIn(TransactionHubSpotIn, DocumentLivrableIn):
    """Rattachement de documents de livrable à un autre livrable de leur étude, depuis la
    carte (MET-20) : ceux d'un livrable retiré du phasage, en une fois, et le livrable visé."""

    document_ids: list[Annotated[int, Field(ge=1)]] = Field(min_length=1, max_length=50)


class ContexteCarteIn(TransactionHubSpotIn):
    """Corps de « compléter » depuis la carte (PHA-05, HUB-07).

    `TransactionHubSpotIn` plus le contexte complémentaire : la carte ne connaît que
    l'identifiant de transaction, jamais celui de l'étude ETIC Docs. La borne de 4000
    caractères est la même que celle de l'admin et que celle de l'abstraction d'IA —
    déclarée une fois, dans `integrations/ia/base.py`.
    """

    contexte: Annotated[str, Field(min_length=1, max_length=TAILLE_MAX_CONTEXTE)]


class RepartitionCarteIn(TransactionHubSpotIn, RepartitionIn):
    """Corps de « répartir » depuis la carte (PHA-05, HUB-07) : la transaction, et la
    répartition des JEH de chaque phase entre ses intervenants — la forme de l'admin."""


class CorrectionPhasageCarteIn(TransactionHubSpotIn, CorrectionAnalyseIn):
    """Corps de « corriger » l'aperçu d'une analyse depuis la carte (PHA-06, PHA-10) : la
    transaction, et les listes ou la synthèse corrigées — ou la synthèse et le type de client
    d'une convention cadre —, la forme de l'admin."""


class LancementDocumentCarteIn(TransactionHubSpotIn, LancementDocumentIn):
    """Corps du lancement de l'analyse d'un document de l'étude depuis la carte (PHA-08) : la
    transaction, le document, le contexte et la reprise de zéro — la forme de l'admin."""


# --- Aperçu de l'analyse de phasage (HUB-07, PHA-06) ----------------------------------------
#
# L'aperçu montre ce que la confirmation écrirait. Elle ne remplace que les blocs de provenance
# phasage du JSON d'étude — synthèse, phases, livrables, éléments client — et les totaux qu'elle
# recalcule : ce sont exactement les blocs ci-dessous. Les autres (`etude`, `transaction`,
# `dates`, `personnes`, `phasage`, `sync`) ne changent pas, et la carte n'en dit rien.
#
# Schémas dédiés plutôt que les blocs du JSON d'étude (`schemas/etude_json`) : ceux-là sont des
# schémas d'**écriture** — `extra="forbid"`, contraintes de saisie, cohérence des dates — et
# l'admin en dérive ses types. Les relire ici, champ par champ, fait de tout écart un échec de
# validation visible plutôt qu'un `undefined` à l'écran.


class SyntheseCarteOut(BaseModel):
    """Synthèse telle que la confirmation l'écrirait (§5.4.1) : trois textes, ou rien."""

    model_config = ConfigDict(from_attributes=True)

    description: str | None
    objectifs: str | None
    limites: str | None


class IntervenantPhaseCarteOut(BaseModel):
    """Un intervenant d'une phase et **ses** JEH sur cette phase — pas son total (MET-06)."""

    model_config = ConfigDict(from_attributes=True)

    hubspot_contact_id: str
    nb_jeh: int


class PhaseCarteOut(BaseModel):
    """Une phase de l'aperçu. `prix_phase` est calculé par le serveur (MET-06)."""

    model_config = ConfigDict(from_attributes=True)

    numero: int
    titre: str
    description: str | None
    nb_jeh: int
    prix_jeh: float | None
    prix_phase: float | None
    #: Semaines comptées depuis la signature ; les dates en sont calculées une fois la
    #: signature connue, et restent vides avant (MET-06).
    semaine_debut: int | None
    semaine_fin: int | None
    date_debut: date | None
    date_fin: date | None
    #: Répartition des JEH de la phase entre les intervenants de la transaction (PHA-04).
    intervenants: list[IntervenantPhaseCarteOut]
    #: Offerte : comptée dans les JEH, pas dans le prix total ; optionnelle : hors de tout total
    #: (GEN-16).
    offerte: bool
    optionnelle: bool


class ElementCarteOut(BaseModel):
    """Un élément à fournir par le client — et les champs texte d'un livrable.

    La carte affiche les deux listes sous deux titres, avec la même mise en forme. Le livrable
    y ajoute sa phase de rattachement (`LivrableCarteOut`) ; son identifiant (MET-20) n'est
    jamais servi.
    """

    model_config = ConfigDict(from_attributes=True)

    nom: str
    fonctionnalites: str | None
    utilisation: str | None
    ressources: str | None
    format: str | None


class LivrableCarteOut(ElementCarteOut):
    """Un livrable de l'aperçu, avec le numéro de la phase qui le produit (GEN-16)."""

    #: `null` : le livrable n'est rattaché à aucune phase — signalé après application.
    phase: int | None


class ElementClientCarteOut(ElementCarteOut):
    """Un élément à fournir par le client, avec les phases où il est nécessaire (GEN-16)."""

    #: Vide : l'élément n'est rattaché à aucune phase — signalé après application.
    phases: list[int]


class JehIntervenantCarteOut(BaseModel):
    """JEH **calculés** d'un intervenant, toutes phases confondues (MET-06)."""

    model_config = ConfigDict(from_attributes=True)

    hubspot_contact_id: str
    nb_jeh: int


class TotauxCarteOut(BaseModel):
    """Totaux **calculés** de l'aperçu (MET-06) : aucune valeur du document n'y survit."""

    model_config = ConfigDict(from_attributes=True)

    prix_total: float | None
    nb_jeh_total: int
    jeh_par_intervenant: list[JehIntervenantCarteOut]


class ContenuCarteOut(BaseModel):
    """Blocs de provenance phasage d'un JSON d'étude, tels que la carte les affiche.

    Ceux-là, et eux seuls. L'admin reçoit le payload complet (`ApercuOut.json_etude`) parce que
    son écran l'affiche entier ; la carte n'en lit que cette part, et `hubspot.fetch` plafonne à
    1 Mo par requête (§4.5) — un gros phasage n'a aucune raison d'y transporter des blocs que
    personne ne regarde.
    """

    synthese: SyntheseCarteOut
    phases: list[PhaseCarteOut]
    livrables: list[LivrableCarteOut]
    elements_client: list[ElementClientCarteOut]
    totaux: TotauxCarteOut


class ApercuCarteOut(ContenuCarteOut):
    """Aperçu d'une analyse `prete` (PHA-06, HUB-07) : le contenu que la confirmation écrirait.

    Rien n'est écrit tant que l'utilisateur n'a pas confirmé.
    """

    #: Montants que l'application écrira dans la transaction HubSpot (§15.39), annoncés avant
    #: de confirmer.
    montants_hubspot: MontantsHubSpotOut | None = None
    #: Ce qui change dans le JSON et dans HubSpot si l'analyse est appliquée (PHA-09) — la forme
    #: de l'admin : les propriétés HubSpot mises à jour s'y marquent d'un « ! » jaune.
    changements: ChangementsOut | None = None
    #: Type de client tel que la confirmation l'écrirait (GEN-14) — `null` s'il n'est pas dit :
    #: l'éditeur de l'aperçu d'une convention cadre le pré-remplit (§5.6).
    type_client: TypeClient | None = None
    #: Phases à 0 non offertes, à marquer offertes si elles sont gratuites (GEN-16) — rédigé.
    avertissement_phases_gratuites: str | None = None


class ContenuEtudeCarteOut(BaseModel):
    """Contenu **en vigueur** de l'étude — onglet « Contenu » de la carte.

    `contenu: null` n'est pas une erreur : l'étude n'a pas encore de JSON d'étude.
    `corrections` : ce que « Corriger » pré-remplit (GEN-17) ; `null` sans phase à corriger.
    """

    model_config = SORTIE_COMPLETE

    contenu: ContenuCarteOut | None = None
    corrections: CorrectionsContenuOut | None = None


class CorrectionContenuCarteIn(TransactionHubSpotIn, CorrectionsContenuIn):
    """Corps de « Corriger » dans l'onglet « Contenu » (GEN-17) : la transaction, les listes
    corrigées — formes de la fenêtre de génération —, la synthèse, et la confirmation de
    l'avertissement."""

    confirmation: bool = False


class CorrectionContenuCarteOut(ContenuEtudeCarteOut):
    """Le contenu relu après la correction, et les incohérences qu'elle a créées (MET-17)."""

    incoherences_creees: list[IncoherencePrevue] = Field(default_factory=list)


class AnalyseCarteOut(AnalyseBaseOut):
    """État d'une analyse tel que la carte l'affiche — forme rendue par ses six routes (HUB-07).

    Le même état que l'admin (`AnalyseBaseOut`), à deux différences près : l'aperçu, et la
    traçabilité des appels au fournisseur d'IA (PHA-07), qui reste à l'admin et aux logs — la
    carte n'affiche ni le modèle ni le nombre d'appels.
    """

    model_config = SORTIE_COMPLETE

    modele: SkipJsonSchema[str | None] = Field(default=None, exclude=True)
    nb_appels_ia: SkipJsonSchema[int] = Field(default=0, exclude=True)

    #: Renseigné dans le seul état `prete` : ailleurs, il n'y a rien à appliquer, donc rien à
    #: montrer.
    apercu: ApercuCarteOut | None = None


class EtatPhasageCarteOut(BaseModel):
    """Ce que l'étude a comme analyse, pour la carte (HUB-07).

    `analyse: null` n'est **pas** une erreur : une étude qui n'a jamais reçu de phasage est le
    cas de départ, et la carte y affiche une invitation à déposer, pas un message d'échec.
    Ni `phasage_attendu` : la carte le tient du contexte (`CarteContexteOut`), et ne lit cette
    route que si l'étude attend un phasage.
    """

    model_config = SORTIE_COMPLETE

    analyse: AnalyseCarteOut | None = None
    #: Vrai si un dépôt ouvrirait une nouvelle analyse sans en abandonner une autre.
    depot_possible: bool = True
    #: Documents de l'étude dont l'analyse peut se lancer (PHA-08), les plus récents d'abord.
    documents_analysables: list[DocumentAnalysableOut] = Field(default_factory=list)


def contenu_carte_out(modele: EtudeJsonV7) -> ContenuCarteOut:
    """Contenu servi à la carte : les blocs de provenance phasage d'un payload."""
    return ContenuCarteOut(
        synthese=SyntheseCarteOut.model_validate(modele.synthese),
        phases=[PhaseCarteOut.model_validate(phase) for phase in modele.phases],
        livrables=[LivrableCarteOut.model_validate(livrable) for livrable in modele.livrables],
        elements_client=[
            ElementClientCarteOut.model_validate(element) for element in modele.elements_client
        ],
        totaux=TotauxCarteOut.model_validate(modele.totaux),
    )


def apercu_carte_out(
    modele: EtudeJsonV7,
    montants: MontantsHubSpotOut | None = None,
    changements: ChangementsOut | None = None,
) -> ApercuCarteOut:
    """Aperçu servi à la carte, à partir du payload projeté (PHA-06), les montants que son
    application écrira dans HubSpot, et ce qui change (PHA-09)."""
    # Itérer un modèle rend ses champs tels quels, sans sérialisation.
    return ApercuCarteOut(
        **dict(contenu_carte_out(modele)),
        montants_hubspot=montants,
        changements=changements,
        type_client=modele.type_client,
        avertissement_phases_gratuites=avertissement_phases_gratuites(modele),
    )


def analyse_carte_out(
    analyse: AnalysePhasage, apercu: ApercuCarteOut | None = None
) -> AnalyseCarteOut:
    """`AnalyseCarteOut` d'une ligne d'analyse : l'état commun (`champs_analyse`), l'aperçu de
    la carte."""
    return AnalyseCarteOut(**champs_analyse(analyse), apercu=apercu)
