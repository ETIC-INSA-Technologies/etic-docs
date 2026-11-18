"""Noms des membres ETIC Members, lus dans l'annuaire au moment de les afficher (NFR-05).

ETIC Docs ne conserve d'un membre que son `membre_id` — l'auteur d'un document,
`documents.cree_par`, l'acteur d'une entrée d'audit, `evenements_audit.acteur_id` : son nom
(`display_name`, `DIRECTORY_API.md` §2) est lu à l'affichage, gardé une heure en mémoire du
processus, jamais écrit en base ni journalisé. Une lecture par membre
(`GET /directory/members/{id}`, non plafonné), toutes simultanées ; une page n'a que quelques
auteurs, et le cache en épargne la plupart. Le filtre « Auteur » du journal les nomme tous
(quelques dizaines par mandat) : à cache froid, autant d'appels.

Deux usages : `lire` interroge l'annuaire pour ce que le cache ignore — les listes (admin,
aperçu de la carte, auteurs du journal) ; `connus` ne lit que le cache — la réponse d'une
écriture sur un document, qui ne paie pas un appel pour un nom que l'écran relira avec la liste.

**Jamais levant.** Un nom est un confort de lecture : annuaire indisponible ou lent, la réponse
part sans lui (NFR-06), et l'écran affiche un repli (tiret pour l'auteur d'un document,
catégorie « Membre » pour l'acteur d'une entrée d'audit). Un échec est retenu une minute : une panne
ne coûte pas le délai de lecture à chaque ouverture de fiche.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Iterable
from typing import Final

from app.integrations.annuaire import AnnuaireClient
from app.integrations.base import SERVICE_ANNUAIRE, CacheCourt, IntegrationError

logger = logging.getLogger(__name__)

#: Temps maximal accordé aux lectures : au-delà, la réponse part sans les noms manquants.
DELAI_LECTURE_SECONDES: Final[float] = 2.5

#: Durée de vie d'un nom en cache — un membre change rarement de nom ou de rôle.
TTL_NOM_SECONDES: Final[float] = 3600

#: Durée pendant laquelle un membre dont la lecture a échoué (ou dépassé le délai) n'est pas
#: relu.
TTL_ECHEC_SECONDES: Final[float] = 60

#: Ce que le cache garde d'un membre sans nom — inconnu de l'annuaire, ou lecture en échec : il
#: n'est pas relu à chaque affichage, et son nom reste nul.
_SANS_NOM: Final[str] = ""

_cache: CacheCourt[str] = CacheCourt()
#: Le cache est lu depuis la boucle d'événements (`lire`) et depuis les threads des sorties
#: synchrones (`connus`) : un dictionnaire nu ne supporte pas une éviction pendant une lecture.
_verrou = threading.Lock()


def _lu(membre_id: str) -> str | None:
    with _verrou:
        return _cache.lire(membre_id)


def _ecrire(membre_id: str, nom: str, ttl: float) -> None:
    with _verrou:
        _cache.ecrire(membre_id, nom, ttl)


def vider_cache_noms() -> None:
    """Purge le cache des noms — à appeler entre deux tests (`ARCHITECTURE.md` §11)."""
    with _verrou:
        _cache.vider()


def retenir(membre_id: str, nom: str | None) -> None:
    """Garde le nom d'un membre déjà connu sans l'annuaire — celui de la session de l'admin
    (`Principal.nom_affichage`, le même `display_name`), pour la réponse de son écriture."""
    if nom:
        _ecrire(membre_id, nom, TTL_NOM_SECONDES)


def connus(membre_ids: Iterable[str | None]) -> dict[str, str]:
    """Nom de chaque membre que le cache connaît, par identifiant — sans aucun appel."""
    return {
        membre_id: nom
        for membre_id in dict.fromkeys(filter(None, membre_ids))
        if (nom := _lu(membre_id))
    }


async def lire(
    membre_ids: Iterable[str | None], *, annuaire: AnnuaireClient | None = None
) -> dict[str, str]:
    """Nom de chaque membre que l'annuaire connaît, par identifiant.

    Un membre inconnu de l'annuaire est absent du résultat, comme un membre dont la lecture a
    échoué ou dépassé le délai ; les noms lus à temps sont gardés, quoi qu'il arrive aux autres.
    Seuls le code et le service d'un échec sont journalisés — aucun identifiant.
    """
    ids = list(dict.fromkeys(filter(None, membre_ids)))
    a_lire = [membre_id for membre_id in ids if _lu(membre_id) is None]
    if a_lire:
        client = annuaire or AnnuaireClient()
        taches = {
            asyncio.create_task(_lire_un(client, membre_id)): membre_id for membre_id in a_lire
        }
        faites, en_retard = await asyncio.wait(taches, timeout=DELAI_LECTURE_SECONDES)
        for tache in en_retard:
            tache.cancel()
            _ecrire(taches[tache], _SANS_NOM, TTL_ECHEC_SECONDES)
        await asyncio.gather(*en_retard, return_exceptions=True)
        echecs = [erreur for tache in faites if (erreur := tache.exception()) is not None]
        for erreur in echecs:
            if not isinstance(erreur, IntegrationError):
                raise erreur
        if echecs or en_retard:
            premier = echecs[0] if echecs else None
            logger.warning(
                "noms de membres non lus dans l'annuaire",
                extra={
                    "code": "timeout" if premier is None else premier.code,
                    "service": SERVICE_ANNUAIRE if premier is None else premier.service,
                },
            )
    return connus(ids)


async def _lire_un(client: AnnuaireClient, membre_id: str) -> None:
    """Lit un nom et le met en cache — une heure s'il est connu ou inconnu, une minute en
    échec."""
    try:
        nom = await client.nom_membre(membre_id)
    except IntegrationError:
        _ecrire(membre_id, _SANS_NOM, TTL_ECHEC_SECONDES)
        raise
    _ecrire(membre_id, nom or _SANS_NOM, TTL_NOM_SECONDES)
