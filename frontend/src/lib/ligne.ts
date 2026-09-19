import type { MouseEvent } from "react";

/**
 * Vrai quand un clic sur une ligne cliquable doit déclencher son action (ouvrir, déplier).
 *
 * Faux si le clic a atterri sur un contrôle interactif (bouton, lien, champ), qui garde son
 * propre comportement, et faux pendant une sélection de texte — copier un identifiant ou un
 * nom de fichier depuis une cellule doit rester possible sans changer de page.
 */
export function estActivationLigne(evenement: MouseEvent): boolean {
  const cible = evenement.target as HTMLElement;
  if (cible.closest("button, a, input, select, textarea, label, summary")) return false;
  if (window.getSelection()?.toString()) return false;
  return true;
}
