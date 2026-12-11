/**
 * Contrat des endpoints `/api/v1/carte/*`, sous les noms qu'emploie la carte.
 *
 * Les types de reponse ne sont pas ecrits ici : ce sont des alias vers `openapi.gen.ts`, genere
 * depuis l'OpenAPI du backend et restreint aux routes de la carte et aux schemas qu'elles
 * atteignent (`npm run gen:api` dans ce dossier ; ARCHITECTURE.md §9). Un champ renomme, retire
 * ou devenu nullable cote serveur devient une erreur de `tsc`, pas un `undefined` a l'ecran. Le
 * fichier genere est commite ; la CI le regenere et refuse tout ecart (`scripts/verifier.sh
 * contrat` le regenere en local). Il n'est fait que de types, effaces au build HubSpot.
 *
 * Restent ecrits a la main ce que l'OpenAPI ne decrit pas : les codes d'erreur et les codes
 * machine sur lesquels la carte branche (`details.raison`, cibles, etats d'analyse…), confrontes
 * au backend par `backend/tests/test_contrat_carte.py`, et la lecture defensive de l'enveloppe
 * d'erreur.
 *
 * Les valeurs controlees arrivent avec leur libelle redige par le serveur (`*_libelle`) : la
 * carte n'a aucune table de traduction a tenir, et n'affiche jamais un code brut.
 */

import type { components } from './openapi.gen.ts';

type Schemas = components['schemas'];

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
 * `details.raison` du refus de supprimer depuis la carte un document dont le numero est en jeu
 * (`services/documents.py`) : seul l'admin le supprime ; la fenetre donne son lien.
 */
export const RAISON_NUMERO_EN_CIRCULATION = 'numero_en_circulation';
/**
 * `details.ecarts[]` du refus `correction_incoherente` de la fenetre de generation : la
 * repartition est a reprendre (`core/constants.py`).
 */
export const ECART_REPARTITION_A_SAISIR = 'repartition_a_saisir';
/**
 * `details.errors[].type` du refus d'une regeneration non confirmee (GEN-06) : le document est
 * passe a « envoye » ou « signe » depuis l'apercu ; aussi celui d'une generation sans photo non
 * accordee (`sans_photo`, GEN-19). Confronte au backend comme les raisons.
 */
export const TYPE_CONFIRMATION_REQUISE = 'confirmation_requise';
/**
 * `details.errors[].type` d'un frais en pourcentage d'un montant total encore inconnu
 * (`services/frais.py`) : l'onglet Trésorerie propose d'ouvrir l'analyse.
 */
export const TYPE_PRIX_INCONNU = 'prix_inconnu';

/**
 * Enveloppe d'erreur du backend (`ErrorEnvelope`, ARCHITECTURE.md §3.3), lue **sans la croire** :
 * le corps d'une reponse en echec peut venir d'un proxy (HTML, vide, 502 de HubSpot), d'ou des
 * champs tous facultatifs. `client.lireErreur` retombe sur `CODE_REPONSE_ILLISIBLE`.
 */
export interface EnveloppeErreur {
  error?: Partial<Schemas['ErrorBody']>;
}

// --------------------------------------------------------------------------------------------
// Contexte de la carte (`GET /carte/contexte` et chaque ecriture) et apercu de la barre laterale
// --------------------------------------------------------------------------------------------

export type ContexteCarte = Schemas['CarteContexteOut'];
export type Fraicheur = Schemas['FraicheurCarteOut'];
export type EtudeCarte = Schemas['EtudeCarteOut'];
export type IntervenantCarte = Schemas['IntervenantCarteOut'];
export type ValiditeIntervenant = NonNullable<IntervenantCarte['validite']>;
export type LivrableCarte = Schemas['LivrableSectionCarteOut'];
export type VerificationMontants = Schemas['VerificationMontantsOut'];
export type CorrectionCarte = Schemas['CorrectionOut'];
export type ResumeCarte = Schemas['ResumeCarteOut'];
export type DocumentResume = Schemas['DocumentResumeOut'];

/** Incoherence ouverte entre l'etude et sa transaction (§5.1.1), redigee par le serveur. */
export type Incoherence = Schemas['IncoherenceCarteOut'];
export type LigneComparaison = Schemas['LigneComparaison'];
export type ReparationContenu = Schemas['ReparationContenuOut'];
/** L'onglet où une correction se fait, et le libellé du bouton qui l'ouvre, rédigé par le serveur. */
export type Destination = Schemas['DestinationOut'];
export type ElementACorriger = Schemas['ElementACorrigerOut'];

