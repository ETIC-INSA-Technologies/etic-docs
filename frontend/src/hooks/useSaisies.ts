import { createContext, use, useCallback, useEffect, useState } from "react";
import { basculer } from "../lib/ensembles";

/**
 * Saisies ouvertes et non enregistrées d'un écran : une correction en cours d'édition, un
 * acompte modifié. Tant qu'il en reste une, l'action qui les ignorerait (« Générer »,
 * « Confirmer ») est désactivée : la saisie serait perdue sans un mot.
 *
 * Chaque source se signale sous sa clé, et retire son signalement en se démontant — un
 * composant à `key` changeante peut disparaître avec une saisie en cours.
 */
export type SignalerSaisie<K = string> = (cle: K, enCours: boolean) => void;

/** Les saisies signalées, et la fonction stable qui les signale : ce que tiennent l'écran de
 *  génération ou de phasage (`useSaisies`) comme la garde de la fiche d'une étude. */
export function useSaisiesSignalees<K>(): [ReadonlySet<K>, SignalerSaisie<K>] {
  const [cles, setCles] = useState<ReadonlySet<K>>(() => new Set());
  const signaler = useCallback<SignalerSaisie<K>>(
    (cle, enCours) => setCles((avant) => basculer(avant, cle, enCours)),
    [],
  );
  return [cles, signaler];
}

/** `cles` : les saisies ouvertes, pour l'action qui n'en attend que certaines (une relance avec
 *  un contexte n'attend pas son propre texte, mais une correction ouverte). */
export function useSaisies(): {
  enCours: boolean;
  cles: ReadonlySet<string>;
  signaler: SignalerSaisie;
} {
  const [cles, signaler] = useSaisiesSignalees<string>();
  return { enCours: cles.size > 0, cles, signaler };
}

/** Signale la saisie `cle` à `signaler`, et la retire au démontage ; sans `signaler`, ne fait
 *  rien. */
export function useSignalement<K>(signaler: SignalerSaisie<K> | null, cle: K, enCours: boolean) {
  useEffect(() => {
    if (signaler === null) return;
    signaler(cle, enCours);
    return () => signaler(cle, false);
  }, [signaler, cle, enCours]);
}

/** Porte le `signaler` d'un écran jusqu'aux fenêtres qu'il contient. */
export const SaisiesContext = createContext<SignalerSaisie | null>(null);

/** Signale la saisie `cle` à l'écran qui l'englobe ; sans écran pour l'entendre, ne fait rien. */
export function useSaisieSignalee(cle: string, enCours: boolean) {
  useSignalement(use(SaisiesContext), cle, enCours);
}

/** Motif affiché à côté d'une action désactivée par une saisie non enregistrée. */
export const MOTIF_SAISIE_EN_COURS = "Enregistrez d'abord vos modifications.";
