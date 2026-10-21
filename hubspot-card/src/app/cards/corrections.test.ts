import { describe, expect, it } from 'vitest';

import { phaseCorrigee, type PhaseSaisie } from './corrections.ts';

const PHASE: PhaseSaisie = {
  numero: 1,
  titre: 'Cadrage',
  description: '',
  statut: 'facturee',
  nbJeh: 4,
  semaineDebut: 1,
  semaineFin: 2,
  repartition: { '101': 4, '102': 0 },
};

describe('phaseCorrigee', () => {
  it("envoie l'intervenant à 0 JEH : la correction cite chaque intervenant", () => {
    expect(phaseCorrigee(PHASE, ['101', '102']).intervenants).toEqual([
      { hubspot_contact_id: '101', nb_jeh: 4 },
      { hubspot_contact_id: '102', nb_jeh: 0 },
    ]);
  });

  it("cite à 0 l'intervenant dont la case n'a pas été remplie", () => {
    const phase = { ...PHASE, repartition: { '101': 4 } };
    expect(phaseCorrigee(phase, ['101', '102']).intervenants).toEqual([
      { hubspot_contact_id: '101', nb_jeh: 4 },
      { hubspot_contact_id: '102', nb_jeh: 0 },
    ]);
  });

  it("n'envoie aucune répartition à un seul intervenant", () => {
    expect(phaseCorrigee(PHASE, ['101']).intervenants).toEqual([]);
  });
});
