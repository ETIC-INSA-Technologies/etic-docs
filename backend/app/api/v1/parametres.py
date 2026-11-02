"""Paramètres applicatifs — ADM-04."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path, Request, status

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.schemas.parametre import ModeleIAOut, ParametreCreationIn, ParametreMajIn, ParametreOut
from app.services import parametres

router = APIRouter(prefix="/parametres", tags=["parametres"])


@router.get("", summary="Liste les paramètres applicatifs")
def lister_parametres(db: SessionDb, principal: Gestion) -> list[ParametreOut]:
    return [ParametreOut.model_validate(ligne) for ligne in parametres.lister(db)]


@router.get("/ia/modeles", summary="Liste les modèles d'IA accessibles à la clé (ADM-04)")
def lister_modeles_ia(db: SessionDb, principal: Gestion) -> list[ModeleIAOut]:
    """Lus chez le fournisseur avec la clé enregistrée, les plus récents d'abord — seuls ceux
    que l'analyse du phasage sait employer. Sans clé : 404 ; clé refusée ou fournisseur
    injoignable : 502."""
    return [ModeleIAOut.model_validate(modele) for modele in parametres.modeles_ia_disponibles(db)]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Crée un paramètre, 409 si la clé existe déjà (ADM-04)",
)
def creer_parametre(
    db: SessionDb, principal: Gestion, request: Request, donnees: ParametreCreationIn
) -> ParametreOut:
    """Création stricte : deux administrateurs ne peuvent pas s'écraser l'un l'autre. Clé mal
    formée : 400 ; valeur non admise d'une clé connue : 422. Journalisée (NFR-04)."""
    parametre = parametres.creer(
        db, cle=donnees.cle, valeur=donnees.valeur, principal=principal, request=request
    )
    return ParametreOut.model_validate(parametre)


@router.put("/{cle}", summary="Crée ou met à jour un paramètre (ADM-04)")
def definir_parametre(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    cle: Annotated[str, Path(max_length=80, description="Clé du paramètre.")],
    donnees: ParametreMajIn,
) -> ParametreOut:
    """`PUT` idempotent : la clé vient du chemin, la valeur du corps. Le changement est
    journalisé avec l'ancienne et la nouvelle valeur (NFR-04) — sauf celle d'un secret, qui
    n'est journalisée ni en clair ni chiffrée. Valeur non admise d'une clé connue
    (`seuil.fraicheur_heures`, `pourcentage.frais_gestion_defaut`,
    `pourcentage.eco_participation_defaut`, `montant.prix_jeh_defaut`,
    `ia.cle_api`, `ia.modele`) : 422.

    La clé API du fournisseur d'IA est en **écriture seule** : enregistrée chiffrée, elle
    n'est plus jamais restituée en clair — la réponse n'en porte que l'aperçu."""
    parametre = parametres.definir(
        db, cle=cle, valeur=donnees.valeur, principal=principal, request=request
    )
    return ParametreOut.model_validate(parametre)
