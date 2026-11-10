/**
 * État de l'analyse du phasage technique dans la carte (HUB-07, §5.6).
 *
 * Isolé de la lecture du contexte (`useContexteCarte`) pour deux raisons, l'une de performance et l'autre de périmètre :
 *
 * - **la carte ne doit jamais attendre l'analyse** (NFR-10, PHA-03). Le contexte d'étude tient
 *   en un aller-retour et s'affiche seul ; l'état du phasage n'est lu qu'au **premier affichage
 *   de l'onglet Analyse** (`actif`), avec son propre indicateur, puis reste suivi — une
 *   analyse lancée continue d'être interrogée si l'on change d'onglet. Une ouverture de fiche
 *   qui ne montre pas l'onglet ne paie pas cet appel. Une convention cadre a la sienne, lue de
 *   sa seule CC (§5.6) : même état, mêmes actions, sur un parcours réduit ;
 * - **rien ne pousse**. Après un dépôt, l'analyse est `en_cours` côté serveur et personne ne
 *   préviendra la carte : c'est elle qui **interroge**, à cadence fixe, et qui **s'arrête** dès
 *   que l'état devient terminal — ou après un plafond d'interrogations, pour qu'une fiche
 *   laissée ouverte une nuit ne consomme pas indéfiniment le plafond de débit partagé par tous
 *   les utilisateurs de la carte (`backend/app/core/limitation_debit.py`).
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useEffect, useRef, useState } from 'react';

import {
  ErreurApi,
  abandonnerPhasage,
  appliquerPhasage,
  chargerPhasage,
  completerPhasage,
  corrigerPhasage,
  demanderLienDepot,
  lancerAnalyseDocument,
  normaliserErreur,
  refusPourIncoherence,
  repartirPhasage,
  reverifierPhasage,
  type CorrectionAnalyseEnvoyee,
} from '../api/client.ts';
import {
  ETATS_ANALYSE_OUVERTS,
  ETAT_ANALYSE_EN_COURS,
  type AnalysePhasage,
  type DocumentAnalysable,
  type EtatPhasage,
  type JehIntervenant,
} from '../api/types.ts';

/**
 * Intervalle entre deux interrogations pendant une analyse (PHA-03).
 *
 * Six secondes : une analyse courante aboutit en moins de 120 s (NFR-10), l'attente perçue
 * reste donc de quelques secondes, et le coût est de dix requêtes par minute et par fiche
 * ouverte. Le plafond du backend pour la carte est de 60 requêtes par minute **par IP** —
 * c'est-à-dire, en pratique, pour tout le trafic de la carte, puisque HubSpot relaie depuis ses
 * propres serveurs : une cadence plus soutenue ferait qu'une poignée de fiches ouvertes en même
 * temps suffirait à le saturer.
 */
const CADENCE_SUIVI_MS = 6_000;

/**
 * Nombre maximal d'interrogations consécutives pour une même analyse : trois minutes de suivi,
 * soit largement le temps prévu par NFR-10. Au-delà, la carte cesse d'interroger et propose le
 * rafraîchissement manuel — une analyse qui dépasse ce délai relève de l'incident, pas de
 * l'attente, et une fiche oubliée ouverte ne doit pas interroger le serveur pour rien.
 */
const INTERROGATIONS_MAX = 30;

/** Action d'écriture en cours, pour n'animer que le bouton qui l'a déclenchée. */
export type ActionPhasage =
  | 'lien'
  | 'document'
  | 'reverification'
  | 'repartition'
  | 'correction'
  | 'completion'
  | 'application'
  | 'reprise';

