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
  CODE_REPONSE_ILLISIBLE,
  type ContexteCarte,
  type DocumentsCarte,
  type EtudeCorrigee,
  type EtudeCreee,
  type EnveloppeErreur,
  type LiageCarte,
  type ResultatResynchronisation,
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

/** Timeout par requete. `hubspot.fetch` plafonne a 120 000 ms ; le defaut du SDK est 15 000 ms. */
const TIMEOUT_MS = 15_000;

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
  const { methode = 'GET', corps, parametres } = options;

  let reponse: Response;
  const debut = Date.now();
  try {
    reponse = await hubspot.fetch(construireUrl(chemin, parametres), {
      method: methode,
      timeout: TIMEOUT_MS,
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
 * Documents references pour l'etude (HUB-01, HUB-02).
 *
 * Le backend rend trois listes deja classees par famille : la carte ne trie rien et se contente
 * de les distribuer entre ses sections. N'est appele qu'en **repli**, quand le contexte ne les
 * embarque pas (backend anterieur a cette carte) : en regime normal, `chargerContexte` suffit.
 */
export function chargerDocuments(
  hubspotDealId: string,
): Promise<DocumentsCarte> {
  return appeler<DocumentsCarte>('/documents', {
    parametres: { hubspot_deal_id: hubspotDealId },
  });
}

/** Resynchronisation du JSON d'etude depuis HubSpot (HUB-04, MET-09). Action d'ecriture. */
export function resynchroniser(
  hubspotDealId: string,
): Promise<ResultatResynchronisation> {
  return appeler<ResultatResynchronisation>('/resynchroniser', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Cree l'etude de la transaction affichee (§5.1.1, etat vide HUB-06). Action d'ecriture.
 *
 * Seul l'identifiant de transaction est envoye : le nom, le type de contrat et l'identifiant
 * d'etude sont lus dans HubSpot par le serveur, jamais declares par la carte.
 */
export function creerEtude(hubspotDealId: string): Promise<EtudeCreee> {
  return appeler<EtudeCreee>('/etudes', {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Applique la correction proposee par le serveur (§5.1.1) : aligner l'etude sur sa transaction,
 * ou la rattacher a celle-ci. Action d'ecriture.
 *
 * Seul l'identifiant de transaction est envoye : ce que l'etude adopte est relu dans HubSpot par
 * le serveur, jamais choisi par la carte.
 */
export function appliquerCorrection(
  route: string,
  hubspotDealId: string,
): Promise<EtudeCorrigee> {
  return appeler<EtudeCorrigee>(route, {
    methode: 'POST',
    corps: { hubspot_deal_id: hubspotDealId },
  });
}

/**
 * Ouvre un liage de compte et recupere le lien de connexion a faire ouvrir (AUTH-05).
 *
 * L'identite HubSpot exploitee par le backend est celle portee par la signature de la requete :
 * la carte n'envoie aucun identifiant d'utilisateur, qui serait modifiable cote navigateur.
 * Le lien rendu porte un jeton a usage unique et de courte duree — il est demande a chaque
 * affichage de l'ecran de liage, jamais memorise.
 */
export function demarrerLiaison(): Promise<LiageCarte> {
  return appeler<LiageCarte>('/liaison/demarrer', {
    methode: 'POST',
    corps: {},
  });
}
