/** Paramètres applicatifs persistés (ADM-04, DATABASE.md §4.8). */
import type { Parametre, ParametreEcriture } from "../types/api";
import { api } from "./client";

/** ⚠️ Non paginé au contrat : `GET /api/v1/parametres` renvoie un tableau nu et
 *  n'accepte aucun paramètre de requête — la table est bornée par nature. */
export function listerParametres(signal?: AbortSignal) {
  return api.get<Parametre[]>("/api/v1/parametres", { signal });
}

/** `manage` requis. La valeur est un JSON libre (scalaire ou objet) : figer un
 *  type par clé imposerait une migration du contrat à chaque paramètre (ADM-04). */
export function enregistrerParametre(cle: string, valeur: unknown) {
  const corps: ParametreEcriture = { valeur };
  return api.put<Parametre>(`/api/v1/parametres/${encodeURIComponent(cle)}`, corps);
}
