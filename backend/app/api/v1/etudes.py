"""Études et JSON d'étude (ADM-05, MET-06/07/12), et les actions de la carte sur une
étude (ADM-06) : frais, taux de rétribution, correction d'incohérence, correction du contenu
(GEN-17), dossier Drive.

Routeur mince : chemin, permission, schémas, appel de service. Toute la règle vit dans
`services/etudes.py`, `services/etudes_json.py`, `services/export_json.py`,
`services/frais.py`, `services/retribution.py`, `services/alignement_hubspot.py` et
`services/generation/correction.py`.

Les routes qui attendent HubSpot restent `async` : leurs services passent leurs accès base par
`run_in_threadpool`, et la réponse — horodatages posés par la base — est construite de même.
Les autres routes sont `def`.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, status
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Gestion
from app.core.db import SessionDb
from app.core.errors import TYPE_CONFIRMATION_REQUISE, champ_refuse
from app.schemas.carte import DossierDriveCarteOut
from app.schemas.common import Paginated, SensTri
from app.schemas.etude import (
    ClientsConnus,
    ContenuCorrigeableOut,
    CorrectionContenuIn,
    CorrectionContenuOut,
    CorrectionEtudeOut,
    CorrectionTransactionIn,
    EtudeJsonEditionIn,
    EtudeJsonIn,
    EtudeJsonOut,
    EtudeListeOut,
    EtudeOut,
    IntervenantsConnus,
    SimulationEditionJsonOut,
    TransactionHubSpotIn,
    TriEtudes,
    TypeContrat,
)
from app.schemas.export import ExportEtudesJson
from app.schemas.frais import FraisIn, FraisOut
from app.schemas.retribution import FenetreRetributionOut, RetributionIn
from app.services import (
    alignement_hubspot,
    creation_etude,
    documents,
    etudes,
    etudes_json,
    export_json,
    frais,
    incoherences,
    retribution,
    suppression_etude,
)
from app.services.generation import correction as correction_generation

router = APIRouter(prefix="/etudes", tags=["etudes"])

IdEtude = Annotated[int, Path(ge=1, description="Identifiant technique de l'étude.")]


@router.get("", summary="Liste les études")
def lister_etudes(
    db: SessionDb,
    principal: Gestion,
    numero: Annotated[
        str | None, Query(max_length=32, description="Identifiant d'étude exact.")
    ] = None,
    hubspot_deal_id: Annotated[
        str | None, Query(max_length=128, description="Transaction HubSpot.")
    ] = None,
    type_contrat: Annotated[
        list[TypeContrat] | None,
        Query(description="Types de contrat à inclure (répétable) : exclut les autres."),
    ] = None,
    recherche: Annotated[
        str | None,
        Query(
            max_length=128,
            description="Saisie libre : début d'identifiant d'étude ou fragment de transaction.",
        ),
    ] = None,
    signature_du: Annotated[
        date | None, Query(description="Signée ce jour-là ou après (date HubSpot).")
    ] = None,
    signature_au: Annotated[
        date | None, Query(description="Signée ce jour-là ou avant (date HubSpot).")
    ] = None,
    fin_etude_du: Annotated[
        date | None, Query(description="Fin d'étude ce jour-là ou après (date HubSpot).")
    ] = None,
    fin_etude_au: Annotated[
        date | None, Query(description="Fin d'étude ce jour-là ou avant (date HubSpot).")
    ] = None,
    intervenant: Annotated[
        str | None,
        Query(
            max_length=128,
            description="Identifiant de contact HubSpot exact d'un intervenant "
            "(voir `GET /etudes/intervenants`).",
        ),
    ] = None,
    tri: Annotated[TriEtudes, Query(description="Colonne de tri.")] = "numero",
    sens: Annotated[SensTri, Query(description="Sens du tri.")] = "desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> Paginated[EtudeListeOut]:
    lignes, total = etudes.lister(
        db,
        numero=numero,
        hubspot_deal_id=hubspot_deal_id,
        types_contrat=type_contrat,
        recherche=recherche,
        filtres_json=etudes.FiltresJson(
            signature_du=signature_du,
            signature_au=signature_au,
            fin_etude_du=fin_etude_du,
            fin_etude_au=fin_etude_au,
            intervenant=intervenant,
        ),
        tri=tri,
        sens=sens,
        limit=limit,
        offset=offset,
    )
    ouvertes = incoherences.ouvertes_par_etude(db, [ligne.id for ligne in lignes])
    return Paginated[EtudeListeOut](
        items=[
            EtudeListeOut.model_validate(ligne).model_copy(
                update={
                    "incoherences_ouvertes": ouvertes.get(ligne.id, 0),
                    "lien_hubspot": etudes.lien_hubspot(ligne.hubspot_deal_id),
                }
            )
            for ligne in lignes
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


# Déclarées **avant** `/{etude_id}` : sans cela, « intervenants » et « export » seraient captés
# comme identifiants d'étude et ces routes ne seraient jamais atteintes.
@router.get("/intervenants", summary="Intervenants cités par les JSON d'étude")
async def lister_intervenants(db: SessionDb, principal: Gestion) -> IntervenantsConnus:
    """Options du filtre `intervenant` de la liste : identifiant de contact et nom HubSpot.

    HubSpot indisponible, la liste est servie sans les noms et le signale dans
    `sources_indisponibles` plutôt que d'échouer.
    """
    return await etudes.intervenants_connus(db)


@router.get("/export", summary="Exporte en masse les JSON d'étude (MET-12)")
def exporter_json(
    db: SessionDb,
    principal: Gestion,
    limit: Annotated[int, Query(ge=1, le=export_json.LIMITE_MAX)] = export_json.LIMITE_MAX,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExportEtudesJson:
    return export_json.exporter(db, limit=limit, offset=offset)


@router.get("/{etude_id}", summary="Détail d'une étude")
def obtenir_etude(db: SessionDb, principal: Gestion, etude_id: IdEtude) -> EtudeOut:
    return etudes.sortie(etudes.obtenir(db, etude_id))


@router.post("", status_code=status.HTTP_201_CREATED, summary="Crée l'étude d'une transaction")
async def creer_etude(
    db: SessionDb, principal: Gestion, request: Request, donnees: TransactionHubSpotIn
) -> EtudeOut:
    """Crée l'étude d'une transaction HubSpot (§5.1.1), avec sa convention cadre pour un BC.

    Nom, type de contrat et identifiant sont **lus dans HubSpot**, jamais fournis par le client.
    """
    etude = await creation_etude.creer(
        db, hubspot_deal_id=donnees.hubspot_deal_id, principal=principal, request=request
    )
    return await run_in_threadpool(etudes.sortie, etude)


@router.delete("/{etude_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Supprime une étude")
async def supprimer_etude(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    etude_id: IdEtude,
    confirmation: Annotated[
        bool, Query(description="Supprime aussi les références de ses documents.")
    ] = False,
    corbeille_drive: Annotated[
        bool, Query(description="Met aussi le dossier Drive de l'étude à la corbeille.")
    ] = False,
) -> None:
    """Supprime l'étude d'ETIC Docs : son JSON, ses analyses, ses incohérences.

    HubSpot n'est pas touché ; le dossier Drive de l'étude n'est mis à la corbeille qu'avec
    `corbeille_drive=true` (Drive indisponible : `502`, rien n'est supprimé). Une convention
    cadre qui encadre encore des bons de commande est refusée (`409`). Une étude qui référence
    des documents répond `422` sur `confirmation` (type `confirmation_requise`,
    `details.documents`) tant que `confirmation=true` n'est pas passé.
    """
    await suppression_etude.supprimer(
        db,
        etude_id=etude_id,
        confirmation=confirmation,
        corbeille_drive=corbeille_drive,
        principal=principal,
        request=request,
    )


@router.get("/{etude_id}/json", summary="JSON d'étude (ADM-05)")
def obtenir_json(db: SessionDb, principal: Gestion, etude_id: IdEtude) -> EtudeJsonOut:
    return etudes_json.sortie(etudes_json.obtenir(db, etude_id))


@router.get("/{etude_id}/clients", summary="Clients du JSON d'étude, nommés depuis HubSpot")
async def lister_clients(db: SessionDb, principal: Gestion, etude_id: IdEtude) -> ClientsConnus:
    """Les clients du JSON d'étude, avec leur nom lu dans HubSpot à l'appel, jamais stocké.

    `404` sans étude ou sans JSON d'étude, comme `/json`. HubSpot indisponible, les clients
    sont servis sans nom et `sources_indisponibles` le dit plutôt que d'échouer.
    """
    ligne = await run_in_threadpool(etudes_json.obtenir, db, etude_id)
    return await etudes.clients_connus(ligne.payload)


@router.post(
    "/{etude_id}/json/simulation",
    summary="Simule une édition du JSON d'étude, sans rien écrire (MET-17)",
)
async def simuler_edition_json(
    db: SessionDb, principal: Gestion, etude_id: IdEtude, donnees: EtudeJsonIn
) -> SimulationEditionJsonOut:
    """Ce que l'enregistrement produirait : payload recalculé et incohérences créées (ADM-05).

    À appeler **avant** la confirmation : la validation est celle de l'enregistrement, donc une
    saisie invalide est refusée ici (`json_schema_invalid`, 422) et non après confirmation.
    Aucune écriture, aucune entrée d'audit — rien n'a eu lieu.
    """
    simulation = await etudes_json.simuler_edition(
        db, etude_id=etude_id, payload=donnees.payload, updated_at_lu=donnees.updated_at_lu
    )
    return SimulationEditionJsonOut(
        payload=simulation.modele,
        incoherences_prevues=[incoherences.annonce(constat) for constat in simulation.constats],
        sources_indisponibles=simulation.sources_indisponibles,
    )


@router.put("/{etude_id}/json", summary="Enregistre une édition confirmée (ADM-05, MET-17)")
async def remplacer_json(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    etude_id: IdEtude,
    donnees: EtudeJsonEditionIn,
) -> EtudeJsonOut:
    """Valide (MET-07), recalcule (MET-06), consigne les incohérences créées et journalise.

    `confirmation: true` est exigé : sans lui, **rien n'est enregistré** et la réponse est un
    `422 validation_error` sur le champ `confirmation` (`details.errors[0].type` vaut
    `confirmation_requise`), émis avant toute lecture de HubSpot et toute écriture. Ce
    qu'annonce la confirmation vient de `POST /etudes/{id}/json/simulation`.

    `updated_at_lu` est le verrou optimiste : le `updated_at` lu par `GET /etudes/{id}/json`,
    renvoyé tel quel. Le JSON écrit depuis par une autre voie (resynchronisation, phasage,
    rétribution, autre édition) : `409 conflict`, `details.raison = json_modifie_entre_temps`,
    rien n'est écrit. Absent alors que l'étude a un JSON : `422` sur `updated_at_lu` (type
    `version_lue_requise`).

    Une correction d'un bloc dont HubSpot fait foi (`transaction`, `dates`, `personnes`) est
    remplacée par la resynchronisation qui précède toute génération (MET-10) : elle n'atteint
    jamais un document généré.
    """
    if not donnees.confirmation:
        raise champ_refuse(
            "confirmation",
            "Cette modification doit être confirmée avant d'être enregistrée.",
            type_=TYPE_CONFIRMATION_REQUISE,
        )
    ligne, modele = await etudes_json.editer(
        db,
        etude_id=etude_id,
        payload=donnees.payload,
        updated_at_lu=donnees.updated_at_lu,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(etudes_json.sortie, ligne, modele)


@router.post("/{etude_id}/resynchroniser", summary="Resynchronise avec HubSpot (MET-09)")
async def resynchroniser(
    db: SessionDb, principal: Gestion, request: Request, etude_id: IdEtude
) -> EtudeJsonOut:
    """Synchronise le bloc Personnes depuis HubSpot et met la fraîcheur à jour (ADM-05).

    Un renommage de la transaction répond `409 study_number_mismatch` sans renuméroter
    (MET-15) ; HubSpot indisponible répond `502` sans écriture partielle (NFR-06).
    """
    resynchronisation = await etudes_json.resynchroniser(
        db, etude_id=etude_id, principal=principal, journaliser=True, request=request
    )
    return await run_in_threadpool(
        etudes_json.sortie, resynchronisation.ligne, resynchronisation.modele
    )


# --- Actions de la carte, depuis l'admin (ADM-06) -------------------------------------------
#
# Mêmes services, mêmes refus et même audit que les routes de la carte (`api/v1/carte.py`) :
# seules la garde (`manage`) et la désignation de l'étude (le chemin) changent.


@router.get("/{etude_id}/dossier-drive", summary="Lien du dossier Drive de l'étude (INT-03)")
async def dossier_drive(
    db: SessionDb, principal: Gestion, etude_id: IdEtude
) -> DossierDriveCarteOut:
    """Dossier `Etudes/<identifiant> - <type>` de l'étude, **cherché, jamais créé** : `null`
    avant le premier dépôt. `502` si Drive ne répond pas."""
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    return DossierDriveCarteOut(lien=await documents.lien_dossier_etude(etude))


@router.get("/{etude_id}/corrections", summary="Corrections d'incohérence proposées (§5.1.1)")
def lister_corrections(
    db: SessionDb, principal: Gestion, etude_id: IdEtude
) -> list[CorrectionEtudeOut]:
    """Ce que la carte de chaque transaction concernée proposerait pour cette étude : l'aligner
    sur sa transaction, aligner ses montants, écrire dans HubSpot son type de contrat ou ses
    dates, ou la rattacher à une transaction qui en revendique l'identifiant. Une incohérence
    peut en avoir deux, une dans chaque sens. Chacune nomme les incohérences qu'elle lève. Lu
    dans les incohérences consignées, sans appel à HubSpot ; vide si rien n'est proposé."""
    proposees = alignement_hubspot.corrections_de_l_etude(db, etude_id)
    return [
        CorrectionEtudeOut(
            hubspot_deal_id=hubspot_deal_id,
            action=correction.action,
            libelle=correction.libelle,
            detail=correction.detail,
            incoherences_levees=list(correction.levees),
        )
        for hubspot_deal_id, correction in proposees
    ]


@router.get(
    "/{etude_id}/contenu/correction",
    summary="Phases, livrables et éléments client à corriger (GEN-17)",
)
def lire_correction_contenu(
    db: SessionDb, principal: Gestion, etude_id: IdEtude
) -> ContenuCorrigeableOut:
    """Ce que « Corriger le contenu » pré-remplit : les trois listes du JSON d'étude en vigueur
    et les intervenants entre qui répartir les JEH, comme `GET /carte/contenu` ; `null` sans
    JSON d'étude ou sans phase à corriger. Lecture en base seule."""
    etude = etudes.obtenir(db, etude_id)
    contenu = correction_generation.contenu_en_vigueur(db, etude)
    return ContenuCorrigeableOut(corrections=None if contenu is None else contenu.corrections)


@router.post(
    "/{etude_id}/contenu/correction",
    summary="Corrige les phases, les livrables et les éléments client en vigueur (GEN-17)",
)
async def corriger_contenu(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    etude_id: IdEtude,
    donnees: CorrectionContenuIn,
) -> CorrectionContenuOut:
    """La correction de la fenêtre de génération, sans document à générer, comme
    `POST /carte/contenu/correction` : les listes corrigées sont écrites dans le JSON d'étude —
    et, pour les phases, lignes et montants dans HubSpot (MET-19) —, journalisées
    (`json.correction`), puis relues avec les incohérences créées, annoncées (MET-17).

    Refus : `422` sur `confirmation`, `liste_non_corrigee` (aucune liste, ou étude sans phase),
    `nombre_de_phases`, `json_schema_invalid` ; `409 correction_incoherente` (répartition qui
    omet un intervenant, rien d'écrit) ; `502` / `409` de MET-10, un phasage incohérent seul
    excepté ; `502` si HubSpot refuse l'écriture.
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    correction = await correction_generation.enregistrer_contenu(
        db,
        etude=etude,
        corrections=donnees,
        confirmation=donnees.confirmation,
        principal=principal,
        request=request,
    )
    return CorrectionContenuOut(
        corrections=correction_generation.corrections_contenu(db, etude, correction.modele),
        incoherences_creees=[
            incoherences.annonce(constat) for constat in correction.constats_crees
        ],
    )


@router.post("/{etude_id}/corriger", summary="Applique une correction d'incohérence (§5.1.1)")
async def corriger(
    db: SessionDb,
    principal: Gestion,
    request: Request,
    etude_id: IdEtude,
    donnees: CorrectionTransactionIn,
) -> EtudeOut:
    """Recalcule les corrections proposées pour cette transaction et applique celle choisie
    (`action`), comme `POST /carte/corriger` : identifiant, type et convention cadre relus dans
    HubSpot, rattachement à la transaction désignée, ou montants, type de contrat, dates écrits
    dans HubSpot.

    `409 conflict` si cette correction n'est pas proposée pour cette étude et cette transaction
    (déjà alignée, correction devenue impossible), et les refus de la correction appliquée.
    """
    etude = await alignement_hubspot.corriger_etude(
        db,
        etude_id=etude_id,
        hubspot_deal_id=donnees.hubspot_deal_id,
        action=donnees.action,
        principal=principal,
        request=request,
    )
    return await run_in_threadpool(etudes.sortie, etude)


@router.post("/{etude_id}/frais/lecture", summary="Frais de gestion et éco-participation (HUB-11)")
async def lire_frais(
    db: SessionDb, principal: Gestion, request: Request, etude_id: IdEtude
) -> FraisOut:
    """Frais de l'étude en euros, leur règle effective (§15.39) et la base de leur calcul.

    `POST` : la lecture resynchronise (MET-10). Refus : `502` / `409` de MET-10.
    """
    modele = await frais.lire(db, etude_id=etude_id, principal=principal, request=request)
    return await run_in_threadpool(frais.frais_out, db, modele)


@router.put("/{etude_id}/frais", summary="Fixe les frais de gestion et l'éco-participation")
async def fixer_frais(
    db: SessionDb, principal: Gestion, request: Request, etude_id: IdEtude, donnees: FraisIn
) -> FraisOut:
    """Chaque frais saisi en % du montant total ou en euros devient sa règle (§15.39) ; les
    montants et les lignes de frais qu'elle donne sont écrits dans HubSpot.

    Refus : `502` / `409` de MET-10 ; `422 pourcentages_excessifs` / `prix_inconnu` ; `502` si
    HubSpot refuse l'écriture (défaite, rien d'enregistré).
    """
    modele = await frais.fixer(
        db, etude_id=etude_id, saisies=donnees.saisies(), principal=principal, request=request
    )
    return await run_in_threadpool(frais.frais_out, db, modele)


@router.post(
    "/{etude_id}/retribution/lecture", summary="Taux de rétribution des intervenants (GEN-08)"
)
async def lire_retribution(
    db: SessionDb, principal: Gestion, request: Request, etude_id: IdEtude
) -> FenetreRetributionOut:
    """Un taux par intervenant de l'étude. `POST` : la lecture resynchronise (MET-10) ; refus :
    `502` / `409` de MET-10."""
    modele = await retribution.lire(db, etude_id=etude_id, principal=principal, request=request)
    return await retribution.fenetre(db, etude_id, modele)


@router.put("/{etude_id}/retribution", summary="Confirme les taux de rétribution (GEN-08)")
async def confirmer_retribution(
    db: SessionDb, principal: Gestion, request: Request, etude_id: IdEtude, donnees: RetributionIn
) -> FenetreRetributionOut:
    """Écrit dans le JSON d'étude le taux de chaque intervenant cité.

    `confirmation: true` exigé, sinon `422 confirmation_requise` et rien d'écrit. Un taux hors
    de l'intervalle normal (paramètres) est accepté et signalé `inhabituel` ;
    `422 intervenant_hors_etude` pour un
    contact qui n'est pas intervenant de l'étude.
    """
    modele = await retribution.confirmer(
        db,
        etude_id=etude_id,
        taux=donnees.couples(),
        confirmation=donnees.confirmation,
        principal=principal,
        request=request,
    )
    return await retribution.fenetre(db, etude_id, modele)
