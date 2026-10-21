/**
 * Données manquantes d'une génération (GEN-04) : ce que le template attend et que le contexte ne
 * porte pas, **avant** tout clic sur « Générer ».
 *
 * Rien n'est reformulé ici. Le serveur envoie, pour chaque donnée, son nom (`libelle`), sa
 * provenance (`origine_libelle`) et la phrase qui dit **où la corriger** (`message`) — propriété
 * HubSpot, phasage technique, fenêtre de rétribution, annuaire ou configuration du type. La carte
 * les affiche dans cet ordre : quoi manque, puis quoi faire.
 *
 * `source`, le chemin configuré pour la balise dans le référentiel des types (ADM-03), n'est pas
 * affiché : c'est un détail de configuration, et le `message` dit déjà où corriger.
 */

import { Alert, Flex, Text } from '@hubspot/ui-extensions';

import type { DonneeManquante } from '../../api/types.ts';

export function DonneesManquantes({
  manquantes,
}: {
  manquantes: DonneeManquante[];
}) {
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
            <Text variant="microcopy">{manquante.origine_libelle}</Text>
          </Flex>
        ))}
      </Flex>
    </Alert>
  );
}
