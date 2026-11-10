import { useDebouncedSearch, useDetailSheet } from "@etic-insa/ui";
import { useCallback, useLayoutEffect, useMemo, useRef } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import type { SensTri } from "../types/api";

/** Tailles de page proposées, de la plus petite à la plus grande — bornées par le
 *  `limit ≤ 200` du contrat. */
export const TAILLES_PAGE = [25, 50, 100, 200] as const;

/** Paramètres d'URL réservés à la disposition d'une liste : ils survivent à une
 *  réinitialisation des filtres, qui ne concerne que la sélection des lignes. */
const CLES_DISPOSITION = new Set(["offset", "limit", "tri", "sens"]);

interface DefautsListe<K extends string, C extends string | undefined> {
  tri: K;
  sens: SensTri;
  limit?: number;
  /** Paramètre d'URL du tiroir de la liste (`?document=12`, lu par `useTiroirListe`) : ni
   *  filtre ni disposition, il est gardé quand les filtres sont retirés. */
  tiroir?: C;
}

/** Le tri lu dans l'URL ; une clé inconnue ou un sens invalide retombent sur le défaut. */
function lireTri<K extends string>(
  params: URLSearchParams,
  clesTri: readonly K[],
  triDefaut: K,
  sensDefaut: SensTri,
): { tri: K; sens: SensTri } {
  const triLu = params.get("tri");
  const sensLu = params.get("sens");
  return {
    tri: clesTri.includes(triLu as K) ? (triLu as K) : triDefaut,
    sens: sensLu === "asc" || sensLu === "desc" ? sensLu : sensDefaut,
  };
}

/** Options d'un changement de l'URL d'une liste. */
interface OptionsModification {
  /** Garde la page courante (pagination, vue) ; tout autre changement revient à la première. */
  garderOffset?: boolean;
}

/**
 * État d'une liste paginée, porté par l'URL : page (`offset`), taille (`limit`), tri
 * (`tri`, `sens`) et filtres. Une vue triée et filtrée est ainsi partageable, rechargeable
 * et survit au retour arrière — c'est la règle de toutes les listes d'ETIC Docs, là où ETIC
 * Members garde le tri en mémoire.
 *
 * Tout changement de filtre, de recherche, de tri ou de taille ramène en première page :
 * rester à l'offset 50 sur un résultat de trois lignes afficherait un tableau vide
 * trompeur. Seule la pagination conserve l'offset.
 *
 * `clesTri` borne ce qui est relu de l'URL : un `?tri=` inventé ou périmé retombe sur le tri
 * par défaut au lieu de partir vers le serveur, qui le refuserait en 422.
 *
 * Les fonctions rendues sont stables (un appelant peut en dépendre dans un effet ou un
 * `useCallback`) et partent de l'URL COURANTE, pas de celle du dernier rendu : deux
 * changements dans le même geste (deux filtres recopiés à la fermeture d'un panneau)
 * s'additionnent au lieu que le second efface le premier. `clesTri` doit être stable (une
 * constante de module).
 */
