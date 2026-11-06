"""Valeurs partagees du domaine — contrat `ARCHITECTURE.md` §3.6.

Les valeurs **stockees** sont en ASCII sans accent (`envoye`, `signe`) : `DATABASE.md` §2 impose
cette forme dans les colonnes `text` + `CHECK`. Les libelles accentues affiches a l'utilisateur
(« envoye » -> « envoyé ») relevent de la couche presentation, jamais de la base.

Ce module ne depend de rien : il est importable depuis les modeles, les services, les schemas et
les migrations sans risque de cycle.
"""

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Literal, get_args

# --- Types de contrat et identifiant d'etude (MET-13, cahier §5.1.1) --------------------
# Trois types, lus dans la propriete HubSpot obligatoire `type_de_contrat` : convention d'etude
# (CE), convention cadre (CC) et bon de commande encadre par une CC (BC). Valeurs stockees telles
# que HubSpot les nomme en interne.
TYPE_CONTRAT_CE: Final[str] = "CE"
TYPE_CONTRAT_CC: Final[str] = "CC"
TYPE_CONTRAT_BC: Final[str] = "BC"
TYPES_CONTRAT: Final[tuple[str, ...]] = (TYPE_CONTRAT_CE, TYPE_CONTRAT_CC, TYPE_CONTRAT_BC)
# Types de contrat qui ont un phasage technique (§5.6) : une convention cadre n'a pas de phases
# propres, ses bons de commande en ont ; sa synthese se saisit a sa generation (GEN-20).
TYPES_AVEC_PHASAGE: Final[tuple[str, ...]] = (TYPE_CONTRAT_CE, TYPE_CONTRAT_BC)

# Identifiant d'etude : 4 chiffres pour une CE ou une CC (les 4 premiers caracteres du nom de
# la transaction), numero de la CC suivi du numero de BC pour un BC (« 3938 - BC 2 » -> 39382,
# « 3938 - BC 12 » -> 393812). Le numero de BC n'a pas de zero de tete : « BC 01 » et « BC 1 »
# designeraient sinon deux identifiants pour un meme bon de commande.
#
# Declares ici et non dans `services/numero_etude.py` parce que le client Drive les controle
# aussi avant de nommer un dossier (INT-03), et qu'une integration n'importe pas un service.
# `\A`/`\Z` plutot que `^`/`$` : `$` accepterait un « 0421\n ».
LONGUEUR_NUMERO_CONVENTION: Final[int] = 4
MOTIF_NUMERO_CONVENTION: Final[re.Pattern[str]] = re.compile(r"\A[0-9]{4}\Z")
MOTIF_NUMERO_BC: Final[re.Pattern[str]] = re.compile(r"\A[0-9]{4}[1-9][0-9]*\Z")
#: Forme d'un identifiant d'etude, tous types confondus — miroir du `CHECK` de `etudes.numero`.
MOTIF_NUMERO_ETUDE: Final[re.Pattern[str]] = re.compile(r"\A[0-9]{4}(?:[1-9][0-9]*)?\Z")

# Forme d'un nom interne de propriete HubSpot : minuscules, chiffres et `_`, lettre en tete —
# celle que le portail impose. Partagee par la correspondance HubSpot et les balises.
MOTIF_NOM_PROPRIETE_HUBSPOT: Final[re.Pattern[str]] = re.compile(r"\A[a-z][a-z0-9_]{0,99}\Z")

