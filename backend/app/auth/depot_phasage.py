"""Lien de dépôt du phasage technique : jeton à usage unique, lié à une étude (AUTH-09).

**Le problème que ce module résout.** Un phasage technique pèse couramment plus d'un mégaoctet,
et `hubspot.fetch()` plafonne chaque requête à 1 Mo (cahier §4.5) : le fichier ne peut pas
transiter par la carte. Il se dépose donc sur une page de `docs.etic-insa.com`, ouverte depuis
la carte — mais cette page n'a ni session admin (l'intervenant qui dépose n'ouvre pas l'admin)
ni signature HubSpot (elle n'est pas servie par la carte). Le lien est sa seule preuve.

**Le mécanisme**, repris de celui, éprouvé, du liage (`auth/liage_carte.py`) :

1. une requête **signée** de la carte (AUTH-03) d'un utilisateur `eticdocs.write` demande un
   lien pour l'étude affichée. Signature puis liaison de compte ont établi l'identité : c'est
   elle qui fixe `membre_id`, jamais le corps de la requête. Une ligne `jetons_depot` enregistre
   l'étude, le membre et l'échéance ; le lien ne porte qu'un jeton aléatoire ;
2. le jeton voyage dans le **fragment** de l'URL que la carte ouvre dans une fenêtre HubSpot
   (`/phasage/depot#jeton=…`, `openIframeModal`) : un fragment n'est jamais envoyé au
   serveur, il n'apparaît donc dans aucun journal d'accès (nginx, Traefik), et la page le
   retire de l'adresse dès qu'elle l'a lu ;
3. la page de dépôt renvoie le jeton avec le fichier ; `POST /api/v1/phasage/depot` **réclame**
   la ligne — usage unique, garanti par la base — et en tire l'étude et le membre.

**Ce que le jeton porte, et ce qu'il ouvre.** Une étude, un membre, un dépôt. Rien d'autre :
la page ne lit de l'étude que son **contexte commun** (PHA-01), pour en pré-remplir le champ —
`lire_jeton` le vérifie sans le réclamer — et ne déclenche aucune autre action. **Le jeton fixe
l'étude ; la page n'en désigne aucune** : la route de dépôt ne reçoit aucun champ d'étude, il
n'y a donc pas de jeton « présenté pour une autre étude ». La mécanique du jeton (aléa brut,
empreinte en base, usage unique) est celle de `auth/jeton_usage_unique.py`, et sa durée de vie
est courte : le temps d'ouvrir la page et de choisir un fichier, pas une session.

**Ce que le jeton n'est pas.** Ni une authentification, ni une autorisation générale : il ne
désigne qu'une ligne créée par une requête déjà authentifiée et déjà autorisée. Le
`Principal` qu'il reconstitue ne porte que `eticdocs.write`, l'origine `carte`, et le membre —
de quoi journaliser le dépôt en son nom (AUTH-09), rien de plus.

**Rien de personnel** (NFR-05) : ni e-mail, ni nom. La page de dépôt n'affiche aucune identité.
Les lignes échues sont purgées à la première écriture suivante sur la table, sans tâche
planifiée — même règle que `jetons_liage`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from app.auth.deps import Principal
from app.auth.jeton_usage_unique import JetonUsageUnique
from app.core.config import get_settings
from app.core.constants import PERMISSION_WRITE
from app.core.errors import unauthenticated
from app.models.jeton_depot import JetonDepot

#: Durée de vie du lien : le temps d'ouvrir la page et de choisir un fichier. Au-delà,
#: l'utilisateur en redemande un depuis la carte, qui en émet un à chaque demande.
DUREE_JETON_SECONDES: Final = 15 * 60

#: Chemin de la page de dépôt sur l'admin. Le backend construit l'URL complète : la carte ne
#: concatène aucune adresse elle-même, elle affiche le lien qu'elle reçoit.
CHEMIN_PAGE_DEPOT: Final = "/phasage/depot"

MESSAGE_JETON_INVALIDE: Final = (
    "Ce lien de dépôt n'est plus valide. Retournez sur la fiche HubSpot et demandez-en un nouveau."
)

#: `401` et non `400` : c'est bien une authentification qui manque ou qui ne vaut plus, et c'est
#: le code sur lequel la page de dépôt branche son message « demandez un nouveau lien ».
JETONS: Final = JetonUsageUnique(
    modele=JetonDepot,
    duree_secondes=DUREE_JETON_SECONDES,
    prefixe_raison="jeton_depot",
    message=MESSAGE_JETON_INVALIDE,
    erreur=unauthenticated,
    libelle="jeton de dépôt de document",
)


@dataclass(frozen=True, slots=True)
class DepotAutorise:
    """Ce qu'un jeton réclamé autorise : un dépôt, pour cette étude, au nom de ce membre."""

    etude_id: int
    membre_id: str

    @property
    def principal(self) -> Principal:
        """Identité du dépôt, pour la journalisation (AUTH-09, NFR-04).

        `eticdocs.write` et rien d'autre : le lien a été émis pour un membre qui le détenait
        (la garde de la carte l'a vérifié), et la page de dépôt n'ouvre aucune action qui en
        demanderait davantage. Ce n'est pas une autorisation : la route de dépôt relit les
        droits réels du membre dans ETIC Members avant de déposer (`api/v1/phasage.py`), et
        refuse un droit retiré depuis l'émission du lien.

        `origine = "carte"` : le lien vient de la carte, et c'est de là que le parcours a
        commencé. Ni e-mail ni nom d'affichage — ils ne sont pas dans la ligne (NFR-05).
        """
        return Principal(
            membre_id=self.membre_id,
            email=None,
            permissions=frozenset({PERMISSION_WRITE}),
            is_superadmin=False,
            origine="carte",
        )


