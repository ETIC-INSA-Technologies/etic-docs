"""Noms et validité des intervenants, lus dans HubSpot au moment de les afficher (HUB-03,
MET-18).

Le JSON d'étude ne conserve que l'identifiant de contact d'un intervenant (NFR-05) : prénom, nom
et type de contact sont **lus** à chaque affichage, servis avec la réponse, et jamais stockés ni
journalisés — en une lecture groupée (`PROPRIETES_LUES`).

**Jamais levant.** Un nom et une validité sont un confort de lecture : HubSpot indisponible ou
lent, la réponse part sans eux, et la carte désigne chaque intervenant par son identifiant
(NFR-06).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from app.core.constants import PROPRIETE_TYPE_CONTACT, ValiditeIntervenant
from app.integrations.base import SERVICE_HUBSPOT, IntegrationError
from app.integrations.hubspot import HubSpotClient
from app.services.etudes import PROPRIETES_NOM_CONTACT, nom_contact, validite_intervenant

logger = logging.getLogger(__name__)

#: Temps maximal accordé à la lecture. Court : la carte a déjà pu attendre la vérification de
#: cohérence (`etudes.DELAI_VERIFICATION_CARTE_SECONDES`), et elle abandonne au bout de 15 s —
#: mieux vaut des identifiants qu'un écran d'erreur.
DELAI_LECTURE_SECONDES: Final[float] = 2.5

#: Ce que la lecture demande au CRM : le nom, et le type de contact qui donne la validité.
PROPRIETES_LUES: Final[tuple[str, ...]] = (*PROPRIETES_NOM_CONTACT, PROPRIETE_TYPE_CONTACT)


@dataclass(frozen=True, slots=True)
class IdentiteIntervenant:
    """Ce que la carte affiche d'un intervenant lu dans HubSpot : son nom, s'il en a un, et sa
    validité."""

    nom: str | None
    validite: ValiditeIntervenant


async def lire(
    contact_ids: Iterable[str], *, hubspot: HubSpotClient | None = None
) -> dict[str, IdentiteIntervenant]:
    """Nom et validité de chaque contact que HubSpot connaît, par identifiant.

    Un contact inconnu de HubSpot (supprimé, fusionné) est absent du résultat ; une lecture qui
    échoue rend un dictionnaire vide. Seuls le code et le service de l'échec sont journalisés —
    aucun identifiant, aucun nom.
    """
    ids = list(dict.fromkeys(contact_ids))
    if not ids:
        return {}
    client = hubspot or HubSpotClient()
    try:
        async with asyncio.timeout(DELAI_LECTURE_SECONDES):
            contacts = await client.contacts(ids, proprietes=PROPRIETES_LUES)
    except (IntegrationError, TimeoutError) as erreur:
        logger.warning(
            "intervenants non lus dans HubSpot",
            extra={
                "code": getattr(erreur, "code", "timeout"),
                "service": getattr(erreur, "service", SERVICE_HUBSPOT),
            },
        )
        return {}
    return {
        contact_id: IdentiteIntervenant(
            nom=nom_contact(proprietes), validite=validite_intervenant(proprietes)
        )
        for contact_id in ids
        if (proprietes := contacts.get(contact_id)) is not None
    }
