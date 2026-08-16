import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import { enregistrerParametre, listerParametres } from "../api/parametres";
import type { Parametre } from "../types/api";

export const clesParametres = {
  liste: () => ["parametres", "liste"] as const,
};

/** Liste NON paginée au contrat : ni `limit`, ni `offset`, ni enveloppe. */
export function useParametres() {
  return useQuery<Parametre[], ApiError>({
    queryKey: clesParametres.liste(),
    queryFn: ({ signal }) => listerParametres(signal),
  });
}

/** ADM-04 — `manage` requis côté serveur. */
export function useEnregistrerParametre() {
  const queryClient = useQueryClient();
  return useMutation<Parametre, ApiError, { cle: string; valeur: unknown }>({
    mutationFn: ({ cle, valeur }) => enregistrerParametre(cle, valeur),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["parametres"] });
    },
  });
}
