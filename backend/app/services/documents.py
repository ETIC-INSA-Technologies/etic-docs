"""Documents — explorateur, import manuel et statuts (ADM-01, ADM-02, DATA-03).

`ADM-01` (filtres combinables étude / type / statut / intervenant) et `DATA-03` (transitions
de statut) sont le cœur consultable du socle et la garantie que le suivi de signature existe
dès le Lot 1 (INT-06). `ADM-02` dépose le fichier sur le Drive partagé (INT-03) et n'en
référence que les métadonnées (INT-04) — **aucun contenu binaire n'entre en base**.

**Documents intervenants (MET-16)** : un document dont le type a l'intervenant pour **cible**
(`core/natures.py` — RM, RMAV, RMRU, ou un type libre de la famille `intervenant`) désigne un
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
from collections.abc import Iterable, Mapping, Sequence
from datetime import date
from pathlib import PurePosixPath
from typing import Any, BinaryIO, Final

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, contains_eager, joinedload, object_session, selectinload
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import natures
from app.core.constants import ORIGINE_DOCUMENT_IMPORTE
from app.core.db import conflit_si_doublon
from app.core.errors import (
    TYPE_CONFIRMATION_REQUISE,
    AppError,
    champ_refuse,
    conflict,
    invalid_request,
    not_found,
)
from app.core.horloge import date_a_paris, maintenant
from app.integrations.drive import (
    DriveClient,
    FichierDrive,
    client_drive_partage,
    nom_dossier_intervenant,
)
from app.integrations.drive import lien_fichier as drive_lien_fichier
from app.integrations.hubspot import HubSpotClient
from app.models import Document, DossierSignature, Etude, EtudeJson, TypeDocument
from app.models.dossier_signature import STATUT_DOSSIER_OUVERT
from app.schemas.document import DocumentGestionOut, LivrableDesigneOut
from app.schemas.etude_json import EtudeJsonV7, Intervenant
from app.services import (
    audit,
    avenants,
    etudes,
    etudes_json,
    nommage,
    noms_membres,
    statuts_document,
    synchronisation_action,
    types_document,
)
from app.services.resolution_balises import ContexteLivrable, livrables_numerotes
from app.services.signature import sortie as sortie_signature
from app.services.tri import motif_recherche, ordonner, paginer

logger = logging.getLogger(__name__)

LONGUEUR_MAX_NOM_FICHIER: Final[int] = 255

#: `details.raison` du rattachement à un livrable qui a déjà un document du même type (MET-20).
RAISON_LIVRABLE_DEJA_DOCUMENTE: Final[str] = "livrable_deja_documente"

#: `details.raison` d'un changement de statut, ou d'une génération de même cible, refusés tant
#: qu'un dossier de signature électronique est ouvert sur le document (Lot 3).
RAISON_SIGNATURE_EN_COURS: Final[str] = "signature_en_cours"
#: Refus de supprimer un document signé (DATA-04, `refus_suppression`).
RAISON_DOCUMENT_SIGNE: Final[str] = "document_signe"
#: Refus, hors de l'admin, de supprimer un avenant ou un RM envoyé (§15.38).
RAISON_NUMERO_EN_CIRCULATION: Final[str] = "numero_en_circulation"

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


async def lien_dossier_etude(etude: Etude) -> str | None:
    """Lien du dossier `Etudes/<identifiant> - <type>` de l'étude (INT-03), **cherché, jamais
    créé** : `None` tant qu'aucun fichier n'y a été déposé. Servi à la carte et à l'admin."""
    dossier_id = await client_drive_partage().chercher_dossier_etude(
        etude.numero, etude.type_contrat
    )
    return None if dossier_id is None else drive_lien_fichier(dossier_id)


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


#: `(etude_id, livrable_id)` → (numéro L<n>, nom) des livrables des JSON d'étude lus.
LivrablesLus = Mapping[tuple[int, str], tuple[int, str | None]]


def livrables_des_etudes(
    db: Session, etude_ids: Iterable[int]
) -> dict[tuple[int, str], tuple[int, str | None]]:
    """Numéro et nom de chaque livrable identifié des JSON de ces études (MET-20), en **une**
    lecture : l'explorateur affiche le livrable d'une page de documents sans relire un JSON par
    ligne. Le payload est lu défensivement, sans revalidation — comme la carte le fait."""
    ids = set(etude_ids)
    if not ids:
        return {}
    lus: dict[tuple[int, str], tuple[int, str | None]] = {}
    for etude_id, payload in db.execute(
        select(EtudeJson.etude_id, EtudeJson.payload).where(EtudeJson.etude_id.in_(ids))
    ):
        livrables = payload.get("livrables") if isinstance(payload, dict) else None
        for numero, livrable in enumerate(livrables if isinstance(livrables, list) else [], 1):
            if isinstance(livrable, dict) and isinstance(livrable.get("id"), str):
                nom = livrable.get("nom")
                lus[(etude_id, livrable["id"])] = (numero, nom if isinstance(nom, str) else None)
    return lus


def livrable_designe_out(
    etude_id: int, livrable_id: str | None, livrables: LivrablesLus
) -> LivrableDesigneOut | None:
    """Le livrable d'un document de livrable, prêt à afficher ; numéro et nom nuls s'il a
    quitté le JSON (orphelin, MET-20)."""
    if livrable_id is None:
        return None
    numero, nom = livrables.get((etude_id, livrable_id), (None, None))
    return LivrableDesigneOut(id=livrable_id, numero=numero, nom=nom)


