"""Avenants rattachés au document qu'ils complètent — cahier §5.3, décision §15.14 (2026-10-05).

Trois règles, et ce module les tient toutes :

- un **type d'avenant** est un type lié, dans `types_document_avenants`, aux types qu'il complète
  (AV → CE, CC, BC ; ARM → RM). C'est le lien qui le fait avenant, pas sa famille ; les liens se
  configurent dans l'admin (`remplacer_parents`) ;
- un **document** d'un type d'avenant désigne son document d'origine (`document_parent_id`) :
  même étude, d'un type lié, **signé**, et qui n'est pas lui-même un avenant — un avenant se
  rattache toujours au document d'origine, jamais à un autre avenant. Contrôlé à l'écriture, par
  l'import comme par la génération (`verifier_parent`) : le contrôle est le même des deux côtés ;
- les avenants d'un même document se **numérotent** dans l'ordre de leur création : AV1, AV2…
  (`rang`).

La règle « parent obligatoire » ne vaut qu'à l'écriture : les AV et ARM référencés avant la
migration `0023` restent sans parent (`DATABASE.md` §4.5).

Chaque document est servi **prêt à afficher** (`champs_sortie`), à l'admin comme à la carte :
son rang d'avenant, les types d'avenant qu'il accepte à l'import (`types_acceptes`) et ceux
qu'on peut y générer (`types_possibles`, ceux que la génération accepterait). Aucun écran n'a
de règle à recopier.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased, selectinload

from app.auth.deps import Principal
from app.core.constants import FAMILLE_INTERVENANT
from app.core.errors import champ_refuse, conflict, not_found
from app.models import Document, Etude, TypeDocument
from app.schemas.document import TypeAvenantOut
from app.services import statuts_document, types_document

#: `details.operation` de l'entrée `type.modification` qui journalise un changement de liens.
OPERATION_AVENANTS: Final[str] = "avenants"

#: `details.errors[0].type` des refus `422` sur `document_parent_id` (import, génération).
RAISON_PARENT_OBLIGATOIRE: Final[str] = "document_parent_obligatoire"
RAISON_PARENT_NON_ATTENDU: Final[str] = "document_parent_non_attendu"
RAISON_PARENT_AVENANT: Final[str] = "document_parent_avenant"
RAISON_PARENT_TYPE_NON_LIE: Final[str] = "document_parent_type_non_lie"
#: `details.errors[0].type` d'un intervenant fourni qui n'est pas celui du document d'origine.
RAISON_INTERVENANT_DIFFERENT: Final[str] = "intervenant_different_du_parent"

#: `details.raison` d'un avenant demandé sur un document qui n'est pas signé (`409`).
RAISON_PARENT_NON_SIGNE: Final[str] = "document_parent_non_signe"

#: Refus d'une configuration de liens (`PUT /types-document/{id}/parents`).
RAISON_LIEN_SOI_MEME: Final[str] = "lien_vers_soi_meme"
RAISON_LIEN_PARENT_AVENANT: Final[str] = "lien_parent_avenant"
RAISON_LIEN_TYPE_PARENT: Final[str] = "lien_type_deja_parent"
RAISON_LIEN_FAMILLES: Final[str] = "lien_familles_incompatibles"
RAISON_LIEN_UTILISE: Final[str] = "lien_utilise"


def est_type_avenant(type_document: TypeDocument) -> bool:
    """Le type complète-t-il un autre type ? C'est le lien qui le dit, pas la famille."""
    return bool(type_document.types_parents)


def types_acceptes(document: Document) -> list[TypeDocument]:
    """Types d'avenant que ce document peut recevoir **par import** — vide s'il n'est pas signé,
    s'il est lui-même un avenant ou si aucun type d'avenant non archivé ne complète son type.

    Ce que `verifier_parent` accepte, et que l'import des types archivés refuse : sans exigence
    de template, un avenant importé n'est pas généré.
    """
    if document.document_parent_id is not None or document.statut != statuts_document.STATUT_SIGNE:
        return []
    return [
        type_avenant
        for type_avenant in document.type_document.types_avenant
        if not type_avenant.archive
    ]


def types_possibles(document: Document) -> list[TypeDocument]:
    """Types d'avenant qu'on peut **générer** sur ce document : ceux qu'il accepte et que la
    génération accepterait (`types_document.est_proposable`).

    « + → Faire un avenant » s'affiche quand la liste n'est pas vide, et propose ses entrées ;
    la régénération d'un document signé les suggère (GEN-06).
    """
    return [
        type_avenant
        for type_avenant in types_acceptes(document)
        if types_document.est_proposable(type_avenant)
    ]


