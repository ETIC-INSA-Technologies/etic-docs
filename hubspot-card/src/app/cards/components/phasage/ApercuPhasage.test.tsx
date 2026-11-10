import { Alert, Tag } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it } from 'vitest';

import type {
  ApercuPhasage as Apercu,
  PrixJehDefaut,
} from '../../api/types.ts';
import { ApercuPhasage } from './ApercuPhasage.tsx';

const LIVRABLE = {
  nom: 'Rapport',
  fonctionnalites: null,
  utilisation: null,
  ressources: null,
  format: null,
  phase: 1,
};

function rendre(
  livrables: Apercu['livrables'],
  prixJehDefaut: PrixJehDefaut | null = null,
) {
  const apercu: Apercu = {
    synthese: { description: null, objectifs: null, limites: null },
    phases: [],
    livrables,
    elements_client: [],
    totaux: { prix_total: 0, nb_jeh_total: 0, jeh_par_intervenant: [] },
    type_client: null,
  };
  const rendu = createRenderer('crm.record.tab');
  rendu.render(
    <ApercuPhasage
      apercu={apercu}
      prixJehDefaut={prixJehDefaut}
      portalId={1}
      nomsIntervenants={new Map()}
    />,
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

describe('ApercuPhasage — prix du JEH par défaut (PHA-04)', () => {
  const MESSAGE =
    'Prix du JEH par défaut (450,00 €) appliqué aux phases 2 et 3, dont le phasage ne donne pas le prix.';

  it('dit le message du serveur en tête de l’aperçu', () => {
    const rendu = rendre([LIVRABLE], {
      prix_jeh: 450,
      phases: [2, 3],
      message: MESSAGE,
    });

    const avis = rendu.find(Alert);
    expect(avis.props.title).toBe('Prix du JEH par défaut');
    expect(avis.text).toBe(MESSAGE);
  });

  it('ne dit rien quand toutes les phases ont leur prix', () => {
    expect(rendre([LIVRABLE]).maybeFind(Alert)).toBeNull();
  });
});
