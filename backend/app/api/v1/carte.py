"""Carte HubSpot sur la fiche Transaction — HUB-01 à HUB-06 (cahier §7).

Toutes les routes de ce module sont gardées par `get_principal_carte`, qui **vérifie la
signature HubSpot v3 avant tout traitement métier** (AUTH-03, NFR-01), puis résout la liaison
de compte (AUTH-04/05) et les droits du compte ETIC Members lié (AUTH-06). Un utilisateur non
lié reçoit `account_link_required` (401) avec, dans `details.url_liage`, le lien de connexion
qui le liera (AUTH-05).

Règle propre à cette surface : **une transaction sans étude n'est pas une erreur** (HUB-06).
`/contexte` renvoie alors `etude: null`, pas un 404 — la carte affiche une invitation, jamais un
écran rouge sur une transaction qui n'a simplement pas encore d'étude.

Chaque écriture (création, resynchronisation, correction) rend le **contexte complet** de la
carte, comme `/contexte` : la carte l'applique tel quel, sans second aller-retour relayé par
HubSpot. Il est relu en base — les services ont déjà confronté l'étude à sa transaction —, à
une exception près : les **noms des intervenants**, lus dans HubSpot à chaque contexte servi
et jamais stockés (HUB-03, MET-18, `services/noms_intervenants.py`).

Chaque route reste `async` ; ses accès base — SQLAlchemy est synchrone — passent par
`run_in_threadpool`, construction de la réponse comprise (`EtudeCarteOut` et les relations des
documents se chargent en base à la lecture). La plupart attendent HubSpot (contexte, noms des
intervenants, resynchronisation) ; `/resume` ne lit que la base.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import partial
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.v1.phasage import lancer as lancer_analyse
from app.auth import depot_phasage
from app.auth.deps import Principal, get_principal_carte, get_principal_carte_action
from app.core import chronometrage, libelles
from app.core.asynchrone import ensemble
from app.core.config import get_settings
from app.core.constants import (
    FAMILLE_AUTRE,
    FAMILLE_COMMERCIAL,
    FAMILLE_CONTRACTUEL,
    FAMILLE_TRESORERIE,
    FAMILLES_DOCUMENT,
    PERMISSION_MANAGE,
    PERMISSION_READ,
    PERMISSION_WRITE,
)
from app.core.db import SessionDb
from app.core.errors import conflict, forbidden, not_found
from app.core.horloge import en_utc
from app.core.natures import CIBLE_INTERVENANT, CIBLE_LIVRABLE
from app.core.nombres import est_un_entier
from app.integrations.drive import lien_fichier
from app.models import Document, DossierSignature, Etude, EtudeJson, Incoherence
from app.schemas.carte import (
    AnalyseCarteOut,
    CanalSlackCarteOut,
    CarteContexteOut,
    CarteDocumentsOut,
    ContactCiteOut,
    ContenuEtudeCarteOut,
    ContexteCarteIn,
    CorrectionContenuCarteIn,
    CorrectionContenuCarteOut,
    CorrectionOut,
    CorrectionPhasageCarteIn,
    DocumentCarteOut,
    DocumentResumeOut,
    DossierDriveCarteOut,
    EtatPhasageCarteOut,
    EtudeCarteOut,
    FraicheurCarteOut,
    IncoherenceCarteOut,
    IntervenantCarteOut,
    LancementDocumentCarteIn,
    LienCanalSlackCarteOut,
    LivrableSectionCarteOut,
    RattachementCarteIn,
    RepartitionCarteIn,
    ResumeCarteOut,
    analyse_carte_out,
    contenu_carte_out,
)
from app.schemas.etude import (
    CorrectionTransactionIn,
    DocumentCarteIn,
    IdentifiantTransaction,
    TransactionHubSpotIn,
    VerificationMontantsOut,
)
from app.schemas.frais import FraisCarteIn, FraisCarteLectureIn, FraisOut
from app.schemas.generation import (
    AcompteCarteIn,
    AcompteClientCarteOut,
    AcompteGenerationCarteIn,
    ApercuGenerationCarteIn,
    ApercuGenerationOut,
    AvertissementGenerationOut,
    CorrectionGenerationCarteIn,
    CorrectionGenerationOut,
    ExportPdfCarteIn,
    GenerationCarteIn,
    RecettesGenerationCarteIn,
    SyntheseCcGenerationCarteIn,
    TypeClientCarteIn,
    TypeClientGenerationCarteIn,
    TypeGenerableOut,
)
from app.schemas.phasage import LienDepotOut
from app.schemas.retribution import FenetreRetributionOut, RetributionCarteIn
from app.schemas.signature import ApercuSignatureOut, SignatureCarteIn
from app.services import (
    acompte_client,
    alignement_hubspot,
    analyse_phasage,
    avenants,
    canal_intervenants,
    creation_etude,
    documents,
    etat_phasage,
    etudes,
    etudes_json,
    frais,
    generation,
    incoherences,
    nommage,
    noms_intervenants,
    noms_membres,
    redaction_incoherences,
    retribution,
    suppression_document,
    synchronisation_action,
)
from app.services.generation import correction as correction_generation
from app.services.signature import envoi as envoi_signature
from app.services.signature import sortie as sortie_signature

router = APIRouter(prefix="/carte", tags=["carte"])

Carte = Annotated[Principal, Depends(get_principal_carte)]
#: Principal d'une **action** de la carte : même garde, plus l'anti-rejeu (NFR-09). Toute
#: route d'écriture de ce routeur l'emploie — celles du Lot 2 (génération, phasage,
#: rétribution) comme celles d'aujourd'hui ; un contrôle structurel le vérifie
#: (`tests/test_auth_carte_signature.py`). Les lectures gardent `Carte`.
CarteAction = Annotated[Principal, Depends(get_principal_carte_action)]
DealId = Annotated[IdentifiantTransaction, Query(description="Transaction HubSpot.")]

MESSAGE_SANS_ETUDE = "Aucune étude ETIC Docs n'est encore rattachée à cette transaction."
MESSAGE_SANS_CORRECTION = (
    "Cette correction n'est plus proposée pour cette transaction : l'étude concorde déjà avec "
    "elle, ou la correction n'est plus possible. Rechargez la carte."
)

#: Documents rendus à la carte, au plus : les plus récents d'abord. Au-delà, la réponse porte
#: `tronque` et la carte renvoie vers l'admin, qui pagine.
LIMITE_DOCUMENTS_CARTE = 200


def _exiger(principal: Principal, code: str) -> None:
    """Contrôle de permission des routes de la carte (AUTH-02/AUTH-06).

    Contrôlé ici et non par `require_permission` : la garde de ce routeur est
    `get_principal_carte`, qui porte la vérification de signature ; empiler une seconde
    résolution de principal ferait vérifier la signature deux fois. Le contrôle reste
    **côté serveur** et le `403` porte `required_permission`, comme partout ailleurs.
    """
    if not principal.a_permission(code):
        raise forbidden(required_permission=code)


def _etude_de(db: Session, hubspot_deal_id: str) -> Etude:
    """Étude de la transaction, ou `not_found` — surtout pas `forbidden`.

    La carte branche sa logique sur `error.code` (ARCHITECTURE.md §3.3, §8) : emprunter le code
    d'un refus de permission ferait afficher « Accès refusé » sur une transaction simplement non
    rattachée, et rendrait AUTH-02 et HUB-06 indiscernables côté carte.
    """
    etude = etudes.chercher_par_deal(db, hubspot_deal_id)
    if etude is None:
        raise not_found(MESSAGE_SANS_ETUDE, hubspot_deal_id=hubspot_deal_id)
    return etude


# --- Contexte servi à la carte --------------------------------------------------------------


def _identifiants_intervenants(payload: Any) -> list[str]:
    """Identifiants de contact du bloc Personnes, **tels qu'ils sont stockés**, sans revalidation.

    Un payload non conforme ne fait pas échouer la carte (voir `CarteContexteOut.intervenants`) :
    chaque entrée est lue défensivement, et celle qui ne porte pas d'identifiant de contact
    lisible est écartée plutôt qu'affichée sous un nom inventé.
    """
    personnes = payload.get("personnes") if isinstance(payload, dict) else None
    liste = personnes.get("intervenants") if isinstance(personnes, dict) else None
    if not isinstance(liste, list):
        return []
    return [
        personne["hubspot_contact_id"]
        for personne in liste
        if isinstance(personne, dict)
        and isinstance(personne.get("hubspot_contact_id"), str)
        and personne["hubspot_contact_id"]
    ]


def _jeh_par_intervenant(payload: Any) -> dict[str, int]:
    """JEH calculés par intervenant (`totaux.jeh_par_intervenant`, MET-06), lus défensivement.

    Relu du payload plutôt que recalculé : `schemas/etude_json` reconstruit ce bloc à chaque
    validation, et le refaire ici en ferait une seconde définition du même calcul.

    Un intervenant absent de ce bloc n'a **pas** de JEH connus — l'analyse du phasage ne l'a pas
    encore renseigné, ou aucune phase ne le cite : il est absent du résultat, et la carte
    n'affiche rien. Un `0` se lirait comme une répartition connue et nulle.
    """
    totaux = payload.get("totaux") if isinstance(payload, dict) else None
    liste = totaux.get("jeh_par_intervenant") if isinstance(totaux, dict) else None
    if not isinstance(liste, list):
        return {}
    return {
        entree["hubspot_contact_id"]: entree["nb_jeh"]
        for entree in liste
        if isinstance(entree, dict)
        and isinstance(entree.get("hubspot_contact_id"), str)
        and entree["hubspot_contact_id"]
        and est_un_entier(entree.get("nb_jeh"))
    }


#: Construction d'un document servi, ses lectures faites (`_sortie_documents`).
SortieDocument = Callable[[Document], DocumentCarteOut]


def _intervenants_out(
    payload: Any, documents_intervenant: Sequence[Document], sortir: SortieDocument
) -> list[IntervenantCarteOut]:
    """Section « Gestion intervenants » (HUB-03) : les personnes, leurs JEH, leurs documents.

    Le rapprochement est fait ici, une fois : la carte reçoit chaque intervenant avec ce qu'elle
    affiche sous lui (MET-16) et n'a aucune liste à recouper.

    L'ordre est celui du JSON d'étude ; viennent ensuite les contacts qu'un document intervenant
    désigne sans figurer (ou sans figurer encore) dans le bloc Personnes — un intervenant
    dissocié de la transaction depuis l'import de son RM. Les masquer ferait disparaître de la
    carte un document pourtant référencé.
    """
    jeh = _jeh_par_intervenant(payload)
    par_contact: dict[str, list[DocumentCarteOut]] = {}
    for ligne in documents_intervenant:
        # MET-16 : le type de ce document a l'intervenant pour cible, il en désigne un. La base
        # ne peut pas l'imposer (`models/document.py`) ; un document qui n'en désigne aucun
        # n'est affichable sous personne, et `_documents_out` le fait compter comme écarté.
        if ligne.hubspot_contact_id:
            par_contact.setdefault(ligne.hubspot_contact_id, []).append(sortir(ligne))
    return [
        IntervenantCarteOut(
            hubspot_contact_id=contact,
            nb_jeh=jeh.get(contact),
            documents=par_contact.get(contact, []),
        )
        for contact in dict.fromkeys([*_identifiants_intervenants(payload), *par_contact])
    ]


def _fraicheur_out(ligne: EtudeJson | None) -> FraicheurCarteOut | None:
    """Fraîcheur affichée par l'en-tête ; `None` sans JSON ou sans synchronisation."""
    if ligne is None or ligne.sync_at is None:
        return None
    return FraicheurCarteOut(sync_at=en_utc(ligne.sync_at))