# --- Incoherences entre une etude et sa transaction (cahier §5.1.1) ---------------------
# `identifiant_en_double` : une transaction designe un identifiant deja pris par l'etude d'une
# autre transaction. `numero_divergent` : la transaction d'une etude a ete renommee (MET-15).
# `type_contradictoire` : le type de contrat de la transaction ne correspond plus a l'etude, ou
# contredit la forme de son nom. `transaction_introuvable` : la transaction d'une etude a ete
# supprimee de HubSpot ou fusionnee dans une autre — l'etude ne designe plus rien.
# `json_divergent` : un bloc du JSON d'etude dont HubSpot fait foi a ete corrige par un
# administrateur et ne correspond plus a la transaction (MET-17). `phasage_incoherent` : un bloc
# issu du phasage echoue aux controles de coherence avec la transaction (PHA-04).
INCOHERENCE_IDENTIFIANT_EN_DOUBLE: Final[str] = "identifiant_en_double"
INCOHERENCE_NUMERO_DIVERGENT: Final[str] = "numero_divergent"
INCOHERENCE_TYPE_CONTRADICTOIRE: Final[str] = "type_contradictoire"
INCOHERENCE_TRANSACTION_INTROUVABLE: Final[str] = "transaction_introuvable"
INCOHERENCE_JSON_DIVERGENT: Final[str] = "json_divergent"
INCOHERENCE_PHASAGE_INCOHERENT: Final[str] = "phasage_incoherent"
# `livrables_a_rattacher` (2026-10-19, MET-20) : un document de livrable (le PVFR) designe un
# livrable que le JSON ne porte plus. Seule nature **non bloquante** : elle ne refuse que la
# regeneration de ce document, jamais les actions de MET-10. Un livrable sans phase n'en est
# plus (2026-10-20) : c'est un controle de `phasage_incoherent`, bloquant.
INCOHERENCE_LIVRABLES_A_RATTACHER: Final[str] = "livrables_a_rattacher"
# `montant_incoherent` (2026-10-31, §15.37) : le montant du bloc `transaction` ne vaut pas le
# total signe sans frais plus les frais de la transaction. Bloquante pour la generation, mais pas
# pour la fixation des frais, qui la repare.
INCOHERENCE_MONTANT_INCOHERENT: Final[str] = "montant_incoherent"
NATURES_INCOHERENCE: Final[tuple[str, ...]] = (
    INCOHERENCE_IDENTIFIANT_EN_DOUBLE,
    INCOHERENCE_NUMERO_DIVERGENT,
    INCOHERENCE_TYPE_CONTRADICTOIRE,
    INCOHERENCE_TRANSACTION_INTROUVABLE,
    INCOHERENCE_JSON_DIVERGENT,
    INCOHERENCE_PHASAGE_INCOHERENT,
    INCOHERENCE_LIVRABLES_A_RATTACHER,
    INCOHERENCE_MONTANT_INCOHERENT,
)

# Champs du JSON d'etude dont HubSpot fait foi (§5.4.1), cites par une incoherence
# `json_divergent` : ce sont les chemins compares a la transaction, et ceux qui portent un
# libelle affichable (`core/libelles.py`). Le bloc `etude` n'y figure pas : le serveur le
# reecrit a chaque ecriture (MET-13), il ne peut pas diverger.
CHAMPS_JSON_HUBSPOT: Final[tuple[str, ...]] = (
    "transaction.montant",
    "transaction.montant_total_sans_frais",
    "transaction.montant_frais_gestion",
    "transaction.montant_eco_participation",
    "transaction.nombre_de_jeh",
    "dates.signature",
    "dates.fin_etude",
    "personnes.intervenants",
    "personnes.clients",
)

# Controles de coherence du phasage (§5.6), cites par une incoherence `phasage_incoherent`.
# `repartition_jeh_phase` est interne au JSON (2026-10-04) : dans chaque phase, la somme des JEH
# des intervenants egale les JEH de la phase, et un intervenant n'y figure qu'une fois.
# `livrable_sans_phase` et `element_client_sans_phase` sont internes aussi (GEN-16, 2026-10-20) :
# un livrable sans phase, un element a fournir par le client sans aucune, ou un rattachement a
# un numero qu'aucune phase ne porte. Ils ne comptent pas parmi les ecarts d'une analyse (PHA-04).
CONTROLE_INTERVENANT_NON_ASSOCIE: Final[str] = "intervenant_non_associe"
CONTROLE_TOTAL_JEH: Final[str] = "total_jeh"
CONTROLE_REPARTITION_JEH_PHASE: Final[str] = "repartition_jeh_phase"
CONTROLE_PRIX_TOTAL: Final[str] = "prix_total"
CONTROLE_LIVRABLE_SANS_PHASE: Final[str] = "livrable_sans_phase"
CONTROLE_ELEMENT_CLIENT_SANS_PHASE: Final[str] = "element_client_sans_phase"
CONTROLES_RATTACHEMENT: Final[frozenset[str]] = frozenset(
    {CONTROLE_LIVRABLE_SANS_PHASE, CONTROLE_ELEMENT_CLIENT_SANS_PHASE}
)
# `lignes_phases` (§15.41) : une phase vendue sans ligne de transaction, ou une ligne de phase
# reliee a aucune phase (heritee de l'ancien outil, en double, illisible). Repare par
# l'alignement des montants, qui ecrit les lignes.
CONTROLE_LIGNES_PHASES: Final[str] = "lignes_phases"
CONTROLES_PHASAGE: Final[tuple[str, ...]] = (
    CONTROLE_INTERVENANT_NON_ASSOCIE,
    CONTROLE_TOTAL_JEH,
    CONTROLE_REPARTITION_JEH_PHASE,
    CONTROLE_PRIX_TOTAL,
    CONTROLE_LIVRABLE_SANS_PHASE,
    CONTROLE_ELEMENT_CLIENT_SANS_PHASE,
    CONTROLE_LIGNES_PHASES,
)

