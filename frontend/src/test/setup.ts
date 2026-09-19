/** Configuration commune des tests de composants vitest (projet `composants`, jsdom).
 *  Espions et globaux simulés sont restaurés par `vite.config.ts` (`restoreMocks`,
 *  `unstubGlobals`), pas ici. */
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  // La configuration est en `globals: false` : testing-library n'enregistre
  // alors PAS son nettoyage automatique, et les rendus successifs
  // s'accumuleraient dans le même document (« found multiple elements »).
  cleanup();
  // jsdom garde `localStorage` d'un test à l'autre : une colonne masquée par un test
  // (préférences de colonnes) ne doit pas l'être encore au suivant.
  localStorage.clear();
});
