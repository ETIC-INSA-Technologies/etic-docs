import type { ErreurApi } from "@etic-insa/auth";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { listerErreurs, marquerErreursTraitees } from "../api/erreurs";
import { invaliderCles } from "../lib/queryClient";
import type { BilanTraitementErreurs, ParamsErreurs, TraitementErreurs } from "../types/api";
import { useListePaginee } from "./useListePaginee";

export const clesErreurs = {
  tout: () => ["erreurs"] as const,
  liste: () => ["erreurs", "liste"] as const,
  ouvertes: () => ["erreurs", "ouvertes"] as const,
};

/** ADM-07 — le journal, filtré et paginé côté serveur. */
export function useErreurs(filtres: ParamsErreurs) {
  return useListePaginee(clesErreurs.liste(), filtres, listerErreurs);
}

/** Nombre d'erreurs ouvertes, pour la navigation : relu chaque minute. */
export function useNombreErreursOuvertes() {
  return useQuery<number, ErreurApi>({
    queryKey: clesErreurs.ouvertes(),
    queryFn: async ({ signal }) => (await listerErreurs({ traitee: false, limit: 1 }, signal)).total,
    refetchInterval: 60_000,
  });
}

export function useMarquerErreursTraitees() {
  const queryClient = useQueryClient();
  return useMutation<BilanTraitementErreurs, ErreurApi, TraitementErreurs>({
    mutationFn: marquerErreursTraitees,
    onSettled: () => invaliderCles(queryClient, clesErreurs.tout()),
  });
}
