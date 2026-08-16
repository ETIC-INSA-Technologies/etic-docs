/**
 * Contrat ATTENDU des endpoints `/api/v1/carte/*`.
 *
 * ⚠ La source de verite du contrat est l'OpenAPI genere par FastAPI (`/docs`), cf.
 * CAHIER_DES_CHARGES.md §1 et ARCHITECTURE.md §7. Ce fichier en est le *miroir cote carte* :
 * il existe uniquement parce qu'une UI Extension est compilee separement du backend et ne peut
 * pas deriver ses types de l'OpenAPI comme le fait l'admin web (ARCHITECTURE.md §8).
 *
 * Regle de lecture appliquee partout dans la carte : **tout champ est lu defensivement**. Un
 * champ absent ou nul degrade l'affichage (mention « non renseigne », section vide explicite),
 * il ne casse jamais le rendu — NFR-06 exige un etat degrade lisible, jamais un ecran vide.
 *
 * TODO(Lot 1) : aligner ces types avec l'OpenAPI reel des que les routeurs `api/v1/carte/*`
 * sont ecrits, et supprimer toute divergence dans le meme commit (ARCHITECTURE.md §13).
 */

/** Codes d'erreur metier stables du backend (ARCHITECTURE.md §3.3). */
export const CODE_ACCOUNT_LINK_REQUIRED = 'account_link_required';
export const CODE_INVALID_DEAL_NAME = 'invalid_deal_name';
export const CODE_STUDY_NUMBER_MISMATCH = 'study_number_mismatch';
export const CODE_EXTERNAL_SERVICE_UNAVAILABLE = 'external_service_unavailable';
export const CODE_FORBIDDEN = 'forbidden';
export const CODE_UNAUTHENTICATED = 'unauthenticated';
export const CODE_NOT_IMPLEMENTED = 'not_implemented';
export const CODE_NOT_FOUND = 'not_found';
/** Code local : la reponse n'a pas pu etre lue (reseau, JSON invalide, proxy HubSpot). */
export const CODE_REPONSE_ILLISIBLE = 'reponse_illisible';

/** Enveloppe d'erreur unique du backend (ARCHITECTURE.md §3.3). */
export interface EnveloppeErreur {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown> | null;
  };
}

/** Metadonnees de fraicheur du JSON d'etude (MET-08, affichees par HUB-04). */
export interface Fraicheur {
  /** Horodatage ISO 8601 de la derniere synchronisation ou edition. */
  updated_at?: string | null;
  /** Provenance : `hubspot` | `admin` (ARCHITECTURE.md §3.6, SYNC_SOURCES). */
  source?: string | null;
}

/** Etude rattachee a la transaction. `null` cote reponse = transaction sans etude (HUB-06). */
export interface EtudeCarte {
  /** Identifiant interne ETIC Docs — cible du lien profond HUB-05. */
  id: number | string;
  /** Numero a 4 chiffres derive du `dealname` (MET-13). */
  numero?: string | null;
  hubspot_deal_id?: string | null;
}

/**
 * Ecart entre le numero derive du nom de la transaction et le numero enregistre (MET-15).
 * Signale, jamais corrige automatiquement : la renumerotation releve d'une action `manage`.
 */
export interface EcartNumero {
  numero_base?: string | null;
  numero_derive?: string | null;
}

/**
 * Intervenant issu du bloc Personnes du JSON d'etude (HUB-03, MET-11).
 * Affichage volontairement minimal : le contenu au-dela est un point ouvert (§15.2).
 */
export interface IntervenantCarte {
  /** Obligatoire cote schema (MET-11) ; lu defensivement ici. */
  hubspot_contact_id?: string | null;
  nom?: string | null;
}

/** Reponse de `GET /api/v1/carte/contexte?hubspot_deal_id=`. */
export interface ContexteCarte {
  /** `null` : la transaction n'est associee a aucune etude ETIC Docs (HUB-06). */
  etude?: EtudeCarte | null;
  fraicheur?: Fraicheur | null;
  /**
   * Droits du compte ETIC Members associe (AUTH-06). Sert UNIQUEMENT a masquer les actions
   * d'ecriture : le serveur fait autorite (ARCHITECTURE.md §5.1). Absent => aucune action
   * d'ecriture affichee (defaut ferme).
   */
  permissions?: string[] | null;
  intervenants?: IntervenantCarte[] | null;
  /** Present uniquement en cas d'ecart de numero (MET-15). */
  ecart_numero?: EcartNumero | null;
}

/** Famille de document (ARCHITECTURE.md §3.6, FAMILLES_DOCUMENT). */
export type FamilleDocument = 'contractuel' | 'tresorerie' | 'autre';

/** Statut de document (DATA-03, valeurs stockees en ASCII sans accent). */
export type StatutDocument = 'brouillon' | 'envoye' | 'signe';

/** Document reference dans ETIC Docs (HUB-01, HUB-02 ; INT-04 : le fichier vit sur le Drive). */
export interface DocumentCarte {
  id: number | string;
  nom?: string | null;
  /** Code du type : CE, CC, BC, FA, FI, FS… (MET-04). */
  type_code?: string | null;
  type_libelle?: string | null;
  famille?: FamilleDocument | string | null;
  statut?: StatutDocument | string | null;
  /** Lien d'ouverture Drive (INT-04). `null` => pas de lien affiche, pas d'erreur. */
  lien_drive?: string | null;
}

/** Reponse paginee du backend (ARCHITECTURE.md §3.3, `Paginated[T]`). */
export interface Paginated<T> {
  items?: T[] | null;
  total?: number | null;
  limit?: number | null;
  offset?: number | null;
}

/** Reponse de `POST /api/v1/carte/resynchroniser` (HUB-04, MET-09). */
export interface ResultatResynchronisation {
  fraicheur?: Fraicheur | null;
}
