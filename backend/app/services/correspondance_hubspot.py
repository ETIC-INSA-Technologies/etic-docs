"""Correspondance HubSpot — noms propres au portail d'une Junior-Entreprise (ADM-04).

ETIC Docs lit dans HubSpot des propriétés **personnalisées** (`type_de_contrat`,
`montant_total_sans_frais`, `adresse`…), compare des **valeurs** des propriétés type de contrat,
type de contact et civilité, et des **libellés d'association** : autant de noms que le portail
d'ETIC a choisis, et qu'un autre portail peut avoir choisis autrement (décision §15.12 du
cahier). Ce module les rend paramétrables, sans rien changer au reste du code :

- **stockage** dans `parametres`, une clé par nom (`hubspot.propriete_transaction.<nom>`,
  `hubspot.propriete_contact.<nom>`, `hubspot.propriete_ligne.<nom>`, `hubspot.type_contrat.<code>`,
  `hubspot.type_contact.<valeur>`, `hubspot.civilite.<valeur>`, `hubspot.association.<rôle>`)
  — aucune migration. Une clé absente vaut le nom du portail d'ETIC : le nom interne, sauf
  pour une propriété que ce portail a renommée (`NOMS_PORTAIL_PAR_DEFAUT`). Les **codes
  internes** `CE`, `CC`, `BC`, les valeurs `intervenant valide`, `M.`, `Mme.` et les **rôles
  métier** ne changent pas ; seuls les noms du portail qui les désignent se règlent. Chaque
  valeur d'une liste de choix est rattachée à l'entrée de sa propriété (`Entree.propriete`) ;
- **traduction à la frontière**, entièrement : le client HubSpot demande les noms réglés et rend
  tout sous sa forme canonique — propriétés sous leur nom, type de contrat en code, type de
  contact et civilité en valeur canonique, libellés d'association sous leur libellé d'ETIC
  (`integrations/hubspot.py::CorrespondanceHubSpot`). `numero_etude` et `roles_hubspot` gardent
  leurs tables fixes ;
- **clés réservées** : le préfixe `hubspot.` appartient à ce module (`parametres.reserver_prefixe`)
  — la page générique des paramètres ne les liste ni ne les écrit ;
- **validation** à l'écriture (forme d'un nom interne, noms deux à deux distincts par
  catégorie, propriétés standard exclues — ce qui rend la traduction inverse non ambiguë), puis
  **vérification sur le portail** des seuls noms modifiés : propriété, option d'une liste de
  choix, libellé d'association. Un nom inconnu du portail est refusé
  (`422` sur son champ) ; un accès refusé (`403`, scope manquant) n'empêche pas l'enregistrement et
  l'annonce en avertissement ;
- **vérification de toute la correspondance** à la demande (`verifier`), sans rien écrire :
  un nom du portail renommé ou supprimé après l'enregistrement. Une écriture que HubSpot refuse
  pour la même raison sort en `409` qui renvoie à cette page
  (`integrations/hubspot.py::ProprieteInconnueError`) ;
- **options des listes de choix** lues sur le portail à la demande (`options`), pour que la page
  propose chaque valeur parmi elles au lieu de la faire saisir.

**Pourquoi un état du processus.** Le client HubSpot est construit sans session, souvent sur
la boucle d'événements où aucun accès base n'a lieu (`ARCHITECTURE.md` §3.5), et par des
modules qui n'ont pas à connaître ce réglage. La correspondance est donc relue en base **au
démarrage** (`charger_au_demarrage`) et **remplacée après le commit** de chaque écriture
(`after_commit`, comme le cache des réglages d'ETIC Members) — jamais avant : une écriture
annulée ne doit rien mettre en vigueur. Un seul worker uvicorn (`ARCHITECTURE.md` §12) : il
n'existe pas d'autre processus à prévenir. La base reste la vérité : rien n'est perdu au
redémarrage.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.auth.deps import Principal
from app.core import libelles
from app.core.constants import (
    CIVILITES_CONTACT,
    MOTIF_NOM_PROPRIETE_HUBSPOT,
    OBJET_HUBSPOT_CONTACT,
    OBJET_HUBSPOT_LIGNE,
    OBJET_HUBSPOT_TRANSACTION,
    PROPRIETE_CIVILITE_CONTACT,
    PROPRIETE_TYPE_CONTACT,
    TYPES_CONTACT,
    TYPES_CONTRAT,
)
from app.core.db import SessionLocal
from app.core.errors import AppError, ErreurChamp, champs_refuses
from app.integrations.base import IntegrationError
from app.integrations.hubspot import (
    PROPRIETE_TYPE_CONTRAT,
    PROPRIETES_CONTACT,
    PROPRIETES_CONTACT_PARAMETRABLES,
    PROPRIETES_LIGNE,
    PROPRIETES_LIGNE_PARAMETRABLES,
    PROPRIETES_TRANSACTION,
    PROPRIETES_TRANSACTION_PARAMETRABLES,
    CorrespondanceHubSpot,
    HubSpotClient,
    installer_correspondance,
    options_propriete,
)
from app.models import Parametre
from app.services import parametres, roles_hubspot

logger = logging.getLogger(__name__)

CATEGORIE_PROPRIETE_TRANSACTION: Final[str] = "propriete_transaction"
CATEGORIE_PROPRIETE_CONTACT: Final[str] = "propriete_contact"
CATEGORIE_PROPRIETE_LIGNE: Final[str] = "propriete_ligne"
CATEGORIE_TYPE_CONTRAT: Final[str] = "type_contrat"
CATEGORIE_TYPE_CONTACT: Final[str] = "type_contact"
CATEGORIE_CIVILITE: Final[str] = "civilite"
CATEGORIE_ASSOCIATION: Final[str] = "association"

#: Préfixe des clés de paramètre de la correspondance, réservé à ce module : leur écriture est
#: vérifiée sur le portail et mise en vigueur dans le processus, ce qu'une écriture par les
#: routes génériques contournerait.
_PREFIXE: Final[str] = "hubspot."
parametres.reserver_prefixe(
    _PREFIXE, message="Ce réglage se modifie dans l'onglet Correspondance HubSpot des paramètres."
)

#: Objet HubSpot de chaque catégorie de propriété, pour l'API properties.
_OBJET_HUBSPOT: Final[Mapping[str, str]] = {
    CATEGORIE_PROPRIETE_TRANSACTION: OBJET_HUBSPOT_TRANSACTION,
    CATEGORIE_PROPRIETE_CONTACT: OBJET_HUBSPOT_CONTACT,
    CATEGORIE_PROPRIETE_LIGNE: OBJET_HUBSPOT_LIGNE,
}

#: Propriétés **standard** lues sous leur propre nom (plus celles que HubSpot rend toujours) :
#: un nom réglé qui en reprendrait une rendrait la traduction inverse ambiguë.
_NOMS_STANDARD: Final[Mapping[str, frozenset[str]]] = {
    CATEGORIE_PROPRIETE_TRANSACTION: frozenset(PROPRIETES_TRANSACTION)
    - frozenset(PROPRIETES_TRANSACTION_PARAMETRABLES),
    CATEGORIE_PROPRIETE_CONTACT: (
        frozenset(PROPRIETES_CONTACT) - frozenset(PROPRIETES_CONTACT_PARAMETRABLES)
    )
    | {"createdate", "lastmodifieddate"},
    CATEGORIE_PROPRIETE_LIGNE: frozenset(PROPRIETES_LIGNE)
    - frozenset(PROPRIETES_LIGNE_PARAMETRABLES),
}

#: Longueur maximale d'une valeur d'option ou d'un libellé d'association.
_LONGUEUR_MAX_LIBELLE: Final[int] = 100

_TYPE_VALEUR_NON_ADMISE: Final[str] = "valeur_non_admise"
_TYPE_INCONNU_DU_PORTAIL: Final[str] = "inconnu_du_portail"


@dataclass(frozen=True, slots=True)
class Entree:
    """Un nom réglable : sa clé de paramètre, ce qu'il désigne et sa valeur par défaut."""

    cle: str
    categorie: str
    libelle: str
    #: Nom sur le portail d'ETIC — la valeur sans réglage.
    defaut: str
    #: Nom interne d'une propriété dont le défaut diffère (`NOMS_PORTAIL_PAR_DEFAUT`).
    nom_interne: str | None = None
    #: Valeur d'une liste de choix : clé de l'entrée de sa propriété.
    propriete: str | None = None

    @property
    def canonique(self) -> str:
        """Nom **canonique** que le client HubSpot rend : nom interne de la propriété, code du
        type de contrat, libellé d'association d'ETIC — le défaut, sauf nom interne distinct."""
        return self.nom_interne or self.defaut


