import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  arrondirCentime,
  enumerer,
  formaterDate,
  formaterMontant,
} from './format.ts';

describe('enumerer', () => {
  it('sépare par des virgules, le dernier par « et »', () => {
    expect(enumerer([])).toBe('');
    expect(enumerer(['A'])).toBe('A');
    expect(enumerer(['A', 'B'])).toBe('A et B');
    expect(enumerer(['A', 'B', 'C'])).toBe('A, B et C');
  });
});

describe('formaterDate', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it.each([
    'America/New_York',
    'Pacific/Honolulu',
    'Europe/Paris',
    'Asia/Tokyo',
  ])('affiche le jour servi, pas la veille, en %s', (fuseau) => {
    vi.stubEnv('TZ', fuseau);
    expect(formaterDate('2026-07-05')).toBe('05/07/2026');
  });
});

describe('formaterMontant', () => {
  const espaces = (texte: string) => texte.replace(/[\u00a0\u202f]/g, ' ');

  it('n’écrit pas de centimes pour un montant rond, les deux sinon', () => {
    expect(espaces(formaterMontant(1234))).toBe('1 234 €');
    expect(espaces(formaterMontant(1234.5))).toBe('1 234,50 €');
    expect(espaces(formaterMontant(500.13))).toBe('500,13 €');
    expect(espaces(formaterMontant(0.999))).toBe('1 €');
    expect(espaces(formaterMontant(1.005))).toBe('1,01 €');
  });
});

describe('arrondirCentime : la règle du serveur (au_centime)', () => {
  it('arrondit le demi-centime vers le haut, sur l’écriture décimale', () => {
    expect(arrondirCentime(500.125)).toBe(500.13);
    expect(arrondirCentime(100.005)).toBe(100.01);
    // 250,005 calculé vaut 250.00499999999997 en binaire.
    expect(arrondirCentime((1000.02 / 0.8) * 0.2)).toBe(250.01);
    expect(arrondirCentime(1.004)).toBe(1);
    expect(arrondirCentime(0.1 + 0.2)).toBe(0.3);
    expect(arrondirCentime(-0.125)).toBe(-0.13);
    expect(arrondirCentime(1e21)).toBe(1e21);
  });
});
