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

// --------------------------------------------------------------------------------------------
// Analyse du phasage technique (HUB-07, §5.6) — `GET /carte/phasage` et ses cinq actions.
// --------------------------------------------------------------------------------------------

/**
 * États d'une analyse (PHA-03). Ce sont des **codes machine** : le texte affiché est toujours
 * `etat_libelle`, rédigé par le serveur. Ces constantes ne servent qu'à brancher l'écran —
 * quelle issue proposer, quand interroger de nouveau, quand un aperçu existe.
 *
 * `etat` est servi en `string` sans énumération dans l'OpenAPI : le déclarer en union de
 * littéraux ici mentirait sur le contrat, et un état ajouté côté backend ne compilerait plus
 * alors qu'il s'afficherait très bien avec son libellé.
 */
export const ETAT_ANALYSE_EN_COURS = 'en_cours';
export const ETAT_ANALYSE_INCOMPLETE = 'incomplete';
export const ETAT_ANALYSE_EN_ATTENTE = 'en_attente';
export const ETAT_ANALYSE_PRETE = 'prete';
export const ETAT_ANALYSE_APPLIQUEE = 'appliquee';
export const ETAT_ANALYSE_ABANDONNEE = 'abandonnee';
export const ETAT_ANALYSE_ECHOUEE = 'echouee';

/**
 * États dans lesquels l'analyse est **ouverte** : l'étude n'en accepte pas d'autre tant que
 * celle-ci n'est pas fermée (PHA-03). Les trois autres sont terminaux.
 */
export const ETATS_ANALYSE_OUVERTS: readonly string[] = [
  ETAT_ANALYSE_EN_COURS,
  ETAT_ANALYSE_INCOMPLETE,
  ETAT_ANALYSE_EN_ATTENTE,
  ETAT_ANALYSE_PRETE,
];

/**
 * Codes d'écart entre un résultat et la transaction (PHA-04). Comme les états, ce sont des
 * codes machine : le texte affiché est `ecart_libelle`. La carte les lit pour savoir **comment
 * mettre en forme** les deux valeurs comparées — des noms, un nombre de JEH, un montant.
 */
export const ECART_INTERVENANT_INTROUVABLE = 'intervenant_introuvable';
export const ECART_INTERVENANT_AMBIGU = 'intervenant_ambigu';
export const ECART_PRIX_TOTAL = 'prix_total';

/**
 * Code d'`AnalysePhasage.erreur` signalant que la confrontation à HubSpot **n'a pas pu avoir
 * lieu** : l'analyse reste `en_attente` avec une liste d'écarts vide. Ce n'est surtout pas
 * « aucun écart » — l'écran doit le dire, sinon l'utilisateur appliquerait un résultat que
 * personne n'a contrôlé.
 *
 * Ce code vit dans le résultat de l'analyse, pas dans l'enveloppe d'erreur de l'API : il n'a
 * donc rien à faire parmi les `CODE_…` ci-dessus, et n'a pas d'écran d'erreur.
 */
export const ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE = 'hubspot_indisponible';

/** Longueur maximale du contexte complémentaire (PHA-05) ; au-delà, le serveur refuse (422). */
export const TAILLE_MAX_CONTEXTE = 1000;

/**
 * Un champ que le document ne dit pas (`ManqueOut`, PHA-02). `champ` est un **chemin pointé**
 * dans le résultat, index compris (`phases[0].intervenants[2].nb_jeh`) : il n'est jamais affiché
 * tel quel, `phasage.ts` le traduit en langage métier. `raison` est rédigée par le serveur.
 */
export interface ManquePhasage {
  champ: string;
  raison: string;
}

/**
 * Un écart entre le résultat et la transaction (`EcartOut`, PHA-04). `valeurs` porte les deux
 * côtés de la comparaison sous les clés `etic_docs` et `hubspot`, comme les incohérences ;
 * leur forme dépend de l'écart (liste de noms, nombre de JEH, montant), d'où le `Record`.
 */
export interface EcartPhasage {
  ecart: string;
  ecart_libelle: string;
  valeurs?: Record<string, unknown>;
}

/** Ce qui empêche l'analyse d'avancer (`ErreurAnalyseOut`) : message déjà rédigé (NFR-06). */
export interface ErreurAnalyse {
  code: string;
  message: string;
}

/** Un contexte complémentaire déjà pris en compte (`ContexteOut`, PHA-05) : relu, pas ressaisi. */
export interface ContextePhasage {
  texte: string;
  /** `null` pour un contexte écrit avant que la date ne soit consignée. */
  ajoute_le?: string | null;
}

/**
 * Un intervenant rapproché dans l'aperçu (`IntervenantApercuOut`) : l'identifiant retenu et le
 * nom **que le document écrit**. C'est ce couple qui permet de vérifier le rapprochement avant
 * de confirmer ; le nom n'est jamais persisté (MET-18, NFR-05).
 */
export interface IntervenantApercu {
  hubspot_contact_id: string;
  nom_document: string;
}

/** Synthèse de l'étude telle que l'aperçu l'écrirait (`SyntheseCarteOut`, §5.4.1). */
export interface SyntheseApercu {
  description: string | null;
  objectifs: string | null;
  limites: string | null;
}

