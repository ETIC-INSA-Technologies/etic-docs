import { Tag } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it } from 'vitest';

import type { ApercuPhasage as Apercu } from '../../api/types.ts';
import { ApercuPhasage } from './ApercuPhasage.tsx';

const LIVRABLE = {
  nom: 'Rapport',
  fonctionnalites: null,
  utilisation: null,
  ressources: null,
  format: null,
  phase: 1,
};

function rendre(livrables: Apercu['livrables']) {
  const apercu: Apercu = {
    synthese: { description: null, objectifs: null, limites: null },
    phases: [],
    livrables,
    elements_client: [],
    totaux: { prix_total: 0, nb_jeh_total: 0, jeh_par_intervenant: [] },
  };
  const rendu = createRenderer('crm.record.tab');
  rendu.render(
    <ApercuPhasage apercu={apercu} portalId={1} nomsIntervenants={new Map()} />,
  );
  return rendu;
}

const etiquettes = (rendu: ReturnType<typeof rendre>) =>
  rendu.findAll(Tag).map((tag) => tag.text);

describe('ApercuPhasage — phasage sans livrable', () => {
  it('le dit en tête de l’aperçu, sans le bloquer', () => {
    expect(etiquettes(rendre([]))).toContain('Sans livrable client');
  });

  it('ne le dit pas quand le phasage a un livrable', () => {
    expect(etiquettes(rendre([LIVRABLE]))).not.toContain(
      'Sans livrable client',
    );
  });
});
