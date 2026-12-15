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

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Final

from app.core import natures
from app.core.constants import (
    CONTROLE_INTERVENANT_NON_ASSOCIE,
    CONTROLE_LIGNES_PHASES,
    CONTROLE_PRIX_TOTAL,
    CONTROLE_REPARTITION_JEH_PHASE,
    CONTROLE_TOTAL_JEH,
    CONTROLES_RATTACHEMENT,
    INCOHERENCE_CONTENU_INCOHERENT,
    SOURCE_ANALYSE_PHASAGE,
)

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

#: Valeurs de la propriété type de contact que le code compare, sous leur nom canonique
#: (`core/constants.TYPES_CONTACT`).
TYPES_CONTACT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "intervenant valide": "Intervenant valide",
        "intervenant alumni": "Intervenant alumni",
    }
)

#: Valeurs de la propriété civilité du contact, sous leur valeur canonique
#: (`core/constants.CIVILITES_CONTACT`).
CIVILITES_CONTACT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "M.": "Monsieur",
        "Mme.": "Madame",
    }
)

#: Validité d'un intervenant (`core/constants.VALIDITES_INTERVENANT`), colonne de la carte.
VALIDITES_INTERVENANT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "valide": "Valide",
        "alumni": "Alumni",
        "invalide": "Invalide",
    }
)

#: Le contrat d'une étude tel qu'un document le désigne devant sa référence (« convention d'étude
#: 3732/CE », « bon de commande rectificatif 3985/BC1/RE1 », §5.7, §15.29) : en minuscules, au
#: fil d'une phrase, et « convention-cadre » avec son trait d'union, comme le nom entier du CCAV.
DESIGNATIONS_CONTRAT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "CE": "convention d'étude",
        "CC": "convention-cadre",
        "BC": "bon de commande",
    }
)
#: Désignation du bon de commande rectificatif qui remplace le BC (§15.27).
DESIGNATION_RECTIFICATIF: Final[str] = "bon de commande rectificatif"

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
        "montant_court": "Montant sans centimes nuls",
        "montant_lettres": "Montant en lettres",
        "date": "Date",
        "liste": "Liste",
        "siret": "SIRET",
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

#: Provenance d'une balise (`core/constants.PROVENANCES_BALISE`) : d'où vient ce qu'elle affiche.
PROVENANCES_BALISE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "transaction": "Transaction",
        "entreprise": "Entreprise",
        "client": "Client",
        "signataire": "Signataire",
        "payeur": "Payeur",
        "intervenant": "Intervenant",
        "etude": "Étude",
        "phasage": "Phasage technique",
        "annuaire": "Bureau",
        "contacts_etic": "Contacts ETIC",
        "avenant": "Avenant",
        "livrable": "Livrable désigné",
    }
)

#: Provenance d'une donnée du contexte de génération : ce que le refus de génération affiche
#: en tête de chaque donnée manquante, avant la phrase qui dit où la corriger.
ORIGINES_DONNEE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hubspot": "HubSpot",
        "phasage": "Analyse d'un document",
        "retribution": "Rétribution des intervenants",
        "annuaire": "Annuaire ETIC",
        "configuration": "Configuration du type de document",
        "acompte": "Acompte",
        "synthese_cc": "Synthèse de la convention cadre",
    }
)

#: Phrase d'action d'une donnée manquante, par provenance : « où corriger », en une phrase que
#: l'utilisateur suit sans connaître le fonctionnement interne. Ici plutôt que dans la résolution
#: des balises, module pur qui n'a pas à connaître les écrans : ces phrases nomment la carte, ses
#: sections et ses fenêtres, et se réécrivent quand l'interface change.
ACTIONS_ORIGINE_DONNEE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hubspot": "Renseignez cette donnée dans HubSpot, puis rafraîchissez la synchronisation.",
        "phasage": (
            "Cette donnée vient de l'analyse d'un document : déposez-en un, ou appliquez une "
            "analyse qui la renseigne."
        ),
        # Le taux se règle en place, dans l'onglet « Intervenants » de la carte d'étude (GEN-08) :
        # la phrase est lue aussi dans l'admin, qui n'en a pas — elle nomme donc la carte, et
        # l'édition du JSON d'étude (MET-17) que l'admin garde.
        "retribution": (
            "Le taux de rétribution n'est pas fixé : réglez-le dans l'onglet « Intervenants » de "
            "la carte d'étude HubSpot (ou dans le JSON d'étude depuis l'admin), puis relancez "
            "la génération."
        ),
        "annuaire": (
            "Ce poste n'est pas pourvu dans l'annuaire ETIC : complétez-le, puis relancez la "
            "génération."
        ),
        "configuration": (
            "Complétez la configuration des balises de ce type de document, puis relancez la "
            "génération."
        ),
        "acompte": (
            "L'acompte n'est pas encore enregistré : choisissez-le dans la fenêtre de génération, "
            "enregistrez-le, puis générez."
        ),
        "synthese_cc": (
            "Une convention cadre n'a pas de phasage technique : saisissez sa description et ses "
            "objectifs dans la fenêtre de génération, enregistrez-les, puis générez."
        ),
    }
)

