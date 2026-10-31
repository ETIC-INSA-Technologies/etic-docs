"""Cohérence du JSON d'étude avec sa transaction HubSpot — MET-17, PHA-04 (§5.4, §5.6).

Ce module tient **la référence** : ce que valent, pour une transaction et ses contacts donnés,
les blocs du JSON d'étude dont HubSpot fait foi (§5.4). La resynchronisation (MET-09) l'écrit,
le contrôle d'incohérence (MET-17) la compare.

Les deux partagent le **même code**, et c'est le point : une référence construite deux fois
finirait par diverger sur un arrondi ou un format de date, et la resynchronisation cesserait de
lever l'incohérence qu'une correction avait ouverte. Ici, « resynchroniser » et « ne plus
diverger » sont la même égalité.

Quatre natures d'incohérence en sortent (§5.1.1) :

- `json_divergent` — un bloc de provenance HubSpot corrigé par un administrateur (MET-17) ne
  correspond plus à la transaction : montants, dates, personnes. Elle se lève d'elle-même dès
  que la donnée cesse de diverger — typiquement à la resynchronisation suivante, qui réécrit
  ces blocs ;
- `phasage_incoherent` — un bloc de provenance phasage échoue aux contrôles de cohérence
  (§5.6) : intervenant non associé à la transaction, total de JEH, prix total — sur les seules
  phases facturées (GEN-16) —, et contrôles internes au JSON : répartition des JEH d'une phase
  entre ses intervenants, livrable ou élément à fournir par le client rattaché à aucune phase
  (GEN-16, 2026-10-20) ;
- `livrables_a_rattacher` — un document de livrable désigne un livrable que le JSON ne porte
  plus (MET-20). Sans HubSpot, et **non bloquante** : elle ne refuse que la régénération de
  l'orphelin ;
- `montant_incoherent` — le montant de la transaction ne vaut pas le total signé sans frais
  plus les frais effectifs (§15.37). Bloquante, sauf pour la fixation des frais qui la répare.

Le module est **pur** : aucun accès base, aucune écriture. Les pourcentages de frais par
défaut des Paramètres (ADM-04) lui sont passés par l'appelant, qui seul a la session.
"""

from __future__ import annotations

import logging
import math
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from pydantic import TypeAdapter, ValidationError

from app.core.constants import (
    CHAMPS_JSON_HUBSPOT,
    CONTROLE_ELEMENT_CLIENT_SANS_PHASE,
    CONTROLE_INTERVENANT_NON_ASSOCIE,
    CONTROLE_LIVRABLE_PVFR_ORPHELIN,
    CONTROLE_LIVRABLE_SANS_PHASE,
    CONTROLE_MONTANT_TRANSACTION,
    CONTROLE_PRIX_TOTAL,
    CONTROLE_REPARTITION_JEH_PHASE,
    CONTROLE_TOTAL_JEH,
    INCOHERENCE_JSON_DIVERGENT,
    INCOHERENCE_LIVRABLES_A_RATTACHER,
    INCOHERENCE_MONTANT_INCOHERENT,
    INCOHERENCE_PHASAGE_INCOHERENT,
    PROPRIETE_NB_JEH,
    PROPRIETE_PRIX_TOTAL,
)
from app.integrations.hubspot import ContactAssocie
from app.models import Etude
from app.schemas.etude_json import DateISO, arrondir_montant
from app.services import roles_hubspot
from app.services.incoherences import Constat
from app.services.redaction_incoherences import SANS_OBJET, phrase_repartition

logger = logging.getLogger(__name__)

#: Champ du bloc `transaction` → propriété HubSpot de la transaction (montants en euros).
#: Relevé du portail du 2026-09-23, vérifié sur huit transactions :
#: `amount = total_signe_sans_frais + frais_de_gestion + eco_participation`.
PROPRIETES_MONTANTS: Final[dict[str, str]] = {
    "montant": "amount",
    "total_signe_sans_frais": "total_signe_sans_frais",
    "montant_frais_gestion": "frais_de_gestion",
    "montant_eco_participation": "eco_participation",
}

#: Champs du bloc `transaction` qui portent des **frais** (§5.4.4, décision §15.8 amendée le
#: 2026-10-04), dans l'ordre de priorité de leur montant effectif : saisie de la carte
#: (`frais_saisis`), propriété de la transaction, pourcentage par défaut des Paramètres
#: (ADM-04). `montant` et `total_signe_sans_frais` n'y figurent pas — ils sont propres à
#: l'étude, et aucune valeur par défaut n'aurait de sens.
CHAMPS_FRAIS: Final[tuple[str, ...]] = (
    "montant_frais_gestion",
    "montant_eco_participation",
)

#: Champ du bloc `dates` → propriété HubSpot de la transaction.
PROPRIETES_DATES: Final[dict[str, str]] = {
    "signature": "date_signature",
    "fin_etude": "date_de_fin",
}

# `PROPRIETE_NB_JEH` (nombre de JEH vendus) et `PROPRIETE_PRIX_TOTAL` (prix des phases,
# `total_signe_sans_frais` et non `amount`, qui y ajoute les frais : décision du 2026-09-23)
# vivent dans `core/constants.py` : la rédaction des écarts les cite aussi.

#: Écart toléré **par JEH** entre le prix des phases et le total signé (§5.6).
#:
#: L'écart ne vient pas du nombre de phases mais de l'**arrondi du prix unitaire du JEH** :
#: un prix arrondi à l'euro décale le total d'autant de fois qu'il y a de JEH. La tolérance
#: grandit donc avec le nombre de JEH, pas avec le découpage en phases — deux études de même
#: volume découpées différemment doivent être jugées pareil. Relevé du portail : transaction
#: 1779, 4 JEH à 338 € = 1352 € calculés contre 1350 € signés, soit 2 € d'écart pour 4 JEH.
TOLERANCE_PAR_JEH: Final[float] = 1.0

