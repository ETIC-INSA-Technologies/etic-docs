/**
 * SEUL point d'acces reseau de la carte.
 *
 * AUTH-03 / NFR-01 : tous les appels passent par `hubspot.fetch()`. HubSpot relaie la requete
 * depuis ses serveurs, y appose la signature v3 (`X-HubSpot-Signature-v3`,
 * `X-HubSpot-Request-Timestamp`) et l'identite de l'utilisateur (`userId`, `userEmail`,
 * `portalId`, `appId` en parametres de requete) ; le backend verifie la signature AVANT tout
 * traitement metier. La carte ne detient donc **aucune cle d'API, aucun jeton, aucun secret**,
 * et aucun autre canal reseau n'est utilise (pas de `fetch` global, pas de XHR).
 *
 * Consequence a ne pas perdre de vue : l'identite transmise au backend est celle que HubSpot
 * signe, pas celle que la carte declare. Rien de ce qui est lu dans `context` cote carte ne doit
 * servir a une decision d'autorisation — le serveur fait autorite (ARCHITECTURE.md §5.1).
 */

import { hubspot, logger } from '@hubspot/ui-extensions';

import type {
  CorrectionsEnvoyees,
  ElementClientCorrige,
  LivrableCorrige,
  PhaseCorrigee,
} from '../commun/corrections.ts';
import { BASE_API_CARTE } from '../config.ts';
import {
  CODE_CONFLICT,
  CODE_CONTRACT_TYPE_MISMATCH,
  CODE_REPONSE_ILLISIBLE,
  CODE_STUDY_NUMBER_MISMATCH,
  CODE_VALIDATION_ERROR,
  ECART_REPARTITION_A_SAISIR,
  RAISON_AVENANT_CONCURRENT,
  RAISON_BROUILLON_CONCURRENT,
  RAISON_BROUILLON_MODIFIE,
  RAISON_CORRECTION_INCOHERENTE,
  RAISON_DONNEES_MANQUANTES,
  RAISON_ETUDE_INCOHERENTE,
  RAISON_NUMERO_INTERVENANT_CONCURRENT,
  TYPE_CONFIRMATION_REQUISE,
  type AcompteClient,
  type ActionSignature,
  type AnalysePhasage,
  type ApercuGeneration,
  type ApercuSignature,
  type CanalSlack,
  type CibleGeneration,
  type ContenuEtudeCarte,
  type ContexteCarte,
  type CorrectionCarte,
  type CorrectionContenuCarte,
  type CorrectionGeneration,
  type DonneeManquante,
  type DossierDrive,
  type EnveloppeErreur,
  type EtatPhasage,
  type FenetreRetribution,
  type FraisEtude,
  type JehIntervenant,
  type LienCanalSlack,
  type LienDepot,
  type ResumeCarte,
  type TypeClient,
} from './types.ts';

/**
 * Erreur normalisee de l'API. `code` est le code metier stable du backend
 * (ARCHITECTURE.md §3.3) : c'est sur lui, jamais sur le message, que la carte branche son
 * comportement (AUTH-05, MET-14, MET-15, NFR-06).
 */
export class ErreurApi extends Error {
  readonly statut: number;
  readonly code: string;
  readonly details: Record<string, unknown> | null;

  constructor(
    statut: number,
    code: string,
    message: string,
    details: Record<string, unknown> | null,
  ) {
    super(message);
    this.name = 'ErreurApi';
    this.statut = statut;
    this.code = code;
    this.details = details;
  }
}

/**
 * Toute defaillance devient une `ErreurApi` : aucun ecran de la carte n'affiche d'erreur brute
 * (NFR-06). Une exception qui n'en est pas une est un defaut de la carte : sa cause va au
 * `logger` du SDK, jamais a l'ecran.
 *
 * Vit ici, avec les erreurs de l'API, parce que chaque hook d'ecriture en a besoin : la garder
 * privee dans un hook la ferait recopier dans le suivant.
 */
export function normaliserErreur(cause: unknown): ErreurApi {
  if (cause instanceof ErreurApi) {
    return cause;
  }
  logger.error(
    `[ETIC Docs] erreur inattendue de la carte : ${
      cause instanceof Error ? cause.message : String(cause)
    }`,
  );
  return new ErreurApi(
    0,
    CODE_REPONSE_ILLISIBLE,
    'Erreur inattendue de la carte.',
    null,
  );
}

/**
 * Vrai si le refus tient a une incoherence entre l'etude et sa transaction (MET-10, MET-15) :
 * transaction renommee, type de contrat contradictoire, ou action refusee sur une etude
 * incoherente. Le serveur vient de consigner l'incoherence : la carte relit son contexte pour
 * afficher le bandeau et retirer ses ecritures, au lieu d'attendre le rechargement de la fiche.
 */
export function refusPourIncoherence(erreur: ErreurApi): boolean {
  return (
    erreur.code === CODE_STUDY_NUMBER_MISMATCH ||
    erreur.code === CODE_CONTRACT_TYPE_MISMATCH ||
    (erreur.code === CODE_CONFLICT &&
      erreur.details?.raison === RAISON_ETUDE_INCOHERENTE)
  );
}

/**
 * Vrai si le refus d'une generation dit que l'etude a bouge depuis l'apercu : le brouillon a
 * remplacer a change, une generation concurrente (meme document, avenant, numero
 * d'intervenant), l'etude est devenue incoherente, ou le document est passe a « envoye » ou
 * « signe » (confirmation requise, GEN-06), ou une photo de contact ETIC a disparu (meme type de
 * refus sur `sans_photo`, GEN-19). La fenetre resimule alors, pour montrer l'apercu a jour — ses
 * demandes de confirmation et de photo comprises. Un autre refus garde l'apercu : il ne dit rien
 * de plus que lui.
 */
