/**
 * Fermeture d'une fenêtre (`Modal`) dont le succès fait disparaître le déclencheur : l'entrée de
 * menu d'un document envoyé en signature, la ligne d'un document supprimé.
 *
 * `closeOverlay` ne ferme rien sur-le-champ : il demande la fermeture à l'hôte. Une `Modal`
 * démontée avant que l'hôte l'ait fermée laisse son voile flou sur toute la fiche. La suite, qui
 * démonte le déclencheur, attend donc le `onClose` de la fenêtre, que l'hôte appelle une fois
 * celle-ci fermée.
 */

import { useExtensionActions } from '@hubspot/ui-extensions';
import { useCallback, useRef } from 'react';

import type { EmplacementOnglet } from '../extension.ts';

/** Délai après lequel la suite part même si l'hôte n'a pas signalé la fermeture. */
const DELAI_SECOURS_MS = 2000;

export interface FermetureFenetre {
  /** Referme la fenêtre, sans suite. */
  fermer: () => void;
  /** Referme la fenêtre ; `suite` est appelée une fois qu'elle l'est. */
  fermerPuis: (suite: () => void) => void;
  /** À brancher sur le `onClose` de la fenêtre. */
  aLaFermeture: () => void;
}

export function useFermetureFenetre(id: string): FermetureFenetre {
  // Seul `closeOverlay` referme une fenêtre : `reactions.closeModal` est sans effet (2026.03).
  const { closeOverlay } = useExtensionActions<EmplacementOnglet>();
  const enAttente = useRef<(() => void) | null>(null);

  const fermer = useCallback(() => {
    closeOverlay(id);
  }, [closeOverlay, id]);

  const aLaFermeture = useCallback(() => {
    const suite = enAttente.current;
    enAttente.current = null;
    suite?.();
  }, []);

  const fermerPuis = useCallback(
    (suite: () => void) => {
      enAttente.current = suite;
      closeOverlay(id);
      // Secours : sans `onClose` de l'hôte, la carte garderait l'état d'avant l'écriture.
      setTimeout(aLaFermeture, DELAI_SECOURS_MS);
    },
    [closeOverlay, id, aLaFermeture],
  );

  return { fermer, fermerPuis, aLaFermeture };
}
