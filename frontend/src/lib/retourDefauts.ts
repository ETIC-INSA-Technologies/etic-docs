/**
 * Le ↶ général d'un formulaire (`retablirDefauts` de `SaveBar`) : masqué quand la saisie vaut
 * déjà tous les défauts, ou quand ce qui est ENREGISTRÉ les vaut — seule la saisie s'en écarte
 * alors, et « Annuler » y revient déjà (README d'@etic-insa/ui, « Valeurs enregistrées et
 * valeurs par défaut »). Masqué, il ne laisse pas non plus la barre au repos.
 */
export function retourGeneralMasque<T>(
  elements: readonly T[],
  saisieAuDefaut: (element: T) => boolean,
  enregistreAuDefaut: (element: T) => boolean,
): boolean {
  return elements.every(saisieAuDefaut) || elements.every(enregistreAuDefaut);
}
