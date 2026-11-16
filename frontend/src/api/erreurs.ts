/**
 * Journal des erreurs (ADM-07) : consultation et marquage « traitée ». Aucune
 * suppression : le serveur purge une erreur 90 jours après sa dernière occurrence.
 */
import type {
  BilanTraitementErreurs,
  ErreurJournal,
  Paginated,
  ParamsErreurs,
  TraitementErreurs,
} from "../types/api";
import { chaineRequete } from "@etic-insa/auth";
import { api } from "./client";

export function listerErreurs(filtres: ParamsErreurs, signal?: AbortSignal) {
  return api.get<Paginated<ErreurJournal>>(`/api/v1/erreurs${chaineRequete(filtres)}`, { signal });
}

/** Toutes les erreurs des filtres, dans leur ordre, par pages de 200 (le maximum du contrat). */
export async function listerToutesErreurs(
  filtres: Omit<ParamsErreurs, "limit" | "offset">,
): Promise<ErreurJournal[]> {
  const erreurs: ErreurJournal[] = [];
  for (;;) {
    const page = await listerErreurs({ ...filtres, limit: 200, offset: erreurs.length });
    erreurs.push(...page.items);
    if (page.items.length === 0 || erreurs.length >= page.total) return erreurs;
  }
}

/** Les erreurs ouvertes de `ids`, ou toutes celles des filtres (pas les deux). */
export function marquerErreursTraitees(corps: TraitementErreurs) {
  return api.post<BilanTraitementErreurs>("/api/v1/erreurs/traitement", corps);
}
