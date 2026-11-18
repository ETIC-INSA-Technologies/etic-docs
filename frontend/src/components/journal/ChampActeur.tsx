import { SearchSelect, type SearchSelectProps } from "@etic-insa/ui";
import { useQueryClient } from "@tanstack/react-query";
import { optionsActeursAudit } from "../../hooks/useAudit";
import { cleActeur, filtrerActeurs, libelleActeur } from "../../lib/acteursAudit";
import type { ActeurAudit } from "../../types/api";

/**
 * Choix d'un auteur parmi ceux du journal : les membres par leur nom d'annuaire, puis
 * « Système ». La recherche attend la liste tant qu'elle se lit (annuaire lent) plutôt que de
 * dire « aucun auteur » ; une lecture en échec fait échouer la recherche, et la suivante la
 * retente.
 */
export function ChampActeur(
  props: Omit<
    SearchSelectProps<ActeurAudit>,
    "rechercher" | "libelleElement" | "idElement" | "vide" | "delai"
  >,
) {
  const queryClient = useQueryClient();
  function rechercher(texte: string): Promise<ActeurAudit[]> {
    // La liste en cache si elle y est, sinon sa lecture — celle en cours, ou une nouvelle.
    return queryClient
      .ensureQueryData({ ...optionsActeursAudit(), revalidateIfStale: true })
      .then((acteurs) => filtrerActeurs(acteurs, texte));
  }
  return (
    <SearchSelect<ActeurAudit>
      {...props}
      rechercher={rechercher}
      libelleElement={libelleActeur}
      idElement={cleActeur}
      vide="Aucun auteur ne correspond."
      delai={0}
    />
  );
}