def documents_gestion_out(
    db: Session, lignes: Sequence[Document], *, auteurs: Mapping[str, str]
) -> list[DocumentGestionOut]:
    """Une page de documents telle que la sert l'admin : les livrables désignés sont lus en une
    fois (`livrables_des_etudes`), les noms des auteurs déjà lus dans l'annuaire
    (`noms_membres.lire`)."""
    livrables = livrables_des_etudes(db, (ligne.etude_id for ligne in lignes if ligne.livrable_id))
    dossiers = sortie_signature.derniers_dossiers(db, (ligne.id for ligne in lignes))
    return [
        document_gestion_out(ligne, livrables=livrables, dossiers=dossiers, auteurs=auteurs)
        for ligne in lignes
    ]


def document_gestion_out(
    document: Document,
    *,
    livrables: LivrablesLus | None = None,
    dossiers: Mapping[int, DossierSignature] | None = None,
    auteurs: Mapping[str, str] | None = None,
) -> DocumentGestionOut:
    """Un document tel que le sert l'admin — une seule validation par ligne.

    Colonnes servies, et ce que l'affichage en déduit : lien Drive, code du type et numéro
    d'étude (ADM-01), lus sur les relations chargées avec la liste ; statuts atteignables
    depuis le sien (DATA-03), pour ne proposer que des transitions admissibles ; lien du PDF
    exporté quand il y en a un, et **origine** — seul un document généré s'exporte (GEN-05) et
    se fait remplacer par une régénération (GEN-06).

    `livrables` : les livrables déjà lus pour une page (`documents_gestion_out`) ; à défaut,
    celui d'un document de livrable est lu dans le JSON de son étude, par la session qui porte
    le document. De même `dossiers`, le dernier dossier de signature de chaque document de la
    page (SIG-09) : pendant un envoi, aucune transition manuelle n'est proposée (SIG-10).
    `auteurs` : les noms lus pour une page ; à défaut — réponse d'une écriture —, ceux que le
    cache connaît, sans appel à l'annuaire (`noms_membres.connus`).
    """
    if auteurs is None:
        auteurs = noms_membres.connus([document.cree_par])
    session = object_session(document)
    if livrables is None and document.livrable_id is not None:
        livrables = {} if session is None else livrables_des_etudes(session, [document.etude_id])
    if dossiers is None:
        dossiers = (
            {} if session is None else sortie_signature.derniers_dossiers(session, [document.id])
        )
    dossier = dossiers.get(document.id)
    livrable = livrable_designe_out(document.etude_id, document.livrable_id, livrables or {})
    return DocumentGestionOut(
        id=document.id,
        etude_id=document.etude_id,
        type_document_id=document.type_document_id,
        drive_file_id=document.drive_file_id,
        nom_fichier=document.nom_fichier,
        nom_standard=None
        if document.type_document.hors_categorie
        else nommage.nom_standard(
            document,
            numero_livrable=None if livrable is None else livrable.numero,
            extension=extension_conservee(document),
        ),
        statut=document.statut,  # type: ignore[arg-type]
        hubspot_contact_id=document.hubspot_contact_id,
        livrable=livrable,
        origine=document.origine,  # type: ignore[arg-type]
        cree_par=document.cree_par,
        cree_par_nom=auteurs.get(document.cree_par or ""),
        created_at=document.created_at,
        updated_at=document.updated_at,
        lien_drive=lien_drive(document.drive_file_id),
        pdf_drive_file_id=document.pdf_drive_file_id,
        lien_pdf=lien_pdf(document),
        type_code=document.type_document.code,
        type_code_affiche=document.type_document.code_affiche,
        etude_numero=document.etude.numero,
        transitions_possibles=list(
            statuts_document.transitions_possibles(
                document.statut, en_signature=sortie_signature.en_signature(dossier)
            )
        ),
        motif_non_supprimable=motif_non_supprimable(document, dossier, admin=True),
        signature=sortie_signature.signature_out(document, dossier),
        **avenants.champs_sortie(document),
    )


def numero_en_jeu(document: Document, *, envoye_en_signature: bool) -> str | None:
    """Ce que la suppression ferait à une référence déjà sortie d'ETIC (§15.38), ou `None`.

    Un numéro se calcule sur les documents restants : le rang d'un avenant parmi ceux de son
    type au même document d'origine (`avenants.rang`), le numéro d'intervenant d'un RM, le plus
    haut de l'étude plus un (`nommage.numero_intervenant`). Sont donc en jeu :

    - un avenant numéroté (pas une rupture, sans numéro imprimé, §15.29) qui n'est pas le
      dernier de son type : les suivants changeraient de numéro, quel que soit son statut ;
    - un avenant ou un RM **envoyé** — au statut `envoye`, ou revenu en brouillon après un
      envoi en signature (`envoye_en_signature`) : sa référence est chez son destinataire, et
      le prochain document la reprendrait.

    L'avenant se reconnaît à son document d'origine, renseigné exactement pour eux."""
    envoye = envoye_en_signature or document.statut == statuts_document.STATUT_ENVOYE
    parent = document.document_parent
    if parent is not None and not avenants.est_rupture(document.type_document):
        memes = [a for a in parent.avenants if a.type_document_id == document.type_document_id]
        if memes and memes[-1] is not document:
            return (
                f"« {document.nom_fichier} » n'est pas le dernier avenant de son type : ceux qui "
                "le suivent changeraient de numéro, et le prochain reprendrait celui du dernier."
            )
        if envoye:
            return (
                f"« {document.nom_fichier} » a été envoyé : sa référence est chez son "
                "destinataire, et le prochain avenant reprendrait son numéro."
            )
    if envoye and natures.porte_numero_intervenant(document.type_document.nature):
        return (
            f"« {document.nom_fichier} » a été envoyé : sa référence est chez son destinataire, "
            "et le prochain RM pourrait reprendre son numéro d'intervenant."
        )
    return None


