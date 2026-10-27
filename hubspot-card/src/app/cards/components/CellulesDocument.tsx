/**
 * Ce qu'un document montre partout où il s'affiche — tableaux de la carte d'étude, aperçu de la
 * barre latérale, document existant d'une régénération : son statut, et son lien Drive (INT-04 :
 * le fichier vit sur le Drive, le lien est déduit par le serveur de son identifiant).
 *
 * Sans hook ni action : l'aperçu les monte sans tirer la carte d'étude.
 */

import { Link, StatusTag } from '@hubspot/ui-extensions';

import type { DocumentResume } from '../api/types.ts';
import { varianteStatut } from '../format.ts';

interface ProprietesStatutDocument {
  /* Même nom que dans les listes de documents ; aucun accès au DOM n'est en jeu. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: Pick<DocumentResume, 'statut' | 'statut_libelle'>;
}

/** L'étiquette du statut : la couleur suit le code, le texte est le libellé servi. */
export function StatutDocument({ document }: ProprietesStatutDocument) {
  return (
    <StatusTag variant={varianteStatut(document.statut)} hollow>
      {document.statut_libelle}
    </StatusTag>
  );
}

interface ProprietesLienDocument {
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: Pick<DocumentResume, 'lien_drive' | 'nom_fichier'>;
}

/** Le nom du fichier, qui l'ouvre sur le Drive. */
export function LienDocument({ document }: ProprietesLienDocument) {
  return (
    <Link href={{ url: document.lien_drive, external: true }}>
      {document.nom_fichier}
    </Link>
  );
}
