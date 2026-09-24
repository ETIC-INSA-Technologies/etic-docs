/**
 * État vide d'une section de la carte : une illustration du SDK et une phrase qui dit pourquoi
 * la section est vide et d'où viendra son contenu — jamais une section muette (NFR-06).
 *
 * Partagé par les listes de documents (HUB-01, HUB-02) et les intervenants (HUB-03).
 */

import { EmptyState, Text } from '@hubspot/ui-extensions';
import type { EmptyStateProps } from '@hubspot/ui-extensions';

interface ProprietesEtatVideSection {
  /** Illustration prise dans le catalogue du SDK HubSpot, choisie pour évoquer la section. */
  image: NonNullable<EmptyStateProps['imageName']>;
  message: string;
}

/** Largeur de l'illustration, en pixels. Le SDK part sur 250 : dans une carte de fiche
 *  Transaction, large de quelques centaines de pixels, une section vide occuperait alors plus
 *  de place qu'une section pleine. L'illustration reste lisible bien plus bas, et la
 *  disposition horizontale la range à côté du texte plutôt qu'au-dessus. */
const LARGEUR_ILLUSTRATION = 72;

export function EtatVideSection({ image, message }: ProprietesEtatVideSection) {
  return (
    <EmptyState
      layout="horizontal"
      imageName={image}
      imageWidth={LARGEUR_ILLUSTRATION}
      flush
    >
      <Text variant="microcopy">{message}</Text>
    </EmptyState>
  );
}
