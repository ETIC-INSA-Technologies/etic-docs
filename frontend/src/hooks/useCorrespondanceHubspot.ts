import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ErreurApi } from "@etic-insa/auth";
import {
  enregistrerCorrespondance,
  lireCorrespondance,
  lireOptionsCorrespondance,
  verifierCorrespondance,
} from "../api/correspondanceHubspot";
import type {
  CorrespondanceHubSpot,
  OptionsCorrespondance,
  VerificationCorrespondance,
} from "../types/api";

const cleCorrespondance = ["correspondance-hubspot"] as const;
const cleOptions = ["correspondance-hubspot", "options"] as const;

export function useCorrespondanceHubspot() {
  return useQuery<CorrespondanceHubSpot, ErreurApi>({
    queryKey: cleCorrespondance,
    queryFn: ({ signal }) => lireCorrespondance(signal),
  });
}

/** Options du portail des listes de choix, lues sous les noms de propriété en vigueur. Une
 *  panne n'empêche pas la page : les valeurs se saisissent alors en texte. Gardées quelques
 *  minutes, comme les propriétés du portail : il change rarement, et chaque lecture interroge
 *  HubSpot ; un nom de liste enregistré les fait relire. */
export function useOptionsCorrespondance() {
  return useQuery<OptionsCorrespondance, ErreurApi>({
    queryKey: cleOptions,
    queryFn: ({ signal }) => lireOptionsCorrespondance(signal),
    staleTime: 5 * 60_000,
    retry: false,
  });
}

/** La réponse est la correspondance enregistrée : elle remplace la lecture en cache,
 *  sans relire. Ses avertissements restent sur la mutation, pour l'affichage. Le nom d'une
 *  liste de choix modifié, ses options se relisent sous le nom enregistré. */
export function useEnregistrerCorrespondance() {
  const queryClient = useQueryClient();
  return useMutation<CorrespondanceHubSpot, ErreurApi, Record<string, string>>({
    mutationFn: (valeurs) => enregistrerCorrespondance(valeurs),
    onSuccess: (correspondance, valeurs) => {
      queryClient.setQueryData(cleCorrespondance, { ...correspondance, avertissements: [] });
      if (correspondance.entrees.some((entree) => entree.propriete && entree.propriete in valeurs)) {
        void queryClient.invalidateQueries({ queryKey: cleOptions });
      }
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