def _document_out(
    document: Document, *, dossiers: Mapping[int, DossierSignature]
) -> DocumentCarteOut:
    dossier = dossiers.get(document.id)
    return DocumentCarteOut(
        id=document.id,
        nom_fichier=document.nom_fichier,
        type_code=document.type_document.code,
        type_code_affiche=document.type_document.code_affiche,
        statut=document.statut,  # type: ignore[arg-type]
        lien_drive=documents.lien_drive(document.drive_file_id),
        lien_pdf=documents.lien_pdf(document),
        origine=document.origine,  # type: ignore[arg-type]
        signature=sortie_signature.signature_out(document, dossier),
        supprimable=documents.supprimable(document, dossier),
        **avenants.champs_sortie(document),
    )


def _sortie_documents(db: Session, lignes: Sequence[Document]) -> SortieDocument:
    """La construction des documents servis, leurs dossiers de signature lus en une fois (SIG-09).
    Les actions de signature ne dépendent que de l'état : la carte ne les montre qu'avec
    `eticdocs.write` (`ecritureOuverte`), et les routes l'exigent."""
    dossiers = sortie_signature.derniers_dossiers(db, (ligne.id for ligne in lignes))
    return partial(_document_out, dossiers=dossiers)


def _repartir(
    lignes: Sequence[Document],
) -> tuple[list[Document], list[Document], dict[str, list[Document]]]:
    """Documents lus, répartis entre leurs intervenants, leurs livrables et les sections d'étude.

    Un document dont le type a l'intervenant pour **cible** (MET-16) se range sous son
    intervenant, un document de livrable (MET-20) sous son livrable ; les autres, par famille du
    référentiel des types (`DATABASE.md` §4.3) — ce que la famille pilote encore : la section
    de la carte où un document s'affiche.

    Les cinq familles sont toujours présentes, fût-ce vides : la répartition qui suit n'a pas à
    savoir laquelle a des documents. Un `CHECK` de la base ferme le domaine de `famille`.
    """
    intervenants: list[Document] = []
    livrables: list[Document] = []
    par_famille: dict[str, list[Document]] = {famille: [] for famille in FAMILLES_DOCUMENT}
    for ligne in lignes:
        cible = ligne.type_document.cible
        if cible == CIBLE_INTERVENANT:
            intervenants.append(ligne)
        elif cible == CIBLE_LIVRABLE:
            livrables.append(ligne)
        else:
            par_famille[ligne.type_document.famille].append(ligne)
    return intervenants, livrables, par_famille


def _livrables_out(
    payload: Any, documents_livrable: Sequence[Document], sortir: SortieDocument
) -> list[LivrableSectionCarteOut]:
    """Section « Livrables » (MET-20) : chaque livrable du JSON et ses documents de livrable.

    Le JSON est lu défensivement, comme pour les intervenants : seuls les livrables qui portent
    un identifiant lisible ont une ligne. Viennent ensuite, sans numéro ni nom, les livrables
    que des documents désignent encore sans que le JSON les porte — l'orphelin reste visible.
    """
    par_livrable: dict[str, list[DocumentCarteOut]] = {}
    for ligne in documents_livrable:
        # MET-20 : un document de livrable en désigne un ; la base ne peut pas l'imposer, et un
        # document qui n'en désigne aucun fait annoncer une liste incomplète (`_documents_out`).
        if ligne.livrable_id:
            par_livrable.setdefault(ligne.livrable_id, []).append(sortir(ligne))
    liste = payload.get("livrables") if isinstance(payload, dict) else None
    sortie: list[LivrableSectionCarteOut] = []
    for numero, livrable in enumerate(liste if isinstance(liste, list) else [], start=1):
        if not isinstance(livrable, dict) or not isinstance(livrable.get("id"), str):
            continue
        nom = livrable.get("nom")
        sortie.append(
            LivrableSectionCarteOut(
                id=livrable["id"],
                numero=numero,
                nom=nom if isinstance(nom, str) else None,
                documents=par_livrable.pop(livrable["id"], []),
            )
        )
    sortie.extend(
        LivrableSectionCarteOut(id=identifiant, numero=None, nom=None, documents=documents)
        for identifiant, documents in par_livrable.items()
    )
    return sortie


def _documents_out(
    par_famille: Mapping[str, list[Document]],
    *,
    sortir: SortieDocument,
    total: int,
    intervenants: Sequence[IntervenantCarteOut],
    livrables: Sequence[LivrableSectionCarteOut] = (),
) -> CarteDocumentsOut:
    """Documents d'étude répartis par section (HUB-01, HUB-02), intervenants exclus (HUB-03).

    Le classement vient du référentiel des types : la carte n'applique aucune règle.

    `tronque` compare `total` aux documents **effectivement servis** — sections et intervenants
    confondus —, et non aux lignes lues : un document que la carte ne peut afficher nulle part
    lui fait annoncer une liste incomplète, au lieu de le perdre en silence.
    """
    sections = {
        famille: [sortir(ligne) for ligne in par_famille[famille]]
        for famille in (
            FAMILLE_COMMERCIAL,
            FAMILLE_CONTRACTUEL,
            FAMILLE_TRESORERIE,
            FAMILLE_AUTRE,
        )
    }
    rendus = (
        sum(len(liste) for liste in sections.values())
        + sum(len(intervenant.documents) for intervenant in intervenants)
        + sum(len(livrable.documents) for livrable in livrables)
    )
    return CarteDocumentsOut(
        commerciaux=sections[FAMILLE_COMMERCIAL],
        contractuels=sections[FAMILLE_CONTRACTUEL],
        tresorerie=sections[FAMILLE_TRESORERIE],
        autres=sections[FAMILLE_AUTRE],
        total=total,
        tronque=total > rendus,
    )


def _sans_document() -> CarteDocumentsOut:
    """Documents d'une transaction sans étude : rien à lire."""
    return CarteDocumentsOut(
        commerciaux=[], contractuels=[], tresorerie=[], autres=[], total=0, tronque=False
    )


def _incoherence_out(incoherence: Incoherence) -> IncoherenceCarteOut:
    texte = incoherences.redaction(incoherence)
    details = incoherence.details or {}
    return IncoherenceCarteOut(
        id=incoherence.id,
        nature_libelle=libelles.libelle_incoherence(incoherence.nature, details),
        comparaison=texte.comparaison,
        message=texte.message,
        actions_fermees=synchronisation_action.actions_fermees(incoherence.nature),  # type: ignore[arg-type]
        reparation_contenu=incoherences.reparation_contenu(texte),
        destination=texte.destination,
        resynchronisable=texte.resynchronisable,
        # Nommés avec les intervenants : par `_contexte_out` (contexte vérifié), par
        # `_identifier` (écritures).
        contacts_a_associer=[
            ContactCiteOut(hubspot_contact_id=contact)
            for contact in redaction_incoherences.contacts_a_associer(incoherence.nature, details)
        ],
    )


def _contacts_cites(incoherences_: Iterable[IncoherenceCarteOut]) -> list[str]:
    """Les contacts que les incohérences servies citent sans qu'ils soient intervenants."""
    return [
        contact.hubspot_contact_id
        for incoherence in incoherences_
        for contact in incoherence.contacts_a_associer
    ]


