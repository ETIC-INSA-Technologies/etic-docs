"""Rédaction d'une incohérence pour l'affichage — cahier §5.1.1.

Une incohérence se lit en deux temps, et c'est tout ce qu'elle affiche :

- une **comparaison**, ligne à ligne : ce que porte ETIC Docs, ce que porte HubSpot ;
- un **message** d'une phrase : quoi faire.

Rédigée à la lecture, depuis la nature et les détails consignés, pour pouvoir évoluer sans
reprendre les épisodes déjà ouverts. Une incohérence déjà consignée et un écart seulement
annoncé (simulation d'une édition du JSON, MET-17) passent par la même fonction : ce qui est
annoncé avant confirmation est mot pour mot ce que l'écran des incohérences affichera ensuite.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Final

from app.core import libelles
from app.core.constants import (
    CONTROLE_INTERVENANT_NON_ASSOCIE,
    CONTROLE_PRIX_TOTAL,
    CONTROLE_REPARTITION_JEH_PHASE,
    CONTROLE_TOTAL_JEH,
    ECART_AUCUN_INTERVENANT,
    ECART_PRIX_JEH_INDETERMINE,
    ECART_REPARTITION_A_SAISIR,
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_JSON_DIVERGENT,
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_PHASAGE_INCOHERENT,
    INCOHERENCE_TRANSACTION_INTROUVABLE,
)
from app.core.errors import CODE_INVALID_CONTRACT_TYPE
from app.core.typographie import montant_francais
from app.schemas.incoherence import LigneComparaison

#: Côté sur lequel la donnée n'existe pas (ETIC Docs ne stocke pas le nom de la transaction).
SANS_OBJET: Final[str] = "—"
#: Donnée attendue mais vide.
NON_RENSEIGNE: Final[str] = "Non renseigné"

#: Consigne commune aux écarts que la carte sait corriger en faisant suivre l'étude.
_SUIVRE_OU_CORRIGER: Final[str] = (
    "Si HubSpot est juste, {action} depuis la carte HubSpot ; sinon, {correction} dans HubSpot."
)


@dataclass(frozen=True, slots=True)
class Redaction:
    comparaison: list[LigneComparaison]
    message: str


def _ligne(libelle: str, etic_docs: object, hubspot: object) -> LigneComparaison:
    return LigneComparaison(
        libelle=libelle,
        etic_docs=NON_RENSEIGNE if etic_docs in (None, "") else str(etic_docs),
        hubspot=NON_RENSEIGNE if hubspot in (None, "") else str(hubspot),
    )


# --- Valeurs ------------------------------------------------------------------------------


def _nombre(valeur: object) -> str | None:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return None
    if float(valeur).is_integer():
        return f"{int(valeur):,}".replace(",", " ")
    return f"{valeur:,.2f}".replace(",", " ").replace(".", ",")


def _montant(valeur: object) -> str | None:
    """Montant en euros lisible, dans la forme exacte des documents générés.

    La forme vient de `core/typographie.py` : un prix comparé à HubSpot dans un écran
    d'incohérence s'écrit comme dans la convention qui l'engage, à l'octet près. Le rendu
    des nombres nus, lui, reste propre à ce module (`_nombre`) : un écran écrit `4` là où un
    document écrit `4,00`.
    """
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        return None
    return montant_francais(valeur)


def _date(valeur: object) -> str | None:
    """`2026-09-01` → `01/09/2026` ; toute autre forme est rendue telle quelle."""
    if not isinstance(valeur, str) or not valeur:
        return None
    annee, _, reste = valeur[:10].partition("-")
    mois, _, jour = reste.partition("-")
    return f"{jour}/{mois}/{annee}" if jour else valeur


def _contacts(valeur: object) -> str:
    nombre = len(valeur) if isinstance(valeur, list) else 0
    if nombre == 0:
        return "Aucun"
    return f"{nombre} contact" + ("s" if nombre > 1 else "")


def _type(code: object) -> str | None:
    return libelles.TYPES_CONTRAT.get(str(code)) if code else None


def _valeurs(details: Mapping[str, Any], cle: str) -> dict[str, Any] | None:
    """Valeurs consignées des deux côtés pour `cle` (`etic_docs`, `hubspot`), ou `None` pour un
    épisode consigné sans elles."""
    valeurs = details.get("valeurs")
    paire = valeurs.get(cle) if isinstance(valeurs, dict) else None
    return paire if isinstance(paire, dict) else None


def _cles(details: Mapping[str, Any], cle: str) -> list[str]:
    valeurs = details.get(cle)
    return [str(valeur) for valeur in valeurs] if isinstance(valeurs, list) else []


# --- Natures ------------------------------------------------------------------------------


def _identifiant_en_double(details: Mapping[str, Any]) -> Redaction:
    detenteur = details.get("hubspot_deal_id_detenteur")
    nom = details.get("dealname")
    comparaison = [
        _ligne(
            f"Identifiant {details.get('numero', '?')}",
            f"Étude de la transaction {detenteur}"
            if detenteur
            else "Étude d'une autre transaction",
            f"Revendiqué par « {nom} »" if nom else "Revendiqué par cette transaction",
        )
    ]
    if details.get("detenteur_revendique") is False:
        message = (
            "L'ancienne transaction ne désigne plus l'étude : rattachez-la à celle-ci depuis la "
            "carte HubSpot."
        )
    else:
        message = (
            "Deux transactions désignent la même étude : renommez l'une des deux dans HubSpot."
        )
    return Redaction(comparaison, message)


def _transaction_introuvable(details: Mapping[str, Any], hubspot_deal_id: str | None) -> Redaction:
    survivante = details.get("hubspot_deal_id_survivant")
    comparaison = [
        _ligne(
            "Transaction",
            hubspot_deal_id or SANS_OBJET,
            f"Fusionnée dans {survivante}" if survivante else "Supprimée",
        )
    ]
    if survivante:
        message = f"Rattachez l'étude depuis la carte HubSpot de la transaction {survivante}."
    else:
        message = (
            "Restaurez la transaction depuis la corbeille HubSpot, ou rattachez l'étude à sa "
            "remplaçante depuis la carte de celle-ci."
        )
    return Redaction(comparaison, message)


def _json_divergent(details: Mapping[str, Any]) -> Redaction:
    comparaison = []
    for chemin in _cles(details, "champs"):
        libelle = libelles.libelle(libelles.CHAMPS_JSON_ETUDE, chemin)
        paire = _valeurs(details, chemin)
        if paire is None:
            comparaison.append(_ligne(libelle, SANS_OBJET, SANS_OBJET))
            continue
        etic_docs, hubspot = paire.get("etic_docs"), paire.get("hubspot")
        if chemin.startswith("personnes."):
            docs_affiche, hubspot_affiche = _contacts(etic_docs), _contacts(hubspot)
            if docs_affiche == hubspot_affiche:
                hubspot_affiche += " (pas les mêmes)"
        elif chemin.startswith("dates."):
            docs_affiche, hubspot_affiche = _date(etic_docs), _date(hubspot)
        else:
            docs_affiche, hubspot_affiche = _montant(etic_docs), _montant(hubspot)
        comparaison.append(_ligne(libelle, docs_affiche, hubspot_affiche))
    return Redaction(
        comparaison,
        "Resynchronisez l'étude pour reprendre HubSpot, ou corrigez la transaction dans HubSpot.",
    )


def phrase_repartition(phase: Mapping[str, Any]) -> str:
    """`Phase 2 : 8 JEH répartis sur 10 et intervenant cité plusieurs fois`.

    Sert aussi aux valeurs d'un écart d'analyse (`coherence_json`, `rediger_ecart`) : l'écart
    et l'incohérence se lisent mot pour mot pareil.
    """
    fautes = []
    if phase.get("nb_jeh_repartis") != phase.get("nb_jeh"):
        fautes.append(f"{phase.get('nb_jeh_repartis')} JEH répartis sur {phase.get('nb_jeh')}")
    doublons = phase.get("doublons") or []
    if doublons:
        fautes.append(
            "intervenant cité plusieurs fois"
            if len(doublons) == 1
            else "intervenants cités plusieurs fois"
        )
    # « et », pas une virgule : `rediger_ecart` joint déjà les phases par des virgules.
    return f"Phase {phase.get('numero')} : " + " et ".join(fautes)


def _repartition(libelle: str, paire: Mapping[str, Any]) -> list[LigneComparaison]:
    """Une ligne par phase mal répartie : le contrôle est interne au JSON, et HubSpot n'en porte
    aucune contrepartie — d'où `SANS_OBJET` de ce côté, et non « Non renseigné »."""
    phases = paire.get("phases")
    if not isinstance(phases, list) or not phases:
        return [_ligne(libelle, SANS_OBJET, SANS_OBJET)]
    return [
        _ligne(
            libelle,
            phrase_repartition(phase) if isinstance(phase, dict) else SANS_OBJET,
            SANS_OBJET,
        )
        for phase in phases
    ]


