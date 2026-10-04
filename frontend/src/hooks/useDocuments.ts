import { useMutation, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import { changerStatutDocument, importerDocument, listerDocuments } from "../api/documents";
import type { Document, ParamsDocuments, StatutDocument } from "../types/api";
import { invaliderApresSynchro } from "./useEtudes";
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

/** ADM-02 — le multipart porte le statut choisi à l'import (décision §15.3) ; sans lui, le
 *  serveur refuse en `422`. Succès : la liste est relue, le document importé y apparaît.
 *  L'import resynchronise l'étude d'abord (MET-10), même quand il est refusé ensuite. */
export function useImporterDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ApiError, FormData>({
    mutationFn: importerDocument,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
    onSettled: (document) =>
      invaliderApresSynchro(queryClient, document ? String(document.etude_id) : undefined),
  });
}
