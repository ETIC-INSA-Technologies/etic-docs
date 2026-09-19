import type { Balise, BaliseEcriture } from "../types/api";

/**
 * Saisie textuelle des balises d'un type (ADM-03, §8.3) → liste ordonnée.
 *
 * Une balise par ligne, sous la forme « cle = description ». Ce format existe
 * parce que l'édition porte sur une liste courte et que le contrat impose un
 * remplacement INTÉGRAL : une zone de texte est plus directe qu'un tableau de
 * champs, et l'ordre des lignes est l'ordre d'affichage.
 *
 * Les lignes vides sont ignorées plutôt que refusées — une ligne blanche en fin
 * de saisie est un accident de frappe, pas une intention. Un doublon de clé,
 * lui, n'est PAS silencieusement dédoublonné ici : le backend le refuse en
 * nommant la clé fautive, et masquer l'erreur ferait disparaître une balise sans
 * que personne le voie.
 */
export function analyserBalises(texte: string): BaliseEcriture[] {
  return texte
    .split("\n")
    .map((ligne) => ligne.trim())
    .filter((ligne) => ligne !== "")
    .map((ligne, index) => {
      const separateur = ligne.indexOf("=");
      const cle = separateur === -1 ? ligne : ligne.slice(0, separateur).trim();
      const description = separateur === -1 ? "" : ligne.slice(separateur + 1).trim();
      return { cle, description: description || null, ordre: index };
    });
}

/**
 * Vrai si la saisie, une fois analysée, désigne exactement les balises déjà
 * enregistrées — même clés, mêmes descriptions, même ordre.
 *
 * Comparer le TEXTE ne suffit pas : `cle=desc` et `cle = desc` sont la même
 * balise, et le serveur les enregistre à l'identique (clé débarrassée de ses
 * espaces ; description déjà rognée par `analyserBalises`). Seul l'ordre relatif
 * compte : le serveur trie par `ordre`, dont les valeurs peuvent présenter des
 * trous si la liste a été écrite par un autre client.
 */
export function memesBalises(saisie: BaliseEcriture[], enregistrees: Balise[]): boolean {
  const cible = enregistrees
    .slice()
    .sort((a, b) => a.ordre - b.ordre || a.cle.localeCompare(b.cle))
    .map((balise) => ({
      cle: balise.cle.trim(),
      description: balise.description?.trim() || null,
    }));
  return (
    saisie.length === cible.length &&
    saisie.every(
      (balise, index) =>
        balise.cle === cible[index].cle &&
        (balise.description ?? null) === cible[index].description,
    )
  );
}
