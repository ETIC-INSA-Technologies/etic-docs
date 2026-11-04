"""Rappel du prestataire de signature électronique (SIG-05, `INTEGRATIONS.md` §4).

**Route publique** : le prestataire l'appelle à chaque changement d'état d'une demande, sans
session ni signature. Son seul secret est le **jeton** de l'adresse, propre à chaque dossier et
stocké en base par son empreinte SHA-256. Ce secret ne fait foi de rien : la route ne lit rien
du rappel, elle déclenche la **relecture du statut chez le prestataire**
(`services/signature/suivi.appliquer_statut`). Un rappel forgé, rejoué ou d'un jeton inconnu ne
change donc rien — au pire, une relecture de plus.

La réponse est `OK` en texte brut, tout de suite et quel que soit le jeton — ce qu'attend le
prestataire, qui rejoue sinon son appel, et rien qui dise à un curieux si un jeton existe. La
relecture se fait ensuite, en tâche de fond (`BackgroundTasks`). Débit limité par
`core/limitation_debit.py::REGLES_DEBIT` : le middleware applique le plafond par IP ; ici, un
jeton connu est décompté au plafond global, un jeton inconnu au plafond par IP des échecs —
des jetons au hasard ne peuvent donc pas priver les vrais rappels du global. Requête `GET` : le
contrôle d'origine des écritures (`etic_auth`, `auth/sso.py`) ne la concerne pas.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Path, Request
from fastapi.responses import PlainTextResponse
from starlette.concurrency import run_in_threadpool

from app.core import limitation_debit
from app.core.db import SessionDb
from app.services.signature import suivi

router = APIRouter(prefix="/signature", tags=["signature"])

#: Jeton de rappel (`secrets.token_urlsafe(32)` : 43 caractères de l'alphabet base64 URL).
JetonRetour = Annotated[str, Path(min_length=16, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")]


@router.get(
    "/retour/{jeton}",
    summary="Rappel du prestataire de signature (SIG-05)",
    response_class=PlainTextResponse,
)
async def retour(
    jeton: JetonRetour, request: Request, db: SessionDb, taches: BackgroundTasks
) -> PlainTextResponse:
    """`OK`, puis relecture du dossier chez le prestataire en tâche de fond."""
    chemin = request.scope.get("path", "")
    if await run_in_threadpool(suivi.jeton_connu, db, jeton):
        limitation_debit.decompter_global(chemin)
        taches.add_task(suivi.traiter_rappel, jeton)
    else:
        limitation_debit.decompter_echec(chemin, limitation_debit.ip_client(request.scope))
    return PlainTextResponse("OK")
