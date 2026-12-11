import { hubspot, logger } from '@hubspot/ui-extensions';
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
  type MockInstance,
} from 'vitest';

import { BASE_API_CARTE } from '../config.ts';
import {
  contexteCarte,
  erreurApi,
  reponseErreur,
  reponseJson,
} from '../test-utils/fabriques.ts';
import {
  ErreurApi,
  chargerContexte,
  genererDocument,
  lancerAnalyseDocument,
  normaliserErreur,
  refusARevoir,
  refusPourIncoherence,
  refusRepartitionASaisir,
} from './client.ts';
import {
  CODE_ACCOUNT_LINK_REQUIRED,
  CODE_CONFLICT,
  CODE_CONTRACT_TYPE_MISMATCH,
  CODE_INTERNAL_ERROR,
  CODE_REPONSE_ILLISIBLE,
  CODE_STUDY_NUMBER_MISMATCH,
  ECART_REPARTITION_A_SAISIR,
  RAISON_CORRECTION_INCOHERENTE,
  RAISON_ETUDE_INCOHERENTE,
} from './types.ts';

// Hors de HubSpot, `hubspot.fetch` appelle un `self.hsFetch` absent et le `logger` écrit sur la
// console : les deux sont espionnés, à chaque test (`restoreMocks` défait les espions avant le
// suivant).
let fetchSimule: MockInstance<typeof hubspot.fetch>;
let journalWarn: MockInstance<typeof logger.warn>;
let journalError: MockInstance<typeof logger.error>;
/** URLs appelées sans réponse simulée : le client les prendrait pour un service injoignable. */
let fetchNonSimules: string[];

beforeEach(() => {
  fetchNonSimules = [];
  fetchSimule = vi.spyOn(hubspot, 'fetch').mockImplementation(async (url) => {
    fetchNonSimules.push(String(url));
    throw new Error('hubspot.fetch non simulé');
  });
  journalWarn = vi.spyOn(logger, 'warn').mockReturnValue(undefined);
  journalError = vi.spyOn(logger, 'error').mockReturnValue(undefined);
});

afterEach(() => {
  expect(fetchNonSimules).toEqual([]);
});

describe('appel de l’API (AUTH-03)', () => {
  it('passe par hubspot.fetch, paramètres encodés et timeout par défaut', async () => {
    const contexte = contexteCarte();
    fetchSimule.mockResolvedValue(reponseJson(contexte));

    await expect(chargerContexte('12 34')).resolves.toEqual(contexte);

    expect(fetchSimule).toHaveBeenCalledWith(
      `${BASE_API_CARTE}/contexte?hubspot_deal_id=12%2034`,
      { method: 'GET', timeout: 15_000 },
    );
  });

  it('accorde aux générations le timeout long de NFR-10', async () => {
    fetchSimule.mockResolvedValue(reponseJson(contexteCarte()));

    await genererDocument(
      '42',
      {
        type_document_id: 7,
        hubspot_contact_id: null,
        livrable_id: null,
        signataire_contact_id: null,
        document_parent_id: null,
      },
      { confirmation: false, sansPhoto: true },
    );

    expect(fetchSimule).toHaveBeenCalledWith(`${BASE_API_CARTE}/generation`, {
      method: 'POST',
      timeout: 90_000,
      body: {
        hubspot_deal_id: '42',
        type_document_id: 7,
        hubspot_contact_id: null,
        livrable_id: null,
        signataire_contact_id: null,
        document_parent_id: null,
        confirmation: false,
        sans_photo: true,
      },
    });
  });

  it('lance l’analyse d’un document avec le contexte de l’étude et le timeout long', async () => {
    fetchSimule.mockImplementation(async () => reponseJson({}));

    await lancerAnalyseDocument('42', 12, false, 'Phase 3 offerte.');
    await lancerAnalyseDocument('42', 12, true, null);

    expect(fetchSimule).toHaveBeenNthCalledWith(
      1,
      `${BASE_API_CARTE}/phasage/document`,
      {
        method: 'POST',
        timeout: 90_000,
        body: {
          hubspot_deal_id: '42',
          document_id: 12,
          reprise: false,
          contexte: 'Phase 3 offerte.',
        },
      },
    );
    expect(fetchSimule).toHaveBeenNthCalledWith(
      2,
      `${BASE_API_CARTE}/phasage/document`,
      {
        method: 'POST',
        timeout: 90_000,
        body: { hubspot_deal_id: '42', document_id: 12, reprise: true },
      },
    );
  });
});

