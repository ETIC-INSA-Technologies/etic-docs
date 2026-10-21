/**
 * GEN-17 — la correction des phases, des livrables et des éléments client dans la fenêtre de
 * génération : les demandes `phases`, `livrables` et `elements_client` que le serveur sert
 * d'après la nature du type (PC, CE, BC : les trois ; PVF : les livrables), rendues par un seul
 * éditeur (`corrections/EditeurCorrections.tsx`).
 *
 * Repliée derrière « Corriger » : la fenêtre reste lisible tant qu'on ne corrige rien. Enregistrer
 * écrit le JSON d'étude **avant** la génération (§5.7) — l'avertissement le dit — et remplace
 * l'aperçu par celui que le serveur recalcule ; les incohérences créées s'affichent ensuite
 * (MET-17). La correction est toujours enregistrée ; un phasage incohérent rend ensuite l'aperçu
 * non générable — il le dit parmi ses incohérences ouvertes —, et « Générer » reste désactivé
 * jusqu'à ce qu'une correction ou HubSpot rétablisse la concordance (MET-10).
 *
 * Seule exception, refusée sans rien écrire : une répartition qui omet un intervenant ajouté
 * dans HubSpot pendant que la fenêtre était ouverte (`correction_incoherente`). Le refus relance
 * l'aperçu (`useGeneration.corriger`), et l'éditeur, resté ouvert, garde la saisie : il ajoute
 * le nouvel intervenant à la répartition de chaque phase — elle se lit et s'envoie d'après les
 * intervenants servis —, et une ligne dit d'y saisir sa part.
 */

import { Alert, Button, Flex, Text } from '@hubspot/ui-extensions';
import { useState } from 'react';

import type {
  DemandeElementsClient,
  DemandeLivrables,
  DemandePhases,
} from '../../api/types.ts';
import type { EtatGeneration } from '../../hooks/useGeneration.ts';
import { useSaisieSignalee } from '../../hooks/useSaisies.ts';
import { EditeurCorrections } from '../corrections/EditeurCorrections.tsx';
import { ListeIncoherences } from './IncoherencesOuvertes.tsx';

interface ProprietesCorrection {
  phases: DemandePhases | null;
  livrables: DemandeLivrables | null;
  elementsClient: DemandeElementsClient | null;
  generation: EtatGeneration;
  nomsIntervenants: ReadonlyMap<string, string>;
  occupe: boolean;
}

function pluriel(
  nombre: number,
  singulier: string,
  plurielDuMot: string,
): string {
  return `${nombre} ${nombre > 1 ? plurielDuMot : singulier}`;
}

/** « Corriger les phases, les livrables et les éléments client » : les listes servies. */
function libelleCorriger(listes: readonly string[]): string {
  const dites =
    listes.length < 2
      ? listes.join('')
      : `${listes.slice(0, -1).join(', ')} et ${listes[listes.length - 1]}`;
  return `Corriger ${dites}`;
}

export function Correction({
  phases,
  livrables,
  elementsClient,
  generation,
  nomsIntervenants,
  occupe,
}: ProprietesCorrection) {
  const [ouverte, setOuverte] = useState(false);
  // Les intervenants servis à l'ouverture : ceux qu'un aperçu relancé ajoute sont signalés.
  const [intervenantsOuverture, setIntervenantsOuverture] = useState<
    readonly string[]
  >([]);
  // Ouverte, la correction retient « Générer » : la saisie serait perdue sans un mot.
  useSaisieSignalee('correction', ouverte);
  const intervenants = phases?.intervenants ?? [];
  const ajoutes = intervenants.filter(
    (contact) => !intervenantsOuverture.includes(contact),
  );
  const resume = [
    phases ? pluriel(phases.phases.length, 'phase', 'phases') : null,
    livrables
      ? pluriel(livrables.livrables.length, 'livrable', 'livrables')
      : null,
    elementsClient
      ? pluriel(
          elementsClient.elements_client.length,
          'élément client',
          'éléments client',
        )
      : null,
  ]
    .filter(Boolean)
    .join(', ');
  const listes = [
    phases ? 'les phases' : null,
    livrables ? 'les livrables' : null,
    elementsClient ? 'les éléments client' : null,
  ].filter((liste): liste is string => liste !== null);
  const annoncees = generation.incoherencesCreees;

  if (ouverte) {
    return (
      <Flex direction="column" gap="small">
        {ajoutes.length > 0 ? (
          <Text>
            {ajoutes.length === 1
              ? 'Un intervenant a été ajouté à la transaction : saisissez sa part des JEH.'
              : 'Des intervenants ont été ajoutés à la transaction : saisissez leur part des JEH.'}
          </Text>
        ) : null}
        <EditeurCorrections
          phases={phases?.phases ?? null}
          livrables={livrables?.livrables ?? null}
          elementsClient={elementsClient?.elements_client ?? null}
          optionsPhases={livrables?.phases ?? elementsClient?.phases ?? []}
          intervenants={intervenants}
          nomsIntervenants={nomsIntervenants}
          repartitionStricte={false}
          avertissement="Enregistrer modifie le JSON d’étude."
          libelleEnregistrer="Enregistrer la correction"
          enregistrement={generation.actionEnCours === 'correction'}
          occupe={occupe}
          onAnnuler={() => {
            setOuverte(false);
          }}
          onEnregistrer={(corps) => {
            void generation.corriger(corps).then((enregistree) => {
              if (enregistree) {
                setOuverte(false);
              }
            });
          }}
        />
      </Flex>
    );
  }

  return (
    <Flex direction="column" gap="extra-small">
      <Flex direction="row" gap="small" align="center" wrap="wrap">
        <Text>{resume}</Text>
        <Button
          variant="secondary"
          size="sm"
          disabled={occupe}
          onClick={() => {
            setIntervenantsOuverture(intervenants);
            setOuverte(true);
          }}
        >
          {libelleCorriger(listes)}
        </Button>
      </Flex>
      {annoncees !== null && annoncees.length > 0 ? (
        <Alert title="Correction enregistrée" variant="warning">
          <ListeIncoherences incoherences={annoncees} />
        </Alert>
      ) : null}
      {annoncees !== null && annoncees.length === 0 ? (
        <Text variant="microcopy">Correction enregistrée.</Text>
      ) : null}
    </Flex>
  );
}
