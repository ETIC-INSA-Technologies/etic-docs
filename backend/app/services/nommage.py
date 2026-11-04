"""Nommage des documents en base — décision §15.29 (2026-10-20) : numéro d'intervenant et
désignation d'un document déjà référencé.

Les règles de forme (références, noms de fichier) sont pures, dans `core/references.py` ; ce
module y apporte ce que seule la base sait, et le nom d'un fichier déposé pour une analyse,
qui n'est pas un document de l'étude (`nom_fichier_depot`, PHA-08).

**Numéro d'intervenant** : le rang du premier RM de l'intervenant dans l'étude — le premier
intervenant qui reçoit un RM, généré ou importé, est le n° 1. Il est **porté par le RM**
(`documents.numero_intervenant`, nature `natures.porte_numero_intervenant`) et repris par chaque
RM suivant de la même personne : il ne bouge ni quand un RM est régénéré (la ligne est gardée,
GEN-06), ni quand un intervenant est ajouté ou retiré du JSON. Ses avenants (RMAV, RMRU) le
lisent sur leur RM.
"""

from __future__ import annotations

from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import natures
from app.core.constants import SOURCE_ANALYSE_PHASAGE
from app.core.errors import conflict
from app.core.references import Designation, bloc_nom
from app.models import Document, Etude, TypeDocument

#: `details.raison` d'un numéro d'intervenant pris par une génération concurrente (`409`).
RAISON_NUMERO_INTERVENANT_CONCURRENT: Final[str] = "numero_intervenant_concurrent"


def numero_existant(db: Session, etude_id: int, hubspot_contact_id: str | None) -> int | None:
    """Le numéro déjà attribué à cet intervenant dans l'étude, `None` s'il n'a pas encore de
    RM."""
    if hubspot_contact_id is None:
        return None
    return db.execute(
        select(func.min(Document.numero_intervenant)).where(
            Document.etude_id == etude_id,
            Document.hubspot_contact_id == hubspot_contact_id,
            Document.numero_intervenant.is_not(None),
        )
    ).scalar_one()


def _prochain_numero(db: Session, etude_id: int) -> int:
    plus_haut = db.execute(
        select(func.max(Document.numero_intervenant)).where(Document.etude_id == etude_id)
    ).scalar_one()
    return (plus_haut or 0) + 1


def numero_intervenant(
    db: Session, *, etude_id: int, type_document: TypeDocument, hubspot_contact_id: str | None
) -> int | None:
    """Le numéro que portera un document de ce type pour cet intervenant : le sien s'il en a
    déjà un, sinon le suivant de l'étude pour un RM (`natures.porte_numero_intervenant`). Pour
    tout autre type, le numéro déjà attribué — `None` s'il n'y en a pas : seul un RM en
    attribue."""
    existant = numero_existant(db, etude_id, hubspot_contact_id)
    if existant is not None or hubspot_contact_id is None:
        return existant
    if not natures.porte_numero_intervenant(type_document.nature):
        return None
    return _prochain_numero(db, etude_id)


def _verrouiller_etude(db: Session, etude_id: int) -> None:
    """Verrou de ligne sur l'étude jusqu'au `commit` : deux RM de deux intervenants créés en
    même temps ne prennent pas le même numéro (sans effet sous SQLite, qui sérialise)."""
    db.execute(select(Etude.id).where(Etude.id == etude_id).with_for_update())


def attribuer(
    db: Session,
    document: Document,
    type_document: TypeDocument,
    *,
    attendu: int | None = None,
) -> None:
    """Pose le numéro d'intervenant d'un RM qui vient d'être référencé (`flush` fait), sous
    verrou de l'étude.

    `attendu` : le numéro décidé à la préparation d'une génération, déjà imprimé dans le
    document et son nom ; s'il n'est plus le bon (un autre RM l'a pris entre-temps), `409` — le
    refus est levé après la copie, donc compensé (NFR-06). L'import n'en a pas : il prend le
    numéro du moment.
    """
    if (
        document.numero_intervenant is not None
        or document.hubspot_contact_id is None
        or not natures.porte_numero_intervenant(type_document.nature)
    ):
        return
    _verrouiller_etude(db, document.etude_id)
    numero = numero_intervenant(
        db,
        etude_id=document.etude_id,
        type_document=type_document,
        hubspot_contact_id=document.hubspot_contact_id,
    )
    if attendu is not None and numero != attendu:
        raise conflict(
            "Un autre récapitulatif de mission a reçu ce numéro d'intervenant pendant la "
            "génération : relancez-la.",
            raison=RAISON_NUMERO_INTERVENANT_CONCURRENT,
            etude_id=document.etude_id,
        )
    document.numero_intervenant = numero


