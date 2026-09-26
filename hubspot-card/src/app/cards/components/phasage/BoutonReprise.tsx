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
}

export function BoutonReprise({
  actionEnCours,
  onReprendre,
}: ProprietesBoutonReprise) {
  const [confirmation, setConfirmation] = useState(false);
  const occupe = actionEnCours !== null;

  if (!confirmation) {
    return (
      <Flex direction="column" gap="flush">
        <LoadingButton
          variant="secondary"
          size="sm"
          disabled={occupe}
          onClick={() => {
            setConfirmation(true);
          }}
        >
          Reprendre de zéro avec un nouveau PDF
        </LoadingButton>
        <Text variant="microcopy">
          Abandonne cette analyse et ouvre un nouveau dépôt.
        </Text>
      </Flex>
    );
  }

  return (
    <Flex direction="column" gap="extra-small">
      <Text variant="microcopy">
        Cette analyse sera abandonnée et un lien de dépôt sera préparé pour un
        nouveau PDF. Son résultat ne sera plus applicable ; il reste consultable
        dans ETIC Docs.
      </Text>
      <Flex direction="row" gap="extra-small" wrap="wrap">
        <LoadingButton
          variant="destructive"
          size="sm"
          disabled={occupe}
          loading={actionEnCours === 'reprise'}
          onClick={onReprendre}
        >
          Confirmer et préparer le dépôt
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
