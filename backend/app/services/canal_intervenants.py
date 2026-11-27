"""Canal Slack des intervenants d'une étude — HUB-14, INT-11 (cahier §6.7, §7.4, §15.49).

Un bouton de l'onglet « Intervenants » de la carte. **Dans l'ordre** :

1. l'app Slack est configurée (`SLACK_BOT_TOKEN`), sinon `409 slack_desactive` ;
2. resynchronisation de l'étude et contrôle d'incohérence (MET-10), comme toute action de la
   carte — la transaction lue, `slack_intervenant_id` compris, sert ensuite sans être relue ;
3. **le canal** :

   - la transaction en désigne un (`slack_intervenant_id`) : il est lu, jamais remplacé. Le bot
     le rejoint s'il n'y est pas ; introuvable pour l'app (supprimé, ou privé) ou archivé, l'action
     est refusée (`409`) avec la correction à faire ;
   - aucun : un canal **public** `intervenant<identifiant d'étude>` est créé (création **jamais
     rejouée**). Nom déjà pris, ou issue incertaine (délai, réseau, `5xx`), le canal public de ce
     nom est cherché et repris ; introuvable, refus. Son identifiant est ensuite écrit dans la
     transaction : si HubSpot refuse, `502` — un nouveau clic retrouvera le canal par son nom ;

4. **les invités** : le chef de projet (propriétaire HubSpot de `charge_de_qualite`, par son
   e-mail) et chaque intervenant du bloc Personnes (les e-mails de sa fiche contact), retrouvés
   dans Slack par `users.lookupByEmail`, adresse après adresse, puis par le même identifiant sur
   un domaine d'e-mail de l'espace Slack, puis invités par le compte administrateur du jeton
   d'utilisateur s'il est configuré (`SLACK_USER_TOKEN`), sinon par le bot. Une personne sans
   e-mail ou inconnue de Slack n'arrête rien : elle est rendue par son nom, comme celle dont
   Slack refuse l'invitation. Personne n'est jamais retiré du canal ;
5. journal d'audit (NFR-04) : le canal, créé ou repris, et des **nombres** de personnes.

**Données personnelles** (MET-18, NFR-05) : noms et e-mails sont lus à l'instant, l'e-mail
transmis à Slack seul, le nom rendu à la carte ; aucun n'est conservé, journalisé ni audité,
pas plus que l'identifiant Slack d'une personne.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.auth.deps import Principal
from app.core import libelles
from app.core.asynchrone import ensemble
from app.core.config import get_settings
from app.core.constants import PROPRIETE_CHEF_PROJET, PROPRIETE_SLACK_INTERVENANT
from app.core.errors import AppError, conflict, deja_journalisee
from app.integrations import slack as integration_slack
from app.integrations.base import IntegrationError, traduire_en_app_error
from app.integrations.hubspot import HubSpotClient
from app.integrations.slack import CanalSlack, SlackClient
from app.services import audit, etudes, synchronisation_action
from app.services.coherence_json import texte_hubspot
from app.services.etudes import PROPRIETES_NOM_CONTACT, nom_contact

logger = logging.getLogger(__name__)

#: `details.raison` des refus de cette action, chaînes machine stables.
RAISON_SLACK_DESACTIVE: Final[str] = "slack_desactive"
RAISON_CANAL_INACCESSIBLE: Final[str] = "canal_slack_inaccessible"
RAISON_CANAL_ARCHIVE: Final[str] = "canal_slack_archive"
RAISON_NOM_INDISPONIBLE: Final[str] = "nom_canal_slack_indisponible"

#: Le canal d'une étude s'appelle `intervenant<identifiant>` : `intervenant3732`,
#: `intervenant41171` pour le BC 1 de la convention cadre 4117 (§5.1.1).
PREFIXE_CANAL: Final[str] = "intervenant"

#: Lien qui ouvre un canal dans l'application Slack de l'utilisateur, quel que soit son espace.
LIEN_CANAL: Final[str] = "https://slack.com/app_redirect?channel={canal_id}"

#: Propriétés de contact lues pour inviter un intervenant : son nom, pour le rapport, et ses
#: e-mails (principal, puis secondaires séparés par `;`), pour Slack. Rien d'autre.
PROPRIETES_CONTACT_SLACK: Final[tuple[str, ...]] = (
    *PROPRIETES_NOM_CONTACT,
    "email",
    "hs_additional_emails",
)

#: Libellé du chef de projet quand son nom n'a pas pu être lu.
LIBELLE_CHEF_PROJET: Final[str] = libelles.PROPRIETES_HUBSPOT[PROPRIETE_CHEF_PROJET]

MESSAGE_SLACK_DESACTIVE: Final[str] = (
    "Le canal Slack des intervenants n'est pas activé sur ETIC Docs : l'app Slack n'est pas "
    "configurée."
)
_LIBELLE_PROPRIETE: Final[str] = libelles.PROPRIETES_HUBSPOT[PROPRIETE_SLACK_INTERVENANT]


@dataclass(frozen=True, slots=True)
class Invite:
    """Une personne à inviter : son nom pour le rapport, ses e-mails pour Slack, le principal
    d'abord."""

    nom: str
    emails: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ResultatCanal:
    """Ce que l'action rend à la carte (`schemas.carte.CanalSlackCarteOut`)."""

    canal: CanalSlack
    cree: bool
    invites: int
    deja_membres: int
    #: Personnes sans e-mail ou inconnues de l'espace Slack, par leur nom.
    introuvables: list[str]
    #: Personnes trouvées dont Slack a refusé l'invitation, par leur nom.
    non_invites: list[str]


