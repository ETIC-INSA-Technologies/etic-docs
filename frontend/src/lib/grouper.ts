/**
 * Regroupement d'une liste servie par l'API, par provenance.
 *
 * Trois listes en ont besoin — les sources de balises par origine, les templates Drive par
 * format, les données manquantes d'une génération par provenance — et toutes trois avec la
 * même propriété : **l'ordre d'apparition est préservé**, celui dans lequel le serveur a
 * servi la liste (l'ordre du catalogue des sources, celui du Drive qui trie par nom, celui
 * où le serveur donne les données manquantes). Un `Map` garde cet ordre, pour les groupes
 * comme pour leurs éléments.
 *
 * Le libellé d'un groupe est TOUJOURS celui que le serveur rédige à côté de chaque élément,
 * jamais une table locale : une provenance ajoutée côté serveur s'affiche alors sans rien
 * changer ici.
 */

/** Un groupe : sa clé machine, son libellé servi, ses éléments dans l'ordre d'apparition. */
export interface Groupe<T> {
  cle: string;
  libelle: string;
  elements: T[];
}

export function grouperPar<T>(
  elements: readonly T[],
  cle: (element: T) => string,
  libelle: (element: T) => string,
): Groupe<T>[] {
  const groupes = new Map<string, Groupe<T>>();
  for (const element of elements) {
    const valeur = cle(element);
    const groupe = groupes.get(valeur) ?? { cle: valeur, libelle: libelle(element), elements: [] };
    groupe.elements.push(element);
    groupes.set(valeur, groupe);
  }
  return [...groupes.values()];
}
