/**
 * Contrat des endpoints `/api/v1/carte/*`, **tel que le backend le sert**.
 *
 * La source de verite est l'OpenAPI genere par FastAPI (`/docs`), cf. CAHIER_DES_CHARGES.md §1
 * et ARCHITECTURE.md §7. Ce fichier en est le *miroir cote carte* : il existe uniquement parce
 * qu'une UI Extension est compilee separement du backend et ne peut pas deriver ses types de
 * l'OpenAPI comme le fait l'admin web (ARCHITECTURE.md §8).
 *
 * **Un miroir derive.** C'est arrive, et aucune suite ne l'a signale : la carte lisait des champs
 * que l'API n'a jamais servis. Le garde-fou est cote backend, `tests/test_contrat_carte.py` :
 * il echoue si un champ decrit ici disparait du contrat. Toute modification de ce fichier va
 * donc **de pair** avec ce test, dans le meme commit.
 *
 * Regle de lecture appliquee partout dans la carte : **tout champ est lu defensivement**. Un
 * champ absent ou nul degrade l'affichage (mention « non renseigne », section vide explicite),
 * il ne casse jamais le rendu — NFR-06 exige un etat degrade lisible, jamais un ecran vide.
 */

/** Codes d'erreur metier stables du backend (ARCHITECTURE.md §3.3). */
export const CODE_ACCOUNT_LINK_REQUIRED = 'account_link_required';
export const CODE_ACCOUNT_DISABLED = 'account_disabled';
export const CODE_ACCOUNT_ALUMNI = 'account_alumni';
export const CODE_INVALID_DEAL_NAME = 'invalid_deal_name';
export const CODE_INVALID_CONTRACT_TYPE = 'invalid_contract_type';
export const CODE_CONTRACT_TYPE_MISMATCH = 'contract_type_mismatch';
export const CODE_STUDY_IDENTIFIER_TAKEN = 'study_identifier_taken';
export const CODE_STUDY_ALREADY_EXISTS = 'study_already_exists';
export const CODE_FRAMEWORK_AGREEMENT_UNRESOLVED =
  'framework_agreement_unresolved';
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

/**
 * Fraicheur du JSON d'etude (`FraicheurOut`, MET-08/MET-10), affichee par HUB-04.
 * `sync_source` vaut `hubspot` ou `admin` (ARCHITECTURE.md §3.6, SYNC_SOURCES).
 */
export interface Fraicheur {
  sync_at?: string | null;
  sync_source?: string | null;
  age_secondes?: number | null;
  /** `true` si l'age depasse le seuil de fraicheur applique (MET-10). */
  perimee?: boolean | null;
}

/** Etude rattachee a la transaction (`EtudeOut`). */
export interface EtudeCarte {
  /** Identifiant interne ETIC Docs — cible du lien profond HUB-05. */
  id: number | string;
  /** Identifiant derive du nom et du type de contrat (§5.1.1) : `3732`, `4117`, `41171`. */
  numero?: string | null;
  hubspot_deal_id?: string | null;
  /** `CE` (convention d'etude), `CC` (convention cadre) ou `BC` (bon de commande). */
  type_contrat?: string | null;
}

/** Personne du bloc Personnes du JSON d'etude (`Personne`, MET-11, NFR-05). */
export interface PersonneEtude {
  /**
   * **Seul champ servi**, et c'est voulu : ETIC Docs ne replique pas les fiches CRM
   * (DATABASE.md §10). Le nom vit dans HubSpot, ou mene le lien de la section HUB-03.
   */
  hubspot_contact_id?: string | null;
}

/** Bloc Personnes du JSON d'etude (`Personnes`, §5.4.5). */
export interface PersonnesEtude {
  intervenants?: PersonneEtude[] | null;
  clients?: PersonneEtude[] | null;
}

/**
 * JSON d'etude (`EtudeJsonV1`) — la carte n'en lit que ce qu'elle affiche.
 * Le reste du payload existe cote serveur et n'a pas a etre decrit ici.
 */
export interface PayloadEtude {
  personnes?: PersonnesEtude | null;
}

/** Ligne de JSON d'etude servie par l'API (`EtudeJsonOut`). */
export interface JsonEtude {
  payload?: PayloadEtude | null;
  fraicheur?: Fraicheur | null;
}

/**
 * Incoherence ouverte entre l'etude et sa transaction (`IncoherenceOut`, §5.1.1) :
 * identifiant en double, transaction renommee, type de contrat contradictoire. Le `message`
 * est redige par le serveur et dit quoi corriger DANS HUBSPOT — ETIC Docs ne renumerote jamais.
 */
