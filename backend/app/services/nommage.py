"""Nommage des documents en base — décision §15.29 : numéro d'intervenant, désignation d'un
document déjà référencé, nom d'un document généré ou importé.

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

from pathlib import PurePosixPath
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core import natures
from app.core.constants import SOURCE_ANALYSE_PHASAGE
from app.core.errors import conflict
from app.core.references import Designation, bloc_nom
from app.models import Document, Etude, TypeDocument
from app.services import avenants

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

    `attendu` : le numéro décidé avant le dépôt — à la préparation d'une génération, déjà
    imprimé dans le document et son nom, ou à l'import, porté par le nom ; s'il n'est plus le
    bon (un autre RM l'a pris entre-temps), `409` — le refus est levé après la copie ou le
    dépôt : la génération le compense (NFR-06), l'import journalise le fichier orphelin.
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
            "Un autre récapitulatif de mission a reçu ce numéro d'intervenant entre-temps : "
            "recommencez.",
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

    titre = _sans_separateurs(etude.titre or "")[:200].strip()
    base = f"{etude.numero} - {_DESIGNATIONS_DEPOT[source]}" + (f" - {titre}" if titre else "")
    return nom_fichier_sur(base + ".pdf")


def _sans_separateurs(texte: str) -> str:
    """Un nom sans barre oblique ni contre-oblique, changées en tirets : `nom_fichier_sur` n'en
    garderait que la fin, comme d'un chemin."""
    return texte.replace("/", "-").replace("\\", "-").strip()


def nom_fichier_document(
    etude: Etude, type_document: TypeDocument, designation: Designation | None = None
) -> str:
    """Nom d'un document de l'étude dans le Drive : `<identifiant> - <bloc> - <libellé du
    type>` (§15.29), qu'il soit généré ou importé (`nom_fichier_importe`).

    Le bloc est le code du type (`references.bloc_nom`). Un RM porte le numéro de son
    intervenant (`3732 - RM2 - Récapitulatif de mission`). Un avenant porte le bloc de son
    document d'origine, une espace, sa sorte et son **rang** parmi les avenants de sa nature
    (§15.27) : `3732 - CE AV1 - Avenant à la convention d'étude`, `39851 - BC RE1 - Bon de
    commande rectificatif`, `3732 - RM2 AV1 - …` ; une rupture n'a pas de rang (`3732 - CE RU -
    …`). Un document de livrable porte le **numéro** du livrable qu'il désigne (MET-20) :
    `3732 - PVFR L2 - Procès-verbal de fin de recette`. L'identifiant d'un BC reste `39851`.

    Aucune donnée personnelle, **y compris pour un document intervenant** : c'est le dossier
    `…/Intervenants/<Prénom Nom>` qui désigne la personne (INT-03), et lui seul. Un nom de
    fichier, contrairement à un nom de dossier, se recopie dans `documents.nom_fichier` puis
    dans l'entrée d'audit, conservés sans limite de durée (MET-18, NFR-05, `DATABASE.md` §10).

    Pas d'extension : un Google Docs et un Google Slides n'en portent pas sur le Drive. Le PDF
    exporté, lui, en porte une (`export_pdf.nom_fichier_pdf`), le fichier importé la sienne.
    """
    if designation is None:
        designation = Designation(code=type_document.code, nature=type_document.nature)
    return f"{etude.numero} - {bloc_nom(designation)} - {type_document.libelle}"


def nom_fichier_importe(*, standard: str, saisi: str | None, depose: str) -> str:
    """Nom d'un fichier importé (ADM-02) : celui saisi à l'import, sinon le nom `standard`
    (`nom_fichier_document`), suivi dans les deux cas de l'extension du fichier `depose` —
    celle qui a fait contrôler son format — si le nom ne la porte pas déjà.

    Une barre oblique y devient un tiret, pour que le nom ne soit pas lu comme un chemin. Le nom
    est borné **avant** l'extension, qui n'est jamais coupée. Un nom saisi qui n'est que
    l'extension (`.pdf`) laisse le nom standard.
    """
    extension = PurePosixPath(depose).suffix
    base = _base_sans_extension(saisi or "", extension) or _base_sans_extension(standard, extension)
    return _avec_extension(base, extension)


def nom_saisi_vide(saisi: str | None, *, depose: str) -> bool:
    """Vrai si le nom saisi à l'import ne laisse rien une fois assaini : `nom_fichier_importe`
    lui préférerait alors le nom standard. Vide, blanc, ou réduit à l'extension du fichier
    `depose` (`.pdf`)."""
    return not _base_sans_extension(saisi or "", PurePosixPath(depose).suffix)


