"""Carte HubSpot sur la fiche Transaction — HUB-01 à HUB-06 (cahier §7).

Toutes les routes de ce module sont gardées par `get_principal_carte`, qui **vérifie la
signature HubSpot v3 avant tout traitement métier** (AUTH-03, NFR-01), puis résout la liaison
de compte (AUTH-04/05) et les droits du compte ETIC Members lié (AUTH-06).

Règle propre à cette surface : **une transaction sans étude n'est pas une erreur** (HUB-06).
Les routes de consultation renvoient un état vide explicite (`etude: null` + `message`), pas
un 404 — la carte affiche une invitation, jamais un écran rouge sur une transaction qui n'a
simplement pas encore d'étude.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.v1.incoherences import incoherences_out
from app.auth.deps import Principal, get_principal_carte
from app.core import chronometrage
from app.core.constants import PERMISSION_READ, PERMISSION_WRITE
from app.core.db import SessionDb
from app.core.errors import forbidden, not_found
from app.models import Document, Etude, EtudeJson, Incoherence
from app.schemas.carte import (
    CarteContexteOut,
    CarteCorrectionIn,
    CarteCreationEtudeIn,
    CarteDocumentsOut,
    CarteLiageOut,
    CarteResynchronisationIn,
    CorrectionOut,
)
from app.schemas.document import DocumentOut
from app.schemas.etude import EtudeJsonOut, EtudeOut
from app.services import (
    alignement_hubspot,
    creation_etude,
    documents,
    etudes,
    etudes_json,
    liaisons_compte,
)

router = APIRouter(prefix="/carte", tags=["carte"])

Carte = Annotated[Principal, Depends(get_principal_carte)]
DealId = Annotated[str, Query(min_length=1, max_length=128, description="Transaction HubSpot.")]

MESSAGE_SANS_ETUDE = "Aucune étude ETIC Docs n'est encore rattachée à cette transaction."
MESSAGE_SANS_DOCUMENT = "Aucun document n'est encore référencé pour cette étude."
MESSAGE_PERMISSION_CARTE = "Permission insuffisante."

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
        raise forbidden(MESSAGE_PERMISSION_CARTE, required_permission=code)


def _permissions_out(principal: Principal) -> list[str]:
    """Codes ETIC Docs du compte lié, pour que la carte masque ce qu'elle ne peut pas faire.

    Purement cosmétique — le serveur fait autorité et répond `403` de toute façon. La liste
    d'ETIC Members est déjà développée (le wildcard `*` n'y apparaît jamais, y compris pour un
    superadministrateur, dont les codes sont développés par `/authz/permissions`), donc elle
    est renvoyée telle quelle, triée pour être stable d'une réponse à l'autre — et
    complétée des implications `manage ⇒ write ⇒ read`, pour que la carte masque exactement
    ce que le serveur refuserait.
    """
    return sorted(principal.permissions_effectives)


def _json_out(ligne: EtudeJson) -> EtudeJsonOut:
    return EtudeJsonOut(
        etude_id=ligne.etude_id,
        schema_version=ligne.schema_version,
        payload=etudes_json.modele_valide(ligne),
        fraicheur=etudes_json.fraicheur(ligne),
        updated_at=ligne.updated_at,
    )


def _document_out(document: Document) -> DocumentOut:
    sortie = DocumentOut.model_validate(document)
    sortie.lien_drive = documents.lien_drive(document.drive_file_id)
    type_document = getattr(document, "type_document", None)
    sortie.type_code = type_document.code if type_document is not None else None
    etude = getattr(document, "etude", None)
    sortie.etude_numero = etude.numero if etude is not None else None
    return sortie


def _documents_out(db: Session, hubspot_deal_id: str, etude: Etude | None) -> CarteDocumentsOut:
    """Documents de la transaction répartis par famille (HUB-01, HUB-02).

    Une transaction sans étude rend des listes vides et un message, jamais une erreur
    (HUB-06). Le classement vient du référentiel des types : la carte n'applique aucune règle.
    """
    if etude is None:
        return CarteDocumentsOut(hubspot_deal_id=hubspot_deal_id, message=MESSAGE_SANS_ETUDE)

    lignes, total = documents.lister(db, etude_id=etude.id, limit=LIMITE_DOCUMENTS_CARTE)
    sortie = CarteDocumentsOut(
        hubspot_deal_id=hubspot_deal_id,
        etude_id=etude.id,
        total=total,
        tronque=total > len(lignes),
        message=MESSAGE_SANS_DOCUMENT if total == 0 else None,
    )
    for ligne in lignes:
        type_document = getattr(ligne, "type_document", None)
        famille = None if type_document is None else type_document.famille
        rendu = _document_out(ligne)
        if famille == "contractuel":
            sortie.contractuels.append(rendu)
        elif famille == "tresorerie":
            sortie.tresorerie.append(rendu)
        else:
            sortie.autres.append(rendu)
    return sortie


def _correction_out(
    db: Session, etude: Etude | None, ouvertes: Sequence[Incoherence]
) -> CorrectionOut | None:
    correction = alignement_hubspot.proposer_correction(db, etude=etude, ouvertes=ouvertes)
    if correction is None:
        return None
    return CorrectionOut(action=correction.action, libelle=correction.libelle)  # type: ignore[arg-type]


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
    aller-retour au lieu d'enchaîner `/contexte` puis `/documents`, chacun relayé par HubSpot
    et chacun repassant par la signature, la liaison et les droits.
    """
    _exiger(principal, PERMISSION_READ)

    etude = etudes.chercher_par_deal(db, hubspot_deal_id)
    with chronometrage.mesurer(request, "coherence"):
        ouvertes = await etudes.verifier_pour_carte(
            db, hubspot_deal_id=hubspot_deal_id, etude=etude, request=request
        )

    with chronometrage.mesurer(request, "lecture"):
        if etude is None:
            sortie = CarteContexteOut(
                hubspot_deal_id=hubspot_deal_id,
                permissions=_permissions_out(principal),
                incoherences=incoherences_out(db, ouvertes),
                correction=_correction_out(db, etude, ouvertes),
                documents=_documents_out(db, hubspot_deal_id, None),
                message=MESSAGE_SANS_ETUDE,
            )
        else:
            ligne = etudes_json.chercher(db, etude.id)
            sortie = CarteContexteOut(
                hubspot_deal_id=hubspot_deal_id,
                etude=EtudeOut.model_validate(etude),
                json_etude=None if ligne is None else _json_out(ligne),
                lien_admin=etudes.lien_admin(etude.id),
                permissions=_permissions_out(principal),
                incoherences=incoherences_out(db, ouvertes),
                correction=_correction_out(db, etude, ouvertes),
                documents=_documents_out(db, hubspot_deal_id, etude),
                message=None
                if ligne is not None
                else "Cette étude n'a pas encore de JSON d'étude.",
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
    donnees: CarteCreationEtudeIn,
) -> EtudeOut:
    """Création depuis l'état vide de la carte (HUB-06) — `eticdocs.write` requis.

    Même service que l'admin : nom, type de contrat et identifiant sont lus dans HubSpot.
    """
    _exiger(principal, PERMISSION_WRITE)
    with chronometrage.mesurer(request, "creation"):
        etude = await creation_etude.creer(
            db, hubspot_deal_id=donnees.hubspot_deal_id, principal=principal, request=request
        )
    chronometrage.publier(request, response, route="etudes")
    return EtudeOut.model_validate(etude)


