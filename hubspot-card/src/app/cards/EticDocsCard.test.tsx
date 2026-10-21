import {
  Alert,
  Button,
  ErrorState,
  Link,
  LoadingButton,
  LoadingSpinner,
  Text,
} from '@hubspot/ui-extensions';
import { createRenderer } from '@hubspot/ui-extensions/testing';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  chargerContexte,
  chargerPhasage,
  creerEtude,
  resynchroniser,
} from './api/client.ts';
import {
  ACTION_APERCU,
  CODE_ACCOUNT_LINK_REQUIRED,
  CODE_EXTERNAL_SERVICE_UNAVAILABLE,
  CODE_FORBIDDEN,
} from './api/types.ts';
import { CarteEticDocs } from './EticDocsCard.tsx';
import {
  contexteCarte,
  contexteSansEtude,
  erreurApi,
  etatPhasageVide,
} from './test-utils/fabriques.ts';

// Les hooks tournent pour de vrai ; seul le client réseau est simulé.
vi.mock('./api/client.ts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./api/client.ts')>()),
  chargerContexte: vi.fn(),
  chargerPhasage: vi.fn(),
  creerEtude: vi.fn(),
  resynchroniser: vi.fn(),
}));

const CREER = 'Créer l’étude';
const RAFRAICHIR = 'Rafraîchir la synchro';
const TITRE_ETUDE = `Étude ${contexteCarte().etude?.numero}`;

beforeEach(() => {
  vi.mocked(chargerPhasage).mockResolvedValue(etatPhasageVide());
});

let transactions = 0;

function rendreCarte() {
  const rendu = createRenderer('crm.record.sidebar');
  // Une transaction par rendu : le SDK ne démonte jamais un renderer, et l'appel tardif d'une
  // carte d'un test précédent ne doit pas compter pour celle-ci (`appelsPour`).
  transactions += 1;
  rendu.mocks.context.crm.objectId = transactions;
  rendu.render(
    <CarteEticDocs
      context={rendu.mocks.context}
      actions={rendu.mocks.actions}
    />,
  );
  return rendu;
}

type Rendu = ReturnType<typeof rendreCarte>;

/** La transaction affichée, telle que la carte la lit dans le contexte simulé. */
function transactionDe(rendu: Rendu): string {
  return String(rendu.mocks.context.crm.objectId);
}

/** Nombre d'appels d'une fonction simulée du client pour la transaction de `rendu`. */
function appelsPour(
  simulee: typeof chargerContexte | typeof chargerPhasage,
  rendu: Rendu,
): number {
  return vi
    .mocked(simulee)
    .mock.calls.filter(([transaction]) => transaction === transactionDe(rendu))
    .length;
}

/** Prédicat de recherche : l'élément dont le texte est exactement `texte`. */
function avecTexte(texte: string) {
  return (noeud: { text: string | null }) => noeud.text === texte;
}

/** L'en-tête de l'étude ; lève tant qu'il n'est pas rendu (`find`). */
function enTeteEtude(rendu: Rendu) {
  return rendu.find(Text, avecTexte(TITRE_ETUDE));
}

/*
 * `rendu.waitFor` attend un rendu : le SDK ne revérifie qu'à chaque changement de l'arbre.
 * Un appel simulé s'attend par `vi.waitFor`, revérifié à intervalle.
 */
