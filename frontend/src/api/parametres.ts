/** Paramètres applicatifs persistés (ADM-04, DATABASE.md §4.8). */
import type {
  EssaiCanalAlertes,
  ModeleIA,
  Parametre,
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

/** Poste un message d'essai dans le canal Slack des alertes saisi, même non enregistré.
 *  Sans app Slack ou canal inaccessible : `409` qui dit quoi faire ; Slack en panne : `502`. */
export function essayerCanalAlertes(canal: string) {
  const corps: EssaiCanalAlertes = { canal };
  return api.post<null>("/api/v1/parametres/slack/essai-alertes", corps);
}

/** ⚠️ Non paginé au contrat : `GET /api/v1/parametres` renvoie un tableau nu et
 *  n'accepte aucun paramètre de requête — la table est bornée par nature. */
export function listerParametres(signal?: AbortSignal) {
  return api.get<Parametre[]>("/api/v1/parametres", { signal });
}

/** `manage` requis. La valeur est propre à chaque clé du registre, validée par
 *  le serveur (`422`) ; une clé hors registre est refusée (`400`). Le défaut
 *  d'une clé la supprime : la réponse est alors `null`. */
export function enregistrerParametre(cle: string, valeur: unknown) {
  const corps: ParametreEcriture = { valeur };
  return api.put<Parametre | null>(`/api/v1/parametres/${encodeURIComponent(cle)}`, corps);
}
