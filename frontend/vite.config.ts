import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
// `vitest/config` réexporte `defineConfig` de Vite en acceptant la clé `test` :
// une seule configuration pour le bundler et pour les tests.
import { configDefaults, defineConfig } from "vitest/config";

// Seul test de logique qui ait besoin du navigateur : `apiFetch` signale un 401 par
// un événement émis sur `globalThis` (la fenêtre), que Node n'expose pas.
const testsLogiqueNavigateur = ["src/api/client.test.ts"];

// Cible du proxy de développement : le backend FastAPI tourne à côté de `vite dev`.
// En production, le front est servi par nginx et l'API vit sur la MÊME origine
// (routage assuré par le reverse proxy du VPS) — voir `nginx.conf` et `src/env.ts`.
const backendDev = process.env.VITE_DEV_API_PROXY ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      // Le cookie de session est httpOnly et posé par le backend : en passant par le
      // proxy Vite, le navigateur voit une origine unique, donc pas de cookie tiers.
      "/api": { target: backendDev, changeOrigin: true },
      "/health": { target: backendDev, changeOrigin: true },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
  test: {
    globals: false,
    // Restauration des espions et des globaux simulés avant chaque test : c'est le
    // seul mécanisme, `src/test/setup.ts` ne le refait pas.
    restoreMocks: true,
    unstubGlobals: true,
    // Par défaut, un worker par thread logique moins un (15 sur le poste de Lino), chacun
    // avec son jsdom (~250 Mo) : ce pic a suffi à saturer la VM WSL. Mesuré : 8 workers,
    // 6 à 7 s et 2 Go ; 4 workers, 8 s et 1,1 Go. Quatre au plus. Seule cette clé compte :
    // les projets (`extends: true`) la reprennent, `--maxWorkers` en ligne de commande non.
    maxWorkers: 4,
    // Deux projets pour deux environnements : jsdom ne sert qu'aux composants
    // (`.test.tsx`) ; la logique pure (`.test.ts`) tourne sous `node`, sans payer
    // l'installation d'un DOM. `extends: true` reprend le reste de cette configuration.
    projects: [
      {
        extends: true,
        test: {
          name: "logique",
          environment: "node",
          include: ["src/**/*.test.ts"],
          exclude: [...configDefaults.exclude, ...testsLogiqueNavigateur],
        },
      },
      {
        extends: true,
        test: {
          name: "composants",
          environment: "jsdom",
          include: ["src/**/*.test.tsx", ...testsLogiqueNavigateur],
          setupFiles: ["./src/test/setup.ts"],
        },
      },
    ],
  },
});
