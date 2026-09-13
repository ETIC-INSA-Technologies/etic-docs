/**
 * Bandeau des incohérences entre l'étude et sa transaction HubSpot (cahier §5.1.1).
 *
 * Affiché tant qu'une incohérence est ouverte : identifiant en double, transaction renommée,
 * type de contrat contradictoire. Le texte vient du serveur et dit quoi corriger **dans
 * HubSpot** — ETIC Docs ne renumérote jamais une étude, et la carte n'offre donc aucun bouton
 * de correction. L'incohérence disparaît d'elle-même au rechargement qui suit la correction.
 */

import { Alert, Flex } from '@hubspot/ui-extensions';

import type { Incoherence } from '../api/types.ts';

const TITRES: Record<string, string> = {
  identifiant_en_double: 'Identifiant d’étude déjà attribué',
  numero_divergent: 'Transaction renommée',
  type_contradictoire: 'Type de contrat incohérent',
};

export function BandeauIncoherences({
  incoherences,
}: {
  incoherences: Incoherence[];
}) {
  if (incoherences.length === 0) {
    return null;
  }
  return (
    <Flex direction="column" gap="extra-small">
      {incoherences.map((incoherence) => (
        <Alert
          key={incoherence.id}
          title={
            TITRES[incoherence.nature ?? ''] ??
            'Incohérence avec la transaction'
          }
          variant="error"
        >
          {incoherence.message ??
            'L’étude ne correspond plus à cette transaction. Corrigez la transaction dans HubSpot, puis rechargez la carte.'}
        </Alert>
      ))}
    </Flex>
  );
}
