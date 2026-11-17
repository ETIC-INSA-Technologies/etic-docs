import { createContext, useContext, type Provider } from "react";

/**
 * Ce que les cellules d'un tableau lisent de leur page (gestes, ouverture du détail) : les
 * colonnes sont déclarées hors du composant, et une fermeture ne leur donnerait pas l'état de la
 * page. Rend le fournisseur, à poser autour du tableau, et le hook des cellules, qui lève hors
 * de lui : `nom` dit quelle liste dans l'erreur.
 */
export function creerContexteCellules<T>(nom: string): [Provider<T | null>, () => T] {
  const Contexte = createContext<T | null>(null);
  function useContexteCellules(): T {
    const valeur = useContext(Contexte);
    if (valeur === null) throw new Error(`Cellule de ${nom} hors de sa page.`);
    return valeur;
  }
  return [Contexte.Provider, useContexteCellules];
}
