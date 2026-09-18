import { useEffect, useRef } from "react";
import { useSearchParams } from "react-router-dom";
import type { SensTri } from "../types/api";

/** Tailles de page proposées, de la plus petite à la plus grande — bornées par le
 *  `limit ≤ 200` du contrat. */
export const TAILLES_PAGE = [25, 50, 100, 200] as const;

/** Paramètres d'URL réservés à la disposition d'une liste : ils survivent à une
 *  réinitialisation des filtres, qui ne concerne que la sélection des lignes. */
const CLES_DISPOSITION = new Set(["offset", "limit", "tri", "sens"]);

export interface DefautsListe<K extends string> {
  tri: K;
  sens: SensTri;
  limit?: number;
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
 */
export function useParametresListe<K extends string>(
  clesTri: readonly K[],
  defauts: DefautsListe<K>,
) {
  const [params, setParams] = useSearchParams();
  const limitDefaut = defauts.limit ?? TAILLES_PAGE[0];

  const triLu = params.get("tri");
  const tri = clesTri.includes(triLu as K) ? (triLu as K) : defauts.tri;
  const sensLu = params.get("sens");
  const sens: SensTri = sensLu === "asc" || sensLu === "desc" ? sensLu : defauts.sens;
  const limitLu = Number(params.get("limit"));
  const limit = (TAILLES_PAGE as readonly number[]).includes(limitLu) ? limitLu : limitDefaut;
  const offset = Math.max(0, Number(params.get("offset") ?? 0) || 0);

  function modifier(
    transformer: (suivant: URLSearchParams) => void,
    { garderOffset = false } = {},
  ) {
    const suivant = new URLSearchParams(params);
    transformer(suivant);
    if (!garderOffset) suivant.delete("offset");
    setParams(suivant, { replace: true });
  }

  function definirOffset(valeur: number) {
    modifier(
      (suivant) => {
        if (valeur <= 0) suivant.delete("offset");
        else suivant.set("offset", String(valeur));
      },
      { garderOffset: true },
    );
  }

  function definirLimit(valeur: number) {
    modifier((suivant) => {
      if (valeur === limitDefaut) suivant.delete("limit");
      else suivant.set("limit", String(valeur));
    });
  }

  /** Clic sur un en-tête : inverse le sens si la colonne est déjà celle du tri, sinon trie
   *  cette colonne en ordre croissant. */
  function trierPar(cle: K) {
    modifier((suivant) => {
      const sensSuivant: SensTri = tri === cle ? (sens === "asc" ? "desc" : "asc") : "asc";
      if (cle === defauts.tri && sensSuivant === defauts.sens) {
        suivant.delete("tri");
        suivant.delete("sens");
      } else {
        suivant.set("tri", cle);
        suivant.set("sens", sensSuivant);
      }
    });
  }

  /** Pose ou retire un filtre simple ; une valeur vide retire le paramètre. */
  function definirFiltre(cle: string, valeur: string) {
    modifier((suivant) => {
      if (valeur === "") suivant.delete(cle);
      else suivant.set(cle, valeur);
    });
  }

  /** Retire tous les filtres, en gardant la disposition (tri, taille de page). */
  function reinitialiserFiltres() {
    modifier((suivant) => {
      for (const cle of [...suivant.keys()]) {
        if (!CLES_DISPOSITION.has(cle)) suivant.delete(cle);
      }
    });
  }

  return {
    params,
    offset,
    limit,
    tri,
    sens,
    definirOffset,
    definirLimit,
    trierPar,
    definirFiltre,
    modifier,
    reinitialiserFiltres,
  };
}

/**
 * Ramène à la dernière page quand l'offset de l'URL dépasse le total : un lien partagé
 * vers la page 5 d'une liste qui n'en compte plus que deux, ou une suppression qui vide
 * la dernière page, afficheraient sinon « aucun élément » sans pagination pour revenir.
 *
 * `page` doit être la réponse RÉELLE de la requête courante, pas une donnée conservée
 * d'une requête précédente (`isPlaceholderData`) : son total ne vaudrait pas pour l'offset
 * affiché.
 */
export function useRecadrerPage(
  liste: { offset: number; limit: number; definirOffset: (offset: number) => void },
  page: { total: number; items: readonly unknown[] } | undefined,
) {
  const horsLimites =
    page !== undefined && page.items.length === 0 && page.total > 0 && liste.offset >= page.total;
  const derniere = page ? Math.floor((page.total - 1) / liste.limit) * liste.limit : 0;

  // `definirOffset` change à chaque rendu : l'effet ne doit dépendre que de la décision.
  const definir = useRef(liste.definirOffset);
  definir.current = liste.definirOffset;
  useEffect(() => {
    if (horsLimites) definir.current(derniere);
  }, [horsLimites, derniere]);
}
