/** Études et JSON d'étude (ARCHITECTURE.md §7 ; ADM-05, MET-06/07/08/09). */
import type {
  ContexteEtude,
  Etude,
  EtudeCreation,
  EtudeJson,
  EtudeJsonEcriture,
  Paginated,
  ParamsEtudes,
} from "../types/api";
import { api, queryString } from "./client";

/** Filtres DÉRIVÉS du contrat : `numero` (identifiant exact), `hubspot_deal_id` et
 *  `type_contrat` — répétable, il INCLUT les types cités et exclut donc les autres. */
export type FiltresEtudes = ParamsEtudes;

export function listerEtudes(filtres: FiltresEtudes, signal?: AbortSignal) {
  const qs = queryString({
    numero: filtres.numero,
    hubspot_deal_id: filtres.hubspot_deal_id,
    type_contrat: filtres.type_contrat ?? undefined,
    recherche: filtres.recherche,
    tri: filtres.tri,
    sens: filtres.sens,
    limit: filtres.limit,
    offset: filtres.offset,
  });
  return api.get<Paginated<Etude>>(`/api/v1/etudes${qs}`, { signal });
}

/**
 * Création de l'étude d'une transaction HubSpot (§5.1.1).
 *
 * Seul l'identifiant de transaction est envoyé : nom, type de contrat et
 * identifiant d'étude sont LUS DANS HUBSPOT par le serveur. Un formulaire qui
 * les proposerait deviendrait une seconde voie d'attribution de l'identifiant.
 */
export function creerEtude(hubspotDealId: string) {
  const corps: EtudeCreation = { hubspot_deal_id: hubspotDealId };
  return api.post<Etude>("/api/v1/etudes", corps);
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

/** MET-09 — refusée en 409 tant que l'étude est incohérente avec sa transaction. */
export function resynchroniserEtude(id: string) {
  return api.post<EtudeJson>(`/api/v1/etudes/${encodeURIComponent(id)}/resynchroniser`);
}

/** GEN-01 — contexte agrégé ; une source indisponible est nommée, jamais inventée. */
export function getContexteEtude(id: string, signal?: AbortSignal) {
  return api.get<ContexteEtude>(`/api/v1/etudes/${encodeURIComponent(id)}/contexte`, {
    signal,
  });
}
