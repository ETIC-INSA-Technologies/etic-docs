/**
 * Tests du modèle de l'éditeur de corrections, commun à la carte et à l'admin. Deux lectures :
 * celle de la carte (des nombres, `null` pour un champ vide) et une lecture en texte, à la façon
 * de l'admin (`""` pour un champ vide, `NaN` pour une saisie illisible).
 */
import { describe, expect, it } from 'vitest';

import {
  deplacer,
  elementsClientInitiaux,
  modeleCorrections,
  nonRattache,
  resteDePhase,
  type ElementClientSaisi,
  type Lecture,
  type LivrableSaisi,
  type PhaseSaisie,
  type PhaseServie,
} from './corrections.ts';

const NOMBRES: Lecture<number | null> = {
  vide: null,
  zero: 0,
  ecrire: (valeur) => valeur ?? null,
  entier: (valeur) => valeur,
  montant: (valeur) => valeur,
};

const TEXTE: Lecture<string> = {
  vide: '',
  zero: '',
  ecrire: (valeur) =>
    valeur === null || valeur === undefined ? '' : String(valeur),
  entier: (valeur) => {
    if (valeur.trim() === '') return null;
    const entier = Number(valeur);
    return Number.isInteger(entier) && entier >= 0 ? entier : Number.NaN;
  },
  montant: (valeur) => (valeur.trim() === '' ? null : Number(valeur)),
};

const carte = modeleCorrections(NOMBRES);
const admin = modeleCorrections(TEXTE);

const PHASE: PhaseSaisie<number | null> = {
  cle: 'servie-1',
  origine: 1,
  numero: 1,
  titre: 'Cadrage',
  description: '',
  statut: 'facturee',
  nbJeh: 4,
  prixJeh: null,
  prixJehDepart: null,
  semaineDebut: 1,
  semaineFin: 2,
  repartition: { '101': 4, '102': 0 },
};

const PHASE_TEXTE: PhaseSaisie<string> = {
  ...PHASE,
  nbJeh: '4',
  prixJeh: '',
  prixJehDepart: '',
  semaineDebut: '1',
  semaineFin: '2',
  repartition: { '101': '4', '102': '' },
};