# Controle cite par une incoherence `livrables_a_rattacher` (MET-20) : un PVFR designe un
# livrable que le JSON ne porte plus — declare ici, controle avec les documents de livrable.
CONTROLE_LIVRABLE_PVFR_ORPHELIN: Final[str] = "livrable_pvfr_orphelin"

# Controle cite par une incoherence `montant_incoherent` (§15.37) : `transaction.montant` =
# `montant_total_sans_frais` + frais de gestion + eco-participation, tous lus dans la transaction.
CONTROLE_MONTANT_TRANSACTION: Final[str] = "montant_transaction"
# Controles cites par `montant_incoherent` quand la transaction a des lignes (§15.41) : le
# montant vaut la somme des lignes, et chaque frais la somme de ses lignes.
CONTROLE_MONTANT_LIGNES: Final[str] = "montant_lignes"
CONTROLE_FRAIS_LIGNES: Final[str] = "frais_lignes"

# --- Analyse du phasage technique (cahier §5.6) -----------------------------------------
# Etats d'une analyse (PHA-03), miroir du CHECK de `analyses_phasage.etat`. `en_cours` :
# l'appel au fournisseur d'IA est en vol. `incomplete` : le resultat porte des manques (PHA-02).
# `en_attente` : le resultat est complet mais s'ecarte de HubSpot (PHA-04). `prete` : un apercu
# est disponible (PHA-06). `appliquee`, `abandonnee`, `echouee` ferment l'analyse.
ETAT_ANALYSE_EN_COURS: Final[str] = "en_cours"
ETAT_ANALYSE_INCOMPLETE: Final[str] = "incomplete"
ETAT_ANALYSE_EN_ATTENTE: Final[str] = "en_attente"
ETAT_ANALYSE_PRETE: Final[str] = "prete"
ETAT_ANALYSE_APPLIQUEE: Final[str] = "appliquee"
ETAT_ANALYSE_ABANDONNEE: Final[str] = "abandonnee"
ETAT_ANALYSE_ECHOUEE: Final[str] = "echouee"
ETATS_ANALYSE: Final[tuple[str, ...]] = (
    ETAT_ANALYSE_EN_COURS,
    ETAT_ANALYSE_INCOMPLETE,
    ETAT_ANALYSE_EN_ATTENTE,
    ETAT_ANALYSE_PRETE,
    ETAT_ANALYSE_APPLIQUEE,
    ETAT_ANALYSE_ABANDONNEE,
    ETAT_ANALYSE_ECHOUEE,
)

# Etats d'une analyse **ouverte** (PHA-03) : un depot sur une analyse ouverte n'est admis que sur
# reprise de zero. Les trois autres etats sont terminaux : ils ferment l'analyse pour de bon, et
# elle reste en base jusqu'au depot suivant, qui la remplace (§15.40).
ETATS_ANALYSE_OUVERTS: Final[tuple[str, ...]] = (
    ETAT_ANALYSE_EN_COURS,
    ETAT_ANALYSE_INCOMPLETE,
    ETAT_ANALYSE_EN_ATTENTE,
    ETAT_ANALYSE_PRETE,
)

