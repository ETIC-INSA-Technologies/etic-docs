/** Configuration commune des tests vitest (jsdom). */
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => {
  // La configuration est en `globals: false` : testing-library n'enregistre
  // alors PAS son nettoyage automatique, et les rendus successifs
  // s'accumuleraient dans le même document (« found multiple elements »).
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});
