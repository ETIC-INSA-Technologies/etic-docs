/** Paramètres applicatifs persistés (ADM-04, DATABASE.md §4.8). */
import type {
  ModeleIA,
  Parametre,
  ParametreCreation,
  ParametreEcriture,
  ReglageParametre,
} from "../types/api";
import { api } from "./client";

/** Le registre des réglages que le code consomme : défaut, bornes et refus de chaque clé. */
export function listerReglagesParametres(signal?: AbortSignal) {
  return api.get<ReglageParametre[]>("/api/v1/parametres/reglages", { signal });
}

/** Modèles proposés au réglage `ia.modele`, lus chez le fournisseur avec la clé
 *  enregistrée, les plus récents d'abord. Sans clé : `404` ; clé refusée : `502`. */
export function listerModelesIa(signal?: AbortSignal) {
  return api.get<ModeleIA[]>("/api/v1/parametres/ia/modeles", { signal });
}

/** ⚠️ Non paginé au contrat : `GET /api/v1/parametres` renvoie un tableau nu et
 *  n'accepte aucun paramètre de requête — la table est bornée par nature. */
export function listerParametres(signal?: AbortSignal) {
  return api.get<Parametre[]>("/api/v1/parametres", { signal });
}

/** `manage` requis. La valeur est un JSON libre (scalaire ou objet) : figer un
 *  type par clé imposerait une migration du contrat à chaque paramètre (ADM-04).
 *  Le défaut d'une clé du registre la supprime : la réponse est alors `null`. */
export function enregistrerParametre(cle: string, valeur: unknown) {
  const corps: ParametreEcriture = { valeur };
  return api.put<Parametre | null>(`/api/v1/parametres/${encodeURIComponent(cle)}`, corps);
}

/** Création **stricte** (`manage` requis) : `409 conflict` si la clé existe
 *  déjà, là où `PUT` l'écraserait. Clé mal formée : `400` ; valeur refusée
 *  pour une clé lue par l'application : `422`. */
export function creerParametre(cle: string, valeur: unknown) {
  const corps: ParametreCreation = { cle, valeur };
  return api.post<Parametre>("/api/v1/parametres", corps);
}