@router.get("/documents", summary="Documents de la transaction, par section (HUB-01, HUB-02)")
async def documents_carte(
    db: SessionDb, principal: Carte, request: Request, response: Response, hubspot_deal_id: DealId
) -> CarteDocumentsOut:
    """Répartition par famille : la carte n'applique aucune règle métier de classement.

    Même contenu que le champ `documents` de `/contexte`, que la carte lit à l'ouverture ;
    cette route reste le repli d'une carte déployée avant le backend qui l'embarque.
    """
    _exiger(principal, PERMISSION_READ)

    with chronometrage.mesurer(request, "lecture"):
        sortie = _documents_out(db, hubspot_deal_id, etudes.chercher_par_deal(db, hubspot_deal_id))
    chronometrage.publier(request, response, route="documents")
    return sortie


@router.post("/resynchroniser", summary="« Rafraîchir la synchro » (HUB-04, MET-09)")
async def resynchroniser(
    db: SessionDb,
    principal: Carte,
    request: Request,
    response: Response,
    donnees: CarteResynchronisationIn,
) -> EtudeJsonOut:
    """Resynchronise le JSON d'étude depuis HubSpot et rend la fraîcheur à jour (MET-09).

    La permission est contrôlée par `_exiger` et non par `require_permission` : voir le
    commentaire de ce helper. Le contrôle reste **côté serveur** et le 403 porte
    `required_permission` (AUTH-06). `eticdocs.write` requis, comme toute écriture de la carte.
    """
    _exiger(principal, PERMISSION_WRITE)

    etude = etudes.chercher_par_deal(db, donnees.hubspot_deal_id)
    if etude is None:
        # `not_found`, surtout pas `forbidden` : le front branche sa logique sur `error.code`
        # (ARCHITECTURE.md §3.3, §8). Emprunter le code d'un refus de permission ferait
        # afficher « Permission insuffisante » sur une transaction simplement non rattachée,
        # et rendrait AUTH-02 et HUB-06 indiscernables côté carte.
        raise not_found(MESSAGE_SANS_ETUDE, hubspot_deal_id=donnees.hubspot_deal_id)

    with chronometrage.mesurer(request, "resynchronisation"):
        ligne = await etudes_json.resynchroniser(
            db, etude_id=etude.id, principal=principal, request=request
        )
    chronometrage.publier(request, response, route="resynchroniser")
    return _json_out(ligne)


