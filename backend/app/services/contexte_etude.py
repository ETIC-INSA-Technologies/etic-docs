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
  `services/roles_hubspot.py` : « Client.e » désigne le *client*, « Signataire » le signataire
  des documents. Aucun libellé n'apparaît ici, seulement des rôles métier.

La synchronisation n'est pas faite ici : ce service **agrège**, il n'autorise rien. Avant une
action — génération, phasage, rétribution —, l'appelant passe par
`services/synchronisation_action.py` (MET-10), qui resynchronise le JSON et refuse l'action si
HubSpot est indisponible ou si l'étude est incohérente avec sa transaction ; l'agrégation, elle,
nomme une source indisponible plutôt que d'échouer (NFR-06).
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.asynchrone import ensemble
from app.core.constants import (
    OBJET_HUBSPOT_CONTACT,
    OBJET_HUBSPOT_ENTREPRISE,
    OBJET_HUBSPOT_TRANSACTION,
    OBJETS_HUBSPOT_PAR_PROVENANCE,
    PROVENANCE_INTERVENANT,
)
from app.integrations.annuaire import CHAMPS_CONTACT_ETIC, AnnuaireClient, Officiers
from app.integrations.base import (
    SERVICE_ANNUAIRE,
    SERVICE_HUBSPOT,
    IntegrationError,
    reponse_hors_contrat,
)
from app.integrations.hubspot import (
    PROPRIETE_CIVILITE_CONTACT,
    PROPRIETES_CONTACT_GENERATION,
    ContactAssocie,
    EntrepriseAssociee,
    HubSpotClient,
    options_propriete,
)
from app.models import Etude
from app.schemas.contexte import (
    ContactHubSpot,
    ContexteEtude,
    ContexteIntervenant,
    EntrepriseHubSpot,
    Officier,
    OfficiersAnnuaire,
    PosteAnnuaire,
    TransactionHubSpot,
)
from app.schemas.etude import EtudeJsonOut, EtudeOut
from app.schemas.etude_json import EtudeJsonV7
from app.services import (
    avenants,
    coherence_json,
    documents,
    etudes,
    etudes_json,
    parametres,
    resolution_balises,
    roles_hubspot,
)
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
        raise reponse_hors_contrat(
            SERVICE_ANNUAIRE, "GET /directory/officers", "DIRECTORY_API.md non respecté"
        ) from exc


def contacts_par_role(bruts: list[ContactAssocie]) -> list[ContactHubSpot]:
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


def _etude_et_json(
    etude: Etude, resynchronisation: etudes_json.Resynchronisation
) -> tuple[EtudeOut, EtudeJsonOut]:
    """Part base du contexte : l'étude et son JSON, tels que les sert l'admin. La ligne et le
    modèle déjà validé de la resynchronisation servent tels quels : ni seconde lecture de
    `etudes_json`, ni seconde validation du payload. Seule la fraîcheur lit encore la base
    (son seuil est un paramètre)."""
    return etudes.sortie(etude), etudes_json.sortie(
        resynchronisation.ligne, resynchronisation.modele
    )


