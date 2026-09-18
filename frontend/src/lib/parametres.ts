/**
 * Règles partagées de l'écran des paramètres applicatifs (ADM-04).
 *
 * Les deux fonctions reproduisent ce que fait le serveur, pour que l'écran
 * refuse ou compare EXACTEMENT comme lui — un écart ici se traduirait par un
 * refus en `400` inattendu, ou par un bouton « Enregistrer » qui reste actif
 * sur une valeur déjà enregistrée.
 */

/** Copie de `_MOTIF_CLE` et `_LONGUEUR_MAX_CLE` (`backend/app/services/parametres.py`) :
 *  `snake_case`, segments éventuellement séparés par des points (`taux.frais_gestion`). */
export const MOTIF_CLE_PARAMETRE = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$/;
export const LONGUEUR_MAX_CLE_PARAMETRE = 80;

/** Vrai si le serveur acceptera cette clé. */
export function cleParametreValide(cle: string): boolean {
  return cle.length <= LONGUEUR_MAX_CLE_PARAMETRE && MOTIF_CLE_PARAMETRE.test(cle);
}

/**
 * Forme canonique d'une valeur JSON : clés d'objet triées, aucun espace.
 *
 * Le serveur ne conserve pas la saisie mais la VALEUR : `{ "a" : 1 }` revient
 * `{"a":1}`, et PostgreSQL (`jsonb`) réordonne en plus les clés d'un objet.
 * Comparer deux formes canoniques, c'est comparer ce que le serveur stocke.
 */
export function formeCanonique(valeur: unknown): string {
  return JSON.stringify(trierCles(valeur));
}

function trierCles(valeur: unknown): unknown {
  if (Array.isArray(valeur)) return valeur.map(trierCles);
  if (valeur !== null && typeof valeur === "object") {
    return Object.fromEntries(
      Object.keys(valeur)
        .sort()
        .map((cle) => [cle, trierCles((valeur as Record<string, unknown>)[cle])]),
    );
  }
  return valeur;
}