describe('aiguillage d’états de la carte (NFR-06)', () => {
  it('affiche un indicateur tant que le contexte n’est pas arrivé', async () => {
    // Une réponse qui n'arrive jamais.
    vi.mocked(chargerContexte).mockReturnValue(new Promise(() => undefined));

    const rendu = rendreCarte();

    rendu.find(LoadingSpinner);
    await vi.waitFor(() =>
      expect(chargerContexte).toHaveBeenCalledWith(transactionDe(rendu)),
    );
  });

  it('propose le liage quand aucun compte n’est associé (AUTH-05)', async () => {
    vi.mocked(chargerContexte).mockRejectedValue(
      erreurApi(CODE_ACCOUNT_LINK_REQUIRED, {
        statut: 401,
        details: { url_liage: 'https://members.example/liage?jeton=x' },
      }),
    );

    const rendu = rendreCarte();
    await rendu.waitFor(() => rendu.find(Link));

    expect(rendu.find(Link).props.href).toMatchObject({
      url: 'https://members.example/liage?jeton=x',
    });
    // Le liage déclaré, c'est le backend qui dit s'il a pris : la carte relit son contexte.
    rendu.find(Button, avecTexte('J’ai lié mon compte')).trigger('onClick');
    await vi.waitFor(() => expect(appelsPour(chargerContexte, rendu)).toBe(2));
  });

  it('bloque sur une erreur sans rien afficher d’autre', async () => {
    vi.mocked(chargerContexte).mockRejectedValue(
      erreurApi(CODE_FORBIDDEN, { statut: 403 }),
    );

    const rendu = rendreCarte();
    await rendu.waitFor(() => rendu.find(ErrorState));

    expect(rendu.find(ErrorState).props.title).toBe('Accès refusé');
    expect(rendu.maybeFind(Text, avecTexte(TITRE_ETUDE))).toBeNull();
    expect(rendu.maybeFind(LoadingButton)).toBeNull();
    expect(appelsPour(chargerPhasage, rendu)).toBe(0);
  });

  it('offre la création de l’étude à un gestionnaire (HUB-06)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteSansEtude());
    vi.mocked(creerEtude).mockResolvedValue(contexteCarte());

    const rendu = rendreCarte();
    await rendu.waitFor(() => rendu.find(LoadingButton, avecTexte(CREER)));
    expect(appelsPour(chargerPhasage, rendu)).toBe(0);

    rendu.find(LoadingButton, avecTexte(CREER)).trigger('onClick');

    expect(creerEtude).toHaveBeenCalledWith(transactionDe(rendu));
    // Le contexte rendu par la création est appliqué tel quel, sans relecture.
    await rendu.waitFor(() => enTeteEtude(rendu));
  });

  it('ne propose pas la création à un compte en lecture seule', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteSansEtude({ permissions: ['eticdocs.read'] }),
    );

    const rendu = rendreCarte();
    await rendu.waitFor(() =>
      rendu.find(
        Text,
        (noeud) => noeud.text?.includes('réservée aux gestionnaires') ?? false,
      ),
    );

    expect(rendu.maybeFind(LoadingButton)).toBeNull();
  });

  it('affiche l’étude et lance l’analyse du phasage (HUB-07)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());

    const rendu = rendreCarte();
    await rendu.waitFor(() => enTeteEtude(rendu));

    rendu.find(LoadingButton, avecTexte(RAFRAICHIR));
    await vi.waitFor(() =>
      expect(chargerPhasage).toHaveBeenCalledWith(transactionDe(rendu)),
    );
  });

  it('retire les écritures tant qu’une incohérence est ouverte (§5.1.1)', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(
      contexteCarte({
        incoherences: [
          {
            id: 1,
            nature_libelle: 'Transaction renommée',
            comparaison: [],
            message: 'Corrigez le nom de la transaction dans HubSpot.',
            actions_fermees: [ACTION_APERCU],
          },
        ],
      }),
    );

    const rendu = rendreCarte();
    await rendu.waitFor(() =>
      rendu.find(Alert, { title: 'Transaction renommée' }),
    );

    expect(rendu.maybeFind(LoadingButton, avecTexte(RAFRAICHIR))).toBeNull();
  });

  it('signale l’échec d’une resynchronisation sans effacer l’étude', async () => {
    vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());
    vi.mocked(resynchroniser).mockRejectedValue(
      erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE, {
        statut: 503,
        details: { service_libelle: 'HubSpot' },
      }),
    );

    const rendu = rendreCarte();
    await rendu.waitFor(() => rendu.find(LoadingButton, avecTexte(RAFRAICHIR)));
    rendu.find(LoadingButton, avecTexte(RAFRAICHIR)).trigger('onClick');

    await rendu.waitFor(() =>
      rendu.find(Alert, { title: 'Service externe indisponible' }),
    );
    enTeteEtude(rendu);
  });
});