#: Plancher de la tolérance, pour une étude dont les phases ne portent aucun JEH : sans lui,
#: un centime d'arrondi suffirait à ouvrir une incohérence.
TOLERANCE_MINIMALE: Final[float] = 1.0


def tolerance_prix_total(nb_jeh_total: Any) -> float:
    """Écart admis, en euros, entre le prix des phases et le total signé sans frais (§5.6)."""
    if (
        isinstance(nb_jeh_total, (int, float))
        and not isinstance(nb_jeh_total, bool)
        and nb_jeh_total > 0
    ):
        return max(TOLERANCE_MINIMALE, TOLERANCE_PAR_JEH * float(nb_jeh_total))
    return TOLERANCE_MINIMALE


_ADAPTATEUR_DATE: Final[TypeAdapter[Any]] = TypeAdapter(DateISO)


# --- Lecture des propriétés HubSpot -------------------------------------------------------


def _nombre_hubspot(proprietes: Mapping[str, Any], nom: str) -> float | None:
    """Nombre d'une propriété HubSpot (`"13790"`, `"9170.0"`), ou `None` si vide ou illisible.

    HubSpot sert les nombres sous forme de chaînes, vides quand la propriété n'est pas
    renseignée. Une valeur illisible est journalisée et laissée vide plutôt que de bloquer la
    synchronisation des autres blocs : rien n'est inventé à sa place.
    """
    brut = proprietes.get(nom)
    if brut is None or (isinstance(brut, str) and not brut.strip()):
        return None
    try:
        valeur: float | None = float(brut)
    except (TypeError, ValueError):
        valeur = None
    if valeur is None or not math.isfinite(valeur):
        logger.warning("propriété HubSpot numérique illisible", extra={"propriete": nom})
        return None
    return valeur


def montant_hubspot(proprietes: Mapping[str, Any], nom: str) -> float | None:
    """Montant d'une propriété HubSpot, arrondi au centime, ou `None`."""
    valeur = _nombre_hubspot(proprietes, nom)
    return None if valeur is None else arrondir_montant(valeur)


def prix_jeh_transaction(proprietes: Mapping[str, Any]) -> float | None:
    """Prix unitaire du JEH vendu, déduit de la transaction (PHA-04, amendé le 2026-10-05).

    Un phasage laisse ce prix au chargé d'affaires : c'est la transaction qui le porte, sous la
    forme du prix des phases divisé par le nombre de JEH. Le prix des phases est
    `total_signe_sans_frais` ; à défaut, `amount` moins les frais de gestion et
    l'éco-participation — la relation vérifiée sur le portail (§5.4.1), un frais à `0` étant un
    montant négocié, pas une absence. `None` quand il ne se déduit pas : une propriété manque,
    le nombre de JEH est nul, ou le prix des phases serait négatif.
    """
    nb_jeh = _nb_jeh_diviseur(proprietes)
    prix_phases = _prix_phases_transaction(proprietes)
    if nb_jeh is None or prix_phases is None:
        return None
    return arrondir_montant(prix_phases / nb_jeh)


def proprietes_prix_jeh_manquantes(proprietes: Mapping[str, Any]) -> list[str]:
    """Propriétés à renseigner pour que `prix_jeh_transaction` aboutisse, dans l'ordre où une
    consigne les cite : le nombre de JEH, puis le prix des phases — sous le nom de
    `total_signe_sans_frais`, le plus direct à remplir, même quand `amount` et les frais
    auraient suffi. Vide quand le prix se déduit."""
    manquantes = []
    if _nb_jeh_diviseur(proprietes) is None:
        manquantes.append(PROPRIETE_NB_JEH)
    if _prix_phases_transaction(proprietes) is None:
        manquantes.append(PROPRIETE_PRIX_TOTAL)
    return manquantes


def _nb_jeh_diviseur(proprietes: Mapping[str, Any]) -> float | None:
    """Nombre de JEH de la transaction, s'il peut diviser un prix (renseigné et positif)."""
    nb_jeh = _nombre_hubspot(proprietes, PROPRIETE_NB_JEH)
    return nb_jeh if nb_jeh is not None and nb_jeh > 0 else None


def _prix_phases_transaction(proprietes: Mapping[str, Any]) -> float | None:
    """Prix des phases porté par la transaction (`prix_jeh_transaction`), ou `None`."""
    prix_phases = montant_hubspot(proprietes, PROPRIETE_PRIX_TOTAL)
    if prix_phases is None:
        montant, frais_gestion, eco_participation = (
            montant_hubspot(proprietes, PROPRIETES_MONTANTS[champ])
            for champ in ("montant", "montant_frais_gestion", "montant_eco_participation")
        )
        if montant is None or frais_gestion is None or eco_participation is None:
            return None
        prix_phases = montant - frais_gestion - eco_participation
    return None if prix_phases < 0 else prix_phases


def texte_hubspot(proprietes: Mapping[str, Any], nom: str) -> str | None:
    """Propriété HubSpot **texte**, telle quelle, ou `None` si elle n'est pas renseignée.

    HubSpot rend une propriété non renseignée en chaîne vide, pas en `null` : sans ce nettoyage,
    une adresse absente passerait pour renseignée et laisserait une ligne vide dans un
    récapitulatif de mission (GEN-07). Même compensation que `montant_hubspot` et
    `date_hubspot` — ce module est la maison des lecteurs de propriétés.

    **Aucune conversion de type**, à la différence des deux autres : `code_postal` et
    `n__de_securite_social` sont des propriétés numériques **non formatées** du portail, donc à
    zéros de tête conservés (`01190`), et les passer par un entier les perdrait.
    """
    brut = proprietes.get(nom)
    if brut is None:
        return None
    texte = str(brut).strip()
    return texte or None


