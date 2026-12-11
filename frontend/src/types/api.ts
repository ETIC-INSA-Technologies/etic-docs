/**
 * Façade de types métier (ARCHITECTURE.md §8).
 *
 * Ce module ne DÉCLARE rien : il ré-exporte les schémas du contrat d'API sous
 * des noms métier lisibles. Tout le reste du front importe d'ici et jamais du
 * fichier généré, ce qui permet de renommer un schéma côté backend sans
 * toucher aux pages.
 *
 * La source est `./openapi.gen`, produit par `npm run gen:api` depuis
 * `create_app().openapi()` et COMMITÉ. La CI régénère puis exige
 * `git diff --exit-code` suivi de `tsc -b` : un champ Pydantic renommé devient
 * une erreur de compilation ici, pas un `undefined` au runtime.
 *
 * ⚠️ Ne jamais réintroduire de type « écrit à la main » dans ce fichier : une
 * forme recopiée à côté du contrat cesse d'être vérifiée le jour où le contrat
 * bouge, ce qui est exactement le défaut que §8 supprime. Un champ manquant
 * côté API se corrige côté API.
 */
import type { components, operations } from "./openapi.gen";

type S = components["schemas"];

/** Paramètres de requête d'une opération, sans le `| undefined` du contrat. */
type Query<O extends keyof operations> = NonNullable<operations[O]["parameters"]["query"]>;

/* -- Transverse ----------------------------------------------------------- */

/**
 * `Paginated[T] = { items, total, limit, offset }`.
 *
 * L'enveloppe est dérivée d'une instanciation réelle du contrat plutôt que
 * recopiée : renommer `total` côté backend casse la compilation ici.
 */
export type Paginated<T> = Omit<S["Paginated_EtudeListeOut_"], "items"> & { items: T[] };

/** Sens d'un tri de liste (`?sens=`), commun à toutes les listes paginées. */
export type SensTri = NonNullable<ParamsEtudes["sens"]>;

/* -- Authentification ----------------------------------------------------- */

/** `GET /api/v1/auth/me` (`etic_auth`) : identité, droits développés, préférences. */
export type Me = S["MeOut"];

/* -- Études --------------------------------------------------------------- */

export type Etude = S["EtudeOut"];
/** Ligne de la liste des études : l'étude et son nombre d'incohérences ouvertes. */
export type EtudeListe = S["EtudeListeOut"];
export type EtudeJson = S["EtudeJsonOut"];
/** Frais de gestion et éco-participation : montants, règle effective de chacun (§15.39) et
 *  base de leur calcul. */
export type FraisEtude = S["FraisOut"];
export type LigneFrais = S["LigneFraisOut"];
export type SaisieFrais = S["SaisieFraisIn"];
export type FraisSaisis = S["FraisIn"];
export type ModeFrais = SaisieFrais["mode"];
/** Taux de rétribution des intervenants, avec les seuils usuels servis par le serveur. */
export type FenetreRetribution = S["FenetreRetributionOut"];
export type TauxRetribution = S["TauxRetributionOut"];
/** Correction d'incohérence proposée pour une transaction (§5.1.1), libellé rédigé. */
export type CorrectionEtude = S["CorrectionEtudeOut"];
/** Schéma normatif versionné du JSON d'étude (MET-07), en version 6 : intervenants des
 *  phases, JEH par intervenant, taux de rétribution, bloc Phasage, identité complète, bloc
 *  `sync` absent tant qu'aucune synchronisation HubSpot n'a eu lieu. */
export type EtudeJsonPayload = S["EtudeJsonV7"];
/** Corps de la SIMULATION : le payload seul — le serveur n'écrit rien (MET-17). */
export type EtudeJsonSimulationEcriture = S["EtudeJsonIn"];
/** Corps de l'ÉCRITURE : le payload et la confirmation, que le serveur exige (MET-17). */
export type EtudeJsonEcriture = S["EtudeJsonEditionIn"];
/** Ce que l'enregistrement produirait, sans rien écrire (MET-17) : le payload validé et
 *  recalculé, les incohérences qu'il créerait, et les sources dont le contrôle n'a pas
 *  pu être fait — une liste d'incohérences vide n'y a pas le même sens. */
export type SimulationEtudeJson = S["SimulationEditionJsonOut"];
/** Incohérence annoncée — qu'une édition créerait, qu'une correction de la génération vient
 *  de créer, ou ouverte et refusant la génération d'un aperçu : même vocabulaire qu'une
 *  incohérence ouverte, message déjà rédigé par le serveur. */
