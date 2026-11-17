/** Configuration commune des tests de composants vitest (projet `composants`, happy-dom).
 *  Espions et globaux simulés sont restaurés par `vite.config.ts` (`restoreMocks`,
 *  `unstubGlobals`), pas ici. */
import { cleanup, configure } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";
import "../valeurAbsente";
import { installMatchMedia, setMobileViewport, setSearchDelay } from "@etic-insa/ui/test";

// Les attentes (`findBy…`, `waitFor`) attendent un état, jamais une durée : 1 s par défaut
// ne suffit pas quand vitest partage la machine avec d'autres suites. Un délai unique ici,
// plutôt que des `timeout` épars.
configure({ asyncUtilTimeout: 3000 });

// Le `matchMedia` de happy-dom suit sa fenêtre de 1 024 px, sous le seuil mobile
// d'@etic-insa/ui : sans doublure, tout composant qui passe par `useIsMobile` (la coquille,
// donc toute page montée sous elle) s'afficherait en mobile, sans moyen d'en changer.
installMatchMedia();

// Les recherches attendent 300 ms de frappe par défaut : une attente réelle à chaque recherche
// simulée, qu'aucun test n'éprouve. Un `delai` passé explicitement reste respecté.
setSearchDelay(0);

// Chaque test part de l'affichage « ordinateur », celui de base ; le mobile s'opte explicitement.
beforeEach(() => setMobileViewport(false));

afterEach(() => {
  // La configuration est en `globals: false` : testing-library n'enregistre
  // alors PAS son nettoyage automatique, et les rendus successifs
  // s'accumuleraient dans le même document (« found multiple elements »).
  cleanup();
  // Le DOM de test garde `localStorage` d'un test à l'autre : une colonne masquée par un test
  // (préférences de colonnes) ne doit pas l'être encore au suivant. De même `sessionStorage` :
  // un dépôt retenu pour un lien (page de dépôt) ne doit pas l'être au test suivant.
  localStorage.clear();
  sessionStorage.clear();
});
