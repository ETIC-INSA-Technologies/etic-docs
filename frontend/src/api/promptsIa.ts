/** Prompts IA : textes donnés au fournisseur d'IA, réglables (ADM-04). */
import type { PromptIA, PromptIAEcriture } from "../types/api";
import { api } from "./client";

export function listerPromptsIa(signal?: AbortSignal) {
  return api.get<PromptIA[]>("/api/v1/prompts-ia", { signal });
}

/** `manage` requis. Texte vide ou trop long : `422` sur `body.texte`. Un texte
 *  identique au défaut supprime le réglage. */
export function enregistrerPromptIa(cle: string, texte: string) {
  const corps: PromptIAEcriture = { texte };
  return api.put<PromptIA>(`/api/v1/prompts-ia/${encodeURIComponent(cle)}`, corps);
}

/** `manage` requis. Rétablit le texte par défaut. */
export function reinitialiserPromptIa(cle: string) {
  return api.delete<PromptIA>(`/api/v1/prompts-ia/${encodeURIComponent(cle)}`);
}
