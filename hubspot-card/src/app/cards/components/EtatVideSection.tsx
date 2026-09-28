/**
 * État vide d'une section de la carte : une phrase qui dit pourquoi la section est vide et d'où
 * viendra son contenu, et une illustration du catalogue HubSpot posée à sa droite — jamais une
 * section muette (NFR-06).
 *
 * Partagé par les listes de documents (HUB-01, HUB-02) et les intervenants (HUB-03).
 *
 * Le composant `EmptyState` du SDK n'est PAS utilisé : sa prop `imageWidth` est ignorée par le
 * rendu HubSpot, et son illustration de 250 px de large occupait à elle seule plus de hauteur
 * qu'une section pleine. `Illustration` prend, elle, une largeur en pixels qui est respectée.
 */

import { Flex, Illustration, Text } from '@hubspot/ui-extensions';
import type { IllustrationProps } from '@hubspot/ui-extensions';

interface ProprietesEtatVideSection {
  /** Illustration prise dans le catalogue du SDK HubSpot, choisie pour évoquer la section. */
  image: IllustrationProps['name'];
  message: string;
}

/** Largeur de l'illustration, en pixels : une vignette en marge du message, pas une image. */
const LARGEUR_ILLUSTRATION = 56;

export function EtatVideSection({ image, message }: ProprietesEtatVideSection) {
  return (
    <Flex
      direction="row"
      justify="between"
      align="center"
      gap="medium"
      wrap="nowrap"
    >
      <Text variant="microcopy">{message}</Text>
      {/* Décorative : le message porte déjà l'information, d'où un texte alternatif vide. */}
      <Illustration name={image} alt="" width={LARGEUR_ILLUSTRATION} />
    </Flex>
  );
}
