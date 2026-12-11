/**
 * Options des listes déroulantes (filtres et formulaires) des listes contrôlées.
 *
 * La base stocke les valeurs en ASCII SANS ACCENT (`envoye`, `signe`) ; le
 * libellé accentué est rédigé par le backend (`backend/app/core/libelles.py`)
 * et servi à côté de chaque valeur (`statut_libelle`, `nature_libelle`…) :
 * tableaux et fiches affichent ce champ, jamais une traduction locale.
 *
 * Seules les options d'une liste déroulante doivent exister avant toute
 * réponse de l'API : d'où les tables ci-dessous, et elles seules. Elles
 * recopient celles du backend MOT POUR MOT — `backend/tests/test_libelles.py`
 * lit ce fichier et échoue au moindre écart de clé ou de texte.
 */
import type {
  DomaineErreur,
  FamilleDocument,
  FormatBalise,
  NiveauErreur,
  RoleDestinataire,
  ServiceErreur,
  StatutDocument,
  TypeContrat,
} from "../types/api";

const LIBELLES_STATUT: Record<StatutDocument, string> = {
  brouillon: "Brouillon",
  envoye: "Envoyé",
  signe: "Signé",
};

/** Les valeurs, dans l'ordre de leurs libellés : le `Record` impose d'en déclarer chacune. */
export const STATUTS_DOCUMENT = Object.keys(LIBELLES_STATUT) as StatutDocument[];

export function libelleStatut(statut: StatutDocument): string {
  return LIBELLES_STATUT[statut];
}

const LIBELLES_FAMILLE: Record<FamilleDocument, string> = {
  commercial: "Commercial",
  contractuel: "Contractuel",
  intervenant: "Intervenant",
  tresorerie: "Trésorerie",
  autre: "Autre",
};

export const FAMILLES_DOCUMENT = Object.keys(LIBELLES_FAMILLE) as FamilleDocument[];

export function libelleFamille(famille: FamilleDocument): string {
  return LIBELLES_FAMILLE[famille];
}

/**
 * Rôles MÉTIER (§5.2 du cahier). ⚠️ Ne jamais afficher ni manipuler ici les
 * noms internes HubSpot : « Client » a pour nom interne `signataire` et
 * « Signataire » a pour nom interne `signataire_decideur` — une confusion
 * enverrait des documents contractuels au mauvais contact. La résolution vers
 * les noms internes est le monopole du backend (MET-03).
 */
const LIBELLES_ROLE: Record<RoleDestinataire, string> = {
  client: "Client.e",
  intervenant: "Intervenant.e",
  signataire: "Signataire des documents légaux",
  payeur: "Payeur",
};

export const ROLES_DESTINATAIRE = Object.keys(LIBELLES_ROLE) as RoleDestinataire[];

export function libelleRole(role: RoleDestinataire): string {
  return LIBELLES_ROLE[role];
}

/** Types de contrat (§5.1.1), libellés tels qu'ils figurent dans HubSpot. */
const LIBELLES_TYPE_CONTRAT: Record<TypeContrat, string> = {
  CE: "Convention d'étude",
  CC: "Convention cadre",
  BC: "Bon de commande",
};

export const TYPES_CONTRAT = Object.keys(LIBELLES_TYPE_CONTRAT) as TypeContrat[];

/** Une valeur par type de contrat. */
export function parTypeContrat<T>(valeur: (contrat: TypeContrat) => T): Record<TypeContrat, T> {
  return Object.fromEntries(
    TYPES_CONTRAT.map((contrat) => [contrat, valeur(contrat)]),
  ) as Record<TypeContrat, T>;
}

export function libelleTypeContrat(type: TypeContrat): string {
  return LIBELLES_TYPE_CONTRAT[type];
}

