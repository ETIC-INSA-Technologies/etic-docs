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
/**
 * `details.raison` des refus de la generation (`services/generation/ecriture.py`) : des donnees
 * manquent (GEN-04, la liste est dans `details.donnees_manquantes`), le brouillon a remplacer a
 * change, une generation concurrente du meme document, un autre avenant (§15.14) ou un autre
 * numero d'intervenant a ete genere entre-temps. Les quatre dernieres disent que l'apercu est
 * perime (`client.refusARevoir`).
 */
export const RAISON_DONNEES_MANQUANTES = 'donnees_manquantes';
export const RAISON_BROUILLON_MODIFIE = 'brouillon_modifie';
export const RAISON_BROUILLON_CONCURRENT = 'brouillon_concurrent';
export const RAISON_AVENANT_CONCURRENT = 'avenant_concurrent';
export const RAISON_NUMERO_INTERVENANT_CONCURRENT =
  'numero_intervenant_concurrent';
/**
 * `details.raison` du refus d'une correction de la fenetre de generation (GEN-17) dont la
 * repartition, a plusieurs intervenants, en omet un de la transaction relue — ajoute dans
 * HubSpot pendant que la fenetre etait ouverte — : rien n'est ecrit, ecart
 * `ECART_REPARTITION_A_SAISIR`. La correction relance alors l'apercu, et l'editeur ajoute
 * l'intervenant sans perdre la saisie (`client.refusRepartitionASaisir`). Celle de la
 * correction d'un apercu d'analyse (`core/errors.py`).
 */
export const RAISON_CORRECTION_INCOHERENTE = 'correction_incoherente';
/**
 * `details.ecarts[]` du refus `correction_incoherente` de la fenetre de generation : la
 * repartition est a reprendre (`core/constants.py`).
 */
export const ECART_REPARTITION_A_SAISIR = 'repartition_a_saisir';
/**
 * `details.errors[].type` du refus d'une regeneration non confirmee (GEN-06) : le document est
 * passe a « envoye » ou « signe » depuis l'apercu. Confronte au backend comme les raisons.
 */
export const TYPE_CONFIRMATION_REQUISE = 'confirmation_requise';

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

/** Validite d'un intervenant (`backend/app/core/constants.py::ValiditeIntervenant`). */
export type ValiditeIntervenant = 'valide' | 'alumni' | 'invalide';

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
   * Validite tiree du type de contact HubSpot, lu avec le nom : `invalide` pour toute valeur
   * autre que valide ou alumni. `null` si HubSpot n'a pas repondu a temps : rien ne s'affiche.
   */
  validite: ValiditeIntervenant | null;
  /** Libelle de la validite, redige par le serveur ; `null` avec elle. */
  validite_libelle: string | null;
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
 * Une ligne de la section « Livrables » (`LivrableSectionCarteOut`, MET-20), **deja assemblee
 * par le serveur** : un livrable du JSON d'etude et ses documents de livrable (le PVFR).
 *
 * `numero` et `nom` sont `null` pour un livrable que des documents designent encore mais que le
 * JSON ne porte plus : la ligne garde ses documents, sans action de generation.
 */
