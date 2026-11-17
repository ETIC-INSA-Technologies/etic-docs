import { realpathSync } from "node:fs";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { eticPackagesSources } from "@etic-insa/ui/vite";
import { searchForWorkspaceRoot } from "vite";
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
  plugins: [
    // En développement seulement (`vite`, hors vitest) : les sources locales d'etic-packages
    // (`@etic-insa/ui` et `@etic-insa/auth`) à la place des paquets installés, une seule copie
    // de react-query pour que l'`AuthProvider` des sources voie le `QueryClient` de
    // l'application. Build, tests et CI : toujours les paquets installés.
    eticPackagesSources({ auth: true, dedupe: ["@tanstack/react-query"] }),
    tailwindcss(),
    react(),
  ],
  server: {
    port: 5173,
    proxy: {
      // Le cookie de session est httpOnly et posé par le backend : en passant par le
      // proxy Vite, le navigateur voit une origine unique, donc pas de cookie tiers.
      "/api": { target: backendDev, changeOrigin: true },
    },
    fs: {
      // Dans un worktree, node_modules est un lien vers celui du checkout principal
      // (scripts/preparer-worktree.sh) : Vite suit le lien et refuserait (403) les fichiers
      // servis depuis là, les polices @fontsource en premier.
      // Les modules communs à la carte et à l'admin vivent dans la carte (ARCHITECTURE.md §9) :
      // hors de `frontend/`, ils sont servis par ce chemin.
      allow: [
        searchForWorkspaceRoot(process.cwd()),
        realpathSync(fileURLToPath(new URL("./node_modules", import.meta.url))),
        fileURLToPath(new URL("../hubspot-card/src/app/cards/commun", import.meta.url)),
      ],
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
    // Par défaut, un worker par thread logique moins un (15 sur le poste de développement), chacun
    // avec son DOM : ce pic a suffi à saturer la VM WSL. Quatre au plus. Seule cette clé
    // compte : les projets (`extends: true`) la reprennent, `--maxWorkers` en ligne de
    // commande non.
    maxWorkers: 4,
    // Le barrel d'@etic-insa/ui tire des milliers de modules, que Node relirait pour chaque
    // fichier de test isolé : pré-bundlé une fois, mis en cache sous node_modules/.vite.
    deps: { optimizer: { client: { enabled: true, include: ["@etic-insa/ui"] } } },
    // Deux projets pour deux environnements : le DOM ne sert qu'aux composants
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
          // happy-dom plutôt que jsdom, comme ETIC Members : moins fidèle au navigateur (la
          // mise en page se contrôle au navigateur, pas ici), mais bien plus rapide à créer :
          // suite complète, avec @etic-insa/ui pré-bundlé, 29 s sous jsdom, 12,6 s ici.
          environment: "happy-dom",
          include: ["src/**/*.test.tsx", ...testsLogiqueNavigateur],
          setupFiles: ["./src/test/setup.ts"],
        },
      },
    ],
  },
});
