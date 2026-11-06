/**
 * Les actions de la carte HubSpot, depuis la fiche d'une étude (ADM-06) : frais, taux de
 * rétribution, correction d'incohérence, correction du contenu, dossier Drive. Mêmes services et
 * mêmes refus que la carte, côté serveur.
 */
import { useCallback, useEffect } from "react";
import {
  type UseMutationResult,
  queryOptions,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  confirmerRetribution,
  corrigerContenu,
  corrigerEtude,
  fixerFrais,
  getDossierDrive,
  lireContenuCorrigeable,
  lireFrais,
  lireRetribution,
  listerCorrections,
} from "../api/etudes";
import type { ContenuCorrigeable, CorrectionEtude } from "../types/api";
import { clesEtudes, invaliderApresSynchro } from "./useEtudes";
import { clesIncoherences } from "./useIncoherences";

/** Sous le préfixe des incohérences : elles changent avec elles (synchronisation, correction). */
const cleCorrections = (id: string) => [...clesIncoherences.tout(), "corrections", id] as const;

/** Lien du dossier Drive de l'étude, `null` tant qu'il n'existe pas (il n'est jamais créé ici).
 *  Relu après un import ou une génération, qui peuvent le créer. */
export function useDossierDrive(id: string) {
  return useQuery<string | null, ErreurApi>({
    queryKey: clesEtudes.dossierDrive(id),
    queryFn: async ({ signal }) => (await getDossierDrive(id, signal)).lien,
    staleTime: 5 * 60_000,
    // Drive muet : le lien manque, rien de plus ; pas d'insistance.
    retry: false,
  });
}

/** Corrections d'incohérence que le serveur propose pour l'étude, une par transaction. */
export function useCorrections(id: string, actif: boolean) {
  return useQuery<CorrectionEtude[], ErreurApi>({
    queryKey: cleCorrections(id),
    queryFn: ({ signal }) => listerCorrections(id, signal),
    enabled: actif,
  });
}

/**
 * Une action de l'étude qui passe par une synchronisation côté serveur (MET-10) — même les
 * lectures des frais et des taux, d'où des mutations. Succès ou refus, l'étude, son JSON et ses
 * incohérences ont pu changer : tout ce qui en dépend est relu. `intervenants: false` pour une
 * action qui suit une lecture du dialogue : celle-ci vient de relire les intervenants connus
 * (une lecture HubSpot de toutes les études).
 */
function useActionSynchronisee<R, V = void>(
  id: string,
  action: (id: string, valeur: V) => Promise<R>,
  { intervenants = true } = {},
) {
  const queryClient = useQueryClient();
  return useMutation<R, ErreurApi, V>({
    mutationFn: (valeur) => action(id, valeur),
    onSettled: () => invaliderApresSynchro(queryClient, id, { intervenants }),
  });
}

/** Applique la correction proposée pour une transaction (son identifiant). */
export const useCorriger = (id: string) => useActionSynchronisee(id, corrigerEtude);
/** GEN-17 hors génération — écrit les phases, livrables et éléments client corrigés. */
export const useCorrigerContenu = (id: string) => useActionSynchronisee(id, corrigerContenu);

/** Sous le JSON d'étude : relu avec lui (synchronisation, analyse appliquée, édition). */
const cleContenuCorrigeable = (id: string) => [...clesEtudes.json(id), "contenu"] as const;

/** Ce que « Corriger le contenu » pré-remplit ; `corrections: null` sans phase à corriger. */
export function optionsContenuCorrigeable(id: string) {
  return queryOptions<ContenuCorrigeable, ErreurApi>({
    queryKey: cleContenuCorrigeable(id),
    queryFn: ({ signal }) => lireContenuCorrigeable(id, signal),
  });
}

export function useContenuCorrigeable(id: string) {
  return useQuery(optionsContenuCorrigeable(id));
}

/** Lecture des frais, à chaque ouverture du dialogue (le prix a pu changer dans HubSpot). Elle
 *  resynchronise : un contact associé depuis dans HubSpot entre aux intervenants connus. */
export const useLireFrais = (id: string) => useActionSynchronisee(id, lireFrais);
/** Écrit les frais dans HubSpot : montants du JSON et incohérences de montant suivent. */
export const useFixerFrais = (id: string) =>
  useActionSynchronisee(id, fixerFrais, { intervenants: false });
/** Lecture des taux, à chaque ouverture du dialogue (les intervenants ont pu changer). */
export const useLireRetribution = (id: string) => useActionSynchronisee(id, lireRetribution);
/** Confirme les taux saisis ; le JSON d'étude les porte ensuite. */
export const useConfirmerRetribution = (id: string) =>
  useActionSynchronisee(id, confirmerRetribution, { intervenants: false });

/**
 * Lit à chaque ouverture d'un dialogue (frais, taux : la lecture resynchronise, le prix et les
 * intervenants ont pu changer dans HubSpot) et oublie la lecture à sa fermeture. Rend la
 * relecture, pour « Réessayer ».
 */
export function useLectureAOuverture<R>(
  lecture: UseMutationResult<R, ErreurApi, void>,
  ouvert: boolean,
): () => void {
  const { mutate: lire, reset: oublier } = lecture;
  const relire = useCallback(() => lire(), [lire]);
  useEffect(() => {
    if (!ouvert) return;
    relire();
    return oublier;
  }, [ouvert, relire, oublier]);
  return relire;
}
