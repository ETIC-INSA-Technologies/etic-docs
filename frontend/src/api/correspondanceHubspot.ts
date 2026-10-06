/** Correspondance HubSpot : noms propres au portail (ADM-04, §15.12 du cahier). */
import type { CorrespondanceEcriture, CorrespondanceHubSpot } from "../types/api";
import { api } from "./client";

export function lireCorrespondance(signal?: AbortSignal) {
  return api.get<CorrespondanceHubSpot>("/api/v1/correspondance-hubspot", { signal });
}

/** `manage` requis. Seules les valeurs modifiées sont vérifiées sur le portail puis
 *  écrites. Refus : `422`, une erreur par champ (`body.valeurs.<clé>`) ; HubSpot
 *  injoignable : `502`. */
export function enregistrerCorrespondance(valeurs: Record<string, string>) {
  const corps: CorrespondanceEcriture = { valeurs };
  return api.put<CorrespondanceHubSpot>("/api/v1/correspondance-hubspot", corps);
}
