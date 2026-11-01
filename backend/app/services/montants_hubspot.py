"""Montants de l'étude écrits dans HubSpot — seul stockage des montants (cahier §15.39).

Le budget n'a que trois valeurs libres — le prix sans frais, les frais de gestion,
l'éco-participation —, et le montant de la transaction en est la somme. HubSpot les porte, et
ETIC Docs n'en garde **aucune copie modifiable** : le bloc `transaction` du JSON d'étude n'est
que leur reflet, réécrit à chaque resynchronisation. Ce que la carte change, elle l'écrit donc
dans la transaction, puis resynchronise. Deux gestes écrivent ici, et nulle part ailleurs :

- la **fixation des frais** (HUB-11, `services/frais.py`) : les deux frais, et le montant
  recalculé — le total signé sans frais aussi, s'il manquait et que l'étude a des phases ;
- l'**alignement des montants** (§5.1.1), correction proposée par la carte quand le phasage ou
  le montant ne concordent plus avec la transaction : le prix et les JEH des phases facturées
  remplacent ceux de la transaction, et le montant est recalculé.

Chaque écriture ne porte que les propriétés qui changent, est journalisée avec leurs valeurs
avant et après (NFR-04), puis suivie d'une resynchronisation qui relit la transaction : le JSON
et ses incohérences sont aussitôt à jour. Une panne de HubSpot à l'écriture n'écrit rien dans
ETIC Docs ; une panne à la relecture laisse HubSpot juste et le JSON en retard d'une
synchronisation — la suivante le rattrape.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Mapping
from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core.constants import (
    CONTROLE_MONTANT_TRANSACTION,
    CONTROLE_PRIX_TOTAL,
    CONTROLE_TOTAL_JEH,
    INCOHERENCE_MONTANT_INCOHERENT,
    INCOHERENCE_PHASAGE_INCOHERENT,
    PROPRIETE_NB_JEH,
    PROPRIETE_PRIX_TOTAL,
)
from app.core.typographie import montant_francais
from app.integrations.hubspot import HubSpotClient
from app.models import Incoherence
from app.schemas.etude_json import EtudeJsonV5, arrondir_montant
from app.services import audit, coherence_json, etudes, etudes_json

logger = logging.getLogger(__name__)

#: Propriété HubSpot du montant de la transaction, frais compris.
PROPRIETE_MONTANT: Final[str] = coherence_json.PROPRIETES_MONTANTS["montant"]

#: Contrôles du phasage que l'alignement répare — ceux qui comparent des totaux à la
#: transaction —, et le terme qui dit, sur le bouton, la valeur d'ETIC Docs qui partira. Les
#: autres (intervenant non associé, répartition, rattachement) ne se règlent pas en réécrivant
#: un montant.
_TERMES_ALIGNEMENT: Final[tuple[tuple[str, Callable[[float], str]], ...]] = (
    (CONTROLE_PRIX_TOTAL, lambda prix: f"{montant_francais(prix)} sans frais"),
    (CONTROLE_TOTAL_JEH, lambda jeh: f"{int(jeh)} JEH"),
)


def _texte(valeur: float) -> str:
    """Valeur écrite dans HubSpot : un nombre au centime, ou un entier pour les JEH."""
    return str(int(valeur)) if float(valeur).is_integer() else f"{valeur:.2f}"


# --- Ce qu'il faut écrire -------------------------------------------------------------------


def ecriture_frais(modele: EtudeJsonV5, montants: Mapping[str, float]) -> dict[str, float]:
    """Propriétés qu'écrit la fixation des frais : les deux frais, et le montant recalculé.

    Le montant vaut total signé sans frais plus frais, la relation du portail. Sans total signé,
    le prix des phases facturées le remplace **et** est écrit comme total signé : la transaction
    redevient complète. Sans l'un ni l'autre, le montant n'est pas touché — il n'a pas de base.
    """
    ecrire = {
        coherence_json.PROPRIETES_MONTANTS[champ]: arrondir_montant(montant)
        for champ, montant in montants.items()
    }
    signe = modele.transaction.total_signe_sans_frais
    if signe is None and modele.phases:
        signe = modele.totaux.prix_total
        ecrire[PROPRIETE_PRIX_TOTAL] = signe
    montant = coherence_json.montant_recompose(
        (signe, *(montants.get(champ) for champ in coherence_json.CHAMPS_FRAIS))
    )
    if montant is not None:
        ecrire[PROPRIETE_MONTANT] = montant
    return ecrire


def ecriture_alignement(modele: EtudeJsonV5, proprietes: Mapping[str, Any]) -> dict[str, float]:
    """Propriétés qu'écrit l'alignement : celles qui diffèrent de ce que dit ETIC Docs.

    Avec des phases, leur prix facturé et leurs JEH facturés remplacent ceux de la transaction
    quand le contrôle du phasage (PHA-04) les juge différents — comme lui, une valeur absente de
    HubSpot n'est pas comparée, et n'est donc pas écrite : le bouton ne l'annonce pas. Puis le
    montant est recalculé sur le total signé — corrigé ou non — et les frais de la transaction.
    Vide : rien à écrire.
    """
    ecrire: dict[str, float] = {}
    transaction, totaux = modele.transaction, modele.totaux
    signe = transaction.total_signe_sans_frais
    if modele.phases:
        nb_jeh = coherence_json.montant_hubspot(proprietes, PROPRIETE_NB_JEH)
        if nb_jeh is not None and nb_jeh != totaux.nb_jeh_factures:
            ecrire[PROPRIETE_NB_JEH] = totaux.nb_jeh_factures
        tolerance = coherence_json.tolerance_prix_total(totaux.nb_jeh_factures)
        if signe is not None and abs(signe - totaux.prix_total) > tolerance:
            signe = totaux.prix_total
            ecrire[PROPRIETE_PRIX_TOTAL] = signe
    montant = coherence_json.montant_recompose(
        (signe, transaction.montant_frais_gestion, transaction.montant_eco_participation)
    )
    if montant is not None and not coherence_json.egal_au_centime(transaction.montant, montant):
        ecrire[PROPRIETE_MONTANT] = montant
    return ecrire


def libelle_alignement(ouvertes: Collection[Incoherence]) -> str | None:
    """Texte du bouton d'alignement des montants, ou `None` si aucune incohérence ouverte ne se
    répare en alignant les montants de HubSpot.

    Lu dans les détails consignés : aucun appel à HubSpot. Il dit ce qui partira dans la
    transaction — ce sont les valeurs d'ETIC Docs qui remplacent celles de HubSpot, et le
    commercial doit le savoir avant de cliquer.
    """
    par_nature = {inc.nature: inc.details or {} for inc in ouvertes if inc.levee_at is None}
    phasage = par_nature.get(INCOHERENCE_PHASAGE_INCOHERENT, {})
    controles, valeurs = phasage.get("controles") or (), phasage.get("valeurs") or {}
    termes = []
    for controle, terme in _TERMES_ALIGNEMENT:
        valeur = (valeurs.get(controle) or {}).get("etic_docs")
        if controle in controles and isinstance(valeur, (int, float)):
            termes.append(terme(valeur))
    if termes:
        return f"Reporter le phasage dans HubSpot ({', '.join(termes)}) et recalculer le montant"
    montant = par_nature.get(INCOHERENCE_MONTANT_INCOHERENT)
    if montant is None:
        return None
    somme = ((montant.get("valeurs") or {}).get(CONTROLE_MONTANT_TRANSACTION) or {}).get(
        "etic_docs"
    )
    if isinstance(somme, (int, float)):
        return f"Corriger le montant dans HubSpot : {montant_francais(somme)}"
    return "Recalculer le montant dans HubSpot"


# --- Écriture -------------------------------------------------------------------------------


async def ecrire(
    db: Session,
    client: HubSpotClient,
    *,
    etude_id: int,
    proprietes: Mapping[str, float],
    action: str,
    details: Mapping[str, Any],
    principal: Principal,
    request: Any = None,
) -> etudes_json.Resynchronisation:
    """Écrit dans la transaction celles des `proprietes` qui changent, journalise (NFR-04), puis
    resynchronise.

    Les valeurs remplacées, que l'audit garde, sont celles de la transaction que `client` a
    lue juste avant — gardée en mémoire par la resynchronisation qui précède toute action. Rien
    ne change : ni écriture ni audit, la resynchronisation seule. L'audit est **validé** dès
    l'écriture faite : une relecture qui échoue ensuite ne doit pas effacer la trace d'une
    écriture que HubSpot a acceptée.
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    lue = etudes.proprietes_transaction(
        await etudes.lire_transaction(client, etude.hubspot_deal_id)
    )
    avant = {nom: coherence_json.montant_hubspot(lue, nom) for nom in proprietes}
    changees = {
        nom: valeur
        for nom, valeur in proprietes.items()
        if not coherence_json.egal_au_centime(avant[nom], valeur)
    }
    if changees:
        await client.modifier_transaction(
            etude.hubspot_deal_id, {nom: _texte(valeur) for nom, valeur in changees.items()}
        )
        logger.info(
            "montants écrits dans HubSpot",
            extra={"etude_id": etude.id, "proprietes": sorted(changees), "action": action},
        )
        await run_in_threadpool(
            audit.enregistrer_membre,
            db,
            principal,
            action=action,
            cible_type=audit.CIBLE_ETUDE,
            cible_id=str(etude.id),
            details={
                "numero": etude.numero,
                **dict(details),
                "hubspot_avant": {nom: avant[nom] for nom in changees},
                "hubspot_apres": changees,
            },
            request=request,
        )
        await run_in_threadpool(db.commit)
    return await etudes_json.resynchroniser(
        db, etude_id=etude.id, principal=principal, hubspot=client, request=request
    )


async def aligner(
    db: Session,
    *,
    etude_id: int,
    principal: Principal,
    request: Any = None,
) -> etudes_json.Resynchronisation:
    """Correction « aligner les montants » de la carte (§5.1.1) : ce que dit ETIC Docs part
    dans la transaction (`ecriture_alignement`).

    Précédée d'une resynchronisation, sans contrôle de MET-10 : c'est elle qui lève
    l'incohérence que le contrôle refuserait. Idempotente : sans écart, rien n'est écrit et la
    resynchronisation lève les incohérences devenues sans objet.
    """
    client = HubSpotClient()
    lue = await etudes_json.resynchroniser(
        db, etude_id=etude_id, principal=principal, hubspot=client, request=request
    )
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    proprietes = etudes.proprietes_transaction(
        await etudes.lire_transaction(client, etude.hubspot_deal_id)
    )
    ecriture = ecriture_alignement(lue.modele, proprietes)
    if not ecriture:
        return lue
    return await ecrire(
        db,
        client,
        etude_id=etude_id,
        proprietes=ecriture,
        action=audit.ACTION_TRANSACTION_ALIGNEMENT_MONTANTS,
        details={},
        principal=principal,
        request=request,
    )
