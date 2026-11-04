/**
 * « Reprendre de zéro » (troisième issue de PHA-05) : abandonner l'analyse ouverte et préparer
 * le dépôt d'un nouveau PDF.
 *
 * Composant à part parce que deux états l'offrent : une analyse bloquée (`incomplete`,
 * `en_attente`), aux côtés des deux autres issues, et une analyse **prête** dont l'aperçu
 * montrerait un résultat qu'on ne veut pas appliquer — sans cette porte, l'étude resterait
 * bloquée derrière une analyse ouverte qu'aucun nouveau dépôt ne peut remplacer.
 *
 * L'abandon est définitif et se fait en deux temps : un clic découvre la conséquence, un
 * second l'accepte. Le SDK n'offre pas de confirmation native qu'une carte puisse déclencher
 * sans ouvrir une modale — deux clics valent mieux qu'un regret.
 */

import { Flex, LoadingButton, Text } from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { ActionPhasage } from '../../hooks/usePhasage.ts';

interface ProprietesBoutonReprise {
  actionEnCours: ActionPhasage | null;
  onReprendre: () => void;
  /** Action dont le chargement se lit sur le bouton de confirmation. */
  action?: ActionPhasage;
  libelle?: string;
  avertissement?: string;
  libelleConfirmation?: string;
  /** Sans analyse à abandonner, le premier clic agit directement. */
  confirmer?: boolean;
  /** L'action lancée, la confirmation se referme (le bouton reste là pour une autre). */
  refermerApres?: boolean;
}

export function BoutonReprise({
  actionEnCours,
  onReprendre,
  action = 'reprise',
  libelle = 'Reprendre de zéro avec un nouveau document',
  avertissement = 'Cette analyse sera abandonnée : son résultat ne pourra plus être appliqué.',
  libelleConfirmation = 'Confirmer et déposer un nouveau document',
  confirmer = true,
  refermerApres = false,
}: ProprietesBoutonReprise) {
  const [confirmation, setConfirmation] = useState(false);
  const occupe = actionEnCours !== null;

  if (!confirmation) {
    return (
      <Flex direction="row">
        <LoadingButton
          variant="secondary"
          size="sm"
          disabled={occupe}
          onClick={() => {
            if (confirmer) {
              setConfirmation(true);
            } else {
              onReprendre();
            }
          }}
        >
          {libelle}
        </LoadingButton>
      </Flex>
    );
  }

  return (
    <Flex direction="column" gap="extra-small">
      <Text variant="microcopy">{avertissement}</Text>
      <Flex direction="row" gap="extra-small" wrap="wrap">
        <LoadingButton
          variant="destructive"
          size="sm"
          disabled={occupe}
          loading={actionEnCours === action}
          onClick={() => {
            onReprendre();
            if (refermerApres) {
              setConfirmation(false);
            }
          }}
        >
          {libelleConfirmation}
        </LoadingButton>
        <LoadingButton
          variant="secondary"
          size="sm"
          disabled={occupe}
          onClick={() => {
            setConfirmation(false);
          }}
        >
          Annuler
        </LoadingButton>
      </Flex>
    </Flex>
  );
}
