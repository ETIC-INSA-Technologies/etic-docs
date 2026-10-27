import {
  Button,
  ErrorState,
  Link,
  LoadingSpinner,
  Text,
} from '@hubspot/ui-extensions';
import { describe, expect, it, vi } from 'vitest';

import { chargerContexte } from '../api/client.ts';
import {
  CODE_ACCOUNT_LINK_REQUIRED,
  CODE_EXTERNAL_SERVICE_UNAVAILABLE,
} from '../api/types.ts';
import type { EmplacementCarte, ProprietesExtension } from '../extension.ts';
import { useContexteCarte } from '../hooks/useContexteCarte.ts';
import {
  contexteCarte,
  contexteSansEtude,
  erreurApi,
} from '../test-utils/fabriques.ts';
import {
  appelsPour,
  avecTexte,
  rendreCarte,
  transactionDe,
} from '../test-utils/rendu.tsx';
import { AiguillageCarte } from './AiguillageCarte.tsx';

// Le hook de lecture tourne pour de vrai ; seul le client réseau est simulé.
vi.mock('../api/client.ts', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../api/client.ts')>()),
  chargerContexte: vi.fn(),
}));

const SANS_ETUDE = 'Sans étude';
const TITRE_ETUDE = `Étude ${contexteCarte().etude?.numero}`;

/** La plus petite carte qui monte la lecture et l'aiguillage, comme le feront les deux cartes. */
function CarteEssai({ context }: ProprietesExtension) {
  const etat = useContexteCarte(String(context.crm.objectId));
  return (
    <AiguillageCarte etat={etat} sansEtude={<Text>{SANS_ETUDE}</Text>}>
      {(contexte) => <Text>{`Étude ${contexte.etude.numero}`}</Text>}
    </AiguillageCarte>
  );
}

describe.each<EmplacementCarte>(['crm.record.sidebar', 'crm.record.tab'])(
  'aiguillage d’états en %s (NFR-06)',
  (emplacement) => {
    it('affiche un indicateur tant que le contexte n’est pas arrivé', async () => {
      vi.mocked(chargerContexte).mockReturnValue(new Promise(() => undefined));

      const rendu = rendreCarte(CarteEssai, emplacement);

      rendu.find(LoadingSpinner);
      await vi.waitFor(() =>
        expect(chargerContexte).toHaveBeenCalledWith(transactionDe(rendu)),
      );
    });

    it('propose le liage avant toute autre erreur (AUTH-05)', async () => {
      vi.mocked(chargerContexte).mockRejectedValue(
        erreurApi(CODE_ACCOUNT_LINK_REQUIRED, {
          statut: 401,
          details: { url_liage: 'https://members.example/liage?jeton=x' },
        }),
      );

      const rendu = rendreCarte(CarteEssai, emplacement);
      await rendu.waitFor(() => rendu.find(Link));

      // L'écran de liage, pas celui d'une panne.
      expect(rendu.find(ErrorState).props.title).toBe(
        'Liez votre compte ETIC Members',
      );
      rendu.find(Button, avecTexte('J’ai lié mon compte')).trigger('onClick');
      await vi.waitFor(() =>
        expect(appelsPour(chargerContexte, rendu)).toBe(2),
      );
    });

    it('bloque sur une erreur, que « Réessayer » recharge', async () => {
      vi.mocked(chargerContexte).mockRejectedValue(
        erreurApi(CODE_EXTERNAL_SERVICE_UNAVAILABLE, {
          statut: 503,
          details: { service_libelle: 'HubSpot' },
        }),
      );

      const rendu = rendreCarte(CarteEssai, emplacement);
      await rendu.waitFor(() => rendu.find(ErrorState));

      expect(rendu.maybeFind(Text, avecTexte(SANS_ETUDE))).toBeNull();
      expect(rendu.maybeFind(Text, avecTexte(TITRE_ETUDE))).toBeNull();
      rendu.find(Button, avecTexte('Réessayer')).trigger('onClick');
      await vi.waitFor(() =>
        expect(appelsPour(chargerContexte, rendu)).toBe(2),
      );
    });

    it('rend l’état sans étude de la carte (HUB-06)', async () => {
      vi.mocked(chargerContexte).mockResolvedValue(contexteSansEtude());

      const rendu = rendreCarte(CarteEssai, emplacement);

      await rendu.waitFor(() => rendu.find(Text, avecTexte(SANS_ETUDE)));
      expect(rendu.maybeFind(Text, avecTexte(TITRE_ETUDE))).toBeNull();
    });

    it('rend l’étude par le rendu-enfant', async () => {
      vi.mocked(chargerContexte).mockResolvedValue(contexteCarte());

      const rendu = rendreCarte(CarteEssai, emplacement);

      await rendu.waitFor(() => rendu.find(Text, avecTexte(TITRE_ETUDE)));
      expect(rendu.maybeFind(Text, avecTexte(SANS_ETUDE))).toBeNull();
    });
  },
);
