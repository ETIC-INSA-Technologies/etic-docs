import { QueryClient, type QueryKey } from "@tanstack/react-query";
import { ErreurApi } from "@etic-insa/auth";

/**
 * Invalide chacune de ces clés (et tout ce qu'elles préfixent) — la forme commune des
 * `onSuccess`/`onSettled` des mutations, qui composent leurs clés avec les fabriques
 * (`clesEtudes`, `clesDocuments`…) plutôt que de les écrire en dur.
 *
 * Convention des fabriques, la même dans tous les hooks : `tout()` est la racine de la
 * ressource ; une clé paramétrée `<famille>(param)` a pour préfixe `tout<Famille>()`
 * (`balises(typeId)` sous `toutBalises()`) — jamais un pluriel à une lettre de la clé
 * précise. `liste()` est le préfixe auquel `useListePaginee` ajoute les filtres.
 */
export function invaliderCles(queryClient: QueryClient, ...cles: QueryKey[]) {
  for (const queryKey of cles) void queryClient.invalidateQueries({ queryKey });
}

/**
 * Politique de cache commune (ARCHITECTURE.md §8) : `retry: 1`,
 * `refetchOnWindowFocus: false`.
 *
 * `retry` est exprimé en fonction plutôt qu'en nombre pour NE PAS réessayer
 * les erreurs 4xx : rejouer un 401, un 403 ou un 404 ne peut pas
 * réussir, ne ferait que retarder l'affichage de l'état dégradé (NFR-06) et
 * doublerait inutilement les appels. Le budget reste bien d'UNE seule
 * nouvelle tentative, réservée aux pannes réseau et aux 5xx.
 */
export function creerQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (nbEchecs, erreur) => {
          if (erreur instanceof ErreurApi && erreur.status >= 400 && erreur.status < 500) {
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
