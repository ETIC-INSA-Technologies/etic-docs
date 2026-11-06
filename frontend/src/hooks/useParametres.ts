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

/** Un échec (clé refusée, fournisseur injoignable) laisse la saisie libre : inutile
 *  d'insister. Sans clé lisible (`active` faux), rien n'est demandé : le serveur
 *  répondrait 404. Chaque lecture est un appel au fournisseur : la liste n'est
 *  relue qu'au changement de clé (`useEnregistrerParametre`). */
export function useModelesIa(active: boolean) {
  return useQuery<ModeleIA[], ErreurApi>({
    queryKey: clesParametres.modelesIa(),
    queryFn: ({ signal }) => listerModelesIa(signal),
    enabled: active,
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
    onSuccess: (parametre, { cle }) => {
      // La réponse est la valeur enregistrée : elle remplace l'ancienne dans la liste, sans la
      // relire — le formulaire, qui y compare sa saisie, ne se croit pas modifié entre-temps.
      queryClient.setQueryData<Parametre[]>(clesParametres.liste(), (liste) =>
        liste?.some((ligne) => ligne.cle === cle)
          ? liste.map((ligne) => (ligne.cle === cle ? parametre : ligne))
          : [...(liste ?? []), parametre],
      );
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