def date_hubspot(proprietes: Mapping[str, Any], nom: str) -> str | None:
    """Date d'une propriété HubSpot (`"2026-01-07"`), ou `None` si vide ou illisible.

    Une propriété de type date est servie en `AAAA-MM-JJ` ; un horodatage ISO complet est
    ramené à sa date. Validée par le type du schéma, pour qu'une valeur inattendue côté CRM
    laisse le champ vide au lieu de faire échouer la resynchronisation.
    """
    brut = proprietes.get(nom)
    if not isinstance(brut, str) or not brut.strip():
        return None
    texte = brut.strip()[:10]
    try:
        _ADAPTATEUR_DATE.validate_python(texte)
    except ValidationError:
        logger.warning("propriété HubSpot de date illisible", extra={"propriete": nom})
        return None
    return texte


# --- Référence : les blocs dont HubSpot fait foi -------------------------------------------


def _bloc(
    proprietes: Mapping[str, Any], lire: Callable[..., Any], champs: Mapping[str, str]
) -> dict[str, Any]:
    return {champ: lire(proprietes, nom) for champ, nom in champs.items()}


def _dates(proprietes: Mapping[str, Any]) -> dict[str, Any]:
    """Bloc `dates`, vidé en bloc quand les deux dates se contredisent.

    Une fin d'étude antérieure à la signature ne passerait pas la validation du bloc et ferait
    échouer toute la resynchronisation — Personnes compris. Rien ne dit laquelle des deux est
    fausse : les deux restent vides jusqu'à correction dans HubSpot, et l'écart est journalisé.
    """
    dates = _bloc(proprietes, date_hubspot, PROPRIETES_DATES)
    if dates["signature"] and dates["fin_etude"] and dates["fin_etude"] < dates["signature"]:
        logger.warning(
            "dates HubSpot incohérentes : fin d'étude antérieure à la signature",
            extra={"signature": dates["signature"], "fin_etude": dates["fin_etude"]},
        )
        return dict.fromkeys(dates)
    return dates


def montants_frais(
    base_sans_frais: float | None,
    *,
    fixes: Mapping[str, float],
    pourcentages: Mapping[str, float],
) -> dict[str, float | None]:
    """Montant en euros de chaque frais, fixé ou exprimé en % du **prix total signé** (§5.4.4).

    Le prix total signé **inclut** les frais : `T = S + Σ frais`, où `S` est le prix sans frais.
    Un frais à `p` % vaut `p × T`, donc `T = (S + Σ fixes) / (1 − Σ p)`. Avec S = 1000 €, 15 %
    de frais de gestion et 3 % d'éco-participation : T = 1219,51 €, soit 182,93 € et 36,59 €.

    Un frais en pourcentage reste `None` sans prix connu, ou si les pourcentages atteignent
    100 % ensemble — l'équation n'a alors pas de solution. Un frais fixe est rendu tel quel.
    """
    resultat: dict[str, float | None] = {
        champ: arrondir_montant(montant) for champ, montant in fixes.items()
    }
    if not pourcentages:
        return resultat
    somme = sum(pourcentages.values())
    if base_sans_frais is None or somme >= 100:
        resultat.update(dict.fromkeys(pourcentages))
        return resultat
    total = (base_sans_frais + sum(fixes.values())) / (1 - somme / 100)
    for champ, pourcentage in pourcentages.items():
        resultat[champ] = arrondir_montant(total * pourcentage / 100)
    return resultat


def prix_des_phases(payload: Mapping[str, Any]) -> float | None:
    """Σ `nb_jeh × prix_jeh` des phases **facturées** du payload, ou `None` sans phase (MET-06).

    C'est le « prix total des phases » de MET-19, base des frais par défaut quand la transaction
    ne porte pas de total signé : le `prix_total` du JSON, dont une phase offerte ou
    optionnelle est exclue (GEN-16, §15.17) — ni l'une ni l'autre n'est vendue.

    Recalculé ici plutôt que lu dans `totaux` : le payload n'est pas encore validé, et un
    phasage tout juste appliqué n'y a pas encore recalculé ses totaux.
    """
    phases = [phase for phase in payload.get("phases") or [] if isinstance(phase, Mapping)]
    if not phases:
        return None
    try:
        return arrondir_montant(
            sum(
                float(phase["nb_jeh"]) * float(phase["prix_jeh"])
                for phase in phases
                if not (phase.get("offerte") or phase.get("optionnelle"))
            )
        )
    except (KeyError, TypeError, ValueError):
        return None


def frais_saisis_du_payload(payload: Mapping[str, Any]) -> dict[str, float]:
    """Montants fixés depuis la carte (`frais_saisis`), pour qu'ils priment et soient conservés."""
    bloc = payload.get("frais_saisis") or {}
    if not isinstance(bloc, Mapping):
        return {}
    return {
        champ: float(bloc[champ])
        for champ in CHAMPS_FRAIS
        if isinstance(bloc.get(champ), (int, float)) and not isinstance(bloc.get(champ), bool)
    }


