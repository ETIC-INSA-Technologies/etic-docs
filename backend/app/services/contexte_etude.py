"""Contexte d'étude agrégé — GEN-01 (cahier §5.5).

Assemble, pour une étude, tout ce que la génération de documents remplace
dans un template : la **transaction** HubSpot, ses **contacts avec leurs rôles métier**
(§5.2), l'**entreprise** associée (INT-01), le **JSON d'étude** et les **officiers** de
l'annuaire ETIC Members (AUTH-07). Le contrat de sortie est `schemas/contexte.py`, écrit
avant l'agrégation : le référentiel des balises (ADM-03) se définit contre lui. Seul le poste
des officiers y a changé, pour suivre la forme réelle de l'annuaire (objet, non chaîne).

Deux règles gouvernent l'implémentation :

- **NFR-06** — une source externe indisponible ne fait pas échouer le contexte en bloc :
  elle est nommée dans `sources_indisponibles` et ses champs restent nuls. Aucune valeur
  par défaut n'est inventée — un nom de président par défaut finirait imprimé dans une
  convention signée.
- **Contrat d'ETIC Members** — les officiers sont lus dans la forme exacte de l'annuaire
  (`DIRECTORY_API.md`, `ExtDirectoryMember`) ; une réponse qui s'en écarte est traitée comme une
  **indisponibilité** de l'annuaire (NFR-06), jamais comme un `500` ni comme un siège vacant.
- **MET-03** — les libellés d'association HubSpot sont traduits **exclusivement** par
  `services/roles_hubspot.py`. Le nom interne `signataire` désigne le *client* et le
  signataire des documents porte `signataire_decideur` : aucun de ces noms n'apparaît ici.

La synchronisation n'est pas faite ici : ce service **agrège**, il n'autorise rien. Avant une
action — génération, phasage, rétribution —, l'appelant passe par
`services/synchronisation_action.py` (MET-10), qui resynchronise le JSON et refuse l'action si
HubSpot est indisponible ou si l'étude est incohérente avec sa transaction. Agréger reste
possible dans les deux cas : la consultation ne produit aucun document (NFR-06).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.constants import (
    OBJET_HUBSPOT_CONTACT,
    OBJET_HUBSPOT_ENTREPRISE,
    OBJET_HUBSPOT_TRANSACTION,
    OBJETS_HUBSPOT_PAR_PROVENANCE,
    PROVENANCE_INTERVENANT,
)
from app.core.errors import champ_refuse
from app.integrations.annuaire import AnnuaireClient, Officiers
from app.integrations.base import SERVICE_ANNUAIRE, SERVICE_HUBSPOT, IntegrationError
from app.integrations.hubspot import (
    PROPRIETES_CONTACT_GENERATION,
    ContactAssocie,
    EntrepriseAssociee,
    HubSpotClient,
)
from app.models import Etude
from app.schemas.contexte import (
    ContactHubSpot,
    ContexteEtude,
    ContexteIntervenant,
    EntrepriseHubSpot,
    Officier,
    OfficiersAnnuaire,
    PhaseIntervenant,
    PosteAnnuaire,
    TransactionHubSpot,
)
from app.schemas.etude import EtudeJsonOut, EtudeOut
from app.services import coherence_json, etudes, etudes_json, resolution_balises, roles_hubspot
from app.services.resolution_balises import ProprietesPortail

logger = logging.getLogger(__name__)


def _poste(brut: Any) -> PosteAnnuaire | None:
    """`position` de l'annuaire : `{code, name, category, is_board}`, ou `null` sans mandat."""
    if brut is None:
        return None
    if not isinstance(brut, dict):
        raise ValueError("`position` doit être un objet {code, name, category, is_board}")
    return PosteAnnuaire(
        code=brut.get("code"),
        libelle=brut.get("name"),
        categorie=brut.get("category"),
        membre_du_ca=brut.get("is_board"),
    )


