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

/**
 * `details.raison` d'un refus `conflict` : l'action est refusee parce que l'etude est
 * incoherente avec sa transaction (MET-10). La carte relit alors son contexte pour afficher le
 * bandeau d'incoherence. Confronte au backend par `tests/test_contrat_carte.py`.
 */
export const RAISON_ETUDE_INCOHERENTE = 'etude_incoherente';

/** Enveloppe d'erreur unique du backend (ARCHITECTURE.md §3.3). */
export interface EnveloppeErreur {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown> | null;
  };
}

/**
 * Fraicheur du JSON d'etude (`FraicheurCarteOut`, MET-08), affichee par HUB-04 : la date de la
 * derniere synchronisation HubSpot.
 */
export interface Fraicheur {
  sync_at: string;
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
  hubspot_contact_id: string;
  /**
   * « Prenom Nom », lu dans HubSpot par le serveur au moment de servir la carte, jamais stocke
   * par ETIC Docs (MET-18). `null` si HubSpot n'a pas repondu a temps ou si le contact n'a ni
   * prenom ni nom : la carte designe alors l'intervenant par son identifiant (`nomIntervenant`).
   */
  nom: string | null;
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
 * (`comparaison`, ETIC Docs / HubSpot, seulement ce qui se compare) et `message` (ce qui n'a
 * qu'un cote, puis quoi faire) sont rediges par le serveur — ETIC Docs ne renumerote jamais de
 * lui-meme.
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
   * jamais ete synchronisee, ou il n'y a pas d'etude — la carte affiche « Jamais synchronisee ».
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
  /**
   * Types de documents que la carte peut proposer de generer : **non archives et dotes d'un template**
   * (GEN-03, HUB-08, HUB-09). Servis avec le contexte parce qu'un utilisateur `eticdocs.write`
   * n'a pas acces au referentiel des types (reserve a `eticdocs.manage`, ADM-03) — et pour que le
   * menu s'ouvre sans second aller-retour relaye par HubSpot. Vide sans etude.
   */
  types_generables: TypeGenerable[];
}

/** Statut de document (DATA-03, valeurs stockees en ASCII sans accent). */
export type StatutDocument = 'brouillon' | 'envoye' | 'signe';

/**
 * Ce qui a fait entrer le fichier dans ETIC Docs (GEN-03, ADM-02). Seul un document `genere`
 * s'exporte en PDF (GEN-05) : c'est ce champ qui decide de l'action « Exporter en PDF » (HUB-10).
 */
export type OrigineDocument = 'importe' | 'genere';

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
  /**
   * Lien d'ouverture du **PDF exporte** (GEN-05, HUB-10), deduit comme `lien_drive` ; `null` tant
   * qu'aucun export n'a ete demande. GEN-05 veut que la carte propose l'ouverture des deux
   * fichiers : les deux liens arrivent donc ensemble.
   */
  lien_pdf: string | null;
  /** `genere` : ETIC Docs a produit le fichier, il peut donc etre exporte en PDF (HUB-10). */
  origine: OrigineDocument;
  /**
   * Document d'origine que ce document complete s'il est un avenant (§5.3, §15.14) ; `null`
   * sinon. Le parent est un document de la meme etude.
   */
  document_parent_id: number | null;
  /**
   * Rang de l'avenant parmi ceux de son document d'origine (1 pour AV1, 2 pour AV2), celui de son
   * nom de fichier ; `null` hors avenant, ou pour un avenant sans document d'origine.
   */
  rang_avenant: number | null;
  /**
   * Types d'avenant que ce document peut recevoir par import (signe, pas un avenant, type lie non
   * archive). Servi avec le schema commun a l'admin ; la carte n'importe pas.
   */
  types_avenant_acceptes: TypeAvenant[];
  /**
   * Types d'avenant generables sur ce document — « + → Faire un avenant » : vide s'il n'est pas
   * signe, s'il est lui-meme un avenant, ou si aucun type d'avenant ne complete son type. La
   * generation se demande avec `type_document_id` = `id` et `document_parent_id` = ce document.
   */
  types_avenant_possibles: TypeAvenant[];
}