def transaction_hubspot(
    proprietes: Mapping[str, Any],
    *,
    pourcentages_defauts: Mapping[str, float],
    frais_saisis: Mapping[str, float],
    prix_phases: float | None,
) -> dict[str, float | None]:
    """Bloc `transaction`, frais **effectifs** compris (§5.4.4, décision §15.8 du 2026-10-04).

    Pour chaque frais, le premier qui existe l'emporte : le montant **fixé depuis la carte**
    (`frais_saisis`), la **propriété** de la transaction, puis le **pourcentage par défaut** des
    Paramètres (ADM-04), appliqué au prix total signé. Ce prix part de `total_signe_sans_frais`,
    à défaut du prix des phases ; sans l'un ni l'autre, le frais reste vide et la génération
    refusera la donnée manquante (GEN-04) — inventer un montant ici produirait un devis faux.

    La propriété se décide sur `is None`, jamais sur la fausseté d'une valeur : `frais_de_gestion`
    à `"0"` est un montant négocié à zéro, pas une propriété vide, et le défaut ne l'écrase pas.
    """
    bloc = _bloc(proprietes, montant_hubspot, PROPRIETES_MONTANTS)
    fixes: dict[str, float] = {}
    pourcentages: dict[str, float] = {}
    for champ in CHAMPS_FRAIS:
        hubspot = bloc[champ]
        if champ in frais_saisis:
            fixes[champ] = frais_saisis[champ]
        elif hubspot is not None:
            fixes[champ] = hubspot
        elif champ in pourcentages_defauts:
            pourcentages[champ] = pourcentages_defauts[champ]
    if sum(pourcentages.values()) >= 100:
        logger.warning(
            "pourcentages de frais par défaut ≥ 100 %, montants laissés vides",
            extra={"pourcentages": dict(pourcentages)},
        )
    base = bloc["total_signe_sans_frais"]
    bloc.update(
        montants_frais(
            prix_phases if base is None else base, fixes=fixes, pourcentages=pourcentages
        )
    )
    return bloc


def identifiants_par_role(contacts: Sequence[ContactAssocie]) -> dict[str, list[str]]:
    """Identifiants de contact des intervenants et des clients, dans l'ordre des associations.

    Les libellés d'association sont traduits **exclusivement** par
    `roles_hubspot.role_metier_connu` (MET-03) : « Client.e » désigne le *client*, et
    « Signataire » le signataire des documents. Confondre les deux enverrait une convention au
    mauvais contact — d'où l'interdiction d'interpréter un
    libellé ailleurs que dans ce module de mapping.

    Un libellé hors périmètre ETIC Docs est **ignoré** et non une erreur (NFR-06) : HubSpot peut
    porter d'autres associations sans que la synchronisation en pâtisse. Un contact portant
    plusieurs libellés apparaît dans chacune des listes correspondantes — c'est le cas d'un
    client également payeur.
    """
    #: Seuls ces deux rôles ont une liste dans le bloc Personnes (§5.4.5). `signataire` et
    #: `payeur` désignent des destinataires de documents, résolus à la génération (Lot 2).
    par_role = {
        roles_hubspot.ROLE_INTERVENANT: "intervenants",
        roles_hubspot.ROLE_CLIENT: "clients",
    }
    listes: dict[str, list[str]] = {"intervenants": [], "clients": []}
    for contact in contacts:
        for libelle in contact.libelles:
            liste = par_role.get(roles_hubspot.role_metier_connu(libelle) or "")
            if liste is None or contact.contact_id in listes[liste]:
                continue
            listes[liste].append(contact.contact_id)
    return listes


def personnes_hubspot(
    contacts: Sequence[ContactAssocie], *, retributions: Mapping[str, float | None]
) -> dict[str, list[dict[str, Any]]]:
    """Bloc Personnes reconstruit depuis les associations de la transaction (§5.2, §5.4.5).

    `retributions` reporte le **taux de rétribution** déjà enregistré de chaque intervenant :
    il appartient à la fenêtre de rétribution (GEN-08), pas à HubSpot, et une
    resynchronisation ne doit pas l'effacer (critère d'acceptation de MET-09). Un intervenant
    que la transaction n'associe plus disparaît avec son taux : il n'est plus de l'étude.
    """
    listes = identifiants_par_role(contacts)
    return {
        "intervenants": [
            {
                "hubspot_contact_id": identifiant,
                "taux_retribution": retributions.get(identifiant),
            }
            for identifiant in listes["intervenants"]
        ],
        "clients": [{"hubspot_contact_id": identifiant} for identifiant in listes["clients"]],
    }


def blocs_hubspot(
    proprietes: Mapping[str, Any],
    contacts: Sequence[ContactAssocie],
    *,
    payload: Mapping[str, Any],
    pourcentages_defauts: Mapping[str, float],
) -> dict[str, Any]:
    """Les trois blocs dont HubSpot fait foi (§5.4), prêts à être fusionnés dans `payload`.

    Du payload courant ne sont repris que ce qu'ETIC Docs détient : les taux de rétribution, les
    frais fixés depuis la carte et le prix des phases, base des frais par défaut.
    """
    return {
        "transaction": transaction_hubspot(
            proprietes,
            pourcentages_defauts=pourcentages_defauts,
            frais_saisis=frais_saisis_du_payload(payload),
            prix_phases=prix_des_phases(payload),
        ),
        "dates": _dates(proprietes),
        "personnes": personnes_hubspot(contacts, retributions=retributions_du_payload(payload)),
    }


def retributions_du_payload(payload: Mapping[str, Any]) -> dict[str, float | None]:
    """Taux de rétribution enregistrés, par identifiant de contact — pour les reporter."""
    personnes = payload.get("personnes")
    intervenants = personnes.get("intervenants") if isinstance(personnes, dict) else None
    if not isinstance(intervenants, list):
        return {}
    return {
        str(intervenant.get("hubspot_contact_id")): intervenant.get("taux_retribution")
        for intervenant in intervenants
        if isinstance(intervenant, dict) and intervenant.get("hubspot_contact_id")
    }


# --- Comparaison : ce qu'une correction ferait diverger (MET-17) ---------------------------