def emettre_jeton(*, etude_id: int, membre_id: str) -> str:
    """Jeton pour une étude et un membre **déjà authentifié** (AUTH-03, AUTH-09)."""
    return JETONS.emettre(etude_id=etude_id, membre_id=membre_id)


def consommer_jeton(jeton: str) -> DepotAutorise:
    """Vérifie **et réclame** le jeton : rend l'étude et le membre, sinon `401` (AUTH-09).

    Le jeton est **brûlé dès qu'il est présenté**, avant que le dépôt ne commence : un dépôt
    ensuite refusé (fichier non conforme, HubSpot indisponible) ne le rend pas. C'est le prix
    de l'usage unique tenu par la base — l'utilisateur redemande un lien depuis la carte, où
    son identité est de nouveau établie par la signature.
    """
    ligne = JETONS.consommer(jeton, JetonDepot.etude_id, JetonDepot.membre_id)
    return DepotAutorise(etude_id=ligne.etude_id, membre_id=ligne.membre_id)


def lire_jeton(jeton: str) -> DepotAutorise:
    """Vérifie le jeton **sans le réclamer** : l'étude et le membre, sinon `401` (AUTH-09).

    Pour préparer le dépôt — pré-remplir le contexte de l'étude — sans brûler le lien.
    """
    ligne = JETONS.lire(jeton, JetonDepot.etude_id, JetonDepot.membre_id)
    return DepotAutorise(etude_id=ligne.etude_id, membre_id=ligne.membre_id)


def url_depot(jeton: str) -> str:
    """URL de la page de dépôt, jeton dans le **fragment**.

    Construite depuis `ADMIN_BASE_URL`, comme l'URL de liage : la carte n'assemble aucune
    adresse d'ETIC Docs elle-même. Le fragment ne part jamais vers le serveur : le jeton
    n'entre dans aucun journal d'accès.
    """
    base = str(get_settings().ADMIN_BASE_URL).rstrip("/")
    return f"{base}{CHEMIN_PAGE_DEPOT}#jeton={jeton}"