# Ecarts entre un **resultat d'analyse** et la transaction (PHA-04), avant toute application.
# Les deux premiers sont propres au complement que l'analyse est seule a faire (amende le
# 2026-10-05) : intervenants pris parmi les contacts « Intervenant.e » de la transaction et
# repartition de leurs JEH. Le prix du JEH, lui, ne manque jamais : une phase sans prix prend
# le prix par defaut des parametres (ADM-04). Une fois les blocs appliques, c'est
# `CONTROLE_INTERVENANT_NON_ASSOCIE` qui prend le relais (MET-17). Les trois suivants sont
# litteralement les memes controles : le total de JEH, la repartition des JEH de chaque phase
# entre ses intervenants et le prix total.
ECART_AUCUN_INTERVENANT: Final[str] = "aucun_intervenant"
ECART_REPARTITION_A_SAISIR: Final[str] = "repartition_a_saisir"
ECARTS_PHASAGE: Final[tuple[str, ...]] = (
    ECART_AUCUN_INTERVENANT,
    ECART_REPARTITION_A_SAISIR,
    CONTROLE_TOTAL_JEH,
    CONTROLE_REPARTITION_JEH_PHASE,
    CONTROLE_PRIX_TOTAL,
)

# Issues d'une analyse en attente (PHA-05) que designent ses ecarts : l'admin et la carte
# mettent en avant la premiere de `issues` (`schemas/phasage.py`). Reprendre de zero n'en est
# jamais une : elle jette le travail fait.
ISSUE_REPARTIR: Final[str] = "repartir"
ISSUE_REVERIFIER: Final[str] = "reverifier"
ISSUE_COMPLETER: Final[str] = "completer"
ISSUES_ECART: Final[tuple[str, ...]] = (ISSUE_REPARTIR, ISSUE_REVERIFIER, ISSUE_COMPLETER)

# Proprietes de la transaction que comparent les controles de totaux du phasage (§5.6) :
# le nombre de JEH vendus, et le total signe sans frais — le prix des phases, la ou `amount`
# y ajoute les frais (decision du 2026-09-23). Ce sont aussi les deux qui suffisent a deduire
# le prix du JEH (PHA-04). Ici plutot que dans `coherence_json` : la redaction les cite, et
# `coherence_json` importe deja la redaction.
PROPRIETE_NB_JEH: Final[str] = "nombre_de_jeh"
PROPRIETE_PRIX_TOTAL: Final[str] = "montant_total_sans_frais"

# Code d'erreur d'une analyse restee `en_attente` sans confrontation : HubSpot n'a pas repondu,
# la liste d'ecarts est vide sans que rien ait ete controle (PHA-04). L'admin et la carte le
# lisent pour ne pas presenter ce vide comme « aucun ecart ».
ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE: Final[str] = "hubspot_indisponible"

# Sources d'une analyse (PHA-08, §15.43), miroir du CHECK de `analyses_phasage.source` et du
# champ `source` du bloc `phasage` du JSON d'etude : le phasage technique, ou une proposition
# commerciale, une convention d'etude ou un bon de commande — les codes des natures analysables
# (`core/natures.NATURES_ANALYSABLES`, qui dit sous quel type de contrat chacune se lit ;
# `test_natures.py` les confronte).
SOURCE_ANALYSE_PHASAGE: Final[str] = "phasage"
SOURCES_ANALYSE: Final[tuple[str, ...]] = (SOURCE_ANALYSE_PHASAGE, "PC", "CE", "BC")

# --- Permissions applicatives (AUTH-02) -------------------------------------------------
# Declarees et attribuees dans ETIC Members, jamais stockees dans la base d'ETIC Docs.
# Le prefixe `eticdocs.` est impose par le referentiel central des permissions.
PERMISSION_MANAGE: Final[str] = "eticdocs.manage"
PERMISSION_WRITE: Final[str] = "eticdocs.write"
PERMISSION_READ: Final[str] = "eticdocs.read"

# Trois niveaux cumulatifs : `manage` (admin web) => `write` (actions d'ecriture de la carte)
# => `read` (consultation depuis la carte). ETIC Members attribue les codes a plat ; la
# hierarchie n'existe qu'ici, lue par `Principal.permissions_effectives`.
IMPLICATIONS_PERMISSIONS: Final[Mapping[str, frozenset[str]]] = MappingProxyType(
    {
        PERMISSION_MANAGE: frozenset({PERMISSION_WRITE, PERMISSION_READ}),
        PERMISSION_WRITE: frozenset({PERMISSION_READ}),
    }
)

