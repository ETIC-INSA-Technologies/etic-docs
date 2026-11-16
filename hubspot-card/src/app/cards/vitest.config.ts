import { defineConfig } from 'vitest/config';

/**
 * Tests de la carte : `createRenderer` de `@hubspot/ui-extensions/testing` rend les composants du
 * SDK dans son propre arbre, sans DOM — l'environnement `node` par défaut suffit.
 */
export default defineConfig({
  test: {
    // Avant chaque test : espions `vi.spyOn` défaits (`restoreMocks`), et simulations des
    // `vi.mock` vidées de leurs appels et de leurs réponses (`mockReset`) — `restoreMocks` seul
    // ne les touche pas, et un test hériterait des réponses du précédent.
    restoreMocks: true,
    mockReset: true,
    // Le défaut (un worker par thread logique) a déjà saturé la VM WSL. Deux suffisent à une
    // suite de deux secondes, dominée par le démarrage de chaque worker.
    maxWorkers: 2,
  },
});
