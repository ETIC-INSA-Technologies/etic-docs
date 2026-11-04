/**
 * Ce qu'un document montre partout où il s'affiche — tableaux de la carte d'étude, aperçu de la
 * barre latérale, document existant d'une régénération : son statut, et son lien Drive (INT-04 :
 * le fichier vit sur le Drive, le lien est déduit par le serveur de son identifiant), sous son nom
 * de fichier, ou sa désignation dans l'aperçu.
 *
 * Sans hook ni action : l'aperçu les monte sans tirer la carte d'étude.
 */

import { Link, StatusTag, Tooltip } from '@hubspot/ui-extensions';
import type { ComponentProps } from 'react';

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

/**
 * Un statut réduit à sa pastille, le libellé entier dans l'infobulle. Le SDK ne pose une infobulle
 * que sur un lien, un bouton ou une étiquette : la pastille est un lien, dont le clic est
 * neutralisé.
 */
export function Pastille({
  lien,
  variante,
  infobulle,
}: {
  lien: string;
  variante: ComponentProps<typeof StatusTag>['variant'];
  infobulle: string;
}) {
  return (
    <Link
      href={{ url: lien, external: false }}
      preventDefault
      variant="dark"
      overlay={<Tooltip>{infobulle}</Tooltip>}
    >
      <StatusTag variant={variante} hollow>
        {''}
      </StatusTag>
    </Link>
  );
}

/** Le statut d'un document en pastille, pour tenir sur sa ligne ; l'appelant rédige l'infobulle. */
export function PastilleStatut({
  document,
  infobulle,
}: {
  /* Même nom que dans les listes de documents ; aucun accès au DOM n'est en jeu. */
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: Pick<DocumentResume, 'statut' | 'lien_drive'>;
  infobulle: string;
}) {
  return (
    <Pastille
      lien={document.lien_drive}
      variante={varianteStatut(document.statut)}
      infobulle={infobulle}
    />
  );
}

interface ProprietesLienDocument {
  // eslint-disable-next-line @hubspot/ui-extensions/no-dom-access
  document: Pick<DocumentResume, 'lien_drive'>;
  /** Texte du lien : le nom du fichier, ou la désignation dans l'aperçu. */
  texte: string;
}

/** Le lien qui ouvre le fichier sur le Drive. */
export function LienDocument({ document, texte }: ProprietesLienDocument) {
  return (
    <Link href={{ url: document.lien_drive, external: true }}>{texte}</Link>
  );
}
