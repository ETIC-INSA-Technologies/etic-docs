/**
 * La saisie de l'éditeur de corrections (`components/corrections/EditeurCorrections.tsx`) dans
 * l'admin : le modèle commun à la carte et à l'admin, importé de la carte par son chemin
 * (`hubspot-card/src/app/cards/commun/corrections.ts`, qui en dit les règles ; ARCHITECTURE.md
 * §9), lu en texte — les champs de nombres de l'admin sont des `<input>`, dont la valeur est
 * une chaîne, vide pour un champ vide.
 */
import { lireNombre } from "@etic-insa/ui";
import {
  modeleCorrections,
  type CorrectionsEnvoyees,
  type ElementClientCorrige,
  type Lecture,
  type LivrableCorrige,
  type PhaseCorrigee,
  type LivrableSaisi as LivrableSaisiDe,
  type PhaseSaisie as PhaseSaisieDe,
} from "../../../hubspot-card/src/app/cards/commun/corrections.ts";
import type * as Api from "../types/api";
import { arrondiAuCentieme } from "./parametres";

export {
  LIBELLES_STATUT_PHASE,
  deplacer,
  erreursLivrable,
  nonRattache,
  nouvelElementClient,
  type ElementClientSaisi,
  type ElementClientServi,
  type LivrableServi,
  type PhaseServie,
  type PrixJehCorrigeable,
  type StatutPhase,
} from "../../../hubspot-card/src/app/cards/commun/corrections.ts";

/**
 * Le corps du modèle commun, écrit à la main dans la carte, confronté au contrat généré
 * (`openapi.gen.ts`) : un champ qu'il envoie et que le serveur n'a plus (renommé, retiré) casse
 * la compilation de l'admin, que l'affectation d'un objet non littéral laisserait passer.
 */
type ChampsInconnus<Envoye, Contrat> = Exclude<keyof Envoye, keyof Contrat>;
export type ContratCorrections<
  T extends never = ChampsInconnus<PhaseCorrigee, Api.PhaseCorrigee> | ChampsInconnus<LivrableCorrige, Api.LivrableCorrige> | ChampsInconnus<ElementClientCorrige, Api.ElementClientCorrige> | ChampsInconnus<CorrectionsEnvoyees, Api.CorrectionsEcriture>,
> = T;

export type PhaseSaisie = PhaseSaisieDe<string>;
export type LivrableSaisi = LivrableSaisiDe<string>;

/** Un nombre saisi : `""` → `null` ; sinon l'entier positif ou nul, ou `NaN` s'il est
 *  illisible. Seule lecture d'une case de JEH, ici comme dans la saisie de la répartition. */
export function entierSaisi(valeur: string): number | null {
  const nettoye = valeur.trim();
  if (nettoye === "") return null;
  const entier = Number(nettoye);
  return Number.isInteger(entier) && entier >= 0 ? entier : Number.NaN;
}

/** JEH répartis entre plusieurs cases — une case vide compte 0 —, ou `null` si l'une est
 *  illisible. */
export function sommeJeh(cases: readonly string[]): number | null {
  let total = 0;
  for (const valeur of cases) {
    const jeh = entierSaisi(valeur);
    if (jeh !== null && Number.isNaN(jeh)) return null;
    total += jeh ?? 0;
  }
  return total;
}

/** Un montant saisi (« 12,5 » compris) : `""` → `null` ; sinon le montant au centime, `NaN`
 *  s'il est illisible. */
export function montantSaisi(valeur: string): number | null {
  if (valeur.trim() === "") return null;
  const montant = lireNombre(valeur);
  return montant === null ? Number.NaN : arrondiAuCentieme(montant);
}

const LECTURE_TEXTE: Lecture<string> = {
  vide: "",
  // Une case de répartition à 0 part vide : le « 0 » y est l'indication du champ.
  zero: "",
  ecrire: (valeur) => (valeur === null || valeur === undefined ? "" : String(valeur)),
  entier: entierSaisi,
  montant: montantSaisi,
};

export const {
  conseilPhase,
  corrections,
  erreursPhase,
  nouveauLivrable,
  nouvellePhase,
  phaseDuLivrable,
  renumeroter,
  resteARepartir,
  saisiesInitiales,
} = modeleCorrections(LECTURE_TEXTE);

/** L'élément qu'une ligne « À compléter » ou le bouton d'une incohérence ouvre, et lui seul :
 *  `rang` (à partir de 0) désigne sa position dans sa liste, `null` la liste entière. */
export interface CibleCorrection {
  type: "phase" | "livrable" | "element_client";
  rang: number | null;
}

/**
 * Ce que le bouton d'une incohérence ouvre (« Rattacher aux phases », « Corriger la
 * répartition des JEH »), comme sur la carte : un seul élément, lui seul ; plusieurs d'une même
 * liste, ou la liste entière, cette liste ; des listes différentes, l'éditeur entier
 * (`undefined`).
 */
export function cibleReparation(
  elements: readonly Api.ElementACorriger[],
): CibleCorrection | undefined {
  const [premier] = elements;
  if (premier === undefined || elements.some((element) => element.type !== premier.type)) {
    return undefined;
  }
  return { type: premier.type, rang: elements.length === 1 ? premier.rang : null };
}

/** Les phases d'un élément, celle de `numero` cochée ou décochée, dans l'ordre de `ordre`. */
export function basculerPhase(
  phases: readonly number[],
  numero: number,
  ordre: readonly number[],
): number[] {
  const cochees = new Set(phases);
  if (cochees.has(numero)) cochees.delete(numero);
  else cochees.add(numero);
  return ordre.filter((candidat) => cochees.has(candidat));
}