# --- Listes controlees (miroir exact des CHECK de DATABASE.md §4) -----------------------
# Statuts de document (DATA-03, INT-06). L'ordre du tuple est celui de la machine a etats
# `brouillon -> envoye -> signe` (DATABASE.md §6) ; il ne definit pas les transitions, qui
# restent la responsabilite de `services/statuts_document.py`.
STATUTS_DOCUMENT: Final[tuple[str, ...]] = ("brouillon", "envoye", "signe")

# Familles du referentiel des types de documents (MET-04, cahier §5.3). Cinq depuis le Lot 2 :
# `commercial` (PC) et `intervenant` (RM, RMAV) s'ajoutent aux trois du Lot 1. L'ordre est celui
# du cahier ; `autre` ferme la liste, c'est la famille d'un type cree a la main dans l'admin.
FAMILLE_COMMERCIAL: Final[str] = "commercial"
FAMILLE_CONTRACTUEL: Final[str] = "contractuel"
#: Famille des documents intervenants (RM, RMAV, RMRU). Elle ne decide plus du comportement :
#: c'est la **cible** du type (`core/natures.py`) qui fait qu'un document designe un intervenant
#: (MET-16) ; un type libre de cette famille a l'intervenant pour cible.
FAMILLE_INTERVENANT: Final[str] = "intervenant"
FAMILLE_TRESORERIE: Final[str] = "tresorerie"
FAMILLE_AUTRE: Final[str] = "autre"
FAMILLES_DOCUMENT: Final[tuple[str, ...]] = (
    FAMILLE_COMMERCIAL,
    FAMILLE_CONTRACTUEL,
    FAMILLE_INTERVENANT,
    FAMILLE_TRESORERIE,
    FAMILLE_AUTRE,
)

# Origine d'un document (GEN-03, GEN-06) — miroir du `CHECK` de `documents.origine`. Deux
# valeurs, et deux usages : GEN-06 ne remplace un brouillon que si ETIC Docs l'a **produit** (un
# fichier depose par un membre ne part pas a la corbeille parce qu'on regenere son type), et
# GEN-05 n'exporte en PDF qu'un document natif Google, donc genere.
ORIGINE_DOCUMENT_IMPORTE: Final[str] = "importe"
ORIGINE_DOCUMENT_GENERE: Final[str] = "genere"
ORIGINES_DOCUMENT: Final[tuple[str, ...]] = (
    ORIGINE_DOCUMENT_IMPORTE,
    ORIGINE_DOCUMENT_GENERE,
)

# Seuils de retribution (GEN-08, cahier §5.5), en pourcentage du prix du JEH facture au client.
# Un taux **hors** de cet intervalle est **inhabituel** : l'interface avertit, le backend
# accepte et journalise. Ce ne sont pas des bornes de validation — un taux refuse serait un
# blocage, que le cahier ecarte explicitement.
TAUX_RETRIBUTION_USUEL_MIN_POURCENT: Final[int] = 50
TAUX_RETRIBUTION_USUEL_MAX_POURCENT: Final[int] = 60

# Taux de TVA des montants toutes taxes comprises de l'acompte et du solde (GEN-18). Ils ne
# sont imprimes qu'**a titre indicatif** : le montant qui engage est hors taxe, et aucun
# parametre ne regle la TVA (ADM-04) — le taux normal francais, 20 %, vaut pour toute etude.
# A faire passer en parametre si une etude venait a relever d'un autre taux.
TAUX_TVA_POURCENT: Final[int] = 20

# Type de client d'une etude (GEN-14) — miroir du `Literal` `TypeClient` du JSON d'etude (v4).
# Enregistre dans la fenetre de generation ; a defaut, deduit de l'entreprise associee a la
# transaction (`services/type_client.py`).
TYPE_CLIENT_PARTICULIER: Final[str] = "particulier"
TYPE_CLIENT_ENTREPRISE: Final[str] = "entreprise"
TYPES_CLIENT: Final[tuple[str, ...]] = (TYPE_CLIENT_PARTICULIER, TYPE_CLIENT_ENTREPRISE)