const servie = (numero: number, prix: number | null = null): PhaseServie => ({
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

describe('saisie de départ', () => {
  it('reprend le statut, la description et les nombres servis', () => {
    const [phase] = admin.phasesInitiales(
      [{ ...servie(1), optionnelle: true, description: 'Lot A', nb_jeh: null }],
      [],
    );
    expect(phase).toMatchObject({
      statut: 'optionnelle',
      description: 'Lot A',
      nbJeh: '',
      semaineDebut: '1',
    });
    expect(
      carte.phasesInitiales([{ ...servie(1), offerte: true }], [])[0]?.statut,
    ).toBe('offerte');
  });

  it('part de la répartition servie, une case vide à 0 JEH', () => {
    const phases = [
      {
        ...servie(1),
        intervenants: [{ hubspot_contact_id: '101', nb_jeh: 3 }],
      },
    ];
    expect(
      carte.phasesInitiales(phases, ['101', '102'])[0]?.repartition,
    ).toEqual({ '101': 3, '102': 0 });
    expect(
      admin.phasesInitiales(phases, ['101', '102'])[0]?.repartition,
    ).toEqual({ '101': '3', '102': '' });
  });

  it('renumérote des phases modulables dès le départ, rattachements suivis', () => {
    const saisies = admin.saisiesInitiales(
      [servie(2), servie(5)],
      [{ nom: 'Site', phase: 5 }],
      [{ nom: 'Charte', phases: [2, 5] }],
      [],
      true,
    );
    expect(saisies.phases?.map((phase) => phase.numero)).toEqual([1, 2]);
    expect(saisies.livrables?.[0]?.phase).toBe('2');
    expect(saisies.elements?.[0]?.phases).toEqual([1, 2]);
  });

  it('laisse les numéros servis quand les phases se corrigent à leur place', () => {
    const saisies = carte.saisiesInitiales([servie(2)], null, null, [], false);
    expect(saisies.phases?.[0]?.numero).toBe(2);
    expect(saisies.livrables).toBeNull();
  });

  it('garde l’identifiant d’un livrable servi, aucun pour un livrable ajouté', () => {
    const [servi] = carte.livrablesInitiaux([
      { id: 'abc', nom: 'Site', phase: null },
    ]);
    expect(servi).toMatchObject({ cle: 'abc', id: 'abc', phase: null });
    expect(carte.nouveauLivrable().id).toBeNull();
    expect(admin.nouveauLivrable().phase).toBe('');
  });

  it('reprend les limites d’un livrable, une par ligne, et les renvoie telles quelles', () => {
    const servis = carte.livrablesInitiaux([
      { id: 'abc', nom: 'Site', limites: 'Hébergement\nMaintenance', phase: 1 },
      { id: 'def', nom: 'Guide', phase: 1 },
    ]);
    expect(servis.map((livrable) => livrable.limites)).toEqual([
      'Hébergement\nMaintenance',
      '',
    ]);
    const saisis = servis.map((livrable, rang) =>
      rang === 1 ? { ...livrable, limites: '  ' } : livrable,
    );
    const corps = carte.corrections(null, saisis, []);
    expect(corps.livrables?.map((livrable) => livrable.limites)).toEqual([
      'Hébergement\nMaintenance',
      null,
    ]);
  });

  it('copie les phases d’un élément client servi', () => {
    const phases = [1, 3];
    const [element] = elementsClientInitiaux([{ nom: 'Charte', phases }]);
    expect(element?.phases).toEqual([1, 3]);
    expect(element?.phases).not.toBe(phases);
    expect(elementsClientInitiaux([{ nom: 'Logo' }])[0]?.phases).toEqual([]);
  });
});

describe('prix du JEH (aperçu d’une analyse et Contenu, PHA-04)', () => {
  it('part vide pour une phase au prix par défaut, rempli sinon', () => {
    const prix = { defaut: 450, phases: [2] };
    expect(
      carte
        .phasesInitiales([servie(1, 500), servie(2, 450)], [], prix)
        .map((phase) => phase.prixJeh),
    ).toEqual([500, null]);
    expect(
      admin
        .phasesInitiales([servie(1, 500), servie(2, 450)], [], prix)
        .map((phase) => phase.prixJeh),
    ).toEqual(['500', '']);
  });

  it('part vide partout quand le prix ne se corrige pas', () => {
    expect(carte.phasesInitiales([servie(1, 500)], [])[0]?.prixJeh).toBeNull();
  });

  it('n’envoie pas le prix hors de l’aperçu d’une analyse et du Contenu', () => {
    expect(
      'prix_jeh' in carte.phaseCorrigee({ ...PHASE, prixJeh: 480 }, []),
    ).toBe(false);
  });

  it('omet un prix inchangé : le serveur garde celui en place', () => {
    const [phase] = carte.phasesInitiales([servie(1, 500)], [], {
      defaut: 450,
      phases: [],
    });
    expect('prix_jeh' in carte.phaseCorrigee(phase!, [], true)).toBe(false);
    expect(
      'prix_jeh' in
        admin.phaseCorrigee({ ...PHASE_TEXTE, prixJeh: '' }, [], true),
    ).toBe(false);
  });

  it('envoie un prix changé, `null` pour un champ vidé (le prix par défaut)', () => {
    const depart = { ...PHASE, prixJeh: 500, prixJehDepart: 500 };
    expect(
      carte.phaseCorrigee({ ...depart, prixJeh: 480.5 }, [], true).prix_jeh,
    ).toBe(480.5);
    expect(
      carte.phaseCorrigee({ ...depart, prixJeh: null }, [], true).prix_jeh,
    ).toBeNull();
    expect(
      admin.phaseCorrigee(
        { ...PHASE_TEXTE, prixJeh: '', prixJehDepart: '500' },
        [],
        true,
      ).prix_jeh,
    ).toBeNull();
  });

  it('refuse un prix nul, négatif, au-delà du maximum ou illisible, pas un prix vide', () => {
    expect(carte.erreursPhase({ ...PHASE, prixJeh: -1 })).toHaveLength(1);
    expect(carte.erreursPhase({ ...PHASE, prixJeh: 5000.01 })).toHaveLength(1);
    expect(admin.erreursPhase({ ...PHASE_TEXTE, prixJeh: 'abc' })).toHaveLength(
      1,
    );
    // 0 = offert (GEN-16) : une phase gratuite est « Offerte », son prix ne se saisit pas.
    expect(carte.erreursPhase({ ...PHASE, prixJeh: 0 })).toHaveLength(1);
    expect(carte.erreursPhase({ ...PHASE, prixJeh: null })).toEqual([]);
    expect(carte.erreursPhase({ ...PHASE, prixJeh: 450 })).toEqual([]);
  });
});

const JEH_ATTENDUS =
  'Le nombre de JEH est un entier d’au moins 1 ; une phase gratuite est « Offerte ».';

describe('phase offerte (GEN-16)', () => {
  it('refuse 0 JEH à une phase facturée ou optionnelle', () => {
    expect(carte.erreursPhase({ ...PHASE, nbJeh: 0 })).toEqual([JEH_ATTENDUS]);
    expect(
      admin.erreursPhase({ ...PHASE_TEXTE, nbJeh: '0', statut: 'optionnelle' }),
    ).toEqual([JEH_ATTENDUS]);
  });

  it('ne demande ni JEH ni prix à une phase offerte', () => {
    expect(
      carte.erreursPhase({
        ...PHASE,
        statut: 'offerte',
        nbJeh: null,
        prixJeh: 0,
      }),
    ).toEqual([]);
    expect(
      carte.resteARepartir({ ...PHASE, statut: 'offerte', nbJeh: 6 }, [
        '101',
        '102',
      ]),
    ).toBeNull();
  });

  it('l’envoie à 0 JEH, sans répartition ni prix', () => {
    const corrigee = carte.phaseCorrigee(
      { ...PHASE, statut: 'offerte', prixJeh: 300 },
      ['101', '102'],
      true,
    );
    expect(corrigee).toMatchObject({
      offerte: true,
      nb_jeh: 0,
      intervenants: [],
    });
    expect(corrigee).not.toHaveProperty('prix_jeh');
  });
});

describe('erreursPhase', () => {
  it('exige un titre et un nombre de JEH', () => {
    expect(carte.erreursPhase({ ...PHASE, titre: ' ', nbJeh: null })).toEqual([
      'Le titre est obligatoire.',
      JEH_ATTENDUS,
    ]);
    expect(admin.erreursPhase({ ...PHASE_TEXTE, nbJeh: '2.5' })).toEqual([
      JEH_ATTENDUS,
    ]);
  });

  it('refuse des semaines illisibles, seules ou dans le désordre', () => {
    expect(admin.erreursPhase({ ...PHASE_TEXTE, semaineDebut: 'x' })).toEqual([
      'Les semaines sont des entiers.',
    ]);
    expect(admin.erreursPhase({ ...PHASE_TEXTE, semaineFin: '' })).toEqual([
      'Donnez la semaine de début et la semaine de fin, ou aucune.',
    ]);
    expect(
      carte.erreursPhase({ ...PHASE, semaineDebut: 3, semaineFin: 2 }),
    ).toEqual([
      'La semaine de fin suit la semaine de début, à partir de la semaine 1.',
    ]);
  });

  it('exige les semaines d’une phase ajoutée, pas celles d’une phase en place', () => {
    const ajoutee = {
      ...carte.nouvellePhase(2, ['101']),
      titre: 'Recette',
      nbJeh: 2,
    };
    expect(carte.erreursPhase(ajoutee)).toEqual([
      'Donnez la semaine de début et la semaine de fin.',
    ]);
    expect(
      carte.erreursPhase({ ...ajoutee, semaineDebut: 3, semaineFin: 4 }),
    ).toEqual([]);
    expect(
      carte.erreursPhase({ ...PHASE, semaineDebut: null, semaineFin: null }),
    ).toEqual([]);
  });
});

describe('répartition des JEH (PHA-05)', () => {
  it('dit le reste à répartir ou le trop-plein, rien quand le compte est juste', () => {
    expect(carte.resteARepartir(PHASE, ['101', '102'])).toBeNull();
    expect(carte.resteARepartir({ ...PHASE, nbJeh: 6 }, ['101', '102'])).toBe(
      'Reste 2 JEH à répartir.',
    );
    expect(
      admin.resteARepartir({ ...PHASE_TEXTE, nbJeh: '3' }, ['101', '102']),
    ).toBe('1 JEH de trop.');
    expect(resteDePhase(4, 4)).toBeNull();
  });

  it('ne dit rien à un seul intervenant, ni sur une saisie illisible', () => {
    expect(carte.resteARepartir({ ...PHASE, nbJeh: 9 }, ['101'])).toBeNull();
    expect(
      admin.resteARepartir(
        { ...PHASE_TEXTE, repartition: { '101': 'x', '102': '' } },
        ['101', '102'],
      ),
    ).toBeNull();
    expect(
      admin.resteARepartir({ ...PHASE_TEXTE, nbJeh: '' }, ['101', '102']),
    ).toBeNull();
  });
});

describe('phaseCorrigee', () => {
  it("envoie l'intervenant à 0 JEH : la correction cite chaque intervenant", () => {
    expect(carte.phaseCorrigee(PHASE, ['101', '102']).intervenants).toEqual([
      { hubspot_contact_id: '101', nb_jeh: 4 },
      { hubspot_contact_id: '102', nb_jeh: 0 },
    ]);
    expect(
      admin.phaseCorrigee(PHASE_TEXTE, ['101', '102']).intervenants,
    ).toEqual([
      { hubspot_contact_id: '101', nb_jeh: 4 },
      { hubspot_contact_id: '102', nb_jeh: 0 },
    ]);
  });

  it("cite à 0 l'intervenant dont la case n'a pas été remplie", () => {
    const phase = { ...PHASE, repartition: { '101': 4 } };
    expect(carte.phaseCorrigee(phase, ['101', '102']).intervenants).toEqual([
      { hubspot_contact_id: '101', nb_jeh: 4 },
      { hubspot_contact_id: '102', nb_jeh: 0 },
    ]);
  });

  it("n'envoie aucune répartition à un seul intervenant", () => {
    expect(carte.phaseCorrigee(PHASE, ['101']).intervenants).toEqual([]);
  });

  it('dit de quelle phase en place elle vient, `null` pour une phase ajoutée', () => {
    expect(carte.phaseCorrigee(PHASE, ['101']).origine).toBe(1);
    expect(
      carte.phaseCorrigee(carte.nouvellePhase(2, ['101']), ['101']).origine,
    ).toBeNull();
  });

  it('nettoie les textes et garde inconnu un JEH vide', () => {
    expect(
      admin.phaseCorrigee(
        {
          ...PHASE_TEXTE,
          titre: ' Cadrage ',
          description: '  ',
          nbJeh: '',
          statut: 'optionnelle',
        },
        [],
      ),
    ).toMatchObject({
      titre: 'Cadrage',
      description: null,
      nb_jeh: null,
      offerte: false,
      optionnelle: true,
      semaine_debut: 1,
    });
  });

  it('garde inconnu le JEH vide d’une phase facturée', () => {
    expect(
      admin.phaseCorrigee({ ...PHASE_TEXTE, nbJeh: '' }, []),
    ).toMatchObject({
      nb_jeh: null,
      offerte: false,
      optionnelle: false,
      semaine_debut: 1,
    });
  });
});

describe('corrections', () => {
  it('n’envoie que les listes éditées, livrables et éléments nettoyés', () => {
    const livrable: LivrableSaisi<string> = {
      ...admin.nouveauLivrable(),
      nom: ' Site ',
      format: ' ',
      phase: '2',
    };
    const element: ElementClientSaisi = {
      cle: 'e',
      nom: 'Charte',
      format: 'PDF',
      fonctionnalites: '',
      utilisation: '',
      ressources: '',
      phases: [1],
    };
    const corps = admin.corrections(null, [livrable], [], [element]);
    expect(corps.phases).toBeUndefined();
    expect(corps.livrables).toEqual([
      {
        id: null,
        nom: 'Site',
        format: null,
        fonctionnalites: null,
        utilisation: null,
        ressources: null,
        limites: null,
        phase: 2,
      },
    ]);
    expect(corps.elements_client?.[0]).toMatchObject({
      format: 'PDF',
      utilisation: null,
      phases: [1],
    });
    expect(carte.corrections([PHASE], null, []).livrables).toBeUndefined();
  });
});

describe('phases modulables (aperçu d’une analyse, Contenu)', () => {
  const livrable = (phase: number | null): LivrableSaisi<number | null> => ({
    cle: `l-${phase}`,
    id: null,
    nom: 'Site',
    format: '',
    fonctionnalites: '',
    utilisation: '',
    ressources: '',
    limites: '',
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
    const suite = carte.renumeroter(
      phases.filter((phase) => phase.numero !== 2),
      [livrable(4), livrable(2), livrable(null)],
      [element([1, 2, 4])],
    );

    expect(suite.phases.map((phase) => phase.numero)).toEqual([1, 2]);
    expect(suite.livrables?.map((l) => l.phase)).toEqual([2, null, null]);
    expect(suite.elements?.[0]?.phases).toEqual([1, 2]);
  });

  it('fait suivre le rattachement d’un livrable saisi en texte', () => {
    const phases = [1, 3].map((numero) => ({ ...PHASE_TEXTE, numero }));
    const suite = admin.renumeroter(
      phases,
      [
        { ...admin.nouveauLivrable(), phase: '3' },
        { ...admin.nouveauLivrable(), phase: '2' },
      ],
      null,
    );
    expect(suite.livrables?.map((l) => l.phase)).toEqual(['2', '']);
  });

  it('laisse telles quelles les listes non éditées', () => {
    const suite = carte.renumeroter([PHASE], null, null);
    expect(suite.livrables).toBeNull();
    expect(suite.elements).toBeNull();
  });
});

describe('rattachement (GEN-16)', () => {
  it('signale un livrable ou un élément sans phase, ou à une phase absente', () => {
    expect(nonRattache([], [1, 2])).toBe(true);
    expect(nonRattache([3], [1, 2])).toBe(true);
    expect(nonRattache([1, 2], [1, 2])).toBe(false);
  });

  it('ne signale rien quand l’étude n’a aucune phase', () => {
    expect(nonRattache([], [])).toBe(false);
  });
});

describe('deplacer', () => {
  it('échange un élément avec son voisin, rien au bord', () => {
    expect(deplacer(['a', 'b', 'c'], 0, 1)).toEqual(['b', 'a', 'c']);
    expect(deplacer(['a', 'b', 'c'], 2, -1)).toEqual(['a', 'c', 'b']);
    expect(deplacer(['a', 'b'], 0, -1)).toEqual(['a', 'b']);
  });
});