export type IncoherencePrevue = S["IncoherencePrevue"];
/** Intervenant du bloc Personnes : identifiant de contact et taux de rétribution (§5.4.5). */
export type IntervenantEtude = S["Intervenant"];
/** Livrables et éléments à fournir par le client : deux types DISTINCTS au
 *  contrat (sémantiques opposées), une seule forme d'affichage. */
export type ElementEtude = S["Livrable"] | S["ElementClient"];
export type ParamsEtudes = Query<"lister_etudes_api_v1_etudes_get">;
/** Colonnes triables de la liste des études (`?tri=`), telles que le serveur les accepte. */
export type TriEtudes = NonNullable<ParamsEtudes["tri"]>;
/** CE (convention d'étude), CC (convention cadre), BC (bon de commande) — cahier §5.1.1. */
export type TypeContrat = Etude["type_contrat"];
export type EtudeCreation = S["TransactionHubSpotIn"];
/** Intervenants cités par les JSON d'étude, nommés depuis HubSpot : options du filtre
 *  `intervenant` de la liste des études. */
export type IntervenantsConnus = S["IntervenantsConnus"];
export type IntervenantConnu = S["IntervenantConnu"];
/** Clients du JSON d'une étude, nommés depuis HubSpot : carte « Personnes » de l'Aperçu. */
export type ClientsConnus = S["ClientsConnus"];
export type ClientConnu = S["ClientConnu"];

/* -- Incohérences étude ↔ transaction (§5.1.1) ---------------------------- */

export type Incoherence = S["IncoherenceOut"];
/** Correction d'une incohérence dans le contenu : libellé du bouton, éléments, phases à
 *  reprendre. */
export type ReparationContenu = S["ReparationContenuOut"];
/** Ce que l'éditeur ouvre : une liste, et un rang à partir de 0 (`null` : la liste entière). */
export type ElementACorriger = S["ElementACorrigerOut"];
export type LigneComparaison = S["LigneComparaison"];
export type ParamsIncoherences = Query<"lister_incoherences_api_v1_incoherences_get">;
export type TriIncoherences = NonNullable<ParamsIncoherences["tri"]>;
/** Bilan de « Vérifier les transactions » : études dont la transaction a disparu de HubSpot. */
export type VerificationTransactions = S["VerificationTransactionsOut"];

/* -- Documents ------------------------------------------------------------ */

/** Document tel que le sert l'explorateur : porte les statuts atteignables depuis le sien,
 *  calculés par la machine à états du serveur — l'interface ne la recopie pas. */
export type Document = S["DocumentGestionOut"];
export type StatutDocument = Document["statut"];
export type DocumentStatutEcriture = S["DocumentStatutIn"];
/** Livrable que désigne un document de livrable (PVFR, MET-20) : numéro L<n> et nom, servis. */
export type LivrableDesigne = S["LivrableDesigneOut"];
export type DocumentLivrableEcriture = S["DocumentLivrableIn"];
export type DocumentNomEcriture = S["DocumentNomIn"];
export type ParamsDocuments = Query<"lister_documents_api_v1_documents_get">;
/** Signature électronique d'un document (SIG-09) : dernier envoi, suivi et actions possibles. */
export type SignatureDocument = S["SignatureDocumentOut"];
/** Action de signature qu'un écran propose, si et seulement si le serveur la sert. */
export type ActionSignature = SignatureDocument["actions"][number];
/** Signataires d'un envoi, avant confirmation (SIG-02, SIG-04). */
export type ApercuSignature = S["ApercuSignatureOut"];
export type TriDocuments = NonNullable<ParamsDocuments["tri"]>;
/** Type d'avenant générable sur un document signé : la seule source de « + → Faire un
 *  avenant » (§15.14). */
export type TypeAvenant = S["TypeAvenantOut"];

/* -- Génération des documents (§5.5) -------------------------------------- */

/** Ce que la génération produirait, SANS rien créer : données manquantes et régénération
 *  qui attend. L'écran de vérité avant de générer (GEN-04). */
export type ApercuGeneration = S["ApercuGenerationOut"];
/** Une donnée qu'une balise attendait : son libellé, sa provenance et la phrase qui dit
 *  OÙ la corriger, toutes rédigées par le serveur (GEN-04). */
export type DonneeManquante = S["DonneeManquanteOut"];
/** Ce que la génération ferait d'un document de même type déjà présent (GEN-06). */
export type Regeneration = S["RegenerationOut"];
/** Ce que la fenêtre de génération demande, décidé par le serveur (§5.7) : l'écran rend
 *  chaque demande selon sa `sorte`, sans rien décider. */