export interface LivrableCarte {
  /** Identifiant du livrable, envoye tel quel a la generation ; jamais affiche. */
  id: string;
  /** Numero L<n> : la position du livrable dans le JSON d'etude. */
  numero: number | null;
  nom: string | null;
  /** Documents de livrable qui le designent, les plus recents d'abord. */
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

/** Verification des montants impossible (§15.37) : `message`, qui nomme les valeurs absentes,
 * s'affiche tel quel. */
export interface VerificationMontants {
  message: string;
}

export interface Incoherence {
  id: number;
  nature_libelle: string;
  comparaison: LigneComparaison[];
  message: string;
  /**
   * Actions que l'incoherence refuse, calculees par le serveur (MET-10). Vide pour un livrable a
   * rattacher : signale, il ne retire aucun bouton. Un phasage incoherent n'y met ni le phasage
   * (c'est en le reprenant qu'on le corrige) ni l'apercu de la generation (sa correction le
   * repare, et son apercu dit pourquoi la generation est refusee, GEN-17).
   */
  actions_fermees: ActionMet10[];
  /**
   * Phasage incoherent qui se repare dans l'onglet Contenu — repartition des JEH, elements
   * rattaches a aucune phase (GEN-16) : le bandeau propose son bouton. `null` sinon.
   */
  reparation_contenu: ReparationContenu | null;
  /**
   * Une correction faite dans HubSpot ne la leve qu'a la synchronisation suivante : le bandeau
   * propose « Rafraichir la synchro » dans son alerte.
   */
  resynchronisable: boolean;
  /**
   * Contacts cites dans les phases sans etre associes a la transaction, nommes depuis HubSpot
   * a l'affichage ; `nom` nul si la lecture n'a pas abouti. Vide sinon.
   */
  contacts_a_associer: ContactCite[];
}

/** Un contact HubSpot cite par une incoherence (`ContactCiteOut`), et son nom lu a l'affichage. */
export interface ContactCite {
  hubspot_contact_id: string;
  nom: string | null;
}

/** Correction d'une incoherence dans l'onglet Contenu (`ReparationContenuOut`). */
export interface ReparationContenu {
  /** Libelle du bouton, redige par le serveur. */
  libelle: string;
  elements: ElementACorriger[];
  /**
   * Numeros des phases dont la repartition des JEH est a reprendre : l'editeur les ouvre « a
   * corriger », meme quand il ne voit pas l'ecart (un intervenant cite deux fois).
   */
  phases: number[];
}

/**
 * Ce que l'editeur ouvre (`ElementACorrigerOut`) : une liste, et le rang d'un element a partir
 * de 0 ; `null` : la liste entiere, ou chaque element a reprendre est signale.
 */
export interface ElementACorriger {
  type: 'phase' | 'livrable' | 'element_client';
  rang: number | null;
}

/**
 * Actions couvertes par MET-10 (`synchronisation_action.ACTIONS`). La carte n'en lit que trois
 * effets : une incoherence qui en ferme au moins une ferme ses ecritures ; `ACTION_APERCU` ferme
 * la fenetre de generation, `ACTION_PHASAGE` le phasage.
 */
export type ActionMet10 =
  | 'generation_document'
  | 'analyse_phasage'
  | 'retribution'
  | 'import_document'
  | 'frais_etude'
  | 'acompte_generation'
  | 'correction_generation'
  | 'apercu_generation'
  | 'type_client_generation'
  | 'synthese_cc_generation'
  | 'canal_slack';
/** Confrontees au backend par `tests/test_contrat_carte.py`. */
export const ACTION_APERCU = 'apercu_generation';
export const ACTION_PHASAGE = 'analyse_phasage';

/**
 * Correction proposee sous le bandeau d'incoherence (`CorrectionOut`, §5.1.1) : HubSpot est
 * juste, l'etude le suit. Le serveur redige le libelle du bouton, et `POST /carte/corriger`
 * recalcule puis applique la correction : la carte n'en connait que le libelle.
 */
export interface CorrectionCarte {
  libelle: string;
  /** Incoherences ouvertes qu'elle leve : le bouton va dans l'alerte de la premiere. */
  incoherences_levees: number[];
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
   * Section « Livrables » (MET-20) : une ligne par livrable du JSON d'etude, avec ses documents
   * de livrable. Vide sans etude, et tant que le JSON ne porte aucun livrable.
   */
  livrables: LivrableCarte[];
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
   * Incoherences ouvertes (§5.1.1). Une qui ferme au moins une action => bandeau d'erreur et
   * actions d'ecriture desactivees, sauf la generation si aucune ne ferme `ACTION_APERCU`, et le
   * phasage si aucune ne ferme `ACTION_PHASAGE` ; la consultation reste possible.
   */
  incoherences: Incoherence[];
  /**
   * Verification des montants impossible (§15.37) : ce que HubSpot ne renseigne pas et qu'un
   * controle des montants compare. Un avertissement, pas une incoherence : affiche pres du
   * bandeau, il ne desactive rien. `null` si rien ne manque, sans etude, et pour une CC.
   */
  verification_montants: VerificationMontants | null;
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
  /**
   * Vrai si le type de contrat attend un phasage technique (CE, BC — §5.6). Faux pour une
   * convention cadre et sans etude : l'onglet Analyse d'une CC suit le parcours reduit de son
   * analyse, et son onglet Contenu n'en montre que la synthese. `/carte/phasage` n'est lu qu'au
   * premier affichage de l'onglet Analyse.
   */
  phasage_attendu: boolean;
  /**
   * Vrai tant qu'aucune analyse (phasage, document commercial, convention cadre) n'a ete
   * appliquee a l'etude : la carte le signale et mene a l'onglet Analyse. Faux sans etude.
   */
  contexte_manquant: boolean;
  /**
   * L'app Slack est configuree : l'onglet Intervenants lit le lien du canal des intervenants et
   * propose « Canal Slack » (HUB-14).
   */
  canal_slack_disponible: boolean;
  /**
   * Faux pour le contexte lu en base seule (`chargerContexteEnBase`), affiche en attendant la
   * verification de coherence : incoherences deja connues, sans correction ni noms
   * d'intervenants, ecritures masquees (`drapeaux.ts`). Vrai pour tout autre contexte.
   */
  verifie: boolean;
  /**
   * Ce que la generation qui vient d'aboutir laisse a reprendre a la main (GEN-12) : une
   * diapositive dont le texte deborde de son cadre. Vide pour toute autre reponse.
   */
  avertissements: AvertissementGeneration[];
}

/**
 * Apercu des documents (`ResumeCarteOut`) : reponse de `GET /api/v1/carte/resume`, lue par la
 * carte de la barre laterale. Lu en base seule par le serveur : ni incoherence, ni intervenant.
 */
export interface ResumeCarte {
  /** `null` : la transaction n'est associee a aucune etude ETIC Docs (HUB-06). */
  etude: EtudeCarte | null;
  /**
   * Documents d'etude, d'intervenant et de livrable, a plat et plus recents d'abord ; ceux de
   * tresorerie n'y sont pas. Vide sans etude.
   */
  documents: DocumentResume[];
  /**
   * Lien Drive du PDF du phasage technique, celui de l'unique analyse de l'etude quel qu'en soit
   * l'etat ; `null` sans etude ou tant qu'aucun phasage n'a ete depose.
   */
  lien_phasage: string | null;
}

/**
 * Document tel que l'apercu le liste (`DocumentResumeOut`) : sa `designation` au lieu de son nom
 * et de son code, et de `DocumentCarte` seulement ce que l'apercu affiche.
 */
export interface DocumentResume {
  id: number;
  /**
   * Le document tel que son nom de fichier le designe, numero compris : `CE`, `RM2`, `PVFR L2`,
   * `CE AV1`, `RM2 RU`. Texte du lien de l'apercu, a la place du nom de fichier.
   */
  designation: string;
  statut: StatutDocument;
  statut_libelle: string;
  lien_drive: string;
  lien_pdf: string | null;
  document_parent_id: number | null;
  rang_avenant: number | null;
  /**
   * Nom du membre qui a importe ou genere le fichier, lu dans l'annuaire ETIC Members au moment
   * de servir l'apercu ; `null` sans auteur connu ou si l'annuaire n'a pas repondu : la carte
   * n'affiche alors rien.
   */
  cree_par_nom: string | null;
}

/** Un avertissement d'une generation aboutie : `message` s'affiche tel quel. */
export interface AvertissementGeneration {
  /** Code machine stable : `texte_deborde`. */
  code: string;
  message: string;
}

/** Statut de document (DATA-03, valeurs stockees en ASCII sans accent). */
export type StatutDocument = 'brouillon' | 'envoye' | 'signe';

/**
 * Action de signature qu'un document propose (`SignatureDocumentOut.actions`, SIG-04, SIG-08).
 * Le serveur tient compte de tout (droits, nature, statut, envoi ouvert, signature activee) : la
 * carte n'affiche que ce qu'elle y lit.
 */
export type ActionSignature = 'envoyer' | 'annuler' | 'relancer';

/** Statut d'un envoi en signature (`StatutDossierSignature`). */
export type StatutSignature =
  'brouillon' | 'envoye' | 'signe' | 'refuse' | 'expire' | 'annule';

/** Ou en est un signataire (`StatutSignataireSignature`). */
export type StatutSignataire =
  'en_attente' | 'envoye' | 'ouvert' | 'signe' | 'refuse';

/** Le president d'ETIC, puis la contrepartie : contact « Signataire » ou intervenant. */
export type RoleSignataire = 'president' | 'signataire' | 'intervenant';

/** Un signataire d'un envoi, dans l'ordre de signature (`SuiviSignataireOut`, SIG-09). */
export interface SuiviSignataire {
  ordre: number;
  role: RoleSignataire;
  /** « President », « Signataire », « Intervenant.e ». */
  role_libelle: string;
  statut: StatutSignataire;
  /** En minuscules, pour « President : signe ». */
  statut_libelle: string;
  /** Dernier changement de statut de ce signataire, quand le prestataire le donne. */
  horodatage: string | null;
}

/** Signature electronique d'un document (`SignatureDocumentOut`, SIG-09). */
export interface SignatureDocument {
  /** `null` tant que le document n'a jamais ete envoye ; `signataires` est alors vide. */
  statut: StatutSignature | null;
  statut_libelle: string | null;
  signataires: SuiviSignataire[];
  /** Motif d'un refus, d'une expiration ou d'une annulation, redige pour l'utilisateur (SIG-07). */
  motif_fin: string | null;
  /** Lien d'ouverture du PDF signe depose sur le Drive (SIG-06). */
  lien_pdf_signe: string | null;
  actions: ActionSignature[];
}

/**
 * Un signataire tel que l'envoi le retiendrait (`SignatairePrevuOut`, SIG-04) : nom et e-mail lus
 * a l'instant, jamais persistes (MET-18). `refus` dit ce qui empeche l'envoi, et quoi corriger.
 */
export interface SignatairePrevu {
  ordre: number;
  role: RoleSignataire;
  role_libelle: string;
  nom: string | null;
  email: string | null;
  refus: string | null;
}

/** Apercu d'un envoi en signature (`ApercuSignatureOut`, SIG-02) : ce que la confirmation montre. */
export interface ApercuSignature {
  document_id: number;
  signataires: SignatairePrevu[];
  /** Aucun signataire refuse : l'envoi peut partir. */
  envoyable: boolean;
}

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
  /** Le code tel qu'il s'affiche, calcule par le serveur : `CE AV` pour CEAV (§15.29). */
  type_code_affiche: string;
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
  /**
   * Signature electronique (SIG-09) : le dernier envoi, son suivi et les actions que le serveur
   * propose. `null` pour un document qui ne s'envoie pas en signature et n'a jamais ete envoye.
   */
  signature: SignatureDocument | null;
  /**
   * « Supprimer » dans le menu « … » (HUB-13, DATA-04) : ni signe, ni en cours de signature
   * electronique, ni avenant ou RM envoye — que seul l'admin supprime (§15.38). Montre
   * seulement avec `eticdocs.write`, comme les actions de signature.
   */
  supprimable: boolean;
}