def _refus_desactive() -> AppError:
    return conflict(MESSAGE_SLACK_DESACTIVE, raison=RAISON_SLACK_DESACTIVE)


def client_actif() -> SlackClient:
    """Le client de l'app Slack, ou `409 slack_desactive` : l'action n'est pas proposée."""
    try:
        return integration_slack.client_slack()
    except integration_slack.SlackDesactiveError as exc:
        raise _refus_desactive() from exc


def nom_canal(numero: str) -> str:
    return f"{PREFIXE_CANAL}{numero}"


def lien_canal(canal_id: str) -> str:
    return LIEN_CANAL.format(canal_id=canal_id)


async def lire_lien(hubspot_deal_id: str) -> str | None:
    """Le lien du canal que désigne la transaction — sa seule propriété lue, sans appel à
    Slack ; `409 slack_desactive` sans app configurée. Lu pour l'onglet Intervenants."""
    if not get_settings().slack_disponible:
        raise _refus_desactive()
    objet = await etudes.lire_transaction(
        HubSpotClient(), hubspot_deal_id, proprietes=(PROPRIETE_SLACK_INTERVENANT,)
    )
    canal_id = texte_hubspot(etudes.proprietes_transaction(objet), PROPRIETE_SLACK_INTERVENANT)
    return None if canal_id is None else lien_canal(canal_id)


# --- Le canal ----------------------------------------------------------------------------


async def _reprendre(slack: SlackClient, canal_id: str) -> CanalSlack:
    """Le canal que désigne la transaction, le bot dedans — ou un refus qui dit quoi faire.

    L'app ne voit que les canaux publics : un canal supprimé, ou privé, lui est introuvable
    (`channel_not_found`)."""
    try:
        canal = await slack.canal(canal_id)
    except IntegrationError as erreur:
        if erreur.code != "channel_not_found":
            raise
        raise conflict(
            "Le canal Slack enregistré sur cette transaction est introuvable pour l'app « ETIC "
            f"Docs ». Videz la propriété « {_LIBELLE_PROPRIETE} » de la transaction, puis "
            "recommencez : un nouveau canal sera créé.",
            raison=RAISON_CANAL_INACCESSIBLE,
        ) from erreur
    if canal.archive:
        raise conflict(
            f"Le canal Slack #{canal.nom} des intervenants est archivé : désarchivez-le dans "
            "Slack, puis recommencez.",
            raison=RAISON_CANAL_ARCHIVE,
            canal=canal.nom,
        )
    if not canal.membre:
        await slack.rejoindre(canal.id)
    return canal


