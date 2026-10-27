import { Text } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import { valeurEtude } from '../test-utils/fabriques.ts';
import { FournisseurEtude, useEtude } from './ContexteEtude.tsx';

function Lecteur() {
  const { hubspotDealId, portalId } = useEtude();
  return <Text>{`${hubspotDealId} sur ${portalId}`}</Text>;
}

describe('ContexteEtude', () => {
  it('sert la valeur du fournisseur à ses descendants', () => {
    const rendu = createRenderer('crm.record.tab');
    rendu.render(
      <FournisseurEtude valeur={valeurEtude({ hubspotDealId: '42' })}>
        <Lecteur />
      </FournisseurEtude>,
    );

    expect(rendu.find(Text).text).toBe('42 sur 8632125');
  });

  it('lève hors d’un fournisseur : aucune transaction à désigner', () => {
    // React journalise l'erreur de rendu avant de la relancer.
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const rendu = createRenderer('crm.record.sidebar');

    expect(() => rendu.render(<Lecteur />)).toThrow(/FournisseurEtude/);
  });
});