export type DemandeGeneration = ApercuGeneration["demandes"][number];
export type DemandeIntervenant = S["DemandeIntervenantOut"];
export type DemandeLivrable = S["DemandeLivrableOut"];
export type DemandeSignataire = S["DemandeSignataireOut"];
export type DemandeConfirmation = S["DemandeConfirmationOut"];
/** GEN-19 — les photos de membres que le template attend et qu'ETIC Members n'a pas. */
export type DemandeSansPhoto = S["DemandeSansPhotoOut"];
/** GEN-17 — les phases à corriger, pré-remplies du JSON, et les intervenants entre qui
 *  répartir leurs JEH. */
export type DemandePhases = S["DemandePhasesOut"];
/** GEN-17 — les livrables à corriger (ajouter, retirer, réordonner), pré-remplis du JSON. */
export type DemandeLivrables = S["DemandeLivrablesOut"];
export type PhaseACorriger = S["PhaseACorrigerOut"];
/** Un livrable de l'éditeur : son `id` (MET-20) se renvoie tel quel, jamais affiché. */
export type LivrableACorriger = S["LivrableACorrigerOut"];
export type OptionPhase = S["OptionPhaseOut"];
/** GEN-17 — les éléments à fournir par le client à corriger, avec leurs phases (GEN-16). */
export type DemandeElementsClient = S["DemandeElementsClientOut"];
export type ElementClientACorriger = S["ElementClientACorrigerOut"];
/** Ce que l'éditeur des phases, des livrables et des éléments client renvoie — fenêtre de
 *  génération (GEN-17) comme aperçu de l'analyse de phasage (PHA-06). Une liste omise n'est
 *  pas touchée. */
export type CorrectionsEcriture = Pick<
  S["CorrectionGenerationIn"],
  "phases" | "livrables" | "elements_client"
>;
/** Ce que l'aperçu d'une analyse renvoie : les listes de l'éditeur, ou la synthèse, que seule
 *  l'analyse corrige (PHA-10) — ou, sur une convention cadre, sa synthèse et son type de client,
 *  envoyés entiers. */
export type CorrectionAnalyseEcriture = S["CorrectionAnalyseIn"];
export type SyntheseCorrigee = S["SyntheseCorrigeeIn"];
export type ConventionCadreCorrigee = S["ConventionCadreCorrigeeIn"];
export type PhaseCorrigee = S["PhaseCorrigeeIn"];
export type LivrableCorrige = S["LivrableCorrigeIn"];
export type ElementClientCorrige = S["ElementClientCorrigeIn"];
export type CorrectionGenerationEcriture = S["CorrectionGenerationIn"];
/** Réponse de l'enregistrement d'une correction : l'aperçu recalculé et les incohérences
 *  créées, annoncées (MET-17). */
export type CorrectionGeneration = S["CorrectionGenerationOut"];
/** GEN-17 hors génération — ce que « Corriger le contenu » de la fiche pré-remplit, `null`
 *  sans phase à corriger ; son écriture, et sa réponse (listes relues, incohérences créées). */
export type ContenuCorrigeable = S["ContenuCorrigeableOut"];
export type CorrectionContenuEcriture = S["CorrectionContenuIn"];
export type CorrectionContenu = S["CorrectionContenuOut"];
/** Acompte d'une PC, CE ou BC (GEN-18) : il s'enregistre à part, avant la génération. */
export type DemandeAcompte = S["DemandeAcompteOut"];
/** Corps de l'enregistrement de l'acompte : la cible de l'aperçu, plus le choix. */
export type AcompteGeneration = S["AcompteGenerationIn"];
/** Type de client, particulier ou entreprise (GEN-14) : il s'enregistre à part, avant la
 *  génération. */
export type DemandeTypeClient = S["DemandeTypeClientOut"];
export type TypeClient = DemandeTypeClient["type_client"];
/** Corps de l'enregistrement du type de client : la cible de l'aperçu, plus le choix. */
export type TypeClientGeneration = S["TypeClientGenerationIn"];
/** Lignes de recette de l'échéancier (GEN-13) : le choix de l'étude, enregistré à part, avant
 *  la génération. */
export type DemandeRecettes = S["DemandeRecettesOut"];
/** Corps de l'enregistrement des recettes : la cible de l'aperçu, plus le choix. */
export type RecettesGeneration = S["RecettesGenerationIn"];
/** Description et objectifs d'une convention cadre, qui n'a pas de phasage (GEN-20) : ils
 *  s'enregistrent à part, avant la génération. */
