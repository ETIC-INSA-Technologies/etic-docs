/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Repli de build pour `window.__ENV__.API_BASE_URL` (voir `src/env.ts`). */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
