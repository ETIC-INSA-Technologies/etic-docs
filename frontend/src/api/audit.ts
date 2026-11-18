/**
 * Journal d'audit (NFR-04). LECTURE SEULE, et volontairement : l'API n'expose
 * aucun endpoint de modification, et les droits PostgreSQL de l'application se
 * limitent à INSERT/SELECT sur `evenements_audit` (DATABASE.md §9). Ne pas
 * ajouter ici de fonction d'écriture ou de suppression.
 */
import type { ActeurAudit, EvenementAudit, Paginated, ParamsAudit } from "../types/api";
import { chaineRequete } from "@etic-insa/auth";
import { api } from "./client";

/**
 * Filtres du journal (`ParamsAudit`) — DÉRIVÉS du contrat (`GET /api/v1/audit`), pas devinés.
 *
 * Le backend en expose six, tous combinables et tous en correspondance
 * EXACTE : `action`, `cible_type`, `cible_id`, `acteur_type`, `acteur_id`,
 * `correlation_id`.
 * Ce dernier est ce qui rend NFR-08 exploitable depuis l'admin : une requête
 * suivie de bout en bout se relit ici par son identifiant de corrélation.
 * Ajouter un filtre côté front sans l'ajouter au routeur FastAPI ne ferait que
 * produire un paramètre ignoré — d'où la dérivation.
 */
export function listerEvenementsAudit(filtres: ParamsAudit, signal?: AbortSignal) {
  return api.get<Paginated<EvenementAudit>>(`/api/v1/audit${chaineRequete(filtres)}`, { signal });
}

/** Auteurs présents au journal, options du filtre « Auteur » : les membres nommés par
 *  l'annuaire, puis l'acteur système. */
export function listerActeursAudit(signal?: AbortSignal) {
  return api.get<ActeurAudit[]>("/api/v1/audit/acteurs", { signal });
}
