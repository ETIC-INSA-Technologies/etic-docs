import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import { listerIncoherences, type FiltresIncoherences } from "../api/incoherences";
import type { Incoherence, Paginated } from "../types/api";

export const clesIncoherences = {
  liste: (filtres: FiltresIncoherences) => ["incoherences", "liste", filtres] as const,
};

export function useIncoherences(filtres: FiltresIncoherences) {
  return useQuery<Paginated<Incoherence>, ApiError>({
    queryKey: clesIncoherences.liste(filtres),
    queryFn: ({ signal }) => listerIncoherences(filtres, signal),
    // Tri, filtre ou changement de page : la page précédente reste affichée jusqu'à
    // l'arrivée de la suivante, plutôt qu'un squelette à chaque clic d'en-tête.
    placeholderData: keepPreviousData,
  });
}