def _totaux(controle: str, etic_docs: object, hubspot: object) -> tuple[object, object]:
    """Les deux côtés d'un contrôle de totaux : JEH en nombre, prix en euros."""
    if controle == CONTROLE_TOTAL_JEH:
        return _nombre(etic_docs), _nombre(hubspot)
    if controle == CONTROLE_PRIX_TOTAL:
        return _montant(etic_docs), _montant(hubspot)
    return SANS_OBJET, SANS_OBJET


def _phasage_incoherent(details: Mapping[str, Any]) -> Redaction:
    comparaison: list[LigneComparaison] = []
    controles = _cles(details, "controles")
    for controle in controles:
        libelle = libelles.libelle(libelles.CONTROLES_PHASAGE, controle)
        paire = _valeurs(details, controle) or {}
        etic_docs, hubspot = paire.get("etic_docs"), paire.get("hubspot")
        if paire and controle == CONTROLE_REPARTITION_JEH_PHASE:
            comparaison.extend(_repartition(libelle, paire))
            continue
        if not paire:
            ligne = _ligne(libelle, SANS_OBJET, SANS_OBJET)
        elif controle == CONTROLE_INTERVENANT_NON_ASSOCIE:
            ligne = _ligne(libelle, _contacts(etic_docs), "Non associés à la transaction")
        else:
            ligne = _ligne(libelle, *_totaux(controle, etic_docs, hubspot))
        comparaison.append(ligne)
    if controles and set(controles) <= {CONTROLE_REPARTITION_JEH_PHASE}:
        # Écart interne au phasage : HubSpot n'y est pour rien, le corriger n'y changerait rien.
        return Redaction(comparaison, "Reprenez le phasage de l'étude.")
    return Redaction(
        comparaison, "Corrigez la transaction dans HubSpot, ou reprenez le phasage de l'étude."
    )


