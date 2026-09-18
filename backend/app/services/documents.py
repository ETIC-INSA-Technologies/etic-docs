"""Documents — explorateur, import manuel et statuts (ADM-01, ADM-02, DATA-03).

`ADM-01` (filtres combinables étude / type / statut) et `DATA-03` (transitions de statut)
sont le cœur consultable du socle et la garantie que le suivi de signature existe dès le
Lot 1 (INT-06). `ADM-02` dépose le fichier sur le Drive partagé (INT-03) et n'en référence
que les métadonnées (INT-04) — **aucun contenu binaire n'entre en base**.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import PurePosixPath
from typing import Any, BinaryIO, Final

from sqlalchemy import Select, func, select, update
from sqlalchemy.orm import Session, joinedload

from app.auth.deps import Principal
from app.core.db import conflit_si_doublon
from app.core.errors import AppError, invalid_request, not_found
from app.integrations.base import IntegrationError
from app.integrations.drive import DriveClient, client_drive_partage
from app.integrations.drive import lien_fichier as drive_lien_fichier
from app.integrations.hubspot import HubSpotClient
from app.models import Document, Etude, TypeDocument
from app.services import (
    audit,
    etudes,
    etudes_json,
    parametres,
    statuts_document,
    types_document,
)
from app.services.tri import motif_recherche, ordonner

logger = logging.getLogger(__name__)

#: Clé du paramètre applicatif portant le statut attribué aux documents importés (ADM-04).
#:
#: TODO(Lot 1 — ADM-02, §15.3) : le statut à l'import n'est pas tranché — statut dédié
#: `importe`, ou réutilisation de `brouillon`/`signe` selon la nature déclarée ; voir
#: CAHIER_DES_CHARGES.md §15. En attendant l'arbitrage, la valeur est **paramétrable** au
#: lieu d'être devinée : l'association la règle depuis l'écran Paramètres, et le jour où la
#: question est tranchée, la décision remplace le paramètre sans migration de schéma.
#: Déclarée dans `services/parametres.py`, qui en valide la valeur à l'écriture.
CLE_STATUT_IMPORT: Final[str] = parametres.CLE_STATUT_IMPORT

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

#: Relation à joindre pour trier sur un libellé affiché plutôt que sur une clé technique.
#: `joinedload` (chargement) et `join` (tri) sont deux choses : le premier pose un alias
#: que `ORDER BY` ne voit pas.
_JOINTURES_TRI: Final[dict[str, Any]] = {
    "etude_numero": Document.etude,
    "type_code": Document.type_document,
}


def _filtrer(
    requete: Select[Any],
    *,
    etude_id: int | None,
    etude_numero: str | None,
    type_document_id: int | None,
    type_code: str | None,
    statut: str | None,
    recherche: str | None,
) -> Select[Any]:
    """Filtres **combinables** de l'explorateur (ADM-01).

    Chaque filtre s'ajoute aux autres : les trois index `ix_documents_etude_id`,
    `ix_documents_type_document_id` et `ix_documents_statut` (`DATABASE.md` §5) couvrent
    les parcours correspondants.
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

    filtres = {
        "etude_id": etude_id,
        "etude_numero": etude_numero,
        "type_document_id": type_document_id,
        "type_code": type_code,
        "statut": statut,
        "recherche": recherche,
    }
    total = db.scalar(_filtrer(select(func.count()).select_from(Document), **filtres))
    requete = _filtrer(select(Document), **filtres)
    if tri in _JOINTURES_TRI:
        requete = requete.join(_JOINTURES_TRI[tri])
    requete = (
        # `joinedload` : le code du type et le numéro d'étude sont affichés sur chaque ligne ;
        # sans eux, une liste de 50 documents déclencherait 100 requêtes supplémentaires.
        requete.options(joinedload(Document.type_document), joinedload(Document.etude))
        .order_by(*ordonner(TRIS, tri=tri, sens=sens, departage=Document.id))
        .limit(limit)
        .offset(offset)
    )
    return db.execute(requete).scalars().unique().all(), int(total or 0)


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
    une.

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
        .values(statut=nouveau)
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
        },
        request=request,
    )
    return document


def _nom_fichier_sur(nom: str | None) -> str:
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


