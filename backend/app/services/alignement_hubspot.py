"""Alignement d'une étude sur sa transaction HubSpot — cahier §5.1.1.

L'identité d'une étude est lue dans HubSpot à la création, puis figée : identifiant (MET-13),
type de contrat, convention cadre d'un bon de commande, transaction rattachée. Or HubSpot est
souvent mal renseigné à ce moment-là, et corriger la transaction ouvre alors une incohérence
qu'aucune autre correction dans HubSpot ne lèverait sans le contredire. Ce module offre deux
issues **dans le sens de HubSpot** — l'étude reprend ce que porte le CRM, rien n'est saisi dans
ETIC Docs :

- **aligner** l'étude sur sa transaction : identifiant, type de contrat et convention cadre sont
  dérivés à nouveau par `numero_etude.deriver_identifiant`, exactement comme à la création ;
- **rattacher** l'étude à une autre transaction, quand celle qui la portait ne la désigne plus
  (supprimée, fusionnée, renommée) et qu'une autre en revendique l'identifiant.

D'autres corrections vont dans l'autre sens, quand c'est HubSpot qui se trompe — l'utilisateur
choisit, une même incohérence pouvant proposer les deux sens :

- **aligner les montants** reporte dans la transaction le prix et les JEH du phasage, recalcule
  les frais en pourcentage et le montant (`services/montants_hubspot.py`, §15.39) ; proposée
  seulement lorsque l'identité de l'étude concorde ;
- **écrire le type** de contrat de l'étude dans la transaction, quand le nom de celle-ci, avec
  ce type, dérive l'identifiant de l'étude (`redaction_incoherences.type_ecrivable`) ;
- **écrire les dates** et la garantie corrigées dans le JSON d'étude (MET-17), au lieu que la
  resynchronisation les y rétablisse depuis HubSpot.

L'identifiant, lui, ne s'écrit jamais dans HubSpot : il en est dérivé (MET-13).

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

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy import exists, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.constants import (
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_JSON_DIVERGENT,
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
from app.integrations.base import IntegrationError, traduire_en_app_error
from app.integrations.drive import DriveClient, client_drive_partage
from app.integrations.hubspot import PROPRIETE_TYPE_CONTRAT, HubSpotClient
from app.models import Document, Etude, EtudeJson, Incoherence
from app.schemas.etude import ActionCorrection
from app.schemas.etude_json import EtudeJsonV7
from app.services import (
    audit,
    coherence_json,
    creation_etude,
    etudes,
    etudes_json,
    incoherences,
    montants_hubspot,
    redaction_incoherences,
)
from app.services.numero_etude import IdentifiantEtude

#: Actions de correction : la carte et l'admin en reçoivent la liste, chacune avec son libellé ;
#: `POST /carte/corriger` et `POST /etudes/{id}/corriger` recalculent les corrections et
#: appliquent celle que l'utilisateur a choisie.
ACTION_ALIGNER: Final[ActionCorrection] = "aligner_etude"
ACTION_RATTACHER: Final[ActionCorrection] = "rattacher_etude"
#: Les corrections dans l'autre sens, quand c'est HubSpot qui se trompe : ETIC Docs y écrit les
#: montants, leur seul stockage (`services/montants_hubspot.py`, §15.39), le type de contrat de
#: l'étude, ou les dates et la garantie corrigées dans le JSON d'étude.
ACTION_MONTANTS: Final[ActionCorrection] = "aligner_montants"
ACTION_ECRIRE_TYPE: Final[ActionCorrection] = "ecrire_type_hubspot"
ACTION_ECRIRE_DATES: Final[ActionCorrection] = "ecrire_dates_hubspot"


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


def proposer_corrections(
    db: Session,
    *,
    etude: Etude | None,
    ligne_json: EtudeJson | None,
    ouvertes: Sequence[Incoherence],
) -> list[Correction]:
    """Corrections à proposer sur la carte d'après les incohérences ouvertes — vide s'il n'y
    en a aucune. Une même incohérence peut en avoir deux, une dans chaque sens : l'étude suit
    HubSpot, ou HubSpot reçoit ce que porte l'étude ; l'utilisateur choisit.

    Lue dans les détails consignés à la dernière vérification : aucun appel à HubSpot. Une
    proposition n'engage rien, l'action revérifie tout ; mais un refus déjà certain (identifiant
    pris, bons de commande encadrés) n'est pas proposé. `ligne_json` : le JSON de l'étude, déjà
    lu par l'appelant, d'où se rédigent l'alignement des montants et l'écriture des dates.
    """
    par_nature = {inc.nature: inc for inc in ouvertes if inc.levee_at is None}

    if etude is None:
        doublon = par_nature.get(INCOHERENCE_IDENTIFIANT_EN_DOUBLE)
        details = (doublon.details or {}) if doublon is not None else {}
        if doublon is None or details.get("detenteur_revendique") is not False:
            return []
        return [
            Correction(
                ACTION_RATTACHER,
                f"Rattacher l'étude {details.get('numero')} à cette transaction",
                doublon.etude_id,
                (doublon.id,),
            )
        ]

    divergence = par_nature.get(INCOHERENCE_NUMERO_DIVERGENT)
    contradiction = par_nature.get(INCOHERENCE_TYPE_CONTRADICTOIRE)
    proposees: list[Correction] = []
    if divergence is None and contradiction is None:
        # L'identité concorde : reste, le cas échéant, à reporter les montants dans HubSpot.
        reparees = montants_hubspot.incoherences_reparees(ouvertes)
        detail = montants_hubspot.detail_alignement(db, ligne_json, reparees)
        if detail is not None:
            proposees.append(
                Correction(
                    ACTION_MONTANTS,
                    libelles.BOUTON_ECRIRE_HUBSPOT,
                    etude.id,
                    tuple(i.id for i in reparees),
                    detail,
                )
            )
    else:
        alignement = _proposer_alignement(db, etude, divergence, contradiction)
        if alignement is not None:
            proposees.append(alignement)
        if contradiction is not None:
            type_hubspot = _proposer_type_hubspot(etude, contradiction, divergence)
            if type_hubspot is not None:
                proposees.append(type_hubspot)
    if divergence is None and contradiction is None:
        # Comme les montants : l'écriture est suivie d'une resynchronisation, qu'une identité
        # incohérente refuserait (MET-15) — après que HubSpot a été écrit.
        divergente = par_nature.get(INCOHERENCE_JSON_DIVERGENT)
        dates = _proposer_dates_hubspot(etude, ligne_json, divergente)
        if dates is not None:
            proposees.append(dates)
    return proposees


def _proposer_alignement(
    db: Session,
    etude: Etude,
    divergence: Incoherence | None,
    contradiction: Incoherence | None,
) -> Correction | None:
    """L'étude reprend l'identité que dérive sa transaction, si c'est possible."""
    identite = [inc for inc in (divergence, contradiction) if inc is not None]
    constats = [inc.details or {} for inc in identite]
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


