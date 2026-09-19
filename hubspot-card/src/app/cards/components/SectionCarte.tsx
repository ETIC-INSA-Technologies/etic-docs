/**
 * Enveloppe commune des trois sections de la carte (§7.1).
 *
 * Le prop `actions` est l'**emplacement d'actions par section** exige par §7.1 : les actions du
 * Lot 2 (phasage, creation de documents pre-remplis, export PDF — §7.3) puis du Lot 3 (envoi en
 * signature, demande liee a la tresorerie — §7.4) s'y inserent en passant un noeud
 * supplementaire, sans toucher a la structure de la carte.
 */

import { ButtonRow, Flex, Heading, Tile } from '@hubspot/ui-extensions';
import type { ReactNode } from 'react';

interface ProprietesSectionCarte {
  titre: string;
  /** Emplacement d'actions de la section. Rien n'est rendu si aucune action n'est fournie. */
  actions?: ReactNode;
  children: ReactNode;
}

export function SectionCarte({
  titre,
  actions,
  children,
}: ProprietesSectionCarte) {
  return (
    <Tile compact>
      <Flex direction="column" gap="small">
        <Flex
          direction="row"
          justify="between"
          align="center"
          gap="small"
          wrap="wrap"
        >
          <Heading>{titre}</Heading>
          {actions ? <ButtonRow>{actions}</ButtonRow> : null}
        </Flex>
        {children}
      </Flex>
    </Tile>
  );
}