#: Nom par défaut sur le portail des propriétés pour lesquelles il diffère du nom interne : une
#: propriété que le portail d'ETIC renomme s'inscrit ici, sans renommer son nom interne (JSON
#: d'étude, sources des balises) ni demander de réglage. Vide : chaque propriété porte sur le
#: portail d'ETIC son nom interne.
NOMS_PORTAIL_PAR_DEFAUT: Final[Mapping[str, str]] = MappingProxyType({})


@dataclass(frozen=True, slots=True)
class EntreeLue:
    """Une entrée et sa valeur en vigueur (`valeur`, le défaut si rien n'est réglé)."""

    cle: str
    categorie: str
    libelle: str
    defaut: str
    valeur: str
    propriete: str | None


@dataclass(frozen=True, slots=True)
class Correspondance:
    """Lecture de la page : les entrées, et ce que l'enregistrement n'a pas pu vérifier."""

    entrees: list[EntreeLue]
    avertissements: list[str]


def _entrees(
    noms_par_defaut: Mapping[str, str] = NOMS_PORTAIL_PAR_DEFAUT,
) -> tuple[Entree, ...]:
    proprietes = [
        Entree(
            f"{_PREFIXE}{categorie}.{nom}",
            categorie,
            libelles.PROPRIETES_HUBSPOT[nom],
            defaut=noms_par_defaut.get(nom, nom),
            nom_interne=nom,
        )
        for categorie, noms in (
            (CATEGORIE_PROPRIETE_TRANSACTION, PROPRIETES_TRANSACTION_PARAMETRABLES),
            (CATEGORIE_PROPRIETE_CONTACT, PROPRIETES_CONTACT_PARAMETRABLES),
            (CATEGORIE_PROPRIETE_LIGNE, PROPRIETES_LIGNE_PARAMETRABLES),
        )
        for nom in noms
    ]
    # Valeurs des listes de choix, rattachées à l'entrée de leur propriété. La clé suit la valeur
    # canonique, sous la forme qu'impose une clé de paramètre : en minuscules, sans espace ni
    # point (`hubspot.type_contrat.ce`, `hubspot.type_contact.intervenant_valide`,
    # `hubspot.civilite.mme`).
    valeurs = [
        Entree(
            f"{_PREFIXE}{categorie}.{valeur.lower().replace(' ', '_').rstrip('.')}",
            categorie,
            libelles_valeurs[valeur],
            valeur,
            propriete=f"{_PREFIXE}{categorie_propriete}.{propriete}",
        )
        for categorie, categorie_propriete, propriete, canoniques, libelles_valeurs in (
            (
                CATEGORIE_TYPE_CONTRAT,
                CATEGORIE_PROPRIETE_TRANSACTION,
                PROPRIETE_TYPE_CONTRAT,
                TYPES_CONTRAT,
                libelles.TYPES_CONTRAT,
            ),
            (
                CATEGORIE_TYPE_CONTACT,
                CATEGORIE_PROPRIETE_CONTACT,
                PROPRIETE_TYPE_CONTACT,
                TYPES_CONTACT,
                libelles.TYPES_CONTACT,
            ),
            (
                CATEGORIE_CIVILITE,
                CATEGORIE_PROPRIETE_CONTACT,
                PROPRIETE_CIVILITE_CONTACT,
                CIVILITES_CONTACT,
                libelles.CIVILITES_CONTACT,
            ),
        )
        for valeur in canoniques
    ]
    associations = [
        Entree(
            f"{_PREFIXE}{CATEGORIE_ASSOCIATION}.{role}",
            CATEGORIE_ASSOCIATION,
            libelles.ROLES_METIER[role],
            roles_hubspot.libelle_par_defaut(role),
        )
        for role in roles_hubspot.roles_metier()
    ]
    return (*proprietes, *valeurs, *associations)