export type DemandeSyntheseCc = S["DemandeSyntheseCcOut"];
/** Corps de l'enregistrement de la synthèse d'une CC : la cible de l'aperçu, plus la saisie. */
export type SyntheseCcGeneration = S["SyntheseCcGenerationIn"];
/** Corps de la simulation : l'étude, le type et, pour un document intervenant, la personne. */
export type GenerationSimulation = S["GenerationIn"];
/** Corps de la génération : la simulation, plus la confirmation qu'exige la régénération
 *  d'un document envoyé ou signé (GEN-06) et, quand l'aperçu le demande, l'accord de générer
 *  sans une photo (GEN-19), ou de générer malgré des données manquantes (GEN-21) — omis
 *  sinon, comme le permet leur défaut côté serveur. */
export type GenerationEcriture = Omit<S["GenerationConfirmeeIn"], "sans_photo" | "forcer"> &
  Partial<Pick<S["GenerationConfirmeeIn"], "sans_photo" | "forcer">>;
/** Le document généré, et ce qu'une génération aboutie laisse à reprendre à la main. */
export type DocumentGenere = S["DocumentGenereOut"];
/** Une diapositive à reprendre (GEN-12) : le message, rédigé par le serveur, s'affiche tel quel. */
export type AvertissementGeneration = S["AvertissementGenerationOut"];

/* -- Analyse du phasage technique ----------------------------------------- */

/** Ce qu'une étude a comme analyse — ou rien. `analyse: null` n'est pas une erreur :
 *  c'est une étude qui n'a jamais reçu de phasage. */
export type EtatPhasage = S["EtatPhasageOut"];
/** État d'une analyse, forme UNIQUE servie par toutes les routes de phasage : un écran
 *  qui sait l'afficher après un dépôt sait l'afficher après une revérification. */
export type AnalysePhasage = S["AnalyseOut"];
/** État machine d'une analyse (`en_cours`, `prete`…) ; son libellé accentué voyage à
 *  côté (`etat_libelle`), rédigé par le serveur. */
export type EtatAnalyse = AnalysePhasage["etat"];
/** Champ que le document ne dit pas : `champ` est un chemin pointé dans le résultat
 *  (`phases[0].date_debut`), `element_libelle` sa traduction rédigée par le serveur. */
export type ManquePhasage = S["ManqueOut"];
/** Écart avec la transaction : code, libellé et les deux valeurs comparées
 *  (`etic_docs`, `hubspot`), rédigés par le serveur. */
export type EcartPhasage = S["EcartOut"];
/** Le contexte de l'étude du lien de dépôt, lu sans consommer le jeton (PHA-01). */
export type ContexteDepot = S["ContexteDepotOut"];
/** Corps de cette lecture : le seul jeton du lien. */
export type JetonDepotEcriture = S["JetonDepotIn"];
/** Corps de « compléter » : le contexte seul, 1 à 4000 caractères (PHA-05). */
export type ContexteEcriture = S["ContexteIn"];
/** L'aperçu d'une analyse prête : le payload que l'application écrirait. Les intervenants
 *  n'y sont que des identifiants de contact, nommés depuis HubSpot à l'affichage. */
export type ApercuPhasage = S["ApercuOut"];
/** Ce que l'application d'une analyse changera : différences par bloc, propriétés HubSpot mises
 *  à jour, avertissement sur le montant, tous rédigés par le serveur. */
export type ChangementsPhasage = S["ChangementsOut"];
export type DifferencesBloc = S["DifferencesBlocOut"];
/** Une propriété de la transaction que l'application mettra à jour, valeurs rédigées. */
export type ProprieteMiseAJour = S["ProprieteMiseAJourOut"];
/** Un document de l'étude qui peut être la source d'une analyse (PC, CE ou BC). */
export type DocumentAnalysable = S["DocumentAnalysableOut"];
/** Résultat d'une analyse incomplète, trous compris : ce que l'éditeur pré-remplit. */
export type ResultatAnalyse = S["ResultatAnalyseOut"];
/** Corps du lancement d'une analyse depuis un document de l'étude. */
export type LancementDocumentEcriture = S["LancementDocumentIn"];
/** Nature d'une source d'analyse : phasage, ou PC, CE, BC. */
export type NatureSource = AnalysePhasage["source"];
/** De quoi saisir la répartition des JEH quand la transaction a plusieurs intervenants
 *  (PHA-05) : leurs identifiants de contact, et chaque phase avec sa répartition connue. */
export type RepartitionPhasage = S["RepartitionOut"];
/** Corps de « répartir » : une liste par phase, dans l'ordre des phases. */
export type RepartitionEcriture = S["RepartitionIn"];

/* -- Référentiel ---------------------------------------------------------- */

