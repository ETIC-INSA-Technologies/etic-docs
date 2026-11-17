"""Paramètres applicatifs — ADM-04."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Request, status

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.parametre import (
    BornesOut,
    EssaiCanalAlertesIn,
    ModeleIAOut,
    ParametreMajIn,
    ParametreOut,
    ReglageOut,
)
from app.services import notifications_slack, parametres

router = APIRouter(prefix="/parametres", tags=["parametres"])


@router.get("", summary="Liste les paramètres applicatifs")
def lister_parametres(db: SessionDb, principal: Gestion) -> list[ParametreOut]:
    return [ParametreOut.model_validate(ligne) for ligne in parametres.lister(db)]


@router.get("/reglages", summary="Registre des réglages que le code consomme (ADM-04)")
def lister_reglages(principal: Gestion) -> list[ReglageOut]:
    """Chaque clé du registre : sa valeur par défaut, que la page Paramètres propose de
    rétablir, et ce qu'elle admet — bornes d'un nombre, message de refus —, que la page contrôle
    avant l'envoi. Seules ces clés s'écrivent par `PUT /parametres/{cle}`."""
    return [
        ReglageOut(
            cle=cle,
            defaut=reglage.defaut,
            refus=reglage.refus,
            bornes=BornesOut(**reglage.bornes),
            entier=reglage.entier,
        )
        for cle, reglage in parametres.REGLAGES.items()
    ]


@router.get("/ia/modeles", summary="Liste les modèles d'IA accessibles à la clé (ADM-04)")
def lister_modeles_ia(db: SessionDb, principal: Gestion) -> list[ModeleIAOut]:
    """Lus chez le fournisseur avec la clé enregistrée, les plus récents d'abord — seuls ceux
    que l'analyse du phasage sait employer. Sans clé : 404 ; clé refusée ou fournisseur
    injoignable : 502."""
    return [ModeleIAOut.model_validate(modele) for modele in parametres.modeles_ia_disponibles(db)]


@router.post(
    "/slack/essai-alertes",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Poste un message d'essai dans un canal Slack des alertes (INT-13)",
)
async def essayer_canal_alertes(principal: Gestion, donnees: EssaiCanalAlertesIn) -> None:
    """Le canal saisi, même pas encore enregistré : on l'essaie avant de l'enregistrer. Sans
    app Slack, ou canal privé sans l'app, archivé ou inconnu : `409` ; Slack en panne : `502`."""
    await notifications_slack.essayer_canal_alertes(donnees.canal)


@router.put("/{cle}", summary="Règle un paramètre du registre (ADM-04)")
def definir_parametre(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    cle: Annotated[str, Path(max_length=80, description="Clé du paramètre.")],
    donnees: ParametreMajIn,
) -> ParametreOut | None:
    """`PUT` idempotent : la clé vient du chemin, la valeur du corps. Le changement est
    journalisé avec l'ancienne et la nouvelle valeur (NFR-04) — sauf celle d'un secret, qui
    n'est journalisée ni en clair ni chiffrée. Clé hors du registre (`GET /parametres/reglages`) :
    400 ; valeur non admise : 422.

    Le **défaut** d'une clé du registre la supprime : le retour au défaut, qui suivra le code si
    le défaut change. La réponse est alors `null`.

    La clé API du fournisseur d'IA est en **écriture seule** : enregistrée chiffrée, elle
    n'est plus jamais restituée en clair — la réponse n'en porte que l'aperçu."""
    parametre = parametres.definir(
        db, cle=cle, valeur=donnees.valeur, principal=principal, request=request
    )
    return None if parametre is None else ParametreOut.model_validate(parametre)