def _numero_divergent(details: Mapping[str, Any]) -> Redaction:
    en_base = details.get("numero_en_base")
    derive = details.get("numero_derive")
    if derive:
        return Redaction(
            [_ligne("Identifiant", en_base, derive)],
            _SUIVRE_OU_CORRIGER.format(
                action="renumérotez l'étude", correction="renommez la transaction"
            ),
        )
    return Redaction(
        [
            _ligne("Identifiant", en_base, "Illisible dans le nom"),
            _ligne("Nom de la transaction", SANS_OBJET, details.get("dealname")),
        ],
        "Le nom doit commencer par l'identifiant (« NNNN - libellé », ou « NNNN - BC n » pour "
        "un bon de commande) : corrigez-le dans HubSpot.",
    )


def _type_contradictoire(details: Mapping[str, Any]) -> Redaction:
    en_base = _type(details.get("type_en_base"))
    brut = details.get("type_hubspot")
    raison = details.get("raison")
    if raison == CODE_INVALID_CONTRACT_TYPE:
        return Redaction(
            [_ligne("Type de contrat", en_base, f"Inconnu (« {brut} »)" if brut else None)],
            "Renseignez le type de contrat de la transaction dans HubSpot.",
        )
    if raison:
        return Redaction(
            [
                _ligne("Type de contrat", en_base, _type(brut) or brut),
                _ligne("Nom de la transaction", SANS_OBJET, details.get("dealname")),
            ],
            "Le type de contrat ne correspond pas à la forme du nom : corrigez l'un ou l'autre "
            "dans HubSpot.",
        )
    return Redaction(
        [_ligne("Type de contrat", en_base, _type(brut))],
        _SUIVRE_OU_CORRIGER.format(
            action="alignez l'étude", correction="corrigez le type de contrat"
        ),
    )


