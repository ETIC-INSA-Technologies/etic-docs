"""Notifications et alertes Slack — INT-12, INT-13 (cahier §6.7, §15.50, §15.51 ;
`INTEGRATIONS.md` §8.3).

**Notifications de la signature** (INT-12) : un message dans le **canal d'étude** à chaque étape
d'un envoi en signature — envoyé, signé par toutes les parties, refusé, expiré — et un rappel
quand l'échéance approche (`signaler_expiration_proche`, posé par le balayage). Une annulation ne
se notifie pas : un membre l'a faite. Le canal est celui que désigne la propriété de transaction
`slack_canal_etude_id` (nom réglable dans la correspondance HubSpot), écrite par les
automatisations de la Junior, jamais par ETIC Docs — relue à chaque notification. Vide : rien
n'est posté. Le bot entre dans un canal public qu'il n'a pas rejoint (`conversations.join`) ; un
canal privé, il faut l'y inviter.

**Alertes** (INT-13) : les erreurs qu'un administrateur doit corriger, dans le canal réglé
`slack.canal_alertes` — accès refusé par un tiers (jeton, droit ; observé à la frontière des
clients, `integrations.base.observer_acces_refuse`, abonnement posé par `main.create_app` —
`abonner`), crédits de signature épuisés, dossier de
signature que le balayage ne parvient pas à traiter, notification de canal d'étude qui ne part
pas. Une même alerte (même `cle`) part **au plus une fois par `DELAI_ENTRE_ALERTES`** : le balayage
la reverrait à chaque passage. Ce délai est tenu en mémoire du processus — un redémarrage le
remet à zéro, et l'alerte repart une fois. Sans canal réglé, rien n'est posté. Un **essai** du
canal (`essayer_canal_alertes`, page Paramètres) attend Slack et rend son refus.

**Au mieux, jamais bloquant** : chaque envoi est une **tâche détachée** — ni la carte, ni le
rappel du prestataire, ni le balayage n'attendent la base, HubSpot ou Slack. Tout échec est
journalisé et le message perdu : pas de rejeu, pas de file d'attente (§15.50). Sans app Slack
configurée, rien n'est lu ni posté.

**Données** : un message cite le nom du fichier (`<identifiant> - <bloc> - <libellé>`, sans
donnée personnelle — `nommage.nom_fichier_document`), le motif de fin rédigé par
`signature.suivi.motif_fin` (un rôle, jamais un nom), le lien Drive du PDF signé, une échéance ;
une alerte, le service et le code d'erreur. Ni e-mail ni nom de personne (MET-18).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Final

import anyio.from_thread
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.core import libelles
from app.core.config import get_settings
from app.core.constants import PROPRIETE_SLACK_CANAL_ETUDE
from app.core.db import SessionLocal
from app.core.errors import conflict
from app.core.horloge import date_a_paris, maintenant
from app.core.typographie import date_courte
from app.integrations import base as integrations_base
from app.integrations import slack as integration_slack
from app.integrations.base import IntegrationError
from app.integrations.drive import lien_fichier
from app.integrations.hubspot import HubSpotClient
from app.integrations.signature.base import StatutSignature
from app.models import Document, DossierSignature, Etude
from app.services import etudes, parametres
from app.services.canal_intervenants import RAISON_SLACK_DESACTIVE
from app.services.coherence_json import texte_hubspot

logger = logging.getLogger(__name__)

#: Étape d'un dossier qui n'est pas un statut : l'échéance approche (rappel du balayage).
EXPIRATION_PROCHE: Final[str] = "expiration_proche"

#: Les étapes notifiées, et le titre de chacune. Pas `annule` : un membre l'a voulue.
TITRES: Final[dict[str, str]] = {
    StatutSignature.ENVOYE: ":incoming_envelope: Envoyé en signature",
    StatutSignature.SIGNE: ":white_check_mark: Signé par toutes les parties",
    StatutSignature.REFUSE: ":x: Signature refusée",
    StatutSignature.EXPIRE: ":hourglass: Signature expirée",
    EXPIRATION_PROCHE: ":alarm_clock: Signature à relancer",
}

#: Refus de Slack qui tiennent au canal d'étude désigné : privé sans l'app, supprimé ou
#: identifiant faux (`channel_not_found`), archivé, ou que le bot n'a pas pu rejoindre.
CODES_CANAL_INACCESSIBLE: Final[frozenset[str]] = frozenset(
    {"channel_not_found", "is_archived", "not_in_channel"}
)


def _canal_inaccessible(erreur: IntegrationError) -> bool:
    """Slack refuse le canal lui-même (`CODES_CANAL_INACCESSIBLE`) : à corriger, pas une panne."""
    return (
        erreur.service == integrations_base.SERVICE_SLACK
        and erreur.code in CODES_CANAL_INACCESSIBLE
    )


#: Une même alerte part au plus une fois par période (en mémoire du processus).
DELAI_ENTRE_ALERTES: Final[timedelta] = timedelta(hours=24)

#: Tâches détachées en cours : la boucle n'en garde qu'une référence faible.
_en_cours: set[asyncio.Task[Any]] = set()

#: Dernier envoi de chaque alerte, par clé.
_dernieres_alertes: dict[str, datetime] = {}


@dataclass(frozen=True, slots=True)
class Notification:
    """Ce que le message cite, lu en base une fois l'étape enregistrée."""

    etape: str
    dossier_id: int
    hubspot_deal_id: str
    nom_fichier: str
    motif: str | None = None
    pdf_signe_drive_file_id: str | None = None
    expire_le: datetime | None = None

    def texte(self) -> str:
        """Le message de l'étape **signalée** : le dossier a pu changer avant sa lecture (envoi
        retrouvé puis clos dans le même balayage), chaque étape ne cite donc que ce qui est le
        sien — motif d'une fin, PDF d'une signature, échéance d'un rappel."""
        lignes = [f"{TITRES[self.etape]} : *{integration_slack.echapper(self.nom_fichier)}*"]
        if self.motif and self.etape in {StatutSignature.REFUSE, StatutSignature.EXPIRE}:
            lignes.append(integration_slack.echapper(self.motif))
        if self.pdf_signe_drive_file_id and self.etape == StatutSignature.SIGNE:
            lignes.append(f"<{lien_fichier(self.pdf_signe_drive_file_id)}|PDF signé>")
        if self.expire_le is not None and self.etape == EXPIRATION_PROCHE:
            echeance = date_courte(date_a_paris(self.expire_le))
            lignes.append(
                f"La demande expire le {echeance} sans toutes les signatures : relancez-la "
                "depuis la carte."
            )
        return "\n".join(lignes)


