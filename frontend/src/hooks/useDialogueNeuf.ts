import { useCallback, useState } from "react";

/**
 * Un dialogue qui repart d'un formulaire neuf à chaque ouverture : `cle` change à chaque
 * demande (à passer en `key`), et le dialogue fermé reste monté le temps de son animation.
 * `monte` : il a été demandé au moins une fois — avant, rien n'est monté ni lu.
 *
 * `demandesExternes` : un compteur de demandes tenu ailleurs (un geste de la page parente) ;
 * chaque incrément ouvre le dialogue, comme `ouvrir`.
 */
export function useDialogueNeuf(demandesExternes = 0) {
  const [demandesLocales, setDemandesLocales] = useState(0);
  // Le nombre de demandes au moment de la dernière fermeture : ouvert tant qu'une demande
  // l'a suivie.
  const [fermeA, setFermeA] = useState(0);
  const demandes = demandesExternes + demandesLocales;

  const ouvrir = useCallback(() => setDemandesLocales((n) => n + 1), []);
  const onOuvertChange = useCallback(
    (ouvert: boolean) => {
      if (!ouvert) setFermeA(demandes);
    },
    [demandes],
  );

  return { cle: demandes, monte: demandes > 0, ouvert: demandes > fermeA, ouvrir, onOuvertChange };
}