#: Phrase d'action d'une donnée manquante des phases, des livrables ou des éléments à fournir par
#: le client : ces listes, et elles seules parmi les données de l'analyse, se corrigent aussi
#: sans nouvelle analyse.
ACTION_LISTE_CORRIGEABLE: Final[str] = (
    "Renseignez cette donnée dans la fenêtre de génération ou dans l'onglet « Contenu » de la "
    "carte d'étude, ou appliquez une analyse qui la renseigne."
)

#: Ce qu'attend un champ de livrable ou d'élément à fournir, par balise d'élément : son nom seul
#: ne dit pas au commercial ce qu'il doit écrire.
EXPLICATIONS_ELEMENT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "livrable.fonctionnalites": (
            "Ce que fait ou contient le livrable, par exemple « export des ventes en un clic »."
        ),
        "livrable.utilisation": (
            "Ce à quoi le livrable servira au client, par exemple « former ses équipes »."
        ),
        "livrable.ressources": (
            "Ce qu'il faut pour produire ou utiliser le livrable, par exemple « un serveur web »."
        ),
        "element_client.fonctionnalites": (
            "Ce que contient l'élément fourni par le client, par exemple « les ventes de 2025 »."
        ),
        "element_client.utilisation": (
            "Ce à quoi l'élément fourni par le client servira pendant l'étude, par exemple "
            "« tester l'application »."
        ),
        "element_client.ressources": (
            "Ce qu'il faut pour exploiter l'élément fourni par le client, par exemple « un accès "
            "administrateur »."
        ),
    }
)

#: Phrase d'action d'une donnée manquante de la synthèse (description, objectifs, limites) :
#: elle se corrige dans l'onglet « Contenu », sans nouvelle analyse.
ACTION_SYNTHESE_CORRIGEABLE: Final[str] = (
    f"{ACTIONS_ORIGINE_DONNEE['phasage']} Elle se corrige aussi dans l'onglet « Contenu » de "
    "la carte d'étude."
)

#: Consignes de la fenêtre de synthèse d'une convention cadre (GEN-20), reprises du template de
#: la CC : l'admin et la carte les affichent telles quelles.
CONSIGNES_SYNTHESE_CC: Final[tuple[str, ...]] = (
    "Reste assez général pour laisser la possibilité de réaliser plusieurs missions répondant "
    "au besoin énoncé ici.",
    "Ne détaille pas le BC, décris uniquement l'objectif de la CC.",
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
        "contenu_incoherent": "Contenu de l'étude incohérent",
        "livrables_a_rattacher": "Livrables à rattacher",
        "montant_incoherent": "Montant total incohérent",
    }
)

#: Sorte de correction d'incohérence proposée (`schemas/etude.py::ActionCorrection`) : nom du
#: bouton de la fiche de l'étude dans l'admin ; le libellé exact est dans la confirmation.
ACTIONS_CORRECTION: Final[Mapping[str, str]] = MappingProxyType(
    {
        "aligner_etude": "Aligner sur HubSpot",
        "rattacher_etude": "Rattacher à cette transaction",
        "aligner_montants": "Aligner les montants",
        "ecrire_type_hubspot": "Écrire le type dans HubSpot",
        "ecrire_dates_hubspot": "Écrire les dates dans HubSpot",
    }
)

