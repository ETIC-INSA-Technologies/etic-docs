"""Alignement d'une étude sur sa transaction HubSpot — cahier §5.1.1.

L'identité d'une étude est lue dans HubSpot à la création, puis figée : identifiant (MET-13),
type de contrat, convention cadre d'un bon de commande, transaction rattachée. Or HubSpot est
souvent mal renseigné à ce moment-là, et corriger la transaction ouvre alors une incohérence
qu'aucune autre correction dans HubSpot ne lèverait sans le contredire. Ce module offre les deux
issues, toujours **dans le sens de HubSpot** — l'étude reprend ce que porte le CRM, rien n'est
saisi dans ETIC Docs :

- **aligner** l'étude sur sa transaction : identifiant, type de contrat et convention cadre sont
  dérivés à nouveau par `numero_etude.deriver_identifiant`, exactement comme à la création ;
- **rattacher** l'étude à une autre transaction, quand celle qui la portait ne la désigne plus
  (supprimée, fusionnée, renommée) et qu'une autre en revendique l'identifiant.

Une troisième correction va dans l'autre sens, parce que HubSpot est le seul stockage des
montants (§15.39) : **aligner les montants** reporte dans la transaction le prix et les JEH du
phasage, recalcule les frais en pourcentage et le montant (`services/montants_hubspot.py`,
§15.39). Elle n'est proposée que lorsque l'identité de l'étude concorde.

Rien n'est jamais automatique : la resynchronisation continue de refuser une étude incohérente
(MET-15), et seule une action explicite, journalisée, fait suivre l'étude.

Refus, tous avant la moindre écriture :

- nom ou type de transaction non conformes — c'est HubSpot qui est incohérent ;
- identifiant cible déjà porté par une autre étude (`study_identifier_taken`) ;
- convention cadre qui encadre des bons de commande, dont les identifiants dérivent du sien ;
- rattachement à une transaction alors que celle de l'étude la désigne toujours.

Une panne HubSpot ou Drive annule tout, comme à la création.

Seuls HubSpot et Drive sont attendus sur la boucle d'événements : chaque étape base —
SQLAlchemy est synchrone — passe par `run_in_threadpool`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import exists, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.constants import (
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_TYPE_CONTRADICTOIRE,
    TYPE_CONTRAT_BC,
    TYPE_CONTRAT_CC,
)
from app.core.db import conflit_si_doublon
from app.core.errors import (
    CODE_CONTRACT_TYPE_MISMATCH,
    CODE_STUDY_IDENTIFIER_TAKEN,
    AppError,
    conflict,
    not_found,
)
from app.integrations.drive import DriveClient, client_drive_partage
from app.integrations.hubspot import HubSpotClient
from app.models import Document, Etude, EtudeJson, Incoherence
from app.schemas.etude import ActionCorrection
from app.services import (
    audit,
    creation_etude,
    etudes,
    etudes_json,
    incoherences,
    montants_hubspot,
)
from app.services.numero_etude import IdentifiantEtude

#: Actions de correction : la carte n'en voit que le libellé, l'admin aussi la sorte (le nom de
#: son bouton) ; `POST /carte/corriger` et `POST /etudes/{id}/corriger` recalculent la correction
#: et appliquent celle-ci.
ACTION_ALIGNER: Final[ActionCorrection] = "aligner_etude"
ACTION_RATTACHER: Final[ActionCorrection] = "rattacher_etude"
#: Seule correction dans le sens inverse : ETIC Docs écrit les montants dans HubSpot, leur
#: seul stockage (`services/montants_hubspot.py`, §15.39).
ACTION_MONTANTS: Final[ActionCorrection] = "aligner_montants"


@dataclass(frozen=True, slots=True)
class Correction:
    """Correction qu'un utilisateur `eticdocs.write` peut déclencher depuis la carte, et un
    utilisateur `eticdocs.manage` depuis l'admin (ADM-06)."""

    action: ActionCorrection
    #: Texte du bouton de la carte, rédigé ici pour qu'aucun écran n'ait de règle à appliquer ;
    #: il dit ce que la correction fera, sauf quand `detail` le dit (la confirmation de l'admin
    #: affiche alors `detail`).
    libelle: str
    #: Étude que la correction fait suivre : celle de la transaction, ou, pour un rattachement,
    #: celle que l'incohérence désigne comme détentrice de l'identifiant (`None` si elle a
    #: disparu depuis).
    etude_id: int | None
    #: Incohérences ouvertes que la correction lève, dans l'ordre où elles ont été lues : la
    #: ligne de l'admin qui porte son bouton (ADM-06).
    levees: tuple[int, ...]
    #: Ce que la correction écrira, quand le libellé, court, ne le dit pas : les montants et les
    #: lignes que l'alignement des montants écrit dans HubSpot.
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class _Identite:
    numero: str
    type_contrat: str
    convention_cadre: str | None


