import { type QueryClient, useMutation, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import { changerStatutDocument, importerDocument, listerDocuments } from "../api/documents";
import { invaliderCles } from "../lib/queryClient";
import type { Document, ParamsDocuments, StatutDocument } from "../types/api";
import { invaliderApresSynchro } from "./useEtudes";
import { useListePaginee } from "./useListePaginee";

export const clesDocuments = {
  tout: () => ["documents"] as const,
  liste: () => ["documents", "liste"] as const,
};

/** Relit tout ce qui montre des documents : un document créé, exporté ou changé de statut. */
export function invaliderDocuments(queryClient: QueryClient) {
  invaliderCles(queryClient, clesDocuments.tout());
}

export function useDocuments(filtres: ParamsDocuments) {
  return useListePaginee(clesDocuments.liste(), filtres, listerDocuments);
}

/** DATA-03 — la transition est validée par le backend ; un refus revient en
 *  409 `invalid_status_transition`. Succès : la liste est relue, pour que le
 *  nouveau statut ET les transitions qu'il ouvre s'affichent. */
export function useChangerStatutDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ApiError, { id: number; statut: StatutDocument }>({
    mutationFn: ({ id, statut }) => changerStatutDocument(id, statut),
    onSuccess: () => invaliderDocuments(queryClient),
  });
}

/**
 * ADM-02 — le multipart porte le statut choisi à l'import (décision §15.3) ; sans lui, le
 * serveur refuse en `422`. Succès : la liste est relue, le document importé y apparaît.
 *
 * L'import resynchronise l'étude d'abord (MET-10), même quand il est refusé ensuite : il
 * rend donc caduc tout ce qu'une resynchronisation change, listes d'études et intervenants
 * compris — un contact que HubSpot vient d'associer entre au JSON, donc au filtre par
 * intervenant. L'étude est lue dans le formulaire, qui la porte même quand l'import échoue.
 */
export function useImporterDocument() {
  const queryClient = useQueryClient();
  return useMutation<Document, ApiError, FormData>({
    mutationFn: importerDocument,
    onSuccess: () => invaliderDocuments(queryClient),
    onSettled: (_document, _erreur, formulaire) => {
      const etudeId = formulaire.get("etude_id");
      if (typeof etudeId === "string") invaliderApresSynchro(queryClient, etudeId);
    },
  });
}