async def agreger(
    db: Session,
    *,
    etude_id: int,
    hubspot: HubSpotClient,
    resynchronisation: etudes_json.Resynchronisation,
) -> ContexteEtude:
    """Agrège le contexte complet d'une étude (GEN-01).

    Les quatre lectures externes — transaction, contacts et entreprise dans HubSpot, officiers
    dans l'annuaire — sont indépendantes : lancées **ensemble**, le contexte attend la plus
    lente et non leur somme. L'indisponibilité d'une source n'empêche pas de servir l'autre :
    chaque défaillance est nommée dans `sources_indisponibles` et journalisée avec son service
    (NFR-06, NFR-08). Une erreur qui n'est pas une indisponibilité (`IntegrationError`) est un
    défaut du code : elle est levée.

    Seule la génération l'appelle, après sa resynchronisation (MET-10). `hubspot` : le client
    de cette resynchronisation, qui a gardé la transaction, ses entreprises et ses associations
    de contacts : elles ne sont pas relues (`HubSpotClient`). `resynchronisation` : son JSON est
    repris tel quel, sans relire la ligne (`_etude_et_json`).
    """
    etude = await run_in_threadpool(etudes.obtenir, db, etude_id)
    sources_indisponibles: list[str] = []

    transaction: TransactionHubSpot | None = None
    contacts: list[ContactHubSpot] = []
    entreprise: EntrepriseHubSpot | None = None

    # `return_exceptions` : une lecture en échec n'abandonne pas les autres en vol, dont
    # l'exception finirait en « Task exception was never retrieved » ; chaque résultat est jugé
    # ci-dessous, source par source.
    objet, contacts_bruts, entreprise_brute, officiers_bruts = await asyncio.gather(
        hubspot.transaction(etude.hubspot_deal_id),
        hubspot.contacts_associes(etude.hubspot_deal_id),
        hubspot.entreprise_associee(etude.hubspot_deal_id),
        AnnuaireClient().officiers(),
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
            extra={**erreur.contexte_journal, "etude_id": etude.id},
        )
    else:
        proprietes = dict((objet.get("properties") or {}) if isinstance(objet, dict) else {})
        transaction = TransactionHubSpot(
            hubspot_deal_id=etude.hubspot_deal_id,
            dealname=proprietes.get("dealname"),
            proprietes=proprietes,
        )
        contacts = contacts_par_role(contacts_bruts)  # type: ignore[arg-type]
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
            extra={**erreur.contexte_journal, "etude_id": etude.id},
        )

    etude_out, json_etude = await run_in_threadpool(_etude_et_json, etude, resynchronisation)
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
    return {nom: table for nom in noms if (table := options_propriete(definitions, nom))}


def _noms_par_objet(requises: Mapping[str, set[str]]) -> dict[str, set[str]]:
    """Noms du portail à lire, par objet HubSpot : les provenances d'un même objet (client,
    signataire, payeur et intervenant pour `contacts`) partagent une lecture, donc ses noms."""
    noms_par_objet: dict[str, set[str]] = {}
    for provenance, demandes in requises.items():
        noms_par_objet.setdefault(OBJETS_HUBSPOT_PAR_PROVENANCE[provenance], set()).update(demandes)
    return noms_par_objet


def noms_portail_intervenant(requises: Mapping[str, set[str]]) -> tuple[str, ...]:
    """Noms du portail que `proprietes_portail` lirait sur le contact de l'intervenant — ceux de
    tous les contacts, qu'une même lecture groupée sert —, ou `()` si aucune balise ne désigne
    l'intervenant. Lus avec lui par `agreger_intervenant`, en un seul appel."""
    if PROVENANCE_INTERVENANT not in requises:
        return ()
    return tuple(sorted(_noms_par_objet(requises).get(OBJET_HUBSPOT_CONTACT, ())))


async def proprietes_portail(
    contexte: ContexteEtude,
    requises: Mapping[str, set[str]],
    *,
    hubspot_contact_id: str | None = None,
    hubspot: HubSpotClient | None = None,
    contacts_lus: Mapping[str, Mapping[str, Any]] | None = None,
) -> ProprietesPortail:
    """Lit sur le portail les propriétés que les balises d'un type désignent (§15.15).

    `requises` vient de `resolution_balises.proprietes_requises` : par provenance, les noms du
    portail à lire, et rien de plus (NFR-05). Une lecture groupée par objet — la transaction, son
    entreprise, les contacts (client, signataire, payeur et intervenant du document ensemble) —
    plus les définitions des objets concernés, pour imprimer le libellé d'une option plutôt que
    sa valeur interne. Tout est lancé **ensemble**.

    Les contacts lus sont ceux qui tiennent un rôle demandé : la résolution choisit ensuite le
    contact **unique** du rôle, ou dit pourquoi il n'y en a pas (`resolution_balises._contact`).
    `contacts_lus` : contacts dont ces propriétés ont déjà été lues — l'intervenant, avec son
    identité (`agreger_intervenant`) —, repris tels quels et non relus.

    ⚠️ Comme le contexte intervenant, rien de ce qui sort d'ici n'est persisté ni journalisé
    (MET-18, NFR-05) : la structure vit le temps de la génération. HubSpot indisponible :
    `IntegrationError` (`502`), sauf pour les **définitions** — un accès refusé à leur lecture
    (`403`) imprime la valeur interne d'une option plutôt que de bloquer la génération.
    """
    if not requises:
        return ProprietesPortail()
    client = hubspot or HubSpotClient()

    noms_par_objet = _noms_par_objet(requises)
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
    lus = dict(contacts_lus or {})
    a_lire = [identifiant for identifiant in dict.fromkeys(contact_ids) if identifiant not in lus]

    async def definitions(objet: str) -> dict[str, dict[str, Any]]:
        try:
            return await client.definitions_proprietes(objet, depuis_cache=True)
        except IntegrationError as erreur:
            if not erreur.acces_refuse:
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
        client.proprietes_portail(OBJET_HUBSPOT_CONTACT, a_lire, noms(OBJET_HUBSPOT_CONTACT)),
        *(definitions(objet) for objet in objets),
    )
    return ProprietesPortail(
        transaction=lu_transaction.get(deal_id or "", {}),
        entreprise=lu_entreprise.get(entreprise_id or "", {}),
        contacts={**lu_contacts, **lus},
        options={
            objet: _options(definitions_objet, noms_par_objet[objet])
            for objet, definitions_objet in zip(objets, lues, strict=True)
        },
    )


