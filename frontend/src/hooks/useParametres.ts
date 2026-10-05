import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import {
  creerParametre,
  enregistrerParametre,
  listerModelesIa,
  listerParametres,
} from "../api/parametres";
import { CLE_IA_CLE_API } from "../lib/parametres";
import type { ModeleIA, Parametre } from "../types/api";

const clesParametres = {
  liste: () => ["parametres", "liste"] as const,
  modelesIa: () => ["parametres", "ia", "modeles"] as const,
};

/** Un échec (pas de clé, clé refusée) laisse la saisie libre : inutile d'insister.
 *  Chaque lecture est un appel au fournisseur : la liste n'est relue qu'au
 *  changement de clé (`useEnregistrerParametre`). */
export function useModelesIa() {
  return useQuery<ModeleIA[], ApiError>({
    queryKey: clesParametres.modelesIa(),
    queryFn: ({ signal }) => listerModelesIa(signal),
    retry: false,
    staleTime: Infinity,
  });
}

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
    onSuccess: (_parametre, { cle }) => {
      void queryClient.invalidateQueries({ queryKey: clesParametres.liste() });
      if (cle === CLE_IA_CLE_API) {
        void queryClient.invalidateQueries({ queryKey: clesParametres.modelesIa() });
      }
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
        void queryClient.invalidateQueries({ queryKey: clesParametres.liste() });
      }
    },
  });
}