# Formats de rendu d'une balise de template (GEN-02, cahier §8.3) — miroir du `CHECK` de
# `balises.format`. Cinq formats : `texte` (chaine telle quelle), `montant` (euros),
# `montant_lettres` (euros en toutes lettres, GEN-18), `date` (date en francais), `liste` (une
# ligne par element). Le format decide de la
# **presentation** dans un document contractuel ; il ne choisit pas la donnee, c'est la source
# qui la designe.
FORMAT_BALISE_TEXTE: Final[str] = "texte"
FORMAT_BALISE_MONTANT: Final[str] = "montant"
FORMAT_BALISE_DATE: Final[str] = "date"
FORMAT_BALISE_LISTE: Final[str] = "liste"
FORMAT_BALISE_MONTANT_LETTRES: Final[str] = "montant_lettres"
FORMATS_BALISE: Final[tuple[str, ...]] = (
    FORMAT_BALISE_TEXTE,
    FORMAT_BALISE_MONTANT,
    FORMAT_BALISE_MONTANT_LETTRES,
    FORMAT_BALISE_DATE,
    FORMAT_BALISE_LISTE,
)

# Provenance d'une donnee du contexte de generation (GEN-02, GEN-04) : c'est elle qui dit a
# l'utilisateur **ou corriger** une donnee manquante. `configuration` designe le referentiel des
# types de documents lui-meme (balise sans source, source devenue inconnue), les quatre autres
# designent une source de donnees.
ORIGINE_DONNEE_HUBSPOT: Final[str] = "hubspot"
ORIGINE_DONNEE_PHASAGE: Final[str] = "phasage"
ORIGINE_DONNEE_RETRIBUTION: Final[str] = "retribution"
ORIGINE_DONNEE_ANNUAIRE: Final[str] = "annuaire"
ORIGINE_DONNEE_CONFIGURATION: Final[str] = "configuration"
# Choix d'acompte d'une PC, CE ou BC (GEN-18) : il s'enregistre dans la fenetre de generation.
ORIGINE_DONNEE_ACOMPTE: Final[str] = "acompte"
# Synthese d'une convention cadre, sans phasage (GEN-20) : elle s'enregistre dans la fenetre de
# generation.
ORIGINE_DONNEE_SYNTHESE_CC: Final[str] = "synthese_cc"
ORIGINES_DONNEE: Final[tuple[str, ...]] = (
    ORIGINE_DONNEE_HUBSPOT,
    ORIGINE_DONNEE_PHASAGE,
    ORIGINE_DONNEE_RETRIBUTION,
    ORIGINE_DONNEE_ANNUAIRE,
    ORIGINE_DONNEE_CONFIGURATION,
    ORIGINE_DONNEE_ACOMPTE,
    ORIGINE_DONNEE_SYNTHESE_CC,
)

# Provenance d'une balise (ADM-03, §15.15) : **d'ou** vient l'information qu'elle affiche, telle
# que l'admin la choisit. Ce n'est pas `ORIGINES_DONNEE` (ou corriger une donnee manquante) : le
# client et le payeur ont la meme origine, HubSpot, mais ne sont pas la meme personne. Quatre
# provenances designent un contact par son role, deux un objet HubSpot ; les autres sont des
# donnees qu'ETIC Docs prepare (JSON d'etude, annuaire, document d'origine d'un avenant).
PROVENANCE_ETUDE: Final[str] = "etude"
PROVENANCE_TRANSACTION: Final[str] = "transaction"
PROVENANCE_ENTREPRISE: Final[str] = "entreprise"
PROVENANCE_CLIENT: Final[str] = "client"
PROVENANCE_SIGNATAIRE: Final[str] = "signataire"
PROVENANCE_PAYEUR: Final[str] = "payeur"
PROVENANCE_INTERVENANT: Final[str] = "intervenant"
PROVENANCE_PHASAGE: Final[str] = "phasage"
PROVENANCE_ANNUAIRE: Final[str] = "annuaire"
PROVENANCE_AVENANT: Final[str] = "avenant"
# Livrable que designe un document de livrable (MET-20, PVFR) : lu dans le JSON d'etude.
PROVENANCE_LIVRABLE: Final[str] = "livrable"
# Contacts ETIC de l'etude (GEN-19) : chef de projet et responsable suivi d'etude, designes sur
# la transaction, lus dans l'annuaire ETIC Members a la generation.
PROVENANCE_CONTACTS_ETIC: Final[str] = "contacts_etic"
PROVENANCES_BALISE: Final[tuple[str, ...]] = (
    PROVENANCE_TRANSACTION,
    PROVENANCE_ENTREPRISE,
    PROVENANCE_CLIENT,
    PROVENANCE_SIGNATAIRE,
    PROVENANCE_PAYEUR,
    PROVENANCE_INTERVENANT,
    PROVENANCE_ETUDE,
    PROVENANCE_PHASAGE,
    PROVENANCE_ANNUAIRE,
    PROVENANCE_CONTACTS_ETIC,
    PROVENANCE_AVENANT,
    PROVENANCE_LIVRABLE,
)

