"""Suppression d'une étude d'ETIC Docs (cahier §5.1.1, décision du 2026-10-05).

Ce qui disparaît : la ligne `etudes` et tout ce que la base lui rattache en cascade — JSON
d'étude, analyses de phasage, incohérences, jetons de dépôt — ainsi que les **références** de
ses documents. Ce qui reste : la transaction HubSpot, les fichiers du Drive (ETIC Docs cesse
seulement de les suivre) et le journal d'audit, qui n'a pas de clé étrangère vers l'étude.

Deux refus, sur le modèle de la suppression d'ETIC Members :

- une convention cadre qui encadre encore des bons de commande n'est **jamais** supprimée
  (`409`, sans option de forçage) : la cascade emporterait d'autres études ;
- une étude qui référence des documents demande une **confirmation** : la première demande
  répond `422` sur le paramètre `confirmation` (type `confirmation_requise`, comme toute
  confirmation du projet) avec le nombre de documents, la même demande rejouée avec
  `confirmation=true` supprime.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.errors import TYPE_CONFIRMATION_REQUISE, champ_refuse, conflict
from app.models import Document
from app.services import audit
from app.services.etudes import obtenir


def supprimer(
    db: Session, *, etude_id: int, confirmation: bool, principal: Principal, request: Any
) -> None:
    """Supprime l'étude et ce qui en dépend dans ETIC Docs, puis journalise (NFR-04)."""
    etude = obtenir(db, etude_id)

    # Lue par la relation : c'est la liste que `db.delete` chargerait de toute façon.
    if etude.bons_de_commande:
        raise conflict(
            "Cette convention cadre encadre encore des bons de commande : supprimez-les d'abord.",
            bons_de_commande=[bc.numero for bc in etude.bons_de_commande],
        )

    nb_documents = db.scalar(
        select(func.count()).select_from(Document).where(Document.etude_id == etude.id)
    )
    if nb_documents and not confirmation:
        raise champ_refuse(
            "confirmation",
            "Cette étude référence des documents : leur suivi sera supprimé avec elle.",
            type_=TYPE_CONFIRMATION_REQUISE,
            emplacement="query",
            documents=nb_documents,
        )

    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_ETUDE_SUPPRESSION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "type_contrat": etude.type_contrat,
            "hubspot_deal_id": etude.hubspot_deal_id,
            "documents": nb_documents,
        },
        request=request,
    )
    # `ON DELETE RESTRICT` sur `documents.etude_id` : leurs lignes partent explicitement, après
    # la confirmation ; le reste suit la cascade de la base.
    db.execute(sa.delete(Document).where(Document.etude_id == etude.id))
    db.delete(etude)
    db.commit()