def _lire(dossier_id: int, etape: str) -> Notification | None:
    """Dossier, document et étude, dans une session à part : celle de l'appelant n'est pas
    touchée."""
    with SessionLocal() as db:
        ligne = db.execute(
            select(
                Etude.hubspot_deal_id,
                Document.nom_fichier,
                DossierSignature.motif_fin,
                DossierSignature.pdf_signe_drive_file_id,
                DossierSignature.expire_le,
            )
            .join(Document, Document.id == DossierSignature.document_id)
            .join(Etude, Etude.id == Document.etude_id)
            .where(DossierSignature.id == dossier_id)
        ).first()
    if ligne is None:
        return None
    return Notification(
        etape=etape,
        dossier_id=dossier_id,
        hubspot_deal_id=ligne.hubspot_deal_id,
        nom_fichier=ligne.nom_fichier,
        motif=ligne.motif_fin,
        pdf_signe_drive_file_id=ligne.pdf_signe_drive_file_id,
        expire_le=ligne.expire_le,
    )


async def _poster(canal_id: str, texte: str) -> None:
    """Poste dans `canal_id` ; hors d'un canal public (`not_in_channel`), le bot le rejoint puis
    poste à nouveau. Un canal privé sans l'app répond `channel_not_found` : à l'y inviter."""
    slack = integration_slack.client_slack()
    try:
        await slack.publier(canal_id, texte)
    except IntegrationError as erreur:
        if erreur.code != "not_in_channel":
            raise
        await slack.rejoindre(canal_id)
        await slack.publier(canal_id, texte)


def _creer_tache(fabrique: Callable[[], Coroutine[Any, Any, Any]]) -> None:
    tache = asyncio.get_running_loop().create_task(fabrique())
    _en_cours.add(tache)
    tache.add_done_callback(_en_cours.discard)