/**
 * Répartition des JEH d'une phase (`IntervenantPhaseCarteOut`) : un contact, ses JEH sur cette
 * phase — pas son total, qui est dans `TotauxApercu`.
 */
export interface IntervenantPhaseApercu {
  hubspot_contact_id: string;
  nb_jeh: number;
}

/** Une phase de l'aperçu (`PhaseCarteOut`) ; `prix_phase` est calculé par le serveur (MET-06). */
export interface PhaseApercu {
  numero: number;
  titre: string;
  description: string | null;
  nb_jeh: number;
  prix_jeh: number;
  prix_phase: number;
  date_debut: string | null;
  date_fin: string | null;
  /** Vide si le document ne nomme personne sur cette phase. */
  intervenants: IntervenantPhaseApercu[];
}

/**
 * Un livrable — et, à champs identiques, un **élément à fournir par le client**
 * (`LivrableCarteOut` sert les deux listes). Le JSON d'étude les nomme séparément parce que
 * leurs sémantiques s'opposent ; la carte les affiche sous deux titres distincts, avec la même
 * mise en forme.
 */
export interface LivrableApercu {
  nom: string;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  format: string | null;
}

/** JEH d'un intervenant, toutes phases confondues (`JehIntervenantCarteOut`, MET-06). */
export interface JehIntervenantApercu {
  hubspot_contact_id: string;
  nb_jeh: number;
}

/**
 * Totaux **calculés** de l'aperçu (`TotauxCarteOut`, MET-06) : aucune valeur du document n'y
 * survit.
 */
export interface TotauxApercu {
  prix_total: number;
  nb_jeh_total: number;
  jeh_par_intervenant: JehIntervenantApercu[];
}

/**
 * Aperçu d'une analyse `prete` (`ApercuCarteOut`, PHA-06) : ce qui serait écrit, et pour qui.
 *
 * **Les blocs de provenance phasage, et eux seuls** — ceux que la confirmation remplace, plus
 * les totaux qu'elle recalcule. Les autres blocs du JSON d'étude (`etude`, `transaction`,
 * `dates`, `personnes`, `phasage`, `sync`) ne changent pas et ne sont pas servis à la carte :
 * `hubspot.fetch` plafonne à 1 Mo par requête (§4.5), et l'aperçu d'un gros phasage n'a aucune
 * raison d'y transporter des blocs que personne ne regarde. L'admin, lui, reçoit le payload
 * entier (`ApercuOut.json_etude`) : son écran l'affiche entier.
 */
export interface ApercuPhasage {
  synthese: SyntheseApercu;
  phases: PhaseApercu[];
  livrables: LivrableApercu[];
  elements_client: LivrableApercu[];
  totaux: TotauxApercu;
  /** Le rapprochement : un nom lu dans le document, un contact HubSpot. */
  intervenants: IntervenantApercu[];
}

/**
 * État d'une analyse de phasage (`AnalyseCarteOut`, PHA-03) : forme rendue par **toutes** les
 * routes de phasage de la carte, suivi comme actions. Un écran qui sait l'afficher après un dépôt sait l'afficher
 * après une revérification.
 */
export interface AnalysePhasage {
  id: number;
  /** Étude ETIC Docs concernée : jamais affiché, journalisé pour recouper avec les logs serveur. */
  etude_id: number;
  /** Code de l'état (voir les constantes `ETAT_ANALYSE_…`) ; le texte affiché est `etat_libelle`. */
  etat: string;
  etat_libelle: string;
  /** Nom du PDF analysé, tel qu'il a été déposé. */
  fichier: string;
  manques?: ManquePhasage[];
  /** Vide hors de l'état `en_attente` — et vide **aussi** quand le contrôle n'a pas pu avoir lieu. */
  ecarts?: EcartPhasage[];
  erreur?: ErreurAnalyse | null;
  contextes?: ContextePhasage[];
  /** Modèle du dernier appel au fournisseur d'IA (PHA-07) ; `null` avant tout appel. */
  modele?: string | null;
  nb_appels_ia?: number;
  applique_le?: string | null;
  created_at: string;
  updated_at: string;
  /** Renseigné **uniquement** dans l'état `prete` : ailleurs, il n'y a rien à appliquer. */
  apercu?: ApercuPhasage | null;
}

/**
 * Ce que l'étude a comme phasage (`EtatPhasageCarteOut`, HUB-07). `analyse: null` n'est pas une
 * erreur : c'est le cas de départ d'une étude qui n'a jamais reçu de phasage.
 */
export interface EtatPhasage {
  analyse?: AnalysePhasage | null;
  /** Faux pour une convention cadre : elle n'a pas de phases, donc pas de phasage (§5.6). */
  phasage_attendu?: boolean;
  /** Vrai si un dépôt ouvrirait une nouvelle analyse sans en abandonner une autre. */
  depot_possible?: boolean;
}

/**
 * Lien de dépôt du phasage (`LienDepotOut`, AUTH-09) : **usage unique**, courte durée. Le PDF
 * ne passe pas par la carte (`hubspot.fetch` plafonne à 1 Mo, §4.5) mais par cette page.
 */
export interface LienDepot {
  url: string;
  expire_le: string;
}
