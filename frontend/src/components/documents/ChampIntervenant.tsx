import { SearchSelect, type SearchSelectProps } from "@etic-insa/ui";
import { useQueryClient } from "@tanstack/react-query";
import { optionsIntervenants } from "../../hooks/useEtudes";
import { filtrerIntervenants, libelleIntervenant } from "../../lib/intervenants";
import type { IntervenantConnu } from "../../types/api";

/**
 * Choix d'un intervenant parmi les intervenants connus, nommés depuis HubSpot (MET-18) — le
 * même partout (filtres des listes, import). La recherche attend la liste tant qu'elle se
 * lit (HubSpot lent) plutôt que de dire « aucun intervenant » ; une lecture en échec fait
 * échouer la recherche (« La recherche a échoué »), et la suivante la retente.
 */
export function ChampIntervenant(
  props: Omit<
    SearchSelectProps<IntervenantConnu>,
    "rechercher" | "libelleElement" | "idElement" | "vide" | "delai"
  >,
) {
  const queryClient = useQueryClient();
  function rechercher(texte: string): Promise<IntervenantConnu[]> {
    // La liste en cache si elle y est, sinon sa lecture — celle en cours, ou une nouvelle.
    return queryClient
      .ensureQueryData({ ...optionsIntervenants(), revalidateIfStale: true })
      .then((connus) => filtrerIntervenants(connus.items, texte));
  }
  return (
    <SearchSelect<IntervenantConnu>
      {...props}
      rechercher={rechercher}
      libelleElement={libelleIntervenant}
      idElement={(connu) => connu.hubspot_contact_id}
      vide="Aucun intervenant connu."
      delai={0}
    />
  );
}
