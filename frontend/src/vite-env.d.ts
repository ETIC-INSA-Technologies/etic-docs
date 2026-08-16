/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Repli de build pour `window.__ENV__.API_BASE_URL` (voir `src/env.ts`). */
  readonly VITE_API_BASE_URL?: string;
  /** Repli de build pour `window.__ENV__.APP_ENV`. */
  readonly VITE_APP_ENV?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