export function refusARevoir(erreur: ErreurApi): boolean {
  const raison = erreur.details?.raison;
  if (
    erreur.code === CODE_CONFLICT &&
    (raison === RAISON_BROUILLON_MODIFIE ||
      raison === RAISON_BROUILLON_CONCURRENT ||
      raison === RAISON_AVENANT_CONCURRENT ||
      raison === RAISON_NUMERO_INTERVENANT_CONCURRENT ||
      raison === RAISON_ETUDE_INCOHERENTE)
  ) {
    return true;
  }
  return refusDeType(erreur, TYPE_CONFIRMATION_REQUISE);
}

/** Vrai si le refus porte sur un champ, du type `type` (`details.errors[].type`). */
export function refusDeType(erreur: ErreurApi | null, type: string): boolean {
  const erreurs = erreur?.details?.errors;
  return (
    erreur?.code === CODE_VALIDATION_ERROR &&
    Array.isArray(erreurs) &&
    erreurs.some(
      (entree) =>
        typeof entree === 'object' &&
        entree !== null &&
        (entree as Record<string, unknown>).type === type,
    )
  );
}

/**
 * Vrai si le refus d'une correction de la fenetre de generation (GEN-17) dit que sa repartition
 * omet un intervenant ajoute dans HubSpot pendant que la fenetre etait ouverte
 * (`correction_incoherente`, ecart `repartition_a_saisir`) : rien n'est ecrit, et la correction
 * relance l'apercu, qui ajoute l'intervenant a l'editeur. Lu par `useGeneration.corriger`
 * seulement — tout autre refus de la correction garde l'apercu.
 */
export function refusRepartitionASaisir(erreur: ErreurApi): boolean {
  const ecarts = erreur.details?.ecarts;
  return (
    erreur.code === CODE_CONFLICT &&
    erreur.details?.raison === RAISON_CORRECTION_INCOHERENTE &&
    Array.isArray(ecarts) &&
    ecarts.includes(ECART_REPARTITION_A_SAISIR)
  );
}

/**
 * Donnees manquantes portees par un refus de generation (`409 donnees_manquantes`), ou une liste
 * vide. Le refus porte exactement ce que porte l'apercu : la fenetre les affiche de la meme
 * facon. Une entree mal formee est ignoree plutot que de faire echouer l'affichage (NFR-06).
 */
export function donneesManquantesDuRefus(erreur: ErreurApi): DonneeManquante[] {
  if (
    erreur.code !== CODE_CONFLICT ||
    erreur.details?.raison !== RAISON_DONNEES_MANQUANTES
  ) {
    return [];
  }
  const entrees = erreur.details.donnees_manquantes;
  if (!Array.isArray(entrees)) {
    return [];
  }
  return entrees.filter(
    (entree): entree is DonneeManquante =>
      typeof entree === 'object' &&
      entree !== null &&
      typeof (entree as Record<string, unknown>).libelle === 'string' &&
      typeof (entree as Record<string, unknown>).message === 'string',
  );
}

/** Timeout par requete. `hubspot.fetch` plafonne a 120 000 ms ; le defaut du SDK est 15 000 ms. */
const TIMEOUT_MS = 15_000;

/**
 * Timeout des routes de **generation** (HUB-08 a HUB-10).
 *
 * NFR-10 accorde 60 s a une generation : elle resynchronise l'etude (MET-10), copie un template
 * Google, remplace ses balises et — pour un export — produit le PDF. Les 15 s du defaut du SDK
 * feraient echouer la carte sur une generation que le serveur mene pourtant a bien, et un
 * `hubspot.fetch` interrompu ne dit pas au backend d'annuler : le document existerait sans que
 * l'utilisateur le sache. 90 s laissent la marge de NFR-10 sous le plafond de 120 s du SDK.
 *
 * Le prennent les routes de la generation (simulation et saisies de sa fenetre comprises),
 * l'export PDF, l'envoi en signature, qui exporte le PDF, l'analyse d'un document de l'étude,
 * qui l'exporte aussi, et l'application d'une analyse, qui écrit lignes et montants dans HubSpot.
 */
const TIMEOUT_GENERATION_MS = 90_000;

/**
 * Au-dela de cette duree, un appel est journalise en avertissement « lent ». Le serveur fixe
 * le seuil de journalisation (`seuil_lent_ms` de son releve) : abaisse (0 dans l'environnement
 * de test), chaque appel est journalise, en information sous ce seuil-ci ; releve, il retarde
 * aussi l'avertissement.
 */
const SEUIL_APPEL_LENT_MS = 1_500;

/**
 * Releve du chronometrage que le serveur joint au corps de chaque reponse de la carte
 * (`backend/app/core/chronometrage.py`) : le relais de HubSpot ne rend pas les en-tetes.
 */
interface ReleveServeur {
  etapes: Record<string, number>;
  total_ms: number;
  requete: string | null;
  seuil_lent_ms: number;
}

/**
 * Retire du corps (muté) le releve du serveur et le rend, s'il est present et bien forme : la
 * suite de la carte ne voit jamais ce champ de transport.
 */
function extraireReleve(corps: unknown): ReleveServeur | null {
  if (typeof corps !== 'object' || corps === null || Array.isArray(corps)) {
    return null;
  }
  const objet = corps as Record<string, unknown>;
  const releve = objet.chronometrage as Partial<ReleveServeur> | undefined;
  delete objet.chronometrage;
  if (
    typeof releve !== 'object' ||
    releve === null ||
    typeof releve.total_ms !== 'number' ||
    typeof releve.seuil_lent_ms !== 'number'
  ) {
    return null;
  }
  return {
    etapes:
      typeof releve.etapes === 'object' && releve.etapes ? releve.etapes : {},
    total_ms: releve.total_ms,
    requete: typeof releve.requete === 'string' ? releve.requete : null,
    seuil_lent_ms: releve.seuil_lent_ms,
  };
}