async def _creer(slack: SlackClient, nom: str) -> tuple[CanalSlack, bool]:
    """`(canal, créé)` : le canal créé, ou repris par son nom s'il existe déjà. Retrouvé après
    une création d'issue incertaine, il compte comme créé : c'est cet appel qui l'a fait."""
    try:
        return await slack.creer_canal(nom), True
    except IntegrationError as erreur:
        if erreur.code != "name_taken" and not erreur.issue_incertaine:
            raise
        cree = erreur.code != "name_taken"
        logger.warning(
            "création du canal Slack non conclue : recherche par son nom",
            extra=erreur.contexte_journal,
        )
        canal = await slack.chercher_canal_public(nom)
        if canal is None:
            if erreur.code != "name_taken":
                raise
            raise conflict(
                f"Le nom #{nom} est déjà pris dans Slack par un canal privé ou archivé, que "
                "l'app « ETIC Docs » ne peut pas reprendre. Renommez ce canal dans Slack, puis "
                "recommencez.",
                raison=RAISON_NOM_INDISPONIBLE,
                canal=nom,
            ) from erreur
    if not canal.membre:
        await slack.rejoindre(canal.id)
    return canal, cree


async def _enregistrer(hubspot: HubSpotClient, hubspot_deal_id: str, canal: CanalSlack) -> None:
    """Écrit l'identifiant du canal dans la transaction — `502` qui le dit si HubSpot refuse."""
    try:
        await hubspot.modifier_transaction(hubspot_deal_id, {PROPRIETE_SLACK_INTERVENANT: canal.id})
    except IntegrationError as erreur:
        logger.error(
            "canal Slack créé, identifiant non écrit dans HubSpot",
            extra=erreur.contexte_journal,
        )
        raise deja_journalisee(
            traduire_en_app_error(
                erreur,
                f"Le canal Slack #{canal.nom} existe, mais HubSpot n'a pas enregistré son "
                "identifiant sur la transaction. Recommencez : le canal sera retrouvé par son nom.",
                canal=canal.nom,
            )
        ) from erreur


# --- Les invités ---------------------------------------------------------------------------


async def _chef_de_projet(hubspot: HubSpotClient, proprietes: dict[str, Any]) -> list[Invite]:
    """Le chef de projet désigné sur la transaction, ou personne s'il n'est pas désigné."""
    owner_id = texte_hubspot(proprietes, PROPRIETE_CHEF_PROJET)
    if owner_id is None:
        return []
    coordonnees = await hubspot.coordonnees_proprietaire(owner_id)
    if coordonnees is None:
        return [Invite(nom=LIBELLE_CHEF_PROJET)]
    return [Invite(nom=coordonnees.nom or LIBELLE_CHEF_PROJET, emails=_adresses(coordonnees.email))]


def _adresses(*valeurs: str | None) -> tuple[str, ...]:
    """Les adresses d'e-mail de ces valeurs (une propriété HubSpot en sépare plusieurs par
    `;`), dans l'ordre, sans doublon ni vide."""
    adresses: dict[str, str] = {}
    for valeur in valeurs:
        for adresse in (valeur or "").split(";"):
            if "@" in (adresse := adresse.strip()):
                adresses.setdefault(adresse.casefold(), adresse)
    return tuple(adresses.values())


async def _intervenants(hubspot: HubSpotClient, contact_ids: Sequence[str]) -> list[Invite]:
    """Chaque intervenant, par sa fiche contact ; un contact disparu garde son identifiant,
    désigné comme la carte le fait."""
    if not contact_ids:
        return []
    contacts = await hubspot.contacts(list(contact_ids), proprietes=PROPRIETES_CONTACT_SLACK)
    return [_intervenant(contact_id, contacts.get(contact_id)) for contact_id in contact_ids]


def _intervenant(contact_id: str, contact: dict[str, Any] | None) -> Invite:
    return Invite(
        nom=nom_contact(contact) or f"Contact {contact_id}",
        emails=_adresses(
            texte_hubspot(contact or {}, "email"),
            texte_hubspot(contact or {}, "hs_additional_emails"),
        ),
    )