# Objets HubSpot dont une balise peut lire **n'importe quelle propriete** du portail, par
# provenance : la transaction, son entreprise, et un contact designe par son role (le contact du
# document pour l'intervenant). Valeurs : segment d'objet de l'API CRM v3.
OBJET_HUBSPOT_TRANSACTION: Final[str] = "deals"
OBJET_HUBSPOT_ENTREPRISE: Final[str] = "companies"
OBJET_HUBSPOT_CONTACT: Final[str] = "contacts"
OBJET_HUBSPOT_LIGNE: Final[str] = "line_items"
OBJETS_HUBSPOT_PAR_PROVENANCE: Final[dict[str, str]] = {
    PROVENANCE_TRANSACTION: OBJET_HUBSPOT_TRANSACTION,
    PROVENANCE_ENTREPRISE: OBJET_HUBSPOT_ENTREPRISE,
    PROVENANCE_CLIENT: OBJET_HUBSPOT_CONTACT,
    PROVENANCE_SIGNATAIRE: OBJET_HUBSPOT_CONTACT,
    PROVENANCE_PAYEUR: OBJET_HUBSPOT_CONTACT,
    PROVENANCE_INTERVENANT: OBJET_HUBSPOT_CONTACT,
}

#: Proprietes de transaction qui designent les **contacts ETIC** (GEN-19) : chacune contient un
#: identifiant de **proprietaire** HubSpot. Lues avec la transaction, sans appel de plus ; jamais
#: ecrites dans le JSON d'etude. Declarees ici, et non dans `integrations/hubspot.py` qui les
#: reexporte, pour que la resolution des balises, pure, les lise sans charger le client HTTP.
PROPRIETE_CHEF_PROJET: Final[str] = "charge_de_qualite"
PROPRIETE_RESPONSABLE_SUIVI: Final[str] = "responsable_ua"

#: Propriete de transaction (texte) qui porte l'identifiant du **canal Slack des intervenants**
#: (HUB-14) : son seul stockage. Lue avec la transaction, ecrite a la creation du canal ; jamais
#: copiee dans le JSON d'etude.
PROPRIETE_SLACK_INTERVENANT: Final[str] = "slack_intervenant_id"

#: Propriete de transaction (texte) qui porte l'identifiant du **canal Slack d'etude**, ecrite
#: par les automatisations de la Junior, jamais par ETIC Docs : lue a chaque notification de
#: signature (INT-12), hors de la resynchronisation.
PROPRIETE_SLACK_CANAL_ETUDE: Final[str] = "slack_canal_etude_id"

#: Propriete **liste de choix** de la civilite d'un contact (« Civilite contact » sur le portail
#: d'ETIC, options `M.` et `Mme.`) : celle que les balises `<personne>.civilite` impriment
#: (decision du 2026-10-20). Pas `civilite`, un texte libre du portail, que rien ne lit.
PROPRIETE_CIVILITE_CONTACT: Final[str] = "civilite_contact"
#: Valeurs canoniques de la civilite d'un contact, que la correspondance HubSpot traduit pour un
#: autre portail (une entree chacune) : celles du portail d'ETIC.
CIVILITES_CONTACT: Final[tuple[str, ...]] = ("M.", "Mme.")