export type TypeDocument = S["TypeDocumentOut"];
export type FamilleDocument = TypeDocument["famille"];
export type RoleDestinataire = TypeDocument["role_destinataire"];
export type TypeDocumentCreation = S["TypeDocumentCreationIn"];
export type TypeDocumentMaj = S["TypeDocumentMajIn"];
/** Place d'un type parmi les avenants, réglée en une fois : il en reçoit (et lesquels), il en
 *  est un (et de quoi), ou ni l'un ni l'autre. */
export type AvenantsTypeEcriture = S["AvenantsTypeIn"];

/* -- Balises (référentiel partagé par les types) --------------------------- */

export type Balise = S["BaliseOut"];
export type BaliseEcriture = S["BaliseIn"];
/** Balises qu'un type emploie, en remplacement intégral. */
export type BalisesTypeEcriture = S["BalisesTypeIn"];
/** Format de rendu d'une balise : texte, montant, date ou liste. */
export type FormatBalise = Balise["format"];
/** D'où vient l'information qu'une balise affiche (transaction, client, phasage…). */
export type ProvenanceBalise = S["ProvenanceOut"]["cle"];
/** Provenances, données préparées par ETIC Docs et formats d'une propriété HubSpot. */
export type SourcesBalises = S["SourcesBalisesOut"];
/** Une donnée préparée par ETIC Docs : le chemin à enregistrer, son libellé lisible, sa
 *  provenance et les formats qu'elle admet. Le catalogue fait foi. */
export type SourceBalise = S["SourceBaliseOut"];
/** Une propriété du portail HubSpot, proposable comme source d'une balise. */
export type ProprieteHubSpot = S["ProprieteHubSpotOut"];
/** Balises écrites dans le template d'un type, confrontées au référentiel. */
export type BalisesTemplate = S["BalisesTemplateOut"];
/** Un template proposable pour un type : ce qu'il faut pour l'afficher (nom, format) et
 *  l'enregistrer (identifiant Drive). Le Drive fait autorité sur la liste (ADM-03). */
export type TemplateDrive = S["TemplateDriveOut"];
/** Le dossier « ETIC Docs/Templates », à ouvrir dans le Drive. */
export type DossierTemplates = S["DossierTemplatesOut"];
export type ParamsTypesDocument = Query<"lister_types_api_v1_types_document_get">;

/* -- Paramètres et audit -------------------------------------------------- */

export type Parametre = S["ParametreOut"];
export type ParametreEcriture = S["ParametreMajIn"];
export type EssaiCanalAlertes = S["EssaiCanalAlertesIn"];
/** Une clé du registre des réglages : son défaut, ses bornes, son refus (ADM-04). */
export type ReglageParametre = S["ReglageOut"];
/** Un modèle d'IA accessible à la clé enregistrée, lu chez le fournisseur (ADM-04). */
export type ModeleIA = S["ModeleIAOut"];
/** Noms propres au portail HubSpot (§15.12) : la correspondance entière, et ce que
 *  son enregistrement n'a pas pu vérifier. */
export type CorrespondanceHubSpot = S["CorrespondanceHubSpotOut"];
export type EntreeCorrespondance = S["EntreeCorrespondanceOut"];
export type CategorieCorrespondance = EntreeCorrespondance["categorie"];
export type CorrespondanceEcriture = S["CorrespondanceHubSpotIn"];
export type VerificationCorrespondance = S["VerificationCorrespondanceOut"];
/** Options du portail des listes de choix réglables, par clé de l'entrée de la propriété. */
export type OptionsCorrespondance = S["OptionsCorrespondanceOut"];
export type OptionPortail = S["OptionPortailOut"];
/** Un texte donné à l'IA : son défaut, celui en vigueur, et s'il a été modifié. */
export type PromptIA = S["PromptIAOut"];
export type PromptIAEcriture = S["PromptIAIn"];
export type EvenementAudit = S["EvenementAuditOut"];
export type ActeurAudit = S["ActeurAuditOut"];
export type ParamsAudit = Query<"lister_evenements_api_v1_audit_get">;
export type TriAudit = NonNullable<ParamsAudit["tri"]>;
/** Journal des erreurs (ADM-07) : une erreur, ses occurrences et son marquage « traitée ». */
export type ErreurJournal = S["ErreurOut"];
export type ParamsErreurs = Query<"lister_erreurs_api_v1_erreurs_get">;
export type TriErreurs = NonNullable<ParamsErreurs["tri"]>;
export type NiveauErreur = ErreurJournal["niveau"];
export type DomaineErreur = ErreurJournal["domaine"];
export type ServiceErreur = NonNullable<ErreurJournal["service"]>;
export type TraitementErreurs = S["TraitementErreursIn"];
export type BilanTraitementErreurs = S["TraitementErreursOut"];