#: Toutes les entrées, dans l'ordre de la page.
ENTREES: Final[tuple[Entree, ...]] = _entrees()
_PAR_CLE: Final[Mapping[str, Entree]] = {entree.cle: entree for entree in ENTREES}


# --- Validation -------------------------------------------------------------------------


def _forme_refusee(entree: Entree, valeur: Any) -> str | None:
    """Motif du refus de la **forme** d'une valeur, ou `None` si elle est admise."""
    if entree.categorie in _OBJET_HUBSPOT:
        if not isinstance(valeur, str) or not MOTIF_NOM_PROPRIETE_HUBSPOT.match(valeur):
            return (
                "Un nom interne de propriété HubSpot s'écrit en minuscules, chiffres et « _ », "
                "et commence par une lettre."
            )
        if valeur in _NOMS_STANDARD[entree.categorie]:
            return f"« {valeur} » est une propriété standard de HubSpot, déjà lue sous ce nom."
        return None
    if (
        not isinstance(valeur, str)
        or not valeur
        or valeur != valeur.strip()
        or len(valeur) > _LONGUEUR_MAX_LIBELLE
        or not valeur.isprintable()
    ):
        return (
            f"La valeur se saisit telle qu'elle figure dans HubSpot : "
            f"de 1 à {_LONGUEUR_MAX_LIBELLE} caractères, sans espace en tête ni en fin."
        )
    return None