#: Propriétés du portail, sous le libellé que HubSpot affiche : la page Correspondance HubSpot
#: liste ainsi les personnalisées, et une consigne les cite ainsi (« corrigez « Nombre de JEH »
#: dans HubSpot ») pour qu'on les retrouve sur la fiche de la transaction. `amount`, native,
#: s'y nomme aussi : un seul nom pour le montant frais compris, partout.
PROPRIETES_HUBSPOT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "amount": "Montant total",
        "type_de_contrat": "Type de contrat",
        "montant_total_sans_frais": "Montant total sans frais",
        "frais_de_gestion": "Frais de gestion",
        "eco_participation": "Éco-participation",
        "nombre_de_jeh": "Nombre de JEH",
        "date_signature": "Date de signature",
        "date_de_fin": "Date de fin d'étude",
        "garantie": "Durée de la garantie (en mois)",
        "charge_de_qualite": "Chef de projet",
        "responsable_ua": "Responsable suivi d'étude",
        "slack_intervenant_id": "ID du canal Slack des intervenants",
        "slack_canal_etude_id": "ID du canal Slack d'étude",
        "civilite_contact": "Civilité contact",
        "type_de_contact": "Type de contact",
        "adresse": "Adresse",
        "code_postal": "Code postal",
        "date_of_birth": "Date de naissance",
        "nationalite": "Nationalité",
        "n__de_securite_social": "Numéro de sécurité sociale",
        "numero_de_phase": "Numéro de phase",
        "semaine_de_debut": "Semaine de début",
        "semaines": "Nombre de semaines",
    }
)

#: Champs du JSON d'étude dont HubSpot fait foi, tels qu'une comparaison d'incohérence les
#: nomme en tête de ligne (`core/constants.py::CHAMPS_JSON_HUBSPOT`) : sous le libellé de la
#: propriété qu'ils recopient, quand elle en a un.
CHAMPS_JSON_ETUDE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "transaction.montant": PROPRIETES_HUBSPOT["amount"],
        "transaction.montant_total_sans_frais": PROPRIETES_HUBSPOT["montant_total_sans_frais"],
        "transaction.montant_frais_gestion": PROPRIETES_HUBSPOT["frais_de_gestion"],
        "transaction.montant_eco_participation": PROPRIETES_HUBSPOT["eco_participation"],
        "transaction.nombre_de_jeh": PROPRIETES_HUBSPOT["nombre_de_jeh"],
        "transaction.garantie_mois": "Durée de la garantie",
        "dates.signature": PROPRIETES_HUBSPOT["date_signature"],
        "dates.fin_etude": PROPRIETES_HUBSPOT["date_de_fin"],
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
        "livrable_sans_phase": "Phase des livrables",
        "element_client_sans_phase": "Phases des éléments à fournir par le client",
        "lignes_phases": "Lignes de la transaction",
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

#: Écarts entre un résultat d'analyse et la transaction, avant toute application (PHA-04) :
#: titre de l'écart. Ceux qui ne comparent pas deux valeurs disent ce qui ne va pas.
ECARTS_PHASAGE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "aucun_intervenant": "Aucun intervenant sur la transaction",
        "repartition_a_saisir": "Répartition des JEH à saisir",
        "total_jeh": "Nombre total de JEH",
        "repartition_jeh_phase": "JEH mal répartis entre les intervenants",
        "prix_total": "Prix total",
    }
)

#: Champs du résultat d'extraction d'un phasage (§5.4.1), nommés comme le document les nomme,
#: pour traduire le chemin d'un manque (`libelle_champ_phasage`). Écrits en forme de
#: **continuation** (minuscule initiale, acronymes préservés) : seule la tête du chemin est
#: capitalisée, et « nombre de JEH » ne devient jamais « nombre de jeh ».
CHAMPS_PHASAGE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "synthese": "synthèse",
        "description": "description",
        "objectifs": "objectifs de l'étude",
        "limites": "limites de l'étude",
        "phases": "phases",
        "numero": "numéro",
        "titre": "titre",
        "nb_jeh": "nombre de JEH",
        "prix_jeh": "prix du JEH",
        "semaine_debut": "semaine de début",
        "semaine_fin": "semaine de fin",
        "date_debut": "date de début",
        "date_fin": "date de fin",
        "nom": "nom",
        "livrables": "livrables",
        "elements_client": "éléments à fournir par le client",
        "fonctionnalites": "fonctionnalités",
        "utilisation": "utilisation prévue",
        "ressources": "ressources nécessaires",
        "format": "format de livraison",
        "offerte": "offerte",
        "optionnelle": "optionnelle",
        "phase": "phase de rattachement",
        "actif": "acompte demandé",
        "pourcentage": "pourcentage d'acompte",
    }
)

