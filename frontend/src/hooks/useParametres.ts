import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  creerParametre,
  enregistrerParametre,
  listerModelesIa,
  listerParametres,
} from "../api/parametres";
import { CLE_IA_CLE_API } from "../lib/parametres";
import { invaliderCles } from "../lib/queryClient";
import type { ModeleIA, Parametre } from "../types/api";

const clesParametres = {
  liste: () => ["parametres", "liste"] as const,
  modelesIa: () => ["parametres", "ia", "modeles"] as const,
};

/** Un échec (pas de clé, clé refusée) laisse la saisie libre : inutile d'insister.
 *  Chaque lecture est un appel au fournisseur : la liste n'est relue qu'au
 *  changement de clé (`useEnregistrerParametre`). */
export function useModelesIa() {
  return useQuery<ModeleIA[], ErreurApi>({
    queryKey: clesParametres.modelesIa(),
    queryFn: ({ signal }) => listerModelesIa(signal),
    retry: false,
    staleTime: Infinity,
  });
}

/** Liste NON paginée au contrat : ni `limit`, ni `offset`, ni enveloppe. */
export function useParametres() {
  return useQuery<Parametre[], ErreurApi>({
    queryKey: clesParametres.liste(),
    queryFn: ({ signal }) => listerParametres(signal),
  });
}

/** ADM-04 — `manage` requis côté serveur. */
export function useEnregistrerParametre() {
  const queryClient = useQueryClient();
  return useMutation<Parametre, ErreurApi, { cle: string; valeur: unknown }>({
    mutationFn: ({ cle, valeur }) => enregistrerParametre(cle, valeur),
    onSuccess: (_parametre, { cle }) => {
      invaliderCles(queryClient, clesParametres.liste());
      if (cle === CLE_IA_CLE_API) invaliderCles(queryClient, clesParametres.modelesIa());
    },
  });
}

/** ADM-04 — création stricte. Un `409` signifie que la clé a été créée
 *  ailleurs entre-temps : la liste est relue pour la faire apparaître. */
export function useCreerParametre() {
  const queryClient = useQueryClient();
  return useMutation<Parametre, ErreurApi, { cle: string; valeur: unknown }>({
    mutationFn: ({ cle, valeur }) => creerParametre(cle, valeur),
    onSettled: (_donnees, erreur) => {
      if (erreur === null || erreur.status === 409) {
        invaliderCles(queryClient, clesParametres.liste());
      }
    },
  });
}
