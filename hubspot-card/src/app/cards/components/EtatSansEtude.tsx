/**
 * HUB-06 — la transaction n'est rattachée à aucune étude ETIC Docs.
 *
 * État vide explicite, pas une erreur. Pour un compte `eticdocs.write`, il porte l'action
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
  /** §5.1.1 — rattachement proposé quand l'étude de cet identifiant a perdu sa transaction. */
  correction: { libelle: string } | null;
  correctionEnCours: boolean;
  erreurCorrection: ErreurApi | null;
  onCorriger: () => void;
}

export function EtatSansEtude({
  peutCreer,
  creationEnCours,
  erreurCreation,
  incoherences,
  onCreer,
  correction,
  correctionEnCours,
  erreurCorrection,
  onCorriger,
}: ProprietesEtatSansEtude) {
  return (
    <Flex direction="column" gap="small">
      <BandeauIncoherences
        incoherences={incoherences}
        correction={correction}
        correctionEnCours={correctionEnCours}
        onCorriger={onCorriger}
      />
      {erreurCorrection ? <AlerteErreur erreur={erreurCorrection} /> : null}
      {erreurCreation ? <AlerteErreur erreur={erreurCreation} /> : null}
      <EmptyState
        title="Aucune étude ETIC Docs"
        layout="vertical"
        imageName="deals"
      >
        <Text>
          Cette transaction n’est rattachée à aucune étude dans ETIC Docs.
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
