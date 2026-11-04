/** Correspondance HubSpot : noms propres au portail (ADM-04, §15.12 du cahier). */
import type {
  CorrespondanceEcriture,
  CorrespondanceHubSpot,
  OptionsCorrespondance,
  VerificationCorrespondance,
} from "../types/api";
import { api } from "./client";

export function lireCorrespondance(signal?: AbortSignal) {
  return api.get<CorrespondanceHubSpot>("/api/v1/correspondance-hubspot", { signal });
}

/** `manage` requis. Options du portail des listes de choix réglables, lues sous le nom de
 *  propriété en vigueur ; accès refusé : `avertissements` ; HubSpot injoignable : `502`. */
export function lireOptionsCorrespondance(signal?: AbortSignal) {
  return api.get<OptionsCorrespondance>("/api/v1/correspondance-hubspot/options", { signal });
}

/** `manage` requis. Seules les valeurs modifiées sont vérifiées sur le portail puis
 *  écrites. Refus : `422`, une erreur par champ (`body.valeurs.<clé>`) ; HubSpot
 *  injoignable : `502`. */
export function enregistrerCorrespondance(valeurs: Record<string, string>) {
  const corps: CorrespondanceEcriture = { valeurs };
  return api.put<CorrespondanceHubSpot>("/api/v1/correspondance-hubspot", corps);
}

/** `manage` requis. Vérifie sur le portail toutes les valeurs en vigueur, sans rien
 *  écrire : une entrée inconnue du portail est un écart (`200`) ; HubSpot injoignable :
 *  `502`. */
export function verifierCorrespondance() {
  return api.post<VerificationCorrespondance>("/api/v1/correspondance-hubspot/verification");
}
