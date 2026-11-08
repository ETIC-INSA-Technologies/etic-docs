/**
 * HUB-06 — la transaction n'est rattachée à aucune étude : un état vide explicite, et « Créer
 * l'étude » pour un gestionnaire (§5.1.1). Le bandeau des incohérences (`children`) précède : un
 * identifiant en double y explique une création suspendue.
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
import { AlerteErreur } from '../components/erreurs.tsx';
import { LARGEUR_ILLUSTRATION } from '../components/EtatVide.tsx';
import { MOTIF_VERIFICATION } from '../drapeaux.ts';

/** Pourquoi « Créer l'étude » manque. */
function motifCreation(
  peutEcrire: boolean,
  verificationEnCours: boolean,
): string {
  if (!peutEcrire) {
    return 'Création réservée aux gestionnaires ETIC Docs.';
  }
  if (verificationEnCours) {
    return MOTIF_VERIFICATION;
  }
  return 'Création suspendue tant que l’incohérence n’est pas levée.';
}

interface ProprietesSansEtude {
  peutEcrire: boolean;
  /** Contexte lu en base seule : la création attend la vérification de cohérence. */
  verificationEnCours: boolean;
  ecritureOuverte: boolean;
  creationEnCours: boolean;
  erreurCreation: ErreurApi | null;
  onCreer: () => void;
  children?: ReactNode;
}

export function SansEtude({
  peutEcrire,
  verificationEnCours,
  ecritureOuverte,
  creationEnCours,
  erreurCreation,
  onCreer,
  children,
}: ProprietesSansEtude) {
  return (
    <Flex direction="column" gap="medium">
      {children}
      {erreurCreation ? <AlerteErreur erreur={erreurCreation} /> : null}
      <Flex direction="row" align="center" gap="medium">
        <Illustration name="deals" alt="" width={LARGEUR_ILLUSTRATION} />
        <Flex direction="column" gap="extra-small">
          <Heading>Aucune étude ETIC Docs</Heading>
          <Text>Cette transaction n’est rattachée à aucune étude.</Text>
          {ecritureOuverte ? (
            <Flex direction="row">
              <LoadingButton
                variant="primary"
                size="sm"
                testId="creer-etude"
                loading={creationEnCours}
                onClick={onCreer}
              >
                Créer l’étude
              </LoadingButton>
            </Flex>
          ) : (
            <Text variant="microcopy" testId="motif-actions">
              {motifCreation(peutEcrire, verificationEnCours)}
            </Text>
          )}
        </Flex>
      </Flex>
    </Flex>
  );
}
