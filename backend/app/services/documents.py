"""Documents — explorateur et statuts (réels), import manuel (stub §15.3).

`ADM-01` (filtres combinables étude / type / statut) et `DATA-03` (transitions de statut)
sont réels : c'est le cœur consultable du socle et la garantie que le suivi de signature
existe dès le Lot 1 (INT-06). L'`ADM-02` (import) attend le statut à attribuer (§15.3).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Final
from urllib.parse import quote

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload

from app.auth.deps import Principal
from app.core.errors import not_found, not_implemented
from app.models import Document, Etude, TypeDocument
from app.services import audit, statuts_document

#: Forme publique et universelle d'un lien Drive : `open?id=` redirige vers le bon
#: visualiseur quel que soit le type (PDF, Google Docs, Slides), là où
#: `file/d/<id>/view` ne convient qu'aux fichiers binaires.
_BASE_LIEN_DRIVE: Final[str] = "https://drive.google.com/open?id="


def lien_drive(drive_file_id: str) -> str:
    """Lien d'ouverture d'un fichier du Drive partagé (HUB-01, ADM-01, INT-04).

    Déduit de l'identifiant plutôt qu'obtenu par `DriveClient.lien_fichier` : lister 50
    documents déclencherait 50 appels Drive, pour un lien que l'identifiant suffit à
    construire. Les quotas de l'API Google sont un risque identifié (14.3) et les
    métadonnées doivent être servies depuis PostgreSQL (INT-04).
    """
    return f"{_BASE_LIEN_DRIVE}{quote(str(drive_file_id), safe='')}"


def _filtrer(
    requete: Select[Any],
    *,
    etude_id: int | None,
    etude_numero: str | None,
    type_document_id: int | None,
    type_code: str | None,
    statut: str | None,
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
        # numéro à 4 chiffres (MET-13), pas par la clé technique. Sous-requête sur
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
    return requete


def lister(
    db: Session,
    *,
    etude_id: int | None = None,
    etude_numero: str | None = None,
    type_document_id: int | None = None,
    type_code: str | None = None,
    statut: str | None = None,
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
    }
    total = db.scalar(_filtrer(select(func.count()).select_from(Document), **filtres))
    requete = (
        _filtrer(select(Document), **filtres)
        # `joinedload` : le code du type et le numéro d'étude sont affichés sur chaque ligne ;
        # sans eux, une liste de 50 documents déclencherait 100 requêtes supplémentaires.
        .options(joinedload(Document.type_document), joinedload(Document.etude))
        .order_by(Document.created_at.desc(), Document.id.desc())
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
    """
    document = obtenir(db, document_id)
    ancien = document.statut

    document.statut = statuts_document.verifier_transition(depuis=ancien, vers=statut)
    db.flush()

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


def importer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    nom_fichier: str,
    contenu: bytes,
    statut: str | None = None,
    principal: Principal,
    request: Any = None,
) -> Document:
    """Importe un document non généré par ETIC Docs et le rattache à une étude (ADM-02).

    TODO(Lot 1 — ADM-02, §15.3) : le statut attribué aux documents importés n'est pas
    tranché — statut dédié `importe`, ou réutilisation de `brouillon`/`signe` selon la
    nature déclarée à l'import ; voir CAHIER_DES_CHARGES.md §15. Le choix a une conséquence
    de schéma (ajout éventuel d'une valeur au `CHECK` de `documents.statut`,
    `DATABASE.md` §11) et une conséquence métier : classer une facture déjà signée en
    « brouillon » la ferait apparaître comme une action en attente dans la carte.

    Ce qui est **déjà acquis** : le fichier ira dans `ETIC Docs/Etudes/ETUDE <numéro>` via
    `DriveClient.dossier_etude` puis `televerser` (INT-03), la base ne stockera que la
    référence (INT-04), et l'import sera journalisé (`document.import`, NFR-04).
    """
    raise not_implemented(
        "L'import manuel de documents n'est pas encore disponible : le statut à attribuer "
        "aux documents importés n'est pas arrêté (cahier des charges §15.3).",
        exigence="ADM-02",
        section_ouverte="§15.3",
        etude_id=etude_id,
    )