async def _domaines_espace(slack: SlackClient) -> tuple[str, ...]:
    """Les domaines d'e-mail de l'espace Slack. Un droit manquant (`team:read`, réinstallation
    de l'app à faire) ne prive que du second essai : le client a déjà signalé le refus au
    journal et aux alertes."""
    try:
        return await slack.domaines_email()
    except IntegrationError as erreur:
        if not erreur.acces_refuse:
            raise
        return ()


def _sur_domaines(emails: Sequence[str], domaines: Sequence[str]) -> list[str]:
    """Les adresses de même identifiant sur les domaines de l'espace Slack, hors celles déjà
    essayées : `prenom.nom@ecole.fr` → `prenom.nom@junior.fr`."""
    deja = {email.casefold() for email in emails}
    candidates: dict[str, str] = {}
    for email in emails:
        identifiant = email.rpartition("@")[0]
        for domaine in domaines:
            candidate = f"{identifiant}@{domaine}"
            if candidate.casefold() not in deja:
                candidates.setdefault(candidate.casefold(), candidate)
    return list(candidates.values())


async def _par_adresses(slack: SlackClient, emails: Sequence[str]) -> str | None:
    """Le membre Slack de la première de ces adresses qui en désigne un, ou `None`."""
    for email in emails:
        if (utilisateur := await slack.utilisateur_par_email(email)) is not None:
            return utilisateur
    return None


async def _identifiants_slack(slack: SlackClient, invites: Sequence[Invite]) -> list[str | None]:
    """Le membre Slack de chaque personne : par ses adresses, puis, pour celles restées
    introuvables, par le même identifiant sur un domaine de l'espace Slack — l'adresse d'école
    d'un intervenant n'est souvent pas celle de son compte Slack. Les domaines ne sont lus
    qu'une fois, et seulement s'ils servent."""
    identifiants = list(
        await ensemble(*(_par_adresses(slack, invite.emails) for invite in invites))
    )
    manquants = [
        rang
        for rang, (invite, utilisateur) in enumerate(zip(invites, identifiants, strict=True))
        if utilisateur is None and invite.emails
    ]
    if manquants and (domaines := await _domaines_espace(slack)):
        reprises = await ensemble(
            *(_par_adresses(slack, _sur_domaines(invites[r].emails, domaines)) for r in manquants)
        )
        for rang, utilisateur in zip(manquants, reprises, strict=True):
            identifiants[rang] = utilisateur
    return identifiants


async def _invitation(slack: SlackClient, canal_id: str, utilisateur: str) -> bool | None:
    """`True` invité, `False` déjà membre, `None` invitation refusée pour cette personne.

    Un refus propre à la personne se rapporte sous son nom ; une panne ou un droit manquant de
    l'app vaut pour tous, et arrête l'action."""
    try:
        return await slack.inviter(canal_id, utilisateur)
    except IntegrationError as erreur:
        if erreur.acces_refuse or erreur.issue_incertaine:
            raise
        logger.warning(
            "invitation au canal Slack refusée",
            extra=erreur.contexte_journal,
        )
        return None


