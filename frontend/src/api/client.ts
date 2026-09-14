/**
 * Client HTTP UNIQUE du front admin (ARCHITECTURE.md §8).
 *
 * Aucun autre module n'appelle `fetch` : tout passe par ici, sans quoi la
 * gestion des erreurs, du 401 et des cookies se disperserait.
 *
 * Authentification — `credentials: "include"` : la session est portée par un
 * cookie httpOnly `eticdocs_session` posé par le backend (ARCHITECTURE.md
 * §5.1). Le front ne lit, ne stocke et n'envoie AUCUN jeton : les jetons SSO
 * ETIC Members restent en base côté serveur ; le cookie ne porte qu'une clé
 * de session opaque.
 * Il n'y a donc pas d'en-tête `Authorization` à construire ici — c'est
 * volontaire, ne pas en rajouter.
 */
import { env } from "../env";
import type { ErreurEnveloppe } from "../types/api";

/** Événement global émis sur 401 — voir `AuthContext` qui le convertit en
 *  retour vers `/login`. Passer par un événement évite de coupler le client
 *  HTTP au routeur. */
export const EVENEMENT_NON_AUTHENTIFIE = "eticdocs:non-authentifie";

/**
 * Erreur applicative normalisée. `code` est la chaîne machine STABLE de
 * l'enveloppe backend (`forbidden`, `json_schema_invalid`, `not_implemented`,
 * `external_service_unavailable`…) : c'est sur elle que l'interface branche
 * ses états dégradés, jamais sur le texte du message.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown> | null;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> | null = null,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }

  /** Vrai pour un endpoint encore stubbé côté backend (501, ARCHITECTURE.md §1.1). */
  get estAVenir(): boolean {
    return this.code === "not_implemented" || this.status === 501;
  }

  /** Vrai quand HubSpot / le Drive / ETIC Members est indisponible (NFR-06). */
  get estServiceExterneIndisponible(): boolean {
    return (
      this.code === "external_service_unavailable" || this.status === 502 || this.status === 503
    );
  }
}

/** Erreur réseau : le serveur n'a même pas répondu. Status 0 par convention. */
export const CODE_RESEAU = "network_error";

/**
 * Délai au-delà duquel une requête est abandonnée (ms).
 *
 * Le backend borne tous ses appels sortants (NFR-07) ; le navigateur, lui, n'a
 * aucun timeout par défaut. Sans cette borne, un proxy qui cesse de répondre
 * laisse un écran en chargement indéfini — pas un état dégradé lisible, ce que
 * NFR-06 refuse. La valeur est confortable : elle protège d'un blocage, pas
 * d'une requête lente. La carte HubSpot pose la même borne de son côté.
 */
export const DELAI_MAX_REQUETE_MS = 30_000;

/** Signal combinant l'annulation de l'appelant (react-query) et le délai maximal. */
function signalAvecDelai(signal: AbortSignal | null | undefined): AbortSignal | undefined {
  const delai = AbortSignal.timeout(DELAI_MAX_REQUETE_MS);
  if (!signal) return delai;
  // `AbortSignal.any` garde la raison du premier signal déclenché : une requête
  // annulée par react-query reste distinguable d'un délai dépassé.
  return typeof AbortSignal.any === "function" ? AbortSignal.any([signal, delai]) : signal;
}

/**
 * L'API a répondu 200 avec autre chose que du JSON — en pratique : `/api/*`
 * n'est PAS routé vers le backend et le reverse proxy a servi l'`index.html`
 * de la SPA. Sans ce garde-fou, `GET /api/v1/auth/me` renvoie une CHAÎNE HTML
 * que le front prend pour un `Me` : session fantôme, aucun droit, écran
 * « Accès non autorisé » et déconnexion sans effet. Un défaut de déploiement
 * doit se voir, pas se déguiser en problème de permissions.
 */
export const CODE_REPONSE_NON_JSON = "reponse_non_json";

type CorpsInconnu = unknown;

/**
 * Extrait `{ error: { code, message, details } }` d'un corps de réponse.
 * Tolérant par construction : un backend en panne, un reverse proxy ou une
 * page HTML d'erreur ne renvoient PAS l'enveloppe, et le front doit malgré
 * tout afficher quelque chose de lisible (NFR-06) — jamais « undefined ».
 *
 * Exporté pour être testé unitairement.
 */
export function analyserEnveloppeErreur(status: number, corps: CorpsInconnu): ApiError {
  const enveloppe = corps as Partial<ErreurEnveloppe> | null | undefined;
  const erreur = enveloppe?.error;

  if (erreur && typeof erreur === "object" && typeof erreur.code === "string") {
    const message =
      typeof erreur.message === "string" && erreur.message.trim() !== ""
        ? erreur.message
        : messageParDefaut(status);
    const details =
      erreur.details && typeof erreur.details === "object"
        ? (erreur.details as Record<string, unknown>)
        : null;
    return new ApiError(status, erreur.code, message, details);
  }

  return new ApiError(status, codeParDefaut(status), messageParDefaut(status));
}

function codeParDefaut(status: number): string {
  if (status === 401) return "unauthenticated";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 422) return "validation_error";
  if (status === 501) return "not_implemented";
  if (status === 502 || status === 503) return "external_service_unavailable";
  return "internal_error";
}

function messageParDefaut(status: number): string {
  if (status === 401) return "Session expirée ou absente. Reconnectez-vous.";
  if (status === 403) return "Permission insuffisante pour cette action.";
  if (status === 404) return "Ressource introuvable.";
  if (status === 409) return "Conflit : la ressource a changé entre-temps.";
  if (status === 422) return "Données invalides.";
  if (status === 501) return "Fonctionnalité non encore disponible.";
  if (status === 502 || status === 503) {
    return "Un service externe est momentanément indisponible. Réessayez dans quelques instants.";
  }
  if (status >= 500) return "Erreur interne du serveur.";
  return "La requête n'a pas abouti.";
}

