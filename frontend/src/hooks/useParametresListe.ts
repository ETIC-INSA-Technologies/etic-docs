import {
  creerEtatListeRouteur,
  type ListUrlTiroir,
  useDetailSheet,
  type UseListUrlStateRouteurOptions,
} from "@etic-insa/ui";
import { useSearchParams } from "react-router-dom";

/** Tailles de page proposées, de la plus petite à la plus grande — bornées par le
 *  `limit ≤ 200` du contrat. */
export const TAILLES_PAGE = [25, 50, 100, 200] as const;

const useListeUrl = creerEtatListeRouteur(useSearchParams);

/** Les options de `creerEtatListeRouteur`, sans les tailles de page, qui sont celles du
 *  contrat ; `limite` par défaut : la première de `TAILLES_PAGE`. */
type OptionsListe<K extends string, T extends string | undefined> = Omit<
  UseListUrlStateRouteurOptions<K, T>,
  "clesTri" | "limites"
>;

/**
 * État d'une liste paginée, porté par l'URL (`creerEtatListeRouteur` d'@etic-insa/ui) : page,
 * taille, tri, recherche, filtres et tiroir (`tiroir: "document"`). Une vue triée et filtrée est
 * ainsi partageable, rechargeable et survit au retour arrière — la règle de toutes les listes
 * d'ETIC Docs.
 *
 * Ce qu'ETIC Docs y ajoute : les tailles de page du contrat (`TAILLES_PAGE`) et la `requete`
 * aux noms qu'attend l'API. `clesTri` doit être stable (une constante de module).
 */
export function useParametresListe<K extends string, T extends string | undefined = undefined>(
  clesTri: readonly K[],
  { limite = TAILLES_PAGE[0], ...options }: OptionsListe<K, T>,
) {
  const liste = useListeUrl<K, T>({ ...options, clesTri, limite, limites: TAILLES_PAGE });
  const { tri, sens, decalage } = liste;
  // Tri et page, tels que le contrat les attend avec les filtres.
  return { ...liste, requete: { tri, sens, limit: liste.limite, offset: decalage } };
}

/** Identifiant d'un élément de liste tel que l'URL et le tableau (`idLigne`) l'écrivent. */
export const idTexte = (element: { id: number | string }) => String(element.id);

/**
 * Le tiroir de détail d'une liste paginée (`useDetailSheet`), ouvert par le paramètre d'URL que
 * la liste déclare (`useParametresListe(…, { tiroir: "document" })`, puis `liste.tiroir`). Un
 * élément s'identifie par son `id`. Rend aussi l'identifiant demandé (`id`, texte de l'URL,
 * `null` tiroir fermé).
 */
export function useTiroirListe<E extends { id: number | string }>(
  tiroir: ListUrlTiroir,
  requete: { data: { items: readonly E[] } | undefined; isPending: boolean },
) {
  const detail = useDetailSheet({
    ...tiroir,
    elements: requete.data?.items,
    idElement: idTexte,
    enChargement: requete.isPending,
  });
  return { ...detail, id: tiroir.id };
}