async def _inviter(
    slack: SlackClient, canal: CanalSlack, cree: bool, invites: Sequence[Invite]
) -> ResultatCanal:
    """Retrouve chaque personne dans Slack, puis l'invite — chaque étape lancée pour toutes
    ensemble ; le bilan, par nom. Une personne citée deux fois (le chef de projet, aussi
    intervenant) n'est cherchée et invitée qu'une fois.

    Avec un jeton d'utilisateur, c'est son compte qui invite — le bot ne peut pas inviter un
    compte invité de l'espace — après avoir rejoint le canal, comme Slack l'exige."""
    compte = integration_slack.client_invitations()
    par_email: dict[object, Invite] = {}
    for invite in invites:
        # Une personne sans adresse reste à part : elle sera rapportée introuvable.
        par_email.setdefault(invite.emails[0].casefold() if invite.emails else id(invite), invite)
    uniques = list(par_email.values())
    identifiants = await _identifiants_slack(slack, uniques)
    introuvables = [
        invite.nom
        for invite, utilisateur in zip(uniques, identifiants, strict=True)
        if utilisateur is None
    ]
    trouves = {
        utilisateur: invite
        for invite, utilisateur in zip(uniques, identifiants, strict=True)
        if utilisateur is not None
    }
    if trouves and compte is not None:
        await compte.rejoindre(canal.id)
    inviteur = compte or slack
    issues = await ensemble(
        *(_invitation(inviteur, canal.id, utilisateur) for utilisateur in trouves)
    )
    return ResultatCanal(
        canal=canal,
        cree=cree,
        invites=issues.count(True),
        deja_membres=issues.count(False),
        introuvables=introuvables,
        non_invites=[
            invite.nom
            for invite, issue in zip(trouves.values(), issues, strict=True)
            if issue is None
        ],
    )


# --- L'action ------------------------------------------------------------------------------


async def creer_ou_reprendre(
    db: Session, *, etude_id: int, principal: Principal, request: Any = None
) -> ResultatCanal:
    """Crée ou reprend le canal Slack des intervenants de l'étude, et y invite qui manque.

    Refus : `409 slack_desactive` ; `502` / `409` de MET-10 ; `409` d'un canal enregistré
    inaccessible ou archivé, ou d'un nom pris par un canal que l'app ne voit pas ; `502` si
    Slack ou HubSpot est indisponible, ou si HubSpot refuse l'identifiant du canal créé.
    """
    slack = client_actif()
    hubspot = HubSpotClient()
    resynchronisation = await synchronisation_action.resynchroniser_avant(
        db,
        etude_id=etude_id,
        action=synchronisation_action.ACTION_CANAL_SLACK,
        principal=principal,
        hubspot=hubspot,
        request=request,
    )
    # Validée seule : un refus de Slack ou de HubSpot qui suit n'annule que le geste.
    await run_in_threadpool(db.commit)
    modele = resynchronisation.modele
    deal_id = modele.etude.hubspot_deal_id
    # Déjà lue par la resynchronisation, sur ce même client : rien n'est relu.
    proprietes = etudes.proprietes_transaction(await etudes.lire_transaction(hubspot, deal_id))

    canal_id = texte_hubspot(proprietes, PROPRIETE_SLACK_INTERVENANT)
    if canal_id is not None:
        canal, cree = await _reprendre(slack, canal_id), False
    else:
        canal, cree = await _creer(slack, nom_canal(modele.etude.numero))

    resultat: ResultatCanal | None = None

    def _journaliser() -> None:
        # Des nombres seulement : ni nom, ni e-mail, ni identifiant Slack (MET-18).
        bilan = (
            {"abouti": False}
            if resultat is None
            else {
                "abouti": True,
                "invites": resultat.invites,
                "deja_membres": resultat.deja_membres,
                "introuvables": len(resultat.introuvables),
                "non_invites": len(resultat.non_invites),
            }
        )
        audit.enregistrer_membre(
            db,
            principal,
            action=audit.ACTION_SLACK_CANAL_INTERVENANTS,
            cible_type=audit.CIBLE_ETUDE,
            cible_id=str(etude_id),
            details={"numero": modele.etude.numero, "canal": canal.nom, "cree": cree, **bilan},
            request=request,
        )
        db.commit()

    # Un canal créé est journalisé même si la suite échoue : il existe dans Slack.
    try:
        if canal_id is None:
            await _enregistrer(hubspot, deal_id, canal)
        contact_ids = list(
            dict.fromkeys(
                intervenant.hubspot_contact_id for intervenant in modele.personnes.intervenants
            )
        )
        chef, intervenants = await ensemble(
            _chef_de_projet(hubspot, proprietes), _intervenants(hubspot, contact_ids)
        )
        resultat = await _inviter(slack, canal, cree, [*chef, *intervenants])
    finally:
        if cree or resultat is not None:
            await run_in_threadpool(_journaliser)
    return resultat