# --- Contacts ETIC (GEN-19, MET-18) ------------------------------------------------------


def _texte(brut: Any) -> str | None:
    """Valeur de l'annuaire en texte, ou `None` si elle est absente ou vide."""
    if not isinstance(brut, (str, int)) or isinstance(brut, bool):
        return None
    return str(brut).strip() or None


def _membre_etic(brut: dict[str, Any]) -> resolution_balises.MembreEtic:
    """Membre de l'annuaire (`CHAMPS_CONTACT_ETIC`) → contact ETIC. Un poste hors contrat
    (`position` qui n'est pas un objet) vaut non renseigné : la génération le refuse comme
    manquant, ce qui dit où regarder.

    Pas `_officier` : un officier hors contrat rend l'annuaire indisponible (son poste exige
    les quatre champs de `PosteAnnuaire`), un contact ETIC n'a besoin que du libellé du poste,
    et chaque valeur vide y vaut absente (`_texte`). Les champs imprimés, eux, sont communs
    (`resolution_balises._CHAMPS_MEMBRE`)."""
    poste = brut.get("position")
    return resolution_balises.MembreEtic(
        prenom=_texte(brut.get("first_name")),
        nom=_texte(brut.get("last_name")),
        nom_affiche=_texte(brut.get("display_name")),
        genre=_texte(brut.get("gender")),
        poste=_texte(poste.get("name")) if isinstance(poste, dict) else None,
        email=_texte(brut.get("email")),
        telephone=_texte(brut.get("phone")),
        id=_texte(brut.get("id")),
    )


async def _lire_membre_etic(
    owner_id: str, *, hubspot: HubSpotClient, annuaire: AnnuaireClient
) -> resolution_balises.MembreEtic | str:
    """Propriétaire HubSpot → utilisateur → membre ETIC Members, ou le motif du manque.

    Un refus d'accès (`403`) de HubSpot ou de l'annuaire est un motif, pas une panne : il se
    corrige dans un réglage, et le dire vaut mieux que « réessayez ». Toute autre erreur de
    HubSpot est levée (`502`, comme pour le reste du contexte) ; celle de l'annuaire est un motif
    d'indisponibilité, comme pour les officiers (NFR-06).
    """
    try:
        proprietaire = await hubspot.proprietaire(owner_id)
    except IntegrationError as erreur:
        if not erreur.acces_refuse:
            raise
        return resolution_balises.MOTIF_HUBSPOT_REFUSE
    if proprietaire is None:
        return resolution_balises.MOTIF_PROPRIETAIRE_INCONNU
    if proprietaire.user_id is None:
        return resolution_balises.MOTIF_UTILISATEUR_INACTIF
    try:
        brut = await annuaire.chercher_par_hubspot_id(
            proprietaire.user_id, champs=CHAMPS_CONTACT_ETIC
        )
    except IntegrationError as erreur:
        # Ni identifiant ni valeur au journal : seulement le service et le code (NFR-05).
        logger.warning(
            "contact ETIC non lu : annuaire ETIC Members en échec",
            extra={**erreur.contexte_journal, "status": erreur.status},
        )
        if erreur.acces_refuse:
            return resolution_balises.MOTIF_ANNUAIRE_REFUSE
        return resolution_balises.MOTIF_ANNUAIRE_INDISPONIBLE
    if brut is None:
        return resolution_balises.MOTIF_SANS_MEMBRE
    return _membre_etic(brut)


