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

#: Origine d'un document (GEN-03, ADM-02) : ce qui l'a fait entrer dans ETIC Docs.
ORIGINES_DOCUMENT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "importe": "Importé",
        "genere": "Généré",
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

#: Familles du référentiel des types de document (cahier §5.3).
FAMILLES_DOCUMENT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "commercial": "Commercial",
        "contractuel": "Contractuel",
        "intervenant": "Intervenant",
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

#: Formats de rendu d'une balise de template, tels que l'éditeur des types les propose.
FORMATS_BALISE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "texte": "Texte",
        "montant": "Montant en euros",
        "date": "Date",
        "liste": "Liste",
    }
)

#: Formats d'un template de génération (ADM-03, GEN-03), par type MIME Google. Ce sont les deux
#: seuls formats remplissables (`integrations/docs_slides.MIMES_TEMPLATE_SUPPORTES`) ; le type
#: MIME ne s'affiche jamais tel quel dans la liste des templates du Drive.
TYPES_TEMPLATE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "application/vnd.google-apps.document": "Google Docs",
        "application/vnd.google-apps.presentation": "Google Slides",
    }
)

#: Provenance d'une donnée du contexte de génération : ce que le refus de génération affiche
#: en tête de chaque donnée manquante, avant la phrase qui dit où la corriger.
ORIGINES_DONNEE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hubspot": "HubSpot",
        "phasage": "Phasage technique",
        "retribution": "Rétribution des intervenants",
        "annuaire": "Annuaire ETIC",
        "configuration": "Configuration du type de document",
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

#: Champs du JSON d'étude dont HubSpot fait foi, tels qu'une comparaison d'incohérence les
#: nomme en tête de ligne (`core/constants.py::CHAMPS_JSON_HUBSPOT`).
CHAMPS_JSON_ETUDE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "transaction.montant": "Montant de la transaction",
        "transaction.total_signe_sans_frais": "Total signé sans frais",
        "transaction.montant_frais_gestion": "Frais de gestion",
        "transaction.montant_eco_participation": "Éco-participation",
        "dates.signature": "Date de signature",
        "dates.fin_etude": "Date de fin d'étude",
        "personnes.intervenants": "Intervenants",
        "personnes.clients": "Clients",
    }
)

#: Contrôles de cohérence du phasage avec la transaction, tels qu'une comparaison les nomme.
CONTROLES_PHASAGE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "intervenant_non_associe": "Intervenants des phases",
        "total_jeh": "Nombre total de JEH",
        "repartition_jeh_phase": "Répartition des JEH d'une phase",
        "prix_total": "Prix total",
    }
)

#: États d'une analyse de phasage technique (PHA-03), tels que la carte et l'admin les affichent.
ETATS_ANALYSE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "en_cours": "Analyse en cours",
        "incomplete": "Informations manquantes",
        "en_attente": "En attente de correction",
        "prete": "Prête à appliquer",
        "appliquee": "Appliquée",
        "abandonnee": "Abandonnée",
        "echouee": "Échouée",
    }
)

#: Écarts entre un résultat d'analyse et la transaction, avant toute application (PHA-04).
ECARTS_PHASAGE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "intervenant_introuvable": "Intervenants sans contact correspondant",
        "intervenant_ambigu": "Intervenants correspondant à plusieurs contacts",
        "total_jeh": "Nombre total de JEH",
        "repartition_jeh_phase": "Répartition des JEH d'une phase",
        "prix_total": "Prix total",
    }
)

#: Vocabulaire d'action du journal d'audit (`DATABASE.md` §4.7,
#: `services/audit.py::ACTIONS_CONNUES`).
ACTIONS_AUDIT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "document.import": "Import de document",
        "document.statut": "Changement de statut",
        "document.generation": "Génération de document",
        "document.export_pdf": "Export PDF d'un document",
        "retribution.confirmation": "Confirmation des taux de rétribution",
        "frais.fixation": "Frais de l'étude fixés",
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
        "phasage.depot": "Dépôt d'un phasage technique",
        "phasage.analyse": "Analyse du phasage",
        "phasage.contexte": "Contexte complémentaire de phasage",
        "phasage.reverification": "Revérification d'une analyse",
        "phasage.application": "Application d'une analyse",
        "phasage.abandon": "Abandon d'une analyse",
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
