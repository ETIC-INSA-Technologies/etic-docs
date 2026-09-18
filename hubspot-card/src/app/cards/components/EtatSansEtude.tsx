/**
 * HUB-06 — la transaction n'est rattachée à aucune étude ETIC Docs.
 *
 * État vide explicite, pas une erreur. Pour un compte `eticdocs.write`, il porte l'action
 * **« Créer l'étude »** (cahier §5.1.1) : le nom, le type de contrat et l'identifiant sont lus
 * dans HubSpot par le serveur, la carte n'envoie que l'identifiant de la transaction. Un refus
 * (nom ou type de contrat à corriger, identifiant déjà attribué) s'affiche ici avec la conduite
 * à tenir.
 *
 * Sans le bouton, la carte dit **pourquoi** : droit d'écriture absent, ou création suspendue par
 * une incohérence ouverte — deux situations qui n'appellent pas la même démarche.
 */

import { EmptyState, Flex, LoadingButton, Text } from '@hubspot/ui-extensions';

import type { ErreurApi } from '../api/client.ts';
import type { Incoherence } from '../api/types.ts';
import { BandeauIncoherences } from './BandeauIncoherences.tsx';
import { AlerteErreur } from './erreurs.tsx';

interface ProprietesEtatSansEtude {
  /** AUTH-06 — le compte lié détient `eticdocs.write`. */
  peutEcrire: boolean;
  /** §5.1.1 — une incohérence est ouverte : aucune écriture tant qu'elle n'est pas levée. */
  ecrituresBloquees: boolean;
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
  peutEcrire,
  ecrituresBloquees,
  creationEnCours,
  erreurCreation,
  incoherences,
  onCreer,
  correction,
  correctionEnCours,
  erreurCorrection,
  onCorriger,
}: ProprietesEtatSansEtude) {
  const peutCreer = peutEcrire && !ecrituresBloquees;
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
        ) : peutEcrire ? (
          <Text variant="microcopy">
            {correction
              ? 'La création est suspendue tant que l’incohérence signalée ci-dessus n’est pas levée : appliquez la correction proposée, ou corrigez la transaction dans HubSpot puis rechargez la carte.'
              : 'La création est suspendue tant que l’incohérence signalée ci-dessus n’est pas levée : corrigez la transaction dans HubSpot, puis rechargez la carte.'}
          </Text>
        ) : (
          <Text variant="microcopy">
            La création d’une étude est réservée aux gestionnaires ETIC Docs.
          </Text>
        )}
      </EmptyState>
    </Flex>
  );
}
