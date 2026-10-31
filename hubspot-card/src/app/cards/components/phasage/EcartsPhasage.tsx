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

import { Alert, Flex, Text } from '@hubspot/ui-extensions';

import {
  ERREUR_ANALYSE_HUBSPOT_INDISPONIBLE,
  type EcartPhasage,
  type ErreurAnalyse,
} from '../../api/types.ts';
import { Section } from '../Section.tsx';
import { TableauEcart } from '../TableauEcart.tsx';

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
            Le résultat n’est pas contrôlé : revérifiez quand HubSpot répond de
            nouveau.
          </Text>
        </Flex>
      </Alert>
    );
  }

  if (ecarts.length === 0) {
    return null;
  }

  return (
    <Section titre="À régler avant d’appliquer le phasage">
      {/* Titre, valeurs et consigne rédigés par le serveur : aucune table de libellés ici. Un
          écart par bloc, intitulé en gras, les blocs espacés entre eux plus que leurs lignes. */}
      <Flex direction="column" gap="medium">
        {ecarts.map((ecart) => (
          <Flex key={ecart.ecart} direction="column" gap="extra-small">
            <Text format={{ fontWeight: 'demibold' }}>
              {ecart.ecart_libelle}
            </Text>
            {/* Le titre nomme déjà la donnée : pas de colonne pour `libelle`. */}
            <TableauEcart
              lignes={ecart.comparaison}
              colonneDonnee={false}
              entetes={['Transaction HubSpot', 'Phasage déposé']}
            />
            <Text>{ecart.consigne}</Text>
          </Flex>
        ))}
      </Flex>
    </Section>
  );
}
