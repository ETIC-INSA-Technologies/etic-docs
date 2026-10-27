/**
 * Saisies ouvertes et non enregistrées d'une fenêtre : une correction en cours d'édition, un
 * acompte modifié. Tant qu'il en reste une, l'action qui les ignorerait (« Générer le document »,
 * « Appliquer le phasage ») est désactivée : la saisie serait perdue sans un mot. Même règle,
 * même phrase que l'admin (`frontend/src/hooks/useSaisies.ts`).
 *
 * Chaque source se signale sous sa clé, et retire son signalement en se démontant — un composant
 * à `key` changeante peut disparaître avec une saisie en cours.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from 'react';

export type SignalerSaisie = (cle: string, enCours: boolean) => void;

/** `cles` : les saisies ouvertes, pour l'action qui n'en attend que certaines (une relance avec
 *  un contexte n'attend pas son propre texte, mais une correction ouverte). */
export function useSaisies(): {
  enCours: boolean;
  cles: ReadonlySet<string>;
  signaler: SignalerSaisie;
} {
  const [cles, setCles] = useState<ReadonlySet<string>>(() => new Set());
  const signaler = useCallback<SignalerSaisie>((cle, enCours) => {
    setCles((avant) => {
      if (avant.has(cle) === enCours) {
        return avant;
      }
      const apres = new Set(avant);
      if (enCours) {
        apres.add(cle);
      } else {
        apres.delete(cle);
      }
      return apres;
    });
  }, []);
  return { enCours: cles.size > 0, cles, signaler };
}

/** Porte le `signaler` d'une fenêtre jusqu'aux blocs qu'elle contient. */
export const SaisiesContext = createContext<SignalerSaisie | null>(null);

/** Signale la saisie `cle` à la fenêtre qui l'englobe ; sans fenêtre pour l'entendre, rien. */
export function useSaisieSignalee(cle: string, enCours: boolean): void {
  const signaler = useContext(SaisiesContext);
  useEffect(() => {
    if (signaler === null) {
      return undefined;
    }
    signaler(cle, enCours);
    return () => {
      signaler(cle, false);
    };
  }, [signaler, cle, enCours]);
}

/** Motif affiché sous une action désactivée par une saisie non enregistrée. */
export const MOTIF_SAISIE_EN_COURS = 'Enregistrez d’abord vos modifications.';
