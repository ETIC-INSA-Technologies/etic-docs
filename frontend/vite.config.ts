import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
// `vitest/config` réexporte `defineConfig` de Vite en acceptant la clé `test` :
// une seule configuration pour le bundler et pour les tests.
import { defineConfig } from "vitest/config";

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
    environment: "jsdom",
    globals: false,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    restoreMocks: true,
  },
});