def _nommes(
    incoherences_: Sequence[IncoherenceCarteOut],
    identites: Mapping[str, noms_intervenants.IdentiteIntervenant],
) -> list[IncoherenceCarteOut]:
    """Copies des incohérences dont les contacts cités portent leur nom lu dans HubSpot."""

    def nomme(contact: ContactCiteOut) -> ContactCiteOut:
        lu = identites.get(contact.hubspot_contact_id)
        return contact.model_copy(update={"nom": None if lu is None else lu.nom})

    return [
        incoherence.model_copy(
            update={"contacts_a_associer": [nomme(c) for c in incoherence.contacts_a_associer]}
        )
        if incoherence.contacts_a_associer
        else incoherence
        for incoherence in incoherences_
    ]


def _correction_proposable(principal: Principal, ouvertes: Sequence[Incoherence]) -> bool:
    """Vrai s'il y a une correction à chercher : des incohérences ouvertes, et un compte qui
    peut l'appliquer (`eticdocs.write`). Sinon, rien n'est lu en base."""
    return bool(ouvertes) and principal.a_permission(PERMISSION_WRITE)


def _corrections_out(
    db: Session, lecture: _LectureContexte, ouvertes: Sequence[Incoherence]
) -> list[CorrectionOut]:
    """Corrections proposées, sur l'étude et le JSON déjà lus. Sans garde : l'appelant teste
    `_correction_proposable`."""
    return [
        CorrectionOut(
            action=correction.action,
            libelle=correction.libelle,
            detail=correction.detail,
            incoherences_levees=list(correction.levees),
        )
        for correction in alignement_hubspot.proposer_corrections(
            db, etude=lecture.etude, ligne_json=lecture.ligne_json, ouvertes=ouvertes
        )
    ]


@dataclass(frozen=True)
class _LectureContexte:
    """Ce que le contexte de la carte lit en base, incohérences et correction exceptées."""

    etude: Etude | None
    #: JSON de l'étude : il sert aussi à la correction proposée (alignement des montants).
    ligne_json: EtudeJson | None = None
    fraicheur: FraicheurCarteOut | None = None
    intervenants: list[IntervenantCarteOut] = field(default_factory=list)
    livrables: list[LivrableSectionCarteOut] = field(default_factory=list)
    documents: CarteDocumentsOut = field(default_factory=_sans_document)
    types_generables: list[TypeGenerableOut] = field(default_factory=list)
    verification_montants: VerificationMontantsOut | None = None
    contexte_manquant: bool = False


def _lire_contexte(db: Session, hubspot_deal_id: str) -> _LectureContexte:
    """L'étude de la transaction et ce que la carte en affiche, lus en base.

    Sans étude, rien n'est lu de plus : ni JSON, ni documents (HUB-06), ni types générables —
    une transaction sans étude n'a rien à générer.

    Le JSON et les documents sont lus **une fois** et servent deux fois : le JSON donne la
    fraîcheur (HUB-04) et les intervenants avec leurs JEH (HUB-03), les documents se répartissent
    entre les sections d'étude (HUB-01, HUB-02) et leur intervenant (MET-16).
    """
    etude = etudes.chercher_par_deal(db, hubspot_deal_id)
    if etude is None:
        return _LectureContexte(etude=None)
    ligne = etudes_json.chercher(db, etude.id)
    payload = None if ligne is None else ligne.payload
    lignes, total = documents.lister(db, etude_id=etude.id, limit=LIMITE_DOCUMENTS_CARTE)
    sortir = _sortie_documents(db, lignes)
    documents_intervenant, documents_livrable, par_famille = _repartir(lignes)
    intervenants = _intervenants_out(payload, documents_intervenant, sortir)
    livrables = _livrables_out(payload, documents_livrable, sortir)
    return _LectureContexte(
        etude=etude,
        ligne_json=ligne,
        fraicheur=_fraicheur_out(ligne),
        intervenants=intervenants,
        livrables=livrables,
        documents=_documents_out(
            par_famille,
            sortir=sortir,
            total=total,
            intervenants=intervenants,
            livrables=livrables,
        ),
        types_generables=generation.types_generables(db, etude.type_contrat),
        verification_montants=etudes_json.verification_montants(payload),
        contexte_manquant=etudes_json.contexte_manquant(payload),
    )


def _contexte_out(
    principal: Principal,
    lecture: _LectureContexte,
    ouvertes: Sequence[Incoherence],
    corrections: list[CorrectionOut],
    identites: Mapping[str, noms_intervenants.IdentiteIntervenant] | None = None,
    *,
    verifie: bool = True,
) -> CarteContexteOut:
    """Contexte complet de la carte, construit sans lecture : la base est déjà lue
    (`_lire_contexte`, `_corrections_out`) et les incohérences ouvertes, connues.

    `identites` : nom et validité des intervenants et des contacts que les incohérences citent,
    s'ils sont déjà connus (sinon `nom` et `validite` restent `null`). `verifie` : faux pour le
    contexte lu en base seule."""
    etude = lecture.etude
    # Dans l'ordre où les traiter : celle qui bloque le plus d'abord (`ORDRE_DE_TRAITEMENT`).
    servies = [
        _incoherence_out(incoherence)
        for incoherence in sorted(
            ouvertes, key=lambda inc: incoherences.rang_de_traitement(inc.nature)
        )
    ]
    return CarteContexteOut(
        etude=None if etude is None else EtudeCarteOut.model_validate(etude),
        fraicheur=lecture.fraicheur,
        intervenants=_identifies(lecture.intervenants, identites or {}),
        livrables=lecture.livrables,
        lien_admin=etudes.lien_admin(etude.id)
        if etude is not None and principal.a_permission(PERMISSION_MANAGE)
        else None,
        permissions=sorted(principal.permissions_effectives),
        incoherences=servies if identites is None else _nommes(servies, identites),
        verification_montants=lecture.verification_montants,
        corrections=corrections,
        documents=lecture.documents,
        types_generables=lecture.types_generables,
        phasage_attendu=etude is not None and analyse_phasage.attend_un_phasage(etude),
        contexte_manquant=lecture.contexte_manquant,
        canal_slack_disponible=get_settings().slack_disponible,
        verifie=verifie,
    )


def _lire_en_base(
    db: Session, hubspot_deal_id: str
) -> tuple[_LectureContexte, Sequence[Incoherence]]:
    """Le contexte et les incohérences déjà connues, lus en base en un seul passage
    (`GET /carte/contexte?verifier=false`)."""
    return (
        _lire_contexte(db, hubspot_deal_id),
        incoherences.ouvertes_pour_transaction(db, hubspot_deal_id),
    )


def _contexte_apres_ecriture(
    db: Session, principal: Principal, hubspot_deal_id: str
) -> CarteContexteOut:
    """Contexte rendu par une écriture : relu en base, sans relire la transaction."""
    lecture = _lire_contexte(db, hubspot_deal_id)
    ouvertes = incoherences.ouvertes_pour_transaction(db, hubspot_deal_id)
    corrections = (
        _corrections_out(db, lecture, ouvertes)
        if _correction_proposable(principal, ouvertes)
        else []
    )
    return _contexte_out(principal, lecture, ouvertes, corrections)


async def _identifier(request: Request, contexte: CarteContexteOut) -> CarteContexteOut:
    """Nomme les intervenants du contexte et dit leur validité, et nomme les contacts que ses
    incohérences citent, lus dans HubSpot à l'instant, en une lecture (HUB-03, MET-18).

    Appliqué à **chaque** contexte servi, écritures comprises : la carte remplace son contexte
    en bloc, et un contexte sans noms les effacerait de l'écran. Jamais levant — HubSpot
    indisponible, `nom` et `validite` restent `null` et la carte affiche l'identifiant.
    """
    identites = await _lire_identites(
        request,
        [
            *(intervenant.hubspot_contact_id for intervenant in contexte.intervenants),
            *_contacts_cites(contexte.incoherences),
        ],
    )
    return contexte.model_copy(
        update={
            "intervenants": _identifies(contexte.intervenants, identites),
            "incoherences": _nommes(contexte.incoherences, identites),
        }
    )


async def _lire_identites(
    request: Request, contacts: Sequence[str]
) -> dict[str, noms_intervenants.IdentiteIntervenant]:
    """Nom et validité de ces contacts dans HubSpot — les intervenants, et ceux que les
    incohérences citent —, en une lecture, sans appel s'il n'y en a aucun."""
    if not contacts:
        return {}
    # Mesure nommée « noms » : l'en-tête Server-Timing reste stable.
    with chronometrage.mesurer(request, "noms"):
        return await noms_intervenants.lire(contacts)


def _identifies(
    intervenants: Sequence[IntervenantCarteOut],
    identites: Mapping[str, noms_intervenants.IdentiteIntervenant],
) -> list[IntervenantCarteOut]:
    """Copies des intervenants porteuses de leur nom et de leur validité ; les originaux ne
    sont pas modifiés."""

    def copie(intervenant: IntervenantCarteOut) -> IntervenantCarteOut:
        lu = identites.get(intervenant.hubspot_contact_id)
        if lu is None:
            return intervenant.model_copy(update={"nom": None, "validite": None})
        return intervenant.model_copy(update={"nom": lu.nom, "validite": lu.validite})

    return [copie(intervenant) for intervenant in intervenants]


# --- Routes ---------------------------------------------------------------------------------