/** Un type d'avenant qu'un document signe peut recevoir (`TypeAvenantOut`, §15.14). */
export interface TypeAvenant {
  id: number;
  /** Code du type : `CEAV`, `RMAV`… */
  code: string;
  /** Le code tel qu'il s'affiche : `CE AV`, `RM AV`… (§15.29). */
  code_affiche: string;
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
 * Cibles d'un type de document (MET-04 amendee) : ce que ses documents designent en plus de
 * l'etude. Ce sont des **codes machine**, et la carte ne les lit que pour savoir **quelle section
 * propose quel type** : « Documents d'etude » pour `etude` (HUB-08), la ligne de chaque intervenant
 * pour `intervenant` (HUB-09), la section des livrables pour `livrable` (MET-20). Le serveur decide
 * de la cible — par la nature du type, ou par sa famille pour un type libre ; la carte ne lit plus
 * la famille.
 *
 * `cible` est servie en `string` sans enumeration : une cible ajoutee cote backend ne doit pas
 * casser la compilation, son type n'est alors propose dans aucune section.
 */
export const CIBLE_ETUDE = 'etude';
export const CIBLE_INTERVENANT = 'intervenant';
export const CIBLE_LIVRABLE = 'livrable';

/**
 * Un type de document generable (`TypeGenerableOut`, GEN-03) : non archive et dote d'un template. Servi
 * avec le contexte de la carte ; sa `cible` dit quelle section le propose.
 */
export interface TypeGenerable {
  id: number;
  /** Code du type : `PC`, `CE`, `RM`… (MET-04). */
  code: string;
  /** Le code tel qu'il s'affiche (§15.29) : identique hors avenant. */
  code_affiche: string;
  libelle: string;
  /** Ce que ses documents designent en plus de l'etude (voir les constantes `CIBLE_…`). */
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
  /**
   * Code de la provenance (`ORIGINE_DONNEE_…`). `origine_libelle`, servi pour l'admin, n'est pas
   * affiche : le `message` dit deja ou corriger.
   */
  origine: string;
  origine_libelle: string;
  /** Phrase d'action, redigee par le serveur : ou corriger cette donnee. */
  message: string;
}

/** Provenance d'une donnee qui tient au taux de retribution, regle dans l'onglet Intervenants. */
export const ORIGINE_DONNEE_RETRIBUTION = 'retribution';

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
 * GEN-06). Pour un document intervenant, « meme type » vaut a intervenant egal. L'accord qu'exige
 * un document envoye ou signe est une demande de l'apercu (`DemandeConfirmation`).
 */