/** Un type d'avenant qu'un document signe peut recevoir (`TypeAvenantOut`, §15.14). */
export interface TypeAvenant {
  id: number;
  /** Code du type : `AV`, `ARM`… */
  code: string;
  libelle: string;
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
// Generation des documents (HUB-08 a HUB-10, §5.5) — la simulation, la generation et l'export
// PDF ; puis la fenetre « Retribution » (GEN-08), qui regle le taux que le RM imprime.
// --------------------------------------------------------------------------------------------

/**
 * Familles du referentiel des types (§5.3). Ce sont des **codes machine** : le texte affiche est
 * `famille_libelle`, redige par le serveur. La carte ne les lit que pour savoir **quelle section
 * propose quel type** — « Documents d'etude » (HUB-08) ou « Gestion intervenants » (HUB-09).
 *
 * `famille` est servi en `string` sans enumeration : le declarer en union de litteraux mentirait
 * sur le contrat, et une famille ajoutee cote backend ne compilerait plus alors qu'elle
 * s'afficherait tres bien avec son libelle.
 */
export const FAMILLE_COMMERCIAL = 'commercial';
export const FAMILLE_CONTRACTUEL = 'contractuel';
export const FAMILLE_INTERVENANT = 'intervenant';

/**
 * Familles proposees par « Documents d'etude » (HUB-08) : une **liste blanche**. Les familles
 * `tresorerie` (factures Pennylane, §6.5) et `autre` (fichiers importes) n'y
 * figurent pas — un type de ces familles ne se genere depuis aucune section, meme s'il porte un
 * template.
 */
export const FAMILLES_DOCUMENT_ETUDE: readonly string[] = [
  FAMILLE_COMMERCIAL,
  FAMILLE_CONTRACTUEL,
];

/**
 * Un type de document generable (`TypeGenerableOut`, GEN-03) : non archive et dote d'un template. Servi
 * avec le contexte de la carte ; sa `famille` dit quelle section le propose.
 */
export interface TypeGenerable {
  id: number;
  /** Code du type : `PC`, `CE`, `AV`, `RM`… (MET-04). */
  code: string;
  libelle: string;
  /** Code de la famille (voir les constantes `FAMILLE_…`). */
  famille: string;
  /** Ce que ses documents designent en plus de l'etude : `etude`, `intervenant` ou `livrable`. */
  cible: string;
}

/**
 * Une donnee qu'une balise attendait et que le contexte ne porte pas (`DonneeManquanteOut`,
 * GEN-04). **Tout est deja redige par le serveur** : `libelle` nomme la donnee, `origine_libelle`
 * sa provenance, `message` dit ou la corriger. La carte les affiche, elle n'en reformule rien.
 */
export interface DonneeManquante {
  /** Cle de la balise (`{{cle}}`) : identifiant stable de la ligne. */
  cle: string;
  /**
   * Chemin configure pour la balise dans le referentiel des types ; `null` quand elle n'en a pas
   * — le `message` dit alors qu'il reste a la configurer.
   */
  source: string | null;
  libelle: string;
  /** Code de la provenance ; le texte affiche est `origine_libelle`. */
  origine: string;
  origine_libelle: string;
  /** Phrase d'action, redigee par le serveur : ou corriger cette donnee. */
  message: string;
}

/** Issue d'une regeneration (`IssueRegeneration`, GEN-06). */
export type IssueRegeneration = 'remplacement' | 'confirmation';

/** Le document deja present qu'une regeneration remplacerait ou doublerait (`DocumentConcerneOut`). */
export interface DocumentConcerne {
  id: number;
  nom_fichier: string;
  statut: StatutDocument;
  statut_libelle: string;
  lien_drive: string;
}

/**
 * Ce que la generation ferait d'un document de meme type deja present (`RegenerationOut`,
 * GEN-06). Pour un document intervenant, « meme type » vaut a intervenant egal.
 */
export interface Regeneration {
  /* Nom du champ servi par l'API : la regle « pas de DOM » du SDK ne vise pas une propriete. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: DocumentConcerne;
  /** `remplacement` : le brouillon cede sa place. `confirmation` : un second document sera cree. */
  issue: IssueRegeneration;
  /** Vrai pour un document `envoye` ou `signe` : la generation exige `confirmation`. */
  confirmation_requise: boolean;
  /**
   * Type d'avenant suggere (GEN-06) : le premier des `types_avenant_possibles` du document — `AV`
   * pour une CE, `ARM` pour un RM. `null` si le document n'est pas signe ou n'en recoit aucun.
   */
  avenant: TypeAvenant | null;
  /** Phrase deja redigee : ce qui va arriver, et la suggestion d'avenant s'il y en a une. */
  message: string;
}

/**
 * Le taux d'un intervenant dans la fenetre de retribution (`TauxRetributionOut`, GEN-08).
 * `taux_pourcent` est un **entier** : la fenetre se regle par pas de 1 % (CHA-02).
 */
export interface TauxRetribution {
  hubspot_contact_id: string;
  /** `null` tant qu'aucun taux n'a ete confirme pour cet intervenant. */
  taux_pourcent: number | null;
  /** Total de ses JEH sur l'etude (MET-06) : ce que le taux retribue. `null` si aucune phase ne le cite. */
  nb_jeh: number | null;
  /** Vrai si le taux **enregistre** sort de l'intervalle usuel : la carte avertit, sans bloquer. */
  inhabituel: boolean;
}

/**
 * La fenetre « Retribution », pre-remplie (`FenetreRetributionOut`, GEN-08) : un controle par
 * intervenant de l'etude, servie a l'ouverture (`/retribution/lecture`) et en reponse a la
 * confirmation (`/retribution`).
 *
 * **Les seuils et le message viennent du serveur** : la carte n'en ecrit aucun en dur, et le jour
 * ou ils changent, ils changent en un seul endroit.
 */
export interface FenetreRetribution {
  etude_id: number;
  taux: TauxRetribution[];
  /** Pas de reglage du controle, en points de pourcentage. */
  pas_pourcent: number;
  seuil_usuel_min_pourcent: number;
  seuil_usuel_max_pourcent: number;
  /** Phrase de l'avertissement de GEN-08, a afficher pour chaque taux inhabituel. */
  message_inhabituel: string;
}

// --------------------------------------------------------------------------------------------
// Frais de l'etude (§5.4.4) — `POST /carte/frais/lecture` et `POST /carte/frais`.
// --------------------------------------------------------------------------------------------

/**
 * Un frais de l'etude (`LigneFraisOut`). Sa part du prix total signe n'est pas servie : la fenetre
 * la recalcule a chaque saisie (`hooks/useFrais.ts::apercuFrais`).
 */
export interface LigneFrais {
  /** Montant en euros, `null` tant que le prix de l'etude n'est pas connu. */
  montant: number | null;
  /** Pourcentage par defaut regle dans les Parametres de l'admin. */
  pourcentage_defaut: number;
}

/** Frais de l'etude (`FraisOut`), tels qu'enregistres apres resynchronisation (MET-10). */
export interface FraisEtude {
  /** Prix de l'etude sans les frais : base du calcul d'un pourcentage. */
  prix_sans_frais: number | null;
  frais_gestion: LigneFrais;
  eco_participation: LigneFrais;
}

/**
 * Ce que la generation produirait, **sans rien creer** (`ApercuGenerationOut`, GEN-04, GEN-06).
 * C'est le seul aller-retour d'avant-clic : la carte y lit ce qui manque et ce qui serait
 * remplace. Un taux de retribution manquant y est une donnee manquante (GEN-08).
 */
export interface ApercuGeneration {
  etude_id: number;
  /** Type simule : c'est **lui** que la generation renvoie au serveur, jamais l'etat de l'ecran. */
  type_document_id: number;
  type_code: string;
  type_libelle: string;
  famille: string;
  famille_libelle: string;
  /** Intervenant du document (MET-16) ; `null` pour un document d'etude. */
  hubspot_contact_id: string | null;
  /** Nom sous lequel le fichier sera depose sur le Drive (INT-03) : aucun nom de personne. */
  nom_fichier: string;
  /** Vrai si rien ne manque : la generation aboutirait (une confirmation pouvant rester due). */
  generation_possible: boolean;
  donnees_manquantes: DonneeManquante[];
  /** `null` si l'etude n'a pas encore de document de ce type (et de cet intervenant). */
  regeneration: Regeneration | null;
  /**
   * Sources externes qui n'ont pas repondu, hors HubSpot — son indisponibilite refuse l'action
   * (MET-10). **Codes machine** : ils vont au `logger`, jamais a l'ecran.
   */
  sources_indisponibles: string[];
}

// --------------------------------------------------------------------------------------------
// Analyse du phasage technique (HUB-07, §5.6) — `GET /carte/phasage` et ses six actions.
// --------------------------------------------------------------------------------------------

/**
 * États d'une analyse (PHA-03), servis en énumération fermée (`EtatAnalyse` du backend). Ce sont
 * des **codes machine** : le texte affiché est toujours `etat_libelle`, rédigé par le serveur.
 * Les constantes ne servent qu'à brancher l'écran — quelle issue proposer, quand interroger de
 * nouveau, quand un aperçu existe.
 */
export type EtatAnalyse =
  | 'en_cours'
  | 'incomplete'
  | 'en_attente'
  | 'prete'
  | 'appliquee'
  | 'abandonnee'
  | 'echouee';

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
export const ETATS_ANALYSE_OUVERTS: readonly EtatAnalyse[] = [
  ETAT_ANALYSE_EN_COURS,
  ETAT_ANALYSE_INCOMPLETE,
  ETAT_ANALYSE_EN_ATTENTE,
  ETAT_ANALYSE_PRETE,
];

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
 * dans le résultat (`phases[0].intervenants[2].nb_jeh`), jamais affiché : il sert de clé.
 * `champ_libelle` et `raison` sont rédigés par le serveur.
 */
export interface ManquePhasage {
  champ: string;
  champ_libelle: string;
  raison: string;
}

/** Issue qui lève l'attente d'une analyse (`IssueAnalyse`, PHA-05). */
export type IssueAnalyse = 'repartir' | 'reverifier' | 'completer';

/**
 * Un écart entre le résultat et la transaction (`EcartOut`, PHA-04), rédigé par le serveur.
 * `comparaison` n'a de ligne que pour un écart qui oppose deux valeurs (totaux) : `etic_docs`,
 * ce que dit le phasage ; `hubspot`, ce que dit la transaction. `consigne` dit quoi faire.
 * `ecart` est un code machine, qui ne sert que de clé.
 */
export interface EcartPhasage {
  ecart: string;
  ecart_libelle: string;
  comparaison: LigneComparaison[];
  consigne: string;
}

/** Ce qui empêche l'analyse d'avancer (`ErreurAnalyseOut`) : message déjà rédigé (NFR-06). */
export interface ErreurAnalyse {
  code: string;
  message: string;
}

/** Un contexte complémentaire déjà pris en compte (`ContexteOut`, PHA-05) : relu, pas ressaisi. */
export interface ContextePhasage {
  texte: string;
  ajoute_le: string;
}

/**
 * Les JEH d'un intervenant sur une phase (`IntervenantPhase`) : proposés à la saisie de la
 * répartition, et renvoyés tels quels par `repartirPhasage`.
 */
export interface JehIntervenant {
  hubspot_contact_id: string;
  nb_jeh: number;
}

/** Une phase à répartir (`PhaseRepartitionOut`) : ce que la saisie montre. */
export interface PhaseRepartition {
  numero: number;
  titre: string;
  nb_jeh: number;
  /**
   * Pré-remplissage, une valeur par intervenant de `RepartitionPhasage.intervenants`, dans le
   * même ordre : saisie précédente, à défaut répartition établie au contrôle, sinon 0.
   */
  intervenants: JehIntervenant[];
}

/**
 * De quoi saisir la répartition des JEH entre les intervenants (`RepartitionOut`, PHA-05). Servie
 * pour une analyse ouverte dont la transaction a **plusieurs** contacts « Intervenant.e » ; seul,
 * un intervenant réalise tous les JEH sans saisie.
 */
export interface RepartitionPhasage {
  /** Contacts « Intervenant.e » de la transaction au dernier contrôle, nommés via HubSpot. */
  intervenants: string[];
  /** Les phases du résultat, dans leur ordre : celui du corps de `repartirPhasage`. */
  phases: PhaseRepartition[];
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
  /** Semaines de la phase, comptées depuis la signature (MET-06). */
  semaine_debut: number | null;
  semaine_fin: number | null;
  /** Calculées depuis la signature : `null` tant que l'étude n'est pas signée. */
  date_debut: string | null;
  date_fin: string | null;
  /** Vide tant que les JEH de la phase ne sont pas répartis. */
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
  etat: EtatAnalyse;
  etat_libelle: string;
  /** Nom du PDF analysé, tel qu'il a été déposé. */
  fichier: string;
  /**
   * Lien d'ouverture Drive du PDF (INT-04). Le phasage n'est pas un document d'étude : c'est le
   * seul accès au fichier depuis la carte. `null` si le fichier n'est plus connu.
   */
  lien_drive: string | null;
  manques: ManquePhasage[];
  /** Vide hors de l'état `en_attente` — et vide **aussi** quand le contrôle n'a pas pu avoir lieu. */
  ecarts: EcartPhasage[];
  /**
   * Issues qui lèvent l'attente, la principale d'abord : celle que la carte met en avant. Vide
   * hors des états `incomplete` et `en_attente`.
   */
  issues: IssueAnalyse[];
  erreur: ErreurAnalyse | null;
  contextes: ContextePhasage[];
  /**
   * Saisie de la répartition des JEH (PHA-05) : non nulle seulement pour une analyse ouverte
   * dont la transaction a plusieurs intervenants.
   */
  repartition: RepartitionPhasage | null;
  applique_le: string | null;
  created_at: string;
  updated_at: string;
  /** Renseigné **uniquement** dans l'état `prete` : ailleurs, il n'y a rien à appliquer. */
  apercu: ApercuPhasage | null;
}

/**
 * Ce que l'étude a comme phasage (`EtatPhasageCarteOut`, HUB-07). `analyse: null` n'est pas une
 * erreur : c'est le cas de départ d'une étude qui n'a jamais reçu de phasage.
 */
export interface EtatPhasage {
  analyse: AnalysePhasage | null;
  /** Faux pour une convention cadre : elle n'a pas de phases, donc pas de phasage (§5.6). */
  phasage_attendu: boolean;
  /** Vrai si un dépôt ouvrirait une nouvelle analyse sans en abandonner une autre. */
  depot_possible: boolean;
}

/**
 * Lien de dépôt du phasage (`LienDepotOut`, AUTH-09) : **usage unique**, courte durée. Le PDF
 * ne passe pas par la carte (`hubspot.fetch` plafonne à 1 Mo, §4.5) mais par cette page, ouverte
 * dans une fenêtre HubSpot.
 */
export interface LienDepot {
  url: string;
}