def _officier(brut: Any) -> Officier | None:
    """Traduit un membre de l'annuaire en officier du contexte (AUTH-07).

    Un siège vacant vaut `None` — c'est une valeur **normale**, pas une erreur. Les clés lues
    sont celles de `CHAMPS_OFFICIERS`, dans la forme de `ExtDirectoryMember` ; aucune n'est
    inventée. Un siège qui n'est ni `null` ni un objet, ou un champ hors contrat, lève
    `ValueError` (dont `ValidationError`) : ce n'est pas un siège vacant.
    """
    if brut is None:
        return None
    if not isinstance(brut, dict):
        raise ValueError("un siège d'officier doit être un membre ou `null`")
    return Officier(
        membre_id=None if brut.get("id") is None else str(brut["id"]),
        prenom=brut.get("first_name"),
        nom=brut.get("last_name"),
        nom_affiche=brut.get("display_name"),
        genre=brut.get("gender"),
        poste=_poste(brut.get("position")),
    )


def _officiers(brut: Officiers) -> OfficiersAnnuaire:
    """Les trois sièges d'AUTH-07 — `IntegrationError` si la réponse sort du contrat.

    Une réponse mal formée n'est pas une erreur du contexte : c'est l'annuaire qui ne tient pas
    son contrat, exactement comme s'il ne répondait pas. Elle suit donc le chemin de
    l'indisponibilité (NFR-06) au lieu de faire répondre `500` au contexte entier.
    """
    try:
        return OfficiersAnnuaire(
            president=_officier(brut.president),
            secretaire_general=_officier(brut.secretary_general),
            tresorier=_officier(brut.treasurer),
        )
    except (ValidationError, ValueError) as exc:
        raise IntegrationError(
            SERVICE_ANNUAIRE,
            "invalid_response",
            "Réponse de GET /directory/officers hors contrat (DIRECTORY_API.md).",
        ) from exc


def _contacts(bruts: list[ContactAssocie]) -> list[ContactHubSpot]:
    """Contacts associés, **un par rôle métier résolu** (§5.2).

    Un contact portant deux libellés connus (client et payeur, cas courant) apparaît deux
    fois, une par rôle : la génération cherche « le payeur », pas « le contact n°3 ». Un
    contact dont aucun libellé n'est connu d'ETIC Docs est conservé une fois, `role_metier`
    à `null` : il existe dans HubSpot, et le masquer donnerait un contexte faussement
    complet.
    """
    resultat: list[ContactHubSpot] = []
    for contact in bruts:
        roles = [
            role
            for role in (roles_hubspot.role_metier_connu(libelle) for libelle in contact.libelles)
            if role is not None
        ]
        for role in dict.fromkeys(roles) or [None]:
            resultat.append(
                ContactHubSpot(
                    hubspot_contact_id=contact.contact_id,
                    role_metier=role,
                    proprietes=dict(contact.proprietes),
                )
            )
    return resultat


def _entreprise(brute: EntrepriseAssociee | None) -> EntrepriseHubSpot | None:
    if brute is None:
        return None
    proprietes = dict(brute.proprietes)
    return EntrepriseHubSpot(
        hubspot_company_id=brute.entreprise_id,
        nom=proprietes.get("name"),
        proprietes=proprietes,
    )


def _etude_et_json(db: Session, etude: Etude) -> tuple[EtudeOut, EtudeJsonOut | None]:
    """Part base du contexte : l'étude et son JSON, tels que les sert l'admin."""
    ligne = etudes_json.chercher(db, etude.id)
    return etudes.sortie(etude), None if ligne is None else etudes_json.sortie(ligne)


