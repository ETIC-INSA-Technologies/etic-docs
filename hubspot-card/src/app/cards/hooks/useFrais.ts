/**
 * Frais de l'étude fixés depuis la carte — frais de gestion et éco-participation (§5.4.4).
 *
 * HubSpot est le seul stockage des montants : les frais se lisent dans la transaction et s'y
 * écrivent. Le commercial fixe, pour chacun, sa **règle** (§15.39) — « 15 % du montant total »
 * ou « 2 000 € » ; le serveur l'enregistre, traduit en euros et écrit dans la transaction les
 * frais, le montant total sans frais tiré du phasage et le montant total. La règle s'applique
 * ensuite d'elle-même à chaque import du phasage. L'onglet affiche, pendant la saisie, ce que
 * chaque frais vaudra : `apercuFrais` reproduit **exactement** le calcul du serveur
 * (`coherence_json.montants_frais`), qui reste seul juge à l'enregistrement.
 *
 * La saisie part de la règle effective servie : celle enregistrée, à défaut le montant que porte
 * la transaction, sinon le pourcentage par défaut des Paramètres.
 *
 * Le montant total **inclut** les frais : un frais à `p` % vaut `p × T`, où
 * `T = (montant sans frais + Σ frais fixes) / (1 − Σ p)`.
 */

import { logger } from '@hubspot/ui-extensions';
import { useCallback, useMemo, useState } from 'react';

import {
  ErreurApi,
  fixerFrais,
  lireFrais,
  normaliserErreur,
  refusPourIncoherence,
} from '../api/client.ts';
import type { ModeFrais } from '../api/client.ts';
import type { FraisEtude, LigneFrais } from '../api/types.ts';
import { arrondirCentime } from '../format.ts';

export type CleFrais = 'frais_gestion' | 'eco_participation';
export const CLES_FRAIS: readonly CleFrais[] = [
  'frais_gestion',
  'eco_participation',
];

/** Saisie en cours d'un frais : `valeur` vaut `null` tant que le champ est vide. */
export interface SaisieEnCours {
  mode: ModeFrais;
  valeur: number | null;
}

export type SaisiesFrais = Record<CleFrais, SaisieEnCours>;

/** Ce que les saisies donneraient : un montant par frais, et le prix total qui les contient. */
export interface ApercuFrais {
  montants: Record<CleFrais, number | null>;
  prixTotal: number | null;
}

/** Copie de `coherence_json.montants_frais` : même formule, même arrondi au centime. */
export function apercuFrais(
  prixSansFrais: number | null,
  saisies: SaisiesFrais,
): ApercuFrais {
  const montants: Record<CleFrais, number | null> = {
    frais_gestion: null,
    eco_participation: null,
  };
  let fixes = 0;
  let pourcentages = 0;
  for (const cle of CLES_FRAIS) {
    const { mode, valeur } = saisies[cle];
    if (valeur === null) continue;
    if (mode === 'montant') {
      montants[cle] = arrondirCentime(valeur);
      fixes += valeur;
    } else {
      pourcentages += valeur;
    }
  }
  if (prixSansFrais !== null && pourcentages < 100) {
    const total = (prixSansFrais + fixes) / (1 - pourcentages / 100);
    for (const cle of CLES_FRAIS) {
      const { mode, valeur } = saisies[cle];
      if (mode === 'pourcentage' && valeur !== null) {
        montants[cle] = arrondirCentime((total * valeur) / 100);
      }
    }
  }
  const connus = CLES_FRAIS.map((cle) => montants[cle]);
  const prixTotal =
    prixSansFrais !== null && connus.every((montant) => montant !== null)
      ? arrondirCentime(
          prixSansFrais + connus.reduce<number>((a, b) => a + (b ?? 0), 0),
        )
      : null;
  return { montants, prixTotal };
}

/** Saisie de départ : la règle effective — son pourcentage, ou le montant que porte HubSpot. */
function saisieInitiale(ligne: LigneFrais): SaisieEnCours {
  return ligne.regle.mode === 'pourcentage'
    ? { mode: 'pourcentage', valeur: ligne.regle.valeur }
    : { mode: 'montant', valeur: ligne.montant };
}

/** La saisie diffère de la règle servie : l'enregistrer change la règle. */
function regleChangee(ligne: LigneFrais, saisie: SaisieEnCours): boolean {
  if (saisie.mode !== ligne.regle.mode) return true;
  return saisie.mode === 'pourcentage' && saisie.valeur !== ligne.regle.valeur;
}

export type ActionFraisEnCours = 'lecture' | 'enregistrement';

