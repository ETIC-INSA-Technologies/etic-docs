/**
 * État vide d'un onglet, d'une liste ou d'une carte (NFR-06) : une phrase et une petite
 * illustration du catalogue du SDK, jamais un écran vide. Le même dans les deux cartes.
 *
 * `Illustration` plutôt qu'`EmptyState` : la prop `imageWidth` d'`EmptyState` est ignorée par le
 * rendu HubSpot, et son illustration de 250 px de large occupait à elle seule plus de hauteur
 * qu'une section pleine. `Illustration` prend, elle, une largeur en pixels qui est respectée.
 */

import { Flex, Illustration, Text } from '@hubspot/ui-extensions';
import type { IllustrationProps } from '@hubspot/ui-extensions';

/** Largeur de l'illustration, en pixels : elle accompagne la phrase, sans la concurrencer. */
export const LARGEUR_ILLUSTRATION = 72;

export function EtatVide({
  image,
  message,
}: {
  /** Illustration prise dans le catalogue du SDK, choisie pour évoquer ce qui manque. */
  image: IllustrationProps['name'];
  message: string;
}) {
  return (
    <Flex direction="row" align="center" gap="medium">
      {/* Décorative : la phrase porte l'information, d'où un texte alternatif vide. */}
      <Illustration name={image} alt="" width={LARGEUR_ILLUSTRATION} />
      <Text>{message}</Text>
    </Flex>
  );
}
