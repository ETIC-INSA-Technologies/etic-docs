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
- `montant_incoherent` — le montant de la transaction ne vaut pas le montant total sans frais
  plus les frais (§15.37). Bloquante, sauf pour la fixation des frais qui la répare.

Le module est **pur** : aucun accès base, aucune écriture.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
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
    TYPE_CONTRAT_CC,
)
from app.core.nombres import est_un_nombre, lire_nombre
from app.integrations.hubspot import ContactAssocie
from app.models import Etude
from app.schemas.etude_json import DateISO, arrondir_montant
from app.services import lignes_hubspot, roles_hubspot
from app.services.incoherences import Constat
from app.services.redaction_incoherences import SANS_OBJET, phrase_repartition

logger = logging.getLogger(__name__)

#: Champ du bloc `transaction` → propriété HubSpot de la transaction (montants en euros).
#: Relevé du portail du 2026-09-23, vérifié sur huit transactions :
#: `amount = montant_total_sans_frais + frais_de_gestion + eco_participation`.
PROPRIETES_MONTANTS: Final[dict[str, str]] = {
    "montant": "amount",
    "montant_total_sans_frais": "montant_total_sans_frais",
    "montant_frais_gestion": "frais_de_gestion",
    "montant_eco_participation": "eco_participation",
}

#: Les **frais** (§5.4.4), seule table : clé d'un frais (corps de la fixation, bloc
#: `regles_frais`, montants de `montants_frais`) → champ du bloc `transaction`, dont le libellé
#: est celui de `core/libelles.CHAMPS_JSON_ETUDE`. Des montants en euros, lus dans la
#: transaction comme les autres (§15.39) ; ETIC Docs les y écrit selon leur règle
#: (`services/montants_hubspot.py`, §15.39).
FRAIS: Final[dict[str, str]] = {
    "frais_gestion": "montant_frais_gestion",
    "eco_participation": "montant_eco_participation",
}

#: Champ du bloc `transaction` qui reflète le nombre de JEH de la transaction
#: (`PROPRIETE_NB_JEH`) : un nombre, lu à côté des montants.
CHAMP_NB_JEH: Final[str] = "nombre_de_jeh"

#: Durée de la garantie, en mois : propriété HubSpot de la transaction (« Durée de la garantie
#: (en mois) »), et champ du bloc `transaction` qui la reflète — un nombre, qu'une analyse écrit
#: dans HubSpot quand son document la donne (PHA-09).
PROPRIETE_GARANTIE: Final[str] = "garantie"
CHAMP_GARANTIE: Final[str] = "garantie_mois"

#: Champ du bloc `transaction` du montant total sans frais (`PROPRIETE_PRIX_TOTAL`).
CHAMP_SANS_FRAIS: Final[str] = "montant_total_sans_frais"

#: Champs du bloc `transaction` qui portent des frais (`FRAIS`).
CHAMPS_FRAIS: Final[tuple[str, ...]] = tuple(FRAIS.values())

#: Champ du bloc `dates` → propriété HubSpot de la transaction.
PROPRIETES_DATES: Final[dict[str, str]] = {
    "signature": "date_signature",
    "fin_etude": "date_de_fin",
}

# `PROPRIETE_NB_JEH` (nombre de JEH vendus) et `PROPRIETE_PRIX_TOTAL` (prix des phases,
# `montant_total_sans_frais` et non `amount`, qui y ajoute les frais : décision du 2026-09-23)
# vivent dans `core/constants.py` : la rédaction des écarts les cite aussi.

#: Écart toléré **par JEH** entre le prix des phases et le total signé (§5.6, §15.39) : le
#: demi-centime de l'arrondi au centime du prix du JEH. Un prix du JEH déduit d'un total
#: (1000 € pour 3 JEH → 333,33 €) ne retombe pas toujours au centime sur le total signé ; tout
#: écart plus grand est un prix réellement différent — 4 JEH à 338 € contre 1350 € signés — que
#: les documents imprimeraient sans qu'il s'additionne au total HT.
TOLERANCE_PAR_JEH: Final[float] = 0.005

#: Marge des comparaisons au centime, contre la représentation binaire des décimaux.
_EPSILON: Final[float] = 1e-6


def tolerance_prix_total(nb_jeh_total: Any) -> float:
    """Écart admis, en euros, entre le prix des phases et le total signé sans frais (§5.6)."""
    if est_un_nombre(nb_jeh_total) and nb_jeh_total > 0:
        return TOLERANCE_PAR_JEH * float(nb_jeh_total) + _EPSILON
    return _EPSILON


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
    valeur = lire_nombre(brut)
    if valeur is None:
        logger.warning("propriété HubSpot numérique illisible", extra={"propriete": nom})
        return None
    return valeur