def _ecart_du_complement(ecart: str, etic_docs: object, hubspot: object) -> tuple[str, str]:
    """Les deux côtés d'un écart du complément de l'analyse (PHA-04, amendé le 2026-10-05).

    Ils ne comparent pas deux valeurs : ils disent ce qui manque pour compléter le phasage, et
    où. Valeurs brutes posées par `phasage_resultat.completer` : pour la répartition, son motif
    et le nombre d'intervenants.
    """
    if ecart == ECART_AUCUN_INTERVENANT:
        return "Phases sans intervenant", "Aucun contact associé avec le libellé « Intervenant.e »"
    if ecart == ECART_PRIX_JEH_INDETERMINE:
        return "Absent du phasage", "Nombre de JEH, montant ou frais non renseignés"
    return (
        _MOTIFS_REPARTITION.get(str(etic_docs), "À saisir"),
        f"{hubspot} intervenants" if isinstance(hubspot, int) else SANS_OBJET,
    )


#: Pourquoi une répartition saisie est à revoir (`phasage_resultat.REPARTITION_*`).
_MOTIFS_REPARTITION: Final[Mapping[str, str]] = {
    "phases_modifiees": "À revoir : les JEH des phases ont changé depuis la saisie",
    "contact_desassocie": "À revoir : elle donne des JEH à un contact qui n'est plus intervenant",
}


_ECARTS_DU_COMPLEMENT: Final[frozenset[str]] = frozenset(
    {ECART_AUCUN_INTERVENANT, ECART_REPARTITION_A_SAISIR, ECART_PRIX_JEH_INDETERMINE}
)


def _liste(valeur: object) -> str | None:
    """Phrases de répartition, jointes par des virgules."""
    if not isinstance(valeur, list):
        return None
    return ", ".join(str(element) for element in valeur) or None


def rediger_ecart(ecart: str, valeurs: Mapping[str, Any]) -> LigneComparaison:
    """Un écart d'analyse (PHA-04) rédigé pour l'affichage, comme une ligne d'incohérence.

    Les écarts de totaux sont les contrôles mêmes de `phasage_incoherent` (MET-17) : mis en
    forme ici par les mêmes fonctions, ils se lisent mot pour mot comme l'incohérence qu'ils
    ouvriraient. L'admin et la carte affichent la ligne telle quelle.
    """
    libelle = libelles.libelle(libelles.ECARTS_PHASAGE, ecart)
    etic_docs, hubspot = valeurs.get("etic_docs"), valeurs.get("hubspot")
    if ecart in _ECARTS_DU_COMPLEMENT:
        return _ligne(libelle, *_ecart_du_complement(ecart, etic_docs, hubspot))
    if ecart == CONTROLE_REPARTITION_JEH_PHASE:
        return _ligne(libelle, _liste(etic_docs), SANS_OBJET)
    return _ligne(libelle, *_totaux(ecart, etic_docs, hubspot))


def rediger(
    nature: str, details: Mapping[str, Any], *, hubspot_deal_id: str | None = None
) -> Redaction:
    """Comparaison et message d'une incohérence, depuis sa nature et ses détails."""
    if nature == INCOHERENCE_IDENTIFIANT_EN_DOUBLE:
        return _identifiant_en_double(details)
    if nature == INCOHERENCE_TRANSACTION_INTROUVABLE:
        return _transaction_introuvable(details, hubspot_deal_id)
    if nature == INCOHERENCE_JSON_DIVERGENT:
        return _json_divergent(details)
    if nature == INCOHERENCE_PHASAGE_INCOHERENT:
        return _phasage_incoherent(details)
    if nature == INCOHERENCE_NUMERO_DIVERGENT:
        return _numero_divergent(details)
    return _type_contradictoire(details)
