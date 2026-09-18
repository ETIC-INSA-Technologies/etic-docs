import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import {
  changerStatutDocument,
  importerDocument,
  listerDocuments,
  type FiltresDocuments,
} from "../api/documents";
import type { Document, Paginated, StatutDocument } from "../types/api";

const clesDocuments = {
  liste: (filtres: FiltresDocuments) => ["documents", "liste", filtres] as const,
};

export function useDocuments(filtres: FiltresDocuments) {
  return useQuery<Paginated<Document>, ApiError>({
    queryKey: clesDocuments.liste(filtres),
    queryFn: ({ signal }) => listerDocuments(filtres, signal),
    // Tri, filtre ou changement de page : la page précédente reste affichée jusqu'à
    // l'arrivée de la suivante, plutôt qu'un squelette à chaque clic d'en-tête.
    placeholderData: keepPreviousData,
  });
}

/** DATA-03 — la transition est validée par le backend ; un refus revient en
 *  409 `invalid_status_transition`. Succès : la liste est relue, pour que le
 *  nouveau statut ET les transitions qu'il ouvre s'affichent. */
export function useChangerStatutDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ApiError, { id: number; statut: StatutDocument }>({
    mutationFn: ({ id, statut }) => changerStatutDocument(id, statut),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}

/** ADM-02 — le statut à l'import est fixé par un paramètre applicatif (§15.3). */
export function useImporterDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ApiError, FormData>({
    mutationFn: importerDocument,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}