def montant_hubspot(proprietes: Mapping[str, Any], nom: str) -> float | None:
    """Montant d'une propriété HubSpot, arrondi au centime, ou `None`."""
    valeur = _nombre_hubspot(proprietes, nom)
    return None if valeur is None else arrondir_montant(valeur)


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
    """Montant en euros de chaque frais, fixé ou en % du **montant total** (§5.4.4).

    Le montant total **inclut** les frais : `T = S + Σ frais`, où `S` est le montant sans frais.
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


def transaction_hubspot(proprietes: Mapping[str, Any]) -> dict[str, float | None]:
    """Bloc `transaction` : les montants de la transaction, tels quels (§5.4.4, §15.39).

    HubSpot est le seul stockage des montants. Une propriété vide laisse le champ vide, et la
    génération refuse la donnée manquante (GEN-04) en disant où la renseigner : rien n'est
    calculé ici à sa place — un défaut appliqué en silence changerait les montants d'une étude
    au gré des Paramètres. Un frais à `"0"` est un montant négocié à zéro, pas une absence.
    S'y ajoutent le nombre de JEH (`nombre_de_jeh`) et la durée de la garantie en mois
    (`garantie`), des nombres et non des montants.
    """
    return {
        **_bloc(proprietes, montant_hubspot, PROPRIETES_MONTANTS),
        CHAMP_NB_JEH: _nombre_hubspot(proprietes, PROPRIETE_NB_JEH),
        CHAMP_GARANTIE: _nombre_hubspot(proprietes, PROPRIETE_GARANTIE),
    }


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
) -> dict[str, Any]:
    """Les trois blocs dont HubSpot fait foi (§5.4), prêts à être fusionnés dans `payload`.

    Du payload courant ne sont repris que les taux de rétribution, qu'ETIC Docs détient.
    """
    return {
        "transaction": transaction_hubspot(proprietes),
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
    # Une phase vendue a sa ligne pour référence (§15.41), que le payload reflète lui-même.
    divergents.update(lignes_hubspot.divergences(payload))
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
    la propriété HubSpot qu'il compare n'est pas renseignée : `montants_non_renseignes` le dit,
    en avertissement.

    **Deux appelants, une seule règle** (PHA-04, MET-17). L'analyse de phasage
    (`services/analyse_phasage.py`) l'appelle sur le payload que l'application *produirait*,
    et sur la transaction que l'écriture de ses montants laissera
    (`montants_hubspot.transaction_projetee`, §15.39), avant d'écrire quoi que ce soit : un
    écart met l'analyse en attente. Le contrôle d'incohérence l'appelle sur le payload déjà
    persisté, pour ouvrir ou lever `phasage_incoherent` — à l'application, sur la même
    transaction projetée. Les deux comparent la même chose, au même arrondi près — c'est ce qui
    fait qu'une analyse déclarée « prête » n'ouvre pas une incohérence dès qu'elle est
    appliquée.

    Le complément d'un résultat d'extraction — prix du JEH par défaut, intervenants et
    répartition —, lui, n'est pas ici : il n'a de sens qu'avant application. Il vit dans
    `services/phasage_resultat.py`, et ce qu'il produit est ensuite contrôlé ici, comme tout
    payload.
    """
    phases = _elements(payload, "phases")
    if not phases:
        return {}

    echecs: dict[str, dict[str, Any]] = {}
    associes = set(identifiants_par_role(contacts)["intervenants"])
    cites = {
        str(intervenant["hubspot_contact_id"])
        for phase in phases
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
    # Lus sous la forme du bloc `transaction`, comme `montants_non_renseignes` dit ce qui manque
    # (`_COMPAREES_TOTAUX_PHASAGE`) : une valeur absente l'est au même sens des deux côtés.
    transaction = transaction_hubspot(proprietes)
    totaux = payload.get("totaux") or {}
    nb_jeh_factures = totaux.get("nb_jeh_factures")
    nb_jeh_vendus = transaction[CHAMP_NB_JEH]
    if nb_jeh_vendus is not None and nb_jeh_factures != nb_jeh_vendus:
        echecs[CONTROLE_TOTAL_JEH] = {
            "etic_docs": nb_jeh_factures,
            "hubspot": nb_jeh_vendus,
        }

    total_signe = transaction[CHAMP_SANS_FRAIS]
    prix_total = totaux.get("prix_total")
    if (
        total_signe is not None
        and est_un_nombre(prix_total)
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
        repartis = sum(i["nb_jeh"] for i in intervenants if est_un_nombre(i.get("nb_jeh")))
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
    reference = blocs_hubspot(proprietes, contacts, payload=payload)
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
            **_controles_internes(payload),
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


def _controles_internes(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Contrôles `phasage_incoherent` internes au payload, en échec : rattachement à une phase
    (`controles_rattachement_en_echec`), phases face à leurs lignes reflétées
    (`lignes_hubspot.controles_phasage`)."""
    return {**controles_rattachement_en_echec(payload), **lignes_hubspot.controles_phasage(payload)}


def constat_rattachement(payload: Mapping[str, Any], *, etude: Etude) -> Constat | None:
    """`phasage_incoherent` des seuls contrôles internes au payload (`_controles_internes`),
    `None` s'ils passent.

    Pour une écriture qui n'a pas pu relire la transaction (`etudes_json._lire_pour_coherence`) :
    les contrôles avec HubSpot sont sautés, ceux-là ne dépendent que du payload."""
    return _constat(INCOHERENCE_PHASAGE_INCOHERENT, etude, _controles_internes(payload))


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
    analyse (`controles_phasage_en_echec`, PHA-04) : dans une analyse, la même règle est un
    manque bloquant (`phasage_resultat.manques_bloquants`, PHA-10), qui retient l'application
    tant que le rattachement manque ; ici, elle garde l'écriture du JSON — édition, correction —
    qui en perdrait un.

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
COMPOSANTES_MONTANT: Final[tuple[str, ...]] = (CHAMP_SANS_FRAIS, *CHAMPS_FRAIS)

#: Ce que compare la recomposition du montant (`_controle_recomposition`) : le montant et ses
#: composantes, champs du bloc `transaction` — sautée si l'un manque.
_COMPAREES_RECOMPOSITION: Final[tuple[str, ...]] = ("montant", *COMPOSANTES_MONTANT)

#: Ce que comparent les totaux du phasage (`controles_phasage_en_echec`), quand l'étude a des
#: phases : le nombre de JEH et le montant total sans frais — chacun sauté s'il manque.
_COMPAREES_TOTAUX_PHASAGE: Final[tuple[str, ...]] = (CHAMP_NB_JEH, CHAMP_SANS_FRAIS)


def montant_recompose(composantes: Iterable[float | None]) -> float | None:
    """Montant de la transaction selon la relation du portail : la somme, au centime, du total
    signé sans frais et des deux frais (`COMPOSANTES_MONTANT`) ; `None` s'il en manque un."""
    valeurs = list(composantes)
    if any(valeur is None for valeur in valeurs):
        return None
    return arrondir_montant(sum(valeurs))  # type: ignore[arg-type]


def egal_au_centime(a: float | None, b: float | None) -> bool:
    """Deux montants connus et égaux au centime près."""
    return a is not None and b is not None and abs(a - b) <= _EPSILON


def controles_montant_en_echec(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Contrôles de `montant_incoherent` : la recomposition du montant
    (`_controle_recomposition`), et, quand la transaction a des lignes, le montant et les frais
    face à leurs lignes (`lignes_hubspot.controles_montant`, §15.41).

    Une convention cadre n'est pas contrôlée (`porte_des_montants`). Une autre étude à qui une
    valeur manque l'est sur ce qui est là, et `montants_non_renseignes` dit ce qui n'a pas pu
    l'être."""
    if not porte_des_montants(payload):
        return {}
    return {
        **_controle_recomposition(payload),
        **lignes_hubspot.controles_montant(payload, FRAIS),
    }


def _controle_recomposition(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Contrôle `montant_transaction` : `transaction.montant` doit valoir, au centime,
    `montant_total_sans_frais` + frais de gestion + éco-participation.

    La relation est celle du portail (`PROPRIETES_MONTANTS`). Les quatre montants viennent de
    HubSpot (§15.39) : ETIC Docs les y écrit ensemble (`services/montants_hubspot.py`), et ce
    contrôle rattrape une modification faite à la main dans la transaction. Sans phase requise :
    le bloc `transaction` ne vient pas du phasage. Sauté dès qu'un des quatre montants manque —
    `montants_non_renseignes` le dit, en avertissement, et un frais vide refuse déjà la
    génération (GEN-04).

    Valeurs : `etic_docs` est la somme recomposée, `hubspot` le montant de la transaction, et
    `composantes` le détail de la somme, que le message cite.
    """
    bloc = payload.get("transaction")
    if not isinstance(bloc, Mapping) or _manquants(bloc, _COMPAREES_RECOMPOSITION):
        return {}
    montant = bloc.get("montant")
    composantes = {champ: bloc.get(champ) for champ in COMPOSANTES_MONTANT}
    somme = montant_recompose(composantes.values())
    if egal_au_centime(montant, somme):
        return {}
    return {
        CONTROLE_MONTANT_TRANSACTION: {
            "etic_docs": somme,
            "hubspot": montant,
            "composantes": composantes,
        }
    }


# --- Vérification des montants impossible (§15.37) : un avertissement, pas une incohérence ---


def porte_des_montants(payload: Mapping[str, Any]) -> bool:
    """Faux pour une convention cadre, seule étude sans montant (§5.1.1, §15.37) : ni ses
    montants ne sont contrôlés, ni leur absence n'est signalée."""
    etude = payload.get("etude")
    return not (isinstance(etude, Mapping) and etude.get("type_contrat") == TYPE_CONTRAT_CC)


def _manquants(transaction: Mapping[str, Any], champs: Iterable[str]) -> list[str]:
    """Les champs d'un bloc `transaction` qui n'y sont pas des nombres : non renseignés dans
    HubSpot. La seule définition d'une valeur absente, pour les contrôles qui la sautent comme
    pour l'avertissement qui le dit."""
    return [champ for champ in champs if not est_un_nombre(transaction.get(champ))]


def valeurs_comparees(payload: Mapping[str, Any]) -> list[str]:
    """Ce que comparent les contrôles des montants de ce payload, chacun selon ce qu'il déclare :
    la recomposition du montant (`_COMPAREES_RECOMPOSITION`), les totaux du phasage s'il y a
    des phases (`_COMPAREES_TOTAUX_PHASAGE`), les lignes s'il y a des phases vendues
    (`lignes_hubspot.valeurs_comparees`). Des champs du bloc `transaction`, et `lignes` ; rien
    pour une étude sans montant (`porte_des_montants`)."""
    if not porte_des_montants(payload):
        return []
    comparees = [
        *_COMPAREES_RECOMPOSITION,
        *(_COMPAREES_TOTAUX_PHASAGE if _elements(payload, "phases") else ()),
        *lignes_hubspot.valeurs_comparees(payload),
    ]
    return list(dict.fromkeys(comparees))


def montants_non_renseignes(payload: Mapping[str, Any]) -> list[str]:
    """Ce que HubSpot ne renseigne pas et qu'un contrôle des montants compare — les
    comparaisons sautées faute de valeur (§15.37), dans l'ordre de `valeurs_comparees`.

    Lu dans le bloc `transaction` du payload, reflet de HubSpot (`_manquants`), et dans ses
    `lignes` ; vide si rien ne manque. La rédaction est celle de
    `redaction_incoherences.verification_montants`."""
    bloc = payload.get("transaction")
    transaction = bloc if isinstance(bloc, Mapping) else {}
    comparees = valeurs_comparees(payload)
    lignes = lignes_hubspot.VALEUR_LIGNES
    manques = set(_manquants(transaction, [valeur for valeur in comparees if valeur != lignes]))
    if lignes in comparees and not _elements(payload, "lignes"):
        manques.add(lignes)
    return [valeur for valeur in comparees if valeur in manques]


def constat_montant(payload: Mapping[str, Any], *, etude: Etude) -> Constat | None:
    """`montant_incoherent` du payload, sans HubSpot : `constats` l'établit avec les autres, et
    `constats_sans_hubspot` seul. Ses détails disent aussi si l'étude a des phases
    (`avec_phases`) : la consigne propose alors de les corriger, le montant pouvant être juste
    et les phases fausses."""
    constat = _constat(INCOHERENCE_MONTANT_INCOHERENT, etude, controles_montant_en_echec(payload))
    if constat is not None:
        constat.details["avec_phases"] = bool(_elements(payload, "phases"))
    return constat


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
    f"transaction.{CHAMP_NB_JEH}",
    f"transaction.{CHAMP_GARANTIE}",
    *(f"dates.{champ}" for champ in PROPRIETES_DATES),
    "personnes.intervenants",
    "personnes.clients",
)

if set(CHAMPS_COMPARES) != set(CHAMPS_JSON_HUBSPOT):  # pragma: no cover - garde-fou d'import
    raise RuntimeError(
        "MET-17 : les champs comparés et core.constants.CHAMPS_JSON_HUBSPOT ont divergé - un "
        "champ sans libellé sortirait brut dans le message d'incohérence."
    )
