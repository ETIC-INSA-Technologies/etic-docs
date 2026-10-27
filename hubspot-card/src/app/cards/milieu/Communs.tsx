/**
 * Petits éléments que plusieurs vues de la carte d'étude partagent, lus dans `useEtude()` : le
 * lien vers l'admin (HUB-05) et l'échec d'un export PDF, affiché dans l'onglet d'où il est parti.
 */

import { Link } from '@hubspot/ui-extensions';

import { AlerteErreur } from '../components/erreurs.tsx';
import { useEtude, type Onglet } from '../contexte/ContexteEtude.tsx';

/** « Ouvrir l'admin », pour les seuls comptes `manage` (AUTH-08) : rien sans lien servi. */
export function LienAdmin() {
  const { lienAdmin } = useEtude();
  return lienAdmin ? (
    <Link href={{ url: lienAdmin, external: true }}>Ouvrir l’admin</Link>
  ) : null;
}

/** L'échec d'un export lancé depuis `onglet`, au-dessus de ses tableaux. */
export function AlerteExport({ onglet }: { onglet: Onglet }) {
  const { erreurExport } = useEtude();
  return erreurExport?.onglet === onglet ? (
    <AlerteErreur erreur={erreurExport.erreur} />
  ) : null;
}