async def lire_contacts_etic(
    contexte: ContexteEtude,
    roles: set[str],
    *,
    hubspot: HubSpotClient | None = None,
    annuaire: AnnuaireClient | None = None,
) -> resolution_balises.ContactsEtic:
    """Les contacts ETIC que les balises d'un type emploient (GEN-19) : `roles` vient de
    `resolution_balises.contacts_etic_requis`. Sans rôle, rien n'est lu.

    Chaque contact est désigné sur la transaction par une propriété (`PROPRIETES_CONTACTS_ETIC`)
    lue **avec elle** — aucun appel de plus —, qui contient un identifiant de propriétaire.
    Par propriétaire distinct, en parallèle : `GET /crm/owners/2026-09/{id}` (son utilisateur), puis
    le membre de l'annuaire dont `hubspot_id` est cet utilisateur, avec son e-mail et son
    téléphone. Deux contacts tenus par la même personne ne la lisent qu'une fois.

    `COORDONNEES_PRESIDENT` parmi les rôles : le président en poste est relu dans l'annuaire avec
    son e-mail et son téléphone (`GET /directory/officers`, mêmes champs et même scope contact),
    en même temps que les contacts ETIC.

    ⚠️ Comme le contexte intervenant, rien de ce qui sort d'ici n'est persisté ni journalisé
    (MET-18, NFR-05) : la fonction ne prend pas de `Session`, et ne journalise ni identifiant ni
    valeur. HubSpot indisponible : `IntegrationError` (`502`).
    """
    client_annuaire = annuaire or AnnuaireClient()
    president = resolution_balises.COORDONNEES_PRESIDENT in roles
    roles = roles - {resolution_balises.COORDONNEES_PRESIDENT}
    contacts, coordonnees = await ensemble(
        _lire_contacts_designes(contexte, roles, hubspot=hubspot, annuaire=client_annuaire),
        lire_coordonnees_president(client_annuaire) if president else _rien(),
    )
    if coordonnees is None:
        return contacts
    membres, manques = dict(contacts.membres), dict(contacts.manques)
    if isinstance(coordonnees, str):
        manques[resolution_balises.COORDONNEES_PRESIDENT] = coordonnees
    else:
        membres[resolution_balises.COORDONNEES_PRESIDENT] = coordonnees
    return resolution_balises.ContactsEtic(membres=membres, manques=manques)


async def _rien() -> None:
    return None


async def lire_photos(
    contacts: resolution_balises.ContactsEtic,
    proprietaires: set[str],
    *,
    annuaire: AnnuaireClient | None = None,
) -> resolution_balises.ContactsEtic:
    """Les contacts ETIC, chacun des `proprietaires` (rôles, `COORDONNEES_PRESIDENT`) complété de
    `a_photo` (GEN-19) : lu par son identifiant (`has_photo`, scope `directory.photo`), en
    parallèle, et seulement pour les membres dont le **template** porte la photo — un template
    sans photo n'exige pas ce scope.

    Un refus ou une panne de l'annuaire fait du membre un manque (`MOTIF_ANNUAIRE_REFUSE`,
    `MOTIF_ANNUAIRE_INDISPONIBLE`) : le template attend sa photo, la génération dit pourquoi elle
    ne l'a pas. Ni identifiant ni valeur au journal (NFR-05).
    """
    lus = {
        cle: membre
        for cle, membre in contacts.membres.items()
        if cle in proprietaires and membre.id is not None
    }
    if not lus:
        return contacts
    client = annuaire or AnnuaireClient()
    reponses = await asyncio.gather(
        *(client.a_une_photo(membre.id or "") for membre in lus.values()), return_exceptions=True
    )
    membres, manques = dict(contacts.membres), dict(contacts.manques)
    for (cle, membre), reponse in zip(lus.items(), reponses, strict=True):
        if isinstance(reponse, IntegrationError):
            logger.warning(
                "photo de contact ETIC non lue : annuaire ETIC Members en échec",
                extra={**reponse.contexte_journal, "status": reponse.status},
            )
            del membres[cle]
            manques[cle] = (
                resolution_balises.MOTIF_ANNUAIRE_REFUSE
                if reponse.acces_refuse
                else resolution_balises.MOTIF_ANNUAIRE_INDISPONIBLE
            )
        elif isinstance(reponse, BaseException):
            raise reponse
        else:
            membres[cle] = dataclasses.replace(membre, a_photo=reponse)
    return resolution_balises.ContactsEtic(membres=membres, manques=manques)


