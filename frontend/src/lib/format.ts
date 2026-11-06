/** Formatage d'affichage propre à ETIC Docs. Les dates, les dates et heures et les
 *  anciennetés viennent d'@etic-insa/ui (`formaterDate`, `formaterDateHeure`,
 *  `formaterAnciennete`) : un seul format dans toute la suite. */
import { nombreFr } from "@etic-insa/ui";

const HEURE =new Intl.DateTimeFormat("fr-FR", { timeStyle: "medium" });
const EURO = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });

/** Heure locale à la seconde, d'un instant en millisecondes (`Date.now()`, `dataUpdatedAt`). */
export function formaterHeure(instant: number): string {
  return HEURE.format(instant);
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

/** Première lettre en capitale : un libellé servi en minuscules (l'état d'un signataire) qui
 *  ouvre une ligne. */
export function capitaliser(texte: string): string {
  return texte.charAt(0).toLocaleUpperCase("fr-FR") + texte.slice(1);
}

/** Nombre à la française (`nombreFr` : « 2,5 », « 1 234 »), « — » sans valeur. */
export function formaterNombre(valeur: number | null | undefined): string {
  return typeof valeur === "number" && Number.isFinite(valeur) ? nombreFr(valeur) : "—";
}

export function formaterPourcentage(valeur: number | null | undefined): string {
  if (typeof valeur !== "number" || !Number.isFinite(valeur)) return "—";
  // Le taux de rétribution du JSON d'étude est exprimé en FRACTION (0,55 = 55 %) —
  // seul pourcentage qu'il porte encore, les frais étant des montants (§5.4.4).
  return `${(valeur * 100).toLocaleString("fr-FR", { maximumFractionDigits: 2 })} %`;
}