/** « serveur 640 ms (signature 3, …), relais 180 ms ; requete <id> », ou son absence. */
function formaterReleve(releve: ReleveServeur | null, duree: number): string {
  if (!releve) {
    return 'releve du serveur non transmis';
  }
  const etapes = Object.entries(releve.etapes)
    .map(([etape, ms]) => `${etape} ${ms}`)
    .join(', ');
  const relais = Math.max(0, Math.round(duree - releve.total_ms));
  return `serveur ${releve.total_ms} ms (${etapes}), relais ${relais} ms ; requete ${releve.requete ?? 'inconnue'}`;
}

/**
 * Journalise la duree vue par la carte, jointe au releve du serveur : l'ecart entre les deux
 * est le cout du relais HubSpot, c'est ce qui permet de savoir ou chercher.
 */
function journaliserDuree(
  methode: Methode,
  chemin: string,
  duree: number,
  statut: number,
  releve: ReleveServeur | null,
): void {
  const seuil = releve?.seuil_lent_ms ?? SEUIL_APPEL_LENT_MS;
  if (duree < seuil) {
    return;
  }
  // Un seuil abaissé (test) ajoute des `info` ; relevé, il retarde aussi l'avertissement.
  const lent = duree >= Math.max(seuil, SEUIL_APPEL_LENT_MS);
  const message = `[ETIC Docs] ${methode} ${chemin}${lent ? ' lent' : ''} : ${duree} ms vus par la carte (statut ${statut}) ; ${formaterReleve(releve, duree)}`;
  if (lent) {
    logger.warn(message);
  } else {
    logger.info(message);
  }
}

type Methode = 'GET' | 'POST';

interface OptionsAppel {
  methode?: Methode;
  corps?: Record<string, unknown>;
  parametres?: Record<string, string | number | null | undefined>;
  /** Defaut : `TIMEOUT_MS`. Seules les routes de generation l'allongent (voir ci-dessus). */
  timeout?: number;
}

function construireUrl(
  chemin: string,
  parametres?: OptionsAppel['parametres'],
): string {
  const url = `${BASE_API_CARTE}${chemin}`;
  if (!parametres) {
    return url;
  }
  const paires = Object.entries(parametres)
    .filter(
      ([, valeur]) => valeur !== null && valeur !== undefined && valeur !== '',
    )
    .map(
      ([cle, valeur]) =>
        `${encodeURIComponent(cle)}=${encodeURIComponent(String(valeur))}`,
    );
  return paires.length > 0 ? `${url}?${paires.join('&')}` : url;
}

/**
 * Extrait l'enveloppe d'erreur du backend. Une reponse illisible (HTML d'un reverse proxy,
 * corps vide, 502 du proxy HubSpot) ne doit jamais faire planter la carte : on retombe sur un
 * code local explicite plutot que de propager une erreur brute (NFR-06).
 */
function lireErreur(statut: number, contenu: unknown): ErreurApi {
  const erreur = (contenu as EnveloppeErreur | undefined)?.error;
  return new ErreurApi(
    statut,
    erreur?.code ?? CODE_REPONSE_ILLISIBLE,
    erreur?.message ?? 'Le service ETIC Docs n’a pas pu être contacté.',
    erreur?.details ?? null,
  );
}

/** Corps JSON de la réponse, `undefined` s'il est illisible (vide, HTML d'un proxy…). */
async function lireCorps(reponse: Response): Promise<unknown> {
  try {
    return (await reponse.json()) as unknown;
  } catch {
    return undefined;
  }
}

async function appeler<T>(
  chemin: string,
  options: OptionsAppel = {},
): Promise<T> {
  const { methode = 'GET', corps, parametres, timeout = TIMEOUT_MS } = options;

  let reponse: Response;
  let contenu: unknown;
  const debut = Date.now();
  try {
    reponse = await hubspot.fetch(construireUrl(chemin, parametres), {
      method: methode,
      timeout,
      ...(corps ? { body: corps } : {}),
    });
    contenu = await lireCorps(reponse);
  } catch (cause) {
    // Echec avant meme d'obtenir une reponse : timeout, URL absente de `permittedUrls.fetch`,
    // indisponibilite du proxy. Traite comme une indisponibilite de service (NFR-06).
    //
    // La cause technique (message de `hubspot.fetch`, en anglais et parfois porteur de l'URL)
    // ne va **qu'au `logger`** du SDK : l'administrateur la retrouve dans la console et dans la
    // fiche de l'app privee (app.hubspot.com/private-apps/{portalId}/{appId}) ; l'utilisateur
    // ne voit qu'un message neutre. Sans cette trace, une URL absente de `permittedUrls.fetch`
    // et une panne du backend sont indiscernables cote support.
    // La duree distingue un delai depasse d'un refus immediat.
    logger.error(
      `[ETIC Docs] ${methode} ${chemin} injoignable apres ${Date.now() - debut} ms : ${
        cause instanceof Error ? cause.message : String(cause)
      }`,
    );
    throw new ErreurApi(
      0,
      CODE_REPONSE_ILLISIBLE,
      'Le service ETIC Docs est injoignable.',
      null,
    );
  }

  journaliserDuree(
    methode,
    chemin,
    Date.now() - debut,
    reponse.status,
    extraireReleve(contenu),
  );

  if (!reponse.ok) {
    const erreur = lireErreur(reponse.status, contenu);
    // Un 4xx est un refus attendu du backend — droits insuffisants, compte non lie, nom de
    // transaction non conforme. Le journaliser en `error` noierait les vraies pannes : le
    // premier affichage de la carte par un nouvel utilisateur produit legitimement un 401
    // `account_link_required` (AUTH-05). Seul un 5xx est une panne.
    const message = `[ETIC Docs] ${methode} ${chemin} -> ${erreur.statut} (${erreur.code})`;
    if (erreur.statut >= 500) {
      logger.error(message);
    } else {
      logger.warn(message);
    }
    throw erreur;
  }

  if (contenu === undefined) {
    logger.error(
      `[ETIC Docs] ${methode} ${chemin} -> corps de reponse illisible (statut ${reponse.status})`,
    );
    throw new ErreurApi(
      reponse.status,
      CODE_REPONSE_ILLISIBLE,
      'Réponse illisible du service ETIC Docs.',
      null,
    );
  }
  return contenu as T;
}