export interface EtatPhasageCarte {
  /** Premier chargement : rien n'est encore connu de l'analyse. */
  chargement: boolean;
  /** Analyse la plus récente de l'étude, ou `null` : l'étude n'en a jamais reçu (PHA-03). */
  analyse: AnalysePhasage | null;
  /** Vrai si un dépôt ouvrirait une nouvelle analyse sans en abandonner une autre. */
  depotPossible: boolean;
  /** Échec de la lecture de l'état, affiché sans effacer ce qui est déjà connu (NFR-06). */
  erreur: ErreurApi | null;
  /** Échec de la dernière action, affiché sous les boutons qui l'ont déclenchée. */
  erreurAction: ErreurApi | null;
  actionEnCours: ActionPhasage | null;
  /** La cadence d'interrogation s'est arrêtée d'elle-même : à l'utilisateur de rafraîchir. */
  suiviInterrompu: boolean;
  recharger: () => void;
  /** Demande un lien de dépôt et ouvre la page de dépôt : c'est l'entrée du parcours (PHA-01). */
  ouvrirDepot: () => void;
  /** Première issue de l'attente (PHA-05) : recontrôler après correction de HubSpot. */
  reverifier: () => void;
  /** Documents de l'étude (PC, CE, BC, ou la CC) dont l'analyse peut se lancer (PHA-08). */
  documentsAnalysables: DocumentAnalysable[];
  /**
   * Lance l'analyse d'un document de l'étude (PHA-08). Avec une analyse ouverte, `reprise` la
   * remplace — l'appelant l'a fait confirmer.
   */
  analyserDocument: (documentId: number, reprise: boolean) => void;
  /** Deuxième issue (PHA-05) : relancer l'analyse avec un contexte complémentaire. */
  completer: (texte: string) => void;
  /** Troisième issue (PHA-05) : abandonner l'analyse et demander un lien pour un nouveau PDF. */
  reprendreDeZero: () => void;
  /**
   * Quatrième issue (PHA-05), quand la transaction a plusieurs intervenants : enregistrer la
   * répartition des JEH saisie, une liste par phase dans l'ordre des phases servies.
   */
  repartir: (repartition: JehIntervenant[][]) => void;
  /**
   * PHA-06, PHA-10 : corriger l'aperçu d'une analyse avant sa confirmation — phases (et la
   * répartition de leurs JEH), livrables, éléments client, synthèse ; synthèse et type de client
   * d'une convention cadre. Rien n'est écrit au JSON d'étude.
   */
  corriger: (corrections: CorrectionAnalyseEnvoyee) => void;
  /** Confirmation de PHA-06 : écrire les blocs de phasage du JSON d'étude. */
  appliquer: () => void;
}

interface OptionsPhasage {
  /**
   * Faux tant que la transaction n'a pas d'étude : la route répondrait `404`, et la carte
   * affiche alors son état vide (HUB-06). Faux aussi tant que le liage de compte est requis,
   * puisque la carte ne montre rien d'autre que l'écran de liage (AUTH-05), et tant que l'onglet
   * Analyse n'a pas été affiché. Il le reste ensuite : quitter l'onglet n'interrompt pas le
   * suivi d'une analyse.
   */
  actif: boolean;
  /**
   * Relit le contexte de la carte. Appelée après une application réussie — les JEH par
   * intervenant de la section « Gestion intervenants » viennent du JSON d'étude, que la
   * confirmation vient de réécrire (HUB-03) — et après un refus pour incohérence, pour que le
   * bandeau apparaisse et que les écritures se retirent sans recharger la fiche (MET-10).
   */
  rafraichirContexte: () => void;
  /**
   * Ouvre la page de dépôt d'un lien tout juste émis (AUTH-09) et appelle `auRetour` quand
   * l'utilisateur la referme. Le lien est à usage unique : il n'est gardé nulle part, et un
   * nouveau dépôt en redemande un.
   */
  ouvrirPageDepot: (url: string, auRetour: () => void) => void;
}

