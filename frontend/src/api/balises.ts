/** Référentiel des balises, partagé par les types de documents. */
import type {
  Balise,
  BaliseEcriture,
  ProprieteHubSpot,
  ProvenanceBalise,
  SourcesBalises,
} from "../types/api";
import { api } from "./client";

/** Toutes les balises, triées par clé — tableau nu, non paginé. */
export function listerBalises(signal?: AbortSignal) {
  return api.get<Balise[]>("/api/v1/balises", { signal });
}

/**
 * Provenances et données préparées par ETIC Docs, proposables comme source d'une balise.
 * Le catalogue vit dans le code du serveur : il ne change qu'avec un déploiement.
 */
export function listerSourcesBalises(signal?: AbortSignal) {
  return api.get<SourcesBalises>("/api/v1/balises/sources", { signal });
}

/**
 * Propriétés du portail HubSpot qu'une balise de cette provenance peut afficher, lues sur le
 * portail à chaque appel ; 502 quand HubSpot ne répond pas.
 */
export function listerProprietesHubSpot(provenance: ProvenanceBalise, signal?: AbortSignal) {
  return api.get<ProprieteHubSpot[]>(`/api/v1/balises/proprietes-hubspot/${provenance}`, {
    signal,
  });
}

/** Refus en 422 sur le champ fautif (clé prise ou mal formée, source, format). */
export function creerBalise(corps: BaliseEcriture) {
  return api.post<Balise>("/api/v1/balises", corps);
}

/** Remplace la définition ; les types qui l'emploient suivent. */
export function modifierBalise(id: number, corps: BaliseEcriture) {
  return api.put<Balise>(`/api/v1/balises/${id}`, corps);
}

/** Supprime la balise et la retire des types qui l'employaient. */
export function supprimerBalise(id: number) {
  return api.delete<null>(`/api/v1/balises/${id}`);
}