# --- Contrôles ------------------------------------------------------------------------------


def _identite(etude: Etude) -> _Identite:
    convention = etude.convention_cadre
    return _Identite(
        etude.numero, etude.type_contrat, None if convention is None else convention.numero
    )


def _identifiant_pris(numero: str, detenteur: Etude) -> AppError:
    return AppError(
        CODE_STUDY_IDENTIFIER_TAKEN,
        f"L'identifiant {numero} est déjà celui d'une autre étude. Deux transactions ne peuvent "
        "pas désigner la même étude : corrigez le nom de l'une des deux dans HubSpot.",
        409,
        details={"numero": numero, "etude_id": detenteur.id},
    )


def _refus_bons_de_commande(etude: Etude, numero: str, type_contrat: str) -> AppError:
    numeros = [bc.numero for bc in etude.bons_de_commande]
    return AppError(
        CODE_CONTRACT_TYPE_MISMATCH,
        f"La convention cadre {etude.numero} encadre des bons de commande dans ETIC Docs "
        f"({', '.join(numeros)}), dont les identifiants dérivent du sien : elle ne peut pas "
        f"devenir « {numero} - {libelles.TYPES_CONTRAT[type_contrat]} ». Rétablissez le nom et le "
        "type de la convention cadre dans HubSpot.",
        409,
        details={
            "numero_en_base": etude.numero,
            "numero_derive": numero,
            "type_en_base": etude.type_contrat,
            "type_hubspot": type_contrat,
            "bons_de_commande": numeros,
        },
    )


def _exiger_faisable(db: Session, etude: Etude, numero: str, type_contrat: str) -> None:
    """Refus connus sans appel externe — partagés par la proposition et par l'alignement."""
    detenteur = etudes.chercher_par_numero(db, numero)
    if detenteur is not None and detenteur.id != etude.id:
        raise _identifiant_pris(numero, detenteur)
    change = numero != etude.numero or type_contrat != etude.type_contrat
    if change and etude.type_contrat == TYPE_CONTRAT_CC and etude.bons_de_commande:
        raise _refus_bons_de_commande(etude, numero, type_contrat)


# --- Proposition à la carte ---------------------------------------------------------------


def _libelle_alignement(etude: Etude, numero: str, type_contrat: str) -> str:
    libelle_type = libelles.TYPES_CONTRAT[type_contrat]
    if numero != etude.numero and type_contrat != etude.type_contrat:
        return f"Passer l'étude en {numero} ({libelle_type})"
    if numero != etude.numero:
        return f"Renuméroter l'étude en {numero}"
    return f"Passer l'étude en {libelle_type}"