async def agreger(
    db: Session,
    *,
    etude_id: int,
    hubspot: HubSpotClient | None = None,
    annuaire: AnnuaireClient | None = None,
) -> ContexteEtude:
    """Agrège le contexte complet d'une étude (GEN-01).

    Les quatre lectures externes — transaction, contacts et entreprise dans HubSpot, officiers
    dans l'annuaire — sont indépendantes : lancées **ensemble**, le contexte attend la plus
    lente et non leur somme. L'indisponibilité d'une source n'empêche pas de servir l'autre :
    chaque défaillance est nommée dans `sources_indisponibles` et journalisée avec son service
    (NFR-06, NFR-08). Une erreur qui n'est pas une indisponibilité (`IntegrationError`) est un
    défaut du code : elle est levée.

    `hubspot` : le client de l'action — la génération passe celui de sa resynchronisation, dont
    la transaction et les associations de contacts ne sont pas relues (`HubSpotClient`). Les
    clients sont injectables pour les tests.
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    sources_indisponibles: list[str] = []

    transaction: TransactionHubSpot | None = None
    contacts: list[ContactHubSpot] = []
    entreprise: EntrepriseHubSpot | None = None

    client_hubspot = hubspot or HubSpotClient()
    client_annuaire = annuaire or AnnuaireClient()
    # `return_exceptions` : une lecture en échec n'abandonne pas les autres en vol, dont
    # l'exception finirait en « Task exception was never retrieved » ; chaque résultat est jugé
    # ci-dessous, source par source.
    objet, contacts_bruts, entreprise_brute, officiers_bruts = await asyncio.gather(
        client_hubspot.transaction(etude.hubspot_deal_id),
        client_hubspot.contacts_associes(etude.hubspot_deal_id),
        client_hubspot.entreprise_associee(etude.hubspot_deal_id),
        client_annuaire.officiers(),
        return_exceptions=True,
    )

    try:
        for resultat in (objet, contacts_bruts, entreprise_brute):
            if isinstance(resultat, BaseException):
                raise resultat
    except IntegrationError as erreur:
        sources_indisponibles.append(SERVICE_HUBSPOT)
        logger.warning(
            "contexte d'étude partiel : HubSpot indisponible",
            extra={"service": erreur.service, "code": erreur.code, "etude_id": etude.id},
        )
    else:
        proprietes = dict((objet.get("properties") or {}) if isinstance(objet, dict) else {})
        transaction = TransactionHubSpot(
            hubspot_deal_id=etude.hubspot_deal_id,
            dealname=proprietes.get("dealname"),
            proprietes=proprietes,
        )
        contacts = _contacts(contacts_bruts)  # type: ignore[arg-type]
        entreprise = _entreprise(entreprise_brute)  # type: ignore[arg-type]

    officiers = OfficiersAnnuaire()
    try:
        if isinstance(officiers_bruts, BaseException):
            raise officiers_bruts
        officiers = _officiers(officiers_bruts)
    except IntegrationError as erreur:
        sources_indisponibles.append(SERVICE_ANNUAIRE)
        logger.warning(
            "contexte d'étude partiel : annuaire ETIC Members indisponible",
            extra={"service": erreur.service, "code": erreur.code, "etude_id": etude.id},
        )

    etude_out, json_etude = await run_in_threadpool(_etude_et_json, db, etude)
    return ContexteEtude(
        etude=etude_out,
        json_etude=json_etude,
        transaction=transaction,
        contacts=contacts,
        entreprise=entreprise,
        officiers=officiers,
        genere_le=datetime.now(UTC),
        sources_indisponibles=sources_indisponibles,
    )


# --- Propriétés du portail désignées par les balises (§15.15) ---------------------------


def _options(definitions: dict[str, dict[str, Any]], noms: set[str]) -> dict[str, dict[str, str]]:
    """Valeur interne → libellé, pour celles des propriétés `noms` qui ont des options."""
    options: dict[str, dict[str, str]] = {}
    for nom in noms:
        brutes = (definitions.get(nom) or {}).get("options") or []
        table = {
            str(option["value"]): str(option.get("label") or option["value"])
            for option in brutes
            if isinstance(option, dict) and option.get("value") is not None
        }
        if table:
            options[nom] = table
    return options


async def proprietes_portail(
    contexte: ContexteEtude,
    requises: Mapping[str, set[str]],
    *,
    hubspot_contact_id: str | None = None,
    hubspot: HubSpotClient | None = None,
) -> ProprietesPortail:
    """Lit sur le portail les propriétés que les balises d'un type désignent (§15.15).

    `requises` vient de `resolution_balises.proprietes_requises` : par provenance, les noms du
    portail à lire, et rien de plus (NFR-05). Une lecture groupée par objet — la transaction, son
    entreprise, les contacts (client, signataire, payeur et intervenant du document ensemble) —
    plus les définitions des objets concernés, pour imprimer le libellé d'une option plutôt que
    sa valeur interne. Tout est lancé **ensemble**.

    Les contacts lus sont ceux qui tiennent un rôle demandé : la résolution choisit ensuite le
    contact **unique** du rôle, ou dit pourquoi il n'y en a pas (`resolution_balises._contact`).

    ⚠️ Comme le contexte intervenant, rien de ce qui sort d'ici n'est persisté ni journalisé
    (MET-18, NFR-05) : la structure vit le temps de la génération. HubSpot indisponible :
    `IntegrationError` (`502`), sauf pour les **définitions** — un accès refusé à leur lecture
    (`403`) imprime la valeur interne d'une option plutôt que de bloquer la génération.
    """
    if not requises:
        return ProprietesPortail()
    client = hubspot or HubSpotClient()

    noms_par_objet: dict[str, set[str]] = {}
    for provenance, demandes in requises.items():
        noms_par_objet.setdefault(OBJETS_HUBSPOT_PAR_PROVENANCE[provenance], set()).update(demandes)
    objets = sorted(noms_par_objet)

    def noms(objet: str) -> tuple[str, ...]:
        return tuple(sorted(noms_par_objet.get(objet, ())))

    # Un identifiant n'est lu que si l'objet est demandé : sans nom, la lecture n'a pas lieu.
    deal_id = None if contexte.transaction is None else contexte.transaction.hubspot_deal_id
    entreprise_id = None if contexte.entreprise is None else contexte.entreprise.hubspot_company_id
    roles = {role for p in requises if (role := resolution_balises.ROLE_PAR_PROVENANCE.get(p))}
    contact_ids = [
        contact.hubspot_contact_id for contact in contexte.contacts if contact.role_metier in roles
    ]
    if hubspot_contact_id is not None and PROVENANCE_INTERVENANT in requises:
        contact_ids.append(hubspot_contact_id)

    async def definitions(objet: str) -> dict[str, dict[str, Any]]:
        try:
            return await client.definitions_proprietes(objet)
        except IntegrationError as erreur:
            if erreur.status != 403:
                raise
            logger.warning(
                "définitions de propriétés refusées : options imprimées sous leur valeur interne",
                extra={"service": erreur.service, "objet": objet},
            )
            return {}

    lu_transaction, lu_entreprise, lu_contacts, *lues = await asyncio.gather(
        client.proprietes_portail(
            OBJET_HUBSPOT_TRANSACTION, [deal_id] if deal_id else [], noms(OBJET_HUBSPOT_TRANSACTION)
        ),
        client.proprietes_portail(
            OBJET_HUBSPOT_ENTREPRISE,
            [entreprise_id] if entreprise_id else [],
            noms(OBJET_HUBSPOT_ENTREPRISE),
        ),
        client.proprietes_portail(
            OBJET_HUBSPOT_CONTACT, list(dict.fromkeys(contact_ids)), noms(OBJET_HUBSPOT_CONTACT)
        ),
        *(definitions(objet) for objet in objets),
    )
    return ProprietesPortail(
        transaction=lu_transaction.get(deal_id or "", {}),
        entreprise=lu_entreprise.get(entreprise_id or "", {}),
        contacts=lu_contacts,
        options={
            objet: _options(definitions_objet, noms_par_objet[objet])
            for objet, definitions_objet in zip(objets, lues, strict=True)
        },
    )


# --- Contexte intervenant (GEN-07, MET-18) ---------------------------------------------


def _phases_de(payload: Any, hubspot_contact_id: str) -> list[PhaseIntervenant]:
    """Phases sur lesquelles l'intervenant porte des JEH, dans l'ordre du JSON d'étude."""
    phases: list[PhaseIntervenant] = []
    for phase in payload.phases:
        nb_jeh = sum(
            participation.nb_jeh
            for participation in phase.intervenants
            if participation.hubspot_contact_id == hubspot_contact_id
        )
        if nb_jeh:
            phases.append(
                PhaseIntervenant(
                    numero=phase.numero,
                    titre=phase.titre,
                    nb_jeh=nb_jeh,
                    date_debut=phase.date_debut,
                    date_fin=phase.date_fin,
                )
            )
    return phases