export interface Regeneration {
  /* Nom du champ servi par l'API : la regle « pas de DOM » du SDK ne vise pas une propriete. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: DocumentConcerne;
  /** `remplacement` : le brouillon cede sa place. `confirmation` : un second document sera cree. */
  issue: IssueRegeneration;
  /** Phrase deja redigee : ce qui va arriver, et la suggestion d'avenant s'il y en a une. */
  message: string;
}

/**
 * Demandes de la fenetre de generation (§5.7) : **le serveur decide** de ce que la fenetre
 * demande, d'apres la nature, la cible et les balises du type, et les sert dans l'ordre ou les
 * poser. La carte rend chaque demande selon sa `sorte` (`components/generation/Demandes.tsx`),
 * sans rien decider.
 *
 * Une designation (intervenant, livrable) se repond dans le corps de l'apercu et de la generation ;
 * la confirmation par `confirmation`.
 */
export type DemandeGeneration =
  | DemandeIntervenant
  | DemandeLivrable
  | DemandeTypeClient
  | DemandeSyntheseCc
  | DemandeAcompte
  | DemandePhases
  | DemandeLivrables
  | DemandeElementsClient
  | DemandeConfirmation;

/**
 * Une phase du contenu en vigueur, avec son prix du JEH (`PhaseContenuACorrigerOut`) : les champs
 * de `PhaseACorriger`, recopies (le controle du contrat ne lit pas `extends`) — a tenir ensemble.
 */
export interface PhaseContenuACorriger {
  numero: number;
  titre: string;
  description: string | null;
  offerte: boolean;
  optionnelle: boolean;
  nb_jeh: number;
  semaine_debut: number | null;
  semaine_fin: number | null;
  intervenants: JehIntervenant[];
  /** `null` : pas connu (une ligne de transaction sans prix). */
  prix_jeh: number | null;
}

/** Une phase pre-remplie dans l'editeur de correction (`PhaseACorrigerOut`, GEN-17). */
export interface PhaseACorriger {
  /** Affiche, jamais corrige : la phase se corrige a sa place. */
  numero: number;
  titre: string;
  description: string | null;
  offerte: boolean;
  optionnelle: boolean;
  nb_jeh: number;
  semaine_debut: number | null;
  semaine_fin: number | null;
  /** Repartition de ses JEH entre les intervenants (`IntervenantPhaseOut`). */
  intervenants: JehIntervenant[];
}

/** Corriger les phases (`DemandePhasesOut`, GEN-17) : PC, CE, BC. */
export interface DemandePhases {
  sorte: 'phases';
  phases: PhaseACorriger[];
  /** Intervenants entre qui repartir les JEH, identifiants seuls (MET-18) ; un seul : il fait tout. */
  intervenants: string[];
}

/**
 * Un livrable pre-rempli dans l'editeur (`LivrableACorrigerOut`, GEN-17). `id` (MET-20) n'est
 * jamais affiche : il repart tel quel, pour qu'un livrable renomme reste celui d'un PVFR.
 */
export interface LivrableACorriger {
  id: string | null;
  nom: string;
  format: string | null;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  phase: number | null;
}

/** Une phase a laquelle rattacher un livrable (`OptionPhaseOut`, GEN-16). */
export interface OptionPhase {
  numero: number;
  titre: string;
}

/** Corriger les livrables (`DemandeLivrablesOut`, GEN-17) : PC, CE, BC, PVF. */
export interface DemandeLivrables {
  sorte: 'livrables';
  livrables: LivrableACorriger[];
  phases: OptionPhase[];
}

/**
 * Un element a fournir par le client pre-rempli dans l'editeur (`ElementClientACorrigerOut`,
 * GEN-17), avec les phases ou il est necessaire (GEN-16) ; vide : rattache a aucune.
 */
export interface ElementClientACorriger {
  nom: string;
  format: string | null;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  phases: number[];
}

/** Corriger les elements a fournir par le client (`DemandeElementsClientOut`, GEN-17) : PC, CE,
 *  BC. */
export interface DemandeElementsClient {
  sorte: 'elements_client';
  elements_client: ElementClientACorriger[];
  phases: OptionPhase[];
}

/**
 * Une incoherence annoncee (`IncoherencePrevue`) : celle que la correction vient de creer
 * (MET-17), ou celle, ouverte, qui refuse la generation que l'apercu sert (MET-10). Redigee par
 * le serveur comme le bandeau ; `nature` et `details` ne sont pas lus.
 */
export interface IncoherencePrevue {
  nature: string;
  nature_libelle: string;
  comparaison: LigneComparaison[];
  message: string;
  details?: Record<string, unknown>;
}

/**
 * Reponse de l'enregistrement d'une correction (`CorrectionGenerationOut`, GEN-17) : l'apercu
 * recalcule, que la fenetre affiche a la place du sien, et les incoherences creees (MET-17). Un
 * phasage incoherent rend cet apercu non generable, et l'apercu le dit dans
 * `incoherences_ouvertes` (MET-10).
 */
export interface CorrectionGeneration {
  apercu: ApercuGeneration;
  incoherences_creees: IncoherencePrevue[];
}

/** Quel intervenant le document designe (`DemandeIntervenantOut`, MET-16). */
export interface DemandeIntervenant {
  sorte: 'intervenant';
  /** Intervenant retenu ; `null` tant qu'il reste a choisir. */
  hubspot_contact_id: string | null;
  /** Faux quand le document d'origine le fixe : un ARM reprend celui de son RM. */
  modifiable: boolean;
  /** Intervenants de l'etude, identifiants seuls : la carte les nomme comme ailleurs (MET-18). */
  options: string[];
}

/** Un livrable designable (`OptionLivrableOut`, MET-20). */
export interface OptionLivrable {
  id: string;
  /** `L<n>` : sa position dans la liste des livrables. */
  numero: string;
  nom: string;
}

