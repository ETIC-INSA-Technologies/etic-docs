/** Authentification — SSO ETIC Members (ARCHITECTURE.md §5.1, §7 ; AUTH-01/02). */
import type { Me, OkResponse, ParamsLogin } from "../types/api";
import { api, queryString, urlApi } from "./client";

/** `GET /api/v1/auth/me` — identité et permissions de la session courante. */
export function getMe(signal?: AbortSignal): Promise<Me> {
  return api.get<Me>("/api/v1/auth/me", { signal });
}

export function postLogout(): Promise<OkResponse> {
  return api.post<OkResponse>("/api/v1/auth/logout");
}

/**
 * Démarre le SSO. `GET /api/v1/auth/login` répond 302 vers ETIC Members :
 * c'est une NAVIGATION du navigateur, pas un `fetch` — un `fetch` suivrait la
 * redirection en arrière-plan et l'utilisateur ne verrait jamais l'écran
 * d'autorisation. Le `state` anti-CSRF est généré et vérifié côté backend.
 *
 * ⚠️ Le paramètre de retour s'appelle `suivant` AU CONTRAT, pas `retour` : le
 * backend mémorise `?suivant=` en session et y renvoie le navigateur après le
 * callback. Un nom différent passerait sans erreur HTTP et perdrait
 * silencieusement le lien profond — d'où le type dérivé de l'OpenAPI. Seul un
 * chemin relatif est accepté côté serveur (anti-redirection ouverte).
 */
export function demarrerSso(suivant?: string): void {
  const parametres: ParamsLogin = { suivant };
  globalThis.location.assign(urlApi(`/api/v1/auth/login${queryString({ ...parametres })}`));
}
