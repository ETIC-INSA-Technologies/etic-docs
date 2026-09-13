"""Contexte d'étude agrégé — GEN-01 (cahier §5.5).

Assemble, pour une étude, tout ce que la génération de documents du Lot 2 devra remplacer
dans un template : la **transaction** HubSpot, ses **contacts avec leurs rôles métier**
(§5.2), l'**entreprise** associée (INT-01), le **JSON d'étude** et les **officiers** de
l'annuaire ETIC Members (AUTH-07). Le contrat de sortie est `schemas/contexte.py`, écrit
avant l'agrégation et inchangé depuis : le référentiel des balises (ADM-03) se définit
contre lui.

Deux règles gouvernent l'implémentation :

- **NFR-06** — une source externe indisponible ne fait pas échouer le contexte en bloc :
  elle est nommée dans `sources_indisponibles` et ses champs restent nuls. Aucune valeur
  par défaut n'est inventée — un nom de président par défaut finirait imprimé dans une
  convention signée.
- **MET-03** — les libellés d'association HubSpot sont traduits **exclusivement** par
  `services/roles_hubspot.py`. Le nom interne `signataire` désigne le *client* et le
  signataire des documents porte `signataire_decideur` : aucun de ces noms n'apparaît ici.

La fraîcheur du JSON (MET-10) n'est pas contrôlée ici : ce service **agrège**, il n'autorise
rien. C'est l'action sensible du Lot 2 qui devra appeler `etudes_json.fraicheur` avant de
générer.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.integrations.annuaire import AnnuaireClient, Officiers
from app.integrations.base import SERVICE_ANNUAIRE, SERVICE_HUBSPOT, IntegrationError
from app.integrations.hubspot import ContactAssocie, EntrepriseAssociee, HubSpotClient
from app.models import EtudeJson
from app.schemas.contexte import (
    ContactHubSpot,
    ContexteEtude,
    EntrepriseHubSpot,
    Officier,
    OfficiersAnnuaire,
    TransactionHubSpot,
)
from app.schemas.etude import EtudeJsonOut, EtudeOut
from app.services import etudes, etudes_json, roles_hubspot

logger = logging.getLogger(__name__)


def _officier(brut: dict[str, Any] | None) -> Officier | None:
    """Traduit un membre de l'annuaire en officier du contexte (AUTH-07).

    Un siège vacant vaut `None` — c'est une valeur **normale**, pas une erreur. Les clés
    lues sont celles de `DIRECTORY_API.md` ; aucune n'est inventée.
    """
    if not isinstance(brut, dict):
        return None
    return Officier(
        membre_id=None if brut.get("id") is None else str(brut["id"]),
        prenom=brut.get("first_name"),
        nom=brut.get("last_name"),
        poste=brut.get("position"),
    )


def _officiers(brut: Officiers) -> OfficiersAnnuaire:
    return OfficiersAnnuaire(
        president=_officier(brut.president),
        secretaire_general=_officier(brut.secretary_general),
        tresorier=_officier(brut.treasurer),
    )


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


def _json_out(ligne: EtudeJson) -> EtudeJsonOut:
    return EtudeJsonOut(
        etude_id=ligne.etude_id,
        schema_version=ligne.schema_version,
        payload=etudes_json.modele_valide(ligne),
        fraicheur=etudes_json.fraicheur(ligne),
        updated_at=ligne.updated_at,
    )


async def agreger(
    db: Session,
    *,
    etude_id: int,
    hubspot: HubSpotClient | None = None,
    annuaire: AnnuaireClient | None = None,
    request: Any = None,
) -> ContexteEtude:
    """Agrège le contexte complet d'une étude (GEN-01).

    Les deux sources externes sont indépendantes : l'indisponibilité de l'une n'empêche pas
    de servir l'autre. Chaque défaillance est nommée dans `sources_indisponibles` et
    journalisée avec son service (NFR-06, NFR-08).

    Les clients sont injectables pour les tests ; en production ils sont créés et refermés
    ici.
    """
    etude = etudes.obtenir(db, etude_id)
    sources_indisponibles: list[str] = []

    transaction: TransactionHubSpot | None = None
    contacts: list[ContactHubSpot] = []
    entreprise: EntrepriseHubSpot | None = None

    client_hubspot = hubspot or HubSpotClient()
    try:
        objet = await client_hubspot.transaction(etude.hubspot_deal_id)
        contacts_bruts = await client_hubspot.contacts_associes(etude.hubspot_deal_id)
        entreprise_brute = await client_hubspot.entreprise_associee(etude.hubspot_deal_id)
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
        contacts = _contacts(contacts_bruts)
        entreprise = _entreprise(entreprise_brute)
    finally:
        if hubspot is None:
            await client_hubspot.aclose()

    officiers = OfficiersAnnuaire()
    client_annuaire = annuaire or AnnuaireClient()
    try:
        officiers = _officiers(await client_annuaire.officiers())
    except IntegrationError as erreur:
        sources_indisponibles.append(SERVICE_ANNUAIRE)
        logger.warning(
            "contexte d'étude partiel : annuaire ETIC Members indisponible",
            extra={"service": erreur.service, "code": erreur.code, "etude_id": etude.id},
        )
    finally:
        if annuaire is None:
            await client_annuaire.aclose()

    ligne = etudes_json.chercher(db, etude_id)
    return ContexteEtude(
        etude=EtudeOut.model_validate(etude),
        json_etude=None if ligne is None else _json_out(ligne),
        transaction=transaction,
        contacts=contacts,
        entreprise=entreprise,
        officiers=officiers,
        genere_le=datetime.now(UTC),
        sources_indisponibles=sources_indisponibles,
    )
