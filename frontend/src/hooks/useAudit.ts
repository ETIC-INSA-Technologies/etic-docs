import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { listerEvenementsAudit, type FiltresAudit } from "../api/audit";
import type { ApiError } from "../api/client";
import type { EvenementAudit, Paginated } from "../types/api";

export const clesAudit = {
  liste: (filtres: FiltresAudit) => ["audit", "liste", filtres] as const,
};

/** NFR-04 — consultation réservée à `manage`, LECTURE SEULE : il n'existe
 *  volontairement aucun hook de mutation sur le journal d'audit. */
export function useAudit(filtres: FiltresAudit) {
  return useQuery<Paginated<EvenementAudit>, ApiError>({
    queryKey: clesAudit.liste(filtres),
    queryFn: ({ signal }) => listerEvenementsAudit(filtres, signal),
    // Tri, filtre ou changement de page : la page précédente reste affichée jusqu'à
    // l'arrivée de la suivante, plutôt qu'un squelette à chaque clic d'en-tête.
    placeholderData: keepPreviousData,
  });
}
