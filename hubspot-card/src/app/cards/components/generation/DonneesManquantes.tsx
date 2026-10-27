/**
 * Données manquantes d'une génération (GEN-04) : ce que le template attend et que le contexte ne
 * porte pas, **avant** tout clic sur « Générer ».
 *
 * Rien n'est reformulé ici. Le serveur envoie, pour chaque donnée, son nom (`libelle`) et la
 * phrase qui dit **où la corriger** (`message`) — propriété HubSpot, phasage technique, taux de
 * rétribution, annuaire ou configuration du type. La carte les affiche dans cet ordre : quoi
 * manque, puis quoi faire.
 *
 * Ni la provenance (`origine_libelle`) ni `source`, le chemin configuré pour la balise dans le
 * référentiel des types (ADM-03), ne sont affichés : le `message` dit déjà où corriger.
 */

import { Alert, Flex, Text } from '@hubspot/ui-extensions';
import type { ReactNode } from 'react';

import type { DonneeManquante } from '../../api/types.ts';

interface ProprietesDonneesManquantes {
  manquantes: DonneeManquante[];
  /** Action rendue sous une donnée (le réglage du taux), ou rien. */
  action: (manquante: DonneeManquante) => ReactNode;
}

export function DonneesManquantes({
  manquantes,
  action,
}: ProprietesDonneesManquantes) {
  if (manquantes.length === 0) {
    return null;
  }
  return (
    <Alert
      title={
        manquantes.length === 1
          ? 'Une donnée manque : rien ne sera généré'
          : `${manquantes.length} données manquent : rien ne sera généré`
      }
      variant="warning"
    >
      <Flex direction="column" gap="extra-small">
        {manquantes.map((manquante, rang) => (
          <Flex key={`${rang}-${manquante.cle}`} direction="column" gap="flush">
            <Text format={{ fontWeight: 'demibold' }}>{manquante.libelle}</Text>
            <Text>{manquante.message}</Text>
            {action(manquante)}
          </Flex>
        ))}
      </Flex>
    </Alert>
  );
}