export function useParametresListe<K extends string, C extends string | undefined = undefined>(
  clesTri: readonly K[],
  defauts: DefautsListe<K, C>,
) {
  const [params] = useSearchParams();
  const naviguer = useNavigate();
  const limitDefaut = defauts.limit ?? TAILLES_PAGE[0];
  const { tri: triDefaut, sens: sensDefaut, tiroir: cleTiroir } = defauts;

  const { tri, sens } = lireTri(params, clesTri, triDefaut, sensDefaut);
  const limitLu = Number(params.get("limit"));
  const limit = (TAILLES_PAGE as readonly number[]).includes(limitLu) ? limitLu : limitDefaut;
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);

  // L'URL que le prochain changement doit prolonger : celle du rendu, recopiée après chaque
  // rendu qui la change, et celle qu'un changement vient de demander, que le routeur n'a pas
  // encore rendue.
  const courante = useRef(params);
  useLayoutEffect(() => {
    courante.current = params;
  }, [params]);

  const modifier = useCallback(
    (
      transformer: (suivant: URLSearchParams) => void,
      { garderOffset = false }: OptionsModification = {},
    ) => {
      const suivant = new URLSearchParams(courante.current);
      transformer(suivant);
      if (!garderOffset) suivant.delete("offset");
      courante.current = suivant;
      void naviguer(`?${suivant.toString()}`, { replace: true });
    },
    [naviguer],
  );

  const definirOffset = useCallback(
    (valeur: number) =>
      modifier(
        (suivant) => {
          if (valeur <= 0) suivant.delete("offset");
          else suivant.set("offset", String(valeur));
        },
        { garderOffset: true },
      ),
    [modifier],
  );

  const definirLimit = useCallback(
    (valeur: number) =>
      modifier((suivant) => {
        if (valeur === limitDefaut) suivant.delete("limit");
        else suivant.set("limit", String(valeur));
      }),
    [modifier, limitDefaut],
  );

  /** Pose le tri demandé par un tableau (`DataTable`) ; `null` revient au tri par défaut, qui
   *  n'est pas écrit dans l'URL. */
  const definirTri = useCallback(
    (cle: K | null, sensDemande: SensTri) =>
      modifier((suivant) => {
        if (cle === null || (cle === triDefaut && sensDemande === sensDefaut)) {
          suivant.delete("tri");
          suivant.delete("sens");
        } else {
          suivant.set("tri", cle);
          suivant.set("sens", sensDemande);
        }
      }),
    [modifier, triDefaut, sensDefaut],
  );

  /** Ouvre le tiroir sur cet identifiant, ou le ferme (`null`) : il garde la page. Comme tout
   *  réglage de la liste, il remplace l'entrée d'historique courante. */
  const definirTiroir = useCallback(
    (valeur: string | null) => {
      if (cleTiroir === undefined) return;
      modifier(
        (suivant) => {
          if (valeur === null) suivant.delete(cleTiroir);
          else suivant.set(cleTiroir, valeur);
        },
        { garderOffset: true },
      );
    },
    [modifier, cleTiroir],
  );

  /** Pose ou retire un filtre simple ; une valeur vide retire le paramètre. */
  const definirFiltre = useCallback(
    (cle: string, valeur: string) =>
      modifier((suivant) => {
        if (valeur === "") suivant.delete(cle);
        else suivant.set(cle, valeur);
      }),
    [modifier],
  );

  // La recherche libre (`?recherche=`), saisie au clavier et recopiée dans l'URL après une
  // pause de frappe : toutes les listes la nomment ainsi.
  const rechercher = useCallback(
    (valeur: string) => definirFiltre("recherche", valeur),
    [definirFiltre],
  );
  const [recherche, saisirRecherche] = useDebouncedSearch(
    params.get("recherche") ?? "",
    rechercher,
  );

  /** Retire tous les filtres, recherche en cours de frappe comprise, en gardant la disposition
   *  (tri, taille de page) et le tiroir ouvert. */
  const reinitialiserFiltres = useCallback(() => {
    saisirRecherche("");
    modifier((suivant) => {
      for (const cle of [...suivant.keys()]) {
        if (!CLES_DISPOSITION.has(cle) && cle !== cleTiroir) suivant.delete(cle);
      }
    });
  }, [modifier, cleTiroir, saisirRecherche]);

  // Les lignes retenues — filtres et tri —, sans la page ni le tiroir : ce qu'un retour de
  // geste concerne (il ne survit pas à un autre choix).
  const selection = useMemo(() => {
    const retenue = new URLSearchParams(params);
    for (const cle of ["offset", "limit", cleTiroir ?? ""]) retenue.delete(cle);
    return retenue.toString();
  }, [params, cleTiroir]);

  return {
    params,
    limit,
    tri,
    sens,
    /** Tri et page, tels que le contrat les attend avec les filtres. */
    requete: { tri, sens, limit, offset },
    /** La page de l'URL, à étaler dans `useServerPagination` avec la requête de la liste. */
    pagination: {
      decalage: offset,
      limite: limit,
      onDecalageChange: definirOffset,
      onLimiteChange: definirLimit,
      limites: TAILLES_PAGE,
    },
    selection,
    /** Saisie du champ de recherche (`DataTableToolbar`), et son setter. */
    recherche,
    saisirRecherche,
    /** Paramètre d'URL du tiroir déclaré par `defauts.tiroir`. */
    cleTiroir: cleTiroir as C,
    definirTri,
    definirTiroir,
    definirFiltre,
    reinitialiserFiltres,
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
