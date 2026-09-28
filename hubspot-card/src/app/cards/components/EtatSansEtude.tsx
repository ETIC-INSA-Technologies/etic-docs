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

import {
  Flex,
  Heading,
  Illustration,
  LoadingButton,
  Text,
} from '@hubspot/ui-extensions';
import type { ReactNode } from 'react';

import type { ErreurApi } from '../api/client.ts';
import { AlerteErreur } from './erreurs.tsx';

interface ProprietesEtatSansEtude {
  /** AUTH-06 — le compte lié détient `eticdocs.write`. */
  peutEcrire: boolean;
  /** `peutEcrire` et aucune incohérence ouverte (§5.1.1) : la création est possible. */
  ecritureOuverte: boolean;
  /** §5.1.1 — le serveur propose une correction (rattachement de l'étude de cet identifiant). */
  correctionProposee: boolean;
  creationEnCours: boolean;
  erreurCreation: ErreurApi | null;
  onCreer: () => void;
  /** Bandeau des incohérences, commun à tous les états de la carte. */
  children: ReactNode;
}

export function EtatSansEtude({
  peutEcrire,
  ecritureOuverte,
  correctionProposee,
  creationEnCours,
  erreurCreation,
  onCreer,
  children,
}: ProprietesEtatSansEtude) {
  return (
    <Flex direction="column" gap="small">
      {children}
      {erreurCreation ? <AlerteErreur erreur={erreurCreation} /> : null}
      {/* Illustration posée à droite du texte et réduite à une vignette : le composant
          `EmptyState` du SDK ignore sa prop `imageWidth` et empilait une image de 250 px sous
          le bouton de création, qui sortait alors de la partie visible de la carte. */}
      <Flex
        direction="row"
        justify="between"
        align="start"
        gap="medium"
        wrap="nowrap"
      >
        <Flex direction="column" gap="small">
          <Heading>Aucune étude ETIC Docs</Heading>
          <Text>
            Cette transaction n’est rattachée à aucune étude dans ETIC Docs.
          </Text>
          {ecritureOuverte ? (
            <LoadingButton
              variant="primary"
              loading={creationEnCours}
              onClick={onCreer}
            >
              Créer l’étude
            </LoadingButton>
          ) : peutEcrire ? (
            <Text variant="microcopy">
              {correctionProposee
                ? 'La création est suspendue tant que l’incohérence signalée ci-dessus n’est pas levée : appliquez la correction proposée, ou corrigez la transaction dans HubSpot puis rechargez la carte.'
                : 'La création est suspendue tant que l’incohérence signalée ci-dessus n’est pas levée : corrigez la transaction dans HubSpot, puis rechargez la carte.'}
            </Text>
          ) : (
            <Text variant="microcopy">
              La création d’une étude est réservée aux gestionnaires ETIC Docs.
            </Text>
          )}
        </Flex>
        <Illustration name="deals" alt="" width={88} />
      </Flex>
    </Flex>
  );
}
