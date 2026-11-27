import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { listerIncoherences, verifierTransactions } from "../api/incoherences";
import type { ErreurApi } from "@etic-insa/auth";
import { invaliderCles } from "../lib/queryClient";
import type { ParamsIncoherences, VerificationTransactions } from "../types/api";
import { optionsListePaginee } from "./useListePaginee";

export const clesIncoherences = {
  tout: () => ["incoherences"] as const,
  liste: () => ["incoherences", "liste"] as const,
  ouvertes: () => ["incoherences", "ouvertes"] as const,
};

/** Nombre d'incohérences ouvertes, pour la navigation : relu chaque minute. */
export function useNombreIncoherencesOuvertes() {
  return useQuery<number, ErreurApi>({
    queryKey: clesIncoherences.ouvertes(),
    queryFn: async ({ signal }) =>
      (await listerIncoherences({ ouvertes_seulement: true, limit: 1 }, signal)).total,
    refetchInterval: 60_000,
  });
}

export function optionsIncoherences(filtres: ParamsIncoherences) {
  return optionsListePaginee(clesIncoherences.liste(), filtres, listerIncoherences);
}

export function useIncoherences(filtres: ParamsIncoherences) {
  return useQuery(optionsIncoherences(filtres));
}

/** §5.1.1 — études dont la transaction a disparu de HubSpot : la liste change. */
export function useVerifierTransactions() {
  const queryClient = useQueryClient();
  return useMutation<VerificationTransactions, ErreurApi, void>({
    mutationFn: verifierTransactions,
    onSettled: () => invaliderCles(queryClient, clesIncoherences.tout()),
  });
}