#: Blocs du JSON d'étude qu'une analyse écrit (PHA-09), tels que l'aperçu de ce qui change les
#: nomme (`services/differences_analyse.py`).
BLOCS_ANALYSE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "synthese": "Synthèse",
        "phases": "Phases",
        "livrables": "Livrables",
        "elements_client": "Éléments à fournir par le client",
        "acompte": "Acompte",
        "type_client": "Type de client",
    }
)

#: Sources d'une analyse (PHA-08) — `constants.SOURCES_ANALYSE` : le phasage technique, puis les
#: natures analysables, sous leur libellé de nature.
SOURCES_ANALYSE: Final[Mapping[str, str]] = MappingProxyType(
    {
        SOURCE_ANALYSE_PHASAGE: "Phasage technique",
        **{code: natures.NATURES[code].libelle for code in natures.NATURES_ANALYSABLES},
    }
)

#: Listes du même résultat, au singulier : un élément désigné par son index (`phases[0]`) se
#: nomme « phase 1 » — le chemin compte depuis zéro, l'utilisateur depuis un.
ELEMENTS_PHASAGE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "phases": "phase",
        "livrables": "livrable",
        "elements_client": "élément client",
    }
)

#: Séparateur des segments d'un chemin traduit.
SEPARATEUR_CHAMP: Final[str] = " · "

_SEGMENT: Final[re.Pattern[str]] = re.compile(r"([A-Za-z_]\w*)(?:\[(\d+)\])?")


def segments(chemin: str) -> list[tuple[str, int | None]]:
    """Le chemin d'un manque, `liste[rang].champ`, découpé en segments `(nom, rang)` — seule
    grammaire de ce chemin : `phases[0].intervenants[1]` donne `[("phases", 0),
    ("intervenants", 1)]`, `synthese.objectifs` `[("synthese", None), ("objectifs", None)]`.

    Les espaces autour d'un segment sont retirés et un segment vide ignoré. Un segment hors de
    cette grammaire est rendu tel quel, sans rang : il ne désigne aucun champ connu, et
    s'affiche plutôt que de se taire.

    Ici et non à côté de `Manque` (`schemas/extraction_phasage.py`) : le noyau, qui le traduit
    (`libelle_champ_phasage`), n'importe pas les schémas.
    """
    decoupe: list[tuple[str, int | None]] = []
    for brut in chemin.split("."):
        segment = brut.strip()
        if not segment:
            continue
        trouve = _SEGMENT.fullmatch(segment)
        if trouve is None:
            decoupe.append((segment, None))
        else:
            decoupe.append((trouve[1], None if trouve[2] is None else int(trouve[2])))
    return decoupe


#: Champs d'un livrable qui ne se nomment pas comme dans `CHAMPS_PHASAGE` : ses limites ne sont
#: pas celles de l'étude.
CHAMPS_LIVRABLE_PHASAGE: Final[Mapping[str, str]] = MappingProxyType(
    {"limites": "limites du livrable"}
)


def _morceaux_phasage(chemin: str, liste: str | None = None) -> list[str]:
    """Les segments d'un chemin de manque traduits, le premier capitalisé. Un champ se nomme
    selon la liste qui le porte : le segment qui le précède, ou `liste` pour le premier."""
    precedent = liste
    morceaux = []
    for nom, rang in segments(chemin):
        if rang is not None:
            morceaux.append(f"{ELEMENTS_PHASAGE.get(nom, nom)} {rang + 1}")
        else:
            propres = CHAMPS_LIVRABLE_PHASAGE if precedent == "livrables" else {}
            morceaux.append(propres.get(nom) or CHAMPS_PHASAGE.get(nom, nom))
        precedent = nom
    if morceaux:
        morceaux[0] = morceaux[0][:1].upper() + morceaux[0][1:]
    return morceaux


def libelle_champ_phasage(chemin: str, liste: str | None = None) -> str:
    """Chemin d'un manque en langage métier : `phases[1].semaine_debut` devient
    « Phase 2 · semaine de début ». `liste` : celle qui porte le chemin, quand il ne la nomme
    pas (`limites` d'un livrable).

    Un segment inconnu est rendu tel quel plutôt que tu : un champ ajouté au schéma
    d'extraction doit apparaître imparfaitement, jamais disparaître de la liste des manques.
    """
    return SEPARATEUR_CHAMP.join(_morceaux_phasage(chemin, liste)) or chemin