/**
 * Actions couvertes par MET-10 (`synchronisation_action.ACTIONS`). La carte n'en lit que trois
 * effets : une incoherence qui en ferme au moins une ferme ses ecritures ; `ACTION_APERCU` ferme
 * la fenetre de generation, `ACTION_PHASAGE` le phasage.
 */
export type ActionMet10 = Incoherence['actions_fermees'][number];
/** Confrontees au backend par `tests/test_contrat_carte.py`. */
export const ACTION_APERCU = 'apercu_generation' satisfies ActionMet10;
export const ACTION_PHASAGE = 'analyse_phasage' satisfies ActionMet10;

// --------------------------------------------------------------------------------------------
// Documents et signature electronique
// --------------------------------------------------------------------------------------------

export type DocumentCarte = Schemas['DocumentCarteOut'];
export type TypeAvenant = Schemas['TypeAvenantOut'];
/** Statut de document (DATA-03, valeurs stockees en ASCII sans accent). */
export type StatutDocument = DocumentCarte['statut'];

export type SignatureDocument = Schemas['SignatureDocumentOut'];
/** Action de signature qu'un document propose (SIG-04, SIG-08) : le serveur tient compte de tout. */
export type ActionSignature = SignatureDocument['actions'][number];
export type SuiviSignataire = Schemas['SuiviSignataireOut'];
export type ApercuSignature = Schemas['ApercuSignatureOut'];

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
 */
export const CIBLE_ETUDE = 'etude' satisfies TypeGenerable['cible'];
export const CIBLE_INTERVENANT = 'intervenant' satisfies TypeGenerable['cible'];
export const CIBLE_LIVRABLE = 'livrable' satisfies TypeGenerable['cible'];

export type TypeGenerable = Schemas['TypeGenerableOut'];
export type DonneeManquante = Schemas['DonneeManquanteOut'];

/**
 * Ce que la generation produirait, **sans rien creer** (GEN-04, GEN-06) : le seul aller-retour
 * d'avant-clic. La carte y lit ce qui manque, ce qui serait remplace et ce que la fenetre demande.
 */
export type ApercuGeneration = Schemas['ApercuGenerationOut'];
/** Ce qu'un apercu et sa generation designent : renvoyee telle quelle au serveur. */
export type CibleGeneration = Schemas['CibleGenerationOut'];
export type Regeneration = Schemas['RegenerationOut'];
export type IncoherencePrevue = Schemas['IncoherencePrevue'];
export type CorrectionGeneration = Schemas['CorrectionGenerationOut'];

/**
 * Demandes de la fenetre de generation (§5.7) : **le serveur decide** de ce que la fenetre
 * demande et les sert dans l'ordre ou les poser. La carte rend chaque demande selon sa `sorte`
 * (`components/generation/Demandes.tsx`), sans rien decider.
 */
export type DemandeGeneration = ApercuGeneration['demandes'][number];
export type DemandeIntervenant = Schemas['DemandeIntervenantOut'];
export type DemandeLivrable = Schemas['DemandeLivrableOut'];
export type DemandeSignataire = Schemas['DemandeSignataireOut'];
export type DemandeTypeClient = Schemas['DemandeTypeClientOut'];
/** Type de client d'une etude (GEN-14). */
export type TypeClient = DemandeTypeClient['type_client'];
/** Lignes de recette de l'echeancier (GEN-13), choix de l'etude. */
export type DemandeRecettes = Schemas['DemandeRecettesOut'];
export type DemandeSyntheseCc = Schemas['DemandeSyntheseCcOut'];
export type DemandeAcompte = Schemas['DemandeAcompteOut'];
export type MontantsAcompte = Schemas['MontantsAcompteOut'];
export type DemandeConfirmation = Schemas['DemandeConfirmationOut'];
export type DemandeSansPhoto = Schemas['DemandeSansPhotoOut'];
export type DemandePhases = Schemas['DemandePhasesOut'];
export type DemandeLivrables = Schemas['DemandeLivrablesOut'];
export type OptionPhase = Schemas['OptionPhaseOut'];
export type DemandeElementsClient = Schemas['DemandeElementsClientOut'];
/** Acompte et type de client de l'etude, tels que l'onglet Tresorerie les affiche (GEN-18). */
export type AcompteClient = Schemas['AcompteClientCarteOut'];

export type FenetreRetribution = Schemas['FenetreRetributionOut'];
export type TauxRetribution = Schemas['TauxRetributionOut'];

