/**
 * Résultat d'une analyse `incomplete` (PHA-10), présenté à la place de l'aperçu : rien n'est encore
 * calculé, ni totaux ni changements, tant qu'un manque bloquant reste. Chaque bloc se replie sous
 * son titre ; ce que le document ne dit pas s'y lit en « ? » et se complète par « À compléter ».
 */

import { Accordion, Flex, Text } from '@hubspot/ui-extensions';

import type {
  ElementClientResultat,
  LivrableResultat,
  PhaseResultat,
  ResultatAnalyse,
} from '../../api/types.ts';
import {
  periodeDePhase,
  phaseDuLivrable,
  phasesDeLElement,
  semainesDePhase,
} from '../BlocsContenu.tsx';

/** Une phase en une ligne : son titre, ses JEH, sa place — semaines, à défaut dates. */
function resumerPhase(phase: PhaseResultat): string {
  return [
    `Phase ${phase.numero}`,
    phase.titre,
    `${phase.nb_jeh ?? '?'} JEH`,
    semainesDePhase(phase) ?? periodeDePhase(phase),
  ]
    .filter((morceau) => morceau)
    .join(' · ');
}

/** Un livrable ou un élément client en une ligne, avec sa phase quand il en a une. */
function resumerElement(
  element: LivrableResultat | ElementClientResultat,
  phases: string | null,
): string {
  return [
    element.nom,
    element.format,
    phases,
    element.fonctionnalites,
    element.utilisation,
    element.ressources,
    'limites' in element ? element.limites : null,
  ]
    .filter((morceau) => morceau)
    .join(' · ');
}

export function ResultatIncomplet({ resultat }: { resultat: ResultatAnalyse }) {
  const { synthese } = resultat;
  const lignesSynthese = [
    synthese.description,
    synthese.objectifs,
    synthese.limites,
  ].filter((texte) => texte);
  return (
    <Flex direction="column" gap="extra-small">
      <Accordion
        title={`Phases (${resultat.phases.length})`}
        size="extra-small"
        defaultOpen
      >
        {resultat.phases.length === 0 ? (
          <Text variant="microcopy">Aucune phase.</Text>
        ) : (
          <Flex direction="column" gap="extra-small">
            {resultat.phases.map((phase) => (
              <Text key={phase.numero}>{resumerPhase(phase)}</Text>
            ))}
          </Flex>
        )}
      </Accordion>
      <Accordion
        title={`Livrables (${resultat.livrables.length})`}
        size="extra-small"
      >
        <Flex direction="column" gap="extra-small">
          {resultat.livrables.map((livrable) => (
            <Text key={livrable.nom}>
              {resumerElement(
                livrable,
                livrable.phase !== null ? phaseDuLivrable(livrable) : null,
              )}
            </Text>
          ))}
        </Flex>
      </Accordion>
      <Accordion
        title={`Éléments à fournir par le client (${resultat.elements_client.length})`}
        size="extra-small"
      >
        <Flex direction="column" gap="extra-small">
          {resultat.elements_client.map((element) => (
            <Text key={element.nom}>
              {resumerElement(
                element,
                element.phases.length > 0 ? phasesDeLElement(element) : null,
              )}
            </Text>
          ))}
        </Flex>
      </Accordion>
      {lignesSynthese.length > 0 ? (
        <Accordion title="Synthèse" size="extra-small">
          <Flex direction="column" gap="extra-small">
            {lignesSynthese.map((texte) => (
              <Text key={texte}>{texte}</Text>
            ))}
          </Flex>
        </Accordion>
      ) : null}
    </Flex>
  );
}
