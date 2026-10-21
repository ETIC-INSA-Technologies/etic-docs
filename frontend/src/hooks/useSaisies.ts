import { createContext, use, useCallback, useEffect, useState } from "react";

/**
 * Saisies ouvertes et non enregistrées d'un écran : une correction en cours d'édition, un
 * acompte modifié. Tant qu'il en reste une, l'action qui les ignorerait (« Générer »,
 * « Confirmer ») est désactivée : la saisie serait perdue sans un mot.
 *
 * Chaque source se signale sous sa clé, et retire son signalement en se démontant — un
 * composant à `key` changeante peut disparaître avec une saisie en cours.
 */
export type SignalerSaisie = (cle: string, enCours: boolean) => void;

export function useSaisies(): { enCours: boolean; signaler: SignalerSaisie } {
  const [cles, setCles] = useState<ReadonlySet<string>>(() => new Set());
  const signaler = useCallback<SignalerSaisie>((cle, enCours) => {
    setCles((avant) => {
      if (avant.has(cle) === enCours) return avant;
      const apres = new Set(avant);
      if (enCours) apres.add(cle);
      else apres.delete(cle);
      return apres;
    });
  }, []);
  return { enCours: cles.size > 0, signaler };
}

/** Porte le `signaler` d'un écran jusqu'aux fenêtres qu'il contient. */
export const SaisiesContext = createContext<SignalerSaisie | null>(null);

/** Signale la saisie `cle` à l'écran qui l'englobe ; sans écran pour l'entendre, ne fait rien. */
export function useSaisieSignalee(cle: string, enCours: boolean) {
  const signaler = use(SaisiesContext);
  useEffect(() => {
    if (signaler === null) return;
    signaler(cle, enCours);
    return () => signaler(cle, false);
  }, [signaler, cle, enCours]);
}

/** Motif affiché à côté d'une action désactivée par une saisie non enregistrée. */
export const MOTIF_SAISIE_EN_COURS = "Enregistrez d'abord vos modifications.";