/**
 * Contexte de l'etude rattachee a la transaction (HUB-01 a HUB-06), **documents compris**.
 *
 * Tout ce que la carte affiche tient dans cette reponse : chaque `hubspot.fetch()` est relaye
 * par les serveurs de HubSpot et coute a lui seul une fraction de seconde, avant meme que le
 * backend ne reponde — enchainer deux appels doublait ce temps a chaque affichage. Seul
 * `chargerContexteEnBase` part avec lui, en parallele, pour un premier affichage.
 * Une transaction sans etude renvoie `200 { etude: null }` — un etat vide, pas une erreur.
 */
export function chargerContexte(hubspotDealId: string): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/contexte', {
    parametres: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Le meme contexte lu en base seule (`verifie: false`), demande en meme temps que
 * `chargerContexte` a l'ouverture : la carte s'affiche sans attendre les lectures HubSpot de la
 * verification de coherence, ecritures masquees jusqu'au contexte verifie.
 */
export function chargerContexteEnBase(
  hubspotDealId: string,
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/contexte', {
    parametres: { hubspot_deal_id: hubspotDealId, verifier: 'false' },
  });
}

/**
 * Apercu des documents de l'etude, seul appel de la carte de la barre laterale. Le serveur le lit
 * en base seule : il ne reinterroge pas HubSpot, que la carte d'etude interroge deja a la meme
 * ouverture de fiche. Sans etude : `200 { etude: null, documents: [] }`.
 */
