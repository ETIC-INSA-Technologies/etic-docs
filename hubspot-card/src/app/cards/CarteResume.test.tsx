import {
  Button,
  ErrorState,
  Link,
  LoadingButton,
  LoadingSpinner,
  StatusTag,
  Text,
} from '@hubspot/ui-extensions';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  chargerContexte,
  chargerPhasage,
  chargerResume,
} from './api/client.ts';
import {
  CODE_ACCOUNT_LINK_REQUIRED,
  CODE_EXTERNAL_SERVICE_UNAVAILABLE,
} from './api/types.ts';
import { CarteResume } from './CarteResume.tsx';
import {
  contexteCarte,
  documentResume,
  erreurApi,
  etatPhasageVide,
  resumeCarte,
} from './test-utils/fabriques.ts';
import {
  appelsPour,
  avecTexte,
  rendreCarte,
  transactionDe,
  type RenduCarte,
} from './test-utils/rendu.tsx';

// Le hook de lecture tourne pour de vrai ; seul le client réseau est simulé. `chargerContexte`
// et `chargerPhasage` le sont aussi, pour prouver que cette carte ne les appelle jamais.
vi.mock('./api/client.ts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api/client.ts')>()),
  chargerResume: vi.fn(),
  chargerContexte: vi.fn(),
  chargerPhasage: vi.fn(),
}));

const SANS_ETUDE =
  'Aucune étude ETIC Docs n’est rattachée à cette transaction.';
const SANS_DOCUMENT = 'Aucun document pour cette étude.';

beforeEach(() => {
  vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
  vi.mocked(chargerPhasage).mockResolvedValue(etatPhasageVide());
});

function rendre() {
  return rendreCarte(CarteResume, 'crm.record.sidebar');
}

/** Aucune lecture de la carte d'étude : ni contexte (et ses appels HubSpot), ni phasage. */
function attendreSeulementLeResume(rendu: RenduCarte) {
  expect(appelsPour(chargerResume, rendu)).toBe(1);
  expect(appelsPour(chargerContexte, rendu)).toBe(0);
  expect(appelsPour(chargerPhasage, rendu)).toBe(0);
}

