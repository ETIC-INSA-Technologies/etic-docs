import type { ErreurJournal } from "../types/api";

/**
 * Une erreur du journal en brut, comme une ligne de journal de conteneur : horodatage,
 * niveau, logger, message, puis les champs en `clé=valeur`, le contexte en JSON et la trace
 * telle quelle. Tout ce que le tiroir montre, détails techniques compris, déjà masqué par le
 * serveur.
 */
export function texteBrutErreur(erreur: ErreurJournal): string {
  const champs = {
    source: erreur.source,
    domaine: erreur.domaine,
    service: erreur.service,
    code: erreur.code,
    correlation_id: erreur.correlation_id,
    occurrences: erreur.occurrences,
    premiere_occurrence: erreur.premiere_occurrence,
  };
  const lignes = [
    `${erreur.derniere_occurrence} ${erreur.niveau.toUpperCase()} ${erreur.logger} ` +
      erreur.message,
    Object.entries(champs)
      .filter(([, valeur]) => valeur !== null && valeur !== undefined)
      .map(([cle, valeur]) => `${cle}=${valeur}`)
      .join(" "),
  ];
  if (erreur.details) lignes.push(JSON.stringify(erreur.details));
  if (erreur.trace) lignes.push(erreur.trace);
  return lignes.join("\n");
}

/** Plusieurs erreurs en brut, séparées par une ligne vide. */
export function texteBrutErreurs(erreurs: ErreurJournal[]): string {
  return erreurs.map(texteBrutErreur).join("\n\n");
}

/**
 * Copie un texte qui se charge encore. Le texte est remis au presse-papiers en promesse
 * (`ClipboardItem`) : le geste de l'utilisateur vaut encore à la fin du chargement, ce que
 * Safari exige. Sans `ClipboardItem`, ou s'il est refusé, le texte est copié une fois chargé.
 * Rejette si le chargement échoue ou si le navigateur refuse la copie.
 */
export async function copierTexteDiffere(texte: Promise<string>): Promise<void> {
  if (typeof ClipboardItem !== "undefined" && navigator.clipboard?.write) {
    try {
      const blob = texte.then((valeur) => new Blob([valeur], { type: "text/plain" }));
      await navigator.clipboard.write([new ClipboardItem({ "text/plain": blob })]);
      return;
    } catch {
      // Chargement échoué ou `write` refusé : l'écriture simple ci-dessous rejette à son tour
      // si c'est le chargement.
    }
  }
  await navigator.clipboard.writeText(await texte);
}
