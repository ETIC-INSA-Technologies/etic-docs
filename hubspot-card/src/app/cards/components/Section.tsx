/**
 * Une section d'onglet ou de fenêtre de la carte, et la hiérarchie du texte qu'elle porte.
 *
 * Le SDK n'a qu'un niveau de titre (`Heading`) et deux tailles de texte (`bodytext`,
 * `microcopy`) ; une étiquette de champ est déjà en gras. D'où une seule règle, tenue partout :
 *
 * - le **titre** d'une section est un `Heading` — jamais un `Text` en gras, qui se confondrait
 *   avec l'étiquette du premier champ ;
 * - sa **description**, facultative, est en `microcopy`, collée au titre ;
 * - le **contenu** suit à faible distance (`small`) : il appartient visiblement à ce titre.
 *
 * Entre deux sections, le parent laisse une grande distance (`ESPACE_ENTRE_SECTIONS`) ; un
 * `Divider`, s'il en faut un, se place dans cette même colonne, `distance="flush"` : l'écart
 * de la colonne l'entoure des deux côtés, et il ne colle à rien. Un gras de `Text` reste
 * réservé à l'intitulé d'un élément d'une liste (une phase, un écart).
 */

import { Flex, Heading, Text } from '@hubspot/ui-extensions';
import type { ReactNode } from 'react';

/** Distance entre deux sections d'un même écran, et autour d'un séparateur. */
export const ESPACE_ENTRE_SECTIONS = 'large';

export function Section({
  titre,
  description,
  children,
}: {
  titre: string;
  description?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <Flex direction="column" gap="small">
      <Flex direction="column" gap="flush">
        <Heading>{titre}</Heading>
        {description ? <Text variant="microcopy">{description}</Text> : null}
      </Flex>
      {children}
    </Flex>
  );
}
