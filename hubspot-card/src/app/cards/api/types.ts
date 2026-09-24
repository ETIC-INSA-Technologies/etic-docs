/**
 * Contrat des endpoints `/api/v1/carte/*`, **tel que le backend le sert**.
 *
 * La source de verite est l'OpenAPI genere par FastAPI (`/docs`), cf. CAHIER_DES_CHARGES.md §1
 * et ARCHITECTURE.md §7. Ce fichier en est le *miroir cote carte* : il existe uniquement parce
 * qu'une UI Extension est compilee separement du backend et ne peut pas deriver ses types de
 * l'OpenAPI comme le fait l'admin web (ARCHITECTURE.md §8).
 *
 * **Un miroir derive.** C'est arrive deux fois sans qu'aucune suite ne le signale : la carte a lu
 * des champs que l'API n'a jamais servis, puis ignore `lien_admin`, servi et declare. Le garde-fou
 * est cote backend, `tests/test_contrat_carte.py` : il **lit ce fichier**, `client.ts` et
 * `components/erreurs.tsx`, et confronte chaque champ (presence, nullabilite, type de base, valeurs
 * d'un enum), chaque route, parametre et corps, et chaque code d'erreur au contrat servi. Il
 * echoue aussi sur un champ declare ici et lu nulle part, et sur un champ servi mais absent d'ici :
 * les schemas de la carte (`backend/app/schemas/carte.py`) ne servent **que** ce qu'elle lit.
 *
 * Les champs sont donc declares tels que le backend les garantit : obligatoires s'il les sert
 * toujours, `| null` s'il peut les rendre nuls — un `null` degrade l'affichage (section vide
 * explicite, mention « jamais synchronise »), il ne casse jamais le rendu (NFR-06).
 *
 * Les valeurs controlees arrivent avec leur libelle redige par le serveur (`*_libelle`) : la
 * carte n'a aucune table de traduction a tenir, et n'affiche jamais un code brut.
 */

/**
 * Codes d'erreur stables du backend (ARCHITECTURE.md §3.3). Tous ont un traitement dans
 * `components/erreurs.tsx` : un ecran dedie, ou un repli generique declare.
 */
