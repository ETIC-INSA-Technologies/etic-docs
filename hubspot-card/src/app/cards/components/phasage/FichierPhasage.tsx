/**
 * Le PDF du phasage déposé, ouvrable sur le Drive (INT-04).
 *
 * Le phasage technique n'est pas un document d'étude : il n'apparaît pas dans la liste des
 * documents, et c'est par ce lien, dans l'aperçu des documents comme dans l'onglet, qu'on l'ouvre.
 * Sans lien — fichier qui n'est plus connu —, le nom seul reste affiché.
 */

import { Link, Text } from '@hubspot/ui-extensions';

import type { AnalysePhasage } from '../../api/types.ts';

export function FichierPhasage({ analyse }: { analyse: AnalysePhasage }) {
  return analyse.lien_drive ? (
    <Link href={{ url: analyse.lien_drive, external: true }}>
      {analyse.fichier}
    </Link>
  ) : (
    <Text>{analyse.fichier}</Text>
  );
}
