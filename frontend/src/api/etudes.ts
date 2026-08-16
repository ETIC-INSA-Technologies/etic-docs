/** Études et JSON d'étude (ARCHITECTURE.md §7 ; ADM-05, MET-06/07/08/09). */
import type {
  ContexteEtude,
  Etude,
  EtudeJson,
  EtudeJsonEcriture,
  Paginated,
  ParamsEtudes,
} from "../types/api";
import { api, queryString } from "./client";

/** Filtres DÉRIVÉS du contrat : `numero` (exact, 4 chiffres) et
 *  `hubspot_deal_id` — le second n'existait pas dans les types devinés. */
export type FiltresEtudes = ParamsEtudes;

export function listerEtudes(filtres: FiltresEtudes, signal?: AbortSignal) {
  const qs = queryString({
    numero: filtres.numero,
    hubspot_deal_id: filtres.hubspot_deal_id,
    limit: filtres.limit,
    offset: filtres.offset,
  });
  return api.get<Paginated<Etude>>(`/api/v1/etudes${qs}`, { signal });
}

export function getEtude(id: string, signal?: AbortSignal) {
  return api.get<Etude>(`/api/v1/etudes/${encodeURIComponent(id)}`, { signal });
}

export function getEtudeJson(id: string, signal?: AbortSignal) {
  return api.get<EtudeJson>(`/api/v1/etudes/${encodeURIComponent(id)}/json`, { signal });
}

/**
 * `PUT /api/v1/etudes/{id}/json` — édition contrôlée (ADM-05).
 * Le serveur valide contre le schéma Pydantic versionné (MET-07) et RECALCULE
 * les champs calculés (MET-06) : toute valeur envoyée pour `prix_phase`,
 * `prix_total` ou `nb_jeh_total` est ignorée. Le front les affiche donc en
 * lecture seule plutôt que de prétendre les piloter.
 *
 * `payload` est un objet libre AU CONTRAT (`EtudeJsonIn.payload: dict`) : la
 * validation métier appartient au serveur, qui répond `json_schema_invalid`
 * (422) avec le détail des champs fautifs. Le typer plus finement ici ferait
 * refuser côté front des payloads que le serveur sait rejeter en expliquant
 * pourquoi.
 */
export function enregistrerEtudeJson(id: string, payload: Record<string, unknown>) {
  const corps: EtudeJsonEcriture = { payload };
  return api.put<EtudeJson>(`/api/v1/etudes/${encodeURIComponent(id)}/json`, corps);
}

/** MET-09 — stub backend au Lot 1 (§15.5) : répond 501 `not_implemented`. */
export function resynchroniserEtude(id: string) {
  return api.post<EtudeJson>(`/api/v1/etudes/${encodeURIComponent(id)}/resynchroniser`);
}

/** GEN-01 — stub backend au Lot 1 : répond 501 `not_implemented`. */
export function getContexteEtude(id: string, signal?: AbortSignal) {
  return api.get<ContexteEtude>(`/api/v1/etudes/${encodeURIComponent(id)}/contexte`, {
    signal,
  });
}