def _valeurs_enregistrees(db: Session) -> dict[str, Any]:
    """Valeurs brutes des clés `hubspot.*` présentes en base."""
    lignes = db.execute(
        select(Parametre.cle, Parametre.valeur).where(Parametre.cle.like(f"{_PREFIXE}%"))
    ).all()
    return dict(lignes)


def _en_vigueur(enregistrees: Mapping[str, Any]) -> dict[str, str]:
    """Valeur en vigueur de chaque entrée : la valeur enregistrée si elle est admise, sinon le
    défaut. Une valeur non admise n'a pu être écrite que hors de l'API : ignorée et journalisée,
    comme un réglage illisible (`parametres._lire`). Une catégorie
    dont deux noms coïncident retombe entièrement sur ses défauts : la traduire serait deviner.
    """
    valeurs: dict[str, str] = {}
    for entree in ENTREES:
        brute = enregistrees.get(entree.cle)
        if brute is not None and _forme_refusee(entree, brute) is None:
            valeurs[entree.cle] = brute
        else:
            if brute is not None:
                logger.warning("correspondance HubSpot non admise", extra={"cle": entree.cle})
            valeurs[entree.cle] = entree.defaut
    for categorie in {entree.categorie for entree in ENTREES}:
        cles = [entree.cle for entree in ENTREES if entree.categorie == categorie]
        if len({valeurs[cle] for cle in cles}) != len(cles):
            logger.warning(
                "correspondance HubSpot ambiguë, repli sur les défauts",
                extra={"categorie": categorie},
            )
            valeurs.update({cle: _PAR_CLE[cle].defaut for cle in cles})
    return valeurs


def _valeurs_en_vigueur(db: Session) -> dict[str, str]:
    """Valeur en vigueur de chaque entrée, telle que la base la porte."""
    return _en_vigueur(_valeurs_enregistrees(db))