describe('carte de la barre latérale : aperçu des documents', () => {
  it('affiche un indicateur tant que l’aperçu n’est pas arrivé', async () => {
    vi.mocked(chargerResume).mockReturnValue(new Promise(() => undefined));

    const rendu = rendre();

    rendu.find(LoadingSpinner);
    await vi.waitFor(() =>
      expect(chargerResume).toHaveBeenCalledWith(transactionDe(rendu)),
    );
  });

  it('propose le liage du compte ETIC Members (AUTH-05)', async () => {
    vi.mocked(chargerResume).mockRejectedValue(
      erreurApi(CODE_ACCOUNT_LINK_REQUIRED, {
        statut: 401,
        details: { url_liage: 'https://members.example/liage?jeton=x' },
      }),
    );

    const rendu = rendre();
    await rendu.waitFor(() => rendu.find(Link));

    expect(rendu.find(ErrorState).props.title).toBe(
      'Liez votre compte ETIC Members',
    );
    expect(rendu.find(Link).props.href).toMatchObject({
      url: 'https://members.example/liage?jeton=x',
    });
    rendu.find(Button, avecTexte('J’ai lié mon compte')).trigger('onClick');
    await vi.waitFor(() => expect(appelsPour(chargerResume, rendu)).toBe(2));
  });

  it('bloque sur une erreur, que « Réessayer » relit', async () => {
    vi.mocked(chargerResume).mockRejectedValue(
      erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE, {
        statut: 503,
        details: { service_libelle: 'HubSpot' },
      }),
    );

    const rendu = rendre();
    await rendu.waitFor(() => rendu.find(ErrorState));

    expect(rendu.maybeFind(Text, avecTexte(SANS_ETUDE))).toBeNull();
    rendu.find(Button, avecTexte('Réessayer')).trigger('onClick');
    await vi.waitFor(() => expect(appelsPour(chargerResume, rendu)).toBe(2));
  });

  it('dit qu’aucune étude n’est rattachée, sans proposer de la créer', async () => {
    vi.mocked(chargerResume).mockResolvedValue(resumeCarte({ etude: null }));

    const rendu = rendre();
    await rendu.waitFor(() => rendu.find(Text, avecTexte(SANS_ETUDE)));

    expect(rendu.maybeFind(Button)).toBeNull();
    expect(rendu.maybeFind(LoadingButton)).toBeNull();
    attendreSeulementLeResume(rendu);
  });

  it('dit qu’une étude n’a encore aucun document', async () => {
    vi.mocked(chargerResume).mockResolvedValue(resumeCarte());

    const rendu = rendre();
    await rendu.waitFor(() => rendu.find(Text, avecTexte(SANS_DOCUMENT)));

    rendu.find(Text, avecTexte('Étude 3732'));
    expect(rendu.maybeFind(Link, avecTexte('Phasage technique'))).toBeNull();
  });

  it('ouvre le PDF du phasage technique sur le Drive', async () => {
    vi.mocked(chargerResume).mockResolvedValue(
      resumeCarte({ lien_phasage: 'https://drive.example/3732_phasage' }),
    );

    const rendu = rendre();
    await rendu.waitFor(() => rendu.find(Link, avecTexte('Phasage technique')));

    expect(rendu.find(Link, avecTexte('Phasage technique')).props.href).toEqual(
      { url: 'https://drive.example/3732_phasage', external: true },
    );
  });

  it('liste les documents, avenants sous leur origine, sans aucune action', async () => {
    vi.mocked(chargerResume).mockResolvedValue(
      resumeCarte({
        documents: [
          documentResume({
            id: 3,
            designation: 'RM2',
            lien_drive: 'https://drive.example/3732_RM2',
          }),
          documentResume({
            id: 2,
            designation: 'CE AV1',
            document_parent_id: 1,
            rang_avenant: 1,
            lien_drive: 'https://drive.example/3732_CE_AV1',
          }),
          documentResume({
            id: 1,
            statut: 'signe',
            statut_libelle: 'Signé',
            lien_pdf: 'https://drive.example/3732_CE.pdf',
          }),
        ],
      }),
    );

    const rendu = rendre();
    await rendu.waitFor(() => rendu.find(Link, avecTexte('RM2')));

    rendu.find(Text, avecTexte('Étude 3732'));
    // Plus récent d'abord, tel que servi ; l'avenant sous son document d'origine. Chacun est
    // désigné comme servi et ouvre son fichier sur le Drive.
    expect(
      rendu
        .findAll(Link)
        .map((lien) => lien.text)
        .filter((texte) => texte !== 'Ouvrir le PDF'),
    ).toEqual(['RM2', 'CE', 'CE AV1']);
    expect(rendu.find(Link, avecTexte('CE AV1')).props.href).toMatchObject({
      url: 'https://drive.example/3732_CE_AV1',
    });
    expect(rendu.findAll(StatusTag).map((etiquette) => etiquette.text)).toEqual(
      ['Brouillon', 'Signé', 'Brouillon'],
    );
    // Le PDF d'un document exporté s'ouvre ; aucun export n'est proposé pour les autres.
    expect(rendu.findAll(Link, avecTexte('Ouvrir le PDF'))).toHaveLength(1);
    expect(
      rendu.find(Link, avecTexte('Ouvrir le PDF')).props.href,
    ).toMatchObject({ url: 'https://drive.example/3732_CE.pdf' });
    // L'aperçu ne porte pas les droits du compte : aucune écriture, même pour un `write`.
    expect(rendu.maybeFind(Button)).toBeNull();
    expect(rendu.maybeFind(LoadingButton)).toBeNull();
    attendreSeulementLeResume(rendu);
  });

  it("dit qui a ajouté un document, rien quand son nom n'est pas connu", async () => {
    vi.mocked(chargerResume).mockResolvedValue(
      resumeCarte({
        documents: [
          documentResume({
            id: 2,
            designation: 'RM2',
            cree_par_nom: 'Ada Lovelace',
          }),
          documentResume({ id: 1, cree_par_nom: null }),
        ],
      }),
    );

    const rendu = rendre();
    await rendu.waitFor(() => rendu.find(Link, avecTexte('RM2')));

    expect(
      rendu
        .findAll(Text)
        .map((texte) => texte.text)
        .filter((texte) => texte?.startsWith('Ajouté par')),
    ).toEqual(['Ajouté par Ada Lovelace']);
  });
});
