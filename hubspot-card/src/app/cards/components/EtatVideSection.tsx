/**
 * État vide d'une section de la carte : une phrase qui dit pourquoi la section est vide et d'où
 * viendra son contenu, et une vignette du catalogue HubSpot posée au bout de la ligne — jamais
 * une section muette (NFR-06).
 *
 * Partagé par les listes de documents (HUB-01, HUB-02) et les intervenants (HUB-03).
 *
 * Le composant `EmptyState` du SDK n'est PAS utilisé : sa prop `imageWidth` est ignorée par le
 * rendu HubSpot, et son illustration de 250 px de large occupait à elle seule plus de hauteur
 * qu'une section pleine. `Illustration` prend, elle, une largeur en pixels qui est respectée.
 */

import { Box, Flex, Illustration, Text } from '@hubspot/ui-extensions';
import type { IllustrationProps } from '@hubspot/ui-extensions';

interface ProprietesEtatVideSection {
  /** Illustration prise dans le catalogue du SDK HubSpot, choisie pour évoquer la section. */
  image: IllustrationProps['name'];
  message: string;
}

/** Largeur de la vignette, en pixels : elle accompagne une ligne de texte, elle ne la concurrence
 *  pas. Les états vides des sections partagent cette taille ; l'écran « aucune étude », qui occupe
 *  la carte entière, a la sienne. */
const LARGEUR_VIGNETTE = 56;

export function EtatVideSection({ image, message }: ProprietesEtatVideSection) {
  return (
    <Flex direction="row" align="center" gap="medium" wrap="nowrap">
      {/* Le message prend toute la largeur restante : la vignette se cale au bord droit, à une
          distance qui ne dépend pas de la longueur de la phrase. */}
      <Box flex={1}>
        <Text variant="microcopy">{message}</Text>
      </Box>
      {/* Décorative : le message porte déjà l'information, d'où un texte alternatif vide. */}
      <Illustration name={image} alt="" width={LARGEUR_VIGNETTE} />
    </Flex>
  );
}
