"""Noms des intervenants, lus dans HubSpot au moment de les afficher (HUB-03, MET-18).

Le JSON d'étude ne conserve que l'identifiant de contact d'un intervenant (NFR-05) : prénom et
nom sont **lus** à chaque affichage, servis avec la réponse, et jamais stockés ni journalisés.
Deux seules propriétés sont demandées au CRM (`etudes.PROPRIETES_NOM_CONTACT`).

**Jamais levant.** Un nom est un confort de lecture : HubSpot indisponible ou lent, la réponse
part sans les noms, et la carte désigne chaque intervenant par son identifiant (NFR-06).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from typing import Any, Final

from app.integrations.base import SERVICE_HUBSPOT, IntegrationError
from app.integrations.hubspot import HubSpotClient
from app.services.etudes import PROPRIETES_NOM_CONTACT

logger = logging.getLogger(__name__)

#: Temps maximal accordé à la lecture des noms. Court : la carte a déjà pu attendre la
#: vérification de cohérence (`etudes.DELAI_VERIFICATION_CARTE_SECONDES`), et elle abandonne
#: au bout de 15 s — mieux vaut des identifiants qu'un écran d'erreur.
DELAI_NOMS_SECONDES: Final[float] = 2.5


def nom_affiche(proprietes: dict[str, Any] | None) -> str | None:
    """« Prénom Nom », ou `None` si le contact n'a ni l'un ni l'autre dans HubSpot."""
    if not proprietes:
        return None
    morceaux = (str(proprietes.get(cle) or "").strip() for cle in PROPRIETES_NOM_CONTACT)
    return " ".join(morceau for morceau in morceaux if morceau) or None


async def lire(
    contact_ids: Iterable[str], *, hubspot: HubSpotClient | None = None
) -> dict[str, str]:
    """Nom affichable de chaque contact que HubSpot sait nommer, par identifiant.

    Un contact inconnu de HubSpot (supprimé, fusionné) ou sans prénom ni nom est absent du
    résultat ; une lecture qui échoue rend un dictionnaire vide. Seuls le code et le service
    de l'échec sont journalisés — aucun identifiant, aucun nom.
    """
    ids = list(dict.fromkeys(contact_ids))
    if not ids:
        return {}
    client = hubspot or HubSpotClient()
    try:
        async with asyncio.timeout(DELAI_NOMS_SECONDES):
            contacts = await client.contacts(ids, proprietes=PROPRIETES_NOM_CONTACT)
    except (IntegrationError, TimeoutError) as erreur:
        logger.warning(
            "noms des intervenants non lus",
            extra={
                "code": getattr(erreur, "code", "timeout"),
                "service": getattr(erreur, "service", SERVICE_HUBSPOT),
            },
        )
        return {}
    noms = {contact_id: nom_affiche(contacts.get(contact_id)) for contact_id in ids}
    return {contact_id: nom for contact_id, nom in noms.items() if nom is not None}