@router.get("/contexte", summary="Contexte de la carte pour une transaction (HUB-01/05/06)")
async def contexte(
    db: SessionDb,
    principal: Carte,
    request: Request,
    hubspot_deal_id: DealId,
    verifier: Annotated[
        bool,
        Query(description="Faux : contexte lu en base seule, sans vérification ni HubSpot."),
    ] = True,
) -> CarteContexteOut:
    """État vide explicite si la transaction n'a pas d'étude (HUB-06), jamais une erreur.

    Lire l'étude d'une transaction reste une lecture d'ETIC Docs : elle exige `eticdocs.read`.
    Un membre lié mais sans droit sur ETIC Docs n'a pas à voir le contenu des études.

    L'ouverture de la carte **vérifie la cohérence** de l'étude avec sa transaction (§5.1.1) :
    une incohérence est ouverte ou levée ici, et journalisée. C'est la seule écriture de cette
    lecture, et elle ne la fait jamais échouer — HubSpot indisponible, les incohérences déjà
    connues sont rendues telles quelles.

    La réponse **embarque les documents** (HUB-01, HUB-02) : la carte s'ouvre en un seul
    aller-retour, chaque appel étant relayé par HubSpot et repassant par la signature, la
    liaison et les droits.

    Ses deux lectures HubSpot — la transaction pour la cohérence, les noms des intervenants —
    sont **simultanées** : les intervenants viennent du JSON d'étude, que la cohérence ne
    modifie pas. Rien ne part avant `_exiger` ni avant les droits qu'il contrôle : un appelant
    refusé ne fait lire ni la base ni HubSpot. Seule la vérification de cohérence touche la
    session pendant ce temps (la lecture des noms n'accède pas à la base). La sortie n'est
    construite qu'une fois tout connu ; la correction n'est cherchée en base que si elle est
    proposable (`_correction_proposable`).

    `verifier=false` : le même contexte lu **en base seule** (`verifie: false`), que la carte
    demande en même temps pour s'afficher sans attendre HubSpot — incohérences déjà connues, ni
    correction ni noms d'intervenants. Il n'écrit rien et n'ouvre aucune écriture : la carte les
    masque jusqu'au contexte vérifié.
    """
    _exiger(principal, PERMISSION_READ)

    if not verifier:
        with chronometrage.mesurer(request, "lecture"):
            lecture, connues = await run_in_threadpool(_lire_en_base, db, hubspot_deal_id)
        return _contexte_out(principal, lecture, connues, [], verifie=False)

    with chronometrage.mesurer(request, "lecture"):
        lecture, connues = await run_in_threadpool(_lire_en_base, db, hubspot_deal_id)

    async def verifier_coherence() -> Sequence[Incoherence]:
        with chronometrage.mesurer(request, "coherence"):
            return await etudes.verifier_pour_carte(
                db, hubspot_deal_id=hubspot_deal_id, etude=lecture.etude, request=request
            )

    # Les contacts cités le sont par un contenu incohérent, que la vérification ne touche pas
    # (elle ne revoit que l'identité) : lus avec les intervenants, pendant qu'elle tourne.
    contacts = [
        *(intervenant.hubspot_contact_id for intervenant in lecture.intervenants),
        *(
            contact
            for incoherence in connues
            for contact in redaction_incoherences.contacts_a_associer(
                incoherence.nature, incoherence.details or {}
            )
        ),
    ]
    ouvertes, identites = await ensemble(verifier_coherence(), _lire_identites(request, contacts))
    corrections: list[CorrectionOut] = []
    if _correction_proposable(principal, ouvertes):
        with chronometrage.mesurer(request, "correction"):
            corrections = await run_in_threadpool(_corrections_out, db, lecture, ouvertes)
    return _contexte_out(principal, lecture, ouvertes, corrections, identites)


def _documents_resume(db: Session, hubspot_deal_id: str) -> tuple[Etude | None, list[Document]]:
    """L'étude de la transaction et ses documents hors trésorerie, plus récents d'abord.

    La trésorerie est exclue dans la requête (`documents.plus_recents`) : la borne ne compte que
    ce qui s'affiche.
    """
    etude = etudes.chercher_par_deal(db, hubspot_deal_id)
    if etude is None:
        return None, []
    lignes = documents.plus_recents(
        db, etude_id=etude.id, sauf_famille=FAMILLE_TRESORERIE, limit=LIMITE_DOCUMENTS_CARTE
    )
    return etude, list(lignes)


def _resume_out(
    db: Session, etude: Etude, lignes: Sequence[Document], auteurs: Mapping[str, str]
) -> ResumeCarteOut:
    """Aperçu des documents : l'étude, ses documents (`_documents_resume`) avec le nom de leur
    auteur, et le PDF de son phasage technique (§15.40).

    Ni total ni types d'avenant, que l'aperçu n'affiche pas. Le JSON d'étude n'est lu que si un
    document désigne un livrable, pour son numéro.
    """
    livrables = (
        documents.livrables_des_etudes(db, [etude.id])
        if any(ligne.livrable_id for ligne in lignes)
        else {}
    )

    def _sortie(ligne: Document) -> DocumentResumeOut:
        rang = avenants.rang_avenant(ligne)
        numero_livrable, _ = livrables.get((etude.id, ligne.livrable_id or ""), (None, None))
        return DocumentResumeOut(
            id=ligne.id,
            designation=nommage.bloc_affiche(ligne, rang=rang, numero_livrable=numero_livrable),
            statut=ligne.statut,  # type: ignore[arg-type]
            lien_drive=documents.lien_drive(ligne.drive_file_id),
            lien_pdf=documents.lien_pdf(ligne),
            document_parent_id=ligne.document_parent_id,
            rang_avenant=rang,
            cree_par_nom=auteurs.get(ligne.cree_par or ""),
        )

    pdf_phasage = analyse_phasage.pdf_de_l_etude(db, etude.id)
    return ResumeCarteOut(
        etude=EtudeCarteOut.model_validate(etude),
        documents=[_sortie(ligne) for ligne in lignes],
        lien_phasage=None if pdf_phasage is None else lien_fichier(pdf_phasage),
    )


@router.get("/resume", summary="Aperçu des documents de l'étude d'une transaction (§7.1)")
async def resume(
    db: SessionDb, principal: Carte, request: Request, hubspot_deal_id: DealId
) -> ResumeCarteOut:
    """Carte de la barre latérale : l'étude et ses documents, lus en base, et le nom de leurs
    auteurs, lu dans l'annuaire ETIC Members (jamais levant, `services/noms_membres.py`).

    Aucun appel à HubSpot : ni vérification de cohérence — la carte d'étude la fait à la même
    ouverture de fiche —, ni noms d'intervenants (MET-18), que cette carte n'affiche pas. Une
    transaction sans étude rend `etude: null` (HUB-06), jamais une erreur.
    """
    _exiger(principal, PERMISSION_READ)
    with chronometrage.mesurer(request, "lecture"):
        etude, lignes = await run_in_threadpool(_documents_resume, db, hubspot_deal_id)
    if etude is None:
        return ResumeCarteOut(etude=None, documents=[])
    with chronometrage.mesurer(request, "auteurs"):
        auteurs = await noms_membres.lire(ligne.cree_par for ligne in lignes)
    with chronometrage.mesurer(request, "sortie"):
        sortie = await run_in_threadpool(_resume_out, db, etude, lignes, auteurs)
    return sortie


@router.get("/dossier-drive", summary="Lien du dossier Drive de l'étude d'une transaction")
async def dossier_drive(
    db: SessionDb, principal: Carte, request: Request, hubspot_deal_id: DealId
) -> DossierDriveCarteOut:
    """Dossier `Etudes/<identifiant> - <type>` de l'étude (INT-03), **cherché, jamais créé**.

    Route distincte de `/contexte` : l'identifiant du dossier n'est pas en base, il se résout
    par une recherche Drive, que l'ouverture de la carte ne doit ni attendre ni voir échouer. La
    carte l'appelle après son contexte, si l'étude a des documents, et de nouveau quand leur
    nombre change tant que le dossier manque (`hooks/useDossierDrive.ts`).
    """
    _exiger(principal, PERMISSION_READ)
    with chronometrage.mesurer(request, "lecture"):
        etude = await run_in_threadpool(_etude_de, db, hubspot_deal_id)
    with chronometrage.mesurer(request, "drive"):
        lien = await documents.lien_dossier_etude(etude)
    return DossierDriveCarteOut(lien=lien)


@router.post(
    "/etudes",
    status_code=status.HTTP_201_CREATED,
    summary="Crée l'étude de la transaction affichée (§5.1.1)",
)
async def creer_etude(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: TransactionHubSpotIn,
) -> CarteContexteOut:
    """Création depuis l'état vide de la carte (HUB-06) — `eticdocs.write` requis.

    Même service que l'admin : nom, type de contrat et identifiant sont lus dans HubSpot.
    """
    _exiger(principal, PERMISSION_WRITE)
    with chronometrage.mesurer(request, "creation"):
        await creation_etude.creer(
            db, hubspot_deal_id=donnees.hubspot_deal_id, principal=principal, request=request
        )
    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(
            _contexte_apres_ecriture, db, principal, donnees.hubspot_deal_id
        )
    sortie = await _identifier(request, sortie)
    return sortie


@router.post("/resynchroniser", summary="« Rafraîchir la synchro » (HUB-04, MET-09)")
async def resynchroniser(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: TransactionHubSpotIn,
) -> CarteContexteOut:
    """Resynchronise le JSON d'étude depuis HubSpot et rend le contexte, fraîcheur à jour (MET-09).

    `eticdocs.write` requis, comme toute écriture de la carte (AUTH-06).
    """
    _exiger(principal, PERMISSION_WRITE)

    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    with chronometrage.mesurer(request, "resynchronisation"):
        await etudes_json.resynchroniser(
            db, etude_id=etude.id, principal=principal, journaliser=True, request=request
        )
    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(
            _contexte_apres_ecriture, db, principal, donnees.hubspot_deal_id
        )
    sortie = await _identifier(request, sortie)
    return sortie


