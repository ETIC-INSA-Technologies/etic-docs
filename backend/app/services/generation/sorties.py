"""Formes publiques de la génération : aperçu, demande, donnée manquante, avenant suggéré.

Une seule conversion par objet, partagée par l'aperçu (HUB-08, ADM-06) et par les refus de la
génération (GEN-04, GEN-06) : le refus porte exactement ce que l'aperçu annonçait.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel

from app.core import libelles
from app.schemas.corrections import (
    DemandeElementsClientOut,
    DemandeLivrablesOut,
    DemandePhasesOut,
)
from app.schemas.document import TypeAvenantOut
from app.schemas.generation import (
    ApercuGenerationOut,
    CibleGenerationOut,
    DemandeAcompteOut,
    DemandeConfirmationOut,
    DemandeIntervenantOut,
    DemandeLivrableOut,
    DemandeOut,
    DemandeRecettesOut,
    DemandeSansPhotoOut,
    DemandeSignataireOut,
    DemandeSyntheseCcOut,
    DemandeTypeClientOut,
    DocumentConcerneOut,
    DonneeManquanteOut,
    RegenerationOut,
)
from app.services import documents, incoherences
from app.services.generation.demandes import (
    Demande,
    DemandeAcompte,
    DemandeConfirmation,
    DemandeElementsClient,
    DemandeIntervenant,
    DemandeLivrable,
    DemandeLivrables,
    DemandePhases,
    DemandeRecettes,
    DemandeSansPhoto,
    DemandeSignataire,
    DemandeSyntheseCc,
    DemandeTypeClient,
)
from app.services.generation.preparation import Apercu, Regeneration
from app.services.resolution_balises import DonneeManquante, regrouper_manquantes


def donnee_manquante_out(manquante: DonneeManquante) -> DonneeManquanteOut:
    """Conversion **unique** d'une donnée manquante vers sa forme publique (GEN-04).

    L'aperçu la sert telle quelle, le refus de la génération la sert en `details` après
    `model_dump()` : une seule conversion pour les deux, parce que GEN-04 veut que le refus
    porte exactement ce que l'aperçu annonçait. Deux recopies champ par champ divergeraient au
    premier champ ajouté à la résolution.
    """
    return DonneeManquanteOut.model_validate(manquante)


def donnees_manquantes_out(manquantes: Iterable[DonneeManquante]) -> list[DonneeManquanteOut]:
    """Une liste de données manquantes à afficher — aperçu, refus, génération forcée —, les
    éléments d'une même liste réunis par champ (`regrouper_manquantes`)."""
    return [donnee_manquante_out(manquante) for manquante in regrouper_manquantes(manquantes)]


def avenant_out(regeneration: Regeneration) -> TypeAvenantOut | None:
    """Le type d'avenant suggéré, tel qu'il sort de l'API (aperçu, refus de confirmation)."""
    if regeneration.avenant is None:
        return None
    return TypeAvenantOut.model_validate(regeneration.avenant)


#: La forme publique de chaque sorte de demande : mêmes noms de champs que la dataclass, que
#: `demande_out` lit par attributs, objets imbriqués compris (phases, options, montants, avenant).
_SORTIES_DEMANDES: dict[type, type[BaseModel]] = {
    DemandeIntervenant: DemandeIntervenantOut,
    DemandeLivrable: DemandeLivrableOut,
    DemandeSignataire: DemandeSignataireOut,
    DemandeTypeClient: DemandeTypeClientOut,
    DemandeSyntheseCc: DemandeSyntheseCcOut,
    DemandeAcompte: DemandeAcompteOut,
    DemandeRecettes: DemandeRecettesOut,
    DemandePhases: DemandePhasesOut,
    DemandeLivrables: DemandeLivrablesOut,
    DemandeElementsClient: DemandeElementsClientOut,
    DemandeSansPhoto: DemandeSansPhotoOut,
    DemandeConfirmation: DemandeConfirmationOut,
}


def demande_out(demande: Demande) -> DemandeOut:
    """Une demande de la fenêtre (`demandes.py`), telle qu'elle sort de l'API — validée par
    attributs, comme `donnee_manquante_out`, plutôt que recopiée champ par champ."""
    return _SORTIES_DEMANDES[type(demande)].model_validate(demande, from_attributes=True)


def apercu_out(apercu: Apercu) -> ApercuGenerationOut:
    """L'aperçu servi aux deux surfaces (HUB-08, ADM-06) — une seule construction.

    Tout y est déjà rédigé : les demandes viennent du serveur dans l'ordre où la fenêtre les
    pose (§5.7), les données manquantes de la résolution avec leur phrase d'action (GEN-04), la
    régénération avec la sienne (GEN-06), les incohérences qui refusent la génération comme
    l'écran des incohérences les rédige (MET-10). Un taux de rétribution manquant est une donnée
    manquante ; il se règle dans la fenêtre « Rétribution » de la carte (GEN-08).

    Un aperçu arrêté à une désignation (`Apercu.preparation` nul) ne sert que ses demandes, sa
    cible et ses incohérences.
    """
    type_document = apercu.type_document
    preparation = apercu.preparation
    regeneration = None if preparation is None else preparation.regeneration
    return ApercuGenerationOut(
        etude_id=apercu.etude.id,
        cible=CibleGenerationOut(
            type_document_id=type_document.id,
            hubspot_contact_id=apercu.hubspot_contact_id,
            livrable_id=apercu.livrable_id,
            signataire_contact_id=apercu.signataire_contact_id,
            document_parent_id=apercu.document_parent_id,
        ),
        type_document_id=type_document.id,
        type_code=type_document.code,
        type_code_affiche=type_document.code_affiche,
        type_libelle=type_document.libelle,
        famille=type_document.famille,
        famille_libelle=libelles.libelle(libelles.FAMILLES_DOCUMENT, type_document.famille),
        nom_fichier=apercu.nom_fichier,
        demandes=[demande_out(demande) for demande in apercu.demandes],
        generation_possible=apercu.generation_possible,
        generation_forcable=apercu.generation_forcable,
        donnees_manquantes=[]
        if preparation is None
        else donnees_manquantes_out(preparation.donnees_manquantes),
        incoherences_ouvertes=[
            incoherences.annonce_ouverte(incoherence)
            for incoherence in apercu.incoherences_ouvertes
        ],
        regeneration=None
        if regeneration is None
        else RegenerationOut(
            document=DocumentConcerneOut(
                id=regeneration.document.id,
                nom_fichier=regeneration.document.nom_fichier,
                statut=regeneration.document.statut,  # type: ignore[arg-type]
                statut_libelle=libelles.libelle(
                    libelles.STATUTS_DOCUMENT, regeneration.document.statut
                ),
                lien_drive=documents.lien_drive(regeneration.document.drive_file_id),
            ),
            issue=regeneration.issue,  # type: ignore[arg-type]
            message=regeneration.message,
        ),
        sources_indisponibles=[]
        if preparation is None
        else list(preparation.contexte.sources_indisponibles),
    )
