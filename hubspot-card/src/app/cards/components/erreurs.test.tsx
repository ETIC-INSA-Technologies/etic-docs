import { Alert, Button, ErrorState, Text } from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { describe, expect, it, vi } from 'vitest';

import {
  CODE_CONFLICT,
  CODE_EXTERNAL_SERVICE_UNAVAILABLE,
  CODE_FORBIDDEN,
  CODE_INTERNAL_ERROR,
  CODE_INVALID_DEAL_NAME,
  CODE_INVALID_REQUEST,
  CODE_REPONSE_ILLISIBLE,
} from '../api/types.ts';
import { CONTACT_SUPPORT } from '../config.ts';
import { erreurApi } from '../test-utils/fabriques.ts';
import type { ErreurApi } from '../api/client.ts';
import { AlerteErreur, EtatErreurCarte } from './erreurs.tsx';

function rendreEtat(erreur: ErreurApi, onReessayer = vi.fn()) {
  const rendu = createRenderer('crm.record.sidebar');
  rendu.render(<EtatErreurCarte erreur={erreur} onReessayer={onReessayer} />);
  return {
    titre: rendu.find(ErrorState).props.title,
    message: rendu.find(Text).text,
    reessayer: rendu.maybeFind(Button),
  };
}

describe('EtatErreurCarte (NFR-06)', () => {
  it('reprend le message rédigé par le serveur pour un refus métier', () => {
    const etat = rendreEtat(
      erreurApi(CODE_INVALID_DEAL_NAME, {
        message: 'Le nom doit commencer par le numéro de l’étude.',
      }),
    );

    expect(etat.titre).toBe('Nom de transaction non conforme');
    expect(etat.message).toBe(
      'Le nom doit commencer par le numéro de l’étude.',
    );
  });

  it('a un repli rédigé quand le serveur n’envoie pas de message', () => {
    const etat = rendreEtat(erreurApi(CODE_INVALID_DEAL_NAME));

    expect(etat.message).toContain('Corrigez-le dans HubSpot');
  });

  it('nomme le service externe indisponible tel que le serveur le libelle', () => {
    const etat = rendreEtat(
      erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE, {
        statut: 503,
        details: { service: 'google_drive', service_libelle: 'Google Drive' },
      }),
    );

    expect(etat.message).toMatch(/^Google Drive ne répond pas\./);
    expect(etat.message).not.toContain('google_drive');
  });

  it('renvoie au support un refus sans écran dédié', () => {
    const etat = rendreEtat(
      erreurApi(CODE_INVALID_REQUEST, { message: 'Requête refusée.' }),
    );

    expect(etat.message).toBe(
      `Requête refusée. Si le problème persiste après rechargement, écrivez à ${CONTACT_SUPPORT}.`,
    );
  });

  it('ne renvoie pas au support un refus métier attendu', () => {
    const etat = rendreEtat(
      erreurApi(CODE_CONFLICT, { message: 'L’analyse n’est pas prête.' }),
    );

    expect(etat.message).toBe('L’analyse n’est pas prête.');
  });

  it.each([
    ['un code inconnu de la carte', 'code_venu_du_futur'],
    ['une réponse illisible', CODE_REPONSE_ILLISIBLE],
  ])('n’affiche jamais le message technique pour %s', (_cas, code) => {
    const etat = rendreEtat(
      erreurApi(code, { message: 'TypeError: x is undefined' }),
    );

    expect(etat.titre).toBe('ETIC Docs indisponible');
    expect(etat.message).not.toContain('TypeError');
  });

  it('propose de réessayer après une panne', () => {
    const onReessayer = vi.fn();
    const etat = rendreEtat(erreurApi(CODE_INTERNAL_ERROR), onReessayer);

    etat.reessayer?.trigger('onClick');

    expect(onReessayer).toHaveBeenCalledOnce();
  });

  it('ne propose pas de réessayer un refus de droits', () => {
    const etat = rendreEtat(erreurApi(CODE_FORBIDDEN, { statut: 403 }));

    expect(etat.titre).toBe('Accès refusé');
    expect(etat.reessayer).toBeNull();
  });
});

describe('AlerteErreur', () => {
  it.each([
    [CODE_INTERNAL_ERROR, 'error'],
    [CODE_INVALID_DEAL_NAME, 'warning'],
  ])('affiche %s en %s', (code, variante) => {
    const { render, find } = createRenderer('crm.record.sidebar');
    render(<AlerteErreur erreur={erreurApi(code)} />);

    expect(find(Alert).props.variant).toBe(variante);
  });
});