def lire_contexte_generation(
    db: Session, etude: Etude, *, lus: parametres.Lus = None
) -> resolution_balises.ContexteGeneration:
    """Ce que la génération lit en base pour les balises (`ContexteGeneration`) : les durées de
    recette et le délai de validité d'une proposition (ADM-04), le dernier avenant et le dernier
    bon de commande rectificatif signés au document d'origine de l'étude (§15.14, §15.27), les
    livrables qu'un PVFR envoyé ou signé valide (§15.29). Lu
    avec les contrôles, avant la copie ; la préparation y ajoute ce qui tient au document
    généré, sa référence et le numéro de son intervenant (§15.29).

    `lus` : les réglages que la préparation a déjà lus ensemble (`parametres.CLES_GENERATION`) ;
    omis, les trois sont lus ici, en une lecture."""
    if lus is None:
        lus = parametres.valeurs(db, parametres.CLES_GENERATION)
    dernier_avenant, dernier_rectificatif = avenants.modifications_signees(db, etude)
    return resolution_balises.ContexteGeneration(
        duree_recette_intermediaire_semaines=parametres.duree_recette_intermediaire_semaines(
            db, lus=lus
        ),
        duree_recette_finale_semaines=parametres.duree_recette_finale_semaines(db, lus=lus),
        delai_validite_proposition_jours=parametres.delai_validite_proposition_jours(db, lus=lus),
        dernier_avenant=dernier_avenant,
        dernier_rectificatif=dernier_rectificatif,
        livrables_avec_pvfr=documents.livrables_avec_pvfr(db, etude),
    )


async def lire_coordonnees_president(
    annuaire: AnnuaireClient,
) -> resolution_balises.MembreEtic | str:
    """Le président en poste, avec ses coordonnées (`CHAMPS_CONTACT_ETIC`), ou le motif du manque
    — siège vacant, scope contact refusé (`403`), annuaire en échec. Ni identifiant ni valeur au
    journal (NFR-05)."""
    try:
        officiers = await annuaire.officiers(champs=CHAMPS_CONTACT_ETIC)
    except IntegrationError as erreur:
        logger.warning(
            "coordonnées du président non lues : annuaire ETIC Members en échec",
            extra={**erreur.contexte_journal, "status": erreur.status},
        )
        if erreur.acces_refuse:
            return resolution_balises.MOTIF_ANNUAIRE_REFUSE
        return resolution_balises.MOTIF_ANNUAIRE_INDISPONIBLE
    if not isinstance(officiers.president, dict):
        return resolution_balises.MOTIF_POSTE_VACANT
    return _membre_etic(officiers.president)


async def _lire_contacts_designes(
    contexte: ContexteEtude,
    roles: set[str],
    *,
    hubspot: HubSpotClient | None,
    annuaire: AnnuaireClient,
) -> resolution_balises.ContactsEtic:
    """Les contacts ETIC désignés sur la transaction (`PROPRIETES_CONTACTS_ETIC`)."""
    if not roles or contexte.transaction is None:
        return resolution_balises.ContactsEtic()
    proprietes = contexte.transaction.proprietes
    manques: dict[str, str] = {}
    owners: dict[str, str] = {}
    for role in sorted(roles):
        owner_id = _texte(proprietes.get(resolution_balises.PROPRIETES_CONTACTS_ETIC[role]))
        if owner_id is None:
            manques[role] = resolution_balises.MOTIF_PROPRIETE_VIDE
        else:
            owners[role] = owner_id

    client_hubspot = hubspot or HubSpotClient()
    client_annuaire = annuaire or AnnuaireClient()
    distincts = sorted(set(owners.values()))
    lus = await ensemble(
        *(
            _lire_membre_etic(owner_id, hubspot=client_hubspot, annuaire=client_annuaire)
            for owner_id in distincts
        )
    )
    par_owner = dict(zip(distincts, lus, strict=True))
    membres: dict[str, resolution_balises.MembreEtic] = {}
    for role, owner_id in owners.items():
        lu = par_owner[owner_id]
        if isinstance(lu, str):
            manques[role] = lu
        else:
            membres[role] = lu
    return resolution_balises.ContactsEtic(membres=membres, manques=manques)


# --- Contexte intervenant (GEN-07, MET-18) ---------------------------------------------