async def agreger_intervenant(
    contexte: ContexteEtude,
    *,
    hubspot_contact_id: str,
    hubspot: HubSpotClient | None = None,
) -> ContexteIntervenant:
    """Complète le contexte d'une étude des données de **l'intervenant** d'un document (GEN-07).

    Trois provenances, et c'est ce qui permet ensuite de dire où corriger une donnée
    manquante : l'identité vient des propriétés du **contact HubSpot**
    (`PROPRIETES_CONTACT_GENERATION`), les **phases** et les **JEH** du JSON d'étude écrit par
    l'analyse du phasage, le **taux de rétribution** de la fenêtre ouverte à la génération de
    la proposition commerciale (GEN-08).

    ⚠️ **Rien de ce qui sort d'ici n'est persisté** (MET-18, NFR-05). La fonction ne prend pas
    de `Session` : elle ne peut pas écrire. Elle ne journalise rien — un `logger.info` qui
    citerait une adresse ou un numéro de sécurité sociale les recopierait hors de HubSpot. Le
    contexte vit le temps de la génération, et seul le **document sur le Drive** en garde
    trace. Aucune route d'API ne renvoie ce modèle : il n'est lisible que depuis la génération.

    Le contact doit être un **intervenant de l'étude** (MET-16) : un contact absent du bloc
    Personnes est refusé en `422`, pas complété à blanc — générer un récapitulatif de mission
    pour quelqu'un qui n'intervient pas sur l'étude n'a pas de sens.

    HubSpot indisponible : `IntegrationError`, donc `502` (NFR-06). Contrairement à
    `agreger`, aucune dégradation partielle ici — un document intervenant sans identité ne
    doit pas être produit, et la resynchronisation préalable (MET-10) a de toute façon déjà
    exigé que HubSpot réponde.
    """
    json_etude = contexte.json_etude
    if json_etude is None:
        raise champ_refuse(
            "hubspot_contact_id",
            "Cette étude n'a pas encore de fiche de suivi : aucun intervenant n'y figure.",
            type_="json_etude_absent",
            hubspot_contact_id=hubspot_contact_id,
        )

    payload = json_etude.payload
    intervenant = next(
        (
            personne
            for personne in payload.personnes.intervenants
            if personne.hubspot_contact_id == hubspot_contact_id
        ),
        None,
    )
    if intervenant is None:
        raise champ_refuse(
            "hubspot_contact_id",
            "Ce contact n'est pas intervenant de cette étude.",
            type_="contact_non_intervenant",
            hubspot_contact_id=hubspot_contact_id,
        )

    client = hubspot or HubSpotClient()
    proprietes = (
        await client.contacts([hubspot_contact_id], proprietes=PROPRIETES_CONTACT_GENERATION)
    ).get(hubspot_contact_id, {})

    total_jeh = next(
        (
            ligne.nb_jeh
            for ligne in payload.totaux.jeh_par_intervenant
            if ligne.hubspot_contact_id == hubspot_contact_id
        ),
        0,
    )
    return ContexteIntervenant(
        hubspot_contact_id=hubspot_contact_id,
        civilite=coherence_json.texte_hubspot(proprietes, "civilite"),
        prenom=coherence_json.texte_hubspot(proprietes, "firstname"),
        nom=coherence_json.texte_hubspot(proprietes, "lastname"),
        email=coherence_json.texte_hubspot(proprietes, "email"),
        adresse=coherence_json.texte_hubspot(proprietes, "adresse"),
        code_postal=coherence_json.texte_hubspot(proprietes, "code_postal"),
        date_naissance=coherence_json.texte_hubspot(proprietes, "date_of_birth"),
        nationalite=coherence_json.texte_hubspot(proprietes, "nationalite"),
        numero_securite_sociale=coherence_json.texte_hubspot(proprietes, "n__de_securite_social"),
        phases=_phases_de(payload, hubspot_contact_id),
        nb_jeh=total_jeh,
        taux_retribution=intervenant.taux_retribution,
    )
