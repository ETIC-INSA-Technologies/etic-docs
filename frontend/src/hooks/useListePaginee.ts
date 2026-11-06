import { keepPreviousData, queryOptions, useQuery } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import type { Paginated } from "../types/api";

/**
 * Page d'une liste paginée côté serveur, sous la clé `[...prefixe, filtres]` — le préfixe
 * vient de la fabrique de clés de la ressource (`clesDocuments.liste()`…), celle-là même
 * que les mutations invalident.
 *
 * Tri, filtre ou changement de page : la page précédente reste affichée jusqu'à
 * l'arrivée de la suivante, plutôt qu'un squelette à chaque clic d'en-tête.
 */
export function optionsListePaginee<T, F>(
  prefixe: readonly unknown[],
  filtres: F,
  lister: (filtres: F, signal: AbortSignal) => Promise<Paginated<T>>,
) {
  return queryOptions<Paginated<T>, ErreurApi>({
    queryKey: [...prefixe, filtres],
    queryFn: ({ signal }) => lister(filtres, signal),
    placeholderData: keepPreviousData,
  });
}

export function useListePaginee<T, F>(
  prefixe: readonly unknown[],
  filtres: F,
  lister: (filtres: F, signal: AbortSignal) => Promise<Paginated<T>>,
) {
  return useQuery(optionsListePaginee(prefixe, filtres, lister));
}