#: Séparateur entre l'élément et son champ dans la ligne « À compléter » (PHA-10).
SEPARATEUR_ELEMENT: Final[str] = " - "


def libelle_element_phasage(chemin: str) -> str:
    """Chemin d'un manque tel que la liste « À compléter » le nomme (PHA-10) : l'élément, puis
    son champ : `phases[1].nb_jeh` devient « Phase 2 - nombre de JEH », `phases` « Phases »."""
    morceaux = _morceaux_phasage(chemin)
    if len(morceaux) <= 1:
        return morceaux[0] if morceaux else chemin
    return f"{morceaux[0]}{SEPARATEUR_ELEMENT}{SEPARATEUR_CHAMP.join(morceaux[1:])}"


#: Vocabulaire d'action du journal d'audit (`DATABASE.md` §4.7,
#: `services/audit.py::ACTIONS_CONNUES`).
ACTIONS_AUDIT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "document.import": "Import de document",
        "document.statut": "Changement de statut",
        "document.generation": "Génération de document",
        "document.export_pdf": "Export PDF d'un document",
        "document.livrable": "Rattachement d'un document à un livrable",
        "document.renommage": "Renommage d'un document",
        "document.suppression": "Suppression d'un document",
        "retribution.confirmation": "Confirmation des taux de rétribution",
        "frais.fixation": "Frais de l'étude fixés dans HubSpot",
        "acompte.confirmation": "Acompte enregistré",
        "type_client.confirmation": "Type de client enregistré",
        "recettes.confirmation": "Recettes de l'échéancier enregistrées",
        "synthese_cc.confirmation": "Synthèse de la convention cadre enregistrée",
        "json.edition": "Édition du JSON d'étude",
        "json.resynchronisation": "Resynchronisation du JSON",
        "json.correction": "Correction des phases et des livrables",
        "json.correction_hubspot": "Phases corrigées écrites dans HubSpot",
        "type.modification": "Modification du référentiel",
        "type.suppression": "Suppression d'un type de document",
        "balise.creation": "Création d'une balise",
        "balise.modification": "Modification d'une balise",
        "balise.suppression": "Suppression d'une balise",
        "compte.liage": "Liage de compte",
        "parametre.modification": "Modification de paramètre",
        "etude.creation": "Création d'étude",
        "etude.alignement_hubspot": "Alignement de l'étude sur HubSpot",
        "transaction.alignement_montants": "Montants de l'analyse reportés dans HubSpot",
        "transaction.ecriture_type": "Type de contrat écrit dans HubSpot",
        "transaction.ecriture_dates": "Dates écrites dans HubSpot",
        "etude.rattachement": "Rattachement à une transaction",
        "etude.suppression": "Suppression d'étude",
        "incoherence.detection": "Incohérence détectée",
        "incoherence.levee": "Incohérence levée",
        "phasage.depot": "Dépôt d'un document à analyser",
        "phasage.analyse": "Analyse d'un document",
        "phasage.contexte": "Contexte complémentaire d'analyse",
        "phasage.reverification": "Revérification d'une analyse",
        "phasage.repartition": "Répartition des JEH d'une analyse",
        "phasage.correction": "Correction d'une analyse avant application",
        "phasage.application": "Application d'une analyse",
        "phasage.montants": "Montants de l'analyse écrits dans HubSpot",
        "phasage.abandon": "Abandon d'une analyse",
        "document.signature_envoi": "Envoi en signature électronique",
        "document.signature_annulation": "Annulation d'un envoi en signature",
        "document.signature_relance": "Relance des signataires",
        "document.signature_signe": "Document signé électroniquement",
        "document.signature_echec": "Signature refusée, expirée ou annulée",
        "slack.canal_intervenants": "Canal Slack des intervenants",
    }
)

#: Services externes nommés dans une indisponibilité (`details.service` des erreurs `502`,
#: `integrations/base.py` et `etic_auth`). L'annuaire est celui d'ETIC Members.
SERVICES_EXTERNES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hubspot": "HubSpot",
        "drive": "Google Drive",
        "annuaire": "ETIC Members",
        "etic_members": "ETIC Members",
        "signature": "Le service de signature électronique",
        "slack": "Slack",
    }
)

