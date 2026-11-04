/**
 * Client HTTP UNIQUE du front admin (ARCHITECTURE.md §8), sur le client commun
 * des applications ETIC (`creerClientHttp` de `@etic-insa/auth`).
 *
 * Aucun autre module n'appelle `fetch` : tout passe par ici, sans quoi la
 * gestion des erreurs, du 401 et des cookies se disperserait. Le client commun
 * tient l'enveloppe d'erreur (`ErreurApi`), le délai maximal (30 s), la page
 * HTML reçue à la place de JSON (`reponse_non_json`) et le `FormData` envoyé
 * tel quel.
 *
 * Authentification — `credentials: "include"` : la session est portée par un
 * cookie httpOnly posé par le backend (ARCHITECTURE.md §5.1). Le front ne lit,
 * ne stocke et n'envoie AUCUN jeton : les jetons SSO ETIC Members restent en
 * base côté serveur ; le cookie ne porte qu'une clé de session opaque.
 *
 * Sur tout 401, `signalerNonAuthentifie` prévient l'`AuthProvider`
 * (`app/Root.tsx`), qui efface la session ; `ProtectedRoute` renvoie alors vers
 * `/login` : le client ne connaît pas le routeur.
 */
import { creerClientHttp, PREFIXE_PAR_DEFAUT, signalerNonAuthentifie } from "@etic-insa/auth";
import { env } from "../env";

/** Routes d'authentification du backend (`etic_auth`, `AuthProvider`), sur l'origine de
 *  l'API : `/login`, `/callback`, `/me`, `/preferences`, `/logout`. */
export const PREFIXE_AUTH = `${env.API_BASE_URL}${PREFIXE_PAR_DEFAUT}`;

export const api = creerClientHttp({
  base: env.API_BASE_URL,
  credentials: "include",
  surNonAuthentifie: signalerNonAuthentifie,
});
