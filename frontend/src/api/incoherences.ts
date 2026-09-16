/** Incohérences entre les études et leurs transactions HubSpot (cahier §5.1.1). */
import type { Incoherence, Paginated, ParamsIncoherences } from "../types/api";
import { api, queryString } from "./client";

export type FiltresIncoherences = ParamsIncoherences;

/**
 * Lecture seule : une incohérence ne se corrige pas dans ETIC Docs mais dans
 * HubSpot, et se lève d'elle-même à la vérification suivante. L'API n'expose
 * aucune écriture, et le front n'en invente pas.
 */
export function listerIncoherences(filtres: FiltresIncoherences, signal?: AbortSignal) {
  const qs = queryString({
    ouvertes_seulement: filtres.ouvertes_seulement,
    etude: filtres.etude,
    hubspot_deal_id: filtres.hubspot_deal_id,
    tri: filtres.tri,
    sens: filtres.sens,
    limit: filtres.limit,
    offset: filtres.offset,
  });
  return api.get<Paginated<Incoherence>>(`/api/v1/incoherences${qs}`, { signal });
}
