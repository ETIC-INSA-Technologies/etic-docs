"""Documents — explorateur, import manuel et statuts (ADM-01, ADM-02, DATA-03).

`ADM-01` (filtres combinables étude / type / statut / intervenant) et `DATA-03` (transitions
de statut) sont le cœur consultable du socle et la garantie que le suivi de signature existe
dès le Lot 1 (INT-06). `ADM-02` dépose le fichier sur le Drive partagé (INT-03) et n'en
référence que les métadonnées (INT-04) — **aucun contenu binaire n'entre en base**.

**Documents intervenants (MET-16)** : un document dont le type a l'intervenant pour **cible**
(`core/natures.py` — RM, ARM, RMR, ou un type libre de la famille `intervenant`) désigne un
intervenant de l'étude, par son identifiant de contact HubSpot, et n'est accepté que si cet
intervenant figure dans le bloc Personnes du JSON d'étude au moment de l'import. Un document
d'une autre cible n'en désigne aucun. La base ne peut pas porter cet invariant — la cible se
lit sur `types_document` — il est donc tenu ici, avant tout dépôt sur le Drive.

Le **nom** de l'intervenant est lu dans HubSpot le temps de nommer son dossier Drive
(`…/Intervenants/<Prénom Nom>`, INT-03) et n'est écrit nulle part : la base ne garde que
l'identifiant de contact (MET-18, NFR-05).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any, BinaryIO, Final

from sqlalchemy import Select, select, update
from sqlalchemy.orm import Session, contains_eager, joinedload, selectinload
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import natures
from app.core.constants import ORIGINE_DOCUMENT_IMPORTE
from app.core.db import conflit_si_doublon
from app.core.errors import champ_refuse, invalid_request, not_found
from app.integrations.drive import (
    DriveClient,
    FichierDrive,
    client_drive_partage,
    nom_dossier_intervenant,
)
from app.integrations.drive import lien_fichier as drive_lien_fichier
from app.integrations.hubspot import HubSpotClient
from app.models import Document, Etude, TypeDocument
from app.schemas.document import DocumentGestionOut
from app.services import (
    audit,
    avenants,
    etudes,
    etudes_json,
    statuts_document,
    synchronisation_action,
    types_document,
)
from app.services.tri import motif_recherche, ordonner, paginer

logger = logging.getLogger(__name__)

_LONGUEUR_MAX_NOM_FICHIER: Final[int] = 255

_SIGNATURE_PDF: Final[tuple[bytes, ...]] = (b"%PDF-",)
#: OOXML (docx/xlsx/pptx) et OpenDocument (odt/ods/odp) sont des archives ZIP.
_SIGNATURE_ZIP: Final[tuple[bytes, ...]] = (b"PK\x03\x04",)
#: Formats Office 97-2003 : conteneur OLE2.
_SIGNATURE_OLE2: Final[tuple[bytes, ...]] = (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",)
_SIGNATURE_PNG: Final[tuple[bytes, ...]] = (b"\x89PNG\r\n\x1a\n",)
_SIGNATURE_JPEG: Final[tuple[bytes, ...]] = (b"\xff\xd8\xff",)

#: Formats acceptés à l'import (ADM-02) : extension → (type MIME, signatures binaires admises).
#:
#: Liste blanche, pas liste noire : HTML, SVG, scripts ou exécutables n'ont rien à faire dans
#: le dossier d'une étude. Le type MIME est **déduit de l'extension côté serveur** — celui
#: déclaré par le navigateur n'est qu'une affirmation du client — et le début du contenu doit
#: porter la signature du format annoncé : un HTML renommé `.pdf` est refusé. Le fichier n'est
#: jamais servi par ETIC Docs (lien Drive, INT-04) ; ce contrôle protège le Drive partagé et
#: ceux qui y ouvrent les fichiers.
FORMATS_IMPORT: Final[dict[str, tuple[str, tuple[bytes, ...]]]] = {
    ".pdf": ("application/pdf", _SIGNATURE_PDF),
    ".docx": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        _SIGNATURE_ZIP,
    ),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _SIGNATURE_ZIP),
    ".pptx": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        _SIGNATURE_ZIP,
    ),
    ".odt": ("application/vnd.oasis.opendocument.text", _SIGNATURE_ZIP),
    ".ods": ("application/vnd.oasis.opendocument.spreadsheet", _SIGNATURE_ZIP),
    ".odp": ("application/vnd.oasis.opendocument.presentation", _SIGNATURE_ZIP),
    ".doc": ("application/msword", _SIGNATURE_OLE2),
    ".xls": ("application/vnd.ms-excel", _SIGNATURE_OLE2),
    ".ppt": ("application/vnd.ms-powerpoint", _SIGNATURE_OLE2),
    ".png": ("image/png", _SIGNATURE_PNG),
    ".jpg": ("image/jpeg", _SIGNATURE_JPEG),
    ".jpeg": ("image/jpeg", _SIGNATURE_JPEG),
}

_OCTETS_SIGNATURE: Final[int] = max(len(s) for _, sigs in FORMATS_IMPORT.values() for s in sigs)


def lien_drive(drive_file_id: str) -> str:
    """Lien d'ouverture d'un fichier du Drive partagé (HUB-01, ADM-01, INT-04).

    Déduit de l'identifiant plutôt que lu dans les métadonnées Drive (`webViewLink`) : lister
    50 documents déclencherait 50 appels Drive, pour un lien que l'identifiant suffit à
    construire. Les quotas de l'API Google sont un risque identifié (14.3) et les
    métadonnées doivent être servies depuis PostgreSQL (INT-04).

    Délègue la construction à `integrations/drive.py` : une seule implémentation du lien,
    donc une seule règle d'échappement.
    """
    return drive_lien_fichier(str(drive_file_id))


def lien_pdf(document: Document) -> str | None:
    """Lien d'ouverture du PDF exporté du document, ou `None` s'il n'y en a pas (GEN-05).

    Même construction que `lien_drive` — un identifiant suffit, aucun appel Drive par ligne
    listée (INT-04) : la carte et l'explorateur proposent « l'ouverture des deux fichiers »
    (GEN-05) sans rien demander à Google.
    """
    return None if not document.pdf_drive_file_id else lien_drive(document.pdf_drive_file_id)


def document_gestion_out(document: Document) -> DocumentGestionOut:
    """Un document tel que le sert l'admin — une seule validation par ligne.

    Colonnes servies, et ce que l'affichage en déduit : lien Drive, code du type et numéro
    d'étude (ADM-01), lus sur les relations chargées avec la liste ; statuts atteignables
    depuis le sien (DATA-03), pour ne proposer que des transitions admissibles ; lien du PDF
    exporté quand il y en a un, et **origine** — seul un document généré s'exporte (GEN-05) et
    se fait remplacer par une régénération (GEN-06).
    """
    return DocumentGestionOut(
        id=document.id,
        etude_id=document.etude_id,
        type_document_id=document.type_document_id,
        drive_file_id=document.drive_file_id,
        nom_fichier=document.nom_fichier,
        statut=document.statut,  # type: ignore[arg-type]
        hubspot_contact_id=document.hubspot_contact_id,
        origine=document.origine,  # type: ignore[arg-type]
        created_at=document.created_at,
        updated_at=document.updated_at,
        lien_drive=lien_drive(document.drive_file_id),
        pdf_drive_file_id=document.pdf_drive_file_id,
        lien_pdf=lien_pdf(document),
        type_code=document.type_document.code,
        etude_numero=document.etude.numero,
        transitions_possibles=list(statuts_document.transitions_possibles(document.statut)),
        **avenants.champs_sortie(document),
    )


#: Clés de tri acceptées par `lister()` — miroir de `schemas.document.TriDocuments`. Les deux
#: clés dénormalisées trient sur la table jointe (voir `_JOINTURES_TRI`).
TRIS: Final[dict[str, tuple[Any, ...]]] = {
    "nom_fichier": (Document.nom_fichier,),
    "etude_numero": (Etude.numero,),
    "type_code": (TypeDocument.code,),
    "statut": (Document.statut,),
    "created_at": (Document.created_at,),
    "updated_at": (Document.updated_at,),
}

#: Relations affichées sur chaque ligne (numéro d'étude, code du type) : chargées avec la page,
#: sans quoi 50 documents déclencheraient 100 requêtes de plus.
_RELATIONS_AFFICHEES: Final[tuple[Any, ...]] = (Document.etude, Document.type_document)

#: Relation à joindre pour trier sur un libellé affiché plutôt que sur une clé technique.
_JOINTURES_TRI: Final[dict[str, Any]] = {
    "etude_numero": Document.etude,
    "type_code": Document.type_document,
}


def _pour_affichage(requete: Select[Any], *, tri: str) -> Select[Any]:
    """Charge les relations affichées, en réutilisant la jointure du tri quand il y en a une.

    Trier sur un libellé exige une vraie jointure, que `ORDER BY` voit ; un `joinedload` de la
    même relation poserait à côté une **seconde** jointure, sous alias, sur la même table.
    `contains_eager` charge la relation depuis la jointure du tri ; les autres restent en
    `joinedload`.
    """
    jointe = _JOINTURES_TRI.get(tri)
    if jointe is not None:
        requete = requete.join(jointe)
    chargements = {
        relation: contains_eager(relation) if relation is jointe else joinedload(relation)
        for relation in _RELATIONS_AFFICHEES
    }
    # Avenants (§15.14, `avenants.champs_sortie`) : les types d'avenant du type de chaque ligne,
    # avec leurs templates par contrat (lus par `est_proposable`), et, pour le rang d'un avenant,
    # les avenants de son document d'origine — identifiants seuls, l'ordre de création vient de
    # la relation. Une requête chacun pour toute la page, aucune sans type d'avenant.
    chargements[Document.type_document] = (
        chargements[Document.type_document]
        .selectinload(TypeDocument.types_avenant)
        .selectinload(TypeDocument.templates_par_contrat)
    )
    parent = selectinload(Document.document_parent).load_only(Document.id)
    return requete.options(
        *chargements.values(),
        parent.selectinload(Document.avenants).load_only(Document.id, Document.document_parent_id),
    )


def _filtrer(
    requete: Select[Any],
    *,
    etude_id: int | None,
    etude_numero: str | None,
    type_document_id: int | None,
    type_code: str | None,
    statut: str | None,
    intervenant: str | None,
    recherche: str | None,
) -> Select[Any]:
    """Filtres **combinables** de l'explorateur (ADM-01).

    Chaque filtre s'ajoute aux autres : les quatre index `ix_documents_etude_id`,
    `ix_documents_type_document_id`, `ix_documents_statut` et
    `ix_documents_hubspot_contact_id` (`DATABASE.md` §5) couvrent les parcours
    correspondants.
    """
    if etude_id is not None:
        requete = requete.where(Document.etude_id == etude_id)
    if etude_numero:
        # ADM-01 parle de filtrer « par étude » ; les membres connaissent les études par leur
        # identifiant (MET-13, §5.1.1), pas par la clé technique. Sous-requête sur
        # `uq_etudes_numero` plutôt que jointure, pour ne pas dupliquer les lignes.
        requete = requete.where(
            Document.etude_id.in_(select(Etude.id).where(Etude.numero == etude_numero))
        )
    if type_document_id is not None:
        requete = requete.where(Document.type_document_id == type_document_id)
    if type_code:
        # Jointure par code plutôt que par identifiant : l'explorateur et la carte filtrent
        # sur « CE » ou « FA », pas sur une clé technique dont le front n'a pas à dépendre.
        requete = requete.where(
            Document.type_document_id.in_(
                select(TypeDocument.id).where(TypeDocument.code == type_code)
            )
        )
    if statut:
        requete = requete.where(Document.statut == statut)
    if intervenant:
        # Égalité stricte sur l'identifiant de contact HubSpot (MET-16), comme le filtre
        # intervenant de la liste des études : un membre choisit un nom dans une liste
        # d'options (`GET /etudes/intervenants`), jamais une saisie approchante. Les documents
        # des autres cibles, qui ne désignent personne, sont écartés par construction.
        requete = requete.where(Document.hubspot_contact_id == intervenant)
    if recherche:
        # Saisie libre sur le nom de fichier : c'est ce qu'un membre voit dans le Drive.
        requete = requete.where(
            Document.nom_fichier.ilike(motif_recherche(recherche.strip()), escape="\\")
        )
    return requete


def lister(
    db: Session,
    *,
    etude_id: int | None = None,
    etude_numero: str | None = None,
    type_document_id: int | None = None,
    type_code: str | None = None,
    statut: str | None = None,
    intervenant: str | None = None,
    recherche: str | None = None,
    tri: str = "created_at",
    sens: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[Sequence[Document], int]:
    """Documents filtrés et total avant pagination (ADM-01).

    Un `statut` hors domaine est rejeté (400) plutôt qu'interprété comme « aucun résultat » :
    une faute de frappe dans un filtre doit se voir, pas produire une liste vide trompeuse.
    """
    if statut:
        statuts_document.exiger_statut_connu(statut, champ="statut")

    requete = _filtrer(
        select(Document),
        etude_id=etude_id,
        etude_numero=etude_numero,
        type_document_id=type_document_id,
        type_code=type_code,
        statut=statut,
        intervenant=intervenant,
        recherche=recherche,
    )
    return paginer(
        db,
        requete,
        ordre=ordonner(TRIS, tri=tri, sens=sens, departage=Document.id),
        limit=limit,
        offset=offset,
        affichage=lambda page: _pour_affichage(page, tri=tri),
    )


def obtenir(db: Session, document_id: int) -> Document:
    """Document par identifiant, ou 404 explicite."""
    document = db.get(Document, document_id)
    if document is None:
        raise not_found("Document introuvable.", document_id=document_id)
    return document


def changer_statut(
    db: Session,
    *,
    document_id: int,
    statut: str,
    principal: Principal,
    request: Any = None,
) -> Document:
    """Change le statut d'un document en respectant la machine à états (DATA-03).

    Séquence : permission (garde du routeur) → transition vérifiée puis appliquée dans la
    transaction → audit `document.statut` (NFR-04). La transition est vérifiée **avant**
    toute écriture : un refus ne laisse aucune trace, une acceptation en laisse exactement
    une. Le passage à `signe` pose la date de signature présumée (`statuts_document.signe_le`).

    **Concurrence** : l'écriture est une mise à jour **conditionnelle**
    (`UPDATE … WHERE id = :id AND statut = :lu`), pas une affectation. Deux `brouillon → envoye`
    simultanés lisent tous deux `brouillon` ; sous PostgreSQL (`READ COMMITTED`), le second
    `UPDATE` attend le verrou de ligne posé par le premier, réévalue sa condition sur la ligne
    validée, n'y trouve plus `brouillon` et ne touche rien — il répond `409` sans audit. Même
    garantie sous SQLite (tests), qui sérialise les écritures. Un `SELECT … FOR UPDATE` aurait
    le même effet sous PostgreSQL mais aucun sous SQLite, où il est ignoré : la condition
    d'écriture se teste partout.
    """
    document = obtenir(db, document_id)
    ancien = document.statut

    nouveau = statuts_document.verifier_transition(depuis=ancien, vers=statut)
    resultat = db.execute(
        update(Document)
        .where(Document.id == document_id, Document.statut == ancien)
        .values(statut=nouveau, signe_le=statuts_document.signe_le(nouveau))
    )
    if resultat.rowcount != 1:  # type: ignore[attr-defined]
        # Perdu la course : le statut a changé depuis la lecture. Refus sur le statut réel.
        db.refresh(document)
        logger.info(
            "transition de statut concurrente refusée",
            extra={"document_id": document_id, "statut_lu": ancien, "statut_reel": document.statut},
        )
        raise statuts_document.refus_transition(
            depuis=document.statut,
            vers=nouveau,
            prefixe="Le statut de ce document vient d'être modifié par ailleurs. ",
        )

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_STATUT,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document_id),
        details={
            "etude_id": document.etude_id,
            "statut_avant": ancien,
            "statut_apres": document.statut,
            "signe_le": document.signe_le,
        },
        request=request,
    )
    return document


def nom_fichier_sur(nom: str | None) -> str:
    """Nom de fichier sain : sans chemin, sans caractère de contrôle, borné.

    Le nom vient du poste de l'utilisateur et part dans une métadonnée Drive. On en garde le
    seul nom de base : un « ../../convention.pdf » ne doit pas décider de l'emplacement du
    fichier — ce sont `dossier_etude` et INT-03 qui le décident.
    """
    base = PurePosixPath(str(nom or "").replace("\\", "/")).name.strip()
    base = "".join(caractere for caractere in base if caractere.isprintable())
    if not base or base in {".", ".."}:
        raise invalid_request("Le fichier importé doit porter un nom.", nom_fichier=nom)
    return base[:_LONGUEUR_MAX_NOM_FICHIER]


def type_mime_controle(nom_fichier: str, flux: BinaryIO) -> str:
    """Type MIME d'un fichier importé, **établi par le serveur** — sinon `400 invalid_request`.

    L'extension doit figurer dans `FORMATS_IMPORT` et les premiers octets porter la signature
    du format. Le flux est rembobiné : le téléversement le relit depuis le début.
    """
    extension = PurePosixPath(nom_fichier).suffix.lower()
    format_attendu = FORMATS_IMPORT.get(extension)
    if format_attendu is None:
        raise invalid_request(
            "Format de fichier non accepté. Formats admis : "
            + ", ".join(sorted(ext.lstrip(".") for ext in FORMATS_IMPORT))
            + ".",
            raison="format_non_accepte",
            extension=extension or None,
        )
    mime, signatures = format_attendu
    debut = flux.read(_OCTETS_SIGNATURE)
    flux.seek(0)
    if not any(debut.startswith(signature) for signature in signatures):
        raise invalid_request(
            f"Le contenu du fichier ne correspond pas à son extension « {extension} ».",
            raison="contenu_incoherent",
            extension=extension,
        )
    return mime


async def importer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    nom_fichier: str | None,
    flux: BinaryIO,
    statut: str,
    principal: Principal,
    hubspot_contact_id: str | None = None,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Document:
    """Importe un document non généré par ETIC Docs et le rattache à une étude (ADM-02).

    `document_parent_id` désigne le document signé qu'un **avenant** complète (§5.3, §15.14) :
    obligatoire pour un type d'avenant, refusé pour les autres, contrôlé comme à la génération
    (`services/avenants.py::verifier_parent`).

    Le `statut` est **choisi par l'utilisateur** (décision §15.3) : il n'a ni présélection ni
    valeur de repli, et un import qui n'en porte pas est refusé. Deviner le statut d'un
    document qu'ETIC Docs n'a pas produit, c'est afficher une facture signée comme une action
    en attente — ou l'inverse.

    `hubspot_contact_id` désigne l'**intervenant** du document (MET-16) : obligatoire pour un
    type qui a l'intervenant pour cible (RM, ARM, RMR), refusé pour tout autre, et vérifié dans
    le bloc Personnes du JSON d'étude. Un récapitulatif de mission sans intervenant, ou au nom
    d'un contact qui n'intervient pas sur l'étude, n'a pas de destinataire : il est refusé
    (422), pas rattaché au hasard.

    Chemin complet : resynchronisation du JSON d'étude (cahier §5.1.1), dépôt dans
    `ETIC Docs/Etudes/<identifiant> - <type>` — ou
    `…/Intervenants/<Prénom Nom>` pour un document intervenant —, dossiers créés s'ils
    n'existent pas (INT-03), référencement en base (INT-04) et journalisation
    `document.import` (NFR-04). Le fichier est téléversé **en flux** : son contenu ne devient
    jamais un `bytes` en mémoire et ne touche jamais PostgreSQL.

    **L'import suit MET-10 comme toute autre action** (§5.1.1, 2026-09-24) : la
    resynchronisation le **conditionne**. HubSpot indisponible (`502`), ou étude incohérente
    avec sa transaction (`409`), et l'import est refusé — rien n'est déposé sur le Drive, rien
    n'est écrit en base (NFR-06). Une exception existait : l'import était maintenu et la
    resynchronisation sautée, au motif que le dossier de dépôt était désigné par l'identifiant
    **en base**, que rien ne modifie. Les documents intervenants l'ont périmée — leur dossier
    s'appelle `<Prénom Nom>` (INT-03), lu dans HubSpot et jamais stocké (MET-18) : sans le CRM,
    il n'y a pas de dossier où déposer. Plutôt qu'une règle par famille de document, une seule,
    celle de `services/synchronisation_action.py`.

    Un document intervenant relit HubSpot une seconde fois, **après** la resynchronisation, le
    temps de nommer son dossier : un CRM qui tombe entre les deux fait répondre `502
    service=hubspot` plutôt qu'inventer un nom ou déposer à la racine de l'étude.

    Ordre des opérations, et le compromis qu'il porte : tout ce qui peut refuser l'import
    (étude, type, statut, intervenant) est vérifié **avant** le téléversement, pour ne pas
    laisser un fichier sur le Drive au nom d'un import refusé. Le dépôt Drive précède ensuite
    l'insertion, faute d'identifiant à référencer autrement ; si l'insertion échoue, la
    transaction est annulée et le fichier déposé devient orphelin — l'incident est
    journalisé avec son identifiant Drive pour qu'il soit retrouvable.

    Seuls HubSpot et Drive sont attendus sur la boucle d'événements : les contrôles préalables
    et le référencement sont chacun une étape synchrone, passée par `run_in_threadpool`.
    """
    etude, type_document, statut_effectif = await run_in_threadpool(
        _verifier_import, db, etude_id=etude_id, type_document_id=type_document_id, statut=statut
    )
    nom = nom_fichier_sur(nom_fichier)
    type_mime = type_mime_controle(nom, flux)

    # Avant toute autre écriture : l'import est refusé ici quand HubSpot est injoignable ou
    # l'étude incohérente (MET-10), et l'incohérence alors constatée est validée hors de la
    # transaction de l'import (`incoherences.consigner_avant_refus`), ce qui suppose que rien
    # d'autre ne soit encore écrit.
    await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude.id,
        action=synchronisation_action.ACTION_IMPORT,
        principal=principal,
        hubspot=hubspot,
        request=request,
    )

    # Après la resynchronisation : un intervenant que HubSpot vient d'associer à la
    # transaction est alors dans le JSON, et son document passe du premier coup. Un avenant
    # (§15.14) est contrôlé comme à la génération ; un ARM reprend l'intervenant de son RM.
    parent, intervenant = await run_in_threadpool(
        verifier_parent_et_intervenant,
        db,
        etude=etude,
        type_document=type_document,
        document_parent_id=document_parent_id,
        hubspot_contact_id=hubspot_contact_id,
    )

    # Client **du processus** : son cache de dossiers et son verrou évitent, dans un worker, que
    # deux imports simultanés créent deux dossiers homonymes (voir `DriveClient._dossier`). Il
    # ne détient pas de connexion persistante : rien à refermer.
    client = drive or client_drive_partage()
    if intervenant is None:
        fichier = await client.televerser_dans_etude(
            etude.numero,
            etude.type_contrat,
            nom=nom,
            flux=flux,
            mime_type=type_mime,
        )
    else:
        fichier = await client.televerser_dans_intervenant(
            etude.numero,
            etude.type_contrat,
            nom_intervenant=await _nom_dossier_intervenant(intervenant, hubspot=hubspot),
            nom=nom,
            flux=flux,
            mime_type=type_mime,
        )
    return await run_in_threadpool(
        _referencer,
        db,
        etude=etude,
        type_document=type_document,
        fichier=fichier,
        nom=nom,
        statut=statut_effectif,
        hubspot_contact_id=intervenant,
        document_parent_id=None if parent is None else parent.id,
        principal=principal,
        request=request,
    )


def verifier_parent_et_intervenant(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    document_parent_id: int | None,
    hubspot_contact_id: str | None,
) -> tuple[Document | None, str | None]:
    """Document d'origine d'un avenant (§15.14), puis invariant de MET-16 — dans cet ordre :
    l'intervenant d'un ARM est celui de son RM. Partagé par l'import et la génération."""
    parent, contact = avenants.verifier_parent(
        db,
        etude=etude,
        type_document=type_document,
        document_parent_id=document_parent_id,
        hubspot_contact_id=hubspot_contact_id,
    )
    intervenant = verifier_intervenant(
        db, etude=etude, type_document=type_document, hubspot_contact_id=contact
    )
    return parent, intervenant


