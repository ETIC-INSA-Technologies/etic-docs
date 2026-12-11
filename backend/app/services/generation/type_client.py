"""Fenêtre du type de client de la génération — GEN-14 (cahier §5.7, décision du 2026-10-20).

Particulier ou entreprise : demandée quand le template porte une condition sur le type de
client (`demandes.type_client_demande`), pré-remplie d'après l'entreprise associée à la
transaction (`services/type_client`). Comme l'acompte (`acompte.py`), elle **s'enregistre à
part, avant la génération**, par la même séquence (`fenetre.enregistrer_fenetre`) : le type
d'abord — il doit demander le type de client, ce que dit son template —, puis la
resynchronisation (MET-10, `ACTION_TYPE_CLIENT`, qui tolère un contenu incohérent seul),
l'écriture du champ `type_client` du JSON journalisée (`type_client.confirmation`), validée
aussitôt, et l'aperçu de la même cible sur la ligne écrite et la transaction déjà lue.

Le choix vaut pour l'étude, pas pour un type : il s'enregistre depuis tout type qui le demande.
"""

from __future__ import annotations

from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.errors import champ_refuse
from app.integrations.docs_slides import DocsSlidesClient, client_docs_slides_partage
from app.integrations.drive import DriveClient, client_drive_partage
from app.models import Etude, TypeDocument
from app.services import etudes_json, synchronisation_action, types_document
from app.services.generation.demandes import type_client_demande
from app.services.generation.fenetre import enregistrer_fenetre
from app.services.generation.preparation import Apercu

#: `details.errors[0].type` d'un type de client enregistré pour un type qui ne le demande pas.
TYPE_TYPE_CLIENT_NON_ATTENDU: Final[str] = "type_client_non_attendu"


async def enregistrer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    type_client: str,
    principal: Principal,
    hubspot_contact_id: str | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Apercu:
    """Écrit le type de client dans le JSON d'étude, le journalise, et rend l'aperçu recalculé.

    `type_client` : `particulier` ou `entreprise` (schéma d'entrée). Refus, tous **avant**
    l'écriture : `404` étude ou type, `400` type archivé, `409` type non générable ou sans
    template, `409 template_mal_forme`, `422 type_client_non_attendu` pour un type dont le
    template n'interroge pas le type de client ; puis `502` / `409` de MET-10. L'aperçu qui
    suit a les refus de la simulation.
    """
    drive = drive or client_drive_partage()
    docs_slides = docs_slides or client_docs_slides_partage()

    async def exiger_type_client(etude: Etude, type_document: TypeDocument) -> None:
        """Le template du type interroge le type de client — sinon `422` sur
        `type_document_id`. Il est lu avant HubSpot ; l'aperçu qui suit le reprend en cache
        (`types_document.examiner_template`)."""
        _, _, rendus = await types_document.lire_template(
            type_document, type_contrat=etude.type_contrat, drive=drive, docs_slides=docs_slides
        )
        balises = await run_in_threadpool(types_document.balises_du_type, db, type_document)
        if not type_client_demande(rendus, balises):
            raise champ_refuse(
                "type_document_id",
                f"Le type « {type_document.code_affiche} » ne demande pas le type de client.",
                type_=TYPE_TYPE_CLIENT_NON_ATTENDU,
            )

    return await enregistrer_fenetre(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        action=synchronisation_action.ACTION_TYPE_CLIENT,
        controler=exiger_type_client,
        ecrire=lambda type_document: etudes_json.appliquer_type_client(
            db,
            etude_id=etude_id,
            type_client=type_client,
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