#: Propriete **liste de choix** du type d'un contact, et les valeurs que le code compare : un
#: intervenant valide signe ses documents de mission (SIG-02) ; valide ou alumni, il l'est dans
#: la colonne « Validite » de la carte (HUB-03). Valeurs canoniques, que la correspondance
#: HubSpot traduit pour un autre portail (`TYPES_CONTACT`, une entree chacune).
PROPRIETE_TYPE_CONTACT: Final[str] = "type_de_contact"
TYPE_CONTACT_INTERVENANT_VALIDE: Final[str] = "intervenant valide"
TYPE_CONTACT_INTERVENANT_ALUMNI: Final[str] = "intervenant alumni"
TYPES_CONTACT: Final[tuple[str, ...]] = (
    TYPE_CONTACT_INTERVENANT_VALIDE,
    TYPE_CONTACT_INTERVENANT_ALUMNI,
)

#: Validite d'un intervenant, tiree de son type de contact (`services/etudes.validite_intervenant`)
#: : `valide` et `alumni` pour leurs deux valeurs, `invalide` pour toute autre, vide comprise.
ValiditeIntervenant = Literal["valide", "alumni", "invalide"]
VALIDITE_VALIDE: Final[ValiditeIntervenant] = "valide"
VALIDITE_ALUMNI: Final[ValiditeIntervenant] = "alumni"
VALIDITE_INVALIDE: Final[ValiditeIntervenant] = "invalide"
VALIDITES_INTERVENANT: Final[tuple[ValiditeIntervenant, ...]] = get_args(ValiditeIntervenant)

# --- Replis des parametres que lisent les balises et l'echeancier (ADM-04) -------------
# Declares ici, et non dans `services/parametres.py` qui les reexporte : la resolution des
# balises et les planificateurs des rendus, purs, les lisent sans charger la base. Une seule
# valeur par defaut, partagee par les balises `livrable.*` et l'echeancier (GEN-13).

#: Durees de la recette d'un livrable, en semaines (decision du 2026-10-20) : celle d'un
#: livrable **intermediaire**, 1 semaine, et celle d'un livrable **final** — rattache a la
#: derniere phase non optionnelle de l'etude —, 2 semaines.
DUREE_RECETTE_INTERMEDIAIRE_SEMAINES_DEFAUT: Final[int] = 1
DUREE_RECETTE_FINALE_SEMAINES_DEFAUT: Final[int] = 2

#: Plus haut prix unitaire d'un JEH qu'un reglage ou une correction admet, en euros : bien
#: au-dela des prix pratiques (450 EUR en mediane), assez bas pour qu'un zero de trop soit
#: refuse plutot que facture.
PRIX_JEH_MAXIMUM: Final[float] = 5000.0

#: Delai de validite d'une proposition commerciale, en jours depuis sa generation : la balise
#: `etude.date_validite_proposition` imprime la date de generation plus ce delai.
DELAI_VALIDITE_PROPOSITION_JOURS_DEFAUT: Final[int] = 30

# Cles de role **metier** (MET-03). La base ne stocke jamais les noms internes des libelles
# d'association HubSpot (`signataire_decideur`, ...) : la traduction passe exclusivement par le
# module de mapping unique `services/roles_hubspot.py` (DATABASE.md §2).
ROLES_METIER: Final[tuple[str, ...]] = ("client", "intervenant", "signataire", "payeur")

# Nature de l'acteur d'un evenement d'audit (NFR-04).
ACTEUR_TYPES: Final[tuple[str, ...]] = ("membre", "systeme")

# --- Journal des erreurs (ADM-07) -------------------------------------------------------
# Tout log de niveau WARNING ou plus, recopie en base et classe par deux etiquettes : le domaine
# fonctionnel qui l'a emis et, s'il y en a un, le service externe en cause
# (`services/journal_erreurs.py`). Valeurs stockees ; libelles dans `core/libelles.py`.
NIVEAUX_ERREUR: Final[tuple[str, ...]] = ("warning", "error", "critical")
DOMAINE_ERREUR_SYSTEME: Final[str] = "systeme"
DOMAINES_ERREUR: Final[tuple[str, ...]] = (
    "signature",
    "slack",
    "phasage",
    "generation",
    "synchronisation",
    "authentification",
    "api",
    DOMAINE_ERREUR_SYSTEME,
)
SERVICES_ERREUR: Final[tuple[str, ...]] = (
    "hubspot",
    "google",
    "slack",
    "signature",
    "ia",
    "etic_members",
)
#: Une erreur dont la derniere occurrence date de plus de ce nombre de jours est purgee.
CONSERVATION_ERREURS_JOURS: Final[int] = 90
