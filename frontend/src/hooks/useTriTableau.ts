import type { OnChangeFn, SortingState } from "@etic-insa/ui";
import { useMemo } from "react";
import type { SensTri } from "../types/api";

/**
 * Le tri d'une liste portée par l'URL (`useParametresListe`), tel que `useDataTable` le lit et
 * l'écrit en tri manuel : les identifiants des colonnes triables sont les clés de tri du
 * contrat. Un tri retiré revient au tri par défaut.
 */
export function useTriTableau<K extends string>(liste: {
  tri: K;
  sens: SensTri;
  definirTri: (cle: K | null, sens: SensTri) => void;
}) {
  const tri: SortingState = useMemo(
    () => [{ id: liste.tri, desc: liste.sens === "desc" }],
    [liste.tri, liste.sens],
  );
  const onTriChange: OnChangeFn<SortingState> = (miseAJour) => {
    const [premier] = typeof miseAJour === "function" ? miseAJour(tri) : miseAJour;
    liste.definirTri((premier?.id as K | undefined) ?? null, premier?.desc ? "desc" : "asc");
  };
  return { tri, onTriChange, triManuel: true as const };
}
