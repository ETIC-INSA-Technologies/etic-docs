import { describe, expect, it } from 'vitest';

import {
  erreursPhase,
  montantOuNul,
  nouvellePhase,
  phaseCorrigee,
  phasesInitiales,
  renumeroter,
  type ElementClientSaisi,
  type LivrableSaisi,
  type PhaseSaisie,
  type PhaseServie,
} from './corrections.ts';

const PHASE: PhaseSaisie = {
  cle: 'servie-1',
  origine: 1,
  numero: 1,
  titre: 'Cadrage',
  description: '',
  statut: 'facturee',
  nbJeh: 4,
  prixJeh: null,
  semaineDebut: 1,
  semaineFin: 2,
  repartition: { '101': 4, '102': 0 },
};

describe('prix du JEH (aperçu d’une analyse, PHA-04)', () => {
  const servie = (numero: number, prix: number): PhaseServie => ({
    numero,
    titre: `Phase ${numero}`,
    description: null,
    offerte: false,
    optionnelle: false,
    nb_jeh: 4,
    prix_jeh: prix,
    semaine_debut: 1,
    semaine_fin: 2,
    intervenants: [],
  });

  it('part vide pour une phase au prix par défaut, rempli sinon', () => {
    const phases = phasesInitiales([servie(1, 500), servie(2, 450)], [], {
      defaut: 450,
      phases: [2],
    });
    expect(phases.map((phase) => phase.prixJeh)).toEqual([500, null]);
  });

  it('part vide partout quand le prix ne se corrige pas', () => {
    const phases = phasesInitiales([servie(1, 500)], []);
    expect(phases[0].prixJeh).toBeNull();
  });

  it('n’envoie le prix que sur l’aperçu d’une analyse, `null` pour le défaut', () => {
    expect('prix_jeh' in phaseCorrigee(PHASE, [])).toBe(false);
    expect(phaseCorrigee(PHASE, [], true).prix_jeh).toBeNull();
    expect(phaseCorrigee({ ...PHASE, prixJeh: 480.5 }, [], true).prix_jeh).toBe(
      480.5,
    );
  });

  it('refuse un prix négatif ou au-delà du maximum, pas un prix nul ni vide', () => {
    expect(erreursPhase({ ...PHASE, prixJeh: -1 })).toHaveLength(1);
    expect(erreursPhase({ ...PHASE, prixJeh: 5000.01 })).toHaveLength(1);
    // 0 = offert (GEN-16) : admis, avec le conseil de marquer la phase offerte.
    expect(erreursPhase({ ...PHASE, prixJeh: 0 })).toEqual([]);
    expect(erreursPhase({ ...PHASE, prixJeh: null })).toEqual([]);
    expect(erreursPhase({ ...PHASE, prixJeh: 450 })).toEqual([]);
  });

  it('arrondit la saisie au centime, vide pour un champ effacé', () => {
    expect(montantOuNul(450.123)).toBe(450.12);
    expect(montantOuNul(undefined)).toBeNull();
    expect(montantOuNul(Number.NaN)).toBeNull();
  });
});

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

  it('dit de quelle phase en place elle vient, `null` pour une phase ajoutée', () => {
    expect(phaseCorrigee(PHASE, ['101']).origine).toBe(1);
    expect(
      phaseCorrigee(nouvellePhase(2, ['101']), ['101']).origine,
    ).toBeNull();
  });
});

describe('phases modulables (aperçu d’une analyse, 2026-10-27)', () => {
  const livrable = (phase: number | null): LivrableSaisi => ({
    cle: `l-${phase}`,
    id: null,
    nom: 'Site',
    format: '',
    fonctionnalites: '',
    utilisation: '',
    ressources: '',
    phase,
  });
  const element = (phases: number[]): ElementClientSaisi => ({
    cle: 'e',
    nom: 'Charte',
    format: '',
    fonctionnalites: '',
    utilisation: '',
    ressources: '',
    phases,
  });

  it('renumérote dans l’ordre et fait suivre les rattachements', () => {
    // Le document numérotait 1, 2, 4 ; la phase 2 est retirée.
    const phases = [1, 2, 4].map((numero) => ({ ...PHASE, numero }));
    const suite = renumeroter(
      phases.filter((phase) => phase.numero !== 2),
      [livrable(4), livrable(2), livrable(null)],
      [element([1, 2, 4])],
    );

    expect(suite.phases.map((phase) => phase.numero)).toEqual([1, 2]);
    expect(suite.livrables?.map((l) => l.phase)).toEqual([2, null, null]);
    expect(suite.elements?.[0]?.phases).toEqual([1, 2]);
  });

  it('laisse telles quelles les listes non éditées', () => {
    const suite = renumeroter([PHASE], null, null);
    expect(suite.livrables).toBeNull();
    expect(suite.elements).toBeNull();
  });

  it('exige les semaines d’une phase ajoutée, pas celles d’une phase en place', () => {
    const ajoutee = {
      ...nouvellePhase(2, ['101']),
      titre: 'Recette',
      nbJeh: 2,
    };
    expect(erreursPhase(ajoutee)).toEqual([
      'Donnez la semaine de début et la semaine de fin.',
    ]);
    expect(
      erreursPhase({ ...ajoutee, semaineDebut: 3, semaineFin: 4 }),
    ).toEqual([]);
    expect(
      erreursPhase({ ...PHASE, semaineDebut: null, semaineFin: null }),
    ).toEqual([]);
  });
});
