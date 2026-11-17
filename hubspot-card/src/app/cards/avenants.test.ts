import { describe, expect, it } from 'vitest';

import { ordonnerAvecAvenants } from './avenants.ts';

const doc = (id: number, parent: number | null, rang: number | null) => ({
  id,
  document_parent_id: parent,
  rang_avenant: rang,
});

describe('ordonnerAvecAvenants', () => {
  it('range les avenants sous leur origine, par rang', () => {
    const lignes = ordonnerAvecAvenants([
      doc(3, 1, 2),
      doc(1, null, null),
      doc(2, 1, 1),
      doc(4, null, null),
    ]);
    expect(lignes.map((l) => [l.document.id, l.sousSonOrigine])).toEqual([
      [1, false],
      [2, true],
      [3, true],
      [4, false],
    ]);
  });

  it('laisse à sa place un avenant dont l’origine est absente', () => {
    const lignes = ordonnerAvecAvenants([doc(2, 9, 1), doc(1, null, null)]);
    expect(lignes.map((l) => l.sousSonOrigine)).toEqual([false, false]);
  });

  it('met une rupture sans rang après les avenants numérotés', () => {
    const lignes = ordonnerAvecAvenants([
      doc(1, null, null),
      doc(2, 1, null),
      doc(3, 1, 1),
    ]);
    expect(lignes.map((l) => l.document.id)).toEqual([1, 3, 2]);
  });
});
