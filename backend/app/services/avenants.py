"""Avenants rattachés au document qu'ils complètent — cahier §5.3, décisions §15.14 (2026-10-05)
et §15.29 (2026-10-20).

Quatre règles, et ce module les tient toutes :

- un **type d'avenant** est un type lié, dans `types_document_avenants`, aux types qu'il complète
  (CEAV, CERU → CE ; BCAV, BCRE, BCRU → BC ; RMAV, RMRU → RM). C'est le lien qui le fait
  avenant, pas sa famille ; les liens se configurent dans l'admin (`configurer_avenants`),
  depuis l'avenant comme depuis le type qu'il complète, qui doit **recevoir des avenants**
  (`types_document.accepte_avenants`) ;
- un **document** d'un type d'avenant désigne son document d'origine (`document_parent_id`) :
  même étude, d'un type lié, **signé**, et qui n'est pas lui-même un avenant — un avenant se
  rattache toujours au document d'origine, jamais à un autre avenant. Contrôlé à l'écriture, par
  l'import comme par la génération (`verifier_parent`) : le contrôle est le même des deux côtés ;
- les avenants d'un même document se **numérotent** dans l'ordre de leur création, chaque type
  d'avenant à part (§15.27) : BC AV1, BC AV2… ; BC RE1… (`rang`) ;
- une **rupture** termine l'étude ou la mission : un document d'origine n'en a qu'une, qui n'a
  pas de numéro, et une seconde est refusée dès que la première est envoyée ou signée (§15.29) —
  à la génération et à l'import (`verifier_parent`), puis sous verrou du document d'origine au
  référencement d'un import et au changement de statut (`refuser_seconde_rupture`).

Le module dit aussi ce qui a modifié le contrat d'une étude, pour qu'un document généré ensuite
le cite (`modifications_signees`, §15.27).

La règle « parent obligatoire » ne vaut qu'à l'écriture : un document référencé avant que son
type ne devienne un type d'avenant reste sans parent (`DATABASE.md` §4.5).

Chaque document est servi **prêt à afficher** (`champs_sortie`), à l'admin comme à la carte :
son rang d'avenant, les types d'avenant qu'il accepte à l'import (`types_acceptes`) et ceux
qu'on peut y générer (`types_possibles`, ceux que la génération accepterait). Aucun écran n'a
de règle à recopier.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final

from sqlalchemy import select, update
from sqlalchemy.orm import Session, aliased

from app.auth.deps import Principal
from app.core import libelles, natures, references
from app.core.errors import AppError, champ_refuse, conflict, not_found
from app.models import Document, Etude, TypeDocument
from app.schemas.document import TypeAvenantOut
from app.services import statuts_document, types_document
from app.services.resolution_balises import ModificationSignee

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
#: `details.raison` d'une seconde rupture, la première étant envoyée ou signée (`409`, §15.29).
RAISON_RUPTURE_EXISTANTE: Final[str] = "rupture_deja_engagee"

#: Refus d'une configuration de liens (`PUT /types-document/{id}/avenants`).
RAISON_LIEN_SOI_MEME: Final[str] = "lien_vers_soi_meme"
RAISON_LIEN_PARENT_AVENANT: Final[str] = "lien_parent_avenant"
RAISON_LIEN_TYPE_PARENT: Final[str] = "lien_type_deja_parent"
RAISON_LIEN_FAMILLES: Final[str] = "lien_familles_incompatibles"
RAISON_LIEN_UTILISE: Final[str] = "lien_utilise"
#: L'autre document (§15.59) n'entre dans aucun lien d'avenant.
RAISON_LIEN_HORS_CATEGORIE: Final[str] = "lien_hors_categorie"


def types_acceptes(document: Document) -> list[TypeDocument]:
    """Types d'avenant que ce document peut recevoir **par import** — vide s'il n'est pas signé,
    s'il est lui-même un avenant ou si aucun type d'avenant non archivé ne complète son type.

    Ce que `verifier_parent` accepte, et que l'import des types archivés refuse : sans exigence
    de template, un avenant importé n'est pas généré.
    """
    if document.document_parent_id is not None or document.statut != statuts_document.STATUT_SIGNE:
        return []
    rompu = rupture_engagee(document) is not None
    return [
        type_avenant
        for type_avenant in document.type_document.types_avenant
        if not type_avenant.archive and not (rompu and est_rupture(type_avenant))
    ]


def est_rupture(type_document: TypeDocument) -> bool:
    """Le type est une rupture (CERU, BCRU, RMRU) : sa nature le dit (`natures.modification`)."""
    return natures.modification(type_document.nature) == natures.MODIFICATION_RUPTURE


def rupture_engagee(parent: Document) -> Document | None:
    """La rupture **envoyée ou signée** de ce document d'origine, `None` s'il n'en a pas — un
    brouillon ne compte pas : il se régénère (GEN-06). Une seule rupture par document (§15.29)."""
    return next(
        (
            avenant
            for avenant in parent.avenants
            if est_rupture(avenant.type_document)
            and avenant.statut != statuts_document.STATUT_BROUILLON
        ),
        None,
    )


def _refus_rupture(rupture: Document, *, document_parent_id: int) -> AppError:
    return conflict(
        f"Ce document a déjà son avenant de rupture ({rupture.nom_fichier}), "
        f"{libelles.libelle(libelles.STATUTS_DOCUMENT, rupture.statut).lower()} : il ne "
        "peut en avoir qu'un.",
        raison=RAISON_RUPTURE_EXISTANTE,
        document_parent_id=document_parent_id,
        document_id=rupture.id,
    )


def verrouiller_parent(db: Session, parent_id: int) -> None:
    """Verrou de ligne du document d'origine jusqu'au `commit` : un `UPDATE` sans effet (le
    `SELECT … FOR UPDATE` serait ignoré sous SQLite). Les gestes qui comptent les avenants d'un
    même document s'y sérialisent, la génération comprise (`generation/ecriture._verrouiller_rang`).
    """
    db.execute(
        update(Document)
        .where(Document.id == parent_id)
        .values(document_parent_id=Document.document_parent_id)
        .execution_options(synchronize_session=False)
    )


def refuser_seconde_rupture(
    db: Session, *, document_parent_id: int, type_document: TypeDocument, sauf: int | None = None
) -> None:
    """Engager (envoyer, signer, importer envoyée ou signée) une rupture de ce document
    d'origine : `409 rupture_deja_engagee` s'il en a déjà une autre envoyée ou signée (§15.29).

    `verifier_parent` le dit avant tout dépôt, mais ne voit pas un geste concurrent : ici, sous
    verrou du document d'origine (`verrouiller_parent`), les avenants sont relus en base, statut
    compris — `sauf` exclut le document engagé lui-même. Sans effet pour un autre type. La base
    ne porte pas la règle : la sorte « rupture » se lit sur le type, pas sur `documents`.
    """
    if not est_rupture(type_document):
        return
    verrouiller_parent(db, document_parent_id)
    requete = select(Document).where(
        Document.document_parent_id == document_parent_id,
        Document.statut != statuts_document.STATUT_BROUILLON,
    )
    if sauf is not None:
        requete = requete.where(Document.id != sauf)
    engages = db.scalars(
        requete.order_by(Document.created_at, Document.id).execution_options(populate_existing=True)
    )
    rupture = next((avenant for avenant in engages if est_rupture(avenant.type_document)), None)
    if rupture is not None:
        raise _refus_rupture(rupture, document_parent_id=document_parent_id)


def types_possibles(document: Document) -> list[TypeDocument]:
    """Types d'avenant qu'on peut **générer** sur ce document : ceux qu'il accepte et que la
    génération accepterait pour son étude (`types_document.est_proposable`, avec le type de
    contrat de l'étude : un template par contrat peut seul s'appliquer).

    « + → Faire un avenant » s'affiche quand la liste n'est pas vide, et propose ses entrées ;
    la régénération d'un document signé les suggère (GEN-06).
    """
    acceptes = types_acceptes(document)
    if not acceptes:
        return []
    type_contrat = document.etude.type_contrat
    return [
        type_avenant
        for type_avenant in acceptes
        if types_document.est_proposable(type_avenant, type_contrat)
    ]


def rang(parent: Document, type_document_id: int, *, remplace: Document | None = None) -> int:
    """Numéro de l'avenant à produire, compté parmi les avenants **du même type** au même
    parent (§15.27) : BC AV1, BC AV2… d'un côté, BC RE1… de l'autre.

    Un brouillon remplacé (GEN-06) garde son numéro ; sinon, le suivant. Une rupture est
    comptée aussi — la génération s'en sert contre les créations concurrentes —, mais son
    numéro ne s'imprime nulle part (§15.29).
    """
    avenants = [
        avenant for avenant in parent.avenants if avenant.type_document_id == type_document_id
    ]
    if remplace is not None and remplace in avenants:
        return avenants.index(remplace) + 1
    return len(avenants) + 1


def modifications_signees(
    db: Session, etude: Etude
) -> tuple[ModificationSignee | None, ModificationSignee | None]:
    """Le dernier **avenant** et le dernier **bon de commande rectificatif** signés au document
    d'origine de l'étude — le document de la nature de son contrat (CE, CC ou BC, §5.1.1) —,
    chacun `None` s'il n'y en a aucun (§15.27).

    Les balises `etude.avenant_signe`, `etude.dernier_avenant.*`, `etude.rectificatif_signe`,
    `etude.dernier_rectificatif.*` et `etude.contrat_en_vigueur.*` (RM, PVF, PVFR…) les lisent.
    La sorte d'un avenant vient de sa nature (`natures.modification`) : une rupture et un
    avenant d'un type libre n'y comptent pas. Le numéro est celui de `rang`, dans sa nature ; la
    référence descend du contrat de l'étude (`3732/CE/AV1`, `3985/BC1/RE1`, §15.29). Un
    rectificatif réécrit tout le BC : un avenant créé avant le dernier rectificatif signé ne
    compte plus. Plusieurs documents d'origine (une CE signée puis régénérée) : le plus haut
    numéro signé de tous.
    """
    origines = db.scalars(
        select(Document)
        .join(Document.type_document)
        .where(Document.etude_id == etude.id, TypeDocument.nature == etude.type_contrat)
        .order_by(Document.created_at, Document.id)
    )
    avenant: int | None = None
    rectificatif: int | None = None
    for origine in origines:
        rangs: dict[int, int] = {}
        derniers: dict[str, int] = {}
        for document in origine.avenants:
            rangs[document.type_document_id] = rangs.get(document.type_document_id, 0) + 1
            sorte = natures.modification(document.type_document.nature)
            if document.statut != statuts_document.STATUT_SIGNE or sorte not in (
                natures.MODIFICATION_AVENANT,
                natures.MODIFICATION_RECTIFICATIF,
            ):
                continue
            if sorte == natures.MODIFICATION_RECTIFICATIF:
                derniers.pop(natures.MODIFICATION_AVENANT, None)
            derniers[sorte] = rangs[document.type_document_id]
        if (numero := derniers.get(natures.MODIFICATION_AVENANT)) is not None:
            avenant = max(numero, avenant or 0)
        if (numero := derniers.get(natures.MODIFICATION_RECTIFICATIF)) is not None:
            rectificatif = max(numero, rectificatif or 0)

    contrat = references.reference_contrat(etude.numero, etude.type_contrat)

    def signee(sorte: str, numero: int | None) -> ModificationSignee | None:
        if numero is None:
            return None
        return ModificationSignee(
            numero=numero, reference=references.reference_modification(contrat, sorte, numero)
        )

    return (
        signee(natures.MODIFICATION_AVENANT, avenant),
        signee(natures.MODIFICATION_RECTIFICATIF, rectificatif),
    )


def rang_avenant(document: Document) -> int | None:
    """Rang d'un avenant parmi ceux de son type au même document d'origine — celui de son nom
    de fichier (`rang`) ; `None` hors avenant, pour une rupture, qui n'a pas de numéro (§15.29),
    et pour un document sans parent, référencé avant que son type ne devienne un type d'avenant."""
    parent = document.document_parent
    if parent is None or est_rupture(document.type_document):
        return None
    return rang(parent, document.type_document_id, remplace=document)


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
    qui a l'intervenant pour cible (RMAV, RMRU), celui du RM d'origine, que l'appelant n'a pas à
    fournir.

    Refus :

    - `422` sur `document_parent_id` : type d'avenant sans parent, parent posé sur un type qui
      n'est pas un avenant, parent qui est lui-même un avenant, ou dont le type n'est pas lié ;
    - `404` : parent inconnu ou d'une autre étude — la carte d'une transaction n'apprend pas
      qu'un document existe ailleurs ;
    - `409 document_parent_non_signe` : seul un document signé reçoit un avenant ;
    - `409 rupture_deja_engagee` : une rupture, alors que le document en a déjà une envoyée ou
      signée — une seule par document (§15.29) ; le brouillon d'une rupture se régénère ;
    - `422` sur `hubspot_contact_id` : intervenant fourni différent de celui du parent.
    """
    if not types_document.est_type_avenant(type_document):
        if document_parent_id is None:
            return None, hubspot_contact_id
        raise champ_refuse(
            "document_parent_id",
            f"Un document de type « {type_document.code_affiche} » n'est pas un avenant : il ne se "
            "rattache à aucun document d'origine.",
            type_=RAISON_PARENT_NON_ATTENDU,
            type_code=type_document.code,
        )
    if document_parent_id is None:
        raise champ_refuse(
            "document_parent_id",
            f"Un avenant de type « {type_document.code_affiche} » se rattache au document signé "
            "qu'il complète : choisissez-le.",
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
            f"Un avenant de type « {type_document.code_affiche} » ne complète pas un document de "
            f"type « {parent.type_document.code_affiche} ».",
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
    if est_rupture(type_document) and (rupture := rupture_engagee(parent)) is not None:
        raise _refus_rupture(rupture, document_parent_id=document_parent_id)

    contact = hubspot_contact_id
    if type_document.cible == natures.CIBLE_INTERVENANT:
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


def _types_demandes(db: Session, champ: str, ids: Sequence[int]) -> list[TypeDocument]:
    """Les types demandés, dans l'ordre et sans doublon — `422` sur `champ` si l'un manque."""
    demandes = list(dict.fromkeys(ids))
    trouves = {
        type_document.id: type_document
        for type_document in db.execute(
            select(TypeDocument).where(TypeDocument.id.in_(demandes))
        ).scalars()
    }
    inconnu = next((type_id for type_id in demandes if type_id not in trouves), None)
    if inconnu is not None:
        raise champ_refuse(
            champ, "Un type demandé n'existe pas.", type_="type_inconnu", type_document_id=inconnu
        )
    return [trouves[type_id] for type_id in demandes]


def _liens_utilises(db: Session, retires: set[tuple[int, int]]) -> list[str]:
    """Liens retirés (`(avenant, parent)`) qu'un document rattaché emploie, en `AV → CE`."""
    if not retires:
        return []
    avenant_doc, parent_doc = aliased(Document), aliased(Document)
    type_avenant, type_parent = aliased(TypeDocument), aliased(TypeDocument)
    paires = db.execute(
        select(type_avenant.id, type_avenant.code, type_parent.id, type_parent.code)
        .join(avenant_doc, avenant_doc.type_document_id == type_avenant.id)
        .join(parent_doc, avenant_doc.document_parent_id == parent_doc.id)
        .join(type_parent, parent_doc.type_document_id == type_parent.id)
        .where(type_avenant.id.in_({a for a, _ in retires}))
        .distinct()
    ).all()
    return sorted(
        f"{code_avenant} → {code_parent}"
        for id_avenant, code_avenant, id_parent, code_parent in paires
        if (id_avenant, id_parent) in retires
    )