def proposer_correction(
    db: Session,
    *,
    etude: Etude | None,
    ligne_json: EtudeJson | None,
    ouvertes: Sequence[Incoherence],
) -> Correction | None:
    """Correction à proposer sur la carte d'après les incohérences ouvertes, ou `None`.

    Lue dans les détails consignés à la dernière vérification : aucun appel à HubSpot. Une
    proposition n'engage rien, l'action revérifie tout ; mais un refus déjà certain (identifiant
    pris, bons de commande encadrés) n'est pas proposé. `ligne_json` : le JSON de l'étude, déjà
    lu par l'appelant, d'où se rédige l'alignement des montants.
    """
    par_nature = {inc.nature: inc for inc in ouvertes if inc.levee_at is None}

    if etude is None:
        doublon = par_nature.get(INCOHERENCE_IDENTIFIANT_EN_DOUBLE)
        details = (doublon.details or {}) if doublon is not None else {}
        if doublon is None or details.get("detenteur_revendique") is not False:
            return None
        return Correction(
            ACTION_RATTACHER,
            f"Rattacher l'étude {details.get('numero')} à cette transaction",
            doublon.etude_id,
            (doublon.id,),
        )

    divergence = par_nature.get(INCOHERENCE_NUMERO_DIVERGENT)
    contradiction = par_nature.get(INCOHERENCE_TYPE_CONTRADICTOIRE)
    identite = [inc for inc in (divergence, contradiction) if inc is not None]
    constats = [inc.details or {} for inc in identite]
    if not constats:
        # L'identité concorde : reste, le cas échéant, à reporter les montants dans HubSpot.
        reparees = montants_hubspot.incoherences_reparees(ouvertes)
        detail = montants_hubspot.detail_alignement(db, ligne_json, reparees)
        if detail is None:
            return None
        return Correction(
            ACTION_MONTANTS,
            libelles.BOUTON_ECRIRE_HUBSPOT,
            etude.id,
            tuple(i.id for i in reparees),
            detail,
        )
    # `raison` : le nom ou le type ne dérivent aucun identifiant — c'est HubSpot qui est faux.
    if any(details.get("raison") for details in constats):
        return None
    numero = str((divergence.details or {}).get("numero_derive") or "") if divergence else ""
    numero = numero or etude.numero
    type_contrat = (
        str((contradiction.details or {}).get("type_hubspot"))
        if contradiction
        else etude.type_contrat
    )
    if type_contrat not in libelles.TYPES_CONTRAT:
        return None
    try:
        _exiger_faisable(db, etude, numero, type_contrat)
    except AppError:
        return None
    return Correction(
        ACTION_ALIGNER,
        _libelle_alignement(etude, numero, type_contrat),
        etude.id,
        tuple(inc.id for inc in identite),
    )


def correction_proposee(db: Session, hubspot_deal_id: str) -> Correction | None:
    """Correction que le serveur propose pour cette transaction, recalculée à l'instant sur les
    incohérences consignées — celle que `POST /carte/corriger` applique."""
    etude = etudes.chercher_par_deal(db, hubspot_deal_id)
    return proposer_correction(
        db,
        etude=etude,
        ligne_json=None if etude is None else etudes_json.chercher(db, etude.id),
        ouvertes=incoherences.ouvertes_pour_transaction(db, hubspot_deal_id),
    )


def corrections_de_l_etude(db: Session, etude_id: int) -> dict[str, Correction]:
    """Corrections qui font suivre cette étude, par transaction : celles que la carte de chaque
    transaction proposerait (ADM-06).

    Deux sortes de transactions : celle de l'étude (aligner l'étude, aligner les montants), et
    chacune de celles, sans étude, qui revendiquent son identifiant (rattacher l'étude). Une
    correction d'une transaction qui ferait suivre une autre étude n'est pas rendue.
    """
    etude = etudes.obtenir(db, etude_id)
    revendiquantes = db.scalars(
        select(Incoherence.hubspot_deal_id)
        .where(Incoherence.etude_id == etude.id)
        .where(Incoherence.nature == INCOHERENCE_IDENTIFIANT_EN_DOUBLE)
        .where(Incoherence.levee_at.is_(None))
        .where(Incoherence.hubspot_deal_id != etude.hubspot_deal_id)
        .order_by(Incoherence.detectee_at, Incoherence.id)
    ).all()
    proposees: dict[str, Correction] = {}
    for hubspot_deal_id in (etude.hubspot_deal_id, *revendiquantes):
        correction = correction_proposee(db, hubspot_deal_id)
        if correction is not None and correction.etude_id == etude.id:
            proposees[hubspot_deal_id] = correction
    return proposees


# --- Écriture -----------------------------------------------------------------------------


