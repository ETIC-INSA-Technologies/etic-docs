import { ApiError } from "../api/client";

/** Une entrée de `details.errors[]` : champ refusé et motif du refus. */
interface ErreurChamp {
  /** Chemin du champ (`phases.0.nb_jeh`) ; vide pour la racine. */
  chemin: string;
  /** Motif lisible, rédigé par le serveur. */
  msg: string | null;
  /** Code machine du refus (`greater_than_equal`…). */
  type: string | null;
}

/** Une chaîne non vide d'un détail d'erreur, ou `null` : les détails d'une `ApiError` sont
 *  du JSON libre, et un champ absent, vide ou d'un autre type ne s'affiche pas. */
export function texte(valeur: unknown): string | null {
  return typeof valeur === "string" && valeur.trim() !== "" ? valeur : null;
}

/**
 * Détail d'un refus de validation (`details.errors[]` d'une `ApiError`), tel que le
 * serveur le sert pour un corps refusé (422) : `[{ loc, msg, type }]`. Vide pour toute
 * autre erreur ; une entrée mal formée donne des champs vides plutôt qu'une exception.
 */
export function erreursChamps(erreur: unknown): ErreurChamp[] {
  if (!(erreur instanceof ApiError)) return [];
  const entrees = erreur.details?.["errors"];
  if (!Array.isArray(entrees)) return [];
  return entrees.map((entree) => {
    const { loc, msg, type } = (entree ?? {}) as { loc?: unknown; msg?: unknown; type?: unknown };
    return { chemin: Array.isArray(loc) ? loc.join(".") : "", msg: texte(msg), type: texte(type) };
  });
}