describe('erreurs de l’API (NFR-06)', () => {
  it('lit l’enveloppe d’erreur du backend, un 4xx journalisé en avertissement', async () => {
    fetchSimule.mockResolvedValue(
      reponseErreur(CODE_ACCOUNT_LINK_REQUIRED, 401, {
        message: 'Compte à lier.',
        details: { url_liage: 'https://members.example/liage' },
      }),
    );

    await expect(chargerContexte('42')).rejects.toMatchObject({
      statut: 401,
      code: CODE_ACCOUNT_LINK_REQUIRED,
      message: 'Compte à lier.',
      details: { url_liage: 'https://members.example/liage' },
    });
    expect(journalWarn).toHaveBeenCalledOnce();
    expect(journalError).not.toHaveBeenCalled();
  });

  it('journalise un 5xx comme une panne', async () => {
    fetchSimule.mockResolvedValue(reponseErreur(CODE_INTERNAL_ERROR, 500));

    await expect(chargerContexte('42')).rejects.toBeInstanceOf(ErreurApi);

    expect(journalError).toHaveBeenCalledOnce();
  });

  it('retombe sur un code local quand le corps d’erreur est illisible', async () => {
    fetchSimule.mockResolvedValue(
      new Response('<html>502 Bad Gateway</html>', { status: 502 }),
    );

    await expect(chargerContexte('42')).rejects.toMatchObject({
      statut: 502,
      code: CODE_REPONSE_ILLISIBLE,
      message: expect.not.stringContaining('Bad Gateway'),
    });
  });

  it('réserve au journal la cause d’un service injoignable', async () => {
    fetchSimule.mockRejectedValue(
      new Error('URL https://docs.etic-insa.com absente de permittedUrls'),
    );

    await expect(chargerContexte('42')).rejects.toMatchObject({
      statut: 0,
      code: CODE_REPONSE_ILLISIBLE,
      message: expect.not.stringContaining('permittedUrls'),
    });
    expect(journalError).toHaveBeenCalledWith(
      expect.stringContaining('permittedUrls'),
    );
  });

  it('refuse un succès dont le corps n’est pas du JSON', async () => {
    fetchSimule.mockResolvedValue(new Response('pas du JSON', { status: 200 }));

    await expect(chargerContexte('42')).rejects.toMatchObject({
      code: CODE_REPONSE_ILLISIBLE,
    });
  });
});

