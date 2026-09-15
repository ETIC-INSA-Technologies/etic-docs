/**
 * Bandeau des incohérences entre l'étude et sa transaction HubSpot (cahier §5.1.1).
 *
 * Affiché tant qu'une incohérence est ouverte : identifiant en double, transaction renommée,
 * type de contrat contradictoire. Le texte vient du serveur et dit quoi corriger. Quand HubSpot
 * est déjà juste, le serveur propose aussi une **correction** — faire suivre l'étude (identifiant,
 * type de contrat) ou la rattacher à cette transaction — dont il rédige le libellé : la carte se
 * contente d'afficher le bouton. Sinon, l'incohérence disparaît au rechargement qui suit la
 * correction de la transaction.
 */

import { Alert, Flex, LoadingButton } from '@hubspot/ui-extensions';

import type { Incoherence } from '../api/types.ts';

const TITRES: Record<string, string> = {
  identifiant_en_double: 'Identifiant d’étude déjà attribué',
  numero_divergent: 'Transaction renommée',
  type_contradictoire: 'Type de contrat incohérent',
};

interface ProprietesBandeauIncoherences {
  incoherences: Incoherence[];
  /**
   * Correction proposée par le serveur. AUTH-06 : c'est une écriture, l'appelant passe `null`
   * sans `eticdocs.write`.
   */
  correction?: { libelle: string } | null;
  correctionEnCours?: boolean;
  onCorriger?: () => void;
}

export function BandeauIncoherences({
  incoherences,
  correction = null,
  correctionEnCours = false,
  onCorriger,
}: ProprietesBandeauIncoherences) {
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
      {correction && onCorriger ? (
        <LoadingButton
          variant="primary"
          size="sm"
          loading={correctionEnCours}
          onClick={onCorriger}
        >
          {correction.libelle}
        </LoadingButton>
      ) : null}
    </Flex>
  );
}