def statut_import_par_defaut(db: Session) -> str:
    """Statut attribué à un document importé sans statut explicite (ADM-02, §15.3).

    Lu dans les paramètres applicatifs (ADM-04), avec le statut initial de la machine à
    états pour repli : une base neuve importe donc en « brouillon », et l'association peut
    changer ce choix sans redéploiement tant que §15.3 n'est pas tranchée.
    """
    valeur = parametres.valeur(db, CLE_STATUT_IMPORT, statuts_document.statut_initial())
    if not statuts_document.statut_connu(valeur):
        # Refusée à l'écriture depuis `PUT /parametres` ; ne subsiste qu'une valeur antérieure
        # à cette validation ou écrite hors API. Elle ne doit ni bloquer les imports ni écrire
        # un statut hors domaine que le `CHECK` refuserait en 500.
        logger.warning(
            "statut d'import paramétré inconnu, repli sur le statut initial",
            extra={"cle": CLE_STATUT_IMPORT, "statut_parametre": valeur},
        )
        return statuts_document.statut_initial()
    return str(valeur)


async def _resynchroniser_sans_bloquer(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None,
    request: Any,
) -> None:
    """Resynchronise le JSON d'étude à l'occasion d'un import, sans jamais le faire échouer."""
    try:
        await etudes_json.resynchroniser(
            db, etude_id=etude_id, principal=principal, hubspot=hubspot, request=request
        )
    except (IntegrationError, AppError) as erreur:
        logger.warning(
            "resynchronisation sautée pendant un import",
            extra={
                "etude_id": etude_id,
                "code": erreur.code,
                "service": getattr(erreur, "service", None),
            },
        )


async def importer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    nom_fichier: str | None,
    flux: BinaryIO,
    statut: str | None = None,
    principal: Principal,
    drive: DriveClient | None = None,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Document:
    """Importe un document non généré par ETIC Docs et le rattache à une étude (ADM-02).

    Chemin complet : resynchronisation du JSON d'étude (cahier §5.1.1), dépôt dans
    `ETIC Docs/Etudes/<identifiant> - <type>` — dossier créé s'il n'existe pas (INT-03) —,
    référencement en base (INT-04) et journalisation `document.import` (NFR-04). Le fichier est
    téléversé **en flux** : son contenu ne devient jamais un `bytes` en mémoire et ne touche
    jamais PostgreSQL.

    La resynchronisation **ne conditionne pas** l'import (décision §15.6) : HubSpot
    indisponible, ou étude incohérente avec sa transaction, l'import se poursuit et la
    resynchronisation sautée est journalisée. Le travail documentaire ne dépend pas du CRM, et
    le dossier Drive est désigné par l'identifiant **en base**, qui ne change que par un
    alignement explicite — lequel renomme le dossier avec lui.

    Ordre des opérations, et le compromis qu'il porte : tout ce qui peut refuser l'import
    (étude, type, statut) est vérifié **avant** le téléversement, pour ne pas laisser un
    fichier sur le Drive au nom d'un import refusé. Le dépôt Drive précède ensuite
    l'insertion, faute d'identifiant à référencer autrement ; si l'insertion échoue, la
    transaction est annulée et le fichier déposé devient orphelin — l'incident est
    journalisé avec son identifiant Drive pour qu'il soit retrouvable.
    """
    etude = etudes.obtenir(db, etude_id)
    type_document = types_document.obtenir(db, type_document_id)
    if not type_document.actif:
        raise invalid_request(
            "Ce type de document est désactivé : choisissez un type actif.",
            type_document_id=type_document_id,
            code=type_document.code,
        )

    statut_effectif = (
        statuts_document.exiger_statut_connu(statut, champ="statut")
        if statut
        else statut_import_par_defaut(db)
    )
    nom = _nom_fichier_sur(nom_fichier)
    type_mime = type_mime_controle(nom, flux)

    # Avant toute autre écriture : une incohérence constatée ici est validée hors de la
    # transaction de l'import (`incoherences.consigner_avant_refus`), ce qui suppose que rien
    # d'autre ne soit encore écrit.
    await _resynchroniser_sans_bloquer(
        db, etude_id=etude.id, principal=principal, hubspot=hubspot, request=request
    )

    # Client **du processus** : son cache de dossiers et son verrou évitent, dans un worker, que
    # deux imports simultanés créent deux dossiers homonymes (voir `DriveClient._dossier`). Il
    # ne détient pas de connexion persistante : rien à refermer.
    client = drive or client_drive_partage()
    fichier = await client.televerser_dans_etude(
        etude.numero,
        etude.type_contrat,
        nom=nom,
        flux=flux,
        mime_type=type_mime,
    )

    document = Document(
        etude_id=etude.id,
        type_document_id=type_document.id,
        drive_file_id=fichier.id,
        nom_fichier=fichier.nom or nom,
        statut=statut_effectif,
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
        },
        request=request,
    )
    return document