def rang(parent: Document, *, remplace: Document | None = None) -> int:
    """Numéro de l'avenant à produire : AV1, AV2… compté parmi les avenants du même parent.

    Un brouillon remplacé (GEN-06) garde son numéro ; sinon, le suivant.
    """
    avenants = list(parent.avenants)
    if remplace is not None and remplace in avenants:
        return avenants.index(remplace) + 1
    return len(avenants) + 1


def rang_avenant(document: Document) -> int | None:
    """Rang d'un avenant parmi ceux de son document d'origine — celui de son nom de fichier
    (`rang`) ; `None` hors avenant, et pour un avenant référencé avant `0023`, sans parent."""
    parent = document.document_parent
    return None if parent is None else rang(parent, remplace=document)


def champs_sortie(document: Document) -> dict[str, Any]:
    """Champs d'avenant d'un document servi (`schemas/document.py::AvenantsOut`), à déplier
    dans la sortie de l'admin comme dans celle de la carte."""
    return {
        "document_parent_id": document.document_parent_id,
        "rang_avenant": rang_avenant(document),
        "types_avenant_acceptes": [
            TypeAvenantOut.model_validate(type_avenant) for type_avenant in types_acceptes(document)
        ],
        "types_avenant_possibles": [
            TypeAvenantOut.model_validate(type_avenant)
            for type_avenant in types_possibles(document)
        ],
    }


def verifier_parent(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    document_parent_id: int | None,
    hubspot_contact_id: str | None,
) -> tuple[Document | None, str | None]:
    """Contrôle le document d'origine d'un avenant, **avant** tout dépôt ou toute copie.

    Partagé par l'import (ADM-02) et la génération (GEN-03), comme `verifier_intervenant` :
    les deux rattachent un document, et un avenant importé est aussi mal formé sans parent
    qu'un avenant généré. Rend le parent (ou `None`) et l'intervenant à retenir — pour un type
    de la famille `intervenant` (ARM), celui du RM d'origine, que l'appelant n'a pas à fournir.

    Refus :

    - `422` sur `document_parent_id` : type d'avenant sans parent, parent posé sur un type qui
      n'est pas un avenant, parent qui est lui-même un avenant, ou dont le type n'est pas lié ;
    - `404` : parent inconnu ou d'une autre étude — la carte d'une transaction n'apprend pas
      qu'un document existe ailleurs ;
    - `409 document_parent_non_signe` : seul un document signé reçoit un avenant ;
    - `422` sur `hubspot_contact_id` : intervenant fourni différent de celui du parent.
    """
    if not est_type_avenant(type_document):
        if document_parent_id is None:
            return None, hubspot_contact_id
        raise champ_refuse(
            "document_parent_id",
            f"Un document de type « {type_document.code} » n'est pas un avenant : il ne se "
            "rattache à aucun document d'origine.",
            type_=RAISON_PARENT_NON_ATTENDU,
            type_code=type_document.code,
        )
    if document_parent_id is None:
        raise champ_refuse(
            "document_parent_id",
            f"Un avenant de type « {type_document.code} » se rattache au document signé qu'il "
            "complète : choisissez-le.",
            type_=RAISON_PARENT_OBLIGATOIRE,
            type_code=type_document.code,
            types_parents=[parent.code for parent in type_document.types_parents],
        )

    parent = db.get(Document, document_parent_id)
    if parent is None or parent.etude_id != etude.id:
        raise not_found(
            "Document d'origine introuvable dans cette étude.",
            document_parent_id=document_parent_id,
        )
    if parent.document_parent_id is not None:
        raise champ_refuse(
            "document_parent_id",
            "Ce document est lui-même un avenant : un avenant se rattache au document d'origine.",
            type_=RAISON_PARENT_AVENANT,
            document_parent_id=document_parent_id,
        )
    if parent.type_document_id not in {lie.id for lie in type_document.types_parents}:
        raise champ_refuse(
            "document_parent_id",
            f"Un avenant de type « {type_document.code} » ne complète pas un document de type "
            f"« {parent.type_document.code} ».",
            type_=RAISON_PARENT_TYPE_NON_LIE,
            document_parent_id=document_parent_id,
            type_code=type_document.code,
            type_parent_code=parent.type_document.code,
        )
    if parent.statut != statuts_document.STATUT_SIGNE:
        raise conflict(
            "Seul un document signé peut recevoir un avenant.",
            raison=RAISON_PARENT_NON_SIGNE,
            document_parent_id=document_parent_id,
            statut=parent.statut,
        )

    contact = hubspot_contact_id
    if type_document.famille == FAMILLE_INTERVENANT:
        fourni = (hubspot_contact_id or "").strip() or None
        if fourni is not None and fourni != parent.hubspot_contact_id:
            raise champ_refuse(
                "hubspot_contact_id",
                "L'avenant concerne l'intervenant du document qu'il complète : laissez ce "
                "champ vide, ou choisissez le même intervenant.",
                type_=RAISON_INTERVENANT_DIFFERENT,
                document_parent_id=document_parent_id,
            )
        contact = parent.hubspot_contact_id
    return parent, contact