export function chargerResume(hubspotDealId: string): Promise<ResumeCarte> {
  return appeler<ResumeCarte>('/resume', {
    parametres: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Les trois ecritures de la carte rendent, comme `chargerContexte`, le **contexte complet** : la
 * carte l'applique tel quel au lieu de le relire, soit un aller-retour relaye par HubSpot de
 * moins. Seul l'identifiant de transaction est envoye : ce que l'etude adopte (nom, type de
 * contrat, identifiant, contacts) est lu dans HubSpot par le serveur, jamais declare par la carte.
 */

/** Resynchronisation du JSON d'etude depuis HubSpot (HUB-04, MET-09). Action d'ecriture. */
export function resynchroniser(hubspotDealId: string): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/resynchroniser', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/** Cree l'etude de la transaction affichee (§5.1.1, etat vide HUB-06). Action d'ecriture. */
export function creerEtude(hubspotDealId: string): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/etudes', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Applique la correction proposee par le serveur (§5.1.1) : aligner l'etude sur sa transaction,
 * la rattacher a celle-ci, ou ecrire dans HubSpot. `action` est celle du bouton clique ; le
 * serveur recalcule les corrections et applique celle-la. Action d'ecriture.
 */
export function corriger(
  hubspotDealId: string,
  action: CorrectionCarte['action'],
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/corriger', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId, action: action },
  });
}

/**
 * Analyse du phasage technique (HUB-07, §5.6).
 *
 * Appel **séparé** de `chargerContexte`, et c'est voulu : l'aperçu d'une analyse prête projette
 * le JSON d'étude complet, travail que toutes les transactions paieraient s'il était embarqué
 * dans l'ouverture de la carte — y compris celles qui n'ont pas de phasage. La carte s'affiche
 * donc sans attendre cet appel (NFR-10) ; la section porte son propre indicateur.
 *
 * **Lecture** : `eticdocs.read` suffit. Un `read` voit l'état de l'analyse, ses manques et ses
 * écarts, et n'a accès à aucune des six actions ci-dessous (403).
 *
 * `analyse: null` n'est pas une erreur : l'étude n'a simplement pas encore reçu de phasage.
 */
export function chargerPhasage(hubspotDealId: string): Promise<EtatPhasage> {
  return appeler<EtatPhasage>('/phasage', {
    parametres: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Contenu en vigueur de l'étude — synthèse, phases, livrables, éléments à fournir par le client —
 * pour l'onglet Contenu, lu à son affichage. **Lecture** : `eticdocs.read` suffit.
 */
export function chargerContenu(
  hubspotDealId: string,
): Promise<ContenuEtudeCarte> {
  return appeler<ContenuEtudeCarte>('/contenu', {
    parametres: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * « Corriger » de l'onglet Contenu (GEN-17) : la correction de la fenêtre de génération, sans
 * document à générer. Écrit le JSON d'étude — et, pour les phases, lignes et montants dans
 * HubSpot —, puis rend le contenu relu et les incohérences créées. Une liste absente n'est pas
 * touchée, la synthèse non plus. Écriture : `eticdocs.write`.
 */
export function corrigerContenu(
  hubspotDealId: string,
  corrections: CorrectionsContenuEnvoyees,
): Promise<CorrectionContenuCarte> {
  return appeler<CorrectionContenuCarte>('/contenu/correction', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      hubspot_deal_id: hubspotDealId,
      phases: corrections.phases,
      livrables: corrections.livrables,
      elements_client: corrections.elements_client,
      synthese: corrections.synthese,
      confirmation: true,
    },
  });
}

/**
 * Dossier Drive de l'étude (INT-03), lien de l'onglet Documents. Appel **séparé** du contexte :
 * le dossier se cherche sur le Drive, recherche que l'ouverture de la carte n'attend pas.
 * `lien: null` : aucun document n'a encore été déposé, le dossier n'existe pas.
 */
export function chargerDossierDrive(
  hubspotDealId: string,
): Promise<DossierDrive> {
  return appeler<DossierDrive>('/dossier-drive', {
    parametres: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Les six actions de phasage rendent l'**état de l'analyse après l'action** (`AnalyseCarteOut`), que
 * la carte applique tel quel : une action ne coûte jamais un second aller-retour pour savoir ce
 * qu'elle a produit. Elles exigent `eticdocs.write` (AUTH-06) et portent la garde d'anti-rejeu
 * du backend (NFR-09) : une requête signée rejouée est refusée en 401.
 */

/**
 * Lien de dépôt du phasage (AUTH-09) : **usage unique**, courte durée, rattaché au membre qui
 * le demande et à cette étude. Le PDF ne transite pas par la carte (`hubspot.fetch` plafonne à
 * 1 Mo par requête, §4.5) : il est déposé sur la page qu'ouvre ce lien.
 */
export function demanderLienDepot(hubspotDealId: string): Promise<LienDepot> {
  return appeler<LienDepot>('/phasage/lien-depot', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Analyse d'un document de l'étude — PC, CE ou BC — choisi dans `documents_analysables` (PHA-08).
 * Le document n'est jamais modifié. Avec une analyse ouverte, `reprise` l'abandonne pour la
 * remplacer : sans lui, le serveur refuse (409). Les refus (format, taille, document absent du
 * Drive) arrivent avec leur message rédigé. `contexte` : celui de l'étude, renvoyé tel quel —
 * absent, le serveur l'effacerait. Timeout long : la route exporte le document en PDF (jusqu'à
 * 40 s) avant de répondre, comme l'export d'un document généré.
 */
export function lancerAnalyseDocument(
  hubspotDealId: string,
  documentId: number,
  reprise: boolean,
  contexte: string | null,
): Promise<AnalysePhasage> {
  return appeler<AnalysePhasage>('/phasage/document', {
    methode: 'POST',
    corps: {
      hubspot_deal_id: hubspotDealId,
      document_id: documentId,
      reprise,
      ...(contexte ? { contexte } : {}),
    },
    timeout: TIMEOUT_GENERATION_MS,
  });
}

/**
 * Première issue de l'attente (PHA-05) : recontrôler la cohérence du résultat **conservé** après
 * correction de HubSpot. Aucun appel au fournisseur d'IA — le travail déjà fait est re-jugé.
 */
export function reverifierPhasage(
  hubspotDealId: string,
): Promise<AnalysePhasage> {
  return appeler<AnalysePhasage>('/phasage/reverifier', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Quatrième issue de l'attente (PHA-05), quand la transaction a plusieurs intervenants : la
 * répartition des JEH saisie, une liste par phase, **dans l'ordre des phases servies** (`AnalysePhasage.repartition`). Un intervenant à
 * 0 JEH peut y figurer, il est ignoré. Le serveur range la saisie puis recontrôle sans appeler
 * l'IA ; une phase dont la somme ne tombe pas juste est refusée (422, le message la nomme).
 */
export function repartirPhasage(
  hubspotDealId: string,
  repartition: readonly (readonly JehIntervenant[])[],
): Promise<AnalysePhasage> {
  return appeler<AnalysePhasage>('/phasage/repartir', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId, phases: repartition },
  });
}

/**
 * Correction de l'aperçu d'une analyse, avant confirmation (PHA-06, PHA-10) : phases (et la
 * répartition de leurs JEH), livrables, éléments client ou synthèse — ou, sur l'analyse d'une
 * convention cadre, sa synthèse et son type de client (§5.6). Rien n'est écrit au JSON d'étude ;
 * une correction que la transaction contredit est refusée (409), l'analyse restant prête.
 */
export function corrigerPhasage(
  hubspotDealId: string,
  corrections: CorrectionAnalyseEnvoyee,
): Promise<AnalysePhasage> {
  return appeler<AnalysePhasage>('/phasage/corriger', {
    methode: 'POST',
    corps: {
      hubspot_deal_id: hubspotDealId,
      phases: corrections.phases,
      livrables: corrections.livrables,
      elements_client: corrections.elements_client,
      synthese: corrections.synthese,
      convention_cadre: corrections.convention_cadre,
    },
  });
}

/**
 * Deuxième issue de l'attente (PHA-05) : rendre au fournisseur le résultat conservé et le
 * document, éclairés par un contexte complémentaire de 4000 caractères au plus. L'analyse
 * repasse `en_cours` ; un texte plus long est refusé par le serveur (422) avant tout appel.
 *
 * Le paramètre ne s'appelle pas `contexte` pour que la clé du corps soit écrite en toutes
 * lettres : une abréviation d'objet masquerait ce que la carte envoie.
 */
export function completerPhasage(
  hubspotDealId: string,
  texte: string,
): Promise<AnalysePhasage> {
  return appeler<AnalysePhasage>('/phasage/completer', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId, contexte: texte },
  });
}

/**
 * Confirmation de PHA-06 : écrit les blocs de provenance phasage du JSON d'étude. Refusée
 * (409) si l'analyse n'est plus prête ou si un écart est apparu depuis — rien n'est alors écrit
 * et l'analyse retourne `en_attente`.
 */
export function appliquerPhasage(
  hubspotDealId: string,
): Promise<AnalysePhasage> {
  return appeler<AnalysePhasage>('/phasage/appliquer', {
    methode: 'POST',
    // Lignes et montants écrits dans HubSpot, puis resynchronisation (PHA-06).
    timeout: TIMEOUT_GENERATION_MS,
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Ferme l'analyse ouverte sans rien écrire : l'étude peut de nouveau en recevoir une. C'est la
 * première moitié de la troisième issue de PHA-05, « reprendre de zéro » — la seconde étant un
 * nouveau lien de dépôt.
 */
export function abandonnerPhasage(
  hubspotDealId: string,
): Promise<AnalysePhasage> {
  return appeler<AnalysePhasage>('/phasage/abandonner', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Generation des documents (HUB-08 a HUB-10, §5.5).
 *
 * Les trois routes sont des **ecritures** : `eticdocs.write` (AUTH-06), anti-rejeu (NFR-09) et
 * resynchronisation prealable (MET-10). La simulation aussi : elle resynchronise pour annoncer ce
 * que la generation ferait **maintenant**. Un `eticdocs.read` recoit 403 sur les trois, et la
 * carte ne lui propose donc aucune de ces actions.
 *
 * Elles prennent le timeout long (`TIMEOUT_GENERATION_MS`) : NFR-10 accorde 60 s a une
 * generation, la copie d'un template Google et l'export PDF passant par les API Google.
 */

/** Le corps commun des actions de generation : la transaction et la cible de l'apercu. */
function corpsCible(hubspotDealId: string, cible: CibleGeneration) {
  return {
    hubspot_deal_id: hubspotDealId,
    type_document_id: cible.type_document_id,
    hubspot_contact_id: cible.hubspot_contact_id,
    livrable_id: cible.livrable_id,
    signataire_contact_id: cible.signataire_contact_id,
    document_parent_id: cible.document_parent_id,
  };
}

/**
 * Aperçu d'une generation, **sans rien creer** (GEN-04, GEN-06) : le seul aller-retour
 * d'avant-clic. Rien ne doit etre genere avant d'etre passe par ici — c'est la simulation qui dit
 * si la generation est possible, ce qui manque, et si un document existant serait remplace.
 *
 * La reponse dit aussi ce que la fenetre doit demander (`demandes`, §5.7) : les designations s'y
 * repondent par la `cible` envoyee ici, la confirmation par celle de la generation.
 */
export function simulerGeneration(
  hubspotDealId: string,
  cible: CibleGeneration,
): Promise<ApercuGeneration> {
  return appeler<ApercuGeneration>('/generation/simulation', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      ...corpsCible(hubspotDealId, cible),
    },
  });
}

/**
 * Enregistre la fenetre d'acompte d'une PC, CE ou BC (GEN-18) — actif ou non, et son pourcentage
 * — avant la generation, et rend l'**apercu recalcule** de la meme cible : la carte remplace le
 * sien par celui-la, sans seconde simulation.
 */
export function enregistrerAcompte(
  hubspotDealId: string,
  cible: CibleGeneration,
  choix: ChoixAcompte,
): Promise<ApercuGeneration> {
  return appeler<ApercuGeneration>('/generation/acompte', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      ...corpsCible(hubspotDealId, cible),
      actif: choix.actif,
      pourcentage: choix.pourcentage,
    },
  });
}

/**
 * Enregistre la correction des phases et des livrables (GEN-17) avant la generation : le JSON
 * d'etude est ecrit, la reponse porte l'**apercu recalcule** et les incoherences creees, annoncees
 * (MET-17) ; l'apercu dit si la generation reste possible. Une liste absente n'est pas touchee.
 * La cible entiere accompagne le type (document d'origine, intervenant, livrable).
 */
export function corrigerAvantGeneration(
  hubspotDealId: string,
  cible: CibleGeneration,
  corrections: CorrectionsEnvoyees,
): Promise<CorrectionGeneration> {
  return appeler<CorrectionGeneration>('/generation/correction', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      ...corpsCible(hubspotDealId, cible),
      phases: corrections.phases,
      livrables: corrections.livrables,
      elements_client: corrections.elements_client,
      confirmation: true,
    },
  });
}

// Le corps de l'éditeur de corrections : défini par le modèle commun à la carte et à l'admin.
export type {
  CorrectionsEnvoyees,
  ElementClientCorrige,
  LivrableCorrige,
  PhaseCorrigee,
};

/** Ce que l'onglet Contenu renvoie (`CorrectionsContenuIn`) : les listes de l'éditeur, ou la
 * synthèse. */
export interface CorrectionsContenuEnvoyees extends CorrectionsEnvoyees {
  synthese?: SyntheseCorrigee;
}

/** Synthèse corrigée dans l'aperçu d'une analyse ou l'onglet Contenu (`SyntheseCorrigeeIn`) :
 * remplacée en entier, un champ `null` l'efface. */
export interface SyntheseCorrigee {
  description: string | null;
  objectifs: string | null;
  limites: string | null;
}

/**
 * L'aperçu d'une analyse de convention cadre corrigé (`ConventionCadreCorrigeeIn`, §5.6), envoyé
 * entier : la description (`null` : aucune), les objectifs, un par ligne, et le type de client
 * (`null` : non précisé).
 */
export interface ConventionCadreCorrigee {
  description: string | null;
  objectifs: string[];
  type_client: TypeClient | null;
}

/** Ce que l'aperçu d'une analyse renvoie (`CorrectionAnalyseIn`) : les listes de l'éditeur, ou
 * la synthèse, que seule l'analyse corrige — ou `convention_cadre` seule sur l'analyse d'une
 * CC. */
export interface CorrectionAnalyseEnvoyee extends CorrectionsEnvoyees {
  synthese?: SyntheseCorrigee;
  convention_cadre?: ConventionCadreCorrigee;
}

/**
 * Enregistre le type de client de l'etude (GEN-14) — particulier ou entreprise — avant la
 * generation, et rend l'**apercu recalcule** de la meme cible, comme l'acompte.
 */
export function enregistrerTypeClient(
  hubspotDealId: string,
  cible: CibleGeneration,
  typeClient: TypeClient,
): Promise<ApercuGeneration> {
  return appeler<ApercuGeneration>('/generation/type-client', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      ...corpsCible(hubspotDealId, cible),
      type_client: typeClient,
    },
  });
}

/**
 * Enregistre sur l'etude si l'echeancier dessine les lignes de recette (GEN-13), avant la
 * generation, et rend l'**apercu recalcule** de la meme cible, comme le type de client.
 */
export function enregistrerRecettes(
  hubspotDealId: string,
  cible: CibleGeneration,
  avecRecettes: boolean,
): Promise<ApercuGeneration> {
  return appeler<ApercuGeneration>('/generation/recettes', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      ...corpsCible(hubspotDealId, cible),
      recettes: avecRecettes,
    },
  });
}

/**
 * Enregistre la synthese d'une convention cadre (GEN-20) — description et objectifs — avant la
 * generation, et rend l'**apercu recalcule** de la meme cible, comme le type de client.
 */
export function enregistrerSyntheseCc(
  hubspotDealId: string,
  cible: CibleGeneration,
  synthese: SyntheseCcSaisie,
): Promise<ApercuGeneration> {
  return appeler<ApercuGeneration>('/generation/synthese-cc', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      ...corpsCible(hubspotDealId, cible),
      description: synthese.description,
      objectifs: synthese.objectifs,
    },
  });
}