@router.post(
    "/corriger",
    summary="Applique la correction d'incohérence proposée par la carte (§5.1.1)",
)
async def corriger(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: CorrectionTransactionIn,
) -> CarteContexteOut:
    """Lève une incohérence dans le sens choisi : l'étude suit HubSpot, ou HubSpot reçoit ce
    que porte l'étude.

    `eticdocs.write` requis, comme toute écriture de la carte : HubSpot est souvent mal renseigné
    à la création, et la correction doit rester à portée de qui suit l'étude. La carte ne
    transmet que la transaction et l'`action` choisie parmi `CarteContexteOut.corrections` : le
    serveur **recalcule** les corrections proposées et applique celle-là —

    - **aligner** l'étude sur sa transaction : identifiant, type de contrat et convention cadre
      sont relus dans HubSpot ;
    - **rattacher** à cette transaction l'étude dont elle dérive l'identifiant, quand la
      transaction qui la portait ne la désigne plus. Refusé tant que l'autre transaction
      revendique l'étude : c'est alors à HubSpot de trancher ;
    - **aligner les montants** : HubSpot étant le seul stockage des montants (§15.39) — le prix
      et les JEH des phases facturées, les frais en pourcentage et le montant recalculé ;
    - **écrire le type** de contrat de l'étude dans HubSpot, quand le nom de la transaction le
      permet ;
    - **écrire les dates** et la garantie corrigées dans le JSON d'étude dans HubSpot.

    Correction qui n'est pas (ou plus) proposée : `conflict`.
    """
    _exiger(principal, PERMISSION_WRITE)

    hubspot_deal_id = donnees.hubspot_deal_id
    correction = await run_in_threadpool(
        alignement_hubspot.correction_choisie, db, hubspot_deal_id, donnees.action
    )
    if correction is None:
        raise conflict(MESSAGE_SANS_CORRECTION, hubspot_deal_id=hubspot_deal_id)

    with chronometrage.mesurer(request, "correction"):
        await alignement_hubspot.appliquer(
            db,
            hubspot_deal_id=hubspot_deal_id,
            correction=correction,
            principal=principal,
            request=request,
        )
    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(_contexte_apres_ecriture, db, principal, hubspot_deal_id)
    sortie = await _identifier(request, sortie)
    return sortie


def _contenu_out(db: Session, hubspot_deal_id: str) -> ContenuEtudeCarteOut:
    etude = _etude_de(db, hubspot_deal_id)
    contenu = correction_generation.contenu_en_vigueur(db, etude)
    if contenu is None:
        return ContenuEtudeCarteOut(contenu=None)
    return ContenuEtudeCarteOut(**_contenu_de(contenu))


def _contenu_de(contenu: correction_generation.ContenuACorriger) -> dict[str, Any]:
    """Le contenu d'un payload et ce que « Corriger » en pré-remplit, communs à la lecture et
    à la réponse d'une correction."""
    return {"contenu": contenu_carte_out(contenu.modele), "corrections": contenu.corrections}


@router.get("/contenu", summary="Phases, livrables et éléments client de l'étude (onglet Contenu)")
async def contenu(
    db: SessionDb, principal: Carte, request: Request, hubspot_deal_id: DealId
) -> ContenuEtudeCarteOut:
    """Contenu **en vigueur** du JSON d'étude : synthèse, phases, livrables, éléments à fournir
    par le client et totaux — ce que l'aperçu d'une analyse montre avant application —, et
    ce que « Corriger » pré-remplit (`corrections`, GEN-17 ; `null` sans phase à corriger).

    **Lecture** en base seule, `eticdocs.read` suffit. Route distincte de `/contexte` : ces
    blocs pèsent, et la carte ne les lit qu'à l'affichage de son onglet Contenu.
    """
    _exiger(principal, PERMISSION_READ)
    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(_contenu_out, db, hubspot_deal_id)
    return sortie


@router.post(
    "/contenu/correction",
    summary="Corrige les phases, les livrables et les éléments client en vigueur (GEN-17)",
)
async def contenu_correction(
    db: SessionDb, principal: CarteAction, request: Request, donnees: CorrectionContenuCarteIn
) -> CorrectionContenuCarteOut:
    """« Corriger » de l'onglet Contenu : la correction de la fenêtre de génération, sans
    document à générer. Écrit les listes corrigées dans le JSON d'étude — et, pour les phases,
    lignes et montants dans HubSpot (MET-19) —, journalise (`json.correction`), puis rend le
    contenu relu et les incohérences créées, annoncées (MET-17).

    `eticdocs.write` requis. Refus : `422` sur `confirmation`, `liste_non_corrigee` (aucune
    liste, ou étude sans phase), `nombre_de_phases`, `json_schema_invalid` ; `409
    correction_incoherente` (répartition qui omet un intervenant, rien d'écrit) ; `502` / `409`
    de MET-10, un contenu incohérent seul excepté ; `502` si HubSpot refuse l'écriture.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    correction = await correction_generation.enregistrer_contenu(
        db,
        etude=etude,
        corrections=donnees,
        confirmation=donnees.confirmation,
        principal=principal,
        request=request,
    )
    return CorrectionContenuCarteOut(
        **_contenu_de(correction_generation.contenu_de(db, etude, correction.modele)),
        incoherences_creees=[
            incoherences.annonce(constat) for constat in correction.constats_crees
        ],
    )


# --- Phasage technique (HUB-07, §5.6) -------------------------------------------------------


@router.get("/phasage", summary="État de l'analyse d'une transaction (HUB-07)")
async def phasage(
    db: SessionDb, principal: Carte, request: Request, hubspot_deal_id: DealId
) -> EtatPhasageCarteOut:
    """État courant de l'analyse, ses manques, ses écarts et — si elle est `prete` — l'aperçu.

    **Lecture** : `eticdocs.read` suffit, et un `read` voit donc l'état sans disposer d'aucune
    action (HUB-07). Route distincte de `/contexte` : l'aperçu d'une analyse prête projette le
    JSON d'étude complet, et le calculer à chaque ouverture de la carte ferait payer ce travail
    à toutes les transactions, y compris celles qui n'ont pas d'analyse. La carte ne l'appelle
    qu'au premier affichage de son onglet Analyse.

    Rien n'est lu de HubSpot ici : l'état et le complément sont en base (NFR-10).
    """
    _exiger(principal, PERMISSION_READ)
    with chronometrage.mesurer(request, "lecture"):
        etude = await run_in_threadpool(_etude_de, db, hubspot_deal_id)
        sortie = await etat_phasage.etat_carte(db, etude_id=etude.id)
    return sortie


@router.post(
    "/phasage/lien-depot", summary="Lien de dépôt d'un document à analyser (AUTH-09, HUB-07)"
)
async def lien_depot(
    db: SessionDb, principal: CarteAction, donnees: TransactionHubSpotIn
) -> LienDepotOut:
    """Émet un lien de dépôt **à usage unique et de courte durée** pour cette étude (AUTH-09).

    `eticdocs.write` requis : un `read` reçoit `403` et n'obtient donc aucun lien. L'identité
    du membre vient de la signature et de la liaison de compte, jamais du corps : le lien
    n'autorise un dépôt qu'au nom de celui qui l'a demandé, et que pour cette étude-là.

    Une écriture comme les autres (`CarteAction`, NFR-09) : la même requête signée ne peut pas
    émettre deux liens.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    jeton = await run_in_threadpool(
        depot_phasage.emettre_jeton, etude_id=etude.id, membre_id=principal.membre_id
    )
    return LienDepotOut(url=depot_phasage.url_depot(jeton))


@router.post(
    "/phasage/document",
    summary="Lance l'analyse d'un document de l'étude — PC, CE ou BC (PHA-08, HUB-07)",
)
async def phasage_document(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    taches: BackgroundTasks,
    donnees: LancementDocumentCarteIn,
) -> AnalyseCarteOut:
    """Analyse un document de l'étude choisi dans `documents_analysables` de l'état du phasage :
    un Google Docs ou Slides exporté en PDF pour la seule analyse, **sans fichier déposé**, ou
    un PDF importé lu tel quel. Le document n'est jamais modifié, déplacé ni mis à la corbeille.

    `eticdocs.write` requis. Mêmes refus que l'admin (`POST /phasage/{etude_id}/document`) :
    `404`, `409 document_non_analysable`, `409 format_non_analysable`, `409
    document_absent_du_drive`, `400 export_trop_volumineux`, `400 fichier_trop_volumineux`,
    `422` sur `contexte`, `409 analyse_deja_ouverte` sans `reprise`, et ceux de MET-10.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    depot = await analyse_phasage.lancer_depuis_document(
        db,
        etude_id=etude.id,
        document_id=donnees.document_id,
        principal=principal,
        reprise=donnees.reprise,
        contexte=donnees.contexte,
        request=request,
    )
    ligne = await lancer_analyse(db, taches, depot)
    return await run_in_threadpool(analyse_carte_out, ligne)


@router.post("/phasage/reverifier", summary="Revérifie l'analyse sans appeler l'IA (PHA-05)")
async def phasage_reverifier(
    db: SessionDb, principal: CarteAction, request: Request, donnees: TransactionHubSpotIn
) -> AnalyseCarteOut:
    """Recontrôle la cohérence du résultat conservé après correction de HubSpot (PHA-05).

    Aucun appel au fournisseur d'IA. MET-10 s'applique : `502` si HubSpot est indisponible,
    `409 etude_incoherente` si l'étude ne concorde pas avec sa transaction.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    ligne = await analyse_phasage.reverifier(
        db, etude_id=etude.id, principal=principal, request=request
    )
    return await etat_phasage.analyse_carte_servie(db, ligne)