def refus_suppression(
    document: Document, *, en_signature: bool, numero: str | None, admin: bool
) -> AppError | None:
    """La règle de DATA-04, en un seul endroit : le refus **ferme** de supprimer ce document, ou
    `None`. Sert la proposition (`supprimable`) et la suppression elle-même
    (`services/suppression_document.py`), qui demande en plus confirmation à l'admin quand un
    numéro est en jeu (`confirmation_manquante`).

    - Un document signé ne se supprime pas (il se corrige par un avenant), ni un document en
      cours de signature électronique (l'envoi s'annule d'abord).
    - Un document dont un numéro est en jeu (`numero_en_jeu`) ne se supprime que depuis l'admin
      (`admin`) : `409 numero_en_circulation` ailleurs.
    """
    if document.statut == statuts_document.STATUT_SIGNE:
        return conflict(
            "Un document signé ne se supprime pas : corrigez-le par un avenant.",
            raison=RAISON_DOCUMENT_SIGNE,
            document_id=document.id,
        )
    if en_signature:
        return refus_signature_en_cours(document.id)
    if numero is not None and not admin:
        return conflict(
            f"{numero} Seul un administrateur peut le supprimer, depuis l'admin d'ETIC Docs.",
            raison=RAISON_NUMERO_EN_CIRCULATION,
            document_id=document.id,
        )
    return None


def confirmation_manquante(document: Document, numero: str) -> AppError:
    """`422 confirmation_requise` sur `confirmation` : l'admin supprime un document dont un
    numéro est en jeu (§15.38) une fois averti de ce que la suppression lui ferait."""
    return champ_refuse(
        "confirmation",
        numero,
        type_=TYPE_CONFIRMATION_REQUISE,
        emplacement="query",
        document_id=document.id,
    )


def motif_non_supprimable(
    document: Document, dossier: DossierSignature | None, *, admin: bool = False
) -> str | None:
    """Pourquoi la suppression ne se propose pas (DATA-04) — le message du refus que
    `refus_suppression` opposerait —, ou `None` si elle se propose ; `dossier` est son dernier
    dossier de signature. Dans l'admin, une suppression qui demande confirmation se propose : la
    boîte la demande."""
    numero = numero_en_jeu(document, envoye_en_signature=dossier is not None)
    en_signature = sortie_signature.en_signature(dossier)
    refus = refus_suppression(document, en_signature=en_signature, numero=numero, admin=admin)
    return None if refus is None else refus.message


def supprimable(
    document: Document, dossier: DossierSignature | None, *, admin: bool = False
) -> bool:
    """La suppression se propose (DATA-04) : `motif_non_supprimable` est nul."""
    return motif_non_supprimable(document, dossier, admin=admin) is None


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

