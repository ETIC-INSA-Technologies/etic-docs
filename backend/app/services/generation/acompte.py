"""Fenêtre d'acompte de la génération d'une PC, CE ou BC — GEN-18 (cahier §5.7, §15.25).

Les trois natures écrivent le même bloc `acompte` du JSON d'étude : un acompte fixé à la PC
pré-remplit la CE ou le BC, et inversement.

Une fenêtre qui écrit le JSON **s'enregistre à part, avant la génération**, et sa route rend
l'aperçu recalculé (décision du 2026-10-19) : l'écran remplace son aperçu par celui-là, sans
seconde simulation de son côté, et un échec de la génération qui suit ne perd jamais le choix
déjà enregistré.

Séquence commune aux fenêtres (`fenetre.enregistrer_fenetre`) : le type d'abord — il doit
demander l'acompte —, puis la resynchronisation (MET-10) — refus `502` / `409 etude_incoherente`
— au nom de l'acompte, qui tolère un contenu incohérent seul
(`synchronisation_action.ACTION_ACOMPTE`), l'écriture journalisée (`acompte.confirmation`) et
validée aussitôt, et l'aperçu recalculé, sans seconde lecture de la transaction.

Les montants (base, arrondis, TVA) sont calculés par `services/acompte.py`, module pur partagé
avec la demande (`demandes.demande_acompte`) et les balises (`resolution_balises`).
"""

from __future__ import annotations

from typing import Any, Final

from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.errors import champ_refuse
from app.integrations.docs_slides import DocsSlidesClient
from app.integrations.drive import DriveClient
from app.models import Etude, TypeDocument
from app.services import etudes_json, synchronisation_action
from app.services.generation.fenetre import enregistrer_fenetre
from app.services.generation.preparation import Apercu

#: `details.errors[0].type` d'un acompte enregistré pour un type qui n'en demande pas.
TYPE_ACOMPTE_NON_ATTENDU: Final[str] = "acompte_non_attendu"


async def _exiger_acompte(_etude: Etude, type_document: TypeDocument) -> None:
    """Le type demande l'acompte — sinon `422` sur `type_document_id`."""
    if not type_document.demande_acompte:
        raise champ_refuse(
            "type_document_id",
            f"Le type « {type_document.code_affiche} » ne demande pas d'acompte.",
            type_=TYPE_ACOMPTE_NON_ATTENDU,
        )


async def enregistrer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    actif: bool,
    pourcentage: float,
    principal: Principal,
    hubspot_contact_id: str | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Apercu:
    """Écrit le choix d'acompte dans le JSON d'étude, le journalise, et rend l'aperçu recalculé.

    Plage, tenue par le schéma d'entrée : `pourcentage` de 1 à 99 inclus, au centième, actif ou
    non (`422 pourcentage_hors_plage`, `422 pourcentage_au_centieme`).
    Refus, tous **avant** l'écriture : `422` ci-dessus, `404` étude ou type, `400` type archivé,
    `409` type non générable ou sans template, `422 acompte_non_attendu` pour un type qui ne
    demande pas l'acompte (ni PC, ni CE, ni BC) ; puis `502` / `409` de MET-10. L'aperçu qui
    suit a les refus de la simulation (`preparation.apercu`).
    """
    return await enregistrer_fenetre(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        action=synchronisation_action.ACTION_ACOMPTE,
        controler=_exiger_acompte,
        ecrire=lambda type_document: etudes_json.appliquer_acompte(
            db,
            etude_id=etude_id,
            actif=actif,
            pourcentage=pourcentage,
            type_code=type_document.code,
            principal=principal,
            request=request,
        ),
        principal=principal,
        hubspot_contact_id=hubspot_contact_id,
        livrable_id=livrable_id,
        signataire_contact_id=signataire_contact_id,
        document_parent_id=document_parent_id,
        drive=drive,
        docs_slides=docs_slides,
        request=request,
    )
