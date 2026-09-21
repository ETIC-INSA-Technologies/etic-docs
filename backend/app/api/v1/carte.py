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
HubSpot. Il est relu en base — les services ont déjà confronté l'étude à sa transaction.

Chaque route attend HubSpot : elle reste `async`, et ses accès base — SQLAlchemy est synchrone —
passent par `run_in_threadpool`, construction de la réponse comprise (`EtudeCarteOut` et les
relations des documents se chargent en base à la lecture).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal, get_principal_carte
from app.core import chronometrage, libelles
from app.core.constants import PERMISSION_MANAGE, PERMISSION_READ, PERMISSION_WRITE
from app.core.db import SessionDb
from app.core.errors import conflict, forbidden, not_found
from app.core.horloge import en_utc
from app.models import Document, Etude, EtudeJson, Incoherence
from app.schemas.carte import (
    CarteContexteOut,
    CarteDocumentsOut,
    CorrectionOut,
    DocumentCarteOut,
    EtudeCarteOut,
    FraicheurCarteOut,
    IncoherenceCarteOut,
    IntervenantCarteOut,
    JsonEtudeCarteOut,
)
from app.schemas.etude import IdentifiantTransaction, TransactionHubSpotIn
from app.services import (
    alignement_hubspot,
    creation_etude,
    documents,
    etudes,
    etudes_json,
    incoherences,
)

router = APIRouter(prefix="/carte", tags=["carte"])

Carte = Annotated[Principal, Depends(get_principal_carte)]
DealId = Annotated[IdentifiantTransaction, Query(description="Transaction HubSpot.")]

