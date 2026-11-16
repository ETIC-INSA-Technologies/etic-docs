import type { ErreurApi } from "@etic-insa/auth";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { listerErreurs, marquerErreursTraitees } from "../api/erreurs";
import { invaliderCles } from "../lib/queryClient";
import type {
  BilanTraitementErreurs,
  NiveauErreur,
  ParamsErreurs,
  TraitementErreurs,
} from "../types/api";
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

/** Niveaux que compte la pastille de la navigation : un avertissement n'y fait pas signe. */
const NIVEAUX_SIGNALES = ["error", "critical"] as const satisfies readonly NiveauErreur[];

/** Nombre d'erreurs ouvertes (avertissements exclus), pour la navigation : relu chaque minute. */
export function useNombreErreursOuvertes() {
  return useQuery<number, ErreurApi>({
    queryKey: clesErreurs.ouvertes(),
    queryFn: async ({ signal }) => {
      const pages = await Promise.all(
        NIVEAUX_SIGNALES.map((niveau) =>
          listerErreurs({ traitee: false, niveau, limit: 1 }, signal),
        ),
      );
      return pages.reduce((somme, page) => somme + page.total, 0);
    },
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