# --------------------------------------------------------------------------------------
# Configuration des liens (ADM-03)
# --------------------------------------------------------------------------------------


def remplacer_parents(
    db: Session,
    *,
    type_document_id: int,
    type_parent_ids: Sequence[int],
    principal: Principal,
    request: Any = None,
) -> TypeDocument:
    """Remplace la liste des types que ce type complète — vide : il n'est plus un avenant.

    Refus, tous avant écriture :

    - `404` sur le type ; `422` sur `type_parent_ids` pour un type inconnu, le type lui-même,
      un type qui est lui-même un avenant (un avenant complète le document d'origine), ou une
      famille incompatible (un avenant de la famille `intervenant` complète un document de la
      même famille, et seulement lui — il en reprend l'intervenant) ;
    - `409 lien_type_deja_parent` : ce type est déjà complété par des avenants ;
    - `409 lien_utilise` : un lien retiré est employé par un document rattaché.

    Journalisé en `type.modification`, `details.operation = "avenants"` (NFR-04).
    """
    type_avenant = types_document.obtenir(db, type_document_id)
    demandes = list(dict.fromkeys(type_parent_ids))
    # Une requête pour tous les parents, leurs propres liens avec : un parent qui est lui-même un
    # avenant est refusé plus bas.
    trouves = {
        parent.id: parent
        for parent in db.execute(
            select(TypeDocument)
            .where(TypeDocument.id.in_(demandes))
            .options(selectinload(TypeDocument.types_parents))
        ).scalars()
    }
    inconnu = next((parent_id for parent_id in demandes if parent_id not in trouves), None)
    if inconnu is not None:
        raise champ_refuse(
            "type_parent_ids",
            "Un type demandé n'existe pas.",
            type_="type_inconnu",
            type_document_id=inconnu,
        )
    parents = [trouves[parent_id] for parent_id in demandes]

    if type_avenant.id in demandes:
        raise champ_refuse(
            "type_parent_ids",
            "Un type ne peut pas être un avenant de lui-même.",
            type_=RAISON_LIEN_SOI_MEME,
        )
    if avenants_parents := sorted(parent.code for parent in parents if parent.types_parents):
        raise champ_refuse(
            "type_parent_ids",
            "Un avenant complète le document d'origine, jamais un autre avenant : retirez "
            "ces types.",
            type_=RAISON_LIEN_PARENT_AVENANT,
            codes=avenants_parents,
        )
    intervenant = type_avenant.famille == FAMILLE_INTERVENANT
    if incompatibles := sorted(
        parent.code for parent in parents if (parent.famille == FAMILLE_INTERVENANT) != intervenant
    ):
        raise champ_refuse(
            "type_parent_ids",
            "Un avenant de la famille « intervenant » complète un document de la même famille, "
            "et seulement lui.",
            type_=RAISON_LIEN_FAMILLES,
            codes=incompatibles,
        )
    if parents and type_avenant.types_avenant:
        raise conflict(
            "Ce type reçoit déjà des avenants : il ne peut pas en être un lui-même.",
            raison=RAISON_LIEN_TYPE_PARENT,
            type_document_id=type_avenant.id,
            avenants=[avenant.code for avenant in type_avenant.types_avenant],
        )

    retires = {parent.id for parent in type_avenant.types_parents} - set(demandes)
    if retires:
        avenant_doc, parent_doc = aliased(Document), aliased(Document)
        utilises = sorted(
            set(
                db.execute(
                    select(TypeDocument.code)
                    .join(parent_doc, parent_doc.type_document_id == TypeDocument.id)
                    .join(avenant_doc, avenant_doc.document_parent_id == parent_doc.id)
                    .where(
                        avenant_doc.type_document_id == type_avenant.id,
                        TypeDocument.id.in_(retires),
                    )
                ).scalars()
            )
        )
        if utilises:
            raise conflict(
                "Des avenants de ce type sont rattachés à des documents de ces types : le lien "
                "ne peut plus être retiré.",
                raison=RAISON_LIEN_UTILISE,
                type_document_id=type_avenant.id,
                codes=utilises,
            )

    avant = [parent.code for parent in type_avenant.types_parents]
    type_avenant.types_parents = sorted(parents, key=lambda parent: parent.code)
    db.flush()
    types_document.journaliser(
        db,
        principal,
        type_document=type_avenant,
        operation=OPERATION_AVENANTS,
        request=request,
        types_parents_avant=avant,
        types_parents=[parent.code for parent in type_avenant.types_parents],
    )
    return type_avenant