export interface EtatFrais {
  frais: FraisEtude | null;
  saisies: SaisiesFrais | null;
  apercu: ApercuFrais | null;
  actionEnCours: ActionFraisEnCours | null;
  erreur: ErreurApi | null;
  /** Le dernier refus tient à une incohérence de l'étude (MET-10) : relire le contexte. */
  refusIncoherence: boolean;
  /**
   * Saisies complètes et calculables, qui changent la règle ou un montant de HubSpot — ou une
   * règle encore jamais enregistrée : « Enregistrer » s'active.
   */
  enregistrable: boolean;
  /** Ouvre la fenêtre : relit les frais (le prix a pu changer dans HubSpot). */
  ouvrir: () => void;
  /** Change le mode d'un frais en convertissant sa valeur : le montant affiché ne bouge pas. */
  changerMode: (cle: CleFrais, mode: ModeFrais) => void;
  changerValeur: (cle: CleFrais, valeur: number | null) => void;
  /** Rend `true` si les frais ont été écrits dans HubSpot. */
  enregistrer: () => Promise<boolean>;
}

export function useFrais(hubspotDealId: string): EtatFrais {
  const [frais, setFrais] = useState<FraisEtude | null>(null);
  const [saisies, setSaisies] = useState<SaisiesFrais | null>(null);
  const [actionEnCours, setActionEnCours] = useState<ActionFraisEnCours | null>(
    null,
  );
  const [erreur, setErreur] = useState<ErreurApi | null>(null);

  const appliquer = useCallback((servi: FraisEtude) => {
    setFrais(servi);
    setSaisies({
      frais_gestion: saisieInitiale(servi.frais_gestion),
      eco_participation: saisieInitiale(servi.eco_participation),
    });
  }, []);

  const executer = useCallback(
    async (
      action: ActionFraisEnCours,
      travail: () => Promise<void>,
    ): Promise<boolean> => {
      setActionEnCours(action);
      setErreur(null);
      try {
        await travail();
        return true;
      } catch (cause) {
        const refus = normaliserErreur(cause);
        logger.warn(
          `[ETIC Docs] frais : action « ${action} » refusée (${refus.code})`,
        );
        setErreur(refus);
        return false;
      } finally {
        setActionEnCours(null);
      }
    },
    [],
  );

  const ouvrir = useCallback(() => {
    setFrais(null);
    setSaisies(null);
    void executer('lecture', async () => {
      appliquer(await lireFrais(hubspotDealId));
    });
  }, [appliquer, executer, hubspotDealId]);

  const apercu = useMemo(
    () =>
      frais && saisies ? apercuFrais(frais.prix_sans_frais, saisies) : null,
    [frais, saisies],
  );

  const changerMode = useCallback(
    (cle: CleFrais, mode: ModeFrais) => {
      setSaisies((courantes) => {
        if (!courantes || courantes[cle].mode === mode) return courantes;
        const montant = apercu?.montants[cle] ?? null;
        const total = apercu?.prixTotal ?? null;
        let valeur: number | null = null;
        if (mode === 'montant') {
          valeur = montant;
        } else if (montant !== null && total) {
          valeur = arrondirCentime((montant / total) * 100);
        }
        return { ...courantes, [cle]: { mode, valeur } };
      });
    },
    [apercu],
  );

  const changerValeur = useCallback((cle: CleFrais, valeur: number | null) => {
    setSaisies((courantes) =>
      courantes
        ? { ...courantes, [cle]: { ...courantes[cle], valeur } }
        : courantes,
    );
  }, []);

  const enregistrable = useMemo(() => {
    if (!frais || !saisies || !apercu) return false;
    const calculables = CLES_FRAIS.every(
      (cle) => apercu.montants[cle] !== null,
    );
    const modifies =
      !frais.regles_enregistrees ||
      apercu.prixTotal !== frais.montant_transaction ||
      CLES_FRAIS.some(
        (cle) =>
          apercu.montants[cle] !== frais[cle].montant ||
          regleChangee(frais[cle], saisies[cle]),
      );
    return calculables && modifies;
  }, [apercu, frais, saisies]);

  const enregistrer = useCallback(async (): Promise<boolean> => {
    if (!saisies || !enregistrable) return false;
    const { frais_gestion: gestion, eco_participation: eco } = saisies;
    return executer('enregistrement', async () => {
      appliquer(
        await fixerFrais(
          hubspotDealId,
          { mode: gestion.mode, valeur: gestion.valeur ?? 0 },
          { mode: eco.mode, valeur: eco.valeur ?? 0 },
        ),
      );
    });
  }, [appliquer, enregistrable, executer, hubspotDealId, saisies]);

  // Un objet stable tant que rien ne change : l'onglet qui le lit n'est rendu à nouveau que sur
  // un changement réel.
  return useMemo(
    () => ({
      frais,
      saisies,
      apercu,
      actionEnCours,
      erreur,
      refusIncoherence: erreur !== null && refusPourIncoherence(erreur),
      enregistrable,
      ouvrir,
      changerMode,
      changerValeur,
      enregistrer,
    }),
    [
      frais,
      saisies,
      apercu,
      actionEnCours,
      erreur,
      enregistrable,
      ouvrir,
      changerMode,
      changerValeur,
      enregistrer,
    ],
  );
}
