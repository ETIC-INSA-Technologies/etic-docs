/**
 * Journal d'audit (NFR-04). LECTURE SEULE, et volontairement : l'API n'expose
 * aucun endpoint de modification, et les droits PostgreSQL de l'application se
 * limitent à INSERT/SELECT sur `evenements_audit` (DATABASE.md §9). Ne pas
 * ajouter ici de fonction d'écriture ou de suppression.
 */
import type { EvenementAudit, Paginated, ParamsAudit } from "../types/api";
import { api, queryString } from "./client";

/**
 * Filtres du journal — DÉRIVÉS du contrat (`GET /api/v1/audit`), pas devinés.
 *
 * Le backend en expose cinq, tous combinables et tous en correspondance
 * EXACTE : `action`, `cible_type`, `cible_id`, `acteur_id`, `correlation_id`.
 * Ce dernier est ce qui rend NFR-08 exploitable depuis l'admin : une requête
 * suivie de bout en bout se relit ici par son identifiant de corrélation.
 * Ajouter un filtre côté front sans l'ajouter au routeur FastAPI ne ferait que
 * produire un paramètre ignoré — d'où la dérivation.
 */
export type FiltresAudit = ParamsAudit;

export function listerEvenementsAudit(filtres: FiltresAudit, signal?: AbortSignal) {
  const qs = queryString({
    action: filtres.action,
    cible_type: filtres.cible_type,
    cible_id: filtres.cible_id,
    acteur_id: filtres.acteur_id,
    correlation_id: filtres.correlation_id,
    tri: filtres.tri,
    sens: filtres.sens,
    limit: filtres.limit,
    offset: filtres.offset,
  });
  return api.get<Paginated<EvenementAudit>>(`/api/v1/audit${qs}`, { signal });
}
