/**
 * Frais de gestion et éco-participation (§5.4.4, §15.39) : la saisie d'une règle par frais, en %
 * du montant total ou en euros, et ce qu'elle vaudra. Mêmes règles que la carte HubSpot
 * (`hubspot-card/.../hooks/useFrais.ts`) ; le serveur reste seul juge à l'écriture.
 *
 * Le montant total **inclut** les frais : un frais à `p` % vaut `p × T`, où
 * `T = (montant sans frais + Σ frais fixes) / (1 − Σ p)`.
 */
import type { FraisEtude, LigneFrais, ModeFrais } from "../types/api";
import { arrondiAuCentieme } from "./parametres";

export type CleFrais = "frais_gestion" | "eco_participation";
export const CLES_FRAIS: readonly CleFrais[] = ["frais_gestion", "eco_participation"];
export const LIBELLES_FRAIS: Record<CleFrais, string> = {
  frais_gestion: "Frais de gestion",
  eco_participation: "Éco-participation",
};

/** Plus grand pourcentage admis par frais (comme la carte) : au-delà, le total diverge. */
export const POURCENTAGE_MAX = 99.99;

/** Saisie d'un frais : `valeur` vaut `null` tant que le champ est vide. */
export interface SaisieEnCours {
  mode: ModeFrais;
  valeur: number | null;
}
export type SaisiesFrais = Record<CleFrais, SaisieEnCours>;

/** Ce que les saisies donneraient : un montant par frais, et le montant total qui les contient. */
export interface ApercuFrais {
  montants: Record<CleFrais, number | null>;
  montantTotal: number | null;
}

/** Copie de `coherence_json.montants_frais` : même formule, même arrondi au centime. */
export function apercuFrais(prixSansFrais: number | null, saisies: SaisiesFrais): ApercuFrais {
  const montants: Record<CleFrais, number | null> = {
    frais_gestion: null,
    eco_participation: null,
  };
  let fixes = 0;
  let pourcentages = 0;
  for (const cle of CLES_FRAIS) {
    const { mode, valeur } = saisies[cle];
    if (valeur === null) continue;
    if (mode === "montant") {
      montants[cle] = arrondiAuCentieme(valeur);
      fixes += valeur;
    } else {
      pourcentages += valeur;
    }
  }
  if (prixSansFrais !== null && pourcentages < 100) {
    const total = (prixSansFrais + fixes) / (1 - pourcentages / 100);
    for (const cle of CLES_FRAIS) {
      const { mode, valeur } = saisies[cle];
      if (mode === "pourcentage" && valeur !== null) {
        montants[cle] = arrondiAuCentieme((total * valeur) / 100);
      }
    }
  }
  const connus = CLES_FRAIS.map((cle) => montants[cle]);
  const montantTotal =
    prixSansFrais !== null && connus.every((montant) => montant !== null)
      ? arrondiAuCentieme(prixSansFrais + connus.reduce<number>((a, b) => a + (b ?? 0), 0))
      : null;
  return { montants, montantTotal };
}

/** Saisie de départ : la règle effective — son pourcentage, ou le montant que porte HubSpot. */
function saisieInitiale(ligne: LigneFrais): SaisieEnCours {
  return ligne.regle.mode === "pourcentage"
    ? { mode: "pourcentage", valeur: ligne.regle.valeur }
    : { mode: "montant", valeur: ligne.montant };
}

export function saisiesInitiales(frais: FraisEtude): SaisiesFrais {
  return {
    frais_gestion: saisieInitiale(frais.frais_gestion),
    eco_participation: saisieInitiale(frais.eco_participation),
  };
}

/** Change le mode d'un frais en convertissant sa valeur : le montant qu'il vaut ne bouge pas. */
export function changerMode(
  saisie: SaisieEnCours,
  mode: ModeFrais,
  montant: number | null,
  montantTotal: number | null,
): SaisieEnCours {
  if (saisie.mode === mode) return saisie;
  if (mode === "montant") return { mode, valeur: montant };
  return {
    mode,
    valeur:
      montant !== null && montantTotal ? arrondiAuCentieme((montant / montantTotal) * 100) : null,
  };
}

/**
 * Pourquoi l'écriture n'est pas possible, ou `undefined` : un frais vide ou incalculable (sans
 * montant total sans frais, un pourcentage ne vaut rien ; à 100 % ou plus, le total diverge),
 * ou rien qui change la règle ni un montant de HubSpot — sauf une règle jamais enregistrée.
 */
export function verrouFrais(
  frais: FraisEtude,
  saisies: SaisiesFrais,
  apercu: ApercuFrais,
): string | undefined {
  if (CLES_FRAIS.some((cle) => saisies[cle].valeur === null)) return "Renseignez les deux frais.";
  if (CLES_FRAIS.some((cle) => apercu.montants[cle] === null)) {
    return frais.prix_sans_frais === null
      ? "Montant total sans frais inconnu\xa0: saisissez les frais en euros."
      : "La somme des pourcentages doit rester sous 100 %.";
  }
  const regleChangee = (cle: CleFrais) => {
    const { regle } = frais[cle];
    const saisie = saisies[cle];
    return saisie.mode !== regle.mode || (saisie.mode === "pourcentage" && saisie.valeur !== regle.valeur);
  };
  const modifie =
    !frais.regles_enregistrees ||
    apercu.montantTotal !== frais.montant_transaction ||
    CLES_FRAIS.some((cle) => apercu.montants[cle] !== frais[cle].montant || regleChangee(cle));
  return modifie ? undefined : "Rien n'a changé.";
}