def verifier_intervenant(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    hubspot_contact_id: str | None,
) -> str | None:
    """Invariant de MET-16, tenu avant tout dépôt sur le Drive.

    **Partagé par l'import (ADM-02) et la génération (GEN-03)** : les deux rattachent un
    document à une étude, et un RM généré sans intervenant serait aussi mal formé qu'un RM
    importé sans intervenant. Un second contrôle dans `services/generation.py` aurait fini par
    diverger de celui-ci.

    Trois refus, chacun `422` sur le champ `hubspot_contact_id` pour que l'écran le signale :

    - un type qui a l'intervenant pour cible (RM, ARM, RMR, ou type libre de la famille
      `intervenant`) **sans** intervenant : le document n'a pas de destinataire, et il n'y a
      pas de dossier où le déposer ;
    - un intervenant sur un type d'une **autre** cible : une convention d'étude ou une
      facture ne désigne personne en particulier, et l'accepter ferait apparaître le document
      sous un intervenant qui n'en est pas le sujet ;
    - un contact absent du bloc Personnes du JSON d'étude : il n'intervient pas sur cette
      étude. Le cas d'un JSON encore inexistant tombe dans le même refus — l'étude n'a alors
      aucun intervenant connu ; défensif depuis que la resynchronisation conditionne l'import,
      puisqu'elle écrit le JSON ou refuse.

    Rend l'identifiant à référencer, ou `None` quand le document n'en désigne aucun. La
    **cible** du type fait règle (MET-04 amendée, `core/natures.py`) : celle de sa nature pour
    un type de référence, celle de sa famille pour un type libre — jamais son code.
    """
    fourni = (hubspot_contact_id or "").strip() or None
    if type_document.cible != natures.CIBLE_INTERVENANT:
        if fourni is None:
            return None
        raise champ_refuse(
            "hubspot_contact_id",
            f"Un document de type « {type_document.code} » ne désigne pas d'intervenant.",
            type_="intervenant_non_attendu",
            type_code=type_document.code,
            famille=type_document.famille,
            cible=type_document.cible,
        )

    if fourni is None:
        raise champ_refuse(
            "hubspot_contact_id",
            f"Un document de type « {type_document.code} » doit désigner un intervenant "
            "de l'étude.",
            type_="intervenant_obligatoire",
            type_code=type_document.code,
        )

    if fourni not in _intervenants_de_l_etude(db, etude_id=etude.id):
        raise champ_refuse(
            "hubspot_contact_id",
            "Ce contact n'est pas intervenant de l'étude : choisissez un intervenant de "
            "l'étude, ou associez-le d'abord à la transaction dans HubSpot.",
            type_="intervenant_hors_etude",
            etude_numero=etude.numero,
            hubspot_contact_id=fourni,
        )
    return fourni