def nom_fichier_renomme(saisi: str, *, extension: str) -> str | None:
    """Nom d'un document renommé depuis l'admin : celui saisi, assaini comme à l'import, suivi
    de l'`extension` du fichier (`documents.extension_conservee`) s'il ne la porte pas déjà ;
    `None` s'il ne reste rien du nom saisi.

    Sans extension à garder (un Google Docs ou Slides), l'extension d'un format de fichier saisie
    par mégarde (`convention.pdf`) est retirée : le document n'est pas un PDF, et son PDF exporté
    s'appellerait `convention.pdf.pdf`."""
    from app.services.documents import FORMATS_IMPORT

    retiree = extension
    if not extension:
        suffixe = PurePosixPath(saisi.strip()).suffix
        retiree = suffixe if suffixe.lower() in FORMATS_IMPORT else ""
    base = _base_sans_extension(saisi, retiree)
    return _avec_extension(base, extension) if base else None


def nom_standard(document: Document, *, numero_livrable: int | None, extension: str) -> str:
    """Le nom que porterait ce document s'il était généré ou importé aujourd'hui (§15.29) :
    `nom_fichier_document`, la désignation telle que la carte l'affiche (`designation_affichee` :
    rang de l'avenant et numéro du livrable relus à l'instant), suivi de l'`extension` du
    fichier — ce que le bouton « Nom standard » de l'admin propose.

    Le type, l'étude et le document d'origine d'un avenant doivent être chargés."""
    designation = designation_affichee(
        document, rang=avenants.rang_avenant(document), numero_livrable=numero_livrable
    )
    base = nom_fichier_document(document.etude, document.type_document, designation)
    return _avec_extension(_base_sans_extension(base, extension), extension)


def _base_sans_extension(nom: str, extension: str) -> str:
    """Le nom sans séparateur ni caractère de contrôle, privé de son `extension` s'il la porte."""
    base = "".join(caractere for caractere in _sans_separateurs(nom) if caractere.isprintable())
    if extension and base.lower().endswith(extension.lower()):
        base = base[: -len(extension)]
    return base.strip().rstrip(" .")


def _avec_extension(base: str, extension: str) -> str:
    """Le nom borné **avant** l'extension, qui n'est jamais coupée."""
    from app.services.documents import LONGUEUR_MAX_NOM_FICHIER, nom_fichier_sur

    # Recoupé : la borne peut tomber juste après une espace ou un point.
    coupe = base[: LONGUEUR_MAX_NOM_FICHIER - len(extension)].rstrip(" .")
    return nom_fichier_sur(coupe + extension)


def designation_a_produire(
    db: Session,
    *,
    etude_id: int,
    type_document: TypeDocument,
    intervenant: str | None,
    parent: Document | None,
    numero_livrable: int | None,
    existant: Document | None = None,
) -> tuple[int | None, Designation]:
    """Ce qui nommera un document à générer ou à importer (§15.29), seule construction partagée
    par les deux : le numéro d'intervenant — celui de la personne, le suivant pour son premier
    RM, celui du brouillon remplacé (`existant`, GEN-06) —, et la désignation, avec le rang de
    l'avenant parmi ceux de son type et le numéro du livrable.

    Le numéro est rendu à part : celui d'un avenant de RM ne figure pas dans sa désignation, qui
    le lit sur son origine, mais la génération l'imprime (`{NUMINTER}`)."""
    numero = (
        existant.numero_intervenant
        if existant is not None and existant.numero_intervenant is not None
        else numero_intervenant(
            db, etude_id=etude_id, type_document=type_document, hubspot_contact_id=intervenant
        )
    )
    return numero, designation_document(
        type_document,
        code=type_document.code,
        numero_intervenant=numero,
        numero_livrable=numero_livrable,
        rang=None if parent is None else avenants.rang(parent, type_document.id, remplace=existant),
        parent=parent,
    )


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
    return bloc_nom(designation_affichee(document, rang=rang, numero_livrable=numero_livrable))


def designation_affichee(
    document: Document, *, rang: int | None, numero_livrable: int | None
) -> Designation:
    """La désignation d'un document déjà référencé, telle que `bloc_affiche` la montre et que
    `nom_standard` la nomme ; mêmes chargements et mêmes paramètres que `bloc_affiche`."""
    type_document = document.type_document
    return designation_document(
        type_document,
        code=type_document.code_affiche,
        numero_intervenant=document.numero_intervenant,
        numero_livrable=numero_livrable,
        rang=rang,
        parent=document.document_parent,
    )
