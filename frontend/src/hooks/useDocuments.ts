import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import { changerStatutDocument, importerDocument, listerDocuments } from "../api/documents";
import type { Document, ParamsDocuments, StatutDocument } from "../types/api";
import { useListePaginee } from "./useListePaginee";

export function useDocuments(filtres: ParamsDocuments) {
  return useListePaginee("documents", filtres, listerDocuments);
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

/** ADM-02 — statut encore fixé par un paramètre. TODO(Lot 2 — ADM-02, §8.2) : statut
 *  choisi obligatoirement à l'import, paramètre `documents.statut_import_defaut` retiré. */
export function useImporterDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ApiError, FormData>({
    mutationFn: importerDocument,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
}
