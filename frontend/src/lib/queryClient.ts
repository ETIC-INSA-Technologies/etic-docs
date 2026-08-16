import { QueryClient } from "@tanstack/react-query";
import { ApiError } from "../api/client";

/**
 * Politique de cache commune (ARCHITECTURE.md §8) : `retry: 1`,
 * `refetchOnWindowFocus: false`.
 *
 * `retry` est exprimé en fonction plutôt qu'en nombre pour NE PAS réessayer
 * les erreurs 4xx : rejouer un 401, un 403, un 404 ou un 501 ne peut pas
 * réussir, ne ferait que retarder l'affichage de l'état dégradé (NFR-06) et
 * doublerait inutilement les appels. Le budget reste bien d'UNE seule
 * nouvelle tentative, réservée aux pannes réseau et aux 5xx.
 */
export function creerQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (nbEchecs, erreur) => {
          if (erreur instanceof ApiError && erreur.status >= 400 && erreur.status < 500) {
            return false;
          }
          return nbEchecs < 1;
        },
        refetchOnWindowFocus: false,
        staleTime: 30_000,
      },
      mutations: {
        // Une mutation n'est jamais rejouée automatiquement : un import ou une
        // édition du JSON d'étude doit rester une action unique et auditable.
        retry: false,
      },
    },
  });
}