@router.post(
    "/aligner-etude",
    summary="Aligne l'étude sur sa transaction HubSpot : identifiant, type de contrat (§5.1.1)",
)
async def aligner_etude(
    db: SessionDb,
    principal: Carte,
    request: Request,
    response: Response,
    donnees: CarteCorrectionIn,
) -> EtudeOut:
    """Lève une incohérence en faisant reprendre à l'étude ce que porte sa transaction.

    `eticdocs.write` requis, comme toute écriture de la carte : HubSpot est souvent mal renseigné
    à la création, et la correction doit rester à portée de qui suit l'étude. Rien n'est transmis
    par la carte hormis la transaction : identifiant, type et convention cadre sont relus dans
    HubSpot. Proposée par `CarteContexteOut.correction`.
    """
    _exiger(principal, PERMISSION_WRITE)

    etude = etudes.chercher_par_deal(db, donnees.hubspot_deal_id)
    if etude is None:
        raise not_found(MESSAGE_SANS_ETUDE, hubspot_deal_id=donnees.hubspot_deal_id)

    with chronometrage.mesurer(request, "alignement"):
        etude = await alignement_hubspot.aligner_etude(
            db, etude_id=etude.id, principal=principal, request=request
        )
    chronometrage.publier(request, response, route="aligner-etude")
    return EtudeOut.model_validate(etude)


@router.post(
    "/rattacher-etude",
    summary="Rattache à cette transaction l'étude dont elle dérive l'identifiant (§5.1.1)",
)
async def rattacher_etude(
    db: SessionDb,
    principal: Carte,
    request: Request,
    response: Response,
    donnees: CarteCorrectionIn,
) -> EtudeOut:
    """Résout un identifiant en double quand la transaction de l'étude ne la désigne plus.

    `eticdocs.write` requis. Refusé tant que l'autre transaction revendique l'étude : c'est alors
    à HubSpot de trancher. Proposée par `CarteContexteOut.correction`.
    """
    _exiger(principal, PERMISSION_WRITE)

    with chronometrage.mesurer(request, "rattachement"):
        etude = await alignement_hubspot.rattacher_etude(
            db, hubspot_deal_id=donnees.hubspot_deal_id, principal=principal, request=request
        )
    chronometrage.publier(request, response, route="rattacher-etude")
    return EtudeOut.model_validate(etude)


@router.post(
    "/liaison/demarrer",
    summary="Ouvre un liage de compte et rend le lien de connexion (AUTH-05)",
)
async def demarrer_liaison(request: Request) -> CarteLiageOut:
    """Premier temps du liage : rend l'URL que la carte fait ouvrir dans un onglet.

    **Pas gardé par `get_principal_carte`** : cette garde lève `account_link_required` quand
    la liaison manque, c'est-à-dire exactement le cas que cet endpoint sert à résoudre. La
    signature, elle, est vérifiée — c'est elle, et rien d'autre, qui fixe l'identité HubSpot
    enregistrée côté serveur avec le jeton (table `jetons_liage`, AUTH-03) ; le jeton ne porte
    qu'un nonce.

    Aucune session n'est requise, et pour cause : une requête `hubspot.fetch()` est relayée
    par les serveurs de HubSpot et ne porte aucun cookie. C'est tout l'objet du jeton de
    liage (`auth/liage_carte.py`).
    """
    return CarteLiageOut(url_liage=await liaisons_compte.demarrer_liage(request))
