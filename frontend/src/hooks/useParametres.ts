import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import { creerParametre, enregistrerParametre, listerParametres } from "../api/parametres";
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

/** ADM-04 — création stricte. Un `409` signifie que la clé a été créée
 *  ailleurs entre-temps : la liste est relue pour la faire apparaître. */
export function useCreerParametre() {
  const queryClient = useQueryClient();
  return useMutation<Parametre, ApiError, { cle: string; valeur: unknown }>({
    mutationFn: ({ cle, valeur }) => creerParametre(cle, valeur),
    onSettled: (_donnees, erreur) => {
      if (erreur === null || erreur.status === 409) {
        void queryClient.invalidateQueries({ queryKey: ["parametres"] });
      }
    },
  });
}
