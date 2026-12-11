"""Fenêtre de synthèse d'une convention cadre — GEN-20 (cahier §5.7, §15.33).

Une CC n'a pas de phasage (§5.6) : la description et les objectifs que son template imprime se
saisissent à sa génération. Demandée quand l'étude est une CC et que le template retenu porte
une balise de description ou d'objectifs (`demandes.synthese_cc_demandee`), pré-remplie avec la
synthèse du JSON. Comme le type de client (`type_client.py`), elle **s'enregistre à part, avant
la génération**, par la même séquence (`fenetre.enregistrer_fenetre`) : le type d'abord — il
doit demander la synthèse, ce que dit son template —, puis la resynchronisation (MET-10,
`ACTION_SYNTHESE_CC`), l'écriture du bloc `synthese` journalisée (`synthese_cc.confirmation`),
validée aussitôt, et l'aperçu de la même cible sur la ligne écrite et la transaction déjà lue.
"""

from __future__ import annotations

from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import TYPES_AVEC_PHASAGE
from app.core.errors import champ_refuse
from app.integrations.docs_slides import DocsSlidesClient, client_docs_slides_partage
from app.integrations.drive import DriveClient, client_drive_partage
from app.models import Etude, TypeDocument
from app.services import etudes_json, synchronisation_action, types_document
from app.services.generation.demandes import synthese_cc_demandee
from app.services.generation.fenetre import enregistrer_fenetre
from app.services.generation.preparation import Apercu

#: `details.errors[0].type` d'une synthèse enregistrée pour un document qui ne la demande pas.
TYPE_SYNTHESE_CC_NON_ATTENDUE: Final[str] = "synthese_cc_non_attendue"


async def enregistrer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    description: str,
    objectifs: list[str],
    principal: Principal,
    hubspot_contact_id: str | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Apercu:
    """Écrit la synthèse de la CC dans le JSON d'étude, la journalise, et rend l'aperçu
    recalculé.

    `description` et `objectifs` : déjà nettoyés par le schéma d'entrée. Refus, tous **avant**
    l'écriture : `404` étude ou type, `400` type archivé, `409` type non générable ou sans
    template, `409 template_mal_forme`, `422 synthese_cc_non_attendue` pour une étude qui n'est
    pas une CC ou un template qui n'imprime ni description ni objectifs ; puis `502` / `409` de
    MET-10. L'aperçu qui suit a les refus de la simulation.
    """
    drive = drive or client_drive_partage()
    docs_slides = docs_slides or client_docs_slides_partage()

    async def exiger_synthese(etude: Etude, type_document: TypeDocument) -> None:
        """Le document demande la synthèse — sinon `422` sur `type_document_id`. Le template
        est lu avant HubSpot ; l'aperçu qui suit le reprend en cache. Une étude qui n'est pas
        une CC est refusée sans le lire."""
        formes: dict[str, tuple[str, ...]] = {}
        if etude.type_contrat not in TYPES_AVEC_PHASAGE:
            _, formes, _ = await types_document.lire_template(
                type_document, type_contrat=etude.type_contrat, drive=drive, docs_slides=docs_slides
            )
        balises = await run_in_threadpool(types_document.balises_du_type, db, type_document)
        if not synthese_cc_demandee(etude.type_contrat, formes, balises):
            raise champ_refuse(
                "type_document_id",
                f"Le type « {type_document.code_affiche} » ne demande pas la synthèse d'une "
                "convention cadre.",
                type_=TYPE_SYNTHESE_CC_NON_ATTENDUE,
            )

    return await enregistrer_fenetre(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        action=synchronisation_action.ACTION_SYNTHESE_CC,
        controler=exiger_synthese,
        ecrire=lambda type_document: etudes_json.appliquer_synthese_cc(
            db,
            etude_id=etude_id,
            description=description,
            objectifs=objectifs,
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
