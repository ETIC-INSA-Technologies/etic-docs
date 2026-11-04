import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  creerBalise,
  listerBalises,
  listerProprietesHubSpot,
  listerSourcesBalises,
  modifierBalise,
  supprimerBalise,
} from "../api/balises";
import type { ErreurApi } from "@etic-insa/auth";
import { invaliderCles } from "../lib/queryClient";
import type {
  Balise,
  BaliseEcriture,
  ProprieteHubSpot,
  ProvenanceBalise,
  SourcesBalises,
} from "../types/api";
import { clesBalises, clesTypesDocument } from "./cles";

/** Toutes les balises, triées par clé. */
export function useBalises() {
  return useQuery<Balise[], ErreurApi>({
    queryKey: clesBalises.liste(),
    queryFn: ({ signal }) => listerBalises(signal),
  });
}

/** Catalogue du serveur : ne change qu'avec un déploiement, gardé pour la session. */
export function useSourcesBalises() {
  return useQuery<SourcesBalises, ErreurApi>({
    queryKey: clesBalises.sources(),
    queryFn: ({ signal }) => listerSourcesBalises(signal),
    staleTime: Infinity,
  });
}

/**
 * Requête des propriétés du portail pour une provenance, la même pour la modale et les listes
 * (une lecture partagée). Gardées quelques minutes : le portail change rarement, et la liste
 * des contacts compte des centaines d'entrées. Pas de reprise : HubSpot indisponible se dit
 * tout de suite.
 */
export function optionsProprietesHubSpot(provenance: ProvenanceBalise) {
  return {
    queryKey: clesBalises.proprietes(provenance),
    queryFn: ({ signal }: { signal: AbortSignal }) => listerProprietesHubSpot(provenance, signal),
    staleTime: 5 * 60_000,
    retry: false,
  };
}

/** Propriétés du portail HubSpot pour une provenance (`null` : rien à lire). */
export function useProprietesHubSpot(provenance: ProvenanceBalise | null) {
  return useQuery<ProprieteHubSpot[], ErreurApi>({
    // « transaction » quand il n'y a rien à lire : la clé doit exister, la requête ne part pas.
    ...optionsProprietesHubSpot(provenance ?? "transaction"),
    enabled: provenance !== null,
  });
}

/** Une écriture de balise change le référentiel et les balises servies avec chaque type. */
function useInvalidation() {
  const queryClient = useQueryClient();
  return () => invaliderCles(queryClient, clesBalises.tout(), clesTypesDocument.tout());
}

export function useCreerBalise() {
  const invalider = useInvalidation();
  return useMutation<Balise, ErreurApi, BaliseEcriture>({
    mutationFn: creerBalise,
    onSuccess: invalider,
  });
}

export function useModifierBalise() {
  const invalider = useInvalidation();
  return useMutation<Balise, ErreurApi, { id: number; corps: BaliseEcriture }>({
    mutationFn: ({ id, corps }) => modifierBalise(id, corps),
    onSuccess: invalider,
  });
}

export function useSupprimerBalise() {
  const invalider = useInvalidation();
  return useMutation<null, ErreurApi, number>({
    mutationFn: supprimerBalise,
    onSuccess: invalider,
  });
}