#: Ce que les règles d'avenant lisent d'un avenant chargé avec sa page (`avenants.rang`,
#: `avenants.rupture_engagee`) : une colonne omise se relirait une ligne à la fois.
_COLONNES_AVENANT: Final[tuple[Any, ...]] = (
    Document.id,
    Document.document_parent_id,
    Document.type_document_id,
    Document.statut,
)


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
    # avec leurs templates par contrat (lus par `est_proposable`) ; les avenants de chaque ligne,
    # où `types_acceptes` cherche une rupture engagée sur un document signé ; pour le rang d'un
    # avenant, ceux de son document d'origine, et pour son nom standard (`nommage.nom_standard`),
    # le type et le numéro d'intervenant de celui-ci. L'ordre de création vient de la relation.
    # Une requête chacun pour toute la page, jamais une par ligne.
    chargements[Document.type_document] = (
        chargements[Document.type_document]
        .selectinload(TypeDocument.types_avenant)
        .selectinload(TypeDocument.templates_par_contrat)
    )
    parent = selectinload(Document.document_parent).load_only(
        Document.id, Document.type_document_id, Document.numero_intervenant
    )
    return requete.options(
        *chargements.values(),
        selectinload(Document.avenants).load_only(*_COLONNES_AVENANT),
        parent.joinedload(Document.type_document),
        parent.selectinload(Document.avenants).load_only(*_COLONNES_AVENANT),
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


def plus_recents(
    db: Session, *, etude_id: int, sauf_famille: str, limit: int
) -> Sequence[Document]:
    """Les `limit` documents les plus récents d'une étude, hors d'une famille — l'aperçu de la
    carte de droite (§7.1), qui exclut la trésorerie **dans la requête** : la borne ne compte
    que ce qui s'affiche.

    Ni total ni types d'avenant : l'aperçu n'en dit rien. Le type de chaque ligne vient avec la
    page ; pour la désignation d'un avenant (`nommage.bloc_affiche`), son document d'origine, le
    type de celui-ci et ses avenants — une requête chacun pour toute la page, aucune sans avenant.
    """
    famille = select(TypeDocument.id).where(TypeDocument.famille == sauf_famille)
    parent = selectinload(Document.document_parent).load_only(
        Document.id, Document.type_document_id, Document.numero_intervenant
    )
    requete = (
        select(Document)
        .where(Document.etude_id == etude_id, Document.type_document_id.not_in(famille))
        .options(
            joinedload(Document.type_document),
            parent.joinedload(Document.type_document),
            parent.selectinload(Document.avenants).load_only(*_COLONNES_AVENANT),
        )
        .order_by(*ordonner(TRIS, tri="created_at", sens="desc", departage=Document.id))
        .limit(limit)
    )
    return db.scalars(requete).all()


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

    Un avenant de **rupture** n'est envoyé ou signé que si son document d'origine n'en a pas
    d'autre envoyée ou signée (§15.29) — sinon `409 rupture_deja_engagee`, contrôlé sous verrou
    du document d'origine (`avenants.refuser_seconde_rupture`) : deux brouillons de rupture
    peuvent coexister (un importé, un généré), un seul s'engage.

    Un document **en cours de signature électronique** (dossier ouvert) ne change pas de statut à
    la main — `409 signature_en_cours` : c'est le prestataire qui dira s'il est signé, et le
    retour en brouillon passe par l'annulation de l'envoi. Un dossier ne s'ouvre que sur un
    brouillon, qu'il fait passer à `envoye` : s'il s'ouvre après ce contrôle, la mise à jour
    conditionnelle ci-dessous ne trouve plus le statut lu, et refuse.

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

    if document_en_signature(db, Document.id == document_id) is not None:
        raise refus_signature_en_cours(document_id)
    nouveau = statuts_document.verifier_transition(depuis=ancien, vers=statut)
    if document.document_parent_id is not None:
        # Toute transition engage le document (`envoye`, `signe`) : une rupture ne l'est que si
        # son document d'origine n'en a pas d'autre envoyée ou signée (§15.29).
        avenants.refuser_seconde_rupture(
            db,
            document_parent_id=document.document_parent_id,
            type_document=document.type_document,
            sauf=document.id,
        )
    if not statuts_document.appliquer(
        db,
        document_id=document_id,
        depuis=ancien,
        vers=nouveau,
        voie=statuts_document.VOIE_MANUELLE,
    ):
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


def document_en_signature(db: Session, *conditions: Any) -> int | None:
    """Identifiant d'un document, parmi ceux que `conditions` désignent (sur `Document`), qui a
    un dossier de signature électronique **ouvert** ; `None` s'il n'y en a pas.

    Partagé par le changement de statut (le document lui-même) et par la génération (les
    documents de même cible, GEN-06)."""
    return db.scalar(
        select(DossierSignature.document_id)
        .join(Document, Document.id == DossierSignature.document_id)
        .where(DossierSignature.statut == STATUT_DOSSIER_OUVERT, *conditions)
        .limit(1)
    )


def refus_signature_en_cours(document_id: int) -> AppError:
    """`409 signature_en_cours` : le document attend ses signatures chez le prestataire."""
    return conflict(
        "Ce document est en cours de signature électronique : annulez l'envoi, ou attendez que "
        "les signataires aient répondu.",
        raison=RAISON_SIGNATURE_EN_COURS,
        document_id=document_id,
    )


def rattacher_livrable(
    db: Session,
    *,
    document_id: int,
    livrable_id: str,
    principal: Principal,
    request: Any = None,
) -> Document:
    """Rattache un document de livrable à un autre livrable de son étude (MET-20), journalisé
    `document.livrable`.

    Le livrable est contrôlé comme à l'import (`verifier_livrable`) : un document d'une autre
    cible est refusé (`livrable_non_attendu`), un livrable absent du JSON aussi. **Un document
    vivant par livrable et par type** (décision du 2026-10-21), la règle de l'import : un
    livrable qui a déjà un **autre** document du même type, quel qu'en soit le statut, est
    refusé en `409` (`livrable_deja_documente`, `refuser_livrable_deja_documente`) — deux PVFR
    ne valident pas un même livrable. Le contrôle se fait sous verrou de l'étude, et l'écriture
    sous `conflit_si_doublon` : deux rattachements simultanés au même livrable donnent un
    `409`, jamais deux documents ni une erreur interne. Le statut du document déplacé, lui,
    n'est pas contrôlé — rattacher un PVFR signé orphelin est la raison d'être du geste. Puis
    le contrôle de l'orphelin est refait pour l'étude : le signalement du document se lève.

    Pas de resynchronisation (MET-10), comme pour un changement de statut : le geste ne lit que
    le JSON en base et n'écrit que la référence du document. Le fichier du Drive n'est pas
    renommé — son nom garde le numéro de sa génération.
    """
    document = _rattacher(
        db,
        document_id=document_id,
        livrable_id=livrable_id,
        principal=principal,
        request=request,
    )
    etudes_json.synchroniser_livrables(db, etude=document.etude, request=request)
    return document


def _rattacher(
    db: Session,
    *,
    document_id: int,
    livrable_id: str,
    principal: Principal,
    request: Any,
) -> Document:
    """`rattacher_livrable` sans le contrôle de l'orphelin, que l'appelant refait."""
    document = obtenir(db, document_id)
    etude = document.etude
    avant = document.livrable_id
    livrable = verifier_livrable(
        db, etude=etude, type_document=document.type_document, livrable_id=livrable_id
    )
    assert livrable is not None  # cible livrable : `verifier_livrable` a refusé sinon
    refuser_livrable_deja_documente(
        db, etude=etude, type_document=document.type_document, livrable=livrable, sauf=document.id
    )
    document.livrable_id = livrable.livrable.id
    with conflit_si_doublon(
        _message_livrable_documente(livrable, document.type_document),
        raison=RAISON_LIVRABLE_DEJA_DOCUMENTE,
        document_id=document.id,
        livrable_id=livrable.livrable.id,
    ):
        db.flush()
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_DOCUMENT_LIVRABLE,
        cible_type=audit.CIBLE_DOCUMENT,
        cible_id=str(document.id),
        details={
            "etude_id": etude.id,
            "etude_numero": etude.numero,
            "livrable_avant": avant,
            "livrable_apres": document.livrable_id,
            "numero_livrable": livrable.numero,
        },
        request=request,
    )
    return document


