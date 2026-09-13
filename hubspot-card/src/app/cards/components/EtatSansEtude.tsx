/**
 * HUB-06 — la transaction n'est rattachée à aucune étude ETIC Docs.
 *
 * État vide explicite, pas une erreur. Pour un compte `eticdocs.manage`, il porte l'action
 * **« Créer l'étude »** (cahier §5.1.1) : le nom, le type de contrat et l'identifiant sont lus
 * dans HubSpot par le serveur, la carte n'envoie que l'identifiant de la transaction. Un refus
 * (nom ou type de contrat à corriger, identifiant déjà attribué) s'affiche ici avec la conduite
 * à tenir.
 */

import { EmptyState, Flex, LoadingButton, Text } from '@hubspot/ui-extensions';

import type { ErreurApi } from '../api/client.ts';
import type { Incoherence } from '../api/types.ts';
import { BandeauIncoherences } from './BandeauIncoherences.tsx';
import { AlerteErreur } from './erreurs.tsx';

interface ProprietesEtatSansEtude {
  peutCreer: boolean;
  creationEnCours: boolean;
  erreurCreation: ErreurApi | null;
  incoherences: Incoherence[];
  onCreer: () => void;
}

export function EtatSansEtude({
  peutCreer,
  creationEnCours,
  erreurCreation,
  incoherences,
  onCreer,
}: ProprietesEtatSansEtude) {
  return (
    <Flex direction="column" gap="small">
      <BandeauIncoherences incoherences={incoherences} />
      {erreurCreation ? <AlerteErreur erreur={erreurCreation} /> : null}
      <EmptyState
        title="Aucune étude ETIC Docs"
        layout="vertical"
        imageName="deals"
      >
        <Text>
          Cette transaction n’est rattachée à aucune étude dans ETIC Docs.
          L’identifiant de l’étude sera dérivé du nom et du type de contrat de
          la transaction.
        </Text>
        {peutCreer ? (
          <LoadingButton
            variant="primary"
            loading={creationEnCours}
            onClick={onCreer}
          >
            Créer l’étude
          </LoadingButton>
        ) : (
          <Text variant="microcopy">
            La création d’une étude est réservée aux gestionnaires ETIC Docs.
          </Text>
        )}
      </EmptyState>
    </Flex>
  );
}
