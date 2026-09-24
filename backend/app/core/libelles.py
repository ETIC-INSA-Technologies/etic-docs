"""Libellés d'affichage des listes contrôlées — **source unique** pour l'admin et la carte.

Les valeurs **stockées** restent en ASCII sans accent (`envoye`, `signe` — `DATABASE.md` §2) ;
le texte montré à un membre est rédigé ici, une seule fois, et servi par l'API à côté du code
(champs `*_libelle` des schémas). Ni l'admin ni la carte ne recopient ces tables pour afficher
une valeur : c'est ainsi qu'elles avaient divergé (« Saisie admin » d'un côté, « admin ETIC
Docs » de l'autre).

Seule exception, côté admin : les **options des listes déroulantes** (filtres, formulaires)
doivent exister avant toute réponse. `frontend/src/lib/libelles.ts` en garde donc une copie,
que `tests/test_libelles.py` confronte mot pour mot à ce module.

Ce module ne dépend de rien, comme `core/constants.py` : les schémas l'importent sans cycle.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

#: Statuts de document (DATA-03), dans l'ordre du cycle de vie.
STATUTS_DOCUMENT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "brouillon": "Brouillon",
        "envoye": "Envoyé",
        "signe": "Signé",
    }
)

#: Types de contrat, libellés tels qu'ils figurent dans HubSpot : les messages qui les citent
#: doivent être reconnus des membres.
TYPES_CONTRAT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "CE": "Convention d'étude",
        "CC": "Convention cadre",
        "BC": "Bon de commande",
    }
)

#: Familles du référentiel des types de document.
FAMILLES_DOCUMENT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "contractuel": "Contractuel",
        "tresorerie": "Trésorerie",
        "autre": "Autre",
    }
)

#: Rôles **métier** des destinataires. Jamais les noms internes des libellés d'association
#: HubSpot (`signataire_decideur`…) : leur traduction est le monopole de
#: `services/roles_hubspot.py`.
ROLES_METIER: Final[Mapping[str, str]] = MappingProxyType(
    {
        "client": "Client.e",
        "intervenant": "Intervenant.e",
        "signataire": "Signataire des documents légaux",
        "payeur": "Payeur",
    }
)

#: Provenance de la dernière écriture du JSON d'étude.
SOURCES_SYNCHRONISATION: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hubspot": "HubSpot",
        "admin": "Saisie dans l'admin",
    }
)

#: Natures d'incohérence entre une étude et sa transaction : titre du bandeau de la carte,
#: colonne « Nature » de l'admin.
NATURES_INCOHERENCE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "identifiant_en_double": "Identifiant d'étude déjà attribué",
        "numero_divergent": "Transaction renommée",
        "type_contradictoire": "Type de contrat incohérent",
        "transaction_introuvable": "Transaction supprimée de HubSpot",
        "json_divergent": "JSON d'étude corrigé, divergent de HubSpot",
        "phasage_incoherent": "Phasage incohérent avec la transaction",
    }
)

#: Champs du JSON d'étude dont HubSpot fait foi, tels qu'un message d'incohérence les nomme
#: (`core/constants.py::CHAMPS_JSON_HUBSPOT`). Rédigés pour être lus dans une énumération :
#: « … ne correspond plus à sa transaction (montant de la transaction, date de signature) ».
CHAMPS_JSON_ETUDE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "transaction.montant": "montant de la transaction",
        "transaction.total_signe_sans_frais": "total signé sans frais",
        "transaction.montant_frais_gestion": "montant des frais de gestion",
        "transaction.montant_eco_participation": "montant de l'éco-participation",
        "dates.signature": "date de signature",
        "dates.fin_etude": "date de fin d'étude",
        "personnes.intervenants": "intervenants",
        "personnes.clients": "clients",
    }
)

#: Contrôles de cohérence du phasage avec la transaction, tels qu'un message les nomme.
CONTROLES_PHASAGE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "intervenant_non_associe": "un intervenant non associé à la transaction",
        "total_jeh": "le nombre total de JEH",
        "prix_total": "le prix total",
    }
)

#: Vocabulaire d'action du journal d'audit (`DATABASE.md` §4.7,
#: `services/audit.py::ACTIONS_CONNUES`).
ACTIONS_AUDIT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "document.import": "Import de document",
        "document.statut": "Changement de statut",
        "json.edition": "Édition du JSON d'étude",
        "json.resynchronisation": "Resynchronisation du JSON",
        "type.modification": "Modification du référentiel",
        "compte.liage": "Liage de compte",
        "parametre.modification": "Modification de paramètre",
        "etude.creation": "Création d'étude",
        "etude.alignement_hubspot": "Alignement de l'étude sur HubSpot",
        "etude.rattachement": "Rattachement à une transaction",
        "incoherence.detection": "Incohérence détectée",
        "incoherence.levee": "Incohérence levée",
    }
)

#: Services externes nommés dans une indisponibilité (`details.service` des erreurs `502`,
#: `integrations/base.py` et `auth/etic_members.py`). L'annuaire est celui d'ETIC Members.
SERVICES_EXTERNES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hubspot": "HubSpot",
        "drive": "Google Drive",
        "annuaire": "ETIC Members",
        "etic_members": "ETIC Members",
    }
)

#: Nature de l'auteur d'un événement d'audit.
ACTEURS_AUDIT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "membre": "Membre",
        "systeme": "Système",
    }
)


def libelle(table: Mapping[str, str], valeur: str) -> str:
    """Libellé de `valeur`, ou la valeur elle-même si la table ne la connaît pas.

    Seul le journal d'audit peut porter une valeur hors table (une action retirée du
    vocabulaire reste dans l'historique) : la montrer telle quelle vaut mieux que la masquer.
    """
    return table.get(valeur, valeur)
