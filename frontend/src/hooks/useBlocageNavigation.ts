import { useEffect } from "react";
import { useBlocker } from "react-router-dom";

/**
 * Retient une navigation qui quitterait un formulaire modifié.
 *
 * C'est la raison pour laquelle le routeur est un DATA ROUTER
 * (`createBrowserRouter`) et non `<BrowserRouter>` : `useBlocker` n'existe que
 * là (ARCHITECTURE.md §8). Sans cela, un clic sur « Documents » depuis un JSON
 * d'étude en cours d'édition perdrait la saisie sans un mot.
 *
 * Le `beforeunload` couvre le second cas — fermeture d'onglet ou rechargement —
 * que le routeur ne voit pas passer.
 */
export function useBlocageNavigation(actif: boolean, message: string) {
  const blocage = useBlocker(
    ({ currentLocation, nextLocation }) =>
      actif && currentLocation.pathname !== nextLocation.pathname,
  );

  useEffect(() => {
    if (!actif) return;
    function surFermeture(evenement: BeforeUnloadEvent) {
      evenement.preventDefault();
    }
    globalThis.addEventListener("beforeunload", surFermeture);
    return () => globalThis.removeEventListener("beforeunload", surFermeture);
  }, [actif]);

  useEffect(() => {
    if (blocage.state !== "blocked") return;
    // `confirm` natif : sobre, accessible, et surtout impossible à manquer.
    if (globalThis.confirm(message)) blocage.proceed();
    else blocage.reset();
  }, [blocage, message]);
}