/** Construit l'URL absolue d'un chemin d'API. */
export function urlApi(chemin: string): string {
  return `${env.API_BASE_URL}${chemin.startsWith("/") ? chemin : `/${chemin}`}`;
}

/** Valeurs scalaires acceptées dans une chaîne de requête. `boolean` y figure
 *  parce que le contrat en expose (`GET /api/v1/types-document?actifs_seulement`). */
export type ValeurQuery =
  | string
  | number
  | boolean
  | undefined
  | null
  | readonly (string | number)[];

/** Sérialise des paramètres de requête en ignorant les valeurs vides —
 *  les filtres non renseignés ne doivent pas apparaître dans l'URL. */
export function queryString(params: Record<string, ValeurQuery>): string {
  const usp = new URLSearchParams();
  for (const [cle, valeur] of Object.entries(params)) {
    if (valeur === undefined || valeur === null || valeur === "") continue;
    // Paramètre répétable (`type_contrat=CE&type_contrat=BC`) : une occurrence par valeur,
    // forme que FastAPI lit comme une liste.
    if (Array.isArray(valeur)) {
      for (const element of valeur) usp.append(cle, String(element));
      continue;
    }
    usp.set(cle, String(valeur));
  }
  const rendu = usp.toString();
  return rendu ? `?${rendu}` : "";
}

export interface OptionsRequete extends Omit<RequestInit, "body"> {
  body?: unknown;
  /** Corps déjà encodé (multipart d'import de document p. ex.) : passé tel quel. */
  bodyBrut?: BodyInit;
}

/** Vrai si la réponse annonce du JSON — seul format que produit l'API (§3.3). */
function estJson(reponse: Response): boolean {
  return (reponse.headers.get("content-type") ?? "").includes("application/json");
}

async function lireCorps(reponse: Response): Promise<unknown> {
  if (reponse.status === 204 || reponse.headers.get("content-length") === "0") return null;
  if (estJson(reponse)) {
    try {
      return await reponse.json();
    } catch {
      // Corps annoncé JSON mais tronqué : on ne masque pas l'incident,
      // l'appelant recevra le code par défaut du statut HTTP.
      return null;
    }
  }
  try {
    return await reponse.text();
  } catch {
    return null;
  }
}

/**
 * Appel d'API. Lève systématiquement une `ApiError` en cas d'échec : aucun
 * appelant n'a à inspecter un `Response`.
 */
export async function apiFetch<T>(chemin: string, options: OptionsRequete = {}): Promise<T> {
  const { body, bodyBrut, headers, signal, ...reste } = options;

  const entetes = new Headers(headers);
  let charge: BodyInit | undefined;
  if (bodyBrut !== undefined) {
    // `FormData` : surtout NE PAS fixer Content-Type, le navigateur doit
    // écrire lui-même la frontière multipart.
    charge = bodyBrut;
  } else if (body !== undefined) {
    entetes.set("Content-Type", "application/json");
    charge = JSON.stringify(body);
  }
  if (!entetes.has("Accept")) entetes.set("Accept", "application/json");

  let reponse: Response;
  try {
    reponse = await fetch(urlApi(chemin), {
      ...reste,
      headers: entetes,
      body: charge,
      signal: signalAvecDelai(signal),
      // Session par cookie httpOnly : sans cela, aucune requête n'est authentifiée.
      credentials: "include",
    });
  } catch (cause) {
    throw new ApiError(
      0,
      CODE_RESEAU,
      "Impossible de joindre le serveur. Vérifiez votre connexion.",
      { cause: cause instanceof Error ? cause.message : String(cause) },
    );
  }

  if (reponse.ok) {
    const corps = await lireCorps(reponse);
    if (corps !== null && !estJson(reponse)) {
      throw new ApiError(
        reponse.status,
        CODE_REPONSE_NON_JSON,
        "L'API a répondu autre chose que du JSON. Le routage de /api vers le backend " +
          "est probablement absent : contactez l'administrateur du déploiement.",
        { chemin, content_type: reponse.headers.get("content-type") },
      );
    }
    return corps as T;
  }

  const erreur = analyserEnveloppeErreur(reponse.status, await lireCorps(reponse));

  if (reponse.status === 401) {
    // Un seul point d'émission : l'interface décide quoi en faire
    // (redirection vers /login) sans que le client HTTP connaisse le routeur.
    globalThis.dispatchEvent?.(new CustomEvent(EVENEMENT_NON_AUTHENTIFIE, { detail: erreur }));
  }

  throw erreur;
}

export const api = {
  get: <T>(chemin: string, options?: OptionsRequete) =>
    apiFetch<T>(chemin, { ...options, method: "GET" }),
  post: <T>(chemin: string, body?: unknown, options?: OptionsRequete) =>
    apiFetch<T>(chemin, { ...options, method: "POST", body }),
  put: <T>(chemin: string, body?: unknown, options?: OptionsRequete) =>
    apiFetch<T>(chemin, { ...options, method: "PUT", body }),
  patch: <T>(chemin: string, body?: unknown, options?: OptionsRequete) =>
    apiFetch<T>(chemin, { ...options, method: "PATCH", body }),
  delete: <T>(chemin: string, options?: OptionsRequete) =>
    apiFetch<T>(chemin, { ...options, method: "DELETE" }),
};
