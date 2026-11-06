import type {
  DataTableCountNombresProps,
  DataTablePaginationDecalageProps,
  DataTableUnite,
} from "@etic-insa/ui";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import type { SensTri } from "../types/api";
import { useRechercheUrl } from "./useRechercheUrl";

/** Tailles de page proposées, de la plus petite à la plus grande — bornées par le
 *  `limit ≤ 200` du contrat. */
export const TAILLES_PAGE = [25, 50, 100, 200] as const;

/** Paramètres d'URL réservés à la disposition d'une liste : ils survivent à une
 *  réinitialisation des filtres, qui ne concerne que la sélection des lignes. */
const CLES_DISPOSITION = new Set(["offset", "limit", "tri", "sens"]);

interface DefautsListe<K extends string> {
  tri: K;
  sens: SensTri;
  limit?: number;
  /** Paramètres de vue (`definirVue` : document ouvert dans un tiroir…), gardés quand les
   *  filtres sont retirés. */
  vue?: readonly string[];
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
export function useParametresListe<K extends string>(
  clesTri: readonly K[],
  defauts: DefautsListe<K>,
) {
  const [params] = useSearchParams();
  const naviguer = useNavigate();
  const limitDefaut = defauts.limit ?? TAILLES_PAGE[0];
  const { tri: triDefaut, sens: sensDefaut } = defauts;
  // Clé de dépendance : le tableau des défauts est souvent écrit en ligne par l'appelant.
  const vue = (defauts.vue ?? []).join("\n");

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

  /** Pose ou retire un paramètre de vue (le document ouvert dans un tiroir…) : ni filtre ni
   *  disposition, il garde la page. Comme tout réglage de la liste, il remplace l'entrée
   *  d'historique courante. */
  const definirVue = useCallback(
    (cle: string, valeur: string | null) =>
      modifier(
        (suivant) => {
          if (valeur === null) suivant.delete(cle);
          else suivant.set(cle, valeur);
        },
        { garderOffset: true },
      ),
    [modifier],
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
  const [recherche, saisirRecherche] = useRechercheUrl(params.get("recherche") ?? "", rechercher);

  /** Retire tous les filtres, recherche en cours de frappe comprise, en gardant la disposition
   *  (tri, taille de page) et la vue (`definirVue`). */
  const reinitialiserFiltres = useCallback(() => {
    saisirRecherche("");
    modifier((suivant) => {
      const clesVue = vue.split("\n");
      for (const cle of [...suivant.keys()]) {
        if (!CLES_DISPOSITION.has(cle) && !clesVue.includes(cle)) suivant.delete(cle);
      }
    });
  }, [modifier, vue, saisirRecherche]);

  // Les lignes retenues — filtres et tri —, sans la page ni la vue : ce qu'un retour de geste
  // concerne (il ne survit pas à un autre choix).
  const selection = useMemo(() => {
    const retenue = new URLSearchParams(params);
    for (const cle of ["offset", "limit", ...vue.split("\n")]) retenue.delete(cle);
    return retenue.toString();
  }, [params, vue]);

  return {
    params,
    offset,
    limit,
    tri,
    sens,
    /** Tri et page, tels que le contrat les attend avec les filtres. */
    requete: { tri, sens, limit, offset },
    selection,
    /** Saisie du champ de recherche (`DataTableToolbar`), et son setter. */
    recherche,
    saisirRecherche,
    definirOffset,
    definirLimit,
    definirTri,
    definirVue,
    definirFiltre,
    reinitialiserFiltres,
  };
}

type ListeUrl = Pick<
  ReturnType<typeof useParametresListe>,
  "offset" | "limit" | "definirOffset" | "definirLimit"
>;

/** Une page de la liste, telle que la lit `useListePaginee`. */
interface RequetePage {
  data?: { total: number; items: readonly unknown[] };
  /** Page conservée d'une requête précédente : son total ne vaut pas pour l'offset affiché. */
  isPlaceholderData: boolean;
}

/**
 * Ramène à la dernière page quand l'offset de l'URL dépasse le total : un lien partagé
 * vers la page 5 d'une liste qui n'en compte plus que deux, ou une suppression qui vide
 * la dernière page, afficheraient sinon « aucun élément » sans pagination pour revenir.
 *
 * Seule la réponse RÉELLE de la requête courante compte, pas une page conservée d'une requête
 * précédente.
 */
export function useRecadrerPage(liste: ListeUrl, requete: RequetePage) {
  const page = requete.isPlaceholderData ? undefined : requete.data;
  const horsLimites =
    page !== undefined && page.items.length === 0 && page.total > 0 && liste.offset >= page.total;
  const derniere = page ? Math.floor((page.total - 1) / liste.limit) * liste.limit : 0;
  const { definirOffset } = liste;
  useEffect(() => {
    if (horsLimites) definirOffset(derniere);
  }, [horsLimites, derniere, definirOffset]);
}

/**
 * La page reçue d'une liste paginée côté serveur, prête pour la barre d'outils et le pied du
 * tableau : le compteur (`DataTableToolbar`) et la pagination (`DataTablePagination`), tous
 * deux `undefined` tant qu'aucune page n'est arrivée. Recadre l'offset (`useRecadrerPage`).
 */
export function usePageListe(
  liste: ListeUrl,
  requete: RequetePage,
  unite: DataTableUnite,
  { feminin = false }: { feminin?: boolean } = {},
): { compteur?: DataTableCountNombresProps; pagination?: DataTablePaginationDecalageProps } {
  useRecadrerPage(liste, requete);
  const page = requete.data;
  if (!page) return {};
  return {
    compteur: {
      total: page.total,
      decalage: liste.offset,
      nombre: page.items.length,
      unite,
      feminin,
    },
    pagination: {
      total: page.total,
      decalage: liste.offset,
      limite: liste.limit,
      limites: TAILLES_PAGE,
      onDecalageChange: liste.definirOffset,
      onLimiteChange: liste.definirLimit,
    },
  };
}
