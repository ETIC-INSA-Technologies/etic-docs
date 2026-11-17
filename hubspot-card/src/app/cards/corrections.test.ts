/** Lecture des champs de nombres de la carte ; le modèle commun a ses tests dans `commun/`. */
import { describe, expect, it } from 'vitest';

import {
  entierOuNul,
  montantOuNul,
  OPTIONS_STATUT_PHASE,
  phasesCochees,
} from './corrections.ts';

describe('lecture des nombres de la carte', () => {
  it('arrondit un montant au centime, vide pour un champ effacé', () => {
    expect(montantOuNul(450.123)).toBe(450.12);
    expect(montantOuNul(undefined)).toBeNull();
    expect(montantOuNul(Number.NaN)).toBeNull();
  });

  it('ramène un JEH à un entier positif ou nul', () => {
    expect(entierOuNul(2.6)).toBe(3);
    expect(entierOuNul(-1)).toBe(0);
    expect(entierOuNul(null)).toBeNull();
  });

  it('range les phases cochées dans l’ordre des phases', () => {
    expect(phasesCochees(['3', '1'], [1, 2, 3])).toEqual([1, 3]);
  });

  it('nomme les statuts comme l’admin', () => {
    expect(OPTIONS_STATUT_PHASE.map((option) => option.label)).toEqual([
      'Facturée',
      'Offerte',
      'En option',
    ]);
  });
});
