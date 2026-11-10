/**
 * Saisies d'une convention cadre, partagées par la fenêtre de génération (GEN-20, GEN-14) et la
 * correction de l'aperçu de son analyse (§5.6) : ses objectifs, un par ligne, et le type de
 * client.
 */
import type { TypeClient } from "../types/api";

/**
 * Nombre d'objectifs, longueur d'un objectif et de la description, que le serveur accepte pour
 * une CC. Le schéma OpenAPI ne sert que des types : les bornes se recopient ici, une fois.
 */
export const OBJECTIFS_CC_MAXIMUM = 15;
export const LONGUEUR_MAX_OBJECTIF = 1_000;
export const LONGUEUR_MAX_DESCRIPTION_CC = 20_000;

export const TYPES_CLIENT: readonly { valeur: TypeClient; libelle: string }[] = [
  { valeur: "particulier", libelle: "Particulier" },
  { valeur: "entreprise", libelle: "Entreprise" },
];

/** Un objectif en cours de saisie : `id` garde la ligne stable quand une autre est retirée. */
export interface ObjectifSaisi {
  id: number;
  texte: string;
}

/** Les objectifs à saisir, complétés de lignes vides jusqu'à `minimum`. */
export function objectifsSaisis(textes: readonly string[], minimum = 0): ObjectifSaisi[] {
  const lignes = [...textes];
  while (lignes.length < minimum) lignes.push("");
  return lignes.map((texte, id) => ({ id, texte }));
}

/** Les objectifs que porte le JSON d'étude, un par ligne (`synthese.objectifs`). */
export function objectifsDuJson(objectifs: string | null | undefined): string[] {
  return (objectifs ?? "")
    .split("\n")
    .map((ligne) => ligne.trim())
    .filter((ligne) => ligne !== "");
}
