"""Référentiel des types de documents et de leurs balises — ADM-03 (cahier §8.3).

Le référentiel *existe* en base : les six types CE, CC, BC, FA, FI, FS sont posés par la
migration de données `0002` (MET-04, MET-05, `DATABASE.md` §7). Ce module en livre
l'**administration** : lecture, création, modification, désactivation, association d'un
template Drive et édition des balises.

Trois invariants tiennent tout le module :

- `role_destinataire` est une **clé de rôle métier** (`client`, `intervenant`, `signataire`,
  `payeur`), jamais un nom interne HubSpot : la traduction appartient exclusivement à
  `services/roles_hubspot.py` (MET-03, `DATABASE.md` §2). Le contrat d'entrée
  (`schemas/type_document.py`) n'accepte que ces quatre clés, et le `CHECK` de la table les
  redit côté base ;
- un type référencé n'est **jamais supprimé**, seulement désactivé (`actif=False`). Aucune
  route `DELETE` n'existe, et la FK `ON DELETE RESTRICT` de `documents.type_document_id`
  refuserait la suppression même par SQL direct (`DATABASE.md` §4.3) : l'historique des
  documents déjà classés reste lisible ;
- toute modification est journalisée (`type.modification`, NFR-04), y compris l'édition des
  balises — c'est la même surface d'administration.

Le Lot 1 ne stocke que la **définition** des balises ; leur résolution vers le contexte
GEN-01 relève du Lot 2 (§8.3). Rien ici n'anticipe cette sémantique.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.deps import Principal
from app.core.db import conflit_si_doublon
from app.core.errors import invalid_request, not_found
from app.models import Balise, TypeDocument
from app.schemas.type_document import BaliseIn, TypeDocumentCreationIn, TypeDocumentMajIn
from app.services import audit

#: Opérations portées dans `details` de l'entrée d'audit. L'action reste `type.modification`
#: (vocabulaire figé, `DATABASE.md` §4.7) : c'est `details.operation` qui distingue les cas,
#: pour ne pas multiplier les actions à filtrer dans l'écran d'audit.
OPERATION_CREATION: Final[str] = "creation"
OPERATION_MODIFICATION: Final[str] = "modification"
OPERATION_BALISES: Final[str] = "balises"


def _normaliser_code(code: str) -> str:
    """Code court, sans espace et en majuscules (`ce ` → `CE`).

    Le référentiel livré est en majuscules et `uq_types_document_code` est sensible à la
    casse : sans normalisation, « ce » créerait un second type que l'unicité laisserait
    passer et que l'explorateur filtrerait à vide (ADM-01 filtre par `code`).
    """
    normalise = code.strip().upper()
    if not normalise:
        raise invalid_request("Le code d'un type de document ne peut pas être vide.", code=code)
    return normalise


def _journaliser(
    db: Session,
    principal: Principal,
    *,
    type_document: TypeDocument,
    operation: str,
    request: Any = None,
    **details: Any,
) -> None:
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_TYPE_MODIFICATION,
        cible_type=audit.CIBLE_TYPE_DOCUMENT,
        cible_id=str(type_document.id),
        details={"operation": operation, "code": type_document.code, **details},
        request=request,
    )


def lister(db: Session, *, actifs_seulement: bool = False) -> Sequence[TypeDocument]:
    """Liste le référentiel des types de documents (ADM-03, MET-04).

    Tri par `code` : c'est l'ordre sous lequel les membres connaissent le référentiel, et il
    rend la liste stable d'un appel à l'autre. `selectinload` des balises parce que
    `TypeDocumentOut` les sert : sans lui, lister six types déclencherait sept requêtes.

    `actifs_seulement` sert les écrans de **saisie** (import, filtre) ; l'écran
    d'administration liste tout, y compris les types désactivés, sans quoi une désactivation
    serait irréversible depuis l'interface.
    """
    requete = select(TypeDocument).options(selectinload(TypeDocument.balises))
    if actifs_seulement:
        requete = requete.where(TypeDocument.actif.is_(True))
    return db.execute(requete.order_by(TypeDocument.code)).scalars().unique().all()


def obtenir(db: Session, type_document_id: int) -> TypeDocument:
    """Type de document par identifiant, ou 404 explicite (ADM-03)."""
    type_document = db.get(TypeDocument, type_document_id)
    if type_document is None:
        raise not_found("Type de document introuvable.", type_document_id=type_document_id)
    return type_document


def chercher_par_code(db: Session, code: str) -> TypeDocument | None:
    """Type de document par code (`CE`, `FA`, …), ou `None` — **ne lève pas**.

    Utilisé par les appelants qui savent quoi faire d'une absence (import : 400 citant le
    code fourni), plutôt que d'imposer un 404 qui désignerait la mauvaise ressource.
    """
    return db.execute(
        select(TypeDocument).where(TypeDocument.code == _normaliser_code(code))
    ).scalar_one_or_none()


def creer(
    db: Session,
    *,
    donnees: TypeDocumentCreationIn,
    principal: Principal,
    request: Any = None,
) -> TypeDocument:
    """Crée un type de document (ADM-03).

    Séquence : permission (garde du routeur) → écriture en transaction → audit. Le doublon
    de code est refusé en `409` par `conflit_si_doublon`, jamais en `500`.
    """
    type_document = TypeDocument(
        code=_normaliser_code(donnees.code),
        libelle=donnees.libelle,
        famille=donnees.famille,
        role_destinataire=donnees.role_destinataire,
        template_drive_file_id=donnees.template_drive_file_id,
        actif=True,
    )
    db.add(type_document)
    with conflit_si_doublon("Un type de document porte déjà ce code.", code=type_document.code):
        db.flush()

    _journaliser(
        db,
        principal,
        type_document=type_document,
        operation=OPERATION_CREATION,
        request=request,
        famille=type_document.famille,
        role_destinataire=type_document.role_destinataire,
    )
    return type_document


def modifier(
    db: Session,
    *,
    type_document_id: int,
    donnees: TypeDocumentMajIn,
    principal: Principal,
    request: Any = None,
) -> TypeDocument:
    """Modifie un type de document, dont sa désactivation logique (ADM-03).

    `exclude_unset` : seuls les champs **présents dans la requête** sont touchés. C'est ce
    qui distingue « je ne parle pas du template » de « je détache le template »
    (`template_drive_file_id: null`) — un `PATCH` qui ne ferait pas cette différence
    effacerait à chaque appel ce qu'il ne mentionne pas.

    `code` n'est pas modifiable (absent du schéma d'entrée) : le changer romprait la lecture
    des documents déjà classés, qui désignent leur type par son code dans l'explorateur et
    la carte.
    """
    type_document = obtenir(db, type_document_id)
    champs = donnees.model_dump(exclude_unset=True)
    if not champs:
        raise invalid_request("Aucune modification demandée.", type_document_id=type_document_id)

    avant = {champ: getattr(type_document, champ) for champ in champs}
    modifies = sorted(champ for champ, valeur in champs.items() if avant[champ] != valeur)
    for champ, valeur in champs.items():
        setattr(type_document, champ, valeur)
    type_document.updated_at = datetime.now(UTC)
    db.flush()

    _journaliser(
        db,
        principal,
        type_document=type_document,
        operation=OPERATION_MODIFICATION,
        request=request,
        champs_modifies=modifies,
        actif=type_document.actif,
    )
    return type_document


def lister_balises(db: Session, *, type_document_id: int) -> Sequence[Balise]:
    """Balises définies pour un type de document, dans leur ordre d'affichage (ADM-03, §8.3).

    Passe par `obtenir` : un type inexistant donne 404, et non une liste vide qui laisserait
    croire à un type sans balise.
    """
    obtenir(db, type_document_id)
    return (
        db.execute(
            select(Balise)
            .where(Balise.type_document_id == type_document_id)
            .order_by(Balise.ordre, Balise.cle)
        )
        .scalars()
        .all()
    )


def remplacer_balises(
    db: Session,
    *,
    type_document_id: int,
    balises: Sequence[BaliseIn],
    principal: Principal,
    request: Any = None,
) -> Sequence[Balise]:
    """Remplace intégralement la liste des balises d'un type (ADM-03).

    Remplacement plutôt que CRUD unitaire : l'admin édite une liste, et un remplacement
    atomique évite les états intermédiaires incohérents entre deux appels. Le doublon de clé
    est refusé **avant** toute écriture — `uq_balises_type_cle` le refuserait aussi, mais
    trop tard pour dire *quelle* clé est en double.

    La sémantique d'exécution des balises (résolution balise → valeur du contexte GEN-01)
    relève du Lot 2 ; le Lot 1 n'en stocke que la définition, dans un format stable (§8.3).
    """
    type_document = obtenir(db, type_document_id)

    cles = [balise.cle.strip() for balise in balises]
    if "" in cles:
        raise invalid_request("Une balise doit porter une clé.", type_document_id=type_document_id)
    doublons = sorted({cle for cle in cles if cles.count(cle) > 1})
    if doublons:
        raise invalid_request(
            "Deux balises ne peuvent pas porter la même clé.",
            type_document_id=type_document_id,
            cles_en_double=doublons,
        )

    # `delete-orphan` sur la relation : vider la collection supprime les lignes retirées,
    # sans `DELETE` manuel ni risque d'orpheline.
    type_document.balises.clear()
    db.flush()
    for rang, balise in enumerate(balises):
        type_document.balises.append(
            Balise(
                cle=cles[rang],
                description=balise.description,
                ordre=balise.ordre,
            )
        )
    with conflit_si_doublon(
        "Les balises de ce type n'ont pas pu être enregistrées : clé en double.",
        type_document_id=type_document_id,
    ):
        db.flush()

    _journaliser(
        db,
        principal,
        type_document=type_document,
        operation=OPERATION_BALISES,
        request=request,
        balises=cles,
    )
    return lister_balises(db, type_document_id=type_document_id)
