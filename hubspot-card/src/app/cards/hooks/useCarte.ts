/**
 * État de la carte : chargement du contexte d'étude (documents compris), resynchronisation
 * (HUB-04) et liage de compte (AUTH-05).
 *
 * Toute la logique d'état est isolée ici pour que les composants restent purement déclaratifs.
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useEffect, useMemo, useState } from 'react';

import {
  ErreurApi,
  appliquerCorrection,
  chargerContexte,
  creerEtude,
  chargerDocuments,
  demarrerLiaison,
  resynchroniser,
} from '../api/client.ts';
import {
  CODE_ACCOUNT_LINK_REQUIRED,
  CODE_REPONSE_ILLISIBLE,
  ROUTES_CORRECTION,
  type ContexteCarte,
  type DocumentCarte,
  type Incoherence,
  type PersonneEtude,
} from '../api/types.ts';
import { PERMISSION_MANAGE, PERMISSION_WRITE } from '../config.ts';

export type StatutCarte = 'chargement' | 'pret' | 'erreur';

export interface EtatCarte {
  statut: StatutCarte;
  contexte: ContexteCarte | null;
  /** HUB-01 — documents contractuels et autres, deja classes par le serveur. */
  documentsEtude: DocumentCarte[];
  /** HUB-02 — documents de tresorerie, meme source de classement (referentiel des types). */
  documentsTresorerie: DocumentCarte[];
  /**
   * Le serveur n'a rendu qu'une partie des documents (les plus recents) : combien sont affiches,
   * sur combien. `null` quand la liste est complete.
   */
  documentsTronques: { affiches: number; total: number } | null;
  /** HUB-03 — intervenants du bloc Personnes du JSON d'etude (MET-11). */
  intervenants: PersonneEtude[];
  erreur: ErreurApi | null;
  /** Vrai pendant l'exécution de « Rafraîchir la synchro » (HUB-04). */
  resynchronisationEnCours: boolean;
  /** Échec de la dernière resynchronisation, signalé sans masquer le reste de la carte. */
  erreurResynchronisation: ErreurApi | null;
  /** §5.1.1 — incohérences ouvertes entre l'étude et sa transaction. */
  incoherences: Incoherence[];
  /**
   * Vrai tant qu'une incohérence est ouverte : la carte reste consultable mais n'offre plus
   * d'action d'écriture. Le serveur refuse de toute façon (409) ; ce drapeau évite de proposer
   * un bouton voué à l'échec.
   */
  ecrituresBloquees: boolean;
  /** Vrai pendant la création de l'étude depuis l'état vide (§5.1.1). */
  creationEnCours: boolean;
  /** Échec de la dernière création, affiché dans l'état vide avec la conduite à tenir. */
  erreurCreation: ErreurApi | null;
  /**
   * §5.1.1 — correction proposée par le serveur (aligner l'étude sur HubSpot, ou la rattacher à
   * cette transaction), `null` si aucune ou si son action est inconnue de cette carte.
   */
  correction: { route: string; libelle: string } | null;
  /** Vrai pendant l'application de la correction. */
  correctionEnCours: boolean;
  /** Échec de la dernière correction, affiché sous le bandeau d'incohérence. */
  erreurCorrection: ErreurApi | null;
  /**
   * AUTH-06 — l'UI masque les actions d'écriture quand le compte lié n'a pas `eticdocs.write`.
   * Purement cosmétique : le serveur fait autorité et répond 403 de toute façon.
   * **Défaut fermé** : permissions inconnues ⇒ actions masquées.
   */
  peutEcrire: boolean;
  /**
   * AUTH-08 — le compte lié détient `eticdocs.manage`, seul droit qui ouvre l'admin : il
   * conditionne le lien « Ouvrir l'admin » (HUB-05). Un `write` n'y verrait que sa page de profil.
   */
  peutAdministrer: boolean;
  /** AUTH-05 — le backend a répondu `account_link_required` : proposer le liage. */
  liageRequis: boolean;
  /** AUTH-05 — lien de connexion à ouvrir, demandé au backend. `null` tant qu'il manque. */
  urlLiage: string | null;
  recharger: () => void;
  lancerResynchronisation: () => void;
  lancerCreation: () => void;
  lancerCorrection: () => void;
  finaliserLiaison: () => void;
}

