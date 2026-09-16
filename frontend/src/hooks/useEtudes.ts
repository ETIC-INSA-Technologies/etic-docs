import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import {
  creerEtude,
  enregistrerEtudeJson,
  getEtude,
  getEtudeJson,
  listerEtudes,
  resynchroniserEtude,
  type FiltresEtudes,
} from "../api/etudes";
import type { Etude, EtudeJson, Paginated } from "../types/api";

export const clesEtudes = {
  liste: (filtres: FiltresEtudes) => ["etudes", "liste", filtres] as const,
  detail: (id: string) => ["etudes", "detail", id] as const,
  json: (id: string) => ["etudes", "json", id] as const,
};

export function useEtudes(filtres: FiltresEtudes) {
  return useQuery<Paginated<Etude>, ApiError>({
    queryKey: clesEtudes.liste(filtres),
    queryFn: ({ signal }) => listerEtudes(filtres, signal),
    // Tri, filtre ou changement de page : la page précédente reste affichée jusqu'à
    // l'arrivée de la suivante, plutôt qu'un squelette à chaque clic d'en-tête.
    placeholderData: keepPreviousData,
  });
}

export function useEtude(id: string) {
  return useQuery<Etude, ApiError>({
    queryKey: clesEtudes.detail(id),
    queryFn: ({ signal }) => getEtude(id, signal),
    enabled: id !== "",
  });
}

export function useEtudeJson(id: string) {
  return useQuery<EtudeJson, ApiError>({
    queryKey: clesEtudes.json(id),
    queryFn: ({ signal }) => getEtudeJson(id, signal),
    enabled: id !== "",
  });
}

/** ADM-05 — édition contrôlée. Le serveur valide (MET-07) et recalcule (MET-06) :
 *  on réinjecte SA réponse dans le cache plutôt que l'objet envoyé, sinon
 *  l'écran afficherait des champs calculés obsolètes. */
export function useEnregistrerEtudeJson(id: string) {
  const queryClient = useQueryClient();
  return useMutation<EtudeJson, ApiError, Record<string, unknown>>({
    mutationFn: (payload) => enregistrerEtudeJson(id, payload),
    onSuccess: (json) => {
      queryClient.setQueryData(clesEtudes.json(id), json);
    },
  });
}

/** MET-09 — une incohérence avec la transaction revient en 409, consignée côté serveur. */
export function useResynchroniserEtude(id: string) {
  const queryClient = useQueryClient();
  return useMutation<EtudeJson, ApiError, void>({
    mutationFn: () => resynchroniserEtude(id),
    onSuccess: (json) => {
      queryClient.setQueryData(clesEtudes.json(id), json);
      void queryClient.invalidateQueries({ queryKey: clesEtudes.detail(id) });
    },
    // Succès (incohérence levée) ou refus (incohérence consignée) : le bandeau change.
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["incoherences"] });
    },
  });
}

/**
 * §5.1.1 — création de l'étude d'une transaction. Invalide les études (une CC
 * peut naître avec son BC) et les incohérences (un doublon refusé en crée une).
 */
export function useCreerEtude() {
  const queryClient = useQueryClient();
  return useMutation<Etude, ApiError, string>({
    mutationFn: creerEtude,
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["etudes"] });
      void queryClient.invalidateQueries({ queryKey: ["incoherences"] });
    },
  });
}