export const CODE_ACCOUNT_LINK_REQUIRED = 'account_link_required';
export const CODE_ACCOUNT_LINK_STALE = 'account_link_stale';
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
export const CODE_CONFLICT = 'conflict';
export const CODE_INVALID_REQUEST = 'invalid_request';
export const CODE_VALIDATION_ERROR = 'validation_error';
export const CODE_JSON_SCHEMA_INVALID = 'json_schema_invalid';
export const CODE_INVALID_STATUS_TRANSITION = 'invalid_status_transition';
export const CODE_PAYLOAD_TOO_LARGE = 'payload_too_large';
export const CODE_RATE_LIMITED = 'rate_limited';
export const CODE_INTERNAL_ERROR = 'internal_error';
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
 * Fraicheur du JSON d'etude (`FraicheurCarteOut`, MET-08), affichee par HUB-04 : date **et**
 * provenance, celle-ci deja redigee par le serveur (« HubSpot », « Saisie dans l'admin »).
 */
export interface Fraicheur {
  sync_at: string;
  sync_source_libelle: string;
}

/** Etude rattachee a la transaction (`EtudeCarteOut`). */
export interface EtudeCarte {
  /** Identifiant derive du nom et du type de contrat (§5.1.1) : `3732`, `4117`, `41171`. */
  numero: string;
}

/**
 * Intervenant de la section « Gestion intervenants » (`IntervenantCarteOut`, HUB-03), **deja
 * assemble par le serveur** : la personne, ses JEH et ses documents arrivent ensemble, la carte
 * n'a aucune liste a recouper.
 *
 * Un JSON non conforme au schema ne fait pas echouer la carte : le serveur n'en relit que les
 * intervenants porteurs d'un identifiant de contact lisible (eventuellement aucun), et la
 * non-conformite se corrige dans l'admin, qui la signale.
 */
export interface IntervenantCarte {
  /**
   * **Seule donnee d'identite servie**, et c'est voulu : ETIC Docs ne replique pas les fiches
   * CRM (MET-18, DATABASE.md §10). Le nom vit dans HubSpot, ou mene le lien de la section.
   */
  hubspot_contact_id: string;
  /**
   * JEH de l'intervenant, toutes phases confondues (MET-06). `null` tant qu'aucun phasage n'est
   * analyse, ou pour un intervenant qu'aucune phase ne cite : la carte n'affiche alors rien —
   * un zero se lirait comme une repartition connue et nulle.
   */
  nb_jeh: number | null;
  /** Documents intervenants de cette personne (RM, ARM — MET-16). Vide tant qu'elle n'en a pas. */
  documents: DocumentCarte[];
}

/**
 * Incoherence ouverte entre l'etude et sa transaction (`IncoherenceCarteOut`, §5.1.1) :
 * identifiant en double, transaction renommee, type de contrat contradictoire. Titre, ecart
 * (`comparaison`, ETIC Docs / HubSpot) et `message` (quoi faire, en une phrase) sont rediges par
 * le serveur — ETIC Docs ne renumerote jamais de lui-meme.
 */
/** Une ligne de l'ecart (`LigneComparaison`) : ce que porte chaque cote, redige par le serveur. */
export interface LigneComparaison {
  libelle: string;
  etic_docs: string;
  hubspot: string;
}

export interface Incoherence {
  id: number;
  nature_libelle: string;
  comparaison: LigneComparaison[];
  message: string;
}

/**
 * Correction proposee sous le bandeau d'incoherence (`CorrectionOut`, §5.1.1) : HubSpot est
 * juste, l'etude le suit. Le serveur redige le libelle du bouton, et `POST /carte/corriger`
 * recalcule puis applique la correction : la carte n'en connait que le libelle.
 */
export interface CorrectionCarte {
  libelle: string;
}

/**
 * Contexte de la carte (`CarteContexteOut`) : reponse de `GET /api/v1/carte/contexte` **et** de
 * chaque ecriture de la carte (creation, resynchronisation, correction), appliquee telle quelle.
 */
export interface ContexteCarte {
  /** `null` : la transaction n'est associee a aucune etude ETIC Docs (HUB-06). */
  etude: EtudeCarte | null;
  /**
   * Fraicheur du JSON d'etude (MET-08), affichee par l'en-tete (HUB-04). `null` : l'etude n'a
   * pas encore de JSON, ou il n'y a pas d'etude — la carte affiche « jamais synchronise ».
   */
  fraicheur: Fraicheur | null;
  /**
   * Intervenants de la section « Gestion intervenants » (HUB-03), **JEH et documents compris**.
   * Vide sans etude, et tant que ni le JSON ni aucun document ne designe d'intervenant.
   */
  intervenants: IntervenantCarte[];
  /**
   * Lien profond vers l'etude dans l'admin (HUB-05), construit par le serveur depuis
   * `ADMIN_BASE_URL` : la carte ne connait pas le domaine de l'admin. Servi aux seuls comptes
   * `eticdocs.manage` (AUTH-08) ; `null` sinon, et sans etude.
   */
  lien_admin: string | null;
  /**
   * Droits du compte ETIC Members associe (AUTH-06). Sert UNIQUEMENT a masquer les actions
   * d'ecriture : le serveur fait autorite (ARCHITECTURE.md §5.1).
   */
  permissions: string[];
  /**
   * Incoherences ouvertes (§5.1.1). Liste non vide => bandeau d'erreur et actions d'ecriture
   * desactivees ; la consultation reste possible.
   */
  incoherences: Incoherence[];
  /**
   * Correction proposee pour lever les incoherences depuis la carte, servie aux seuls comptes
   * `eticdocs.write`. `null` => aucune.
   */
  correction: CorrectionCarte | null;
  /**
   * Documents deja repartis par section (HUB-01, HUB-02), embarques pour que l'ouverture de la
   * carte tienne en UN aller-retour. Listes vides sans etude.
   */
  documents: DocumentsCarte;
}

/** Statut de document (DATA-03, valeurs stockees en ASCII sans accent). */
export type StatutDocument = 'brouillon' | 'envoye' | 'signe';

/** Document reference dans ETIC Docs (`DocumentCarteOut` ; INT-04 : le fichier vit sur le Drive). */
export interface DocumentCarte {
  id: number;
  nom_fichier: string;
  /** Code du type : CE, CC, BC, FA, FI, FS… (MET-04). */
  type_code: string;
  /** Lu pour la couleur de l'etiquette ; le texte affiche est `statut_libelle`. */
  statut: StatutDocument;
  statut_libelle: string;
  /** Lien d'ouverture Drive (INT-04), deduit par le serveur de l'identifiant du fichier. */
  lien_drive: string;
}

/**
 * Documents d'**etude** (`CarteDocumentsOut`), champ `documents` du contexte.
 *
 * **La repartition par famille est faite par le serveur**, a partir du referentiel des types
 * (DATABASE.md §4.3) : la carte n'applique aucune heuristique sur le nom de fichier. Section
 * « Documents d'etude » = `commerciaux` + `contractuels` + `autres` (HUB-01) ;
 * « Gestion tresorerie » = `tresorerie` (HUB-02).
 *
 * Les documents intervenants (RM, ARM) n'y sont pas : ils s'affichent sous leur intervenant
 * (`ContexteCarte.intervenants`, HUB-03), mais comptent dans `total`.
 */
export interface DocumentsCarte {
  commerciaux: DocumentCarte[];
  contractuels: DocumentCarte[];
  tresorerie: DocumentCarte[];
  autres: DocumentCarte[];
  /** Nombre de documents references pour l'etude, avant la limite d'affichage. */
  total: number;
  /**
   * `true` : les listes ne portent que les documents les plus recents, pas les `total`. La carte
   * le signale et renvoie vers l'admin plutot que de presenter une liste coupee comme complete.
   */
  tronque: boolean;
}