#: Statut d'un dossier de signature électronique (Lot 3,
#: `integrations/signature/base.py::StatutSignature`), dans l'ordre de l'énumération.
STATUTS_SIGNATURE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "brouillon": "Brouillon",
        "envoye": "En attente des signatures",
        "signe": "Signé",
        "refuse": "Refusé",
        "expire": "Expiré",
        "annule": "Annulé",
    }
)

#: Où en est un signataire d'un dossier (`StatutSignataire`), en deux mots au plus : « en
#: attente » de son tour, « à signer » quand la demande lui est parvenue, « consulté » s'il l'a
#: ouverte.
STATUTS_SIGNATAIRE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "en_attente": "en attente",
        "envoye": "à signer",
        "ouvert": "consulté",
        "signe": "signé",
        "refuse": "refusé",
    }
)

#: Rôle d'un signataire dans un envoi en signature (`services/signature/envoi.py`) : le président
#: d'ETIC signe d'abord, puis la contrepartie.
ROLES_SIGNATAIRE: Final[Mapping[str, str]] = MappingProxyType(
    {
        "president": "Président",
        "signataire": "Signataire",
        "intervenant": "Intervenant.e",
    }
)

#: Nature de l'auteur d'un événement d'audit.
ACTEURS_AUDIT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "membre": "Membre",
        "systeme": "Système",
    }
)

#: Type de la cible d'un événement d'audit (les `CIBLE_*` de `services/audit.py`), servi avec
#: chaque événement ; le filtre du journal de l'admin en recopie les options, dans cet ordre.
CIBLES_AUDIT: Final[Mapping[str, str]] = MappingProxyType(
    {
        "etude": "Étude",
        "document": "Document",
        "type_document": "Type de document",
        "balise": "Balise",
        "incoherence": "Incohérence",
        "analyse_phasage": "Analyse du phasage",
        "parametre": "Paramètre",
        "liaison_compte": "Liaison de compte",
    }
)

#: Gravité d'une erreur du journal des erreurs (`core/constants.py::NIVEAUX_ERREUR`).
NIVEAUX_ERREUR: Final[Mapping[str, str]] = MappingProxyType(
    {
        "info": "Info",
        "warning": "Avertissement",
        "error": "Erreur",
        "critical": "Critique",
    }
)

#: Domaine fonctionnel d'une erreur (`core/constants.py::DOMAINES_ERREUR`).
DOMAINES_ERREUR: Final[Mapping[str, str]] = MappingProxyType(
    {
        "signature": "Signature électronique",
        "slack": "Slack",
        "phasage": "Phasage",
        "generation": "Documents",
        "synchronisation": "Synchronisation HubSpot",
        "authentification": "Connexion et droits",
        "api": "Requêtes",
        "systeme": "Système",
    }
)

#: Service externe en cause dans une erreur (`core/constants.py::SERVICES_ERREUR`).
SERVICES_ERREUR: Final[Mapping[str, str]] = MappingProxyType(
    {
        "hubspot": "HubSpot",
        "google": "Google",
        "slack": "Slack",
        "signature": "Signature électronique",
        "ia": "IA",
        "etic_members": "ETIC Members",
    }
)


def libelle(table: Mapping[str, str], valeur: str) -> str:
    """Libellé de `valeur`, ou la valeur elle-même si la table ne la connaît pas.

    Seul le journal d'audit peut porter une valeur hors table (une action retirée du
    vocabulaire reste dans l'historique) : la montrer telle quelle vaut mieux que la masquer.
    """
    return table.get(valeur, valeur)


#: Titre d'un contenu incohérent dont seuls les rattachements à une phase sont en échec
#: (GEN-16) : les phases, leurs JEH et leurs prix sont justes, il manque un rattachement.
TITRE_RATTACHEMENT_INCOMPLET: Final[str] = "Rattachement aux phases incomplet"

#: Bouton de la carte qui aligne les montants de la transaction (§15.39), que les consignes des
#: incohérences citent tel quel. Ce qu'il écrira est servi à part (`DETAIL_ECRIRE_HUBSPOT`) :
#: le libellé d'un bouton ne passe pas à la ligne.
BOUTON_ECRIRE_HUBSPOT: Final[str] = "Écrire dans HubSpot"
#: Début du détail affiché au-dessus de ce bouton, suivi des valeurs qu'il écrira.
DETAIL_ECRIRE_HUBSPOT: Final[str] = "Sera écrit dans HubSpot"