/** La saisie de la fenetre de synthese d'une CC (GEN-20) : un objectif par element, non vide. */
export interface SyntheseCcSaisie {
  description: string;
  objectifs: string[];
}

/** Le choix de la fenetre d'acompte (GEN-18) : un pourcentage vise du montant total HT, par pas de 1. */
export interface ChoixAcompte {
  actif: boolean;
  pourcentage: number;
}

/**
 * Genere le document (GEN-03) : template copie, balises remplacees, document reference au statut
 * `brouillon`. La reponse est le **contexte complet** de la carte, appliquee telle quelle : la
 * nouvelle entree apparait dans sa section — ou sous son intervenant — sans second aller-retour.
 *
 * Les accords ne valent que pour les demandes de l'apercu : `confirmation`, la regeneration d'un
 * document envoye ou signe (GEN-06) — le remplacement d'un brouillon n'en demande pas ;
 * `sansPhoto`, la generation sans la photo ETIC Members d'un contact ETIC (GEN-19), l'image du
 * template restant a sa place ; `forcer`, la generation malgre des donnees manquantes, leurs
 * balises laissees dans le document (GEN-21, `eticdocs.manage` seul) — le contexte rendu les
 * liste dans `balises_non_remplacees`.
 */
export function genererDocument(
  hubspotDealId: string,
  cible: CibleGeneration,
  accords: { confirmation: boolean; sansPhoto: boolean; forcer?: boolean },
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/generation', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      ...corpsCible(hubspotDealId, cible),
      confirmation: accords.confirmation,
      sans_photo: accords.sansPhoto,
      ...(accords.forcer ? { forcer: true } : {}),
    },
  });
}

