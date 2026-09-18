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

Rien n'est jamais automatique : la resynchronisation continue de refuser une étude incohérente
(MET-15), et seule une action explicite, journalisée, fait suivre l'étude.

Refus, tous avant la moindre écriture :

- nom ou type de transaction non conformes — c'est HubSpot qui est incohérent ;
- identifiant cible déjà porté par une autre étude (`study_identifier_taken`) ;
- convention cadre qui encadre des bons de commande, dont les identifiants dérivent du sien ;
- rattachement à une transaction alors que celle de l'étude la désigne toujours.

Une panne HubSpot ou Drive annule tout, comme à la création.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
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
    not_found,
)
from app.integrations.drive import DriveClient, client_drive_partage
from app.integrations.hubspot import HubSpotClient
from app.models import Document, Etude, Incoherence
from app.services import audit, creation_etude, etudes, etudes_json, incoherences
from app.services.numero_etude import (
    LIBELLES_TYPE_CONTRAT,
    PROPRIETE_TYPE_CONTRAT,
    IdentifiantEtude,
    deriver_identifiant,
)

#: Actions proposées à la carte (`CarteContexteOut.correction`).
ACTION_ALIGNER: Final[str] = "aligner_etude"
ACTION_RATTACHER: Final[str] = "rattacher_etude"


@dataclass(frozen=True, slots=True)
class Correction:
    """Correction qu'un utilisateur `eticdocs.write` peut déclencher depuis la carte."""

    action: str
    #: Texte du bouton, rédigé ici pour que la carte n'ait aucune règle à appliquer.
    libelle: str


@dataclass(frozen=True, slots=True)
class _Identite:
    numero: str
    type_contrat: str
    convention_cadre: str | None


# --- Contrôles ------------------------------------------------------------------------------


def _identite(db: Session, etude: Etude) -> _Identite:
    convention = db.get(Etude, etude.convention_cadre_id) if etude.convention_cadre_id else None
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
        f"devenir « {numero} - {LIBELLES_TYPE_CONTRAT[type_contrat]} ». Rétablissez le nom et le "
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
    libelle_type = LIBELLES_TYPE_CONTRAT[type_contrat]
    if numero != etude.numero and type_contrat != etude.type_contrat:
        return f"Passer l'étude en {numero} ({libelle_type})"
    if numero != etude.numero:
        return f"Renuméroter l'étude en {numero}"
    return f"Passer l'étude en {libelle_type}"


def proposer_correction(
    db: Session, *, etude: Etude | None, ouvertes: Sequence[Incoherence]
) -> Correction | None:
    """Correction à proposer sur la carte d'après les incohérences ouvertes, ou `None`.

    Lue dans les détails consignés à la dernière vérification : aucun appel à HubSpot. Une
    proposition n'engage rien, l'action revérifie tout ; mais un refus déjà certain (identifiant
    pris, bons de commande encadrés) n'est pas proposé.
    """
    par_nature = {inc.nature: inc for inc in ouvertes if inc.levee_at is None}

    if etude is None:
        doublon = par_nature.get(INCOHERENCE_IDENTIFIANT_EN_DOUBLE)
        details = (doublon.details or {}) if doublon is not None else {}
        if doublon is None or details.get("detenteur_revendique") is not False:
            return None
        return Correction(
            ACTION_RATTACHER, f"Rattacher l'étude {details.get('numero')} à cette transaction"
        )

    divergence = par_nature.get(INCOHERENCE_NUMERO_DIVERGENT)
    contradiction = par_nature.get(INCOHERENCE_TYPE_CONTRADICTOIRE)
    constats = [inc.details or {} for inc in (divergence, contradiction) if inc is not None]
    # `raison` : le nom ou le type ne dérivent aucun identifiant — c'est HubSpot qui est faux.
    if not constats or any(details.get("raison") for details in constats):
        return None
    numero = str((divergence.details or {}).get("numero_derive") or "") if divergence else ""
    numero = numero or etude.numero
    type_contrat = (
        str((contradiction.details or {}).get("type_hubspot"))
        if contradiction
        else etude.type_contrat
    )
    if type_contrat not in LIBELLES_TYPE_CONTRAT:
        return None
    try:
        _exiger_faisable(db, etude, numero, type_contrat)
    except AppError:
        return None
    return Correction(ACTION_ALIGNER, _libelle_alignement(etude, numero, type_contrat))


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
    proprietes = etudes.proprietes_transaction(objet)
    identifiant: IdentifiantEtude = deriver_identifiant(
        proprietes.get("dealname"), proprietes.get(PROPRIETE_TYPE_CONTRAT)
    )
    avant = _identite(db, etude)
    if identifiant.numero == etude.numero and identifiant.type_contrat == etude.type_contrat:
        return None
    _exiger_faisable(db, etude, identifiant.numero, identifiant.type_contrat)

    convention_id: int | None = None
    if identifiant.est_bc:
        if etude.numero == identifiant.numero_convention:
            # L'étude porte encore l'identifiant de la convention cadre qu'il faut peut-être
            # créer : elle le libère d'abord. Une référence à elle-même satisfait
            # transitoirement « un BC a sa convention cadre » ; elle est remplacée ci-dessous,
            # dans la même transaction.
            etude.numero = identifiant.numero
            etude.type_contrat = TYPE_CONTRAT_BC
            etude.convention_cadre_id = etude.id
            db.flush()
        convention = await creation_etude.convention_cadre(
            db, client, identifiant=identifiant, principal=principal, request=request
        )
        convention_id = convention.id

    etude.numero = identifiant.numero
    etude.type_contrat = identifiant.type_contrat
    etude.titre = identifiant.titre
    etude.convention_cadre_id = convention_id
    with conflit_si_doublon(
        "Cet identifiant vient d'être attribué à une autre étude.", numero=identifiant.numero
    ):
        db.flush()

    await etudes_json.resynchroniser(
        db,
        etude_id=etude.id,
        principal=principal,
        hubspot=client,
        transaction=objet,
        request=request,
    )
    return avant