/**
 * Toute défaillance devient une `ErreurApi` : la carte n'affiche jamais d'erreur brute (NFR-06).
 * Une exception qui n'en est pas une est un défaut de la carte : sa cause va au `logger`, jamais
 * à l'écran.
 */
function normaliser(cause: unknown): ErreurApi {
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

export function useCarte(hubspotDealId: string): EtatCarte {
  const [statut, setStatut] = useState<StatutCarte>('chargement');
  const [contexte, setContexte] = useState<ContexteCarte | null>(null);
  const [documentsEtude, setDocumentsEtude] = useState<DocumentCarte[]>([]);
  const [documentsTresorerie, setDocumentsTresorerie] = useState<
    DocumentCarte[]
  >([]);
  const [documentsTronques, setDocumentsTronques] = useState<{
    affiches: number;
    total: number;
  } | null>(null);
  const [urlLiage, setUrlLiage] = useState<string | null>(null);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const [resynchronisationEnCours, setResynchronisationEnCours] =
    useState(false);
  const [erreurResynchronisation, setErreurResynchronisation] =
    useState<ErreurApi | null>(null);
  const [creationEnCours, setCreationEnCours] = useState(false);
  const [erreurCreation, setErreurCreation] = useState<ErreurApi | null>(null);
  const [correctionEnCours, setCorrectionEnCours] = useState(false);
  const [erreurCorrection, setErreurCorrection] = useState<ErreurApi | null>(
    null,
  );

  /**
   * Jeton de rechargement : l'incrémenter relance l'effet de chargement. C'est l'unique
   * déclencheur de chargement, ce qui garantit qu'il n'existe qu'un seul chemin d'accès
   * aux données.
   */
  const [jetonChargement, setJetonChargement] = useState(0);

  useEffect(() => {
    // Ce drapeau évite d'appliquer une réponse périmée : changer de transaction (ou relancer
    // un chargement) pendant qu'une requête est en vol ne doit pas écraser l'état courant
    // avec les données de la requête précédente.
    let actif = true;

    void (async () => {
      try {
        const contexteCharge = await chargerContexte(hubspotDealId);
        if (!actif) {
          return;
        }
        setContexte(contexteCharge);
        setErreur(null);

        // HUB-06 : transaction sans étude ETIC Docs. Ce n'est pas une erreur, et il n'y a aucun
        // document à demander — on évite un appel voué à l'échec plutôt que d'afficher son échec.
        if (!contexteCharge.etude) {
          setDocumentsEtude([]);
          setDocumentsTresorerie([]);
          setDocumentsTronques(null);
          setStatut('pret');
          return;
        }

        // Les documents arrivent avec le contexte : l'ouverture tient en un aller-retour.
        // Le second appel n'est qu'un repli, pour un backend qui ne les embarque pas encore.
        const documentsCharges =
          contexteCharge.documents ?? (await chargerDocuments(hubspotDealId));
        if (!actif) {
          return;
        }
        // HUB-01 = contractuels + autres, HUB-02 = trésorerie. Le classement vient du
        // référentiel des types, côté serveur : la carte ne le refait pas.
        const etude = [
          ...(documentsCharges.contractuels ?? []),
          ...(documentsCharges.autres ?? []),
        ];
        const tresorerie = documentsCharges.tresorerie ?? [];
        setDocumentsEtude(etude);
        setDocumentsTresorerie(tresorerie);
        // Liste bornée côté serveur : la dire incomplète plutôt que la laisser passer pour
        // complète. Sans `total` lisible, le compte affiché tient lieu de total.
        const affiches = etude.length + tresorerie.length;
        setDocumentsTronques(
          documentsCharges.tronque
            ? {
                affiches,
                total: Math.max(documentsCharges.total ?? affiches, affiches),
              }
            : null,
        );
        setStatut('pret');
      } catch (cause) {
        if (!actif) {
          return;
        }
        setContexte(null);
        setDocumentsEtude([]);
        setDocumentsTresorerie([]);
        setDocumentsTronques(null);
        setErreur(normaliser(cause));
        setStatut('erreur');
      }
    })();

    return () => {
      actif = false;
    };
  }, [hubspotDealId, jetonChargement]);

  /** Relance le chargement sans masquer la carte (le bouton porte déjà son indicateur). */
  const relancerChargement = useCallback(() => {
    setJetonChargement((jeton) => jeton + 1);
  }, []);

  /**
   * AUTH-05 — aucun compte ETIC Members associé. Ce n'est pas une panne mais une action à
   * faire : la carte le traite avant tout autre affichage d'erreur.
   */
  const liageRequis = erreur?.code === CODE_ACCOUNT_LINK_REQUIRED;

  /** Relance le chargement en repassant la carte à l'état « chargement ». */
  const recharger = useCallback(() => {
    setStatut('chargement');
    setErreur(null);
    setErreurResynchronisation(null);
    setErreurCorrection(null);
    relancerChargement();
  }, [relancerChargement]);

  const lancerResynchronisation = useCallback(() => {
    void (async () => {
      setResynchronisationEnCours(true);
      setErreurResynchronisation(null);
      try {
        const jsonEtude = await resynchroniser(hubspotDealId);
        // La réponse EST le JSON persisté, fraîcheur réelle comprise — date ET provenance
        // (HUB-04, MET-08) : rien d'optimiste à l'appliquer tel quel. Relire tout le contexte
        // coûtait un aller-retour de plus, et une relecture de la transaction dans HubSpot,
        // pour ne rien apprendre : une resynchronisation acceptée ne touche ni aux documents
        // ni aux droits, et n'est possible que sans incohérence ouverte (le serveur refuse
        // sinon, et la carte masque le bouton).
        setContexte((courant) =>
          courant ? { ...courant, json_etude: jsonEtude } : courant,
        );
      } catch (cause) {
        // L'échec d'une resynchronisation n'efface pas ce qui est déjà affiché : la carte reste
        // lisible et signale l'incident au-dessus des sections (NFR-06, MET-14, MET-15).
        setErreurResynchronisation(normaliser(cause));
      } finally {
        setResynchronisationEnCours(false);
      }
    })();
  }, [hubspotDealId]);

  /**
   * §5.1.1 — crée l'étude de la transaction depuis l'état vide, puis relit le contexte.
   *
   * Un refus (nom ou type de contrat à corriger, identifiant déjà attribué) est affiché dans
   * l'état vide avec la conduite à tenir ; il n'efface rien. Un identifiant en double crée une
   * incohérence côté serveur : le rechargement la fait apparaître dans le bandeau.
   */
  const lancerCreation = useCallback(() => {
    void (async () => {
      setCreationEnCours(true);
      setErreurCreation(null);
      try {
        await creerEtude(hubspotDealId);
      } catch (cause) {
        setErreurCreation(normaliser(cause));
      } finally {
        setCreationEnCours(false);
        relancerChargement();
      }
    })();
  }, [hubspotDealId, relancerChargement]);

  const correction = useMemo(() => {
    const proposee = contexte?.correction;
    const route = ROUTES_CORRECTION[proposee?.action ?? ''];
    return route && proposee?.libelle
      ? { route, libelle: proposee.libelle }
      : null;
  }, [contexte]);

  /**
   * §5.1.1 — applique la correction proposée (l'étude suit HubSpot), puis relit le contexte :
   * l'incohérence levée, le bandeau disparaît et les écritures se débloquent.
   *
   * Un refus (identifiant pris entre-temps, convention cadre introuvable…) est affiché sous le
   * bandeau avec la conduite à tenir, sans rien effacer.
   */
  const lancerCorrection = useCallback(() => {
    if (!correction) {
      return;
    }
    void (async () => {
      setCorrectionEnCours(true);
      setErreurCorrection(null);
      try {
        await appliquerCorrection(correction.route, hubspotDealId);
        relancerChargement();
      } catch (cause) {
        setErreurCorrection(normaliser(cause));
      } finally {
        setCorrectionEnCours(false);
      }
    })();
  }, [correction, hubspotDealId, relancerChargement]);

  /**
   * AUTH-05 — demande au backend le lien de connexion à faire ouvrir.
   *
   * Le lien porte un jeton à usage unique : il est redemandé à chaque affichage de l'écran de
   * liage plutôt que mémorisé. L'échec n'affiche pas d'erreur en travers de la carte — l'écran
   * de liage montre alors qu'aucun lien n'est disponible et invite à réessayer (NFR-06).
   */
  useEffect(() => {
    if (!liageRequis) {
      return;
    }

    let actif = true;
    void (async () => {
      try {
        const liage = await demarrerLiaison();
        if (actif) {
          setUrlLiage(liage.url_liage ?? null);
        }
      } catch (cause) {
        if (actif) {
          setUrlLiage(null);
          logger.warn(
            `[ETIC Docs] lien de liage indisponible : ${normaliser(cause).code}`,
          );
        }
      }
    })();

    return () => {
      actif = false;
    };
  }, [liageRequis, jetonChargement]);

  /**
   * Appelée quand l'utilisateur déclare revenir du SSO (AUTH-05).
   *
   * Rien ici ne suppose que le liage a abouti : l'onglet SSO ne rend pas la main à l'extension,
   * et c'est le backend — réinterrogé par ce rechargement — qui fait foi. La liaison, elle, a
   * été écrite au retour du SSO, là où le membre et l'identité HubSpot sont enfin connus
   * ensemble (`backend/app/auth/liage_carte.py`).
   *
   * TODO(Lot 1 — §15.4) : comportement définitif en cas de refus ou d'échec du liage non
   * tranché (carte bloquée vs lecture minimale). Voir CAHIER_DES_CHARGES.md §15.
   */
  const finaliserLiaison = recharger;

  const peutEcrire = useMemo(
    () => (contexte?.permissions ?? []).includes(PERMISSION_WRITE),
    [contexte],
  );

  const peutAdministrer = useMemo(
    () => (contexte?.permissions ?? []).includes(PERMISSION_MANAGE),
    [contexte],
  );

  const incoherences = useMemo(() => contexte?.incoherences ?? [], [contexte]);

  /** HUB-03 — intervenants du JSON d'étude ; absent ⇒ section vide explicite, pas d'erreur. */
  const intervenants = useMemo(
    () => contexte?.json_etude?.payload?.personnes?.intervenants ?? [],
    [contexte],
  );

  return {
    statut,
    contexte,
    documentsEtude,
    documentsTresorerie,
    documentsTronques,
    intervenants,
    erreur,
    resynchronisationEnCours,
    erreurResynchronisation,
    incoherences,
    ecrituresBloquees: incoherences.length > 0,
    creationEnCours,
    erreurCreation,
    correction,
    correctionEnCours,
    erreurCorrection,
    peutEcrire,
    peutAdministrer,
    liageRequis,
    // Hors état de liage, aucun lien n'est exposé : un jeton périmé ne doit pas survivre à
    // l'écran qui l'a demandé.
    urlLiage: liageRequis ? urlLiage : null,
    recharger,
    lancerResynchronisation,
    lancerCreation,
    lancerCorrection,
    finaliserLiaison,
  };
}
