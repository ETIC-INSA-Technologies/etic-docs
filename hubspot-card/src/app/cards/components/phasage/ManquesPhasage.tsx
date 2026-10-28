/**
 * Manques d'une analyse (PHA-02) : ce que le document ne dit pas, et ce que le JSON d'étude
 * exige en plus pour être écrit (MET-06).
 *
 * Le champ arrive traduit en langage métier (`champ_libelle`) et accompagné de sa raison, tous
 * deux rédigés par le serveur. Un chemin brut n'apparaît jamais à l'écran.
 */

import { Flex, Text } from '@hubspot/ui-extensions';

import type { ManquePhasage } from '../../api/types.ts';
import { Section } from '../Section.tsx';

export function ManquesPhasage({ manques }: { manques: ManquePhasage[] }) {
  if (manques.length === 0) {
    return null;
  }
  // Le nombre en titre de section ; chaque manque en élément de liste, intitulé en gras.
  return (
    <Section
      titre={
        manques.length === 1
          ? 'Une information manque au phasage'
          : `${manques.length} informations manquent au phasage`
      }
    >
      {manques.map((manque, rang) => (
        <Flex key={`${manque.champ}-${rang}`} direction="column" gap="flush">
          <Text format={{ fontWeight: 'demibold' }}>
            {manque.champ_libelle}
          </Text>
          <Text variant="microcopy">{manque.raison}</Text>
        </Flex>
      ))}
    </Section>
  );
}
