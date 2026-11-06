import { useUnsavedChangesWarning } from "@etic-insa/ui";
import { useBlocker, type Location } from "react-router-dom";

/** Par défaut, changer seulement de paramètres d'URL (un filtre, un tiroir) reste dans la page. */
function memeChemin(courante: Location, suivante: Location) {
  return courante.pathname === suivante.pathname;
}

/**
 * R9 — une page dont le formulaire est modifié retient la navigation qui le quitterait (à passer
 * à `UnsavedChangesDialog`), et la fermeture de l'onglet.
 *
 * `modifie` : une fonction est lue au moment de naviguer ou de quitter, pas au dernier rendu —
 * pour un état changé dans le même geste que l'adresse. `resteDansLaPage` dit quelles
 * navigations gardent la saisie (même chemin par défaut).
 */
export function useGardeNavigation(
  modifie: boolean | (() => boolean),
  resteDansLaPage: (courante: Location, suivante: Location) => boolean = memeChemin,
) {
  useUnsavedChangesWarning(modifie);
  return useBlocker(
    ({ currentLocation, nextLocation }) =>
      (typeof modifie === "function" ? modifie() : modifie) &&
      !resteDansLaPage(currentLocation, nextLocation),
  );
}
