/**
 * Incohérences de la fenêtre de génération, rédigées par le serveur comme le bandeau : celles que
 * l'aperçu sert parce qu'elles refusent la génération (MET-10 — un phasage incohérent, que la
 * correction de la fenêtre peut réparer), et celles qu'une correction vient de créer (MET-17).
 * Rien n'est reformulé : la nature, l'écart côte à côte, puis quoi faire.
 */

import { Alert, Flex, Text } from '@hubspot/ui-extensions';

import type { IncoherencePrevue } from '../../api/types.ts';
import { TableauEcart } from '../TableauEcart.tsx';

/** La liste, sans cadre : chaque incohérence, son écart et sa consigne. */
export function ListeIncoherences({
  incoherences,
}: {
  incoherences: IncoherencePrevue[];
}) {
  return (
    <Flex direction="column" gap="extra-small">
      {incoherences.map((incoherence, rang) => (
        <Flex
          key={`${incoherence.nature}-${rang}`}
          direction="column"
          gap="flush"
        >
          <Text format={{ fontWeight: 'demibold' }}>
            {incoherence.nature_libelle}
          </Text>
          <TableauEcart lignes={incoherence.comparaison} />
          <Text variant="microcopy">{incoherence.message}</Text>
        </Flex>
      ))}
    </Flex>
  );
}

/**
 * Une correction enregistrée (GEN-17), et les incohérences qu'elle a créées ; rien tant
 * qu'aucune ne l'est (`null`).
 */
export function AnnonceCorrection({
  incoherences,
}: {
  incoherences: IncoherencePrevue[] | null;
}) {
  if (incoherences === null) {
    return null;
  }
  return incoherences.length > 0 ? (
    <Alert title="Correction enregistrée" variant="warning">
      <ListeIncoherences incoherences={incoherences} />
    </Alert>
  ) : (
    <Text variant="microcopy">Correction enregistrée.</Text>
  );
}

/** Les incohérences ouvertes qui refusent la génération que l'aperçu sert. */
export function IncoherencesOuvertes({
  incoherences,
}: {
  incoherences: IncoherencePrevue[];
}) {
  if (incoherences.length === 0) {
    return null;
  }
  return (
    <Alert
      title="L'étude est incohérente : rien ne sera généré"
      variant="warning"
    >
      <ListeIncoherences incoherences={incoherences} />
    </Alert>
  );
}
