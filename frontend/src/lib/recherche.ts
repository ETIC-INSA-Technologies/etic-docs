/**
 * Recherche plein texte dans une liste servie d'un bloc, côté navigateur : insensible aux
 * accents et à la casse — « etude » trouve « Étude », partout où l'admin filtre une liste
 * locale.
 */

/** Texte comparable : sans accents ni casse, espaces rognés. */
function normaliser(texte: string): string {
  return texte.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().trim();
}

/**
 * Le filtre d'une recherche : vrai si l'un des textes la contient (vide : tout correspond).
 * La recherche est normalisée une fois, pas à chaque élément de la liste filtrée.
 */
export function correspondance(
  recherche: string,
): (...textes: (string | null | undefined)[]) => boolean {
  const cherche = normaliser(recherche);
  if (cherche === "") return () => true;
  return (...textes) => textes.some((texte) => texte != null && normaliser(texte).includes(cherche));
}

/** `correspondance` pour un seul élément. */
export function correspond(recherche: string, ...textes: (string | null | undefined)[]): boolean {
  return correspondance(recherche)(...textes);
}