def _intervenants_de_l_etude(db: Session, *, etude_id: int) -> frozenset[str]:
    """Identifiants de contact du bloc Personnes du JSON d'étude (MET-11, MET-16).

    Vide si l'étude n'a pas encore de JSON : sans JSON, aucun intervenant n'est connu, et
    aucun document intervenant ne peut donc être rattaché. `chercher` plutôt qu'`obtenir` —
    un JSON absent n'est pas une ressource introuvable ici, c'est un refus d'import motivé.
    Sur le chemin de l'import, la resynchronisation qui précède a déjà écrit le JSON — ou
    refusé l'import.
    """
    ligne = etudes_json.chercher(db, etude_id)
    if ligne is None:
        return frozenset()
    modele = etudes_json.modele_valide(ligne)
    return frozenset(
        intervenant.hubspot_contact_id for intervenant in modele.personnes.intervenants
    )


def message_intervenant_sans_nom(geste: str) -> str:
    """Refus d'un intervenant sans prénom ni nom (INT-03) — partagé par l'import et la génération.

    `geste` complète la phrase : `"d'importer"` ou `"de générer"`.
    """
    return (
        "Ce contact n'a ni prénom ni nom dans HubSpot : complétez sa fiche avant "
        f"{geste} son document."
    )


async def _nom_dossier_intervenant(
    hubspot_contact_id: str, *, hubspot: HubSpotClient | None
) -> str:
    """Nom du dossier Drive d'un intervenant, **lu dans HubSpot** (INT-03, MET-18).

    Prénom et nom sont lus au moment où ils servent et repartis avec la réponse : ils ne sont
    ni stockés (NFR-05) ni journalisés. Deux seules propriétés demandées — la minimisation
    vaut aussi pour ce qu'on demande au CRM.

    Un contact sans prénom ni nom dans HubSpot est refusé : un dossier anonyme sous
    `Intervenants/` ne désignerait personne, et le fichier y serait perdu. HubSpot
    indisponible remonte en `IntegrationError`, donc `502 service=hubspot` (NFR-06).
    """
    client = hubspot or HubSpotClient()
    contacts = await client.contacts([hubspot_contact_id], proprietes=etudes.PROPRIETES_NOM_CONTACT)
    proprietes = contacts.get(hubspot_contact_id) or {}
    try:
        return nom_dossier_intervenant(proprietes.get("firstname"), proprietes.get("lastname"))
    except ValueError as exc:
        raise champ_refuse(
            "hubspot_contact_id",
            message_intervenant_sans_nom("d'importer"),
            type_="intervenant_sans_nom",
            hubspot_contact_id=hubspot_contact_id,
        ) from exc