@router.post("/phasage/repartir", summary="Répartit les JEH entre les intervenants (PHA-05)")
async def phasage_repartir(
    db: SessionDb, principal: CarteAction, request: Request, donnees: RepartitionCarteIn
) -> AnalyseCarteOut:
    """Range la répartition des JEH de chaque phase, puis recontrôle sans appeler l'IA.

    `422` sur le champ `phases` si une phase ne somme pas à ses JEH, en nommant la phase.
    MET-10 s'applique comme pour une revérification.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    ligne = await analyse_phasage.repartir(
        db,
        etude_id=etude.id,
        repartition=donnees.phases,
        principal=principal,
        request=request,
    )
    return await etat_phasage.analyse_carte_servie(db, ligne)


@router.post(
    "/phasage/corriger",
    summary="Corrige les phases et les livrables d'une analyse prête, avant confirmation (PHA-06)",
)
async def phasage_corriger(
    db: SessionDb, principal: CarteAction, request: Request, donnees: CorrectionPhasageCarteIn
) -> AnalyseCarteOut:
    """Corrige le résultat de l'analyse prête ; l'aperçu servi en retour est recalculé. Sur une
    convention cadre : sa synthèse et son type de client (`convention_cadre`).

    Mêmes refus que l'admin : `409 analyse_non_prete`, `422` sur `phases` ou
    `convention_cadre`, `409 correction_incoherente` (PHA-04, rien d'enregistré), `409
    analyse_sans_phases`, et ceux de MET-10.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    ligne = await analyse_phasage.corriger(
        db, etude_id=etude.id, corrections=donnees, principal=principal, request=request
    )
    return await etat_phasage.analyse_carte_servie(db, ligne)


@router.post("/phasage/completer", summary="Relance l'analyse avec un contexte (PHA-05)")
async def phasage_completer(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    taches: BackgroundTasks,
    donnees: ContexteCarteIn,
) -> AnalyseCarteOut:
    """Renvoie au fournisseur le résultat conservé et le document, éclairés par un contexte.

    Le contexte remplace celui de l'étude. 4000 caractères au plus (PHA-05) : au-delà, `422`
    sur le champ `contexte`, avant tout traitement et sans le moindre appel sortant.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    ligne = await analyse_phasage.completer(
        db, etude_id=etude.id, contexte=donnees.contexte, principal=principal, request=request
    )
    await run_in_threadpool(db.commit)
    await run_in_threadpool(db.refresh, ligne)
    taches.add_task(analyse_phasage.traiter, ligne.id)
    return await run_in_threadpool(analyse_carte_out, ligne)


@router.post("/phasage/appliquer", summary="Applique l'analyse prête au JSON d'étude (PHA-06)")
async def phasage_appliquer(
    db: SessionDb, principal: CarteAction, request: Request, donnees: TransactionHubSpotIn
) -> AnalyseCarteOut:
    """Écrit les blocs de provenance phasage du JSON d'étude — **c'est la confirmation**.

    Refusée (`409 analyse_non_prete`) si l'analyse n'est pas prête, ou si un écart est apparu
    depuis : l'analyse retourne `en_attente`, `details.ecarts` les nomme, et rien n'est écrit.
    Les lignes et les montants du phasage sont écrits dans HubSpot avant que l'application ne
    soit validée (§15.39) : un refus de HubSpot refuse l'application (`502`, rien d'appliqué,
    l'analyse reste prête). `avertissement` dit une resynchronisation en échec après
    l'écriture.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    application = await analyse_phasage.appliquer(
        db, etude_id=etude.id, principal=principal, request=request
    )
    sortie = await run_in_threadpool(analyse_carte_out, application.ligne)
    return sortie.model_copy(update={"avertissement": application.avertissement})


@router.post("/phasage/abandonner", summary="Abandonne l'analyse ouverte (PHA-03)")
async def phasage_abandonner(
    db: SessionDb, principal: CarteAction, request: Request, donnees: TransactionHubSpotIn
) -> AnalyseCarteOut:
    """Ferme l'analyse sans rien écrire : l'étude peut de nouveau en recevoir une."""
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    ligne = await analyse_phasage.abandonner(
        db, etude_id=etude.id, principal=principal, request=request
    )
    return await run_in_threadpool(analyse_carte_out, ligne)


# --- Génération des documents (HUB-08 à HUB-10, §5.5) ---------------------------------------


@router.post("/generation/simulation", summary="Aperçu d'une génération (HUB-08, GEN-04, GEN-06)")
async def generation_simulation(
    db: SessionDb, principal: CarteAction, request: Request, donnees: ApercuGenerationCarteIn
) -> ApercuGenerationOut:
    """Ce que la génération produirait, **sans rien créer** : le seul aller-retour d'avant-clic.

    La carte y lit ce que HUB-08 lui demande d'afficher avant de générer : les **demandes** de
    la fenêtre, décidées par le serveur (§5.7) — intervenant ou livrable à désigner, puis la
    **confirmation** due si un document de ce type est déjà envoyé ou signé (GEN-06) —, et les
    **données manquantes** avec l'endroit où corriger chacune (GEN-04) — un taux de
    rétribution manquant renvoie à la fenêtre « Rétribution » (GEN-08).

    `eticdocs.write` requis, et `CarteAction` comme toute écriture : l'aperçu **resynchronise**
    (MET-10) pour annoncer ce que la génération ferait maintenant. Un `read` reçoit `403` et ne
    voit donc aucun aperçu, conformément à §7.1 — les actions de la carte sont des écritures.

    Réponse propre, et non le contexte complet : la carte affiche une fenêtre, elle ne remplace
    pas encore ses listes.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    apercu = await generation.apercu(
        db,
        etude_id=etude.id,
        **donnees.cible,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post(
    "/generation/correction",
    summary="Enregistre la correction des phases et des livrables, avant la génération (GEN-17)",
)
async def generation_correction(
    db: SessionDb, principal: CarteAction, request: Request, donnees: CorrectionGenerationCarteIn
) -> CorrectionGenerationOut:
    """La fenêtre de correction confirmée : écrit les phases ou les livrables corrigés dans le
    JSON d'étude, journalise (`json.correction`), annonce les incohérences créées (MET-17), et
    rend l'**aperçu recalculé** — la fenêtre de génération reste ouverte dessus, non générable
    tant qu'un contenu incohérent reste ouvert.

    Mêmes refus que `POST /generation/correction` de l'admin. `eticdocs.write` requis.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    enregistrement = await correction_generation.enregistrer(
        db,
        etude_id=etude.id,
        type_document_id=donnees.type_document_id,
        phases=donnees.phases,
        livrables=donnees.livrables,
        elements_client=donnees.elements_client,
        hubspot_contact_id=donnees.hubspot_contact_id,
        livrable_id=donnees.livrable_id,
        signataire_contact_id=donnees.signataire_contact_id,
        document_parent_id=donnees.document_parent_id,
        confirmation=donnees.confirmation,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(correction_generation.sortie, enregistrement)


@router.post("/generation/acompte", summary="Enregistre l'acompte d'une PC, CE ou BC (GEN-18)")
async def generation_acompte(
    db: SessionDb, principal: CarteAction, request: Request, donnees: AcompteGenerationCarteIn
) -> ApercuGenerationOut:
    """« Enregistrer » de la fenêtre d'acompte : écrit le choix dans le JSON d'étude et rend
    **l'aperçu recalculé** de la même cible, que la carte affiche à la place du sien.

    `eticdocs.write` requis. Mêmes refus que l'admin (`/generation/acompte`) : `422` sur
    `pourcentage` (`pourcentage_hors_plage`, `pourcentage_au_centieme`) ou `type_document_id`
    (`acompte_non_attendu`), refus du type, `502` / `409 etude_incoherente` (MET-10).
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    apercu = await generation.enregistrer_acompte(
        db,
        etude_id=etude.id,
        **donnees.cible,
        actif=donnees.actif,
        pourcentage=donnees.pourcentage,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post("/generation/type-client", summary="Enregistre le type de client de l'étude (GEN-14)")
async def generation_type_client(
    db: SessionDb, principal: CarteAction, request: Request, donnees: TypeClientGenerationCarteIn
) -> ApercuGenerationOut:
    """Choix du type de client dans la fenêtre de génération : l'écrit dans le JSON d'étude et
    rend **l'aperçu recalculé** de la même cible, que la carte affiche à la place du sien.

    `eticdocs.write` requis. Mêmes refus que l'admin (`/generation/type-client`) : `422` sur
    `type_client`, refus du type — dont `422 type_client_non_attendu`, avant HubSpot —, `502` /
    `409 etude_incoherente` (MET-10).
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    apercu = await generation.enregistrer_type_client(
        db,
        etude_id=etude.id,
        **donnees.cible,
        type_client=donnees.type_client,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post(
    "/generation/recettes", summary="Enregistre les lignes de recette de l'échéancier (GEN-13)"
)
async def generation_recettes(
    db: SessionDb, principal: CarteAction, request: Request, donnees: RecettesGenerationCarteIn
) -> ApercuGenerationOut:
    """Choix des lignes de recette de l'échéancier dans la fenêtre de génération : l'écrit sur
    l'étude et rend **l'aperçu recalculé** de la même cible, que la carte affiche à la place du
    sien.

    `eticdocs.write` requis. Mêmes refus que l'admin (`/generation/recettes`) : refus du type —
    dont `422 recettes_non_attendues`, avant HubSpot —, `502` / `409 etude_incoherente`
    (MET-10).
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    apercu = await generation.enregistrer_recettes(
        db,
        etude_id=etude.id,
        **donnees.cible,
        recettes=donnees.recettes,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post(
    "/generation/synthese-cc", summary="Enregistre la synthèse d'une convention cadre (GEN-20)"
)
async def generation_synthese_cc(
    db: SessionDb, principal: CarteAction, request: Request, donnees: SyntheseCcGenerationCarteIn
) -> ApercuGenerationOut:
    """Description et objectifs d'une convention cadre saisis dans la fenêtre de génération :
    les écrit dans le JSON d'étude et rend **l'aperçu recalculé** de la même cible.

    `eticdocs.write` requis. Mêmes refus que l'admin (`/generation/synthese-cc`) : `422` sur
    `description` ou `objectifs`, refus du type — dont `422 synthese_cc_non_attendue`, avant
    HubSpot —, `502` / `409 etude_incoherente` (MET-10).
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    apercu = await generation.enregistrer_synthese_cc(
        db,
        etude_id=etude.id,
        **donnees.cible,
        description=donnees.description,
        objectifs=donnees.objectifs,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(generation.apercu_out, apercu)


@router.post("/generation", summary="Génère un document d'étude ou d'intervenant (HUB-08, HUB-09)")
async def generation_document(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: GenerationCarteIn,
) -> CarteContexteOut:
    """Copie le template, remplace ses balises, référence le document en `brouillon` (GEN-03).

    `hubspot_contact_id` désigne l'intervenant pour un document dont le type a l'intervenant
    pour cible (HUB-09, MET-16) ; il est refusé sur un document d'étude (HUB-08).

    « + → Faire un avenant » (§15.14) : `document_parent_id` désigne le document signé de cette
    étude que l'avenant complète, `type_document_id` l'un de ses `types_avenant_possibles`. Un
    document d'une autre étude reçoit `404`, comme un identifiant inconnu.

    Rend le **contexte complet**, comme les autres écritures de ce routeur : la nouvelle entrée
    apparaît dans sa section — ou sous son intervenant — sans second aller-retour. Ses
    `avertissements` disent ce qui reste à reprendre à la main (GEN-12).

    Refus identiques à ceux de l'admin, tous **avant** la copie du template : `502` / `409
    etude_incoherente` (MET-10), `409 donnees_manquantes` (GEN-04), `422` sur `sans_photo`
    (GEN-19), `422` sur `confirmation` (GEN-06), `422` sur `hubspot_contact_id` (MET-16).

    `forcer: true` (GEN-21) demande `eticdocs.manage` (`403` sinon) : les balises des données
    manquantes restent en clair, et `balises_non_remplacees` les rend.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    with chronometrage.mesurer(request, "generation"):
        generee = await generation.generer(
            db,
            etude_id=etude.id,
            **donnees.cible,
            confirmation=donnees.confirmation,
            sans_photo=donnees.sans_photo,
            forcer=donnees.forcer,
            principal=principal,
            request=request,
        )
    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(
            _contexte_apres_ecriture, db, principal, donnees.hubspot_deal_id
        )
    sortie = await _identifier(request, sortie)
    sortie.avertissements = [
        AvertissementGenerationOut.model_validate(a) for a in generee.avertissements
    ]
    sortie.balises_non_remplacees = [
        generation.donnee_manquante_out(m) for m in generee.balises_non_remplacees
    ]
    return sortie


@router.post("/retribution/lecture", summary="Taux de rétribution des intervenants (GEN-08)")
async def retribution_lecture(
    db: SessionDb, principal: CarteAction, request: Request, donnees: TransactionHubSpotIn
) -> FenetreRetributionOut:
    """La fenêtre « Rétribution » à son ouverture : un taux par intervenant de l'étude.

    Précédée d'une resynchronisation (MET-10), comme la lecture des frais : les intervenants
    listés sont ceux que la transaction associe à l'instant. Refus : `502` / `409` de MET-10.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    modele = await retribution.lire(db, etude_id=etude.id, principal=principal, request=request)
    return await retribution.fenetre(db, etude.id, modele)


@router.post("/retribution", summary="Confirme les taux de rétribution (GEN-08)")
async def retribution_confirmation(
    db: SessionDb, principal: CarteAction, request: Request, donnees: RetributionCarteIn
) -> FenetreRetributionOut:
    """Écrit dans le JSON d'étude le taux de chaque intervenant, et rend la fenêtre à jour.

    `confirmation: true` est exigé : sans lui, **rien n'est enregistré** et la réponse est un
    `422` sur le champ `confirmation`. Un taux hors de l'intervalle normal réglé dans les
    paramètres est **accepté** — il est inhabituel, pas invalide (GEN-08) : la réponse le signale
    (`taux[].inhabituel`), la carte avertit, et la confirmation est journalisée.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    modele = await retribution.confirmer(
        db,
        etude_id=etude.id,
        taux=donnees.couples(),
        confirmation=donnees.confirmation,
        principal=principal,
        request=request,
    )
    return await retribution.fenetre(db, etude.id, modele)


@router.post("/frais/lecture", summary="Frais de gestion et éco-participation de l'étude")
async def frais_lecture(
    db: SessionDb, principal: CarteAction, request: Request, donnees: FraisCarteLectureIn
) -> FraisOut:
    """Frais de l'étude en euros, leur règle effective (§15.39) et la base de leur calcul.

    Précédée d'une resynchronisation (MET-10) : le prix sur lequel la carte calcule un
    pourcentage est celui du CRM. Refus : `502` / `409` de MET-10.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    modele = await frais.lire(db, etude_id=etude.id, principal=principal, request=request)
    return await run_in_threadpool(frais.frais_out, db, modele)


@router.post("/frais", summary="Fixe les frais de gestion et l'éco-participation de l'étude")
async def frais_fixation(
    db: SessionDb, principal: CarteAction, request: Request, donnees: FraisCarteIn
) -> FraisOut:
    """Chaque frais saisi en % du montant total ou en euros devient sa règle (§15.39), et les
    montants qu'elle donne sont écrits dans HubSpot.

    Le montant total **inclut** les frais : 15 % de frais de gestion sur une étude de
    1 000 € sans frais, avec 3 % d'éco-participation, font 182,93 €. Les frais, le montant
    total sans frais tiré du phasage et le montant total sont écrits dans la transaction, seul
    stockage des montants (§15.39), puis relus ; la règle s'applique ensuite à chaque import
    du phasage.

    Refus : `502` / `409` de MET-10 ; `422` si les pourcentages atteignent 100 % ensemble
    (`pourcentages_excessifs`) ou si un pourcentage porte sur un prix inconnu (`prix_inconnu`) ;
    `502` si HubSpot refuse l'écriture.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    modele = await frais.fixer(
        db,
        etude_id=etude.id,
        saisies=donnees.saisies(),
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(frais.frais_out, db, modele)


@router.post(
    "/acompte-client/lecture", summary="Acompte et type de client de l'étude (GEN-18, GEN-14)"
)
async def acompte_client_lecture(
    db: SessionDb, principal: CarteAction, donnees: TransactionHubSpotIn
) -> AcompteClientCarteOut:
    """L'acompte et le type de client que les fenêtres de la génération proposeraient, pour
    l'onglet Trésorerie : lus dans le JSON en base, sans resynchronisation. Sans type de client
    enregistré, l'entreprise associée à la transaction le déduit. Refus : `502` si HubSpot ne
    répond pas à cette lecture.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    return _acompte_client_out(await acompte_client.lire(db, etude=etude))


@router.post("/acompte", summary="Enregistre l'acompte de l'étude (GEN-18)")
async def acompte_fixation(
    db: SessionDb, principal: CarteAction, request: Request, donnees: AcompteCarteIn
) -> AcompteClientCarteOut:
    """L'acompte de l'onglet Trésorerie : le même bloc `acompte` que la fenêtre de génération
    d'une PC, CE ou BC, sans type de document. Refus : `422` sur `pourcentage`, `502` / `409`
    de MET-10, qui tolère un contenu incohérent seul.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    lu = await acompte_client.enregistrer_acompte(
        db,
        etude=etude,
        actif=donnees.actif,
        pourcentage=donnees.pourcentage,
        principal=principal,
        request=request,
    )
    return _acompte_client_out(lu)


@router.post("/type-client", summary="Enregistre le type de client de l'étude (GEN-14)")
async def type_client_fixation(
    db: SessionDb, principal: CarteAction, request: Request, donnees: TypeClientCarteIn
) -> AcompteClientCarteOut:
    """Le type de client de l'onglet Trésorerie : le même champ que la fenêtre de génération,
    sans type de document. Refus : `422` sur `type_client`, `502` / `409` de MET-10, qui
    tolère un contenu incohérent seul.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    lu = await acompte_client.enregistrer_type_client(
        db, etude=etude, type_client=donnees.type_client, principal=principal, request=request
    )
    return _acompte_client_out(lu)


def _acompte_client_out(lu: acompte_client.AcompteClient) -> AcompteClientCarteOut:
    """Validé par attributs, comme les demandes de l'aperçu (`generation/sorties.py`)."""
    return AcompteClientCarteOut.model_validate(lu, from_attributes=True)


@router.get("/canal-slack", summary="Lien du canal Slack des intervenants (HUB-14)")
async def canal_slack_lecture(
    db: SessionDb, principal: Carte, hubspot_deal_id: DealId
) -> LienCanalSlackCarteOut:
    """Le canal que désigne la transaction (`slack_intervenant_id`), lu dans HubSpot sans appel
    à Slack. Route distincte de `/contexte`, que l'ouverture de la carte n'a pas à attendre : la
    carte la lit à l'affichage de l'onglet Intervenants, si l'app Slack est configurée
    (`canal_slack_disponible`). Refus : `409 slack_desactive` ; `404` sans étude.
    """
    _exiger(principal, PERMISSION_READ)
    await run_in_threadpool(_etude_de, db, hubspot_deal_id)
    return LienCanalSlackCarteOut(lien=await canal_intervenants.lire_lien(hubspot_deal_id))


@router.post("/canal-slack", summary="Crée ou reprend le canal Slack des intervenants (HUB-14)")
async def canal_slack(
    db: SessionDb, principal: CarteAction, request: Request, donnees: TransactionHubSpotIn
) -> CanalSlackCarteOut:
    """Crée le canal public des intervenants de l'étude, ou reprend celui que la transaction
    désigne, puis y invite le chef de projet et les intervenants qui n'y sont pas
    (`services/canal_intervenants.py`). Personne n'en est retiré.

    Refus : `409 slack_desactive` ; `502` / `409` de MET-10 ; `409` d'un canal inaccessible,
    archivé, ou d'un nom pris par un canal que l'app ne voit pas ; `502` si Slack ou HubSpot est
    indisponible, ou si HubSpot n'enregistre pas l'identifiant du canal créé.
    """
    _exiger(principal, PERMISSION_WRITE)
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    resultat = await canal_intervenants.creer_ou_reprendre(
        db, etude_id=etude.id, principal=principal, request=request
    )
    return CanalSlackCarteOut(
        nom=resultat.canal.nom,
        lien=canal_intervenants.lien_canal(resultat.canal.id),
        cree=resultat.cree,
        invites=resultat.invites,
        deja_membres=resultat.deja_membres,
        introuvables=resultat.introuvables,
        non_invites=resultat.non_invites,
    )


@router.post("/documents/pdf", summary="Exporte un document généré en PDF (HUB-10, GEN-05)")
async def exporter_pdf(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: ExportPdfCarteIn,
) -> CarteContexteOut:
    """Produit le PDF à côté du document et rend le contexte : le lien apparaît à côté du fichier.

    La transaction accompagne l'identifiant du document, et le serveur **vérifie** que le
    document appartient bien à son étude : la carte d'une transaction n'agit que sur les
    documents de la sienne. Un document d'une autre étude reçoit `404`, comme un identifiant
    inconnu — la carte n'a pas à apprendre qu'il existe ailleurs.

    Chemin sans paramètre, contrairement à l'admin : toutes les routes de ce routeur reçoivent
    la transaction dans leur corps, et la vérification ci-dessus l'exige de toute façon.
    """
    _exiger(principal, PERMISSION_WRITE)
    await _controler_document(db, donnees)
    with chronometrage.mesurer(request, "export_pdf"):
        await generation.exporter_pdf(
            db, document_id=donnees.document_id, principal=principal, request=request
        )
    return await _contexte_document(db, principal, request, donnees)


@router.post("/documents/suppression", summary="Supprime un document non signé")
async def supprimer_document(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: DocumentCarteIn,
) -> CarteContexteOut:
    """Supprime un document non signé de l'étude de la transaction, son fichier et son PDF mis
    à la corbeille du Drive, et rend le contexte : le document a quitté la liste.

    `eticdocs.write` requis, comme les autres actions sur un document. Refus : ceux de l'admin
    (`DELETE /documents/{id}`), `404` pour un document d'une autre étude, et `409
    numero_en_circulation` là où l'admin demanderait confirmation — un avenant ou un RM envoyé,
    un avenant qui n'est pas le dernier de son type : seul l'admin le supprime (§15.38).
    """
    _exiger(principal, PERMISSION_WRITE)
    await _controler_document(db, donnees)
    await suppression_document.supprimer(
        db, document_id=donnees.document_id, principal=principal, request=request
    )
    return await _contexte_document(db, principal, request, donnees)


@router.post("/documents/livrable", summary="Rattache des documents à un autre livrable (MET-20)")
async def rattacher_livrable(
    db: SessionDb, principal: CarteAction, request: Request, donnees: RattachementCarteIn
) -> CarteContexteOut:
    """Les documents de livrable désignent désormais ce livrable de leur étude, chacun
    journalisé `document.livrable`, et rend le contexte : les documents d'un livrable
    **orphelin** rejoignent leur livrable, et leur signalement se lève. Tout ou rien : un refus
    n'en rattache aucun.

    `eticdocs.write` requis, comme la suppression depuis la carte — l'admin
    (`PATCH /documents/{id}/livrable`) demande `eticdocs.manage`. Refus : ceux de l'admin, et
    `404` pour un document d'une autre étude.
    """
    _exiger(principal, PERMISSION_WRITE)

    def rattacher() -> None:
        etude = _etude_de(db, donnees.hubspot_deal_id)
        for document_id in dict.fromkeys(donnees.document_ids):
            _document_de_l_etude(db, etude, document_id)
        documents.rattacher_livrables(
            db,
            etude=etude,
            document_ids=donnees.document_ids,
            livrable_id=donnees.livrable_id,
            principal=principal,
            request=request,
        )

    await run_in_threadpool(rattacher)
    return await _contexte_document(db, principal, request, donnees)


@router.post(
    "/documents/signature/apercu",
    summary="Signataires d'un envoi en signature, avant confirmation (SIG-02, SIG-04)",
)
async def apercu_signature(
    db: SessionDb, principal: CarteAction, donnees: SignatureCarteIn
) -> ApercuSignatureOut:
    """Le président d'ETIC puis la contrepartie, nom et e-mail lus à l'instant, ou ce qui
    empêche l'envoi pour chacun (`refus`) : ce que la confirmation affiche. Rien n'est écrit.

    `eticdocs.write` requis, comme l'envoi. Refus : ceux de l'aperçu de l'admin
    (`GET /documents/{id}/signature/apercu`), et `404` pour un document d'une autre étude.
    """
    _exiger(principal, PERMISSION_WRITE)
    await _controler_document(db, donnees)
    document, prevus = await envoi_signature.apercu(db, document_id=donnees.document_id)
    return sortie_signature.apercu_signature_out(document.id, prevus)


@router.post("/documents/signature", summary="Envoie un document en signature (SIG-04)")
async def envoyer_en_signature(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: SignatureCarteIn,
) -> CarteContexteOut:
    """Resynchronise l'étude (MET-10), exporte le PDF à jour, crée la demande chez le prestataire
    et passe le document à `envoye` ; rend le contexte, suivi des signataires compris.

    Refus identiques à ceux de l'admin (`POST /documents/{id}/signature`)."""
    _exiger(principal, PERMISSION_WRITE)
    return await _agir_signature(db, principal, request, donnees, envoi_signature.envoyer)


@router.post(
    "/documents/signature/annulation", summary="Annule l'envoi en signature en cours (SIG-08)"
)
async def annuler_signature(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: SignatureCarteIn,
) -> CarteContexteOut:
    """La demande est abandonnée chez le prestataire, le document revient en `brouillon`.
    Refus identiques à ceux de l'admin."""
    _exiger(principal, PERMISSION_WRITE)
    return await _agir_signature(db, principal, request, donnees, envoi_signature.annuler)


@router.post("/documents/signature/relance", summary="Relance les signataires d'un envoi (SIG-08)")
async def relancer_signature(
    db: SessionDb,
    principal: CarteAction,
    request: Request,
    donnees: SignatureCarteIn,
) -> CarteContexteOut:
    """Nouvelle notification aux signataires, validité prolongée. Refus identiques à ceux de
    l'admin."""
    _exiger(principal, PERMISSION_WRITE)
    return await _agir_signature(db, principal, request, donnees, envoi_signature.relancer)


async def _controler_document(db: Session, donnees: DocumentCarteIn) -> None:
    """Garde des actions de la carte sur un document, après `_exiger` (que chaque route garde en
    tête, contrôle structurel de `tests/test_auth_admin.py`) : l'étude de la transaction, puis
    le document de cette étude (`404` sinon, `_document_de_l_etude`)."""
    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    await run_in_threadpool(_document_de_l_etude, db, etude, donnees.document_id)


async def _agir_signature(
    db: Session,
    principal: Principal,
    request: Request,
    donnees: SignatureCarteIn,
    action: Callable[..., Awaitable[Document]],
) -> CarteContexteOut:
    """Envoi, annulation ou relance (`envoi_signature`) après la garde, puis le contexte."""
    await _controler_document(db, donnees)
    # Pas « signature » : le masquage des journaux (`CLES_SENSIBLES`) en cacherait la durée.
    with chronometrage.mesurer(request, "prestataire"):
        await action(db, document_id=donnees.document_id, principal=principal, request=request)
    return await _contexte_document(db, principal, request, donnees)


async def _contexte_document(
    db: Session,
    principal: Principal,
    request: Request,
    donnees: DocumentCarteIn | RattachementCarteIn,
) -> CarteContexteOut:
    """Le contexte rendu par une action sur un document, comme par toute écriture de la carte."""
    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(
            _contexte_apres_ecriture, db, principal, donnees.hubspot_deal_id
        )
    return await _identifier(request, sortie)


def _document_de_l_etude(db: Session, etude: Etude, document_id: int) -> None:
    """Contrôle d'appartenance : `not_found` si le document est celui d'une autre transaction.

    Ne rend rien — c'est une garde, pas une lecture : l'appelant enchaîne sur le service, qui
    recharge le document par son identifiant.
    """
    document = documents.obtenir(db, document_id)
    if document.etude_id != etude.id:
        raise not_found(
            "Ce document n'appartient pas à l'étude de cette transaction.",
            document_id=document_id,
        )
