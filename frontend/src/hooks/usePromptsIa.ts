import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import { enregistrerPromptIa, listerPromptsIa, reinitialiserPromptIa } from "../api/promptsIa";
import type { PromptIA } from "../types/api";

const clePrompts = ["prompts-ia"] as const;

export function usePromptsIa() {
  return useQuery<PromptIA[], ErreurApi>({
    queryKey: clePrompts,
    queryFn: ({ signal }) => listerPromptsIa(signal),
  });
}

/** La réponse est le prompt tel qu'enregistré : elle remplace son entrée en cache. */
function useRemplacerEnCache() {
  const queryClient = useQueryClient();
  return (prompt: PromptIA) =>
    queryClient.setQueryData<PromptIA[]>(clePrompts, (avant) =>
      avant?.map((entree) => (entree.cle === prompt.cle ? prompt : entree)),
    );
}

export function useEnregistrerPromptIa() {
  const remplacer = useRemplacerEnCache();
  return useMutation<PromptIA, ErreurApi, { cle: string; texte: string }>({
    mutationFn: ({ cle, texte }) => enregistrerPromptIa(cle, texte),
    onSuccess: remplacer,
  });
}

export function useReinitialiserPromptIa() {
  const remplacer = useRemplacerEnCache();
  return useMutation<PromptIA, ErreurApi, string>({
    mutationFn: (cle) => reinitialiserPromptIa(cle),
    onSuccess: remplacer,
  });
}
