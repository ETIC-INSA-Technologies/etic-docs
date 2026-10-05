/**
 * Écarts entre le résultat d'une analyse et la transaction HubSpot (PHA-04).
 *
 * Deux situations que rien ne doit confondre :
 *
 * - **des écarts ont été constatés** : chacun s'affiche avec les deux valeurs côte à côte,
 *   ETIC Docs et HubSpot, comme le bandeau d'incohérence de la carte (§5.1.1) ;
 * - **le contrôle n'a pas pu avoir lieu** : HubSpot était injoignable, l'analyse reste en
 *   attente et sa liste d'écarts est **vide**. Ce n'est surtout pas « aucun écart » — afficher
 *   un résultat comme vérifié alors que personne ne l'a vérifié mènerait à l'appliquer.
 */

import {
  Alert,
  Flex,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';

import {
  ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE,
  type EcartPhasage,
  type ErreurAnalyse,
} from '../../api/types.ts';

interface ProprietesEcartsPhasage {
  ecarts: EcartPhasage[];
  /** Erreur portée par l'analyse, seule à distinguer « rien à signaler » de « non vérifié ». */
  erreur: ErreurAnalyse | null;
}

export function EcartsPhasage({ ecarts, erreur }: ProprietesEcartsPhasage) {
  if (erreur?.code === ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE) {
    return (
      <Alert title="Cohérence non vérifiée" variant="warning">
        <Flex direction="column" gap="extra-small">
          {/* Message rédigé par le serveur : la carte n'en écrit pas un second. */}
          <Text>{erreur.message}</Text>
          <Text variant="microcopy">
            Aucun écart n’a pu être établi avec la transaction : le résultat de
            l’analyse est conservé, mais il n’est pas contrôlé. Relancez la
            vérification quand HubSpot répond de nouveau.
          </Text>
        </Flex>
      </Alert>
    );
  }

  if (ecarts.length === 0) {
    return null;
  }

  return (
    <Flex direction="column" gap="extra-small">
      <Text format={{ fontWeight: 'demibold' }}>
        {ecarts.length === 1
          ? 'Un écart avec la transaction'
          : `${ecarts.length} écarts avec la transaction`}
      </Text>
      <Table bordered={false} density="compact" flush>
        <TableHead>
          <TableRow>
            <TableHeader>Écart</TableHeader>
            <TableHeader>Phasage</TableHeader>
            <TableHeader>HubSpot</TableHeader>
          </TableRow>
        </TableHead>
        <TableBody>
          {ecarts.map((ecart) => (
            <TableRow key={ecart.ecart}>
              <TableCell>
                {/* Libellé rédigé par le serveur : aucune table de traduction dans la carte. */}
                <Text format={{ fontWeight: 'demibold' }}>
                  {ecart.ecart_libelle}
                </Text>
              </TableCell>
              {/* Valeurs rédigées par le serveur, comme celles d'une incohérence. */}
              <TableCell>{ecart.etic_docs}</TableCell>
              <TableCell>{ecart.hubspot}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <Text variant="microcopy">
        {ecarts.every((ecart) => ecart.ecart === 'repartition_a_saisir')
          ? 'Rien n’est écrit dans ETIC Docs tant que la répartition des JEH n’est pas saisie.'
          : 'Rien n’est écrit dans ETIC Docs tant qu’un écart subsiste. Corrigez la transaction dans HubSpot, puis revérifiez.'}
      </Text>
    </Flex>
  );
}
