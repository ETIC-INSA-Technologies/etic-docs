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

import { BASE_API_CARTE } from '../config.ts';
import {
  CODE_CONFLICT,
  CODE_CONTRACT_TYPE_MISMATCH,
  CODE_REPONSE_ILLISIBLE,
  CODE_STUDY_NUMBER_MISMATCH,
  RAISON_ETUDE_INCOHERENTE,
  type AnalysePhasage,
  type ApercuGeneration,
  type ContexteCarte,
  type EnveloppeErreur,
  type EtatPhasage,
  type FenetreRetribution,
  type FraisEtude,
  type JehIntervenant,
  type LienDepot,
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
 * Les trois routes concernees (simulation comprise, qui resynchronise aussi) le prennent.
 */
const TIMEOUT_GENERATION_MS = 90_000;

/**
 * Au-dela de cette duree, un appel est journalise comme lent, avec le chronometrage du serveur
 * (`Server-Timing`) et son `X-Request-ID`. L'ecart entre la duree vue ici et le `total` du
 * serveur est le cout du relais HubSpot : c'est ce qui permet de savoir ou chercher.
 */
const SEUIL_APPEL_LENT_MS = 1_500;

function journaliserSiLent(
  methode: Methode,
  chemin: string,
  debut: number,
  reponse: Response,
): void {
  const duree = Date.now() - debut;
  if (duree < SEUIL_APPEL_LENT_MS) {
    return;
  }
  // Lecture defensive : rien ne garantit que le relais HubSpot transmette ces en-tetes.
  const serveur = reponse.headers?.get?.('server-timing') ?? 'non transmis';
  const correlation = reponse.headers?.get?.('x-request-id') ?? 'non transmis';
  logger.warn(
    `[ETIC Docs] ${methode} ${chemin} lent : ${duree} ms vus par la carte ; serveur : ${serveur} ; requete ${correlation}`,
  );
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
async function lireErreur(reponse: Response): Promise<ErreurApi> {
  let enveloppe: EnveloppeErreur | null = null;
  try {
    enveloppe = (await reponse.json()) as EnveloppeErreur;
  } catch {
    enveloppe = null;
  }
  const erreur = enveloppe?.error;
  return new ErreurApi(
    reponse.status,
    erreur?.code ?? CODE_REPONSE_ILLISIBLE,
    erreur?.message ?? 'Le service ETIC Docs n’a pas pu être contacté.',
    erreur?.details ?? null,
  );
}

async function appeler<T>(
  chemin: string,
  options: OptionsAppel = {},
): Promise<T> {
  const { methode = 'GET', corps, parametres, timeout = TIMEOUT_MS } = options;

  let reponse: Response;
  const debut = Date.now();
  try {
    reponse = await hubspot.fetch(construireUrl(chemin, parametres), {
      method: methode,
      timeout,
      ...(corps ? { body: corps } : {}),
    });
    journaliserSiLent(methode, chemin, debut, reponse);
  } catch (cause) {
    // Echec avant meme d'obtenir une reponse : timeout, URL absente de `permittedUrls.fetch`,
    // indisponibilite du proxy. Traite comme une indisponibilite de service (NFR-06).
    //
    // La cause technique (message de `hubspot.fetch`, en anglais et parfois porteur de l'URL)
    // ne va **qu'au `logger`** du SDK : l'administrateur la retrouve dans la console et dans la
    // fiche de l'app privee (app.hubspot.com/private-apps/{portalId}/{appId}) ; l'utilisateur
    // ne voit qu'un message neutre. Sans cette trace, une URL absente de `permittedUrls.fetch`
    // et une panne du backend sont indiscernables cote support.
    logger.error(
      `[ETIC Docs] ${methode} ${chemin} injoignable : ${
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

  if (!reponse.ok) {
    const erreur = await lireErreur(reponse);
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

  try {
    return (await reponse.json()) as T;
  } catch {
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
}

/**
 * Contexte de l'etude rattachee a la transaction (HUB-01 a HUB-06), **documents compris**.
 *
 * C'est le seul appel de l'ouverture de la carte : chaque `hubspot.fetch()` est relaye par les
 * serveurs de HubSpot et coute a lui seul une fraction de seconde, avant meme que le backend ne
 * reponde — enchainer deux appels doublait ce temps a chaque affichage.
 * Une transaction sans etude renvoie `200 { etude: null }` — un etat vide, pas une erreur.
 */
export function chargerContexte(hubspotDealId: string): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/contexte', {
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
 * ou la rattacher a celle-ci. Le serveur la recalcule et choisit lui-meme. Action d'ecriture.
 */
export function corriger(hubspotDealId: string): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/corriger', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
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
 * Deuxième issue de l'attente (PHA-05) : rendre au fournisseur le résultat conservé et le
 * document, éclairés par un contexte complémentaire de 1000 caractères au plus. L'analyse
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

/**
 * Aperçu d'une generation, **sans rien creer** (GEN-04, GEN-06) : le seul aller-retour
 * d'avant-clic. Rien ne doit etre genere avant d'etre passe par ici — c'est la simulation qui dit
 * si la generation est possible, ce qui manque, et si un document existant serait remplace.
 *
 * `hubspotContactId` designe l'intervenant d'un document intervenant (HUB-09, MET-16) ; `null`
 * pour un document d'etude (HUB-08). `documentParentId` designe le document signe qu'un avenant
 * complete (§15.14) ; `null` hors avenant. Un avenant intervenant (ARM) reprend l'intervenant de
 * son document d'origine : `hubspotContactId` reste alors `null`.
 */
export function simulerGeneration(
  hubspotDealId: string,
  typeDocumentId: number,
  hubspotContactId: string | null,
  documentParentId: number | null,
): Promise<ApercuGeneration> {
  return appeler<ApercuGeneration>('/generation/simulation', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      hubspot_deal_id: hubspotDealId,
      type_document_id: typeDocumentId,
      hubspot_contact_id: hubspotContactId,
      document_parent_id: documentParentId,
    },
  });
}

/**
 * Genere le document (GEN-03) : template copie, balises remplacees, document reference au statut
 * `brouillon`. La reponse est le **contexte complet** de la carte, appliquee telle quelle : la
 * nouvelle entree apparait dans sa section — ou sous son intervenant — sans second aller-retour.
 *
 * `confirmation` ne sert qu'a la regeneration d'un document envoye ou signe (GEN-06) : le
 * remplacement d'un brouillon n'en demande pas.
 */
export function genererDocument(
  hubspotDealId: string,
  typeDocumentId: number,
  hubspotContactId: string | null,
  documentParentId: number | null,
  confirmation: boolean,
): Promise<ContexteCarte> {
  return appeler<ContexteCarte>('/generation', {
    methode: 'POST',
    timeout: TIMEOUT_GENERATION_MS,
    corps: {
      hubspot_deal_id: hubspotDealId,
      type_document_id: typeDocumentId,
      hubspot_contact_id: hubspotContactId,
      document_parent_id: documentParentId,
      confirmation,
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

/** Facon de saisir un frais : en % du prix total signe (frais compris), ou en euros. */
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
 * Fixe les deux frais de l'etude, chacun en % du prix total signe ou en euros : le serveur les
 * traduit en euros et les fige dans le suivi de l'etude. Les deux partent ensemble, parce qu'un
 * pourcentage se calcule sur un total qui contient l'autre frais.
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
