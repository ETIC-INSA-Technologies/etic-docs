/**
 * La saisie de l'éditeur de corrections (`components/corrections/EditeurCorrections.tsx`) sur la
 * carte : le modèle commun à la carte et à l'admin (`commun/corrections.ts`, qui en dit les
 * règles), lu en nombres — les champs de nombres de la carte sont des `NumberInput` et des
 * `StepperInput`, qui rendent un nombre ou rien.
 */

import {
  LIBELLES_STATUT_PHASE,
  modeleCorrections,
  type Lecture,
  type LivrableSaisi as LivrableSaisiDe,
  type PhaseSaisie as PhaseSaisieDe,
  type StatutPhase,
} from './commun/corrections.ts';
import { arrondirCentime } from './format.ts';

export {
  PRIX_JEH_MAXIMUM,
  deplacer,
  erreursLivrable,
  nonRattache,
  nouvelElementClient,
  resteDePhase,
  type ElementClientSaisi,
  type ElementClientServi,
  type LivrableServi,
  type PhaseServie,
  type PrixJehCorrigeable,
  type StatutPhase,
} from './commun/corrections.ts';

/** Un champ de nombre de la carte : `null` quand il est vide. */
type Nombre = number | null;

export type PhaseSaisie = PhaseSaisieDe<Nombre>;
export type LivrableSaisi = LivrableSaisiDe<Nombre>;

export const OPTIONS_STATUT_PHASE: { label: string; value: StatutPhase }[] = (
  Object.keys(LIBELLES_STATUT_PHASE) as StatutPhase[]
).map((statut) => ({ label: LIBELLES_STATUT_PHASE[statut], value: statut }));

/** Un nombre saisi ramené à un entier positif ou nul ; `null` pour un champ vidé ou illisible.
 *  Seule lecture d'un champ de JEH, ici comme dans la saisie de la répartition. */
export function entierOuNul(valeur: number | null | undefined): number | null {
  return typeof valeur === 'number' && Number.isFinite(valeur)
    ? Math.max(0, Math.round(valeur))
    : null;
}

/** Un montant saisi ramené au centime ; `null` pour un champ vidé ou illisible. */
export function montantOuNul(valeur: number | null | undefined): number | null {
  return typeof valeur === 'number' && Number.isFinite(valeur)
    ? arrondirCentime(valeur)
    : null;
}

/** Les champs sont déjà lus à la saisie (`entierOuNul`, `montantOuNul`) : rien n'y est
 *  illisible. */
const LECTURE_NOMBRES: Lecture<Nombre> = {
  vide: null,
  zero: 0,
  ecrire: (valeur) => valeur ?? null,
  entier: entierOuNul,
  montant: montantOuNul,
};

export const {
  conseilPhase,
  corrections,
  erreursPhase,
  nouveauLivrable,
  nouvellePhase,
  renumeroter,
  resteARepartir,
  saisiesInitiales,
} = modeleCorrections(LECTURE_NOMBRES);

/** Les phases cochées (valeurs de cases, en texte), dans l'ordre des phases `ordre`. */
export function phasesCochees(
  valeurs: readonly string[],
  ordre: readonly number[],
): number[] {
  const cochees = new Set(valeurs.map(Number));
  return ordre.filter((numero) => cochees.has(numero));
}