/**
 * Formats de rendu d'une balise (GEN-02).
 *
 * Les libellés ne servent qu'aux OPTIONS de la liste déroulante de l'éditeur de balises,
 * qui doivent exister avant toute réponse : une balise déjà enregistrée, elle, s'affiche
 * avec le `format_libelle` que le serveur sert à côté de son code.
 */
const LIBELLES_FORMAT: Record<FormatBalise, string> = {
  texte: "Texte",
  montant: "Montant en euros",
  montant_court: "Montant sans centimes nuls",
  montant_lettres: "Montant en lettres",
  date: "Date",
  liste: "Liste",
  siret: "SIRET",
};

export const FORMATS_BALISE = Object.keys(LIBELLES_FORMAT) as FormatBalise[];

export function libelleFormat(format: FormatBalise): string {
  return LIBELLES_FORMAT[format];
}

/**
 * Actions du journal (NFR-04) : les options du filtre « Action », qui se choisit par son
 * libellé et part sous son code exact (`GET /audit?action=`). Une ligne du journal, elle,
 * s'affiche avec l'`action_libelle` du serveur.
 */
const LIBELLES_ACTION_AUDIT: Record<string, string> = {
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
};

/** Les actions du journal, dans l'ordre du vocabulaire du serveur. */
export const ACTIONS_AUDIT = Object.entries(LIBELLES_ACTION_AUDIT).map(([action, libelle]) => ({
  action,
  libelle,
}));

/**
 * Types de cible du journal (NFR-04) : les options du filtre « Type de cible »
 * (`GET /audit?cible_type=`). Une ligne du journal s'affiche avec le `cible_libelle` du serveur.
 */
const LIBELLES_CIBLE_AUDIT: Record<string, string> = {
  etude: "Étude",
  document: "Document",
  type_document: "Type de document",
  balise: "Balise",
  incoherence: "Incohérence",
  analyse_phasage: "Analyse du phasage",
  parametre: "Paramètre",
  liaison_compte: "Liaison de compte",
};

/** Les types de cible du journal, dans l'ordre du vocabulaire du serveur. */
export const TYPES_CIBLE_AUDIT = Object.entries(LIBELLES_CIBLE_AUDIT).map(([valeur, libelle]) => ({
  valeur,
  libelle,
}));

/** Filtres du journal des erreurs (ADM-07) : gravité, domaine et service d'une erreur. */
const LIBELLES_NIVEAU_ERREUR: Record<NiveauErreur, string> = {
  info: "Info",
  warning: "Avertissement",
  error: "Erreur",
  critical: "Critique",
};

export const NIVEAUX_ERREUR = Object.keys(LIBELLES_NIVEAU_ERREUR) as NiveauErreur[];

export function libelleNiveauErreur(niveau: NiveauErreur): string {
  return LIBELLES_NIVEAU_ERREUR[niveau];
}

const LIBELLES_DOMAINE_ERREUR: Record<DomaineErreur, string> = {
  signature: "Signature électronique",
  slack: "Slack",
  phasage: "Phasage",
  generation: "Documents",
  synchronisation: "Synchronisation HubSpot",
  authentification: "Connexion et droits",
  api: "Requêtes",
  systeme: "Système",
};

export const DOMAINES_ERREUR = Object.keys(LIBELLES_DOMAINE_ERREUR) as DomaineErreur[];

export function libelleDomaineErreur(domaine: DomaineErreur): string {
  return LIBELLES_DOMAINE_ERREUR[domaine];
}

const LIBELLES_SERVICE_ERREUR: Record<ServiceErreur, string> = {
  hubspot: "HubSpot",
  google: "Google",
  slack: "Slack",
  signature: "Signature électronique",
  ia: "IA",
  etic_members: "ETIC Members",
};

export const SERVICES_ERREUR = Object.keys(LIBELLES_SERVICE_ERREUR) as ServiceErreur[];

export function libelleServiceErreur(service: ServiceErreur): string {
  return LIBELLES_SERVICE_ERREUR[service];
}
