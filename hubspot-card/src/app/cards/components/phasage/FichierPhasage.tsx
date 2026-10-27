/**
 * Le PDF du phasage déposé, ouvrable sur le Drive (INT-04).
 *
 * Le phasage technique n'est pas un document d'étude : il n'apparaît pas dans la liste des
 * documents, et c'est par ce lien, dans l'aperçu des documents comme dans l'onglet, qu'on l'ouvre.
 */

import { Link } from '@hubspot/ui-extensions';

import type { AnalysePhasage } from '../../api/types.ts';

export function FichierPhasage({ analyse }: { analyse: AnalysePhasage }) {
  return (
    <Link href={{ url: analyse.lien_drive, external: true }}>
      {analyse.fichier}
    </Link>
  );
}