@dataclass(frozen=True, slots=True)
class IntervenantLu:
    """L'intervenant d'un document (GEN-07), et les propriétés du portail que les balises
    désignent sur son contact (§15.15), lues dans la même lecture groupée — sous leur nom du
    portail, vides si aucune n'est demandée (`noms_portail_intervenant`)."""

    contexte: ContexteIntervenant
    portail: dict[str, Any]


async def agreger_intervenant(
    modele: EtudeJsonV7,
    *,
    hubspot_contact_id: str,
    hubspot: HubSpotClient | None = None,
    noms_portail: tuple[str, ...] = (),
) -> IntervenantLu:
    """Les données de **l'intervenant** d'un document (GEN-07), depuis le JSON d'étude `modele`.

    Trois provenances, et c'est ce qui permet ensuite de dire où corriger une donnée
    manquante : l'identité vient des propriétés du **contact HubSpot**
    (`PROPRIETES_CONTACT_GENERATION`), le total de ses **JEH** du JSON d'étude écrit par
    l'analyse du phasage, le **taux de rétribution** de la fenêtre « Rétribution » de la carte
    (GEN-08). Ses **phases**, la résolution des balises les calcule depuis le JSON d'étude
    (`resolution_balises`, liste `intervenant.phases`).

    Ne dépend que du JSON d'étude et du contact : la génération le lance en même temps que le
    contexte d'étude. `noms_portail` : propriétés du portail que les balises désignent sur ce
    contact (§15.15), lues **dans le même appel** que son identité — le même contact, une seule
    lecture groupée (`HubSpotClient.contacts_et_portail`) ; rien n'est demandé de plus que ce
    que les deux lectures séparées demandaient.

    ⚠️ **Rien de ce qui sort d'ici n'est persisté** (MET-18, NFR-05). La fonction ne prend pas
    de `Session` : elle ne peut pas écrire. Elle ne journalise rien — un `logger.info` qui
    citerait une adresse ou un numéro de sécurité sociale les recopierait hors de HubSpot. Le
    contexte vit le temps de la génération, et seul le **document sur le Drive** en garde
    trace. Aucune route d'API ne renvoie ce modèle : il n'est lisible que depuis la génération.

    Le contact doit être un **intervenant de l'étude** (MET-16) : un contact absent du bloc
    Personnes est refusé avant toute lecture, par le contrôle que partage l'import
    (`documents.intervenant_de_l_etude`, `422 intervenant_hors_etude`) — pas complété à blanc :
    générer un récapitulatif de mission pour quelqu'un qui n'intervient pas sur l'étude n'a pas
    de sens.

    HubSpot indisponible : `IntegrationError`, donc `502` (NFR-06). Contrairement à
    `agreger`, aucune dégradation partielle ici — un document intervenant sans identité ne
    doit pas être produit, et la resynchronisation préalable (MET-10) a de toute façon déjà
    exigé que HubSpot réponde.
    """
    intervenant = documents.intervenant_de_l_etude(modele, hubspot_contact_id)

    client = hubspot or HubSpotClient()
    identites, portail = await client.contacts_et_portail(
        [hubspot_contact_id], proprietes=PROPRIETES_CONTACT_GENERATION, noms_portail=noms_portail
    )
    proprietes = identites.get(hubspot_contact_id, {})

    total_jeh = next(
        (
            ligne.nb_jeh
            for ligne in modele.totaux.jeh_par_intervenant
            if ligne.hubspot_contact_id == hubspot_contact_id
        ),
        0,
    )
    contexte = ContexteIntervenant(
        hubspot_contact_id=hubspot_contact_id,
        civilite=coherence_json.texte_hubspot(proprietes, PROPRIETE_CIVILITE_CONTACT),
        prenom=coherence_json.texte_hubspot(proprietes, "firstname"),
        nom=coherence_json.texte_hubspot(proprietes, "lastname"),
        email=coherence_json.texte_hubspot(proprietes, "email"),
        adresse=coherence_json.texte_hubspot(proprietes, "adresse"),
        code_postal=coherence_json.texte_hubspot(proprietes, "code_postal"),
        date_naissance=coherence_json.texte_hubspot(proprietes, "date_of_birth"),
        nationalite=coherence_json.texte_hubspot(proprietes, "nationalite"),
        numero_securite_sociale=coherence_json.texte_hubspot(proprietes, "n__de_securite_social"),
        nb_jeh=total_jeh,
        taux_retribution=intervenant.taux_retribution,
    )
    return IntervenantLu(contexte=contexte, portail=portail.get(hubspot_contact_id, {}))