#: Titre d'un contenu incohérent dont seule la répartition des JEH entre les intervenants est
#: en échec, sans aucun JEH réparti : la saisie attendue des commerciaux, pas une erreur.
TITRE_JEH_A_REPARTIR: Final[str] = "JEH à répartir entre les intervenants"
#: Titre d'un contenu incohérent dont seuls les totaux diffèrent de la transaction.
TITRE_TOTAUX_HUBSPOT: Final[str] = "Nombre de JEH et prix des phases différents de HubSpot"
#: Titre d'un contenu incohérent dont seuls des intervenants non associés sont en cause :
#: un contact, plusieurs.
TITRES_INTERVENANT_NON_ASSOCIE: Final[tuple[str, str]] = (
    "Intervenant des phases non associé à la transaction",
    "Intervenants des phases non associés à la transaction",
)
#: Titre d'un contenu incohérent dont un seul contrôle est en échec, quand il ne dépend pas de
#: ses valeurs (la répartition et les intervenants en dépendent : `libelle_incoherence`).
TITRES_CONTROLE_SEUL: Final[Mapping[str, str]] = MappingProxyType(
    {
        CONTROLE_TOTAL_JEH: "Nombre de JEH des phases différent de HubSpot",
        CONTROLE_PRIX_TOTAL: "Prix des phases différent de HubSpot",
        CONTROLE_LIGNES_PHASES: "Lignes de la transaction différentes des phases",
    }
)


def libelle_incoherence(nature: str, details: Mapping[str, Any]) -> str:
    """Titre d'une incohérence : le libellé de sa nature, sauf pour un contenu incohérent,
    titré par ce qui est en cause quand c'est une seule chose — les rattachements
    (`TITRE_RATTACHEMENT_INCOMPLET`), la répartition des JEH, les intervenants, les totaux ou
    les lignes de la transaction. Plusieurs causes mêlées : le libellé de la nature."""
    controles = details.get("controles")
    if nature == INCOHERENCE_CONTENU_INCOHERENT and isinstance(controles, list) and controles:
        en_cause = set(controles)
        if en_cause <= CONTROLES_RATTACHEMENT:
            return TITRE_RATTACHEMENT_INCOMPLET
        if en_cause == {CONTROLE_TOTAL_JEH, CONTROLE_PRIX_TOTAL}:
            return TITRE_TOTAUX_HUBSPOT
        if len(en_cause) == 1:
            (seul,) = en_cause
            if seul == CONTROLE_REPARTITION_JEH_PHASE:
                if aucun_jeh_reparti(details):
                    return TITRE_JEH_A_REPARTIR
                return libelle(ECARTS_PHASAGE, CONTROLE_REPARTITION_JEH_PHASE)
            if seul == CONTROLE_INTERVENANT_NON_ASSOCIE:
                cites = (valeurs_controle(details, seul) or {}).get("etic_docs")
                singulier, pluriel = TITRES_INTERVENANT_NON_ASSOCIE
                return pluriel if isinstance(cites, list) and len(cites) > 1 else singulier
            if seul in TITRES_CONTROLE_SEUL:
                return TITRES_CONTROLE_SEUL[seul]
    return libelle(NATURES_INCOHERENCE, nature)


def valeurs_controle(details: Mapping[str, Any], controle: str) -> dict[str, Any] | None:
    """Ce qu'un contrôle en échec a consigné (`coherence_json`) — pour un total, ses deux côtés
    (`etic_docs`, `hubspot`) —, ou `None` pour un épisode consigné sans elles."""
    valeurs = details.get("valeurs")
    paire = valeurs.get(controle) if isinstance(valeurs, dict) else None
    return paire if isinstance(paire, dict) else None


def aucun_jeh_reparti(details: Mapping[str, Any]) -> bool:
    """Vrai quand aucune phase mal répartie n'a de JEH réparti ni d'intervenant cité deux
    fois : la répartition n'a pas encore été saisie, elle n'est pas fausse."""
    phases = (valeurs_controle(details, CONTROLE_REPARTITION_JEH_PHASE) or {}).get("phases")
    return (
        isinstance(phases, list)
        and bool(phases)
        and all(
            isinstance(phase, Mapping)
            and not phase.get("nb_jeh_repartis")
            and not phase.get("doublons")
            for phase in phases
        )
    )
