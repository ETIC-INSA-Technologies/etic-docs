/**
 * Manques d'une analyse (PHA-02) : ce que le document ne dit pas, et ce que le JSON d'étude
 * exige en plus pour être écrit (MET-06).
 *
 * Le serveur envoie un **chemin de champ** (`phases[0].intervenants[2].nb_jeh`) parce qu'un
 * écran peut vouloir y pointer ; la carte, elle, n'a rien à surligner dans une barre latérale :
 * elle traduit le chemin en langage métier (`phasage.ts`) et l'accompagne de la raison, rédigée
 * par le serveur. Un chemin brut n'apparaît jamais à l'écran.
 */

import { Flex, Text } from '@hubspot/ui-extensions';

import type { ManquePhasage } from '../../api/types.ts';
import { libelleChampManquant } from '../../phasage.ts';

export function ManquesPhasage({ manques }: { manques: ManquePhasage[] }) {
  if (manques.length === 0) {
    return null;
  }
  return (
    <Flex direction="column" gap="extra-small">
      <Text format={{ fontWeight: 'demibold' }}>
        {manques.length === 1
          ? 'Une information manque au phasage'
          : `${manques.length} informations manquent au phasage`}
      </Text>
      {manques.map((manque, rang) => (
        <Flex key={`${manque.champ}-${rang}`} direction="column" gap="flush">
          <Text>{libelleChampManquant(manque.champ)}</Text>
          <Text variant="microcopy">{manque.raison}</Text>
        </Flex>
      ))}
    </Flex>
  );
}
