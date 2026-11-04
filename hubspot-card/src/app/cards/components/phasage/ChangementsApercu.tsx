/**
 * Ce que l'application d'une analyse change (PHA-09), en deux blocs : « Ce qui change » dans
 * l'étude, par bloc, et « Mis à jour dans HubSpot », propriété par propriété.
 *
 * Tout arrive rédigé par le serveur (libellés, valeurs avant et après) : la carte ne fait que les
 * ranger. Ce qui ne change pas tient en une ligne, sans détail.
 */

import { Flex, Tag, Text } from '@hubspot/ui-extensions';

import type {
  ChangementsApercu,
  DifferencesBloc,
  ElementModifie,
} from '../../api/types.ts';
import { Section } from '../Section.tsx';

const VIDE = '—';

function LigneElement({
  etiquette,
  variante,
  element,
}: {
  etiquette: string;
  variante: 'success' | 'info' | 'error';
  element: ElementModifie;
}) {
  return (
    <Flex direction="column" gap="flush">
      <Flex direction="row" gap="extra-small" align="center" wrap="wrap">
        <Tag inline variant={variante}>
          {etiquette}
        </Tag>
        <Text>{element.libelle}</Text>
      </Flex>
      {element.champs.map((champ) => (
        <Text key={champ.champ} variant="microcopy">
          {`${champ.libelle} : ${champ.avant ?? VIDE} → ${champ.apres ?? VIDE}`}
        </Text>
      ))}
    </Flex>
  );
}

function BlocDifferences({ bloc }: { bloc: DifferencesBloc }) {
  return (
    <Flex direction="column" gap="extra-small">
      <Text format={{ fontWeight: 'demibold' }}>{bloc.libelle}</Text>
      {bloc.ajoutes.map((element) => (
        <LigneElement
          key={`ajout-${element.libelle}`}
          etiquette="Ajout"
          variante="success"
          element={element}
        />
      ))}
      {bloc.modifies.map((element) => (
        <LigneElement
          key={`modif-${element.libelle}`}
          etiquette="Modif"
          variante="info"
          element={element}
        />
      ))}
      {bloc.retires.map((element) => (
        <LigneElement
          key={`retrait-${element.libelle}`}
          etiquette="Retrait"
          variante="error"
          element={element}
        />
      ))}
      {bloc.inchanges > 0 ? (
        <Text variant="microcopy">{`${bloc.inchanges} sans changement`}</Text>
      ) : null}
    </Flex>
  );
}

/** « Ce qui change » : rien quand l'application ne change rien. */
export function CeQuiChange({
  changements,
}: {
  changements: ChangementsApercu;
}) {
  const blocs = changements.differences.filter(
    (bloc) =>
      bloc.ajoutes.length + bloc.modifies.length + bloc.retires.length > 0 ||
      bloc.inchanges > 0,
  );
  if (blocs.length === 0) {
    return null;
  }
  return (
    <Section titre="Ce qui change">
      {blocs.map((bloc) => (
        <BlocDifferences key={bloc.bloc} bloc={bloc} />
      ))}
    </Section>
  );
}

/**
 * « Mis à jour dans HubSpot » : chaque propriété que l'application écrira est marquée d'un
 * avertissement jaune, avec sa valeur actuelle et la nouvelle ; puis l'écart du montant imprimé.
 */
export function MisAJourHubSpot({
  changements,
}: {
  changements: ChangementsApercu;
}) {
  const montant = changements.avertissement_montant;
  if (changements.proprietes_hubspot.length === 0 && !montant) {
    return null;
  }
  return (
    <Section titre="Mis à jour dans HubSpot">
      {changements.proprietes_hubspot.map((propriete) => (
        <Flex
          key={propriete.propriete}
          direction="row"
          gap="extra-small"
          align="center"
          wrap="wrap"
        >
          <Tag inline variant="warning">
            !
          </Tag>
          <Text format={{ fontWeight: 'demibold' }}>{propriete.libelle}</Text>
          <Text>{`${propriete.actuelle ?? VIDE} → ${propriete.nouvelle}`}</Text>
        </Flex>
      ))}
      {montant ? <Text variant="microcopy">{montant}</Text> : null}
    </Section>
  );
}