/** Quel livrable le document designe (`DemandeLivrableOut`, MET-20 — le PVFR). */
export interface DemandeLivrable {
  sorte: 'livrable';
  /** Livrable retenu ; `null` tant qu'il reste a choisir. */
  livrable_id: string | null;
  options: OptionLivrable[];
}

/**
 * Acompte et solde du choix affiche, en euros (`MontantsAcompteOut`, GEN-18) : ceux que le document
 * imprimera. Base : le montant total HT de l'etude, frais compris ; TTC indicatif (TVA a 20 %).
 */
export interface MontantsAcompte {
  total_ht: number;
  acompte_ht: number;
  solde_ht: number;
  acompte_ttc: number;
  solde_ttc: number;
}

/**
 * Acompte d'une PC, CE ou BC (`DemandeAcompteOut`, GEN-18) : pre-rempli avec le dernier choix
 * enregistre, sinon actif au pourcentage par defaut. Il s'enregistre par sa route
 * (`enregistrerAcompte`), qui rend l'apercu recalcule.
 */
export interface DemandeAcompte {
  sorte: 'acompte';
  actif: boolean;
  /** Part du montant total HT, 30 pour 30 % ; conservee meme desactivee. */
  pourcentage: number;
  /** Vrai si ce choix est celui du JSON d'etude ; faux s'il n'est que propose. */
  enregistre: boolean;
  /** `null` quand le montant total de l'etude n'est pas connu. */
  montants: MontantsAcompte | null;
}

/** Type de client d'une etude (GEN-14). */
export type TypeClient = 'particulier' | 'entreprise';

/**
 * Particulier ou entreprise (`DemandeTypeClientOut`, GEN-14) : demande quand le template porte une
 * condition sur le type de client, pre-rempli avec le dernier choix, sinon d'apres l'entreprise
 * associee. Il s'enregistre par sa route (`enregistrerTypeClient`), qui rend l'apercu recalcule.
 */
export interface DemandeTypeClient {
  sorte: 'type_client';
  type_client: TypeClient;
  /** Vrai si ce choix est celui du JSON d'etude ; faux s'il n'est que deduit. */
  enregistre: boolean;
}

/**
 * Acompte et type de client de l'etude (`AcompteClientCarteOut`, GEN-18, GEN-14), tels que les
 * fenetres de la generation les proposent : l'onglet Tresorerie les affiche et les regle.
 */
export interface AcompteClient {
  acompte: DemandeAcompte;
  type_client: DemandeTypeClient;
}

/**
 * Description et objectifs d'une convention cadre (`DemandeSyntheseCcOut`, GEN-20), qui n'a pas de
 * phasage : pre-remplis avec la synthese du JSON. Ils s'enregistrent par leur route
 * (`enregistrerSyntheseCc`), qui rend l'apercu recalcule.
 */
export interface DemandeSyntheseCc {
  sorte: 'synthese_cc';
  description: string | null;
  /** Un objectif par element : chacun devient une puce du document. */
  objectifs: string[];
  /** Vrai si le JSON d'etude porte deja une description et des objectifs. */
  enregistre: boolean;
  /** Consignes de redaction, affichees telles quelles. */
  consignes: string[];
}

/** Accord explicite avant de doubler un document envoye ou signe (`DemandeConfirmationOut`, GEN-06). */
export interface DemandeConfirmation {
  sorte: 'confirmation';
  /** Le document conserve, que l'avenant suggere completerait (`document_parent_id`). */
  document_id: number;
  /**
   * Type d'avenant suggere : le premier des `types_avenant_possibles` du document — `AV` pour une
   * CE, `ARM` pour un RM. `null` si le document n'est pas signe ou n'en recoit aucun.
   */
  avenant: TypeAvenant | null;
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
  seuil_usuel_min_pourcent: number;
  seuil_usuel_max_pourcent: number;
  /** Phrase de l'avertissement de GEN-08, a afficher pour chaque taux inhabituel. */
  message_inhabituel: string;
}

// --------------------------------------------------------------------------------------------
// Frais de l'etude (§5.4.4) — `POST /carte/frais/lecture` et `POST /carte/frais`.
// --------------------------------------------------------------------------------------------

/** Regle effective d'un frais (`RegleFraisOut`, §15.39) : `valeur` est le %, `null` en montant. */
export interface RegleFrais {
  mode: 'pourcentage' | 'montant';
  valeur: number | null;
  /**
   * D'ou vient la regle : `enregistree` par la carte, a defaut `hubspot` (le montant que porte la
   * transaction, garde tel quel) ou `defaut` (le pourcentage par defaut des Parametres).
   */
  provenance: 'enregistree' | 'hubspot' | 'defaut';
}

/**
 * Un frais de l'etude (`LigneFraisOut`), tel que la transaction HubSpot le porte, et sa regle. Sa
 * part du montant total n'est pas servie : l'onglet la recalcule a chaque saisie
 * (`hooks/useFrais.ts::apercuFrais`).
 */
export interface LigneFrais {
  /** Montant en euros, `null` tant que la transaction HubSpot ne le porte pas. */
  montant: number | null;
  /**
   * Pourcentage par defaut regle dans les Parametres de l'admin : la regle d'un frais sans regle
   * enregistree que la transaction ne porte pas.
   */
  pourcentage_defaut: number;
  /**
   * Regle effective : enregistree par la carte, a defaut deduite de la transaction (le montant
   * qu'elle porte) ou des Parametres. Elle pre-remplit la saisie et s'applique a chaque import du
   * phasage.
   */
  regle: RegleFrais;
}

/** Frais de l'etude (`FraisOut`), lus dans la transaction HubSpot apres resynchronisation. */
export interface FraisEtude {
  /** Montant total sans frais : base du calcul d'un pourcentage. */
  prix_sans_frais: number | null;
  /** Provenance : le prix des phases du phasage, ou, sans phases, la valeur saisie dans HubSpot. */
  source_prix_sans_frais: 'phasage' | 'hubspot';
  /** Montant (`amount`) de la transaction HubSpot, frais compris : l'enregistrement le recalcule. */
  montant_transaction: number | null;
  /** Vrai si les regles ont ete enregistrees depuis la carte. */
  regles_enregistrees: boolean;
  frais_gestion: LigneFrais;
  eco_participation: LigneFrais;
}

