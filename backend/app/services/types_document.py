"""Référentiel des types de documents et de leurs balises — ADM-03 (cahier §8.3).

**Stub intégral** (`ARCHITECTURE.md` §1, ligne « `services/types_document.py` — CRUD
référentiel (ADM-03) | Stub » ; §7, ligne « `GET/POST/PATCH /api/v1/types-document…` +
`…/balises` | **stub** ADM-03 »).

Le référentiel *existe* en base et est peuplé par la migration de données `0002` (MET-04,
MET-05, `DATABASE.md` §7) : les six types CE, CC, BC, FA, FI, FS sont présents dès le seed.
Ce qui manque au Lot 1, c'est son **administration** — création, modification, désactivation,
association d'un template Drive et édition des balises.

Deux invariants sont déjà décidés et devront être respectés à l'implémentation :

- `role_destinataire` est une **clé de rôle métier** (`client`, `intervenant`, `signataire`,
  `payeur`), jamais un nom interne HubSpot : la traduction appartient exclusivement à
  `services/roles_hubspot.py` (MET-03, `DATABASE.md` §2) ;
- un type référencé n'est **jamais supprimé**, seulement désactivé (`actif=False`) — la FK
  `ON DELETE RESTRICT` de `documents.type_document_id` le garantit côté base
  (`DATABASE.md` §4.3), et une suppression logique préserve l'historique des documents déjà
  classés.

Toute modification du référentiel sera journalisée (`type.modification`, NFR-04).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.errors import not_implemented
from app.models import Balise, TypeDocument
from app.schemas.type_document import BaliseIn, TypeDocumentCreationIn, TypeDocumentMajIn

_MESSAGE = (
    "La configuration des types de documents n'est pas encore disponible : le référentiel "
    "est consultable, mais pas modifiable depuis l'application."
)


def _stub(operation: str, **details: Any) -> Exception:
    # TODO(Lot 1 — ADM-03) : CRUD du référentiel des types de documents et de leurs balises
    # non livré par le socle ; voir CAHIER_DES_CHARGES.md §8.3 et ARCHITECTURE.md §1.
    return not_implemented(_MESSAGE, exigence="ADM-03", operation=operation, **details)


def lister(db: Session, *, actifs_seulement: bool = False) -> Sequence[TypeDocument]:
    """Liste le référentiel des types de documents (ADM-03)."""
    raise _stub("lister")


def obtenir(db: Session, type_document_id: int) -> TypeDocument:
    """Type de document par identifiant (ADM-03)."""
    raise _stub("obtenir", type_document_id=type_document_id)


def creer(
    db: Session,
    *,
    donnees: TypeDocumentCreationIn,
    principal: Principal,
    request: Any = None,
) -> TypeDocument:
    """Crée un type de document (ADM-03)."""
    raise _stub("creer")


def modifier(
    db: Session,
    *,
    type_document_id: int,
    donnees: TypeDocumentMajIn,
    principal: Principal,
    request: Any = None,
) -> TypeDocument:
    """Modifie un type de document, dont sa désactivation logique (ADM-03)."""
    raise _stub("modifier", type_document_id=type_document_id)


def lister_balises(db: Session, *, type_document_id: int) -> Sequence[Balise]:
    """Balises définies pour un type de document (ADM-03, §8.3)."""
    raise _stub("lister_balises", type_document_id=type_document_id)


def remplacer_balises(
    db: Session,
    *,
    type_document_id: int,
    balises: Sequence[BaliseIn],
    principal: Principal,
    request: Any = None,
) -> Sequence[Balise]:
    """Remplace intégralement la liste des balises d'un type (ADM-03).

    La sémantique d'exécution des balises (résolution balise → valeur du contexte GEN-01)
    relève du Lot 2 ; le Lot 1 n'en stocke que la définition, dans un format stable (§8.3).
    """
    raise _stub("remplacer_balises", type_document_id=type_document_id)
