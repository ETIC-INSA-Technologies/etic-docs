"""Suppression d'une étude d'ETIC Docs (cahier §5.1.1, décisions des 2026-10-05 et 2026-10-06).

Ce qui disparaît : la ligne `etudes` et tout ce que la base lui rattache en cascade — JSON
d'étude, analyses de phasage, incohérences, jetons de dépôt — ainsi que les **références** de
ses documents, et leurs dossiers de signature en cascade. Ce qui reste : la transaction HubSpot
et le journal d'audit, qui n'a pas de clé étrangère vers l'étude. Le dossier Drive de l'étude est
mis à la **corbeille** si l'administrateur le demande (`corbeille_drive`), et laissé en place
sinon.

Trois refus, sur le modèle de la suppression d'ETIC Members, tous **avant** le Drive :

- une convention cadre qui encadre encore des bons de commande n'est **jamais** supprimée
  (`409`, sans option de forçage) : la cascade emporterait d'autres études ;
- une étude dont un document est en cours de signature électronique non plus
  (`409 signature_en_cours`, SIG-10) : l'envoi s'annule d'abord ;
- une étude qui référence des documents demande une **confirmation** : la première demande
  répond `422` sur le paramètre `confirmation` (type `confirmation_requise`, comme toute
  confirmation du projet) avec le nombre de documents, la même demande rejouée avec
  `confirmation=true` supprime.

Ordre (NFR-06) : refus, puis corbeille Drive, puis base. Une panne Drive répond `502` sans rien
supprimer ; un échec de la base après la corbeille laisse un dossier récupérable 30 jours.
"""

from __future__ import annotations

from typing import Any

import sqlalchemy as sa
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.errors import TYPE_CONFIRMATION_REQUISE, champ_refuse, conflict
from app.integrations.drive import DriveClient, client_drive_partage
from app.models import Document, Etude
from app.services import audit, documents
from app.services.etudes import obtenir


async def supprimer(
    db: Session,
    *,
    etude_id: int,
    confirmation: bool,
    corbeille_drive: bool,
    principal: Principal,
    request: Any,
    drive: DriveClient | None = None,
) -> None:
    """Supprime l'étude et ce qui en dépend dans ETIC Docs, puis journalise (NFR-04)."""
    etude, _ = await run_in_threadpool(_verifier, db, etude_id, confirmation)

    dossier_drive: str | None = None
    if corbeille_drive:
        dossier = await (drive or client_drive_partage()).corbeille_dossier_etude(
            etude.numero, etude.type_contrat
        )
        dossier_drive = "absent" if dossier is None else "corbeille"

    await run_in_threadpool(
        _supprimer,
        db,
        etude_id,
        confirmation=confirmation,
        dossier_drive=dossier_drive,
        principal=principal,
        request=request,
    )


def _verifier(db: Session, etude_id: int, confirmation: bool) -> tuple[Etude, int]:
    """Les refus ; rend l'étude et son nombre de documents. Requêtes fraîches, jamais une
    relation déjà chargée : ce contrôle est rejoué juste avant d'écrire (`_supprimer`)."""
    etude = obtenir(db, etude_id)

    bons_de_commande = list(
        db.scalars(
            select(Etude.numero).where(Etude.convention_cadre_id == etude.id).order_by(Etude.numero)
        )
    )
    if bons_de_commande:
        raise conflict(
            "Cette convention cadre encadre encore des bons de commande : supprimez-les d'abord.",
            bons_de_commande=bons_de_commande,
        )

    # Un envoi en signature ouvert vit chez le prestataire : supprimer l'étude laisserait la
    # demande partir aux signataires sans plus personne pour la suivre. Il s'annule d'abord.
    en_signature = documents.document_en_signature(db, Document.etude_id == etude.id)
    if en_signature is not None:
        raise conflict(
            "Un document de cette étude est en cours de signature électronique : annulez l'envoi "
            "avant de supprimer l'étude.",
            raison=documents.RAISON_SIGNATURE_EN_COURS,
            document_id=en_signature,
        )

    nb_documents = (
        db.scalar(select(func.count()).select_from(Document).where(Document.etude_id == etude.id))
        or 0
    )
    if nb_documents and not confirmation:
        raise champ_refuse(
            "confirmation",
            "Cette étude référence des documents : leur suivi sera supprimé avec elle.",
            type_=TYPE_CONFIRMATION_REQUISE,
            emplacement="query",
            documents=nb_documents,
        )
    return etude, nb_documents


def _supprimer(
    db: Session,
    etude_id: int,
    *,
    confirmation: bool,
    dossier_drive: str | None,
    principal: Principal,
    request: Any,
) -> None:
    # Les refus sont rejoués dans la transaction qui écrit : un BC créé ou un document importé
    # pendant l'appel Drive est refusé ici proprement, pas par la contrainte de la base (500)
    # ni supprimé sans confirmation. Le dossier éventuellement jeté reste récupérable.
    etude, nb_documents = _verifier(db, etude_id, confirmation)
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
            # `corbeille`, `absent` (aucun dossier), ou `None` : le Drive n'a pas été demandé.
            "dossier_drive": dossier_drive,
        },
        request=request,
    )
    # `ON DELETE RESTRICT` sur `documents.etude_id` : leurs lignes partent explicitement, après
    # la confirmation ; le reste suit la cascade de la base. Un seul `DELETE`, avenants compris :
    # `document_parent_id` est en `NO ACTION` (§15.14), vérifié à la fin de l'instruction. Les
    # dossiers de signature suivent leurs documents (`ON DELETE CASCADE`).
    db.execute(sa.delete(Document).where(Document.etude_id == etude.id))
    db.delete(etude)
    db.commit()
