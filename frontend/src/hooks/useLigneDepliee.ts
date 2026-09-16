import { useCallback, useState } from "react";
import type { MouseEvent } from "react";
import { estActivationLigne } from "../lib/ligne";

/**
 * Accordéon à une seule ligne ouverte, pour un tableau dont chaque ligne se déplie en
 * panneau de détail (journal d'audit).
 *
 * `basculerLigne` est le `onClick` de la ligne : il ignore les clics tombés sur un contrôle
 * ou sur une sélection de texte (voir {@link estActivationLigne}) et referme la ligne déjà
 * ouverte. Une seule ligne dépliée à la fois : le détail d'un événement se lit en contexte,
 * pas en pile.
 */
export function useLigneDepliee<K extends string | number>() {
  const [depliee, setDepliee] = useState<K | null>(null);

  const basculer = useCallback((cle: K) => {
    setDepliee((actuelle) => (actuelle === cle ? null : cle));
  }, []);

  const basculerLigne = useCallback(
    (evenement: MouseEvent, cle: K) => {
      if (!estActivationLigne(evenement)) return;
      basculer(cle);
    },
    [basculer],
  );

  return { depliee, basculer, basculerLigne };
}
