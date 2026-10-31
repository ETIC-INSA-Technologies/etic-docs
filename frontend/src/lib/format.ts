/** Formatage d'affichage. Le backend travaille en UTC / ISO-8601 ; la
 *  conversion en heure locale se fait ici, jamais dans une page. */

const DATE_HEURE = new Intl.DateTimeFormat("fr-FR", {
  dateStyle: "short",
  timeStyle: "short",
});
const DATE = new Intl.DateTimeFormat("fr-FR", { dateStyle: "medium" });
const HEURE = new Intl.DateTimeFormat("fr-FR", { timeStyle: "medium" });
const EURO = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });

export function formaterDateHeure(valeur: string | null | undefined): string {
  if (!valeur) return "—";
  const date = new Date(valeur);
  return Number.isNaN(date.getTime()) ? valeur : DATE_HEURE.format(date);
}

/** Heure locale à la seconde, d'un instant en millisecondes (`Date.now()`, `dataUpdatedAt`). */
export function formaterHeure(instant: number): string {
  return HEURE.format(instant);
}

export function formaterDate(valeur: string | null | undefined): string {
  if (!valeur) return "—";
  const date = new Date(valeur);
  return Number.isNaN(date.getTime()) ? valeur : DATE.format(date);
}

export function formaterEuros(valeur: number | null | undefined): string {
  return typeof valeur === "number" && Number.isFinite(valeur) ? EURO.format(valeur) : "—";
}

/** Durée en secondes, à la seconde : « 23 s », « 1 min 05 s » (durée d'une analyse, NFR-10). */
export function formaterDuree(secondes: number): string {
  const total = Math.round(secondes);
  if (total < 1) return "moins d'une seconde";
  if (total < 60) return `${total} s`;
  return `${Math.floor(total / 60)} min ${String(total % 60).padStart(2, "0")} s`;
}

export function formaterNombre(valeur: number | null | undefined): string {
  return typeof valeur === "number" && Number.isFinite(valeur) ? String(valeur) : "—";
}

export function formaterPourcentage(valeur: number | null | undefined): string {
  if (typeof valeur !== "number" || !Number.isFinite(valeur)) return "—";
  // Le taux de rétribution du JSON d'étude est exprimé en FRACTION (0,55 = 55 %) —
  // seul pourcentage qu'il porte encore, les frais étant des montants (§5.4.4).
  return `${(valeur * 100).toLocaleString("fr-FR", { maximumFractionDigits: 2 })} %`;
}

/** Écart relatif à maintenant, pour la fraîcheur du JSON d'étude (MET-08). */
export function depuis(valeur: string | null | undefined): string {
  if (!valeur) return "—";
  const date = new Date(valeur);
  if (Number.isNaN(date.getTime())) return valeur;
  const secondes = Math.round((Date.now() - date.getTime()) / 1000);
  if (secondes < 60) return "à l'instant";
  if (secondes < 3600) return `il y a ${Math.floor(secondes / 60)} min`;
  if (secondes < 86_400) return `il y a ${Math.floor(secondes / 3600)} h`;
  return `il y a ${Math.floor(secondes / 86_400)} j`;
}
