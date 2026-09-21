import { useMutation, useQueryClient } from "@tanstack/react-query";
import { listerIncoherences, verifierTransactions } from "../api/incoherences";
import type { ApiError } from "../api/client";
import type { ParamsIncoherences, VerificationTransactions } from "../types/api";
import { useListePaginee } from "./useListePaginee";

export function useIncoherences(filtres: ParamsIncoherences) {
  return useListePaginee("incoherences", filtres, listerIncoherences);
}

/** §5.1.1 — études dont la transaction a disparu de HubSpot : la liste change. */
export function useVerifierTransactions() {
  const queryClient = useQueryClient();
  return useMutation<VerificationTransactions, ApiError, void>({
    mutationFn: verifierTransactions,
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["incoherences"] });
    },
  });
}
