import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  enregistrerCorrespondance,
  lireCorrespondance,
  verifierCorrespondance,
} from "../api/correspondanceHubspot";
import type { CorrespondanceHubSpot, VerificationCorrespondance } from "../types/api";

const cleCorrespondance = ["correspondance-hubspot"] as const;

export function useCorrespondanceHubspot() {
  return useQuery<CorrespondanceHubSpot, ErreurApi>({
    queryKey: cleCorrespondance,
    queryFn: ({ signal }) => lireCorrespondance(signal),
  });
}

/** La réponse est la correspondance enregistrée : elle remplace la lecture en cache,
 *  sans relire. Ses avertissements restent sur la mutation, pour l'affichage. */
export function useEnregistrerCorrespondance() {
  const queryClient = useQueryClient();
  return useMutation<CorrespondanceHubSpot, ErreurApi, Record<string, string>>({
    mutationFn: (valeurs) => enregistrerCorrespondance(valeurs),
    onSuccess: (correspondance) => {
      queryClient.setQueryData(cleCorrespondance, { ...correspondance, avertissements: [] });
    },
  });
}

/** Vérification de toute la correspondance sur le portail : rien n'est écrit, le
 *  résultat reste sur la mutation. Ses variables sont les valeurs vérifiées (clé →
 *  valeur), que la page compare à celles en vigueur — le serveur n'en a pas besoin. */
export function useVerifierCorrespondance() {
  return useMutation<VerificationCorrespondance, ErreurApi, Record<string, string>>({
    mutationFn: () => verifierCorrespondance(),
  });
}