/**
 * Retribution des intervenants (GEN-08) : la fenetre « Retribution » de « Gestion intervenants »,
 * sur le modele des frais — lecture a l'ouverture, ecriture a la confirmation, chacune precedee
 * d'une resynchronisation (MET-10). Aucune copie Google : le timeout par defaut suffit.
 */

/** Un taux tel que la fenetre de retribution le regle (GEN-08) : un entier, par pas de 1 %. */
export interface TauxAConfirmer {
  hubspotContactId: string;
  tauxPourcent: number;
}

/**
 * Fenetre « Retribution » a son ouverture (GEN-08) : un taux par intervenant de l'etude, apres
 * resynchronisation — la liste est celle que la transaction associe a l'instant.
 */
export function lireRetribution(
  hubspotDealId: string,
): Promise<FenetreRetribution> {
  return appeler<FenetreRetribution>('/retribution/lecture', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Ecrit dans le JSON d'etude le taux de chaque intervenant (GEN-08) et rend la **fenetre a jour**
 * — taux enregistres et avertissements recalcules par le serveur.
 *
 * `confirmation: true` est toujours envoye : cette fonction n'est appelee que par le bouton qui
 * enregistre les taux, et le serveur refuse (422) une confirmation absente. Un intervenant omis
 * garde le taux deja enregistre : la fenetre ne remet pas a zero ce qu'elle n'a pas change.
 */
export function confirmerRetribution(
  hubspotDealId: string,
  taux: readonly TauxAConfirmer[],
): Promise<FenetreRetribution> {
  const lignes = taux.map((ligne) => ({
    hubspot_contact_id: ligne.hubspotContactId,
    taux_pourcent: ligne.tauxPourcent,
  }));
  return appeler<FenetreRetribution>('/retribution', {
    methode: 'POST',
    corps: {
      hubspot_deal_id: hubspotDealId,
      taux: lignes,
      confirmation: true,
    },
  });
}

/** Regle d'un frais : en % du montant total (frais compris), ou en euros (§15.39). */
export type ModeFrais = 'pourcentage' | 'montant';

/** Un frais tel que la carte l'envoie (`SaisieFraisIn`) : 15 pour 15 %, ou 2000 pour 2 000 €. */
export interface SaisieFrais {
  mode: ModeFrais;
  valeur: number;
}

/**
 * Frais de l'etude (§5.4.4), apres resynchronisation : le prix sur lequel porte un pourcentage
 * est celui du CRM a l'instant de l'ouverture de la fenetre.
 */
export function lireFrais(hubspotDealId: string): Promise<FraisEtude> {
  return appeler<FraisEtude>('/frais/lecture', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Acompte et type de client de l'etude (GEN-18, GEN-14), tels que les fenetres de la generation
 * les proposeraient : l'onglet Tresorerie les affiche et les regle, sans type de document.
 */
export function lireAcompteClient(
  hubspotDealId: string,
): Promise<AcompteClient> {
  return appeler<AcompteClient>('/acompte-client/lecture', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/** Enregistre l'acompte de l'etude (GEN-18) depuis l'onglet Tresorerie ; rend l'etat relu. */
export function fixerAcompte(
  hubspotDealId: string,
  choix: ChoixAcompte,
): Promise<AcompteClient> {
  return appeler<AcompteClient>('/acompte', {
    methode: 'POST',
    corps: {
      hubspot_deal_id: hubspotDealId,
      actif: choix.actif,
      pourcentage: choix.pourcentage,
    },
  });
}

/** Enregistre le type de client de l'etude (GEN-14) depuis l'onglet Tresorerie ; rend l'etat relu. */
export function fixerTypeClient(
  hubspotDealId: string,
  typeClient: TypeClient,
): Promise<AcompteClient> {
  return appeler<AcompteClient>('/type-client', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId, type_client: typeClient },
  });
}

/**
 * Lien du canal Slack des intervenants que designe la transaction (HUB-14), lu sans appel a Slack.
 * A n'appeler que si `canal_slack_disponible` : sinon `409`.
 */
export function chargerCanalSlack(
  hubspotDealId: string,
): Promise<LienCanalSlack> {
  return appeler<LienCanalSlack>('/canal-slack', {
    parametres: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Cree le canal Slack des intervenants, ou reprend celui de la transaction, et y invite le chef
 * de projet et les intervenants qui n'y sont pas (HUB-14). Precedee d'une synchronisation cote
 * serveur (MET-10).
 */
export function creerCanalSlack(hubspotDealId: string): Promise<CanalSlack> {
  return appeler<CanalSlack>('/canal-slack', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Fixe les deux frais de l'etude, chacun en % du montant total ou en euros : le serveur les
 * traduit en euros et les ecrit dans la transaction HubSpot, avec son montant recalcule. Les deux
 * partent ensemble, parce qu'un pourcentage se calcule sur un total qui contient l'autre frais.
 */
export function fixerFrais(
  hubspotDealId: string,
  fraisGestion: SaisieFrais,
  ecoParticipation: SaisieFrais,
): Promise<FraisEtude> {
  return appeler<FraisEtude>('/frais', {
    methode: 'POST',
    corps: {
      hubspot_deal_id: hubspotDealId,
      frais_gestion: fraisGestion,
      eco_participation: ecoParticipation,
    },
  });
}

/**
 * Exporte un document **genere** en PDF (HUB-10, GEN-05) : le PDF est produit a cote du document
 * et rattache a lui. La reponse est le contexte complet : le lien du PDF apparait a cote du
 * fichier, sans second aller-retour.
 *
 * Le serveur verifie que le document appartient bien a l'etude de cette transaction : un document
 * d'une autre etude recoit 404, comme un identifiant inconnu.
 */
export function exporterPdf(
  hubspotDealId: string,
  documentId: number,
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/documents/pdf', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: { hubspot_deal_id: hubspotDealId, document_id: documentId },
  });
}

/**
 * Supprime un document non signe (HUB-13, DATA-04) : sa reference disparait, son fichier et son
 * PDF partent a la corbeille du Drive. La reponse est le contexte complet, sans le document.
 * Refus `409` sur un document signe ou en cours de signature ; `404` pour une autre etude.
 */
export function supprimerDocument(
  hubspotDealId: string,
  documentId: number,
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/documents/suppression', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId, document_id: documentId },
  });
}

/**
 * Rattache les documents d'un livrable orphelin a un autre livrable de leur etude (MET-20), tout
 * ou rien. La reponse est le contexte complet. Refus `409` si ce livrable a deja un document du
 * meme type ; `422` pour un livrable absent.
 */
export function rattacherLivrable(
  hubspotDealId: string,
  documentIds: readonly number[],
  livrableId: string,
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/documents/livrable', {
    methode: 'POST',
    corps: {
      hubspot_deal_id: hubspotDealId,
      document_ids: documentIds,
      livrable_id: livrableId,
    },
  });
}

/**
 * Signataires d'un envoi en signature, avant confirmation (SIG-02, SIG-04) : le president
 * d'ETIC puis la contrepartie, nom et e-mail lus a l'instant, ou ce qui empeche l'envoi pour
 * chacun (`refus`). Rien n'est ecrit ; `eticdocs.write` requis, comme l'envoi.
 */
export function apercevoirSignature(
  hubspotDealId: string,
  documentId: number,
): Promise<ApercuSignature> {
  return appeler<ApercuSignature>('/documents/signature/apercu', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId, document_id: documentId },
  });
}

/**
 * Envoie un document en signature (SIG-04) : le serveur resynchronise l'etude, exporte le PDF a
 * jour, y place les signatures et cree la demande chez le prestataire. Timeout long : l'export
 * PDF en fait partie.
 */
export function envoyerEnSignature(
  hubspotDealId: string,
  documentId: number,
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/documents/signature', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: { hubspot_deal_id: hubspotDealId, document_id: documentId },
  });
}

/** Annule l'envoi en cours (SIG-08) : le document revient en brouillon. */
export function annulerSignature(
  hubspotDealId: string,
  documentId: number,
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/documents/signature/annulation', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId, document_id: documentId },
  });
}

/** Relance les signataires d'un envoi en cours (SIG-08). */
export function relancerSignature(
  hubspotDealId: string,
  documentId: number,
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/documents/signature/relance', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId, document_id: documentId },
  });
}

/**
 * L'appel de chaque action de signature. Une fonction par route, au chemin litteral : c'est ce
 * que lit `backend/tests/test_contrat_carte.py` pour confronter la carte a l'API.
 */
const APPELS_SIGNATURE: Record<
  ActionSignature,
  (hubspotDealId: string, documentId: number) => Promise<ContexteCarte>
> = {
  envoyer: envoyerEnSignature,
  annuler: annulerSignature,
  relancer: relancerSignature,
};

/**
 * Envoie, annule ou relance la signature d'un document ; la reponse est le contexte complet,
 * suivi des signataires compris.
 */
export function agirSignature(
  action: ActionSignature,
  hubspotDealId: string,
  documentId: number,
): Promise<ContexteCarte> {
  return APPELS_SIGNATURE[action](hubspotDealId, documentId);
}