async def _appliquer_identite(
    db: Session,
    client: HubSpotClient,
    *,
    etude: Etude,
    objet: dict[str, Any],
    principal: Principal,
    request: Any,
) -> _Identite | None:
    """Donne à l'étude l'identité que dérive sa transaction ; rend l'ancienne, ou `None`.

    `None` : l'étude concorde déjà, rien n'est écrit. Sinon l'étude est resynchronisée — son JSON
    reprend la nouvelle identité et les incohérences levées le sont ici.
    """
    identifiant = etudes.identifiant_transaction(objet)
    avant = await run_in_threadpool(_preparer_identite, db, etude, identifiant)
    if avant is None:
        return None

    convention = (
        await creation_etude.convention_cadre(
            db, client, identifiant=identifiant, principal=principal, request=request
        )
        if identifiant.est_bc
        else None
    )
    await run_in_threadpool(_ecrire_identite, db, etude, identifiant, convention)

    await etudes_json.resynchroniser(
        db,
        etude_id=etude.id,
        principal=principal,
        hubspot=client,
        transaction=objet,
        request=request,
    )
    return avant


def _preparer_identite(
    db: Session, etude: Etude, identifiant: IdentifiantEtude
) -> _Identite | None:
    """Identité actuelle de l'étude, ou `None` si elle concorde déjà ; lève les refus connus.

    Une étude qui porte encore l'identifiant de la convention cadre qu'elle doit rejoindre — et
    qu'il faut peut-être créer — le libère d'abord.
    """
    avant = _identite(etude)
    if identifiant.numero == etude.numero and identifiant.type_contrat == etude.type_contrat:
        return None
    _exiger_faisable(db, etude, identifiant.numero, identifiant.type_contrat)
    if identifiant.est_bc and etude.numero == identifiant.numero_convention:
        # Une référence à elle-même satisfait transitoirement « un BC a sa convention cadre » ;
        # elle est remplacée par `_ecrire_identite`, dans la même transaction.
        etude.numero = identifiant.numero
        etude.type_contrat = TYPE_CONTRAT_BC
        etude.convention_cadre_id = etude.id
        db.flush()
    return avant


def _ecrire_identite(
    db: Session, etude: Etude, identifiant: IdentifiantEtude, convention: Etude | None
) -> None:
    etude.numero = identifiant.numero
    etude.type_contrat = identifiant.type_contrat
    etude.titre = identifiant.titre
    # Par la relation, pas par la clé : `_identite` relit la convention cadre par elle.
    etude.convention_cadre = convention
    with conflit_si_doublon(
        "Cet identifiant vient d'être attribué à une autre étude.", numero=identifiant.numero
    ):
        db.flush()


async def _suivre_sur_drive(
    db: Session, drive: DriveClient | None, *, etude: Etude, avant: _Identite
) -> str | None:
    """Renomme le dossier Drive de l'étude. Sans document, il n'existe pas : Drive n'est pas
    sollicité, et l'alignement ne dépend pas de sa disponibilité.

    Par le client **partagé** (`client_drive_partage`), celui des imports : c'est son cache de
    dossiers que le renommage doit mettre à jour. Renommé par un client à part, le dossier
    resterait connu de ce cache sous son ancien nom, et une nouvelle étude reprenant
    l'identifiant libéré verserait ses documents dans le dossier d'une autre."""
    if not await run_in_threadpool(
        db.scalar, select(exists().where(Document.etude_id == etude.id))
    ):
        return None
    return await (drive or client_drive_partage()).renommer_dossier_etude(
        ancien_numero=avant.numero,
        ancien_type=avant.type_contrat,
        nouveau_numero=etude.numero,
        nouveau_type=etude.type_contrat,
    )


def _journaliser_alignement(
    db: Session,
    principal: Principal,
    *,
    etude: Etude,
    avant: _Identite,
    dossier_id: str | None,
    request: Any,
) -> None:
    apres = _identite(etude)
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_ETUDE_ALIGNEMENT_HUBSPOT,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "hubspot_deal_id": etude.hubspot_deal_id,
            "ancien_numero": avant.numero,
            "nouveau_numero": apres.numero,
            "ancien_type": avant.type_contrat,
            "nouveau_type": apres.type_contrat,
            "ancienne_convention_cadre": avant.convention_cadre,
            "nouvelle_convention_cadre": apres.convention_cadre,
            "dossier_drive_renomme": dossier_id,
        },
        request=request,
    )


