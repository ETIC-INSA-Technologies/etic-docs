import type { QueryClient, QueryKey } from "@tanstack/react-query";

/**
 * Invalide chacune de ces clés (et tout ce qu'elles préfixent) — la forme commune des
 * `onSuccess`/`onSettled` des mutations, qui composent leurs clés avec les fabriques
 * (`clesEtudes`, `clesDocuments`…) plutôt que de les écrire en dur.
 *
 * Convention des fabriques, la même dans tous les hooks : `tout()` est la racine de la
 * ressource ; une clé paramétrée `<famille>(param)` a pour préfixe `tout<Famille>()`
 * (`balises(typeId)` sous `toutBalises()`) — jamais un pluriel à une lettre de la clé
 * précise. `liste()` est le préfixe auquel `useListePaginee` ajoute les filtres.
 */
export function invaliderCles(queryClient: QueryClient, ...cles: QueryKey[]) {
  for (const queryKey of cles) void queryClient.invalidateQueries({ queryKey });
}