def _correspondance(valeurs: Mapping[str, str]) -> CorrespondanceHubSpot:
    """La correspondance du client HubSpot : les seules entrées dont la valeur diffère du nom
    canonique — un réglage, ou un nom par défaut de `NOMS_PORTAIL_PAR_DEFAUT`."""
    surcharges: dict[str, dict[str, str]] = {}
    for entree in ENTREES:
        valeur = valeurs[entree.cle]
        if valeur != entree.canonique:
            surcharges.setdefault(entree.categorie, {})[entree.canonique] = valeur
    return CorrespondanceHubSpot(
        proprietes_transaction=surcharges.get(CATEGORIE_PROPRIETE_TRANSACTION, {}),
        proprietes_contact=surcharges.get(CATEGORIE_PROPRIETE_CONTACT, {}),
        proprietes_ligne=surcharges.get(CATEGORIE_PROPRIETE_LIGNE, {}),
        valeurs_type_contrat=surcharges.get(CATEGORIE_TYPE_CONTRAT, {}),
        valeurs_type_contact=surcharges.get(CATEGORIE_TYPE_CONTACT, {}),
        valeurs_civilite_contact=surcharges.get(CATEGORIE_CIVILITE, {}),
        libelles_association=surcharges.get(CATEGORIE_ASSOCIATION, {}),
    )


def _erreur(cle: str, message: str, type_: str) -> ErreurChamp:
    """Une erreur sur le champ `valeurs.<clé>` du corps."""
    return ErreurChamp(("valeurs", cle), message, type_)


def _refus(erreurs: list[ErreurChamp]) -> AppError:
    """`422` portant **toutes** les erreurs, une par champ : la page les place chacune."""
    return champs_refuses(
        "La correspondance n'a pas été enregistrée : corrigez les champs signalés.", erreurs
    )


def _doublons(proposees: Mapping[str, str], soumises: set[str]) -> list[ErreurChamp]:
    """Deux entrées d'une catégorie ne peuvent désigner le même nom sur le portail."""
    erreurs: list[ErreurChamp] = []
    for entree in ENTREES:
        autres = [
            autre
            for autre in ENTREES
            if autre.categorie == entree.categorie
            and autre.cle != entree.cle
            and proposees[autre.cle] == proposees[entree.cle]
        ]
        if autres and entree.cle in soumises:
            erreurs.append(
                _erreur(
                    entree.cle,
                    f"« {proposees[entree.cle]} » désigne déjà « {autres[0].libelle} ».",
                    _TYPE_VALEUR_NON_ADMISE,
                )
            )
    return erreurs


@dataclass(frozen=True, slots=True)
class _Preparation:
    actuelles: dict[str, str]
    proposees: dict[str, str]

    @property
    def modifiees(self) -> dict[str, str]:
        return {
            cle: valeur for cle, valeur in self.proposees.items() if valeur != self.actuelles[cle]
        }


def _preparer(db: Session, valeurs: Mapping[str, Any]) -> _Preparation:
    """Valeurs en vigueur et valeurs proposées — `422` sur chaque champ refusé, sans rien écrire."""
    actuelles = _valeurs_en_vigueur(db)
    proposees = dict(actuelles)
    erreurs: list[ErreurChamp] = []
    for cle, valeur in valeurs.items():
        entree = _PAR_CLE.get(cle)
        if entree is None:
            erreurs.append(_erreur(cle, "Réglage inconnu.", _TYPE_VALEUR_NON_ADMISE))
            continue
        motif = _forme_refusee(entree, valeur)
        if motif is not None:
            erreurs.append(_erreur(cle, motif, _TYPE_VALEUR_NON_ADMISE))
            continue
        proposees[cle] = valeur
    if not erreurs:
        erreurs = _doublons(proposees, set(valeurs))
    if erreurs:
        raise _refus(erreurs)
    return _Preparation(actuelles=actuelles, proposees=proposees)


# --- Vérification sur le portail -----------------------------------------------------------