def _champs_divergents(
    payload: Mapping[str, Any], reference: Mapping[str, Any]
) -> dict[str, dict[str, Any]]:
    """Champs de provenance HubSpot qui ne correspondent plus à la transaction, par chemin, avec
    la valeur de chaque côté (`etic_docs`, `hubspot`) — de quoi montrer l'écart, pas seulement
    le nommer.

    Le payload comparé est la forme **normalisée** (`payload_normalise`) : c'est elle qui est
    persistée, et c'est la seule qui se compare à la référence sans faux positif de type
    (`date` contre `"2026-09-01"`, `1600` contre `1600.0`).

    Le bloc Personnes est comparé sur les seuls **identifiants de contact** : le taux de
    rétribution qu'il porte vient de la fenêtre « Rétribution » (GEN-08), pas de HubSpot, et le
    compter comme une divergence ouvrirait une incohérence à chaque rétribution confirmée.
    """
    divergents: dict[str, dict[str, Any]] = {}
    for bloc in ("transaction", "dates"):
        actuel = payload.get(bloc) or {}
        for champ, attendu in reference[bloc].items():
            if actuel.get(champ) != attendu:
                divergents[f"{bloc}.{champ}"] = {"etic_docs": actuel.get(champ), "hubspot": attendu}

    personnes = payload.get("personnes") or {}
    for liste in ("intervenants", "clients"):
        actuels = _identifiants(personnes.get(liste))
        attendus = _identifiants(reference["personnes"][liste])
        if actuels != attendus:
            divergents[f"personnes.{liste}"] = {
                "etic_docs": sorted(actuels),
                "hubspot": sorted(attendus),
            }
    return divergents


def _identifiants(personnes: Any) -> set[str]:
    if not isinstance(personnes, list):
        return set()
    return {
        str(personne["hubspot_contact_id"])
        for personne in personnes
        if isinstance(personne, dict) and personne.get("hubspot_contact_id")
    }


def controles_phasage_en_echec(
    payload: Mapping[str, Any],
    proprietes: Mapping[str, Any],
    contacts: Sequence[ContactAssocie],
) -> dict[str, dict[str, Any]]:
    """Contrôles de cohérence du phasage en échec (§5.6), sur les blocs **appliqués ou à
    appliquer** au JSON, avec la valeur de chaque côté (`etic_docs`, `hubspot`).

    La **répartition des JEH d'une phase** (2026-10-04) ne compare rien à HubSpot : elle oppose
    le JSON à lui-même, pour que la CE (JEH des phases) et les RM (JEH par intervenant) ne se
    contredisent pas. Elle vit pourtant ici, et non dans le schéma : une analyse qui la viole
    doit passer `en_attente` avec l'écart nommé (PHA-04), et une édition qui la viole doit rester
    enregistrable, avec son incohérence (MET-17) — un refus du schéma ferait l'inverse.

    **Sans phase, aucun contrôle** : une étude qui n'a pas encore reçu d'analyse de phasage n'a
    ni intervenant de phase, ni total de JEH, ni prix — la confronter à la transaction
    signalerait une incohérence à chaque étude neuve. De même, chaque contrôle est sauté quand
    la propriété HubSpot qu'il compare n'est pas renseignée (une convention cadre n'a pas de
    montant).

    **Deux appelants, une seule règle** (PHA-04, MET-17). L'analyse de phasage
    (`services/analyse_phasage.py`) l'appelle sur le payload que l'application *produirait*,
    avant d'écrire quoi que ce soit : un écart met l'analyse en attente. Le contrôle
    d'incohérence l'appelle sur le payload déjà persisté, pour ouvrir ou lever
    `phasage_incoherent`. Les deux comparent la même chose, au même arrondi près — c'est ce qui
    fait qu'une analyse déclarée « prête » n'ouvre pas une incohérence dès qu'elle est
    appliquée.

    Le complément d'un résultat d'extraction — prix du JEH, intervenants et répartition —,
    lui, n'est pas ici : il n'a de sens qu'avant application. Il vit dans
    `services/phasage_resultat.py`, et ce qu'il produit est ensuite contrôlé ici, comme tout
    payload.
    """
    phases = payload.get("phases")
    if not isinstance(phases, list) or not phases:
        return {}

    echecs: dict[str, dict[str, Any]] = {}
    associes = set(identifiants_par_role(contacts)["intervenants"])
    cites = {
        str(intervenant["hubspot_contact_id"])
        for phase in phases
        if isinstance(phase, dict)
        for intervenant in phase.get("intervenants") or []
        if isinstance(intervenant, dict) and intervenant.get("hubspot_contact_id")
    }
    if cites - associes:
        echecs[CONTROLE_INTERVENANT_NON_ASSOCIE] = {
            "etic_docs": sorted(cites - associes),
            "hubspot": None,
        }

    repartition = _repartitions_en_echec(phases)
    if repartition:
        echecs[CONTROLE_REPARTITION_JEH_PHASE] = repartition

    # Totaux des seules phases **facturées** (GEN-16, §15.17) : une phase offerte est réalisée
    # mais pas vendue, une optionnelle n'est que proposée — la transaction ne porte ni l'une ni
    # l'autre. `prix_total` les exclut déjà ; `nb_jeh_total` compterait les offertes.
    totaux = payload.get("totaux") or {}
    nb_jeh_factures = totaux.get("nb_jeh_factures")
    nb_jeh_vendus = _nombre_hubspot(proprietes, PROPRIETE_NB_JEH)
    if nb_jeh_vendus is not None and nb_jeh_factures != nb_jeh_vendus:
        echecs[CONTROLE_TOTAL_JEH] = {
            "etic_docs": nb_jeh_factures,
            "hubspot": nb_jeh_vendus,
        }

    total_signe = montant_hubspot(proprietes, PROPRIETE_PRIX_TOTAL)
    prix_total = totaux.get("prix_total")
    if (
        total_signe is not None
        and isinstance(prix_total, (int, float))
        and abs(float(prix_total) - total_signe) > tolerance_prix_total(nb_jeh_factures)
    ):
        echecs[CONTROLE_PRIX_TOTAL] = {"etic_docs": prix_total, "hubspot": total_signe}
    return echecs