def type_ecrivable(etude: Etude, dealname: object) -> bool:
    """Vrai si écrire dans HubSpot le type de contrat de l'étude la ferait concorder, avec ce
    nom de transaction (`redaction_incoherences.type_ecrivable`, que la consigne suit aussi)."""
    return redaction_incoherences.type_ecrivable(
        {"dealname": dealname, "type_en_base": etude.type_contrat, "numero_en_base": etude.numero}
    )


def _proposer_type_hubspot(
    etude: Etude,
    contradiction: Incoherence,
    divergence: Incoherence | None,
) -> Correction | None:
    """HubSpot reçoit le type de contrat de l'étude, quand c'est lui qui se trompe : seulement
    si l'identifiant concorde alors (`type_ecrivable`), lu dans le nom consigné."""
    details = contradiction.details or {}
    if not redaction_incoherences.type_ecrivable(details):
        return None
    levees = [contradiction.id]
    if divergence is not None:
        # Un type inconnu de HubSpot empêche toute dérivation et ouvre les deux natures :
        # le type écrit, l'identifiant concorde de nouveau.
        levees.append(divergence.id)
    libelle_type = libelles.TYPES_CONTRAT[etude.type_contrat]
    avant = _libelle_type_hubspot(details.get("type_hubspot"))
    return Correction(
        ACTION_ECRIRE_TYPE,
        libelles.BOUTON_ECRIRE_HUBSPOT,
        etude.id,
        tuple(levees),
        f"{libelles.DETAIL_ECRIRE_HUBSPOT} : type de contrat {avant} → {libelle_type}.",
    )


