import { ErreurApi } from "@etic-insa/auth";

/** Une entrée de `details.errors[]` : champ refusé et motif du refus. */
interface ErreurChamp {
  /** Chemin du champ (`phases.0.nb_jeh`) ; vide pour la racine. */
  chemin: string;
  /** Motif lisible, rédigé par le serveur. */
  msg: string | null;
  /** Code machine du refus (`greater_than_equal`…). */
  type: string | null;
}

/** `details.errors[].type` d'un refus qui attend une confirmation explicite : chaîne machine
 *  unique du serveur (`core/errors.py::TYPE_CONFIRMATION_REQUISE`). */
const TYPE_CONFIRMATION_REQUISE = "confirmation_requise";

/** Une chaîne non vide d'un détail d'erreur, ou `null` : les détails d'une `ErreurApi` sont
 *  du JSON libre, et un champ absent, vide ou d'un autre type ne s'affiche pas. */
export function texte(valeur: unknown): string | null {
  return typeof valeur === "string" && valeur.trim() !== "" ? valeur : null;
}

/**
 * Détail d'un refus de validation (`details.errors[]` d'une `ErreurApi`), tel que le
 * serveur le sert pour un corps refusé (422) : `[{ loc, msg, type }]`. Vide pour toute
 * autre erreur ; une entrée mal formée donne des champs vides plutôt qu'une exception.
 */
export function erreursChamps(erreur: unknown): ErreurChamp[] {
  if (!(erreur instanceof ErreurApi)) return [];
  const entrees = erreur.details?.["errors"];
  if (!Array.isArray(entrees)) return [];
  return entrees.map((entree) => {
    const { loc, msg, type } = (entree ?? {}) as { loc?: unknown; msg?: unknown; type?: unknown };
    return { chemin: Array.isArray(loc) ? loc.join(".") : "", msg: texte(msg), type: texte(type) };
  });
}

/**
 * Le message d'un refus qui porte sur le champ `champ` du corps, ou `null`.
 *
 * Un refus de validation (`422`, `details.errors[].loc = body.<champ>`) en est un ; un `409`
 * dont `details.raison` figure dans `raisons` aussi — c'est le serveur qui dit que ce conflit
 * tient à ce champ-là. Le message est celui du serveur, jamais reformulé.
 */
export function refusChamp(
  erreur: unknown,
  champ: string,
  raisons: readonly string[] = [],
): string | null {
  if (!(erreur instanceof ErreurApi)) return null;
  const refus = erreursChamps(erreur).find((entree) => entree.chemin === `body.${champ}`);
  if (refus) return refus.msg ?? erreur.message;
  const raison = erreur.details?.["raison"];
  return typeof raison === "string" && raisons.includes(raison) ? erreur.message : null;
}

/**
 * Le refus « confirmation requise » du champ `chemin` (`body.confirmation` pour un corps,
 * `query.confirmation` pour un paramètre), ou `null` si l'erreur est d'une autre nature.
 */
export function confirmationRequise(
  erreur: unknown,
  chemin = "body.confirmation",
): ErreurChamp | null {
  return (
    erreursChamps(erreur).find(
      (entree) => entree.type === TYPE_CONFIRMATION_REQUISE && entree.chemin === chemin,
    ) ?? null
  );
}
