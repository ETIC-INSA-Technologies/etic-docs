import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ApiError } from "../api/client";
import { enregistrerCorrespondance, lireCorrespondance } from "../api/correspondanceHubspot";
import type { CorrespondanceHubSpot } from "../types/api";

const cleCorrespondance = ["correspondance-hubspot"] as const;

export function useCorrespondanceHubspot() {
  return useQuery<CorrespondanceHubSpot, ApiError>({
    queryKey: cleCorrespondance,
    queryFn: ({ signal }) => lireCorrespondance(signal),
  });
}

/** La réponse est la correspondance enregistrée : elle remplace la lecture en cache,
 *  sans relire. Ses avertissements restent sur la mutation, pour l'affichage. */
export function useEnregistrerCorrespondance() {
  const queryClient = useQueryClient();
  return useMutation<CorrespondanceHubSpot, ApiError, Record<string, string>>({
    mutationFn: (valeurs) => enregistrerCorrespondance(valeurs),
    onSuccess: (correspondance) => {
      queryClient.setQueryData(cleCorrespondance, { ...correspondance, avertissements: [] });
    },
  });
}