MESSAGE_SANS_ETUDE = "Aucune étude ETIC Docs n'est encore rattachée à cette transaction."
MESSAGE_SANS_CORRECTION = (
    "Aucune correction n'est proposée pour cette transaction : l'étude concorde déjà avec elle, "
    "ou la correction n'est plus possible. Rechargez la carte."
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


def _intervenants(payload: Any) -> list[IntervenantCarteOut]:
    """Intervenants lisibles du payload **tel qu'il est stocké**, sans revalidation.

    Un payload non conforme ne fait pas échouer la carte (voir `JsonEtudeCarteOut`) : chaque
    entrée est lue défensivement, et celle qui ne porte pas d'identifiant de contact lisible est
    écartée plutôt qu'affichée sous un nom inventé.
    """
    personnes = payload.get("personnes") if isinstance(payload, dict) else None
    liste = personnes.get("intervenants") if isinstance(personnes, dict) else None
    if not isinstance(liste, list):
        return []
    return [
        IntervenantCarteOut(hubspot_contact_id=personne["hubspot_contact_id"])
        for personne in liste
        if isinstance(personne, dict)
        and isinstance(personne.get("hubspot_contact_id"), str)
        and personne["hubspot_contact_id"]
    ]


def _json_etude_out(ligne: EtudeJson) -> JsonEtudeCarteOut:
    return JsonEtudeCarteOut(
        fraicheur=FraicheurCarteOut(
            sync_at=en_utc(ligne.sync_at),
            sync_source_libelle=libelles.libelle(
                libelles.SOURCES_SYNCHRONISATION, ligne.sync_source
            ),
        ),
        intervenants=_intervenants(ligne.payload),
    )


def _document_out(document: Document) -> DocumentCarteOut:
    return DocumentCarteOut(
        id=document.id,
        nom_fichier=document.nom_fichier,
        type_code=document.type_document.code,
        statut=document.statut,  # type: ignore[arg-type]
        lien_drive=documents.lien_drive(document.drive_file_id),
    )


def _documents_out(db: Session, etude: Etude) -> CarteDocumentsOut:
    """Documents de l'étude répartis par famille (HUB-01, HUB-02).

    Le classement vient du référentiel des types : la carte n'applique aucune règle.
    """
    lignes, total = documents.lister(db, etude_id=etude.id, limit=LIMITE_DOCUMENTS_CARTE)
    par_famille: dict[str, list[DocumentCarteOut]] = {
        "contractuel": [],
        "tresorerie": [],
        "autre": [],
    }
    for ligne in lignes:
        par_famille[ligne.type_document.famille].append(_document_out(ligne))
    return CarteDocumentsOut(
        contractuels=par_famille["contractuel"],
        tresorerie=par_famille["tresorerie"],
        autres=par_famille["autre"],
        total=total,
        tronque=total > len(lignes),
    )


def _sans_document() -> CarteDocumentsOut:
    """Documents d'une transaction sans étude : rien à lire."""
    return CarteDocumentsOut(contractuels=[], tresorerie=[], autres=[], total=0, tronque=False)


def _incoherence_out(incoherence: Incoherence) -> IncoherenceCarteOut:
    return IncoherenceCarteOut(
        id=incoherence.id,
        nature_libelle=libelles.libelle(libelles.NATURES_INCOHERENCE, incoherence.nature),
        message=incoherences.message(incoherence),
    )


def _correction_out(
    db: Session, principal: Principal, etude: Etude | None, ouvertes: Sequence[Incoherence]
) -> CorrectionOut | None:
    """Correction proposée, aux seuls comptes qui peuvent l'appliquer (`eticdocs.write`)."""
    if not ouvertes or not principal.a_permission(PERMISSION_WRITE):
        return None
    correction = alignement_hubspot.proposer_correction(db, etude=etude, ouvertes=ouvertes)
    return None if correction is None else CorrectionOut(libelle=correction.libelle)


def _contexte_out(
    db: Session, principal: Principal, *, etude: Etude | None, ouvertes: Sequence[Incoherence]
) -> CarteContexteOut:
    """Contexte complet de la carte, à partir de l'étude et de ses incohérences ouvertes.

    Sans étude, rien n'est lu de plus : ni JSON, ni documents (HUB-06).
    """
    json_etude = None
    if etude is not None:
        ligne = etudes_json.chercher(db, etude.id)
        json_etude = None if ligne is None else _json_etude_out(ligne)
    return CarteContexteOut(
        etude=None if etude is None else EtudeCarteOut.model_validate(etude),
        json_etude=json_etude,
        lien_admin=etudes.lien_admin(etude.id)
        if etude is not None and principal.a_permission(PERMISSION_MANAGE)
        else None,
        permissions=sorted(principal.permissions_effectives),
        incoherences=[_incoherence_out(incoherence) for incoherence in ouvertes],
        correction=_correction_out(db, principal, etude, ouvertes),
        documents=_sans_document() if etude is None else _documents_out(db, etude),
    )


def _contexte_apres_ecriture(
    db: Session, principal: Principal, hubspot_deal_id: str
) -> CarteContexteOut:
    """Contexte rendu par une écriture : relu en base, sans nouvel appel à HubSpot."""
    return _contexte_out(
        db,
        principal,
        etude=etudes.chercher_par_deal(db, hubspot_deal_id),
        ouvertes=incoherences.ouvertes_pour_transaction(db, hubspot_deal_id),
    )


# --- Routes ---------------------------------------------------------------------------------


@router.get("/contexte", summary="Contexte de la carte pour une transaction (HUB-01/05/06)")
async def contexte(
    db: SessionDb, principal: Carte, request: Request, response: Response, hubspot_deal_id: DealId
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
    """
    _exiger(principal, PERMISSION_READ)

    # Signature, liaison, droits, cohérence puis lecture s'enchaînent en série. Si les
    # `Server-Timing` de production montrent `droits` + `coherence` dominants, la lecture
    # HubSpot peut partir en tâche dès l'étude connue — son résultat n'étant consommé qu'après
    # `_exiger` : jamais d'incohérence consignée pour un appelant refusé.
    etude = await run_in_threadpool(etudes.chercher_par_deal, db, hubspot_deal_id)
    with chronometrage.mesurer(request, "coherence"):
        ouvertes = await etudes.verifier_pour_carte(
            db, hubspot_deal_id=hubspot_deal_id, etude=etude, request=request
        )

    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(
            _contexte_out, db, principal, etude=etude, ouvertes=ouvertes
        )
    chronometrage.publier(request, response, route="contexte")
    return sortie


@router.post(
    "/etudes",
    status_code=status.HTTP_201_CREATED,
    summary="Crée l'étude de la transaction affichée (§5.1.1)",
)
async def creer_etude(
    db: SessionDb,
    principal: Carte,
    request: Request,
    response: Response,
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
    chronometrage.publier(request, response, route="etudes")
    return sortie


@router.post("/resynchroniser", summary="« Rafraîchir la synchro » (HUB-04, MET-09)")
async def resynchroniser(
    db: SessionDb,
    principal: Carte,
    request: Request,
    response: Response,
    donnees: TransactionHubSpotIn,
) -> CarteContexteOut:
    """Resynchronise le JSON d'étude depuis HubSpot et rend le contexte, fraîcheur à jour (MET-09).

    `eticdocs.write` requis, comme toute écriture de la carte (AUTH-06).
    """
    _exiger(principal, PERMISSION_WRITE)

    etude = await run_in_threadpool(_etude_de, db, donnees.hubspot_deal_id)
    with chronometrage.mesurer(request, "resynchronisation"):
        await etudes_json.resynchroniser(
            db, etude_id=etude.id, principal=principal, request=request
        )
    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(
            _contexte_apres_ecriture, db, principal, donnees.hubspot_deal_id
        )
    chronometrage.publier(request, response, route="resynchroniser")
    return sortie


@router.post(
    "/corriger",
    summary="Applique la correction d'incohérence proposée par la carte (§5.1.1)",
)
async def corriger(
    db: SessionDb,
    principal: Carte,
    request: Request,
    response: Response,
    donnees: TransactionHubSpotIn,
) -> CarteContexteOut:
    """Lève une incohérence en faisant suivre à l'étude ce que porte HubSpot.

    `eticdocs.write` requis, comme toute écriture de la carte : HubSpot est souvent mal renseigné
    à la création, et la correction doit rester à portée de qui suit l'étude. Rien n'est transmis
    par la carte hormis la transaction : le serveur **recalcule** la correction proposée
    (`CarteContexteOut.correction`) et l'applique —

    - **aligner** l'étude sur sa transaction : identifiant, type de contrat et convention cadre
      sont relus dans HubSpot ;
    - **rattacher** à cette transaction l'étude dont elle dérive l'identifiant, quand la
      transaction qui la portait ne la désigne plus. Refusé tant que l'autre transaction
      revendique l'étude : c'est alors à HubSpot de trancher.

    Sans correction à proposer (étude déjà alignée, correction devenue impossible), `conflict`.
    """
    _exiger(principal, PERMISSION_WRITE)

    hubspot_deal_id = donnees.hubspot_deal_id
    etude, correction = await run_in_threadpool(_correction_proposee, db, hubspot_deal_id)

    with chronometrage.mesurer(request, "correction"):
        if etude is not None and correction.action == alignement_hubspot.ACTION_ALIGNER:
            await alignement_hubspot.aligner_etude(
                db, etude_id=etude.id, principal=principal, request=request
            )
        else:
            await alignement_hubspot.rattacher_etude(
                db, hubspot_deal_id=hubspot_deal_id, principal=principal, request=request
            )
    with chronometrage.mesurer(request, "lecture"):
        sortie = await run_in_threadpool(_contexte_apres_ecriture, db, principal, hubspot_deal_id)
    chronometrage.publier(request, response, route="corriger")
    return sortie


def _correction_proposee(
    db: Session, hubspot_deal_id: str
) -> tuple[Etude | None, alignement_hubspot.Correction]:
    """Étude de la transaction et correction que le serveur lui propose ; sinon `conflict`."""
    etude = etudes.chercher_par_deal(db, hubspot_deal_id)
    correction = alignement_hubspot.proposer_correction(
        db, etude=etude, ouvertes=incoherences.ouvertes_pour_transaction(db, hubspot_deal_id)
    )
    if correction is None:
        raise conflict(MESSAGE_SANS_CORRECTION, hubspot_deal_id=hubspot_deal_id)
    return etude, correction
