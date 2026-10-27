/**
 * `useContexteCarte` — une réponse périmée n'écrase jamais le contexte affiché : ni la relecture
 * devancée par une écriture ou un rechargement, ni une réponse arrivée après un changement de
 * transaction.
 */

import { Text } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { chargerContexte } from '../api/client.ts';
import type { ContexteCarte } from '../api/types.ts';
import { contexteCarte } from '../test-utils/fabriques.ts';
import {
  useContexteCarte,
  type EtatContexteCarte,
} from './useContexteCarte.ts';

vi.mock('../api/client.ts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api/client.ts')>()),
  chargerContexte: vi.fn(),
}));

/**
 * Rend le hook pour `transaction`, en expose le dernier état, et change de transaction **dans le
 * même composant** : un second `render` monterait un second arbre, que le SDK ne démonte pas.
 */
function rendreHook(transaction: string) {
  let dernier: EtatContexteCarte | null = null;
  let changer: ((suivante: string) => void) | null = null;
  function Harnais() {
    const [hubspotDealId, setHubspotDealId] = useState(transaction);
    changer = setHubspotDealId;
    dernier = useContexteCarte(hubspotDealId);
    return <Text>harnais</Text>;
  }
  createRenderer('crm.record.tab').render(<Harnais />);
  return {
    etat: () => {
      if (dernier === null) throw new Error('hook non rendu');
      return dernier;
    },
    changerDeTransaction: (suivante: string) => {
      changer?.(suivante);
    },
  };
}

const etude = (numero: string) => contexteCarte({ etude: { numero } });
const numero = (etat: EtatContexteCarte) => etat.contexte?.etude?.numero;

/** Laisse aboutir les réponses déjà servies, et leurs suites. */
const laisserRepondre = () =>
  new Promise((resoudre) => {
    setTimeout(resoudre, 0);
  });

describe('relecture du contexte', () => {
  it('ne remplace pas le contexte rendu par une écriture faite pendant la relecture', async () => {
    const relecture = Promise.withResolvers<ContexteCarte>();
    vi.mocked(chargerContexte)
      .mockResolvedValueOnce(etude('0001'))
      .mockReturnValueOnce(relecture.promise);
    const { etat } = rendreHook('A');
    await vi.waitFor(() => expect(numero(etat())).toBe('0001'));

    etat().rafraichirContexte();
    etat().appliquerContexte(etude('0002'));
    await vi.waitFor(() => expect(numero(etat())).toBe('0002'));
    relecture.resolve(etude('0003'));
    await laisserRepondre();

    expect(numero(etat())).toBe('0002');
  });

  it('ne remplace pas le contexte rechargé pendant la relecture', async () => {
    const relecture = Promise.withResolvers<ContexteCarte>();
    vi.mocked(chargerContexte)
      .mockResolvedValueOnce(etude('0001'))
      .mockReturnValueOnce(relecture.promise)
      .mockResolvedValueOnce(etude('0004'));
    const { etat } = rendreHook('A');
    await vi.waitFor(() => expect(numero(etat())).toBe('0001'));

    etat().rafraichirContexte();
    etat().recharger();
    await vi.waitFor(() => expect(numero(etat())).toBe('0004'));
    relecture.resolve(etude('0003'));
    await laisserRepondre();

    expect(numero(etat())).toBe('0004');
  });
});

describe('changement de transaction', () => {
  it('ignore ce qui répond pour la transaction précédente', async () => {
    const relecture = Promise.withResolvers<ContexteCarte>();
    vi.mocked(chargerContexte).mockImplementation((transaction) =>
      Promise.resolve(etude(transaction === 'A' ? '0001' : '0005')),
    );
    const { etat, changerDeTransaction } = rendreHook('A');
    await vi.waitFor(() => expect(numero(etat())).toBe('0001'));
    vi.mocked(chargerContexte).mockReturnValueOnce(relecture.promise);
    etat().rafraichirContexte();
    const { appliquerContexte } = etat();

    changerDeTransaction('B');
    await vi.waitFor(() => expect(numero(etat())).toBe('0005'));
    // Une écriture, puis une relecture, menées sur A répondent après le changement.
    appliquerContexte(etude('0006'));
    relecture.resolve(etude('0007'));
    await laisserRepondre();

    expect(numero(etat())).toBe('0005');
  });
});
