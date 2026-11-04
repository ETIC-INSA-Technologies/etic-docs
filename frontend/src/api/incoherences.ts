/** Incohérences entre les études et leurs transactions HubSpot (cahier §5.1.1). */
import type {
  Incoherence,
  Paginated,
  ParamsIncoherences,
  VerificationTransactions,
} from "../types/api";
import { chaineRequete } from "@etic-insa/auth";
import { api } from "./client";

/**
 * Une incohérence ne se corrige pas dans ETIC Docs mais dans HubSpot, et se
 * lève d'elle-même à la vérification suivante.
 */
export function listerIncoherences(filtres: ParamsIncoherences, signal?: AbortSignal) {
  return api.get<Paginated<Incoherence>>(`/api/v1/incoherences${chaineRequete(filtres)}`, {
    signal,
  });
}

/**
 * Vérifie que la transaction de chaque étude existe encore dans HubSpot : ouvre
 * `transaction_introuvable` pour les études fantômes, la lève pour les
 * transactions restaurées. Seule écriture de l'écran — et elle ne fait que
 * vérifier.
 */
export function verifierTransactions() {
  return api.post<VerificationTransactions>("/api/v1/incoherences/verifier");
}
