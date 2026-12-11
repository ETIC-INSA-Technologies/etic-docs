"""Lignes de recette de l'échéancier, choisies à la génération — GEN-13 (cahier §5.7).

Avec ou sans les lignes « Recette » : demandée quand le template porte un échéancier
(`demandes.recettes_demandees`), pré-remplie avec le dernier choix fait pour l'étude, sinon
« avec ». Comme le type de client (`type_client.py`), elle **s'enregistre à part, avant la
génération**, par la même séquence (`fenetre.enregistrer_fenetre`) : le type d'abord — son
template doit porter un échéancier —, puis la resynchronisation (MET-10, `ACTION_RECETTES`,
qui tolère un contenu incohérent seul), l'écriture de `etudes.recettes_echeancier` journalisée
(`recettes.confirmation`), validée aussitôt, et l'aperçu de la même cible.

Le choix vaut pour l'étude, pas pour un type : il pré-remplit la PC, la CE ou le BC qui suit.
"""

from __future__ import annotations

from typing import Any, Final

from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core.errors import champ_refuse
from app.integrations.docs_slides import DocsSlidesClient, client_docs_slides_partage
from app.integrations.drive import DriveClient, client_drive_partage
from app.models import Etude, EtudeJson, TypeDocument
from app.schemas.etude_json import EtudeJsonV7
from app.services import audit, etudes, etudes_json, synchronisation_action, types_document
from app.services.generation.demandes import recettes_demandees
from app.services.generation.fenetre import enregistrer_fenetre
from app.services.generation.preparation import Apercu

#: `details.errors[0].type` d'un choix de recettes pour un type sans échéancier.
TYPE_RECETTES_NON_ATTENDUES: Final[str] = "recettes_non_attendues"


def _ecrire(
    db: Session,
    *,
    etude_id: int,
    recettes: bool,
    type_code: str,
    principal: Principal,
    request: Any,
) -> tuple[EtudeJson, EtudeJsonV7]:
    """Écrit le choix sur l'étude et le journalise (NFR-04) ; rend le JSON que la
    resynchronisation vient d'écrire, que l'aperçu reprend sans le relire dans HubSpot."""
    etude = etudes.obtenir(db, etude_id)
    etude.recettes_echeancier = recettes
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_RECETTES_CONFIRMATION,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={"numero": etude.numero, "type_code": type_code, "recettes": recettes},
        request=request,
    )
    db.flush()
    ligne = etudes_json.chercher(db, etude_id)
    # La resynchronisation qui précède l'a écrit : une étude resynchronisée a son JSON.
    assert ligne is not None
    return ligne, etudes_json.modele_valide(ligne)


async def enregistrer(
    db: Session,
    *,
    etude_id: int,
    type_document_id: int,
    recettes: bool,
    principal: Principal,
    hubspot_contact_id: str | None = None,
    livrable_id: str | None = None,
    signataire_contact_id: str | None = None,
    document_parent_id: int | None = None,
    drive: DriveClient | None = None,
    docs_slides: DocsSlidesClient | None = None,
    request: Any = None,
) -> Apercu:
    """Écrit le choix des lignes de recette sur l'étude, le journalise, et rend l'aperçu
    recalculé.

    Refus, tous **avant** l'écriture : `404` étude ou type, `400` type archivé, `409` type non
    générable ou sans template, `409 template_mal_forme`, `422 recettes_non_attendues` pour un
    type dont le template ne porte pas d'échéancier ; puis `502` / `409` de MET-10. L'aperçu
    qui suit a les refus de la simulation.
    """
    drive = drive or client_drive_partage()
    docs_slides = docs_slides or client_docs_slides_partage()

    async def exiger_echeancier(etude: Etude, type_document: TypeDocument) -> None:
        """Le template du type porte un échéancier — sinon `422` sur `type_document_id`. Il
        est lu avant HubSpot ; l'aperçu qui suit le reprend en cache."""
        _, _, rendus = await types_document.lire_template(
            type_document, type_contrat=etude.type_contrat, drive=drive, docs_slides=docs_slides
        )
        if not recettes_demandees(rendus):
            raise champ_refuse(
                "type_document_id",
                f"Le type « {type_document.code_affiche} » n'a pas d'échéancier.",
                type_=TYPE_RECETTES_NON_ATTENDUES,
            )

    return await enregistrer_fenetre(
        db,
        etude_id=etude_id,
        type_document_id=type_document_id,
        action=synchronisation_action.ACTION_RECETTES,
        controler=exiger_echeancier,
        ecrire=lambda type_document: _ecrire(
            db,
            etude_id=etude_id,
            recettes=recettes,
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
