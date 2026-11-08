/**
 * Lien du PDF d'un document déjà exporté (GEN-05) ; rien tant qu'aucun PDF n'existe.
 *
 * Seule la carte d'étude le monte (`milieu/documents/TableauDocuments.tsx`), à côté de l'export
 * qu'elle porte ; l'aperçu de la barre latérale n'affiche pas les PDF.
 */

import { Link } from '@hubspot/ui-extensions';

import type { DocumentResume } from '../api/types.ts';

interface ProprietesLienPdf {
  /* Même nom que dans les listes de documents ; aucun accès au DOM n'est en jeu. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: Pick<DocumentResume, 'lien_pdf'>;
}

export function LienPdf({ document }: ProprietesLienPdf) {
  if (document.lien_pdf === null) {
    return null;
  }
  return <Link href={{ url: document.lien_pdf, external: true }}>PDF</Link>;
}