def _repartitions_en_echec(phases: Sequence[Any]) -> dict[str, Any] | None:
    """Phases dont les intervenants ne se répartissent pas exactement les JEH (§5.6).

    Deux fautes, un seul contrôle : une somme des JEH des intervenants différente des JEH de la
    phase, ou un même intervenant cité deux fois — la CE vendrait alors un nombre de JEH et les
    RM en annonceraient un autre. Une phase **sans intervenant** n'est pas contrôlée : la liste
    reste vide tant qu'aucune analyse n'a été appliquée (schéma v2), et une phase posée à la
    main ne dit pas encore qui fait quoi.

    Les valeurs gardent la forme commune des contrôles (`etic_docs` : une phrase par phase ;
    `hubspot` : rien, HubSpot ne porte pas la répartition), lisible dans les détails consignés.
    L'affichage, lui, se rédige depuis `phases`, le détail chiffré — pour l'écart d'analyse
    comme pour l'incohérence (`redaction_incoherences._phrases_repartition`).
    """
    fautives: list[dict[str, Any]] = []
    for index, phase in enumerate(phases):
        if not isinstance(phase, dict):
            continue
        intervenants = [i for i in phase.get("intervenants") or [] if isinstance(i, dict)]
        if not intervenants:
            continue
        identifiants = [str(i.get("hubspot_contact_id")) for i in intervenants]
        doublons = sorted({ident for ident in identifiants if identifiants.count(ident) > 1})
        repartis = sum(
            i["nb_jeh"]
            for i in intervenants
            if isinstance(i.get("nb_jeh"), (int, float)) and not isinstance(i["nb_jeh"], bool)
        )
        nb_jeh = phase.get("nb_jeh")
        if repartis == nb_jeh and not doublons:
            continue
        fautives.append(
            {
                "numero": phase.get("numero") or index + 1,
                "nb_jeh": nb_jeh,
                "nb_jeh_repartis": repartis,
                "doublons": doublons,
            }
        )
    if not fautives:
        return None
    return {
        "etic_docs": [phrase_repartition(phase) for phase in fautives],
        "hubspot": SANS_OBJET,
        "phases": fautives,
    }


def constats(
    payload: Mapping[str, Any],
    *,
    etude: Etude,
    proprietes: Mapping[str, Any],
    contacts: Sequence[ContactAssocie],
    pourcentages_defauts: Mapping[str, float],
    documents_livrable: Sequence[DocumentLivrable] = (),
) -> list[Constat]:
    """Incohérences que porte (ou que porterait) ce JSON d'étude — MET-17.

    Sert deux appelants au mot près : la **simulation**, qui n'en annonce que ce que la
    modification ajoute (`constats_crees`), et l'**écriture**, qui les consigne tous. Même
    entrée, même sortie : une resynchronisation qui rétablit les blocs HubSpot rend la liste
    vide, donc lève les épisodes ouverts.

    `phasage_incoherent` réunit les écarts avec la transaction (`controles_phasage_en_echec`)
    et les contrôles du rattachement à une phase (`controles_rattachement_en_echec`).

    `documents_livrable` : les documents de l'étude qui désignent un livrable (MET-20), pour le
    contrôle de l'orphelin (`constats_livrables`).
    """
    reference = blocs_hubspot(
        proprietes, contacts, payload=payload, pourcentages_defauts=pourcentages_defauts
    )
    resultat: list[Constat] = []

    champs = _champs_divergents(payload, reference)
    if champs:
        resultat.append(
            Constat(
                nature=INCOHERENCE_JSON_DIVERGENT,
                etude_id=etude.id,
                details={"numero": etude.numero, "champs": list(champs), "valeurs": champs},
            )
        )

    phasage = _constat(
        INCOHERENCE_PHASAGE_INCOHERENT,
        etude,
        {
            **controles_phasage_en_echec(payload, proprietes, contacts),
            **controles_rattachement_en_echec(payload),
        },
    )
    if phasage is not None:
        resultat.append(phasage)
    montant = constat_montant(payload, etude=etude)
    return [
        *resultat,
        *constats_livrables(payload, etude=etude, documents_livrable=documents_livrable),
        *([montant] if montant is not None else []),
    ]


def _constat(nature: str, etude: Etude, controles: Mapping[str, Any]) -> Constat | None:
    """L'incohérence `nature` des contrôles en échec, nommés dans ses détails ; `None` s'il n'y
    en a aucun."""
    if not controles:
        return None
    return Constat(
        nature=nature,
        etude_id=etude.id,
        details={"numero": etude.numero, "controles": list(controles), "valeurs": dict(controles)},
    )


def constat_rattachement(payload: Mapping[str, Any], *, etude: Etude) -> Constat | None:
    """`phasage_incoherent` des seuls contrôles internes du rattachement à une phase
    (`controles_rattachement_en_echec`), `None` s'ils passent.

    Pour une écriture qui n'a pas pu relire la transaction (`etudes_json._lire_pour_coherence`) :
    les contrôles avec HubSpot sont sautés, ceux-là ne dépendent que du payload."""
    return _constat(INCOHERENCE_PHASAGE_INCOHERENT, etude, controles_rattachement_en_echec(payload))


def constats_sans_hubspot(payload: Mapping[str, Any], *, etude: Etude) -> list[Constat]:
    """Ce que le payload dit seul, sans la transaction : rattachement à une phase (GEN-16) et
    montant (§15.37). Pour une écriture qui n'a pas pu relire la transaction."""
    return [
        constat
        for constat in (
            constat_rattachement(payload, etude=etude),
            constat_montant(payload, etude=etude),
        )
        if constat is not None
    ]