async def aligner_etude(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    drive: DriveClient | None = None,
    request: Any = None,
) -> Etude:
    """Aligne identifiant, type de contrat et convention cadre de l'étude sur sa transaction.

    Idempotent : une étude qui concorde déjà n'est pas réécrite, seules ses incohérences restées
    ouvertes sont levées — un double clic ne produit ni erreur ni seconde entrée d'audit.
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)

    client = hubspot or HubSpotClient()
    objet = await etudes.lire_transaction(client, etude.hubspot_deal_id)
    # Avant toute écriture : une survivante de fusion n'est pas la transaction de l'étude, et
    # s'aligner sur son nom renuméroterait l'étude d'après une autre.
    fusion = etudes.constat_transaction_introuvable(etude, objet)
    if fusion is not None:
        raise etudes.transaction_fusionnee(etude, fusion)
    avant = await _appliquer_identite(
        db, client, etude=etude, objet=objet, principal=principal, request=request
    )
    if avant is None:
        await run_in_threadpool(
            incoherences.synchroniser,
            db,
            hubspot_deal_id=etude.hubspot_deal_id,
            natures_verifiees=incoherences.NATURES_ETUDE_EXISTANTE,
            constats=etudes.constats_etude(etude, objet),
            request=request,
        )
        return etude

    dossier_id = await _suivre_sur_drive(db, drive, etude=etude, avant=avant)
    await run_in_threadpool(
        _journaliser_alignement,
        db,
        principal,
        etude=etude,
        avant=avant,
        dossier_id=dossier_id,
        request=request,
    )
    return etude


async def rattacher_etude(
    db: Session,
    *,
    hubspot_deal_id: str,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    drive: DriveClient | None = None,
    request: Any = None,
    etude_attendue: int | None = None,
) -> Etude:
    """Rattache à cette transaction l'étude dont elle dérive l'identifiant.

    Permis seulement si la transaction qui porte l'étude **ne la désigne plus** : supprimée,
    fusionnée ou renommée dans HubSpot. Si elle la désigne toujours, deux transactions se
    disputent l'étude et c'est à HubSpot de trancher. Le type de contrat suit la nouvelle
    transaction s'il diffère (CE ↔ CC — l'identifiant, lui, est le même par construction).

    `etude_attendue` : l'étude que l'appelant entend rattacher (l'admin, qui agit depuis elle).
    Une transaction renommée depuis la proposition, qui dériverait l'identifiant d'une autre,
    est alors refusée (`conflict`) avant toute écriture.
    """
    existante = await run_in_threadpool(etudes.chercher_par_deal, db, hubspot_deal_id)
    if existante is not None:
        raise creation_etude.deja_creee(existante)

    client = hubspot or HubSpotClient()
    objet = await etudes.lire_transaction(client, hubspot_deal_id)
    identifiant = etudes.identifiant_transaction(objet)
    etude = await run_in_threadpool(etudes.chercher_par_numero, db, identifiant.numero)
    if etude is None:
        raise not_found(
            f"Aucune étude ne porte l'identifiant {identifiant.numero} : créez-la depuis la "
            "carte de cette transaction.",
            numero=identifiant.numero,
        )
    if etude_attendue is not None and etude.id != etude_attendue:
        raise conflict(
            f"Cette transaction désigne désormais l'étude {etude.numero}, pas celle à rattacher. "
            "Rechargez l'étude pour voir les corrections proposées.",
            hubspot_deal_id=hubspot_deal_id,
            etude_id=etude_attendue,
        )
    if await etudes.transaction_revendique(client, etude):
        raise AppError(
            CODE_STUDY_IDENTIFIER_TAKEN,
            f"L'étude {etude.numero} est rattachée à une autre transaction HubSpot, qui la "
            "désigne toujours. Si cette autre transaction fait doublon, supprimez-la ou "
            "fusionnez-la dans HubSpot, puis rattachez l'étude ici.",
            409,
            details={"numero": etude.numero, "etude_id": etude.id},
        )

    await run_in_threadpool(
        _rattacher, db, etude, hubspot_deal_id=hubspot_deal_id, principal=principal, request=request
    )

    avant = await _appliquer_identite(
        db, client, etude=etude, objet=objet, principal=principal, request=request
    )
    if avant is None:
        await etudes_json.resynchroniser(
            db,
            etude_id=etude.id,
            principal=principal,
            hubspot=client,
            transaction=objet,
            request=request,
        )
        return etude

    dossier_id = await _suivre_sur_drive(db, drive, etude=etude, avant=avant)
    await run_in_threadpool(
        _journaliser_alignement,
        db,
        principal,
        etude=etude,
        avant=avant,
        dossier_id=dossier_id,
        request=request,
    )
    return etude


def _rattacher(
    db: Session, etude: Etude, *, hubspot_deal_id: str, principal: Principal, request: Any
) -> None:
    """Porte l'étude sur la transaction, lève les incohérences résolues et journalise."""
    ancienne_transaction = etude.hubspot_deal_id
    etude.hubspot_deal_id = hubspot_deal_id
    with conflit_si_doublon(
        "Cette transaction vient d'être rattachée à une étude.",
        hubspot_deal_id=hubspot_deal_id,
    ):
        db.flush()
    # Les écarts de l'ancienne transaction ne concernent plus aucune étude, et le doublon
    # de celle-ci est résolu.
    incoherences.synchroniser(
        db,
        hubspot_deal_id=ancienne_transaction,
        natures_verifiees=incoherences.NATURES_ETUDE_EXISTANTE,
        constats=[],
        request=request,
    )
    incoherences.synchroniser(
        db,
        hubspot_deal_id=hubspot_deal_id,
        natures_verifiees=incoherences.NATURES_SANS_ETUDE,
        constats=[],
        request=request,
    )
    audit.enregistrer_membre(
        db,
        principal,
        action=audit.ACTION_ETUDE_RATTACHEMENT,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={
            "numero": etude.numero,
            "ancienne_transaction": ancienne_transaction,
            "nouvelle_transaction": hubspot_deal_id,
        },
        request=request,
    )


# --- Correction proposée, appliquée depuis la carte ou l'admin -----------------------------


async def appliquer(
    db: Session,
    *,
    hubspot_deal_id: str,
    correction: Correction,
    principal: Principal,
    request: Any = None,
    etude_attendue: int | None = None,
) -> None:
    """Applique une correction proposée pour cette transaction (`correction_proposee`).

    `etude_attendue` : seul un rattachement en dépend — l'étude rattachée est celle que dérive
    la transaction **relue**, et une autre que celle-ci est alors refusée (`rattacher_etude`).
    """
    if correction.action == ACTION_RATTACHER:
        await rattacher_etude(
            db,
            hubspot_deal_id=hubspot_deal_id,
            principal=principal,
            request=request,
            etude_attendue=etude_attendue,
        )
        return
    # Aligner l'étude ou ses montants : la proposition en désigne toujours une.
    assert correction.etude_id is not None
    if correction.action == ACTION_ALIGNER:
        await aligner_etude(db, etude_id=correction.etude_id, principal=principal, request=request)
    else:
        await montants_hubspot.aligner(
            db, etude_id=correction.etude_id, principal=principal, request=request
        )


async def corriger_etude(
    db: Session,
    *,
    etude_id: int,
    hubspot_deal_id: str,
    principal: Principal,
    request: Any = None,
) -> Etude:
    """Applique depuis l'admin la correction que la carte de `hubspot_deal_id` proposerait, si
    elle fait suivre cette étude ; sinon `conflict`, rien d'écrit.

    Même recalcul et mêmes services que `POST /carte/corriger` : seule la désignation change,
    l'étude dans le chemin plutôt que la transaction affichée.
    """

    def _lire() -> tuple[Etude, Correction | None]:
        return etudes.obtenir(db, etude_id), correction_proposee(db, hubspot_deal_id)

    etude, correction = await run_in_threadpool(_lire)
    if correction is None or correction.etude_id != etude_id:
        raise conflict(
            "Aucune correction n'est proposée pour cette étude et cette transaction : l'étude "
            "concorde déjà avec elle, ou la correction n'est plus possible.",
            etude_id=etude_id,
            hubspot_deal_id=hubspot_deal_id,
        )
    await appliquer(
        db,
        hubspot_deal_id=hubspot_deal_id,
        correction=correction,
        principal=principal,
        request=request,
        etude_attendue=etude_id,
    )
    # Même objet que celui que la correction a modifié (carte d'identité de la session).
    return etude