_AVERTISSEMENT_PROPRIETES: Final[str] = (
    "Les propriétés n'ont pas pu être vérifiées : l'app privée HubSpot n'a pas accès à leurs "
    "définitions."
)
_AVERTISSEMENT_LIBELLES: Final[str] = (
    "Les libellés d'association n'ont pas pu être vérifiés : l'app privée HubSpot n'a pas accès "
    "à leur liste."
)
#: Suite de l'avertissement à l'enregistrement — la vérification seule n'enregistre rien.
_SUITE_ENREGISTREMENT: Final[str] = " Le réglage est enregistré tel quel."


@dataclass(frozen=True, slots=True)
class _ListeDeChoix:
    """Une propriété liste de choix dont le code compare des valeurs — type de contrat, type de
    contact, civilité — et les clés de ces valeurs : modifier l'une, c'est revérifier les valeurs
    contre les options de la propriété."""

    #: Catégorie de la propriété, donc objet HubSpot dont lire les définitions.
    categorie: str
    cle_propriete: str
    cles_valeurs: tuple[str, ...]

    @property
    def cles(self) -> tuple[str, ...]:
        return (self.cle_propriete, *self.cles_valeurs)


#: Les listes de choix, déduites des entrées de valeur (`Entree.propriete`).
_LISTES: Final[tuple[_ListeDeChoix, ...]] = tuple(
    _ListeDeChoix(
        _PAR_CLE[cle].categorie,
        cle,
        tuple(entree.cle for entree in ENTREES if entree.propriete == cle),
    )
    for cle in dict.fromkeys(entree.propriete for entree in ENTREES if entree.propriete)
)


async def _lectures_portail(client: HubSpotClient, cles: Collection[str]) -> dict[str, Any]:
    """Ce que les entrées `cles` demandent de lire du portail, lu **en parallèle** : les
    propriétés de chaque objet concerné (`deals`, `contacts`), options comprises, et les libellés
    d'association. Une lecture par nature, quel que soit le nombre de noms.

    Rend, par catégorie lue, son résultat ou l'`IntegrationError` qu'elle a levée.
    """
    categories = {_PAR_CLE[cle].categorie for cle in cles}
    categories.update(
        liste.categorie for liste in _LISTES if any(cle in cles for cle in liste.cles)
    )
    lectures = {
        categorie: client.definitions_proprietes(objet)
        for categorie, objet in _OBJET_HUBSPOT.items()
        if categorie in categories
    }
    if CATEGORIE_ASSOCIATION in categories:
        lectures[CATEGORIE_ASSOCIATION] = client.libelles_association_contacts()
    resultats = await asyncio.gather(*lectures.values(), return_exceptions=True)
    for resultat in resultats:
        # Un accès refusé (scope manquant à l'app privée) rend la vérification impossible, pas
        # fausse : il n'est pas levé.
        if isinstance(resultat, BaseException) and not (
            isinstance(resultat, IntegrationError) and resultat.acces_refuse
        ):
            raise resultat
    return dict(zip(lectures, resultats, strict=True))