# --- Rattachement à une phase (GEN-16) : contrôles internes, bloquants ----------------------


def _elements(payload: Mapping[str, Any], liste: str) -> list[Mapping[str, Any]]:
    return [element for element in payload.get(liste) or [] if isinstance(element, Mapping)]


def _non_rattaches(
    elements: Sequence[Mapping[str, Any]],
    numeros: Collection[Any],
    phases_citees: Callable[[Mapping[str, Any]], list[Any]],
) -> list[dict[str, Any]]:
    """Éléments d'une liste qui ne citent aucune phase, ou en citent une que l'étude n'a pas,
    avec leur numéro — leur position, à partir de 1 (L1, L2… pour un livrable, MET-20) — et
    leur nom."""
    return [
        {"position": rang, "nom": element.get("nom")}
        for rang, element in enumerate(elements, start=1)
        if not (citees := phases_citees(element)) or any(n not in numeros for n in citees)
    ]


def _phase_du_livrable(livrable: Mapping[str, Any]) -> list[Any]:
    phase = livrable.get("phase")
    return [] if phase is None else [phase]


def _phases_de_l_element(element: Mapping[str, Any]) -> list[Any]:
    phases = element.get("phases")
    return list(phases) if isinstance(phases, list) else []


def controles_rattachement_en_echec(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Contrôles internes du rattachement à une phase (GEN-16, décision du 2026-10-20) :
    `livrable_sans_phase` — un livrable sans phase, ou qui cite une phase que l'étude n'a pas —
    et `element_client_sans_phase` — un élément à fournir par le client qui n'en cite aucune,
    ou en cite une absente. Chacun nomme ses éléments en `{"position": n, "nom": …}`.

    Ils rejoignent l'incohérence `phasage_incoherent` du JSON (`constats`), **bloquante** comme
    elle : la génération est refusée, la fenêtre de correction et l'aperçu restent ouverts
    (`synchronisation_action.ACTIONS_TOLERANTES`). Sans HubSpot, et hors des écarts d'une
    analyse (`controles_phasage_en_echec`, PHA-04) : une analyse dont un livrable n'a pas de
    phase reste prête, son aperçu montre le rattachement absent, et on le corrige avant ou
    après l'application.

    **Sans phase, aucun contrôle**, comme pour les contrôles du phasage : il n'y a rien à quoi
    rattacher, et le signaler sur une étude qui attend son phasage ne dirait rien d'utile.
    """
    phases = _elements(payload, "phases")
    if not phases:
        return {}
    numeros = {phase.get("numero") for phase in phases}
    echecs: dict[str, Any] = {}
    livrables = _non_rattaches(_elements(payload, "livrables"), numeros, _phase_du_livrable)
    if livrables:
        echecs[CONTROLE_LIVRABLE_SANS_PHASE] = {"livrables": livrables}
    elements = _non_rattaches(_elements(payload, "elements_client"), numeros, _phases_de_l_element)
    if elements:
        echecs[CONTROLE_ELEMENT_CLIENT_SANS_PHASE] = {"elements_client": elements}
    return echecs


# --- Documents de livrable orphelins (MET-20) : signalés, non bloquants ---------------------


@dataclass(frozen=True, slots=True)
class DocumentLivrable:
    """Un document de livrable de l'étude (MET-20), tel que le contrôle de l'orphelin le lit :
    lu en base par l'appelant, qui seul a la session."""

    document_id: int
    nom_fichier: str
    livrable_id: str


def _documents_orphelins(
    payload: Mapping[str, Any], documents: Sequence[DocumentLivrable]
) -> list[dict[str, Any]]:
    """Documents de livrable dont le livrable n'est plus dans le JSON, nommés (MET-20)."""
    presents = {
        livrable.get("id")
        for livrable in payload.get("livrables") or []
        if isinstance(livrable, Mapping)
    }
    return [
        {"document_id": document.document_id, "nom_fichier": document.nom_fichier}
        for document in documents
        if document.livrable_id not in presents
    ]


def constats_livrables(
    payload: Mapping[str, Any],
    *,
    etude: Etude,
    documents_livrable: Sequence[DocumentLivrable] = (),
) -> list[Constat]:
    """Incohérence `livrables_a_rattacher` du payload — sans HubSpot, qu'elle ne compare pas.

    Elle porte un **contrôle nommé**, comme `phasage_incoherent` : `livrable_pvfr_orphelin`.
    Non bloquante (`synchronisation_action.ACTIONS_TOLERANTES`) : signalée avec les autres
    (MET-17), elle ne refuse que la régénération du document orphelin
    (`documents.verifier_livrable`). Un livrable sans phase n'en est plus (2026-10-20) : c'est
    un contrôle bloquant de `phasage_incoherent` (`controles_rattachement_en_echec`).

    Le contrôle se vérifie **toujours** : `documents_livrable` sont les documents de l'étude
    qui désignent un livrable ; ceux dont le livrable a quitté le JSON sont nommés. Il se lève
    dès que le livrable réapparaît, que le document est rattaché à un autre livrable, ou qu'il
    disparaît.
    """
    orphelins = _documents_orphelins(payload, documents_livrable)
    if not orphelins:
        return []
    controles = {CONTROLE_LIVRABLE_PVFR_ORPHELIN: {"documents": orphelins}}
    constat = _constat(INCOHERENCE_LIVRABLES_A_RATTACHER, etude, controles)
    return [constat] if constat is not None else []


# --- Montant de la transaction (§15.37) : bloquant, sauf pour la fixation des frais --------


#: Champs du bloc `transaction` dont `montant` est la somme (`PROPRIETES_MONTANTS`).
COMPOSANTES_MONTANT: Final[tuple[str, ...]] = ("total_signe_sans_frais", *CHAMPS_FRAIS)


def controles_montant_en_echec(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Contrôle `montant_transaction` : `transaction.montant` doit valoir
    `total_signe_sans_frais` + frais de gestion + éco-participation, à `TOLERANCE_MINIMALE`
    près — les frais tirés d'un pourcentage par défaut sont arrondis au centime chacun.

    La relation est celle du portail (`PROPRIETES_MONTANTS`), appliquée aux frais **effectifs**
    du JSON — fixés depuis la carte, propriété de la transaction ou défaut des Paramètres —,
    puisque ce sont eux que les documents impriment à côté du montant. Sans phase requise : le
    bloc `transaction` ne vient pas du phasage. Sauté dès qu'un des quatre montants manque —
    une convention cadre n'a pas de montant, et un frais vide refuse déjà la génération
    (GEN-04).

    Valeurs : `etic_docs` est la somme recomposée, `hubspot` le montant de la transaction, et
    `composantes` le détail de la somme, que le message cite.
    """
    bloc = payload.get("transaction")
    if not isinstance(bloc, Mapping):
        return {}
    montant = bloc.get("montant")
    composantes = {champ: bloc.get(champ) for champ in COMPOSANTES_MONTANT}
    if not all(
        isinstance(valeur, (int, float)) and not isinstance(valeur, bool)
        for valeur in (montant, *composantes.values())
    ):
        return {}
    somme = arrondir_montant(sum(composantes.values()))
    if abs(montant - somme) <= TOLERANCE_MINIMALE:
        return {}
    return {
        CONTROLE_MONTANT_TRANSACTION: {
            "etic_docs": somme,
            "hubspot": montant,
            "composantes": composantes,
        }
    }


def constat_montant(payload: Mapping[str, Any], *, etude: Etude) -> Constat | None:
    """`montant_incoherent` du payload, sans HubSpot : `constats` l'établit avec les autres, et
    la fixation des frais seule (`etudes_json.appliquer_frais`), qui la répare ou la cause."""
    return _constat(INCOHERENCE_MONTANT_INCOHERENT, etude, controles_montant_en_echec(payload))


#: Natures que `constats` sait établir : ce que l'appelant peut lever quand la liste est vide.
NATURES_JSON: Final[tuple[str, ...]] = (
    INCOHERENCE_JSON_DIVERGENT,
    INCOHERENCE_PHASAGE_INCOHERENT,
    INCOHERENCE_LIVRABLES_A_RATTACHER,
    INCOHERENCE_MONTANT_INCOHERENT,
)

#: Clé des détails d'un constat qui énumère ses écarts : champs divergents, contrôles en échec.
_CLES_ECARTS: Final[dict[str, str]] = {
    INCOHERENCE_JSON_DIVERGENT: "champs",
    INCOHERENCE_PHASAGE_INCOHERENT: "controles",
    INCOHERENCE_LIVRABLES_A_RATTACHER: "controles",
    INCOHERENCE_MONTANT_INCOHERENT: "controles",
}


def constats_crees(avant: Sequence[Constat], apres: Sequence[Constat]) -> list[Constat]:
    """Ce que `apres` constate de plus qu'`avant` : les incohérences qu'une édition **créerait**
    (MET-17), et non celles que le JSON portait déjà.

    La simulation confronte à la même transaction le payload enregistré et le payload édité.
    Un écart déjà présent — un montant changé dans HubSpot depuis la dernière synchronisation,
    un pourcentage de frais par défaut modifié dans les Paramètres — n'est pas le fait de la
    modification : l'annoncer comme tel en ferait porter la responsabilité à l'administrateur.

    Le rapprochement se fait **par champ ou par contrôle**, pas par valeur : une valeur
    divergente remplacée par une autre valeur divergente ne crée rien. Un constat dont il ne
    reste aucun écart disparaît ; les autres ne gardent que les écarts nouveaux, et leurs
    valeurs.
    """
    deja = {
        constat.nature: set(constat.details.get(_CLES_ECARTS[constat.nature]) or ())
        for constat in avant
    }
    crees: list[Constat] = []
    for constat in apres:
        cle = _CLES_ECARTS[constat.nature]
        nouveaux = [
            ecart
            for ecart in constat.details.get(cle) or ()
            if ecart not in deja.get(constat.nature, set())
        ]
        if not nouveaux:
            continue
        valeurs = constat.details.get("valeurs") or {}
        details = {
            **constat.details,
            cle: nouveaux,
            "valeurs": {ecart: valeurs[ecart] for ecart in nouveaux if ecart in valeurs},
        }
        crees.append(Constat(nature=constat.nature, etude_id=constat.etude_id, details=details))
    return crees


#: Garde-fou : les chemins comparés sont exactement ceux déclarés au domaine (`core/constants`),
#: qui portent leurs libellés (`core/libelles.py`). Un champ ajouté au bloc `transaction` sans
#: libellé sortirait sinon brut dans le message d'incohérence.
CHAMPS_COMPARES: Final[tuple[str, ...]] = (
    *(f"transaction.{champ}" for champ in PROPRIETES_MONTANTS),
    *(f"dates.{champ}" for champ in PROPRIETES_DATES),
    "personnes.intervenants",
    "personnes.clients",
)

if set(CHAMPS_COMPARES) != set(CHAMPS_JSON_HUBSPOT):  # pragma: no cover - garde-fou d'import
    raise RuntimeError(
        "MET-17 : les champs comparés et core.constants.CHAMPS_JSON_HUBSPOT ont divergé — un "
        "champ sans libellé sortirait brut dans le message d'incohérence."
    )