async def _suivre_sur_drive(
    db: Session, drive: DriveClient | None, *, etude: Etude, avant: _Identite
) -> str | None:
    """Renomme le dossier Drive de l'étude. Sans document, il n'existe pas : Drive n'est pas
    sollicité, et l'alignement ne dépend pas de sa disponibilité.

    Par le client **partagé** (`client_drive_partage`), celui des imports : c'est son cache de
    dossiers que le renommage doit mettre à jour. Renommé par un client à part, le dossier
    resterait connu de ce cache sous son ancien nom, et une nouvelle étude reprenant
    l'identifiant libéré verserait ses documents dans le dossier d'une autre."""
    nb_documents = db.scalar(
        select(func.count()).select_from(Document).where(Document.etude_id == etude.id)
    )
    if not nb_documents:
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
    apres = _identite(db, etude)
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
    etude = etudes.obtenir(db, etude_id)

    client = hubspot or HubSpotClient()
    try:
        objet = await etudes.lire_transaction(client, etude.hubspot_deal_id)
        avant = await _appliquer_identite(
            db, client, etude=etude, objet=objet, principal=principal, request=request
        )
        if avant is None:
            incoherences.synchroniser(
                db,
                hubspot_deal_id=etude.hubspot_deal_id,
                natures_verifiees=incoherences.NATURES_ETUDE_EXISTANTE,
                constats=etudes.constats_etude(etude, objet),
                request=request,
            )
            return etude
    finally:
        if hubspot is None:
            await client.aclose()

    dossier_id = await _suivre_sur_drive(db, drive, etude=etude, avant=avant)
    _journaliser_alignement(
        db, principal, etude=etude, avant=avant, dossier_id=dossier_id, request=request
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
) -> Etude:
    """Rattache à cette transaction l'étude dont elle dérive l'identifiant.

    Permis seulement si la transaction qui porte l'étude **ne la désigne plus** : supprimée,
    fusionnée ou renommée dans HubSpot. Si elle la désigne toujours, deux transactions se
    disputent l'étude et c'est à HubSpot de trancher. Le type de contrat suit la nouvelle
    transaction s'il diffère (CE ↔ CC — l'identifiant, lui, est le même par construction).
    """
    existante = etudes.chercher_par_deal(db, hubspot_deal_id)
    if existante is not None:
        raise creation_etude.deja_creee(existante)

    client = hubspot or HubSpotClient()
    try:
        objet = await etudes.lire_transaction(client, hubspot_deal_id)
        proprietes = etudes.proprietes_transaction(objet)
        identifiant = deriver_identifiant(
            proprietes.get("dealname"), proprietes.get(PROPRIETE_TYPE_CONTRAT)
        )
        etude = etudes.chercher_par_numero(db, identifiant.numero)
        if etude is None:
            raise not_found(
                f"Aucune étude ne porte l'identifiant {identifiant.numero} : créez-la depuis la "
                "carte de cette transaction.",
                numero=identifiant.numero,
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
    finally:
        if hubspot is None:
            await client.aclose()

    if avant is not None:
        dossier_id = await _suivre_sur_drive(db, drive, etude=etude, avant=avant)
        _journaliser_alignement(
            db, principal, etude=etude, avant=avant, dossier_id=dossier_id, request=request
        )
    return etude