def rattacher_livrables(
    db: Session,
    *,
    etude: Etude,
    document_ids: Sequence[int],
    livrable_id: str,
    principal: Principal,
    request: Any = None,
) -> None:
    """Rattache plusieurs documents au même livrable, comme `rattacher_livrable` chacun, puis
    refait **une fois** le contrôle de l'orphelin de l'étude. Un document cité deux fois n'est
    rattaché, et journalisé, qu'une fois ; un refus annule tout (la transaction de l'appelant)."""
    for document_id in dict.fromkeys(document_ids):
        _rattacher(
            db,
            document_id=document_id,
            livrable_id=livrable_id,
            principal=principal,
            request=request,
        )
    etudes_json.synchroniser_livrables(db, etude=etude, request=request)


def livrables_avec_pvfr(db: Session, etude: Etude) -> frozenset[str]:
    """Identifiants des livrables de l'étude qu'un document de livrable (MET-20, le PVFR)
    **envoyé en signature ou signé** valide : leur pièce de validation est ce PVFR, celle des
    autres le PVF (§15.29). Un brouillon n'en est pas une. Lu à chaque génération, jamais
    stocké."""
    return frozenset(
        db.scalars(
            select(Document.livrable_id).where(
                Document.etude_id == etude.id,
                Document.livrable_id.is_not(None),
                Document.statut.in_(
                    (statuts_document.STATUT_ENVOYE, statuts_document.STATUT_SIGNE)
                ),
            )
        )
    )


def refuser_livrable_deja_documente(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    livrable: ContexteLivrable,
    sauf: int | None = None,
    verrou: bool = True,
) -> None:
    """Un document vivant par livrable et par type (MET-20, décision du 2026-10-21) : `409
    livrable_deja_documente` si le livrable a déjà un document de ce type, quel qu'en soit le
    statut — `sauf` exclut le document rattaché lui-même.

    **Partagé par l'import (ADM-02) et le rattachement** (`rattacher_livrable`). La génération
    ne l'applique pas : la régénération (GEN-06) remplace le brouillon, et produit seule un
    second document du même livrable, sur confirmation, après un document envoyé ou signé.

    `verrou` : le contrôle se fait sous verrou de ligne de l'étude jusqu'au `commit`, pour que
    deux gestes simultanés sur ses documents se sérialisent (sans effet sous SQLite, qui
    sérialise les écritures). L'import le dit d'abord sans verrou, avant tout dépôt sur le
    Drive, puis le refait sous verrou au référencement.
    """
    if verrou:
        db.execute(select(Etude.id).where(Etude.id == etude.id).with_for_update())
    requete = select(Document.id).where(
        Document.etude_id == etude.id,
        Document.type_document_id == type_document.id,
        Document.livrable_id == livrable.livrable.id,
    )
    if sauf is not None:
        requete = requete.where(Document.id != sauf)
    existant = db.scalar(requete.order_by(Document.id).limit(1))
    if existant is not None:
        raise conflict(
            _message_livrable_documente(livrable, type_document),
            raison=RAISON_LIVRABLE_DEJA_DOCUMENTE,
            document_existant_id=existant,
            livrable_id=livrable.livrable.id,
            **({} if sauf is None else {"document_id": sauf}),
        )


def _message_livrable_documente(livrable: ContexteLivrable, type_document: TypeDocument) -> str:
    return (
        f"Le livrable L{livrable.numero} « {livrable.livrable.nom} » a déjà son document "
        f"« {type_document.code_affiche} » : choisissez un autre livrable."
    )