#: Désignation d'un fichier déposé pour une analyse (PHA-08), selon sa nature : le phasage
#: technique, ou la PC, la CE ou le BC qui sert de source sans être un document de l'étude.
_DESIGNATIONS_DEPOT: Final[dict[str, str]] = {
    SOURCE_ANALYSE_PHASAGE: "Phasage",
    **{code: f"{code} (source)" for code in natures.NATURES_ANALYSABLES},
}


def nom_fichier_depot(etude: Etude, source: str) -> str:
    """Nom standardisé d'un fichier déposé pour une analyse (§15.40, PHA-08) :
    `<numéro> - Phasage - <titre>.pdf` pour un phasage, `<numéro> - BC (source) - <titre>.pdf`
    pour une PC, une CE ou un BC.

    Le nom déposé par l'utilisateur est écarté : seul ce nom désigne le fichier dans le dossier
    de l'étude, sans qu'on le confonde avec un document de l'étude. Le titre est celui de la
    transaction, relu à la resynchronisation qui précède le dépôt ; une barre oblique y devient
    un tiret, pour que `nom_fichier_sur` n'en garde pas que la fin, et il est borné pour que la
    borne du nom n'emporte pas l'extension. Sans titre : `<numéro> - Phasage.pdf`.
    """
    from app.services.documents import nom_fichier_sur

    titre = (etude.titre or "").replace("/", "-").replace("\\", "-")[:200].strip()
    base = f"{etude.numero} - {_DESIGNATIONS_DEPOT[source]}" + (f" - {titre}" if titre else "")
    return nom_fichier_sur(base + ".pdf")


def designation(document: Document) -> Designation:
    """La désignation d'un document d'**origine** déjà référencé — celui qu'un avenant
    complète, qui n'est jamais lui-même un avenant (§15.14)."""
    return designation_document(
        document.type_document,
        code=document.type_document.code,
        numero_intervenant=document.numero_intervenant,
        numero_livrable=None,
        rang=None,
        parent=None,
    )


def designation_document(
    type_document: TypeDocument,
    *,
    code: str,
    numero_intervenant: int | None,
    numero_livrable: int | None,
    rang: int | None,
    parent: Document | None,
) -> Designation:
    """La désignation d'un document (§15.29), seule construction partagée par la génération — le
    nom du fichier à produire —, l'origine d'un avenant et l'aperçu de la carte (`bloc_affiche`) :
    les règles de nommage ne divergent pas. Seul un RM porte son numéro d'intervenant ; ses
    avenants le lisent sur leur origine."""
    return Designation(
        code=code,
        nature=type_document.nature,
        numero_intervenant=numero_intervenant
        if natures.porte_numero_intervenant(type_document.nature)
        else None,
        numero_livrable=numero_livrable,
        rang=rang,
        origine=None if parent is None else designation(parent),
    )


def bloc_affiche(document: Document, *, rang: int | None, numero_livrable: int | None) -> str:
    """Le document tel que son nom de fichier le désigne (`references.bloc_nom`) : `CE`, `RM2`,
    `PVFR L2`, `CE AV1`, `RM2 RU` — ce que l'aperçu de la carte affiche à la place du nom.

    Le document d'origine d'un avenant et le type de chacun doivent être chargés. `rang` est
    `avenants.rang_avenant` ; `numero_livrable`, celui du JSON d'étude, `None` hors document de
    livrable. Les deux sont relus à l'instant, comme dans la carte d'étude : un avenant retiré
    avant le sien ou des livrables réordonnés les écartent du nom donné au fichier. Le code est
    celui qui s'affiche : il ne diffère du code brut que pour un avenant sans origine, qui se lit
    alors `CE AV`.
    """
    type_document = document.type_document
    return bloc_nom(
        designation_document(
            type_document,
            code=type_document.code_affiche,
            numero_intervenant=document.numero_intervenant,
            numero_livrable=numero_livrable,
            rang=rang,
            parent=document.document_parent,
        )
    )
