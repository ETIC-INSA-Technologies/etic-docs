/** Incohérences entre les études et leurs transactions HubSpot (cahier §5.1.1). */
import type { Incoherence, Paginated, ParamsIncoherences } from "../types/api";
import { api, queryString } from "./client";

/**
 * Lecture seule : une incohérence ne se corrige pas dans ETIC Docs mais dans
 * HubSpot, et se lève d'elle-même à la vérification suivante. L'API n'expose
 * aucune écriture, et le front n'en invente pas.
 */
export function listerIncoherences(filtres: ParamsIncoherences, signal?: AbortSignal) {
  return api.get<Paginated<Incoherence>>(`/api/v1/incoherences${queryString(filtres)}`, {
    signal,
  });
}