def extension_conservee(document: Document) -> str:
    """L'extension que garde le nom d'un document renommé (`nommage.nom_fichier_renomme`) :
    celle d'un fichier **importé**, si elle est d'un format accepté (`FORMATS_IMPORT`) ; rien
    pour un document généré, un Google Docs ou Slides n'en portant pas sur le Drive."""
    if document.origine != ORIGINE_DOCUMENT_IMPORTE:
        return ""
    extension = PurePosixPath(document.nom_fichier).suffix
    return extension if extension.lower() in FORMATS_IMPORT else ""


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
    return base[:LONGUEUR_MAX_NOM_FICHIER]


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
    signe_le: date | None = None,
    hubspot_contact_id: str | None = None,
    document_parent_id: int | None = None,
    livrable_id: str | None = None,
    nom: str | None = None,
    drive: DriveClient | None = None,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> Document:
    """Importe un document non généré par ETIC Docs et le rattache à une étude (ADM-02).

    **Nom du fichier** : celui que l'utilisateur a saisi (`nom`), sinon le nom d'un document
    généré du même type (§15.29, `nommage.nom_fichier_document`) — `3732 - RM2 - Récapitulatif
    de mission.pdf` —, suivi de l'extension du fichier déposé (`nommage.nom_fichier_importe`).
    Le nom du fichier sur le poste ne sert qu'à en contrôler le format. L'autre document
    (§15.59) n'a pas de nom par défaut : sans nom saisi, `422` sur `nom`. Le numéro d'intervenant
    d'un premier RM, décidé ici pour le nom, est recontrôlé au référencement comme à la
    génération (`409 numero_intervenant_concurrent`, fichier déposé journalisé orphelin).

    `livrable_id` désigne le **livrable** d'un document de livrable (MET-20, le PVFR) :
    obligatoire pour un type qui a le livrable pour cible, refusé pour tout autre, et cherché
    dans le JSON d'étude resynchronisé (`verifier_livrable`). **Un document vivant par livrable
    et par type** (décision du 2026-10-21) : un livrable qui a déjà un document de ce type,
    quel qu'en soit le statut, est refusé en `409 livrable_deja_documente` avant tout dépôt,
    puis recontrôlé sous verrou au référencement — la règle du rattachement
    (`refuser_livrable_deja_documente`). Seule la régénération (GEN-06) produit un second PVFR
    d'un même livrable.

    `document_parent_id` désigne le document signé qu'un **avenant** complète (§5.3, §15.14) :
    obligatoire pour un type d'avenant, refusé pour les autres, contrôlé comme à la génération
    (`services/avenants.py::verifier_parent`).

    Le `statut` est **choisi par l'utilisateur** (décision §15.3) : il n'a ni présélection ni
    valeur de repli, et un import qui n'en porte pas est refusé. Deviner le statut d'un
    document qu'ETIC Docs n'a pas produit, c'est afficher une facture signée comme une action
    en attente — ou l'inverse. Signé, il porte de même la date de signature saisie
    (`_verifier_signe_le`).

    `hubspot_contact_id` désigne l'**intervenant** du document (MET-16) : obligatoire pour un
    type qui a l'intervenant pour cible (RM, RMAV, RMRU), refusé pour tout autre, et vérifié dans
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
    _verifier_signe_le(statut_effectif, signe_le)
    nom_depose = nom_fichier_sur(nom_fichier)
    if type_document.hors_categorie and nommage.nom_saisi_vide(nom, depose=nom_depose):
        # Le nom standard (`3732 - AUTRE - Autre document`) ne dirait pas de quel document il
        # s'agit, et serait celui de tous les autres documents de l'étude (§15.59).
        raise champ_refuse(
            "nom", "Nommez ce document : son type ne dit pas ce qu'il est.", type_="missing"
        )
    type_mime = type_mime_controle(nom_depose, flux)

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
    # (§15.14) est contrôlé comme à la génération ; un RMAV reprend l'intervenant de son RM.
    parent, intervenant = await run_in_threadpool(
        verifier_parent_et_intervenant,
        db,
        etude=etude,
        type_document=type_document,
        document_parent_id=document_parent_id,
        hubspot_contact_id=hubspot_contact_id,
    )
    livrable = await run_in_threadpool(
        verifier_livrable,
        db,
        etude=etude,
        type_document=type_document,
        livrable_id=livrable_id,
    )
    if livrable is not None:
        # Sans verrou : le dépôt Drive qui suit ne doit pas le tenir. Refait sous verrou au
        # référencement (`_referencer`).
        await run_in_threadpool(
            refuser_livrable_deja_documente,
            db,
            etude=etude,
            type_document=type_document,
            livrable=livrable,
            verrou=False,
        )
    _, designation = await run_in_threadpool(
        nommage.designation_a_produire,
        db,
        etude_id=etude.id,
        type_document=type_document,
        intervenant=intervenant,
        parent=parent,
        numero_livrable=None if livrable is None else livrable.numero,
    )
    standard = nommage.nom_fichier_document(etude, type_document, designation)
    nom = nommage.nom_fichier_importe(standard=standard, saisi=nom, depose=nom_depose)
    # Seul le nom standard porte le numéro d'intervenant : sinon, le numéro du moment suffit.
    numero_attendu = designation.numero_intervenant if nom.startswith(standard) else None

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
        signe_le=signe_le,
        hubspot_contact_id=intervenant,
        livrable=livrable,
        document_parent_id=None if parent is None else parent.id,
        numero_intervenant=numero_attendu,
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
    modele: EtudeJsonV7 | None = None,
) -> tuple[Document | None, str | None]:
    """Document d'origine d'un avenant (§15.14), puis invariant de MET-16 — dans cet ordre :
    l'intervenant d'un RMAV est celui de son RM. Partagé par l'import et la génération.

    `modele` : le JSON d'étude que l'appelant vient de resynchroniser, repris sans relire la
    ligne (`verifier_intervenant`)."""
    parent, contact = avenants.verifier_parent(
        db,
        etude=etude,
        type_document=type_document,
        document_parent_id=document_parent_id,
        hubspot_contact_id=hubspot_contact_id,
    )
    intervenant = verifier_intervenant(
        db, etude=etude, type_document=type_document, hubspot_contact_id=contact, modele=modele
    )
    return parent, intervenant


def verifier_intervenant(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    hubspot_contact_id: str | None,
    modele: EtudeJsonV7 | None = None,
) -> str | None:
    """Invariant de MET-16, tenu avant tout dépôt sur le Drive.

    **Partagé par l'import (ADM-02) et la génération (GEN-03)** : les deux rattachent un
    document à une étude, et un RM généré sans intervenant serait aussi mal formé qu'un RM
    importé sans intervenant. Un second contrôle dans `services/generation/` aurait fini par
    diverger de celui-ci.

    Trois refus, chacun `422` sur le champ `hubspot_contact_id` pour que l'écran le signale :

    - un type qui a l'intervenant pour cible (RM, RMAV, RMRU, ou type libre de la famille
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

    `modele` : le JSON d'étude déjà lu et validé par l'appelant (la génération, juste après sa
    resynchronisation) ; à défaut, la ligne est relue.
    """
    fourni = (hubspot_contact_id or "").strip() or None
    if type_document.cible != natures.CIBLE_INTERVENANT:
        if fourni is None:
            return None
        raise champ_refuse(
            "hubspot_contact_id",
            f"Un document de type « {type_document.code_affiche} » ne désigne pas d'intervenant.",
            type_="intervenant_non_attendu",
            type_code=type_document.code,
            famille=type_document.famille,
            cible=type_document.cible,
        )

    if fourni is None:
        raise champ_refuse(
            "hubspot_contact_id",
            f"Un document de type « {type_document.code_affiche} » doit désigner un intervenant "
            "de l'étude.",
            type_="intervenant_obligatoire",
            type_code=type_document.code,
        )

    if modele is None:
        # `chercher` plutôt qu'`obtenir` : un JSON absent n'est pas une ressource introuvable
        # ici, c'est un refus motivé (`intervenant_de_l_etude`). Sur le chemin de l'import, la
        # resynchronisation qui précède a déjà écrit le JSON — ou refusé l'import.
        ligne = etudes_json.chercher(db, etude.id)
        modele = None if ligne is None else etudes_json.modele_valide(ligne)
    intervenant_de_l_etude(modele, fourni, etude_numero=etude.numero)
    return fourni


def intervenant_de_l_etude(
    modele: EtudeJsonV7 | None, hubspot_contact_id: str, *, etude_numero: str | None = None
) -> Intervenant:
    """L'intervenant du bloc Personnes que désigne ce contact — **le** contrôle de MET-16.

    Partagé par l'invariant d'un document intervenant (`verifier_intervenant`, import et
    génération) et par le contexte de l'intervenant (`contexte_etude.agreger_intervenant`) :
    deux contrôles avaient fini par refuser le même cas sous deux codes. Un seul refus, `422
    intervenant_hors_etude` sur `hubspot_contact_id`, celui que l'import affiche depuis le
    début. Une étude sans JSON n'a aucun intervenant connu : même refus.
    """
    intervenant = (
        None
        if modele is None
        else next(
            (
                personne
                for personne in modele.personnes.intervenants
                if personne.hubspot_contact_id == hubspot_contact_id
            ),
            None,
        )
    )
    if intervenant is None:
        raise champ_refuse(
            "hubspot_contact_id",
            "Ce contact n'est pas intervenant de l'étude : choisissez un intervenant de "
            "l'étude, ou associez-le d'abord à la transaction dans HubSpot.",
            type_="intervenant_hors_etude",
            etude_numero=etude_numero or (None if modele is None else modele.etude.numero),
            hubspot_contact_id=hubspot_contact_id,
        )
    return intervenant


def livrable_du_json(modele: EtudeJsonV7, livrable_id: str | None) -> ContexteLivrable | None:
    """Le livrable du JSON qui porte cet identifiant, avec son numéro L<n> (sa position, MET-20),
    ou `None` s'il n'y figure pas."""
    if not livrable_id:
        return None
    return next((lu for lu in livrables_numerotes(modele) if lu.livrable.id == livrable_id), None)


def verifier_livrable(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    livrable_id: str | None,
    modele: EtudeJsonV7 | None = None,
) -> ContexteLivrable | None:
    """Invariant de MET-20, tenu avant tout dépôt sur le Drive — pendant de `verifier_intervenant`.

    **Partagé par l'import (ADM-02) et la génération (GEN-03)**. Refus, chacun `422` sur le champ
    `livrable_id` :

    - `livrable_non_attendu` — un livrable sur un type d'une autre cible : seul un document de
      livrable (le PVFR) en désigne un ;
    - `livrable_obligatoire` — un type qui a le livrable pour cible, sans livrable ;
    - `livrable_disparu` — l'identifiant est celui d'un document de l'étude, mais le livrable a
      quitté le JSON : c'est la régénération d'un document orphelin, la seule action que son
      signalement refuse (MET-20) ;
    - `livrable_inconnu` — tout autre identifiant absent du JSON d'étude (ou JSON inexistant).

    Rend le livrable désigné, avec son numéro, ou `None` quand le document n'en désigne aucun.
    `modele` : le JSON déjà lu par l'appelant ; à défaut, la ligne est relue.
    """
    fourni = (livrable_id or "").strip() or None
    if type_document.cible != natures.CIBLE_LIVRABLE:
        if fourni is None:
            return None
        raise champ_refuse(
            "livrable_id",
            f"Un document de type « {type_document.code_affiche} » ne désigne pas de livrable.",
            type_="livrable_non_attendu",
            type_code=type_document.code,
            cible=type_document.cible,
        )
    if fourni is None:
        raise champ_refuse(
            "livrable_id",
            f"Un document de type « {type_document.code_affiche} » doit désigner un livrable de "
            "l'étude.",
            type_="livrable_obligatoire",
            type_code=type_document.code,
        )
    if modele is None:
        ligne = etudes_json.chercher(db, etude.id)
        modele = None if ligne is None else etudes_json.modele_valide(ligne)
    designe = None if modele is None else livrable_du_json(modele, fourni)
    if designe is not None:
        return designe
    if db.scalar(
        select(Document.id).where(Document.etude_id == etude.id, Document.livrable_id == fourni)
    ):
        raise champ_refuse(
            "livrable_id",
            "Le livrable de ce document a été retiré du JSON d'étude : rattachez-le à un "
            "livrable de l'étude avant de le régénérer.",
            type_="livrable_disparu",
            etude_numero=etude.numero,
            livrable_id=fourni,
        )
    raise champ_refuse(
        "livrable_id",
        "Ce livrable n'est pas un livrable de l'étude : choisissez-en un dans la liste.",
        type_="livrable_inconnu",
        etude_numero=etude.numero,
        livrable_id=fourni,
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


def _verifier_signe_le(statut: str, signe_le: date | None) -> None:
    """Date de signature d'un import (§15.16), comme le statut sans présélection : exigée d'un
    document signé, refusée de tout autre, jamais postérieure au jour (à Paris). Chaque refus
    est un `422` sur le champ `signe_le`, avant tout dépôt sur le Drive."""
    signe = statut == statuts_document.STATUT_SIGNE
    if not signe and signe_le is not None:
        raise champ_refuse(
            "signe_le",
            "Seul un document signé porte une date de signature.",
            type_="signe_le_non_attendu",
        )
    if signe and signe_le is None:
        raise champ_refuse(
            "signe_le", "Indiquez la date de signature du document.", type_="missing"
        )
    if signe_le is not None and signe_le > date_a_paris(maintenant()):
        raise champ_refuse(
            "signe_le",
            "La date de signature ne peut pas être postérieure à aujourd'hui.",
            type_="signe_le_futur",
        )


def _referencer(
    db: Session,
    *,
    etude: Etude,
    type_document: TypeDocument,
    fichier: FichierDrive,
    nom: str,
    statut: str,
    signe_le: date | None,
    hubspot_contact_id: str | None,
    livrable: ContexteLivrable | None,
    document_parent_id: int | None,
    numero_intervenant: int | None,
    principal: Principal,
    request: Any,
) -> Document:
    """Référence en base le fichier déposé (INT-04) et journalise l'import (NFR-04).

    De l'intervenant, seul son **identifiant de contact** est écrit — en base comme dans
    l'entrée d'audit (MET-18, NFR-05). Le nom qui vient de servir à créer son dossier Drive
    n'est repris nulle part.

    Une rupture importée envoyée ou signée est recontrôlée ici, sous verrou de son document
    d'origine (`avenants.refuser_seconde_rupture`) : une autre a pu s'engager pendant le dépôt.
    De même pour le livrable désigné, sous verrou de l'étude
    (`refuser_livrable_deja_documente`) : un autre document du même type a pu le prendre.
    """
    livrable_id = None if livrable is None else livrable.livrable.id
    document = Document(
        etude_id=etude.id,
        type_document_id=type_document.id,
        drive_file_id=fichier.id,
        nom_fichier=fichier.nom or nom,
        statut=statut,
        signe_le=signe_le,
        hubspot_contact_id=hubspot_contact_id,
        livrable_id=livrable_id,
        origine=ORIGINE_DOCUMENT_IMPORTE,
        document_parent_id=document_parent_id,
        cree_par=principal.membre_id,
    )
    # Le nom de l'auteur est celui de sa session : la réponse le porte sans appel à l'annuaire.
    noms_membres.retenir(principal.membre_id, principal.nom_affichage)
    try:
        # Avant `add` : la relecture des avenants ne doit pas compter celui-ci (autoflush).
        if document_parent_id is not None and statut != statuts_document.STATUT_BROUILLON:
            avenants.refuser_seconde_rupture(
                db, document_parent_id=document_parent_id, type_document=type_document
            )
        if livrable is not None:
            refuser_livrable_deja_documente(
                db, etude=etude, type_document=type_document, livrable=livrable
            )
        db.add(document)
        with conflit_si_doublon(
            "Ce fichier Drive est déjà référencé dans ETIC Docs.", drive_file_id=fichier.id
        ):
            db.flush()
        # Le premier RM d'un intervenant, importé comme généré, lui donne son numéro (§15.29).
        nommage.attribuer(db, document, type_document, attendu=numero_intervenant)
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
            "livrable_id": document.livrable_id,
            "document_parent_id": document.document_parent_id,
        },
        request=request,
    )
    return document