async def _verifier(
    client: HubSpotClient, modifiees: Mapping[str, str], proposees: Mapping[str, str]
) -> tuple[list[ErreurChamp], list[str]]:
    """Vérifie sur le portail les noms de `modifiees`, parmi les valeurs `proposees` : erreurs
    par champ, avertissements.

    Une propriété inconnue du portail est refusée sur son champ ; un accès refusé (`403`)
    devient un avertissement, une fois par nature de lecture. Toute autre panne (HubSpot
    injoignable) remonte : réessayer vaut mieux qu'enregistrer sans vérifier.
    """
    lu = await _lectures_portail(client, modifiees)
    erreurs: list[ErreurChamp] = []
    avertissements: list[str] = []
    if any(isinstance(lu.get(categorie), IntegrationError) for categorie in _OBJET_HUBSPOT):
        avertissements.append(_AVERTISSEMENT_PROPRIETES)
    if isinstance(lu.get(CATEGORIE_ASSOCIATION), IntegrationError):
        avertissements.append(_AVERTISSEMENT_LIBELLES)

    for cle, nom in modifiees.items():
        definitions = lu.get(_PAR_CLE[cle].categorie)
        if isinstance(definitions, dict) and nom not in definitions:
            erreurs.append(
                _erreur(
                    cle,
                    f"La propriété « {nom} » n'existe pas sur le portail HubSpot.",
                    _TYPE_INCONNU_DU_PORTAIL,
                )
            )

    for liste in _LISTES:
        definitions = lu.get(liste.categorie)
        if not isinstance(definitions, dict) or not any(cle in modifiees for cle in liste.cles):
            continue
        nom = proposees[liste.cle_propriete]
        options = (definitions.get(nom) or {}).get("options")
        # Une propriété sans liste d'options (texte libre), ou inconnue — déjà refusée — n'a rien
        # à opposer aux valeurs.
        if isinstance(options, list) and options:
            admises = {str(option.get("value")) for option in options if isinstance(option, dict)}
            erreurs.extend(
                _erreur(
                    cle,
                    f"« {proposees[cle]} » n'est pas une valeur de la propriété « {nom} ».",
                    _TYPE_INCONNU_DU_PORTAIL,
                )
                for cle in liste.cles_valeurs
                if proposees[cle] not in admises
            )

    existants = lu.get(CATEGORIE_ASSOCIATION)
    if isinstance(existants, list):
        erreurs.extend(
            _erreur(
                cle,
                f"Le libellé « {proposees[cle]} » n'existe pas sur les associations entre "
                "transactions et contacts du portail HubSpot.",
                _TYPE_INCONNU_DU_PORTAIL,
            )
            for cle in modifiees
            if _PAR_CLE[cle].categorie == CATEGORIE_ASSOCIATION and proposees[cle] not in existants
        )
    return erreurs, avertissements


# --- Lecture, écriture, mise en vigueur ----------------------------------------------------


def _lecture(valeurs: Mapping[str, str], avertissements: list[str]) -> Correspondance:
    return Correspondance(
        entrees=[
            EntreeLue(
                cle=entree.cle,
                categorie=entree.categorie,
                libelle=entree.libelle,
                defaut=entree.defaut,
                valeur=valeurs[entree.cle],
                propriete=entree.propriete,
            )
            for entree in ENTREES
        ],
        avertissements=avertissements,
    )


def lire(db: Session) -> Correspondance:
    """La correspondance en vigueur, entrée par entrée (le défaut quand rien n'est réglé)."""
    return _lecture(_valeurs_en_vigueur(db), [])


def correspondance_enregistree(db: Session) -> CorrespondanceHubSpot:
    """La correspondance du client HubSpot telle que la base la porte."""
    return _correspondance(_valeurs_en_vigueur(db))


def charger_au_demarrage() -> None:
    """Met en vigueur la correspondance enregistrée — appelée par le `lifespan`, hors boucle."""
    with SessionLocal() as db:
        installer_correspondance(correspondance_enregistree(db))


def _ecrire(
    db: Session,
    preparation: _Preparation,
    *,
    principal: Principal,
    request: Any,
    avertissements: list[str],
) -> Correspondance:
    """Écrit les seules entrées modifiées (une entrée d'audit `parametre.modification` chacune)
    et met la nouvelle correspondance en vigueur **au commit** de la session. Une entrée remise
    à son nom par défaut perd son réglage plutôt que de l'y figer (`definir_reservee`)."""
    for cle, valeur in preparation.modifiees.items():
        parametres.definir_reservee(
            db,
            cle=cle,
            valeur=valeur,
            defaut=_PAR_CLE[cle].defaut,
            principal=principal,
            request=request,
        )
    nouvelle = _correspondance(preparation.proposees)
    event.listen(db, "after_commit", lambda _session: installer_correspondance(nouvelle), once=True)
    return _lecture(preparation.proposees, avertissements)