def _verifier_import(
    db: Session, *, etude_id: int, type_document_id: int, statut: str
) -> tuple[Etude, TypeDocument, str]:
    """Contrôles d'un import avant tout dépôt : étude, type non archivé et statut choisi."""
    etude = etudes.obtenir(db, etude_id)
    type_document = types_document.obtenir(db, type_document_id)
    if type_document.archive:
        raise invalid_request(
            "Ce type de document est archivé : choisissez-en un autre.",
            type_document_id=type_document_id,
            code=type_document.code,
        )

    return etude, type_document, statuts_document.exiger_statut_connu(statut, champ="statut")


def _referencer(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    fichier: FichierDrive,
    nom: str,
    statut: str,
    hubspot_contact_id: str | None,
    document_parent_id: int | None,
    principal: Principal,
    request: Any,
) -> Document:
    """Référence en base le fichier déposé (INT-04) et journalise l'import (NFR-04).

    De l'intervenant, seul son **identifiant de contact** est écrit — en base comme dans
    l'entrée d'audit (MET-18, NFR-05). Le nom qui vient de servir à créer son dossier Drive
    n'est repris nulle part.
    """
    document = Document(
        etude_id=etude.id,
        type_document_id=type_document.id,
        drive_file_id=fichier.id,
        nom_fichier=fichier.nom or nom,
        statut=statut,
        signe_le=statuts_document.signe_le(statut),
        hubspot_contact_id=hubspot_contact_id,
        origine=ORIGINE_DOCUMENT_IMPORTE,
        document_parent_id=document_parent_id,
    )
    db.add(document)
    try:
        with conflit_si_doublon(
            "Ce fichier Drive est déjà référencé dans ETIC Docs.", drive_file_id=fichier.id
        ):
            db.flush()
    except Exception:
        logger.error(
            "import interrompu après le dépôt Drive : fichier orphelin à traiter",
            extra={"drive_file_id": fichier.id, "etude_id": etude.id, "nom_fichier": nom},
        )
        raise

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_IMPORT,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document.id),
        details={
            "etude_id": etude.id,
            "etude_numero": etude.numero,
            "type_code": type_document.code,
            "nom_fichier": document.nom_fichier,
            "drive_file_id": document.drive_file_id,
            "statut": document.statut,
            "signe_le": document.signe_le,
            "hubspot_contact_id": document.hubspot_contact_id,
            "document_parent_id": document.document_parent_id,
        },
        request=request,
    )
    return document