/**
 * Ce que la generation produirait, **sans rien creer** (`ApercuGenerationOut`, GEN-04, GEN-06).
 * C'est le seul aller-retour d'avant-clic : la carte y lit ce qui manque et ce qui serait
 * remplace. Un taux de retribution manquant y est une donnee manquante (GEN-08).
 */
/**
 * Ce qu'un apercu et sa generation designent (`CibleGenerationOut`) : le type, et les reponses aux
 * designations. Servie par l'apercu ; la carte en compose une seule, la premiere simulation.
 */
export interface CibleGeneration {
  type_document_id: number;
  /**
   * Intervenant d'un document intervenant (HUB-09, MET-16), repris du document d'origine pour un
   * avenant intervenant (ARM) ; `null` sinon.
   */
  hubspot_contact_id: string | null;
  /** Livrable d'un document de livrable (MET-20, le PVFR) ; `null` sinon. */
  livrable_id: string | null;
  /** Document signe qu'un avenant complete (§15.14) ; `null` hors avenant. */
  document_parent_id: number | null;
}

export interface ApercuGeneration {
  etude_id: number;
  /**
   * Cible examinee, designations repondues comprises : c'est **elle** que la generation, une
   * reverification ou l'enregistrement d'une fenetre renvoient au serveur, telle quelle — jamais
   * l'etat de l'ecran.
   */
  cible: CibleGeneration;
  type_document_id: number;
  type_code: string;
  /** Le code tel qu'il s'affiche : `CE AV` pour CEAV (§15.29). */
  type_code_affiche: string;
  type_libelle: string;
  famille: string;
  famille_libelle: string;
  /** Nom sous lequel le fichier sera depose sur le Drive (INT-03) : aucun nom de personne. */
  nom_fichier: string;
  /** Ce que la fenetre demande, dans l'ordre : designations, acompte, puis confirmation (§5.7). */
  demandes: DemandeGeneration[];
  /**
   * Vrai si rien ne manque, que chaque designation est repondue et qu'aucune incoherence ouverte
   * ne la refuse : la generation aboutirait (une confirmation pouvant rester due).
   */
  generation_possible: boolean;
  donnees_manquantes: DonneeManquante[];
  /**
   * Incoherences ouvertes qui refusent la generation, tolerees par l'apercu (MET-10, GEN-17) : un
   * phasage incoherent, que la correction de la fenetre peut reparer.
   */
  incoherences_ouvertes: IncoherencePrevue[];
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
export const TAILLE_MAX_CONTEXTE = 4000;

/**
 * Un champ que le document ne dit pas (`ManqueOut`, PHA-02). `champ` est un **chemin pointé**
 * dans le résultat (`phases[0].intervenants[2].nb_jeh`), jamais affiché : il sert de clé.
 * `element_libelle` et `raison` sont rédigés par le serveur.
 */
export interface ManquePhasage {
  champ: string;
  raison: string;
  /** Retient l'analyse en `incomplete` et grise « Appliquer » (PHA-10) ; sinon, facultatif. */
  bloquant: boolean;
  /** Intitulé de la ligne « À compléter », rédigé : « Phase 2 - nombre de JEH ». */
  element_libelle: string;
  /** L'élément que la ligne ouvre à la correction, et lui seul. */
  cible: CibleManque;
}

/**
 * Éditeur qu'une ligne « À compléter » ouvre (`CibleManqueOut`) : le type de liste et le rang de
 * l'élément dans cette liste, à partir de 0 ; `rang` nul pour la synthèse et une liste entière.
 * `autre` : aucun éditeur, la ligne se lit sans bouton.
 */
export interface CibleManque {
  type: 'phase' | 'livrable' | 'element_client' | 'synthese' | 'autre';
  rang: number | null;
}

/**
 * Source d'une analyse (`SourceAnalyse`, PHA-08) : le phasage technique, ou un document — la
 * convention cadre d'une étude CC, seule source de son analyse (§5.6).
 */
export type SourceAnalyse = 'phasage' | 'PC' | 'CE' | 'CC' | 'BC';

/** Document de l'étude dont l'analyse peut se lancer (`DocumentAnalysableOut`, PHA-08). */
export interface DocumentAnalysable {
  id: number;
  nature: 'PC' | 'CE' | 'CC' | 'BC';
  nature_libelle: string;
  nom_fichier: string;
  lien_drive: string;
  statut: string;
  statut_libelle: string;
  created_at: string;
}

/** Synthèse du résultat d'une analyse incomplète (`SyntheseOut`). */
export interface SyntheseResultat {
  description: string | null;
  objectifs: string | null;
  limites: string | null;
}

/** Phase du résultat d'une analyse incomplète (`PhaseResultatOut`) : ce que le document ne dit
 *  pas reste `null`. */
export interface PhaseResultat {
  numero: number;
  titre: string;
  description: string | null;
  nb_jeh: number | null;
  prix_jeh: number | null;
  semaine_debut: number | null;
  semaine_fin: number | null;
  date_debut: string | null;
  date_fin: string | null;
  offerte: boolean;
  optionnelle: boolean;
}

/** Livrable du résultat d'une analyse incomplète (`LivrableOut`). */
export interface LivrableResultat {
  nom: string;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  format: string | null;
  phase: number | null;
}

/** Élément à fournir par le client du résultat (`ElementClientOut`). */
export interface ElementClientResultat {
  nom: string;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  format: string | null;
  phases: number[];
}

/** Résultat d'une analyse `incomplete` (`ResultatAnalyseOut`, PHA-10), servi dans cet état seul. */
export interface ResultatAnalyse {
  synthese: SyntheseResultat;
  phases: PhaseResultat[];
  livrables: LivrableResultat[];
  elements_client: ElementClientResultat[];
}

/** Un champ d'un élément modifié (`ChampModifieOut`, PHA-09) : valeurs rédigées. */
export interface ChampModifie {
  champ: string;
  libelle: string;
  avant: string | null;
  apres: string | null;
}

/** Un élément ajouté, modifié ou retiré (`ElementModifieOut`) ; `champs` n'a de ligne que pour
 *  un élément modifié. */
export interface ElementModifie {
  libelle: string;
  champs: ChampModifie[];
}

/** Ce qui change pour un bloc du JSON d'étude (`DifferencesBlocOut`, PHA-09). */
export interface DifferencesBloc {
  bloc:
    | 'synthese'
    | 'phases'
    | 'livrables'
    | 'elements_client'
    | 'acompte'
    | 'type_client';
  libelle: string;
  ajoutes: ElementModifie[];
  modifies: ElementModifie[];
  retires: ElementModifie[];
  /** Nombre d'éléments qui ne changent pas, repliés en une ligne (« 3 phases inchangées »). */
  inchanges: number;
}

/** Une propriété HubSpot que l'application mettra à jour (`ProprieteMiseAJourOut`, PHA-09). */
export interface ProprieteHubSpot {
  propriete: string;
  libelle: string;
  /** Valeur actuelle rédigée ; `null` : propriété vide. */
  actuelle: string | null;
  nouvelle: string;
}

/** Ce que l'application changerait (`ChangementsOut`, PHA-09). */
export interface ChangementsApercu {
  differences: DifferencesBloc[];
  proprietes_hubspot: ProprieteHubSpot[];
  /** Écart entre le total imprimé du document et le montant écrit ; `null` ou absent : aucun. */
  avertissement_montant?: string | null;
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

/**
 * Le prix du JEH par défaut appliqué aux phases dont le phasage ne donne pas le prix
 * (`PrixJehDefautOut`, PHA-04) : un avertissement, pas un écart. `message` est déjà rédigé ;
 * `phases` donne leurs numéros, pour que l'éditeur de l'aperçu laisse leur prix vide.
 */
export interface PrixJehDefaut {
  prix_jeh: number;
  phases: number[];
  message: string;
}

/** Ce qui empêche l'analyse d'avancer (`ErreurAnalyseOut`) : message déjà rédigé (NFR-06). */
export interface ErreurAnalyse {
  code: string;
  message: string;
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

/** Synthèse de l'étude telle que l'aperçu l'écrirait (`SyntheseOut`, §5.4.1). */
export interface SyntheseApercu {
  description: string | null;
  objectifs: string | null;
  limites: string | null;
}

/**
 * Répartition des JEH d'une phase (`IntervenantPhaseOut`) : un contact, ses JEH sur cette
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
  /** Vide : pas connu (une ligne de transaction sans prix). */
  prix_jeh: number | null;
  prix_phase: number | null;
  /** Semaines de la phase, comptées depuis la signature (MET-06). */
  semaine_debut: number | null;
  semaine_fin: number | null;
  /** Calculées depuis la signature : `null` tant que l'étude n'est pas signée. */
  date_debut: string | null;
  date_fin: string | null;
  /** Vide tant que les JEH de la phase ne sont pas répartis. */
  intervenants: IntervenantPhaseApercu[];
  /** Offerte : comptée dans les JEH, pas dans le prix total. */
  offerte: boolean;
  /** Optionnelle : hors de tout total. */
  optionnelle: boolean;
}

/**
 * Un **élément à fournir par le client** (`ElementClientOut`) : les champs texte d'un
 * livrable, plus les phases où il est nécessaire (GEN-16 ; vide : aucune). La carte affiche les
 * deux listes sous deux titres distincts, avec la même mise en forme.
 */
export interface ElementClientApercu {
  nom: string;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  format: string | null;
  phases: number[];
}

/** Un livrable (`LivrableOut`) : un élément, plus la phase qui le produit (`null` : aucune). */
export interface LivrableApercu {
  nom: string;
  fonctionnalites: string | null;
  utilisation: string | null;
  ressources: string | null;
  format: string | null;
  phase: number | null;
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
  prix_total: number | null;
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
  elements_client: ElementClientApercu[];
  totaux: TotauxApercu;
  /** Montants que l'application écrira dans la transaction HubSpot (§15.39). */
  montants_hubspot?: MontantsHubSpot | null;
  /** Ce qui change par rapport au JSON et à HubSpot (PHA-09) ; `null` ou absent : rien servi. */
  changements?: ChangementsApercu | null;
  /**
   * Type de client tel que l'application l'écrirait (GEN-14) ; `null` s'il n'est pas dit. Montré
   * et corrigé sur l'aperçu d'une convention cadre (§5.6).
   */
  type_client: TypeClient | null;
  /** Phases à 0 non offertes, à marquer offertes si gratuites (GEN-16) ; déjà rédigé. */
  avertissement_phases_gratuites?: string | null;
}

/** Montants que l'application d'un phasage écrira dans HubSpot (`MontantsHubSpotOut`). */
export interface MontantsHubSpot {
  /** Ce qui change dans HubSpot, déjà rédigé ; `null` si rien ne change. Affiché tel quel. */
  message: string | null;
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
   * seul accès au fichier depuis la carte.
   */
  lien_drive: string;
  manques: ManquePhasage[];
  /** Ce que l'analyse a lu : le phasage technique déposé, ou une PC, une CE ou un BC (PHA-08). */
  source: SourceAnalyse;
  /** Texte de la source, rédigé par le serveur. */
  source_libelle: string;
  /** Document de l'étude analysé ; `null` : fichier déposé. */
  document_id: number | null;
  /** Résultat d'une analyse `incomplete` seulement (PHA-10) : l'éditeur « À compléter » le lit. */
  resultat: ResultatAnalyse | null;
  /** Vide hors de l'état `en_attente` — et vide **aussi** quand le contrôle n'a pas pu avoir lieu. */
  ecarts: EcartPhasage[];
  /**
   * Issues qui lèvent l'attente, la principale d'abord : celle que la carte met en avant. Vide
   * hors des états `incomplete` et `en_attente`.
   */
  issues: IssueAnalyse[];
  /** Prix du JEH par défaut appliqué à des phases, en attente, prête ou appliquée ; sinon `null`. */
  prix_jeh_defaut: PrixJehDefaut | null;
  erreur: ErreurAnalyse | null;
  /** Contexte de l'étude (PHA-01, PHA-05), qui pré-remplit le champ de « compléter » ; `null` sans. */
  contexte: string | null;
  /**
   * Saisie de la répartition des JEH (PHA-05) : non nulle seulement pour une analyse ouverte
   * dont la transaction a plusieurs intervenants.
   */
  repartition: RepartitionPhasage | null;
  /**
   * Durée de la dernière analyse en secondes, du dépôt (ou de « compléter ») à son résultat
   * (NFR-10). `null` pendant l'analyse, et pour une analyse échouée ou abandonnée avant son
   * résultat.
   */
  duree_analyse_s: number | null;
  applique_le: string | null;
  /**
   * Rendu par l'application seule (§15.39) : le phasage est appliqué et écrit dans HubSpot, mais
   * la resynchronisation qui suit n'a pas abouti. `null` (ou absent) partout ailleurs. Un refus de
   * HubSpot, lui, refuse l'application (`502`).
   */
  avertissement?: string | null;
  created_at: string;
  updated_at: string;
  /** Renseigné **uniquement** dans l'état `prete` : ailleurs, il n'y a rien à appliquer. */
  apercu: ApercuPhasage | null;
}

/**
 * Ce que l'étude a comme phasage (`EtatPhasageCarteOut`, HUB-07). `analyse: null` n'est pas une
 * erreur : c'est le cas de départ d'une étude qui n'a jamais reçu de phasage. Une convention
 * cadre a le sien, analysé à partir de sa seule CC (§5.6).
 */
export interface EtatPhasage {
  analyse: AnalysePhasage | null;
  /** Vrai si un dépôt ouvrirait une nouvelle analyse sans en abandonner une autre. */
  depot_possible: boolean;
  /** Documents de l'étude dont l'analyse peut se lancer (PHA-08), les plus récents d'abord. */
  documents_analysables: DocumentAnalysable[];
}

/**
 * Contenu **en vigueur** de l'étude (`ContenuCarteOut`) : les mêmes blocs que l'aperçu d'une
 * analyse, lus dans le JSON d'étude. Onglet « Contenu », en lecture seule.
 */
export interface ContenuEtude {
  synthese: SyntheseApercu;
  phases: PhaseApercu[];
  livrables: LivrableApercu[];
  elements_client: ElementClientApercu[];
  totaux: TotauxApercu;
}

/**
 * Ce que « Corriger » de l'onglet Contenu pré-remplit (`CorrectionsContenuOut`, GEN-17) : les
 * trois listes du JSON d'étude, dans les formes de la fenêtre de génération.
 */
export interface CorrectionsContenu {
  /** Avec leur prix du JEH, que l'onglet corrige (`PhaseContenuACorrigerOut`). */
  phases: PhaseContenuACorriger[];
  livrables: LivrableACorriger[];
  elements_client: ElementClientACorriger[];
  /** Intervenants entre qui répartir les JEH ; un seul : il fait tout. */
  intervenants: string[];
  /** Prix du JEH par defaut des Parametres, en euros entiers : celui d'une phase ajoutee ou
   *  videe. */
  prix_jeh_defaut: number;
}

/**
 * Réponse de `GET /carte/contenu` (`ContenuEtudeCarteOut`) ; `contenu: null` : l'étude n'a pas
 * de JSON ; `corrections: null` : aucune phase, rien à corriger.
 */
export interface ContenuEtudeCarte {
  contenu: ContenuEtude | null;
  corrections: CorrectionsContenu | null;
}

/** Réponse de `POST /carte/contenu/correction` (`CorrectionContenuCarteOut`) : le contenu relu
 *  et les incohérences que la correction a créées (MET-17). */
export interface CorrectionContenuCarte {
  contenu: ContenuEtude | null;
  corrections: CorrectionsContenu | null;
  incoherences_creees: IncoherencePrevue[];
}

/**
 * Lien de dépôt du phasage (`LienDepotOut`, AUTH-09) : **usage unique**, courte durée. Le PDF
 * ne passe pas par la carte (`hubspot.fetch` plafonne à 1 Mo, §4.5) mais par cette page, ouverte
 * dans une fenêtre HubSpot.
 */
export interface LienDepot {
  url: string;
}

/** Dossier Drive de l'etude (`DossierDriveCarteOut`, INT-03). */
export interface DossierDrive {
  /** Lien d'ouverture du dossier ; `null` tant qu'aucun document n'y a ete depose. */
  lien: string | null;
}

/** Canal Slack des intervenants que designe la transaction (`LienCanalSlackCarteOut`, HUB-14). */
export interface LienCanalSlack {
  /** Lien qui ouvre le canal dans Slack ; `null` tant qu'il n'y en a pas. */
  lien: string | null;
}

/** Bilan de « Canal Slack » (`CanalSlackCarteOut`, HUB-14). */
export interface CanalSlack {
  /** Nom du canal, sans `#`. */
  nom: string;
  lien: string;
  /** Le canal vient d'etre cree ; faux s'il existait deja. */
  cree: boolean;
  /** Personnes invitees par ce clic. */
  invites: number;
  /** Personnes deja membres du canal. */
  deja_membres: number;
  /** Personnes sans e-mail, ou inconnues de l'espace Slack, par leur nom. */
  introuvables: string[];
  /** Personnes dont Slack a refuse l'invitation, par leur nom. */
  non_invites: string[];
}
