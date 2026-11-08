/**
 * Lecture d'une carte à son ouverture, et liage de compte (AUTH-05) : ce que les deux cartes
 * partagent — la carte d'étude lit `/contexte` (`useContexteCarte`), l'aperçu `/resume`
 * (`resume/useResumeCarte.ts`). L'état rendu est celui que lit `AiguillageCarte`.
 */

import { useCallback, useEffect, useRef, useState } from 'react';

import { ErreurApi, normaliserErreur } from '../api/client.ts';
import { CODE_ACCOUNT_LINK_REQUIRED, type EtudeCarte } from '../api/types.ts';

export type StatutCarte = 'chargement' | 'pret' | 'erreur';

/** Ce qu'une carte lit à son ouverture : le contexte de `/contexte`, ou l'aperçu de `/resume`. */
export interface LectureCarte {
  etude: EtudeCarte | null;
}

/** Ce que l'aiguillage lit de l'état d'une carte, quelle que soit la réponse lue. */
export interface EtatLecture<TLecture extends LectureCarte> {
  statut: StatutCarte;
  /** La dernière réponse lue ; `null` avant la première, ou après un échec. */
  contexte: TLecture | null;
  erreur: ErreurApi | null;
  /** AUTH-05 — le backend a répondu `account_link_required` : proposer le liage. */
  liageRequis: boolean;
  /**
   * AUTH-05 — lien de connexion joint par le backend à son refus (`details.url_liage`). Il porte
   * un jeton à usage unique, émis à chaque refus : il n'est jamais mémorisé au-delà de l'écran
   * de liage. `null` s'il manque.
   */
  urlLiage: string | null;
  /** Relance la lecture en repassant la carte à l'état « chargement ». */
  recharger: () => void;
}

/**
 * `charger` et `chargerPremier` doivent être stables (des fonctions de module de
 * `api/client.ts`) : l'effet de lecture ne dépend que de la transaction et des relances.
 *
 * `chargerPremier`, s'il est donné, part en même temps que `charger` : une lecture plus rapide
 * que la carte affiche en attendant la réponse de `charger`, jamais après elle. Son échec est
 * tu : `charger` décide de l'état de la carte.
 */
export function useLectureCarte<TLecture extends LectureCarte>(
  hubspotDealId: string,
  charger: (hubspotDealId: string) => Promise<TLecture>,
  chargerPremier?: (hubspotDealId: string) => Promise<TLecture>,
): EtatLecture<TLecture> & {
  /**
   * Remplace la réponse lue, sans relecture : ce qu'une écriture vient de rendre. Liée à la
   * transaction de son rendu : appelée après un changement de transaction, elle n'applique rien.
   */
  appliquer: (lu: TLecture) => void;
} {
  const [statut, setStatut] = useState<StatutCarte>('chargement');
  const [contexte, setContexte] = useState<TLecture | null>(null);
  const [erreur, setErreur] = useState<ErreurApi | null>(null);
  /** Transaction affichée : une réponse obtenue pour une autre n'est plus appliquée. */
  const transactionCourante = useRef(hubspotDealId);
  useEffect(() => {
    transactionCourante.current = hubspotDealId;
  }, [hubspotDealId]);
  /**
   * Jeton de rechargement : l'incrémenter relance l'effet de lecture. C'est l'unique déclencheur,
   * ce qui garantit qu'il n'existe qu'un seul chemin de lecture.
   */
  const [jetonChargement, setJetonChargement] = useState(0);

  useEffect(() => {
    // Ce drapeau évite d'appliquer une réponse périmée : changer de transaction (ou relancer une
    // lecture) pendant qu'une requête est en vol ne doit pas écraser l'état courant avec les
    // données de la requête précédente.
    let actif = true;
    let complet = false;
    if (chargerPremier) {
      chargerPremier(hubspotDealId).then(
        (premier) => {
          if (actif && !complet) {
            setContexte(premier);
            setErreur(null);
            setStatut('pret');
          }
        },
        () => undefined,
      );
    }
    void (async () => {
      try {
        // Une transaction sans étude renvoie `etude: null` : un état vide (HUB-06), pas une
        // erreur.
        const lu = await charger(hubspotDealId);
        if (actif) {
          setContexte(lu);
          setErreur(null);
          setStatut('pret');
        }
      } catch (cause) {
        if (actif) {
          setContexte(null);
          setErreur(normaliserErreur(cause));
          setStatut('erreur');
        }
      } finally {
        complet = true;
      }
    })();
    return () => {
      actif = false;
    };
  }, [hubspotDealId, charger, chargerPremier, jetonChargement]);

  const recharger = useCallback(() => {
    setStatut('chargement');
    setErreur(null);
    setJetonChargement((jeton) => jeton + 1);
  }, []);

  // Une écriture ou une relecture lancée sur la transaction précédente répond après le
  // changement : sa réponse décrit une autre fiche.
  const appliquer = useCallback(
    (lu: TLecture) => {
      if (transactionCourante.current === hubspotDealId) {
        setContexte(lu);
      }
    },
    [hubspotDealId],
  );

  /**
   * AUTH-05 — aucun compte ETIC Members associé. Ce n'est pas une panne mais une action à faire :
   * la carte le traite avant tout autre affichage d'erreur.
   */
  const liageRequis = erreur?.code === CODE_ACCOUNT_LINK_REQUIRED;
  const urlLiage = erreur?.details?.url_liage;

  return {
    statut,
    contexte,
    erreur,
    liageRequis,
    // Hors état de liage, aucun lien n'est exposé : un jeton périmé ne doit pas survivre à
    // l'écran qui l'a reçu.
    urlLiage: liageRequis && typeof urlLiage === 'string' ? urlLiage : null,
    recharger,
    appliquer,
  };
}
