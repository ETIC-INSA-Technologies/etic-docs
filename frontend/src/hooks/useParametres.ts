import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  creerParametre,
  enregistrerParametre,
  listerReglagesParametres,
  listerModelesIa,
  listerParametres,
} from "../api/parametres";
import { CLE_IA_CLE_API } from "../lib/parametres";
import { invaliderCles } from "../lib/queryClient";
import type { ModeleIA, Parametre, ReglageParametre } from "../types/api";

const clesParametres = {
  liste: () => ["parametres", "liste"] as const,
  reglages: () => ["parametres", "reglages"] as const,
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

/** Le registre est celui du code du serveur : relu à chaque ouverture de la page, il suit un
 *  déploiement qui change un défaut ou une borne. */
export function useReglagesParametres() {
  return useQuery<ReglageParametre[], ErreurApi>({
    queryKey: clesParametres.reglages(),
    queryFn: ({ signal }) => listerReglagesParametres(signal),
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
  return useMutation<Parametre | null, ErreurApi, { cle: string; valeur: unknown }>({
    mutationFn: ({ cle, valeur }) => enregistrerParametre(cle, valeur),
    onSuccess: (parametre, { cle }) => {
      // La réponse est la valeur enregistrée — ou `null`, la clé supprimée au retour au défaut :
      // elle remplace l'ancienne dans la liste, sans la relire, et le formulaire, qui y compare
      // sa saisie, ne se croit pas modifié entre-temps.
      queryClient.setQueryData<Parametre[]>(clesParametres.liste(), (liste) => {
        // Liste pas encore lue : rien à mettre à jour, elle sera lue entière.
        if (liste === undefined) return liste;
        if (parametre === null) return liste.filter((ligne) => ligne.cle !== cle);
        return liste.some((ligne) => ligne.cle === cle)
          ? liste.map((ligne) => (ligne.cle === cle ? parametre : ligne))
          : [...liste, parametre];
      });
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