async def enregistrer(
    db: Session,
    *,
    valeurs: Mapping[str, Any],
    principal: Principal,
    request: Any = None,
    hubspot: HubSpotClient | None = None,
) -> Correspondance:
    """Valide, vérifie sur le portail, puis enregistre la correspondance (ADM-04).

    `valeurs` va de la clé d'une entrée au nom sur le portail ; une entrée absente garde sa
    valeur. Un champ refusé — forme, doublon, nom inconnu du portail — fait refuser le tout en
    `422`, une erreur par champ, sans rien écrire. Chaque étape base passe par le threadpool
    (`ARCHITECTURE.md` §3.5).
    """
    preparation = await run_in_threadpool(_preparer, db, valeurs)
    if not preparation.modifiees:
        return _lecture(preparation.proposees, [])
    erreurs, avertissements = await _verifier(
        hubspot or HubSpotClient(), preparation.modifiees, preparation.proposees
    )
    if erreurs:
        raise _refus(erreurs)
    avertissements = [avertissement + _SUITE_ENREGISTREMENT for avertissement in avertissements]
    return await run_in_threadpool(
        _ecrire,
        db,
        preparation,
        principal=principal,
        request=request,
        avertissements=avertissements,
    )


async def verifier(
    db: Session, *, hubspot: HubSpotClient | None = None
) -> tuple[dict[str, str], list[str]]:
    """Vérifie sur le portail **toutes** les valeurs en vigueur, défauts compris, sans rien
    écrire : une propriété renommée ou supprimée sur le portail depuis l'enregistrement se voit
    ici, et non à la première écriture refusée. Rend les écarts (clé → ce qui manque) et ce qui
    n'a pas pu être vérifié. HubSpot injoignable : l'`IntegrationError` remonte (`502`)."""
    en_vigueur = await run_in_threadpool(_valeurs_en_vigueur, db)
    erreurs, avertissements = await _verifier(hubspot or HubSpotClient(), en_vigueur, en_vigueur)
    return {erreur.loc[-1]: erreur.message for erreur in erreurs}, avertissements


# --- Options des listes de choix -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OptionsLues:
    """Les options d'une liste de choix et le nom de propriété sous lequel elles ont été lues :
    elles ne valent que tant que ce nom est en vigueur."""

    propriete: str
    #: Valeur → libellé, dans l'ordre du portail.
    options: dict[str, str]


async def options(
    db: Session, *, hubspot: HubSpotClient | None = None
) -> tuple[dict[str, OptionsLues], list[str]]:
    """Options du portail de chaque liste de choix dont des valeurs se règlent, lues sous le nom
    de propriété **en vigueur**, par clé de l'entrée de la propriété. Une propriété inconnue du
    portail ou sans options est absente : la page saisit alors ses valeurs en texte libre. Accès
    refusé : les listes de l'objet manquent, et un avertissement les nomme. HubSpot injoignable :
    l'`IntegrationError` remonte (`502`). Lu sans cache : la page suit souvent une modification
    des options sur le portail."""
    en_vigueur = await run_in_threadpool(_valeurs_en_vigueur, db)
    lu = await _lectures_portail(
        hubspot or HubSpotClient(), [liste.cle_propriete for liste in _LISTES]
    )
    rendues: dict[str, OptionsLues] = {}
    refusees: list[str] = []
    for liste in _LISTES:
        definitions = lu.get(liste.categorie)
        nom = en_vigueur[liste.cle_propriete]
        if not isinstance(definitions, dict):
            refusees.append(f"« {_PAR_CLE[liste.cle_propriete].libelle} »")
        elif lues := options_propriete(definitions, nom):
            rendues[liste.cle_propriete] = OptionsLues(nom, lues)
    if not refusees:
        return rendues, []
    return rendues, [
        f"Les options de {', '.join(refusees)} n'ont pas pu être lues : l'app privée HubSpot n'a "
        "pas accès aux définitions des propriétés. Saisissez les valeurs telles qu'elles figurent "
        "dans HubSpot."
    ]