describe('chronométrage des appels', () => {
  const releve = (seuil: number) => ({
    etapes: { signature: 1.2, coherence: 40 },
    total_ms: 50,
    requete: 'req-1',
    seuil_lent_ms: seuil,
  });

  it('journalise chaque appel quand le serveur abaisse le seuil, relevé retiré du corps', async () => {
    const journalInfo = vi.spyOn(logger, 'info').mockReturnValue(undefined);
    const contexte = contexteCarte();
    fetchSimule.mockResolvedValue(
      reponseJson({ ...contexte, chronometrage: releve(0) }),
    );

    await expect(chargerContexte('42')).resolves.toEqual(contexte);

    expect(journalInfo).toHaveBeenCalledOnce();
    const message = String(journalInfo.mock.calls[0]?.[0]);
    expect(message).toContain('GET /contexte : ');
    expect(message).toContain('serveur 50 ms (signature 1.2, coherence 40)');
    expect(message).toContain('requete req-1');
    expect(journalWarn).not.toHaveBeenCalled();
  });

  it('se tait sous le seuil de production', async () => {
    const journalInfo = vi.spyOn(logger, 'info').mockReturnValue(undefined);
    fetchSimule.mockResolvedValue(
      reponseJson({ ...contexteCarte(), chronometrage: releve(1500) }),
    );

    await chargerContexte('42');

    expect(journalInfo).not.toHaveBeenCalled();
    expect(journalWarn).not.toHaveBeenCalled();
  });

  it('mesure aussi un refus, avec le relevé joint à l’enveloppe d’erreur', async () => {
    const journalInfo = vi.spyOn(logger, 'info').mockReturnValue(undefined);
    fetchSimule.mockResolvedValue(
      reponseJson(
        {
          error: { code: CODE_CONFLICT, message: 'Conflit.', details: null },
          chronometrage: releve(0),
        },
        409,
      ),
    );

    await expect(chargerContexte('42')).rejects.toMatchObject({
      statut: 409,
      code: CODE_CONFLICT,
    });

    expect(String(journalInfo.mock.calls[0]?.[0])).toContain('statut 409');
  });

  it('donne la durée d’un appel injoignable', async () => {
    fetchSimule.mockRejectedValue(new Error('timeout'));

    await expect(chargerContexte('42')).rejects.toBeInstanceOf(ErreurApi);

    expect(journalError).toHaveBeenCalledWith(
      expect.stringMatching(/injoignable apres \d+ ms : timeout/),
    );
  });
});

describe('normaliserErreur', () => {
  it('garde une ErreurApi telle quelle', () => {
    const erreur = erreurApi(CODE_CONFLICT);

    expect(normaliserErreur(erreur)).toBe(erreur);
  });

  it('masque une exception de la carte derrière un code local', () => {
    const erreur = normaliserErreur(new TypeError('x is undefined'));

    expect(erreur.code).toBe(CODE_REPONSE_ILLISIBLE);
    expect(erreur.message).not.toContain('undefined');
    expect(journalError).toHaveBeenCalledOnce();
  });
});

describe('refusPourIncoherence (MET-10, MET-15)', () => {
  it.each([
    ['transaction renommée', erreurApi(CODE_STUDY_NUMBER_MISMATCH)],
    ['type de contrat contradictoire', erreurApi(CODE_CONTRACT_TYPE_MISMATCH)],
    [
      'action refusée sur une étude incohérente',
      erreurApi(CODE_CONFLICT, {
        statut: 409,
        details: { raison: RAISON_ETUDE_INCOHERENTE },
      }),
    ],
  ])('vrai pour un refus de type %s', (_cas, erreur) => {
    expect(refusPourIncoherence(erreur)).toBe(true);
  });

  it('faux pour un autre conflit', () => {
    expect(
      refusPourIncoherence(
        erreurApi(CODE_CONFLICT, { details: { raison: 'analyse_en_cours' } }),
      ),
    ).toBe(false);
  });
});

describe('refusRepartitionASaisir (GEN-17)', () => {
  const omission = {
    raison: RAISON_CORRECTION_INCOHERENTE,
    ecarts: [ECART_REPARTITION_A_SAISIR],
  };

  it('vrai pour une correction qui omet un intervenant ajouté dans HubSpot', () => {
    expect(
      refusRepartitionASaisir(
        erreurApi(CODE_CONFLICT, { statut: 409, details: omission }),
      ),
    ).toBe(true);
  });

  it.each([
    ['une étude incohérente', { raison: RAISON_ETUDE_INCOHERENTE }],
    [
      'un autre écart',
      { raison: RAISON_CORRECTION_INCOHERENTE, ecarts: ['x'] },
    ],
    ['un refus sans écart', { raison: RAISON_CORRECTION_INCOHERENTE }],
  ])('faux pour %s', (_cas, details) => {
    expect(refusRepartitionASaisir(erreurApi(CODE_CONFLICT, { details }))).toBe(
      false,
    );
  });

  it('ne rend pas l’aperçu périmé pour la génération', () => {
    expect(refusARevoir(erreurApi(CODE_CONFLICT, { details: omission }))).toBe(
      false,
    );
  });
});
