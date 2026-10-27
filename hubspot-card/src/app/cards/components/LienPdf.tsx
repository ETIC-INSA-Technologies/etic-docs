/**
 * Lien du PDF d'un document déjà exporté (GEN-05) ; rien tant qu'aucun PDF n'existe.
 *
 * Un lien, pas une action : l'aperçu de la barre latérale le monte sans tirer l'export, que porte
 * la carte d'étude (`milieu/documents/TableauDocuments.tsx`, qui le monte aussi).
 */

import { Link } from '@hubspot/ui-extensions';

import type { DocumentResume } from '../api/types.ts';

interface ProprietesLienPdf {
  /* Même nom que dans les listes de documents ; aucun accès au DOM n'est en jeu. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: Pick<DocumentResume, 'lien_pdf'>;
  libelle?: string;
}

export function LienPdf({
  document,
  libelle = 'Ouvrir le PDF',
}: ProprietesLienPdf) {
  if (document.lien_pdf === null) {
    return null;
  }
  return (
    <Link href={{ url: document.lien_pdf, external: true }}>{libelle}</Link>
  );
}
