/**
 * Source de l'analyse : le PDF du phasage déposé ou le document de l'étude analysé, ouvrable sur le
 * Drive (INT-04). « Source : CE · Convention d'étude.pdf ».
 *
 * Le phasage technique n'est pas un document d'étude : il n'apparaît pas dans la liste des
 * documents, et c'est par ce lien, dans l'aperçu des documents comme dans l'onglet, qu'on l'ouvre.
 */

import { Flex, Link, Text } from '@hubspot/ui-extensions';

import type { AnalysePhasage } from '../../api/types.ts';

export function FichierPhasage({ analyse }: { analyse: AnalysePhasage }) {
  return (
    <Flex direction="row" gap="extra-small" align="center" wrap="wrap">
      <Text variant="microcopy">{`Source : ${
        // Le phasage technique porte le texte du serveur ; une PC, une CE ou un BC, sa nature.
        analyse.source === 'phasage' ? analyse.source_libelle : analyse.source
      } ·`}</Text>
      <Link href={{ url: analyse.lien_drive, external: true }}>
        {analyse.fichier}
      </Link>
    </Flex>
  );
}
