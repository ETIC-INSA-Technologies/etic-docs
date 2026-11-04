"""Journal des erreurs — cahier ADM-07.

Consultation et marquage « traitée », réservés à `eticdocs.manage` : le journal cite des
identifiants et le détail technique des incidents. Une erreur ne se supprime pas ici — la purge
est automatique (`services/journal_erreurs.py`).
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.common import Paginated, SensTri
from app.schemas.erreur import (
    DomaineErreur,
    ErreurOut,
    NiveauErreur,
    ServiceErreur,
    TraitementErreursIn,
    TraitementErreursOut,
    TriErreurs,
)
from app.services import journal_erreurs

router = APIRouter(prefix="/erreurs", tags=["erreurs"])


@router.get("", summary="Consulte le journal des erreurs (ADM-07)")
def lister_erreurs(
    db: SessionDb,
    principal: Gestion,
    traitee: Annotated[
        bool | None,
        Query(description="`false` : les ouvertes ; `true` : les traitées ; absent : toutes."),
    ] = None,
    niveau: Annotated[NiveauErreur | None, Query()] = None,
    domaine: Annotated[DomaineErreur | None, Query()] = None,
    service: Annotated[ServiceErreur | None, Query()] = None,
    recherche: Annotated[
        str | None,
        Query(max_length=200, description="Dans le message, le logger, le code ; corrélation."),
    ] = None,
    tri: Annotated[TriErreurs, Query(description="Colonne de tri.")] = "derniere_occurrence",
    sens: Annotated[SensTri, Query(description="Sens du tri.")] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Paginated[ErreurOut]:
    lignes, total = journal_erreurs.lister(
        db,
        traitee=traitee,
        niveau=niveau,
        domaine=domaine,
        service=service,
        recherche=recherche,
        tri=tri,
        sens=sens,
        limit=limit,
        offset=offset,
    )
    return Paginated[ErreurOut](
        items=[ErreurOut.model_validate(ligne) for ligne in lignes],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/traitement", summary="Marque des erreurs traitées (ADM-07)")
def marquer_erreurs_traitees(
    corps: TraitementErreursIn, db: SessionDb, principal: Gestion
) -> TraitementErreursOut:
    """Les erreurs ouvertes de `ids`, sinon toutes celles des filtres. Une erreur traitée qui se
    reproduit rouvre une nouvelle ligne."""
    traitees = journal_erreurs.marquer_traitees(
        db,
        membre_id=principal.membre_id,
        ids=corps.ids,
        niveau=corps.niveau,
        domaine=corps.domaine,
        service=corps.service,
        recherche=corps.recherche,
    )
    return TraitementErreursOut(traitees=traitees)
