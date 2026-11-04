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
import type { TonBadge } from "../components/Badge";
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

const TONS_STATUT: Record<StatutDocument, TonBadge> = {
  brouillon: "neutre",
  envoye: "info",
  signe: "ok",
};

export function libelleStatut(statut: StatutDocument): string {
  return LIBELLES_STATUT[statut];
}

/** Couleur du badge d'un statut : affaire de rendu, elle reste locale. */
export function tonStatut(statut: StatutDocument): TonBadge {
  return TONS_STATUT[statut];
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
  montant_lettres: "Montant en lettres",
  date: "Date",
  liste: "Liste",
};

export const FORMATS_BALISE = Object.keys(LIBELLES_FORMAT) as FormatBalise[];

export function libelleFormat(format: FormatBalise): string {
  return LIBELLES_FORMAT[format];
}

/** Filtres du journal des erreurs (ADM-07) : gravité, domaine et service d'une erreur. */
const LIBELLES_NIVEAU_ERREUR: Record<NiveauErreur, string> = {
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