export interface Incoherence {
  id: number;
  nature?: string | null;
  message?: string | null;
}

/** Actions de correction connues de la carte (`CorrectionOut.action`), et leur route. */
export const ROUTES_CORRECTION: Record<string, string> = {
  aligner_etude: '/aligner-etude',
  rattacher_etude: '/rattacher-etude',
};

/**
 * Correction proposee sous le bandeau d'incoherence (`CorrectionOut`, §5.1.1) : HubSpot est
 * juste, l'etude le suit. Le serveur choisit l'action et redige le libelle du bouton ; une
 * action inconnue de cette carte n'affiche rien.
 */
export interface CorrectionCarte {
  action?: string | null;
  libelle?: string | null;
}

/** Reponse de `GET /api/v1/carte/contexte?hubspot_deal_id=` (`CarteContexteOut`). */
export interface ContexteCarte {
  hubspot_deal_id?: string | null;
  /** `null` : la transaction n'est associee a aucune etude ETIC Docs (HUB-06). */
  etude?: EtudeCarte | null;
  /** `null` : l'etude n'a pas encore de JSON, ou il n'y a pas d'etude. */
  json_etude?: JsonEtude | null;
  lien_admin?: string | null;
  /**
   * Droits du compte ETIC Members associe (AUTH-06). Sert UNIQUEMENT a masquer les actions
   * d'ecriture : le serveur fait autorite (ARCHITECTURE.md §5.1). Absent => aucune action
   * d'ecriture affichee (defaut ferme).
   */
  permissions?: string[] | null;
  /**
   * Incoherences ouvertes (§5.1.1). Liste non vide => bandeau d'erreur et actions d'ecriture
   * desactivees ; la consultation reste possible.
   */
  incoherences?: Incoherence[] | null;
  /** Correction proposee pour lever les incoherences depuis la carte. Absent => aucune. */
  correction?: CorrectionCarte | null;
  /**
   * Documents deja repartis par section (HUB-01, HUB-02), embarques pour que l'ouverture de la
   * carte tienne en UN aller-retour. Absent => backend anterieur : la carte se replie sur
   * `GET /api/v1/carte/documents`.
   */
  documents?: DocumentsCarte | null;
  /** Message d'etat vide, a afficher tel quel quand `etude` est `null` (HUB-06). */
  message?: string | null;
}

/** Statut de document (DATA-03, valeurs stockees en ASCII sans accent). */
export type StatutDocument = 'brouillon' | 'envoye' | 'signe';

/** Document reference dans ETIC Docs (`DocumentOut` ; INT-04 : le fichier vit sur le Drive). */
export interface DocumentCarte {
  id: number | string;
  nom_fichier?: string | null;
  /** Code du type : CE, CC, BC, FA, FI, FS… (MET-04). */
  type_code?: string | null;
  statut?: StatutDocument | string | null;
  /** Lien d'ouverture Drive (INT-04). `null` => pas de lien affiche, pas d'erreur. */
  lien_drive?: string | null;
  etude_numero?: string | null;
}

/**
 * Documents de la transaction (`CarteDocumentsOut`) : champ `documents` de
 * `GET /api/v1/carte/contexte`, et reponse de `GET /api/v1/carte/documents`.
 *
 * **La repartition par famille est faite par le serveur**, a partir du referentiel des types
 * (DATABASE.md §4.3) : la carte n'applique aucune heuristique sur le nom de fichier. Section
 * « Documents d'etude » = `contractuels` + `autres` (HUB-01) ; « Gestion tresorerie » =
 * `tresorerie` (HUB-02).
 */
export interface DocumentsCarte {
  contractuels?: DocumentCarte[] | null;
  tresorerie?: DocumentCarte[] | null;
  autres?: DocumentCarte[] | null;
  total?: number | null;
  message?: string | null;
}

/** Reponse de `POST /api/v1/carte/resynchroniser` (`EtudeJsonOut`, HUB-04, MET-09). */
export type ResultatResynchronisation = JsonEtude;

/** Reponse de `POST /api/v1/carte/etudes` (`EtudeOut`, §5.1.1). */
export type EtudeCreee = EtudeCarte;

/**
 * Reponse de `POST /api/v1/carte/aligner-etude` et `POST /api/v1/carte/rattacher-etude`
 * (`EtudeOut`, §5.1.1).
 */
export type EtudeCorrigee = EtudeCarte;

/**
 * Reponse de `POST /api/v1/carte/liaison/demarrer` (`CarteLiageOut`, AUTH-05).
 * L'URL porte un jeton a usage unique : elle est nominative et perissable, jamais mise en dur.
 */
export interface LiageCarte {
  url_liage?: string | null;
}