def _libelle_type_hubspot(brut: object) -> str:
    if isinstance(brut, str) and brut in libelles.TYPES_CONTRAT:
        return libelles.TYPES_CONTRAT[brut]
    return f"« {brut} »" if brut else "non renseigné"


#: Champs du JSON d'étude qu'ETIC Docs peut écrire dans HubSpot quand ils en divergent, et leur
#: propriété : les dates et la garantie. Les montants et les JEH n'y sont pas — ils se déduisent
#: des phases, et l'alignement des montants les écrit (§15.39).
#: Mêmes chemins que `redaction_incoherences.CHEMINS_ECRIVABLES`, que la consigne cite (un test
#: le vérifie : la rédaction ne peut importer ni ce module ni `coherence_json`).
CHAMPS_ECRIVABLES: Final[Mapping[str, str]] = {
    **{f"dates.{champ}": propriete for champ, propriete in coherence_json.PROPRIETES_DATES.items()},
    f"transaction.{coherence_json.CHAMP_GARANTIE}": coherence_json.PROPRIETE_GARANTIE,
}


def proprietes_ecrivables(
    modele: EtudeJsonV7, divergente: Incoherence | None
) -> dict[str, float | str]:
    """Ce que l'écriture des dates enverrait : la valeur, dans le JSON, de chaque champ
    écrivable que le `json_divergent` ouvert cite ; une valeur vide n'est pas écrite."""
    if divergente is None:
        return {}
    cites = (divergente.details or {}).get("champs") or []
    proprietes: dict[str, float | str] = {}
    for chemin, propriete in CHAMPS_ECRIVABLES.items():
        if chemin not in cites:
            continue
        bloc, champ = chemin.split(".")
        valeur = getattr(getattr(modele, bloc), champ)
        if valeur is None:
            continue
        proprietes[propriete] = valeur if isinstance(valeur, float | int) else valeur.isoformat()
    return proprietes


def _proposer_dates_hubspot(
    etude: Etude, ligne: EtudeJson | None, divergente: Incoherence | None
) -> Correction | None:
    """HubSpot reçoit les dates et la garantie corrigées dans le JSON d'étude (MET-17), au lieu
    que la resynchronisation les y rétablisse. Le détail cite chaque valeur après celle de
    HubSpot qu'elle remplace, lue dans l'incohérence consignée."""
    if divergente is None or ligne is None:
        return None
    try:
        modele = etudes_json.modele_valide(ligne)
    except AppError:
        return None
    proprietes = proprietes_ecrivables(modele, divergente)
    if not proprietes:
        return None
    valeurs = (divergente.details or {}).get("valeurs") or {}
    avant = {
        propriete: (valeurs.get(chemin) or {}).get("hubspot")
        for chemin, propriete in CHAMPS_ECRIVABLES.items()
        if propriete in proprietes
    }
    texte = montants_hubspot.rediger(proprietes, avant)
    return Correction(
        ACTION_ECRIRE_DATES,
        libelles.BOUTON_ECRIRE_HUBSPOT,
        etude.id,
        (divergente.id,),
        f"{libelles.DETAIL_ECRIRE_HUBSPOT} : {texte}.",
    )