def _lancer(fabrique: Callable[[], Coroutine[Any, Any, Any]], contexte: dict[str, Any]) -> bool:
    """Lance la coroutine de `fabrique` en tâche détachée, sur la boucle — y compris depuis un
    thread d'AnyIO (route synchrone, `run_in_threadpool`) ; `False` si aucune boucle ne la porte
    (script), journalisé sans lever : l'étape enregistrée ne doit pas échouer pour un message."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        try:
            anyio.from_thread.run_sync(_creer_tache, fabrique)
        except RuntimeError:
            logger.exception("message Slack non lancé", extra=contexte)
            return False
        return True
    _creer_tache(fabrique)
    return True


# --- Notifications de la signature (INT-12) ------------------------------------------------


def signaler(dossier_id: int, statut: StatutSignature) -> None:
    """Notifie l'étape `statut` du dossier, déjà validée en base, dans une tâche détachée ; ne
    lève jamais. Sans app Slack, ou pour une étape non notifiée, ne fait rien."""
    _signaler_etape(dossier_id, statut.value)


def signaler_expiration_proche(dossier_id: int) -> None:
    """Rappelle dans le canal d'étude que l'échéance du dossier approche ; comme `signaler`."""
    _signaler_etape(dossier_id, EXPIRATION_PROCHE)


def _signaler_etape(dossier_id: int, etape: str) -> None:
    if etape not in TITRES or not get_settings().slack_disponible:
        return
    _lancer(
        lambda: _notifier_dossier(dossier_id, etape), {"dossier_id": dossier_id, "etape": etape}
    )


async def _notifier_dossier(dossier_id: int, etape: str) -> bool:
    contexte = {"dossier_id": dossier_id, "etape": etape}
    try:
        notification = await run_in_threadpool(_lire, dossier_id, etape)
        return notification is not None and await notifier(notification)
    except asyncio.CancelledError:
        # Arrêt du service (redéploiement) pendant la notification : perdue, mais dite.
        logger.warning("notification Slack interrompue", extra=contexte)
        raise
    except Exception:
        logger.exception("notification Slack non préparée", extra=contexte)
        return False


async def notifier(notification: Notification) -> bool:
    """Poste la notification dans le canal d'étude ; `True` si elle est partie. Ne lève pas :
    tout échec est journalisé (méthode et code, ni texte ni identifiant de personne), et un
    échec de Slack signalé en alerte."""
    contexte = {"dossier_id": notification.dossier_id, "etape": notification.etape}
    try:
        # Le client, pas `etudes.lire_transaction` : une transaction disparue reste une
        # `IntegrationError` (`404`), journalisée comme les autres échecs.
        objet = await HubSpotClient().transaction(
            notification.hubspot_deal_id, proprietes=(PROPRIETE_SLACK_CANAL_ETUDE,)
        )
        canal_id = texte_hubspot(etudes.proprietes_transaction(objet), PROPRIETE_SLACK_CANAL_ETUDE)
        if canal_id is None:
            logger.info("notification Slack sans canal d'étude", extra=contexte)
            return False
        await _poster(canal_id, notification.texte())
    except IntegrationError as erreur:
        logger.warning(
            "notification Slack non envoyée",
            extra={**contexte, "service": erreur.service, "code": erreur.code},
        )
        # Seul un canal inaccessible, archivé ou mal désigné : un refus d'accès a déjà son
        # alerte (`observer_acces_refuse`), une panne passagère n'a rien à corriger.
        if _canal_inaccessible(erreur):
            alerter(
                f"canal_etude:{notification.hubspot_deal_id}:{erreur.code}",
                f"Notification non postée dans le canal d'étude de "
                f"*{integration_slack.echapper(notification.nom_fichier)}* ({erreur.code}) : "
                "inviter @ETIC Docs dans le canal, ou corriger l'identifiant du canal d'étude "
                "de la transaction.",
            )
        return False
    except Exception:
        logger.exception("notification Slack non envoyée", extra=contexte)
        return False
    logger.info("notification Slack envoyée", extra=contexte)
    return True


# --- Alertes (INT-13) ----------------------------------------------------------------------


def alerter(cle: str, texte: str) -> None:
    """Poste `texte` (mrkdwn, déjà échappé) dans le canal des alertes, au plus une fois par
    `DELAI_ENTRE_ALERTES` pour une même `cle` ; ne lève jamais. Sans app Slack, rien."""
    if not get_settings().slack_disponible:
        return
    instant = maintenant()
    # Les alertes passées oubliées : une clé par dossier ou transaction fautive ne s'accumule pas.
    for ancienne in [
        c for c, t in _dernieres_alertes.items() if instant - t >= DELAI_ENTRE_ALERTES
    ]:
        del _dernieres_alertes[ancienne]
    if cle in _dernieres_alertes:
        return
    # Marquée seulement si elle part : une alerte qu'aucune boucle n'a portée reste à donner.
    if _lancer(lambda: _poster_alerte(cle, texte), {"alerte": cle}):
        _dernieres_alertes[cle] = instant


async def _poster_alerte(cle: str, texte: str) -> bool:
    contexte = {"alerte": cle}
    try:
        canal_id = await run_in_threadpool(_canal_alertes)
        if canal_id is None:
            return False
        await _poster(canal_id, f":rotating_light: {texte}")
    except asyncio.CancelledError:
        logger.warning("alerte Slack interrompue", extra=contexte)
        raise
    except IntegrationError as erreur:
        logger.warning(
            "alerte Slack non envoyée",
            extra={**contexte, "service": erreur.service, "code": erreur.code},
        )
        return False
    except Exception:
        logger.exception("alerte Slack non envoyée", extra=contexte)
        return False
    logger.info("alerte Slack envoyée", extra=contexte)
    return True


#: Message d'essai du canal des alertes, posté depuis la page Paramètres.
MESSAGE_ESSAI_ALERTES: Final[str] = (
    ":rotating_light: Message d'essai : les alertes d'ETIC Docs arriveront dans ce canal."
)

#: `details.raison` d'un canal des alertes refusé, chaîne machine stable ; sans app Slack, celle
#: du canal des intervenants (`RAISON_SLACK_DESACTIVE`).
RAISON_CANAL_ALERTES_INACCESSIBLE: Final[str] = "canal_alertes_inaccessible"


async def essayer_canal_alertes(canal_id: str) -> None:
    """Poste un message d'essai dans `canal_id`, enregistré ou seulement saisi, et **attend**
    Slack : l'administrateur voit le résultat. Ni délai entre deux essais, ni tâche détachée.

    Sans app Slack, ou canal que l'app ne peut atteindre : `409` qui dit quoi faire ; tout autre
    échec de Slack reste une `IntegrationError` (`502`, refus d'accès alerté comme ailleurs)."""
    try:
        await _poster(canal_id, MESSAGE_ESSAI_ALERTES)
    except integration_slack.SlackDesactiveError as exc:
        raise conflict(
            "L'app Slack n'est pas configurée sur ETIC Docs : aucune alerte ne peut partir.",
            raison=RAISON_SLACK_DESACTIVE,
        ) from exc
    except IntegrationError as erreur:
        if not _canal_inaccessible(erreur):
            raise
        raise conflict(
            "Slack refuse de poster dans ce canal : s'il est privé, invitez-y @ETIC Docs ; "
            "sinon, vérifiez son identifiant et qu'il n'est pas archivé.",
            raison=RAISON_CANAL_ALERTES_INACCESSIBLE,
            code=erreur.code,
        ) from erreur
    logger.info("essai du canal des alertes Slack envoyé", extra={"canal": canal_id})


def _canal_alertes() -> str | None:
    with SessionLocal() as db:
        return parametres.canal_alertes_slack(db)


def _nom_service(service: str) -> str:
    return libelles.libelle(libelles.SERVICES_EXTERNES, service)


def alerter_acces_refuse(erreur: IntegrationError) -> None:
    """Un tiers refuse l'accès d'ETIC Docs (jeton invalide, droit manquant) : à corriger dans
    son réglage, réessayer n'y change rien. Observateur de `integrations.base`."""
    # Le code du service, et son message s'il en dit plus — jamais un statut HTTP : Slack
    # refuse en `200`, le `403` de son erreur est celui d'ETIC Docs.
    motif = f" : « {erreur.motif} »" if erreur.motif and erreur.motif != erreur.code else ""
    alerter(
        f"acces_refuse:{erreur.service}:{erreur.code}",
        f"{_nom_service(erreur.service)} refuse l'accès à ETIC Docs ({erreur.code}){motif}. "
        "À vérifier dans la configuration : le jeton ou les droits de son app.",
    )


def alerter_dossier_bloque(dossier_id: int, erreur: BaseException) -> None:
    """Le balayage échoue sur un dossier de signature (relecture, dépôt du PDF signé) depuis
    plusieurs passages (`signature.suivi.ECHECS_AVANT_ALERTE`) : l'erreur se répète. Un refus
    d'accès n'en fait pas une seconde : il a déjà la sienne (`alerter_acces_refuse`)."""
    if isinstance(erreur, IntegrationError):
        if erreur.status in integrations_base.STATUTS_ACCES_REFUSE:
            return
        cause = f"{_nom_service(erreur.service)} : {erreur.code}"
    else:
        cause = type(erreur).__name__
    alerter(
        f"dossier_bloque:{dossier_id}",
        f"Le suivi du dossier de signature n° {dossier_id} échoue ({cause}) : le document "
        "reste « envoyé » tant que l'erreur n'est pas corrigée. Détail dans les journaux.",
    )


def alerter_credits_signature() -> None:
    """Le prestataire de signature refuse un envoi faute de crédits."""
    alerter(
        "credits_signature",
        "Crédits de signature électronique épuisés : aucun document ne part en signature "
        "avant leur recharge chez le prestataire.",
    )


def abonner() -> None:
    """Abonne les alertes aux refus d'accès des clients — appelé par `main.create_app`."""
    integrations_base.observer_acces_refuse(alerter_acces_refuse)
