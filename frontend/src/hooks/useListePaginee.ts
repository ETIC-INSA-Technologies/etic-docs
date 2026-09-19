import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import type { Paginated } from "../types/api";

/**
 * Page d'une liste paginée côté serveur, sous la clé `[racine, "liste", filtres]` — la
 * forme que les mutations invalident (`["documents"]`, `["etudes", "liste"]`…).
 *
 * Tri, filtre ou changement de page : la page précédente reste affichée jusqu'à
 * l'arrivée de la suivante, plutôt qu'un squelette à chaque clic d'en-tête.
 */
export function useListePaginee<T, F>(
  racine: string,
  filtres: F,
  lister: (filtres: F, signal: AbortSignal) => Promise<Paginated<T>>,
) {
  return useQuery<Paginated<T>, ApiError>({
    queryKey: [racine, "liste", filtres],
    queryFn: ({ signal }) => lister(filtres, signal),
    placeholderData: keepPreviousData,
  });
}