def corrections_proposees(db: Session, hubspot_deal_id: str) -> list[Correction]:
    """Corrections que le serveur propose pour cette transaction, recalculées à l'instant sur
    les incohérences consignées — celles parmi lesquelles `POST /carte/corriger` applique."""
    etude = etudes.chercher_par_deal(db, hubspot_deal_id)
    return proposer_corrections(
        db,
        etude=etude,
        ligne_json=None if etude is None else etudes_json.chercher(db, etude.id),
        ouvertes=incoherences.ouvertes_pour_transaction(db, hubspot_deal_id),
    )


def correction_choisie(db: Session, hubspot_deal_id: str, action: str) -> Correction | None:
    """La correction `action` si le serveur la propose encore pour cette transaction."""
    return next((c for c in corrections_proposees(db, hubspot_deal_id) if c.action == action), None)


def corrections_de_l_etude(db: Session, etude_id: int) -> list[tuple[str, Correction]]:
    """Corrections qui font suivre cette étude, ou écrivent dans sa transaction, avec la
    transaction de chacune : celles que la carte de chaque transaction proposerait (ADM-06).

    Deux sortes de transactions : celle de l'étude (aligner l'étude, ses montants, écrire son
    type ou ses dates dans HubSpot), et chacune de celles, sans étude, qui revendiquent son
    identifiant (rattacher l'étude). Une correction d'une transaction qui ferait suivre une
    autre étude n'est pas rendue.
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
    return [
        (hubspot_deal_id, correction)
        for hubspot_deal_id in (etude.hubspot_deal_id, *revendiquantes)
        for correction in corrections_proposees(db, hubspot_deal_id)
        if correction.etude_id == etude.id
    ]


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


# --- Écrire dans HubSpot ce que porte l'étude -----------------------------------------------


async def ecrire_type_hubspot(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> None:
    """Écrit dans la transaction le type de contrat de l'étude, quand c'est HubSpot qui se
    trompe, puis resynchronise : l'incohérence se lève à la relecture.

    Revérifié sur la transaction relue : le nom, avec ce type, doit dériver l'identifiant de
    l'étude (`type_ecrivable`) — sinon `conflict`, rien d'écrit. Idempotente : un type déjà
    juste n'est pas réécrit, la resynchronisation lève ce qui reste ouvert.
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    client = hubspot or HubSpotClient()
    objet = await etudes.lire_transaction(client, etude.hubspot_deal_id)
    fusion = etudes.constat_transaction_introuvable(etude, objet)
    if fusion is not None:
        raise etudes.transaction_fusionnee(etude, fusion)
    proprietes = objet.get("properties") or {}
    if not type_ecrivable(etude, proprietes.get("dealname")):
        raise conflict(
            "Le nom de la transaction ne permet pas le type « "
            f"{libelles.TYPES_CONTRAT[etude.type_contrat]} » pour l'étude {etude.numero} : "
            "corrigez le nom dans HubSpot, ou alignez l'étude sur HubSpot.",
            etude_id=etude.id,
            type_contrat=etude.type_contrat,
        )
    avant = proprietes.get(PROPRIETE_TYPE_CONTRAT)
    # Rien d'écrit : la transaction lue reste juste, la resynchronisation la reprend sans relire.
    lue: dict[str, Any] | None = objet
    if avant != etude.type_contrat:
        lue = None
        try:
            await client.modifier_transaction(
                etude.hubspot_deal_id, {PROPRIETE_TYPE_CONTRAT: etude.type_contrat}
            )
        except IntegrationError as erreur:
            raise traduire_en_app_error(
                erreur, "HubSpot n'a pas enregistré le type de contrat : rien n'a changé."
            ) from erreur
        await run_in_threadpool(
            _journaliser_ecriture,
            db,
            principal,
            etude=etude,
            action=audit.ACTION_TRANSACTION_ECRITURE_TYPE,
            details={"type_avant": avant, "type_apres": etude.type_contrat},
            request=request,
        )
        # Validé seul : HubSpot est écrit, une panne de la resynchronisation qui suit ne doit
        # pas effacer la trace de l'écriture.
        await run_in_threadpool(db.commit)
    await etudes_json.resynchroniser(
        db,
        etude_id=etude.id,
        principal=principal,
        hubspot=client,
        transaction=lue,
        request=request,
    )


