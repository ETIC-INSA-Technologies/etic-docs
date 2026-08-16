"""Contexte d'étude agrégé — GEN-01 (cahier §5.5).

**Types et structure réels, agrégation stubbée** (`ARCHITECTURE.md` §1). Le contrat est dans
`schemas/contexte.py` et il est définitif : le Lot 2 génèrera les documents en remplaçant les
balises d'un template Google par des valeurs issues de cette structure, et le référentiel des
balises (ADM-03) se définit contre elle. Le contrat devait donc exister avant l'agrégation.

Ce que l'agrégation devra rassembler pour une étude, d'après GEN-01 :

1. la **transaction** HubSpot (`HubSpotClient`, INT-01) ;
2. ses **contacts** avec leurs rôles — les libellés d'association HubSpot sont traduits en
   clés de rôle métier par `services/roles_hubspot.py`, et **par lui seul** (MET-03) ;
3. l'**entreprise** HubSpot associée (INT-01) ;
4. le **JSON d'étude** (`services/etudes_json.py`) — déjà disponible et réel ;
5. les **officiers** de l'annuaire ETIC Members : président, secrétaire général, trésorier
   (`AnnuaireClient.officiers()`, AUTH-07).

Deux règles s'imposent à l'implémentation :

- **NFR-06** — l'indisponibilité de HubSpot ou de l'annuaire ne doit pas faire échouer le
  contexte en bloc : les sources manquantes sont listées dans `sources_indisponibles` et le
  contexte est servi partiel, explicitement marqué. Aucune valeur par défaut n'est inventée
  pour une source absente : un nom de président par défaut finirait imprimé dans une
  convention signée.
- **MET-10** — la fraîcheur du JSON (`etudes_json.fraicheur`) est vérifiée avant toute
  action sensible construite sur ce contexte.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import not_implemented
from app.integrations.annuaire import AnnuaireClient
from app.integrations.hubspot import HubSpotClient
from app.schemas.contexte import ContexteEtude
from app.services import etudes


async def agreger(
    db: Session,
    *,
    etude_id: int,
    hubspot: HubSpotClient | None = None,
    annuaire: AnnuaireClient | None = None,
    request: Any = None,
) -> ContexteEtude:
    """Agrège le contexte complet d'une étude (GEN-01).

    TODO(Lot 1 — GEN-01) : agrégation non écrite ; la structure et les types sont réels
    (`schemas/contexte.py`), l'assemblage des sources externes reste à faire. Voir
    CAHIER_DES_CHARGES.md §5.5.

    L'existence de l'étude est vérifiée avant de lever : « étude inexistante » (404) et
    « agrégation non disponible » (501) sont deux réponses différentes, et les confondre
    enverrait l'appelant sur une fausse piste.
    """
    etudes.obtenir(db, etude_id)
    raise not_implemented(
        "Le contexte d'étude agrégé n'est pas encore disponible dans le socle "
        "(exigence GEN-01, Lot 1).",
        exigence="GEN-01",
        etude_id=etude_id,
    )
