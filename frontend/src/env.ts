/**
 * Configuration à l'exécution (ARCHITECTURE.md §8 et §12).
 *
 * Ordre de résolution : `window.__ENV__` (écrit par l'entrypoint nginx au
 * démarrage du conteneur) → variables `VITE_*` figées au build → défaut.
 * La MÊME image Docker sert donc dev / staging / prod : aucune reconstruction
 * pour changer d'environnement.
 *
 * Rien de secret ne transite ici : `env.js` est servi en clair au navigateur.
 * Le jeton ETIC Members et le secret d'application restent côté backend
 * (ARCHITECTURE.md §5.1).
 */

export interface RuntimeEnv {
  /** Origine de l'API. Vide = même origine que le front (cas nominal en prod,
   *  le reverse proxy du VPS route `/api` vers le backend). */
  API_BASE_URL: string;
  APP_ENV: "dev" | "staging" | "prod";
}

declare global {
  interface Window {
    __ENV__?: Partial<Record<string, string>>;
  }
}

function lire(cle: string, defautBuild: string | undefined): string | undefined {
  const runtime = typeof window === "undefined" ? undefined : window.__ENV__?.[cle];
  // L'entrypoint écrit une chaîne vide quand la variable n'est pas fournie :
  // on retombe alors sur la valeur de build plutôt que d'écraser avec du vide.
  if (runtime !== undefined && runtime !== "" && !runtime.startsWith("__")) return runtime;
  return defautBuild;
}

function normaliserAppEnv(valeur: string | undefined): RuntimeEnv["APP_ENV"] {
  return valeur === "prod" || valeur === "staging" ? valeur : "dev";
}

export const env: RuntimeEnv = {
  API_BASE_URL: (lire("API_BASE_URL", import.meta.env.VITE_API_BASE_URL) ?? "").replace(/\/+$/, ""),
  APP_ENV: normaliserAppEnv(lire("APP_ENV", import.meta.env.VITE_APP_ENV)),
};