def _journaliser_ecriture(
    db: Session,
    principal: Principal,
    *,
    etude: Etude,
    action: str,
    details: Mapping[str, Any],
    request: Any,
) -> None:
    audit.enregistrer_membre(
        db,
        principal,
        action=action,
        cible_type=audit.CIBLE_ETUDE,
        cible_id=str(etude.id),
        details={"numero": etude.numero, "hubspot_deal_id": etude.hubspot_deal_id, **details},
        request=request,
    )


async def ecrire_dates_hubspot(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    hubspot: HubSpotClient | None = None,
    request: Any = None,
) -> None:
    """Écrit dans la transaction les dates et la garantie corrigées dans le JSON d'étude
    (MET-17) que le `json_divergent` ouvert cite, puis resynchronise.

    Sans resynchronisation **avant** : elle rétablirait dans le JSON les valeurs de HubSpot,
    et il n'y aurait plus rien à écrire. L'écriture est celle des montants
    (`montants_hubspot.ecrire`, sans montant ni ligne) : même audit, même remise en état si
    HubSpot refuse. Rien à écrire (incohérence levée entre-temps, valeurs vides) : `conflict`.
    """

    def _lire() -> tuple[Etude, dict[str, float | str]]:
        etude = etudes.obtenir(db, etude_id)
        ouvertes = incoherences.ouvertes_pour_transaction(db, etude.hubspot_deal_id)
        divergente = next(
            (inc for inc in ouvertes if inc.nature == INCOHERENCE_JSON_DIVERGENT), None
        )
        modele = etudes_json.modele_en_base(db, etude_id)
        if modele is None:
            return etude, {}
        return etude, proprietes_ecrivables(modele, divergente)

    etude, proprietes = await run_in_threadpool(_lire)
    if not proprietes:
        raise conflict(
            "Le JSON d'étude ne porte plus de date ni de garantie divergentes de HubSpot : "
            "rien à écrire.",
            etude_id=etude.id,
        )
    await montants_hubspot.ecrire(
        db,
        hubspot or HubSpotClient(),
        etude_id=etude.id,
        cible=montants_hubspot.cible_du_document(proprietes),
        action=audit.ACTION_TRANSACTION_ECRITURE_DATES,
        details={},
        principal=principal,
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
    """Applique une correction proposée pour cette transaction (`correction_choisie`).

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
    # Les autres corrections portent sur une étude : la proposition en désigne toujours une.
    assert correction.etude_id is not None
    etude_id = correction.etude_id
    if correction.action == ACTION_ALIGNER:
        await aligner_etude(db, etude_id=etude_id, principal=principal, request=request)
    elif correction.action == ACTION_ECRIRE_TYPE:
        await ecrire_type_hubspot(db, etude_id=etude_id, principal=principal, request=request)
    elif correction.action == ACTION_ECRIRE_DATES:
        await ecrire_dates_hubspot(db, etude_id=etude_id, principal=principal, request=request)
    else:
        await montants_hubspot.aligner(db, etude_id=etude_id, principal=principal, request=request)


async def corriger_etude(
    db: Session,
    *,
    etude_id: int,
    hubspot_deal_id: str,
    action: str,
    principal: Principal,
    request: Any = None,
) -> Etude:
    """Applique depuis l'admin la correction `action` que la carte de `hubspot_deal_id`
    proposerait, si elle porte sur cette étude ; sinon `conflict`, rien d'écrit.

    Même recalcul et mêmes services que `POST /carte/corriger` : seule la désignation change,
    l'étude dans le chemin plutôt que la transaction affichée.
    """

    def _lire() -> tuple[Etude, Correction | None]:
        return etudes.obtenir(db, etude_id), correction_choisie(db, hubspot_deal_id, action)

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
