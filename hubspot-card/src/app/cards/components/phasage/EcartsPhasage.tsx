/**
 * Ce qui reste à régler entre le résultat d'une analyse et la transaction HubSpot (PHA-04).
 *
 * Deux situations que rien ne doit confondre :
 *
 * - **des écarts ont été constatés** : chacun s'affiche avec sa consigne. Seuls ceux qui
 *   opposent deux valeurs (totaux de JEH et de prix) se mettent en tableau, phasage d'un côté,
 *   transaction de l'autre ; les autres disent ce qui manque — deux colonnes à rapprocher n'y
 *   apprendraient rien ;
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
    <Flex direction="column" gap="small">
      <Text format={{ fontWeight: 'demibold' }}>
        À régler avant d’appliquer le phasage
      </Text>
      {/* Titre, valeurs et consigne rédigés par le serveur : aucune table de libellés ici. */}
      {ecarts.map((ecart) => (
        <Flex key={ecart.ecart} direction="column" gap="extra-small">
          <Text format={{ fontWeight: 'demibold' }}>{ecart.ecart_libelle}</Text>
          {ecart.comparaison.length > 0 ? (
            <Table bordered={false} density="compact" flush>
              <TableHead>
                <TableRow>
                  <TableHeader>Phasage déposé</TableHeader>
                  <TableHeader>Transaction HubSpot</TableHeader>
                </TableRow>
              </TableHead>
              <TableBody>
                {/* Le titre nomme déjà la donnée : pas de colonne pour `libelle`. */}
                {ecart.comparaison.map((ligne) => (
                  <TableRow key={ligne.libelle}>
                    <TableCell>{ligne.etic_docs}</TableCell>
                    <TableCell>{ligne.hubspot}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : null}
          <Text>{ecart.consigne}</Text>
        </Flex>
      ))}
      <Text variant="microcopy">
        Rien n’est écrit dans ETIC Docs tant que ces points ne sont pas réglés.
      </Text>
    </Flex>
  );
}