def configurer_avenants(
    db: Session,
    *,
    type_document_id: int,
    accepte_avenants: bool,
    types_parents_ids: Sequence[int],
    types_avenant_ids: Sequence[int],
    principal: Principal,
    request: Any = None,
) -> TypeDocument:
    """Règle, en une fois, la place d'un type parmi les avenants (§5.3, §15.14, §15.15).

    Un type est l'un des trois, jamais deux à la fois :

    - un type qui **reçoit des avenants** (`accepte_avenants`) — `types_avenant_ids` dit alors
      lesquels le complètent ; il n'est l'avenant de personne ;
    - un **type d'avenant** — `types_parents_ids` non vide, les types qu'il complète, qui tous
      reçoivent des avenants ;
    - ni l'un ni l'autre.

    Les deux côtés d'un même lien se règlent ainsi depuis n'importe lequel des deux types : la
    convention dit quels avenants elle reçoit, l'avenant dit ce qu'il complète.

    Refus, tous avant écriture :

    - `404` sur le type ; `422` sur `types_parents_ids` ou `types_avenant_ids` : type inconnu, le
      type lui-même, les deux listes à la fois, un parent qui ne reçoit pas d'avenant, un avenant
      qui en reçoit lui-même (un avenant complète le document d'origine), une cible
      incompatible (un avenant qui a l'intervenant pour cible complète un type de même cible,
      et seulement lui — il en reprend l'intervenant) ;
    - `409 balises_hors_avenant` : le type, ou un avenant qu'il cesse de recevoir et qui n'a
      pas d'autre type d'origine, cesse d'être un avenant alors qu'il emploie des balises qui
      lisent le document d'origine — il ne les remplirait plus ;
    - `409 lien_utilise` : un lien retiré est employé par un document rattaché.

    Journalisé en `type.modification`, `details.operation = "avenants"` (NFR-04).
    """
    type_document = types_document.obtenir(db, type_document_id)
    parents = _types_demandes(db, "types_parents_ids", types_parents_ids)
    avenants = _types_demandes(db, "types_avenant_ids", types_avenant_ids)

    # L'autre document (§15.59) n'entre dans aucun lien, d'un côté comme de l'autre.
    for champ, lies, demande in (
        ("types_parents_ids", parents, bool(parents)),
        ("types_avenant_ids", avenants, accepte_avenants or bool(avenants)),
    ):
        if demande and any(lie.hors_categorie for lie in (type_document, *lies)):
            raise champ_refuse(
                champ,
                "Un document hors catégorie ne reçoit pas d'avenant et n'en est pas un.",
                type_=RAISON_LIEN_HORS_CATEGORIE,
            )

    if accepte_avenants and parents:
        raise champ_refuse(
            "types_parents_ids",
            "Un type qui reçoit des avenants n'est l'avenant d'aucun autre.",
            type_=RAISON_LIEN_TYPE_PARENT,
        )
    if avenants and not accepte_avenants:
        raise champ_refuse(
            "types_avenant_ids",
            "Indiquez que ce type reçoit des avenants avant de choisir lesquels.",
            type_="avenants_non_acceptes",
        )
    for champ, lies in (("types_parents_ids", parents), ("types_avenant_ids", avenants)):
        if type_document in lies:
            raise champ_refuse(
                champ, "Un type ne peut pas être lié à lui-même.", type_=RAISON_LIEN_SOI_MEME
            )
        intervenant = type_document.cible == natures.CIBLE_INTERVENANT
        if incompatibles := sorted(
            lie.code for lie in lies if (lie.cible == natures.CIBLE_INTERVENANT) != intervenant
        ):
            raise champ_refuse(
                champ,
                "Un avenant qui désigne un intervenant complète un document qui en désigne un, "
                "et seulement lui.",
                type_=RAISON_LIEN_FAMILLES,
                codes=incompatibles,
            )
    if refuses := sorted(parent.code for parent in parents if not parent.accepte_avenants):
        raise champ_refuse(
            "types_parents_ids",
            "Ces types ne reçoivent pas d'avenants : indiquez-le d'abord sur chacun d'eux.",
            type_=RAISON_LIEN_PARENT_AVENANT,
            codes=refuses,
        )
    if refuses := sorted(avenant.code for avenant in avenants if avenant.accepte_avenants):
        raise champ_refuse(
            "types_avenant_ids",
            "Ces types reçoivent eux-mêmes des avenants : un avenant complète le document "
            "d'origine, jamais un autre avenant.",
            type_=RAISON_LIEN_PARENT_AVENANT,
            codes=refuses,
        )

    if (
        types_document.est_type_avenant(type_document)
        and not parents
        and (balises := types_document.cles_hors_avenant(False, type_document.balises))
    ):
        raise conflict(
            "Des balises de ce type lisent le document d'origine d'un avenant : retirez-les avant "
            "qu'il cesse d'en être un.",
            raison=types_document.RAISON_BALISES_HORS_AVENANT,
            type_document_id=type_document.id,
            avenants={type_document.code: balises},
        )
    types_document.refuser_avenants_perdus(type_document, gardes=avenants)

    liens_avant = {(type_document.id, parent.id) for parent in type_document.types_parents} | {
        (avenant.id, type_document.id) for avenant in type_document.types_avenant
    }
    liens_apres = {(type_document.id, parent.id) for parent in parents} | {
        (avenant.id, type_document.id) for avenant in avenants
    }
    if utilises := _liens_utilises(db, liens_avant - liens_apres):
        raise conflict(
            "Des avenants sont déjà rattachés à des documents par ces liens : ils ne peuvent "
            "plus être retirés.",
            raison=RAISON_LIEN_UTILISE,
            type_document_id=type_document.id,
            liens=utilises,
        )

    avant = {
        "accepte_avenants": type_document.accepte_avenants,
        "types_parents": [parent.code for parent in type_document.types_parents],
        "types_avenant": [avenant.code for avenant in type_document.types_avenant],
    }
    type_document.accepte_avenants = accepte_avenants
    type_document.types_parents = sorted(parents, key=lambda parent: parent.code)
    type_document.types_avenant = sorted(avenants, key=lambda avenant: avenant.code)
    db.flush()
    types_document.journaliser(
        db,
        principal,
        type_document=type_document,
        operation=OPERATION_AVENANTS,
        request=request,
        avant=avant,
        accepte_avenants=accepte_avenants,
        types_parents=[parent.code for parent in type_document.types_parents],
        types_avenant=[avenant.code for avenant in type_document.types_avenant],
    )
    return type_document
