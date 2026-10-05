/** Dérivations d'affichage d'une étude, communes à plusieurs écrans. */

/**
 * Identifiant de la convention cadre d'un bon de commande : ses quatre premiers
 * chiffres (`41171` → `4117`, cahier §5.1.1).
 */
export function numeroConventionCadre(numeroBc: string): string {
  return numeroBc.slice(0, 4);
}

/** Identifiant de l'étude suivi de son titre quand elle en a un (`3732 — Audit`). */
export function nomEtude(etude: { numero: string; titre?: string | null }): string {
  return etude.titre ? `${etude.numero} — ${etude.titre}` : etude.numero;
}

/**
 * Étude désignée par son identifiant quand la ligne le porte (`etude_numero`, dénormalisé
 * par le serveur), sinon par sa clé technique — jamais une case vide.
 */
export function libelleEtude(numero: string | null | undefined, id: number): string {
  return numero ?? `#${id}`;
}