export function usePhasage(
  hubspotDealId: string,
  options: OptionsPhasage,
): EtatPhasageCarte {
  const { actif, rafraichirContexte, ouvrirPageDepot } = options;

  const [etat, setEtat] = useState<EtatPhasage | null>(null);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  const [erreurAction, setErreurAction] = useState<ErreurApi | null>(null);
  const [actionEnCours, setActionEnCours] = useState<ActionPhasage | null>(
    null,
  );

  /** Jeton de lecture : l'incrémenter est le **seul** chemin menant à une lecture de l'état. */
  const [jetonLecture, setJetonLecture] = useState(0);
  /** Interrogations déjà faites pour l'analyse suivie, remises à zéro à chaque nouvelle. */
  const [interrogations, setInterrogations] = useState(0);
  /**
   * Analyse actuellement suivie. Sert à deux choses : détecter qu'une **autre** analyse est
   * apparue (un dépôt fait sur la page, hors de la carte) pour relancer le compteur, et nommer
   * l'analyse concernée dans le journal quand une action est refusée — le backend journalise
   * les mêmes identifiants, c'est ce qui permet de recoudre les deux côtés côté support.
   */
  const analyseSuivie = useRef<AnalysePhasage | null>(null);

  const relire = useCallback(() => {
    setJetonLecture((jeton) => jeton + 1);
  }, []);

  useEffect(() => {
    if (!actif) {
      return;
    }
    // Évite d'appliquer une réponse périmée : changer de transaction ou relancer une lecture
    // pendant qu'une requête est en vol ne doit pas écraser l'état courant.
    let vivant = true;

    void (async () => {
      try {
        const recu = await chargerPhasage(hubspotDealId);
        if (!vivant) {
          return;
        }
        if (recu.analyse?.id !== analyseSuivie.current?.id) {
          setInterrogations(0);
        }
        analyseSuivie.current = recu.analyse;
        // Une réponse identique à l'état affiché le garde : un tour de suivi sans changement ne
        // refait pas le rendu de la carte.
        setEtat((precedent) =>
          precedent !== null &&
          JSON.stringify(precedent) === JSON.stringify(recu)
            ? precedent
            : recu,
        );
        setErreur(null);
      } catch (cause) {
        if (!vivant) {
          return;
        }
        // Ce qui est déjà affiché reste affiché : l'échec est signalé au-dessus, la
        // consultation continue (NFR-06).
        setErreur(normaliserErreur(cause));
      }
    })();

    return () => {
      vivant = false;
    };
  }, [hubspotDealId, actif, jetonLecture]);

  const analyse = etat?.analyse ?? null;
  const enCours = analyse?.etat === ETAT_ANALYSE_EN_COURS;
  const suiviEpuise = interrogations >= INTERROGATIONS_MAX;

  useEffect(() => {
    if (!actif || !enCours || suiviEpuise) {
      return;
    }
    const minuteur = setTimeout(() => {
      setInterrogations((faites) => faites + 1);
      setJetonLecture((jeton) => jeton + 1);
    }, CADENCE_SUIVI_MS);
    return () => {
      clearTimeout(minuteur);
    };
    // `interrogations` est dans les dépendances : chaque tour reprogramme le suivant, et
    // quitter l'état `en_cours` — ou démonter la carte — annule le minuteur en attente.
  }, [actif, enCours, suiviEpuise, interrogations]);

  /**
   * Applique l'analyse rendue par une action, sans relire : le backend sert l'état d'après.
   * `depot_possible` s'en déduit — une étude n'a qu'une analyse ouverte à la fois (PHA-03).
   */
  const appliquerAnalyse = useCallback((servie: AnalysePhasage) => {
    analyseSuivie.current = servie;
    setInterrogations(0);
    setEtat((precedent) => ({
      // Les documents analysables ne changent pas avec l'analyse : le prochain tour de lecture
      // les relit.
      documents_analysables: precedent?.documents_analysables ?? [],
      analyse: servie,
      depot_possible: !ETATS_ANALYSE_OUVERTS.includes(servie.etat),
    }));
    setErreur(null);
  }, []);

  /**
   * Exécute une action d'écriture en n'animant que son bouton. Un refus **fait relire l'état** :
   * il signale souvent que l'analyse a bougé depuis l'affichage — une application refusée en
   * `409` parce qu'un écart est apparu laisse l'analyse `en_attente`, et la carte doit le
   * montrer plutôt que de garder un aperçu périmé à l'écran.
   */
  const executer = useCallback(
    (action: ActionPhasage, travail: () => Promise<void>) => {
      void (async () => {
        setActionEnCours(action);
        setErreurAction(null);
        try {
          await travail();
        } catch (cause) {
          const refus = normaliserErreur(cause);
          // L'utilisateur lit le message rédigé par le serveur ; le journal, lui, garde de quoi
          // retrouver la ligne correspondante côté backend, qui porte les mêmes identifiants.
          logger.warn(
            `[ETIC Docs] phasage : action « ${action} » refusée (${refus.code}) sur l'analyse ${
              analyseSuivie.current?.id ?? 'inconnue'
            } de l'étude ${analyseSuivie.current?.etude_id ?? 'inconnue'}`,
          );
          setErreurAction(refus);
          setJetonLecture((jeton) => jeton + 1);
          if (refusPourIncoherence(refus)) {
            rafraichirContexte();
          }
        } finally {
          setActionEnCours(null);
        }
      })();
    },
    [rafraichirContexte],
  );

  const recharger = useCallback(() => {
    setErreurAction(null);
    setInterrogations(0);
    relire();
  }, [relire]);

  /**
   * Demande un lien et ouvre la page de dépôt. À son retour, rien ne dit à la carte si un PDF a
   * été déposé : c'est le backend, relu par `recharger`, qui le sait.
   */
  const ouvrirPageDepotEmise = useCallback(async () => {
    const lien = await demanderLienDepot(hubspotDealId);
    ouvrirPageDepot(lien.url, recharger);
  }, [ouvrirPageDepot, recharger, hubspotDealId]);

  const ouvrirDepot = useCallback(() => {
    executer('lien', ouvrirPageDepotEmise);
  }, [executer, ouvrirPageDepotEmise]);

  // Revérifier et répartir resynchronisent le JSON (MET-10) : les intervenants que HubSpot
  // vient d'associer y sont entrés, et le contexte relu les nomme dans la saisie.
  const reverifier = useCallback(() => {
    executer('reverification', async () => {
      appliquerAnalyse(await reverifierPhasage(hubspotDealId));
      rafraichirContexte();
    });
  }, [executer, appliquerAnalyse, hubspotDealId, rafraichirContexte]);

  const repartir = useCallback(
    (repartition: JehIntervenant[][]) => {
      executer('repartition', async () => {
        appliquerAnalyse(await repartirPhasage(hubspotDealId, repartition));
        rafraichirContexte();
      });
    },
    [executer, appliquerAnalyse, hubspotDealId, rafraichirContexte],
  );

  const corriger = useCallback(
    (corrections: CorrectionAnalyseEnvoyee) => {
      executer('correction', async () => {
        appliquerAnalyse(await corrigerPhasage(hubspotDealId, corrections));
        rafraichirContexte();
      });
    },
    [executer, appliquerAnalyse, hubspotDealId, rafraichirContexte],
  );

  // Le contexte de l'étude repart avec le lancement : absent, le serveur l'effacerait.
  const contexteEtude = etat?.analyse?.contexte ?? null;
  const analyserDocument = useCallback(
    (documentId: number, reprise: boolean) => {
      executer('document', async () => {
        appliquerAnalyse(
          await lancerAnalyseDocument(
            hubspotDealId,
            documentId,
            reprise,
            contexteEtude,
          ),
        );
      });
    },
    [executer, appliquerAnalyse, hubspotDealId, contexteEtude],
  );

  const completer = useCallback(
    (texte: string) => {
      executer('completion', async () => {
        appliquerAnalyse(await completerPhasage(hubspotDealId, texte));
      });
    },
    [executer, appliquerAnalyse, hubspotDealId],
  );

  const reprendreDeZero = useCallback(() => {
    executer('reprise', async () => {
      // Deux écritures pour une seule décision : l'analyse en cours est abandonnée d'abord —
      // sans quoi le dépôt serait refusé (une seule analyse ouverte à la fois) —, puis la page
      // de dépôt du nouveau PDF est ouverte. L'abandon est définitif dès ce clic, même si
      // l'utilisateur ne dépose finalement rien : le résultat reste consultable côté serveur
      // (PHA-07).
      appliquerAnalyse(await abandonnerPhasage(hubspotDealId));
      await ouvrirPageDepotEmise();
    });
  }, [executer, appliquerAnalyse, ouvrirPageDepotEmise, hubspotDealId]);

  const appliquer = useCallback(() => {
    executer('application', async () => {
      appliquerAnalyse(await appliquerPhasage(hubspotDealId));
      rafraichirContexte();
    });
  }, [executer, appliquerAnalyse, hubspotDealId, rafraichirContexte]);

  return {
    chargement: actif && etat === null && erreur === null,
    analyse,
    // Tant que la lecture n'a pas abouti, on ne sait pas si l'étude a déjà une analyse
    // ouverte : proposer le dépôt reviendrait à afficher un bouton qui disparaît une demi-
    // seconde plus tard — ou, si la lecture échoue, à en proposer un voué au refus.
    depotPossible: etat !== null && etat.depot_possible,
    documentsAnalysables: etat?.documents_analysables ?? [],
    erreur,
    erreurAction,
    actionEnCours,
    suiviInterrompu: enCours && suiviEpuise,
    recharger,
    ouvrirDepot,
    reverifier,
    repartir,
    corriger,
    analyserDocument,
    completer,
    reprendreDeZero,
    appliquer,
  };
}
