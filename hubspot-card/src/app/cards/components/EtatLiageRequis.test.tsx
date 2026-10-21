import { Button, Link } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import { EtatLiageRequis } from './EtatLiageRequis.tsx';

function rendre(urlLiage: string | null, onRetourLiage = vi.fn()) {
  const rendu = createRenderer('crm.record.sidebar');
  rendu.render(
    <EtatLiageRequis urlLiage={urlLiage} onRetourLiage={onRetourLiage} />,
  );
  return rendu;
}

describe('EtatLiageRequis (AUTH-05)', () => {
  it('ouvre le lien de liage dans un onglet', () => {
    const rendu = rendre('https://members.example/liage?jeton=x');

    expect(rendu.find(Link).props.href).toEqual({
      url: 'https://members.example/liage?jeton=x',
      external: true,
    });
  });

  it('n’offre aucun lien mort quand le backend n’en a pas joint', () => {
    expect(rendre(null).maybeFind(Link)).toBeNull();
  });

  it('signale le retour du SSO', () => {
    const onRetourLiage = vi.fn();

    rendre(null, onRetourLiage).find(Button).trigger('onClick');

    expect(onRetourLiage).toHaveBeenCalledOnce();
  });
});