// --------------------------------------------------------------------------------------------
// Frais de l'etude (§5.4.4) — `POST /carte/frais/lecture` et `POST /carte/frais`.
// --------------------------------------------------------------------------------------------

export type FraisEtude = Schemas['FraisOut'];
export type LigneFrais = Schemas['LigneFraisOut'];

// --------------------------------------------------------------------------------------------
// Analyse du phasage technique (HUB-07, §5.6) — `GET /carte/phasage` et ses six actions.
// --------------------------------------------------------------------------------------------

/** Etat d'une analyse de phasage : forme rendue par **toutes** les routes de phasage. */
export type AnalysePhasage = Schemas['AnalyseCarteOut'];
export type EtatPhasage = Schemas['EtatPhasageCarteOut'];
export type DocumentAnalysable = Schemas['DocumentAnalysableOut'];
export type IssueAnalyse = AnalysePhasage['issues'][number];

/**
 * Etats d'une analyse (PHA-03). Ce sont des **codes machine** : le texte affiche est toujours
 * `etat_libelle`, redige par le serveur. Les constantes ne servent qu'a brancher l'ecran — quelle
 * issue proposer, quand interroger de nouveau, quand un apercu existe.
 */
export type EtatAnalyse = AnalysePhasage['etat'];

export const ETAT_ANALYSE_EN_COURS = 'en_cours' satisfies EtatAnalyse;
export const ETAT_ANALYSE_INCOMPLETE = 'incomplete' satisfies EtatAnalyse;
export const ETAT_ANALYSE_EN_ATTENTE = 'en_attente' satisfies EtatAnalyse;
export const ETAT_ANALYSE_PRETE = 'prete' satisfies EtatAnalyse;
export const ETAT_ANALYSE_APPLIQUEE = 'appliquee' satisfies EtatAnalyse;
export const ETAT_ANALYSE_ABANDONNEE = 'abandonnee' satisfies EtatAnalyse;
export const ETAT_ANALYSE_ECHOUEE = 'echouee' satisfies EtatAnalyse;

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

export type ManquePhasage = Schemas['ManqueOut'];
export type ResultatAnalyse = Schemas['ResultatAnalyseOut'];
export type PhaseResultat = Schemas['PhaseResultatOut'];
export type EcartPhasage = Schemas['EcartOut'];
export type PrixJehDefaut = Schemas['PrixJehDefautOut'];
export type ErreurAnalyse = Schemas['ErreurAnalyseOut'];
export type RepartitionPhasage = Schemas['RepartitionOut'];
/** Les JEH d'un intervenant sur une phase : saisis, et renvoyes tels quels au serveur. */
export type JehIntervenant = Schemas['IntervenantPhase'];

/**
 * Apercu d'une analyse `prete` (PHA-06) : **les blocs de provenance phasage, et eux seuls**, plus
 * les totaux recalcules. `hubspot.fetch` plafonne a 1 Mo par requete (§4.5) : l'apercu ne
 * transporte pas les blocs que la confirmation ne change pas.
 */
export type ApercuPhasage = Schemas['ApercuCarteOut'];
export type ChangementsApercu = Schemas['ChangementsOut'];
export type DifferencesBloc = Schemas['DifferencesBlocOut'];
export type ElementModifie = Schemas['ElementModifieOut'];
export type SyntheseApercu = Schemas['SyntheseOut'];
export type PhaseApercu = Schemas['PhaseCarteOut'];
export type LivrableApercu = Schemas['LivrableOut'];
export type LivrableResultat = LivrableApercu;
/** Un **element a fournir par le client** : les champs d'un livrable, et les phases ou il sert. */
export type ElementClientApercu = Schemas['ElementClientOut'];
export type ElementClientResultat = ElementClientApercu;

// --------------------------------------------------------------------------------------------
// Contenu en vigueur (onglet « Contenu »), depot, Drive et Slack
// --------------------------------------------------------------------------------------------

export type ContenuEtudeCarte = Schemas['ContenuEtudeCarteOut'];
export type ContenuEtude = Schemas['ContenuCarteOut'];
export type CorrectionsContenu = Schemas['CorrectionsContenuOut'];
export type CorrectionContenuCarte = Schemas['CorrectionContenuCarteOut'];
/** Lien de depot du phasage (AUTH-09) : **usage unique**, courte duree. */
export type LienDepot = Schemas['LienDepotOut'];
export type DossierDrive = Schemas['DossierDriveCarteOut'];
export type LienCanalSlack = Schemas['LienCanalSlackCarteOut'];
export type CanalSlack = Schemas['CanalSlackCarteOut'];
