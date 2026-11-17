import { useDetailSheet, useListUrlState } from "@etic-insa/ui";
import { useCallback, useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import type { SensTri } from "../types/api";

/** Tailles de page proposées, de la plus petite à la plus grande — bornées par le
 *  `limit ≤ 200` du contrat. */
export const TAILLES_PAGE = [25, 50, 100, 200] as const;

interface DefautsListe<K extends string, C extends string | undefined> {
  tri: K;
  sens: SensTri;
  /** Taille de page par défaut : la première de `TAILLES_PAGE` sans précision. */
  limit?: number;
  /** Paramètre d'URL du tiroir de la liste (`?document=12`, lu par `useTiroirListe`) : ni
   *  filtre ni disposition, il est gardé quand les filtres sont retirés. */
  tiroir?: C;
}

/**
 * État d'une liste paginée, porté par l'URL (`useListUrlState` d'@etic-insa/ui, branché sur le
 * routeur) : page, taille, tri, recherche et filtres. Une vue triée et filtrée est ainsi
 * partageable, rechargeable et survit au retour arrière — la règle de toutes les listes d'ETIC
 * Docs.
 *
 * Ce qu'ETIC Docs y ajoute : les tailles de page du contrat (`TAILLES_PAGE`), la requête et la
 * pagination aux formes qu'attendent l'API et `useServerPagination`, le tiroir de la liste, et
 * la `selection` (l'URL sans page ni tiroir). `clesTri` doit être stable (une constante de
 * module).
 */
export function useParametresListe<K extends string, C extends string | undefined = undefined>(
  clesTri: readonly K[],
  defauts: DefautsListe<K, C>,
) {
  const [params, setParams] = useSearchParams();
  const { tiroir: cleTiroir } = defauts;
  const liste = useListUrlState({
    params,
    onParamsChange: (suivants) => setParams(suivants, { replace: true }),
    clesTri,
    tri: defauts.tri,
    sens: defauts.sens,
    limite: defauts.limit ?? TAILLES_PAGE[0],
    limites: TAILLES_PAGE,
    vue: cleTiroir === undefined ? [] : [cleTiroir],
  });
  const { decalage: offset, limite: limit, tri, sens, definirVue } = liste;

  /** Ouvre le tiroir sur cet identifiant, ou le ferme (`null`) : il garde la page. */
  const definirTiroir = useCallback(
    (valeur: string | null) => {
      if (cleTiroir !== undefined) definirVue(cleTiroir, valeur);
    },
    [definirVue, cleTiroir],
  );

  // Les lignes retenues — filtres et tri —, sans la page ni le tiroir : ce qu'un retour de
  // geste concerne (il ne survit pas à un autre choix).
  const selection = useMemo(() => {
    const retenue = new URLSearchParams(params);
    for (const cle of ["offset", "limit", cleTiroir ?? ""]) retenue.delete(cle);
    return retenue.toString();
  }, [params, cleTiroir]);

  return {
    ...liste,
    params,
    limit,
    /** Tri et page, tels que le contrat les attend avec les filtres. */
    requete: { tri, sens, limit, offset },
    /** La page de l'URL, à étaler dans `useServerPagination` avec la requête de la liste. */
    pagination: {
      decalage: offset,
      limite: limit,
      onDecalageChange: liste.definirDecalage,
      onLimiteChange: liste.definirLimite,
      limites: TAILLES_PAGE,
    },
    selection,
    /** Paramètre d'URL du tiroir déclaré par `defauts.tiroir`. */
    cleTiroir: cleTiroir as C,
    definirTiroir,
  };
}

/** Identifiant d'un élément de liste tel que l'URL et le tableau (`idLigne`) l'écrivent. */
export const idTexte = (element: { id: number | string }) => String(element.id);

/** Ce que `useTiroirListe` lit d'une liste : seule une liste qui déclare son tiroir convient. */
interface ListeAvecTiroir {
  params: URLSearchParams;
  cleTiroir: string;
  definirTiroir: (id: string | null) => void;
}

/**
 * Le tiroir de détail d'une liste paginée (`useDetailSheet`), ouvert par le paramètre
 * d'URL que la liste déclare (`useParametresListe(…, { tiroir: "document" })`) : déclaré là,
 * il survit à « Réinitialiser les filtres ». Un élément s'identifie par son `id`. Rend aussi
 * l'identifiant demandé (`id`, texte de l'URL, `null` tiroir fermé).
 */
export function useTiroirListe<T extends { id: number | string }>(
  liste: ListeAvecTiroir,
  requete: { data: { items: readonly T[] } | undefined; isPending: boolean },
) {
  const id = liste.params.get(liste.cleTiroir);
  const tiroir = useDetailSheet({
    id,
    elements: requete.data?.items,
    idElement: idTexte,
    enChargement: requete.isPending,
    onIdChange: liste.definirTiroir,
  });
  return { ...tiroir, id };
}
