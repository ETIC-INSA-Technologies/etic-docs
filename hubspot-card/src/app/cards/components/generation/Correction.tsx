/**
 * GEN-17 — la correction des phases, des livrables et des éléments client dans la fenêtre de
 * génération : les demandes `phases`, `livrables` et `elements_client` que le serveur sert
 * d'après la nature du type (PC, CE, BC : les trois ; PVF : les livrables), rendues par un seul
 * éditeur (`corrections/EditeurCorrections.tsx`).
 *
 * Repliée derrière « Corriger » : la fenêtre reste lisible tant qu'on ne corrige rien. Enregistrer
 * écrit le JSON d'étude **avant** la génération (§5.7) — l'avertissement le dit — et remplace
 * l'aperçu par celui que le serveur recalcule ; les incohérences créées s'affichent ensuite
 * (MET-17). La correction est toujours enregistrée ; un contenu incohérent rend ensuite l'aperçu
 * non générable — il le dit parmi ses incohérences ouvertes —, et « Générer » reste désactivé
 * jusqu'à ce qu'une correction ou HubSpot rétablisse la concordance (MET-10).
 *
 * Seule exception, refusée sans rien écrire : une répartition qui omet un intervenant ajouté
 * dans HubSpot pendant que la fenêtre était ouverte (`correction_incoherente`). Le refus relance
 * l'aperçu (`useGeneration.corriger`), et l'éditeur, resté ouvert, garde la saisie : il ajoute
 * le nouvel intervenant à la répartition de chaque phase — elle se lit et s'envoie d'après les
 * intervenants servis —, et une ligne dit d'y saisir sa part.
 */

import { Button, Flex, Text } from '@hubspot/ui-extensions';
import { useState } from 'react';

import type {
  CorrectionsContenuEnvoyees,
  SyntheseCorrigee,
} from '../../api/client.ts';
import type {
  DemandeElementsClient,
  DemandeLivrables,
  DemandePhases,
  OptionPhase,
} from '../../api/types.ts';
import type {
  ElementClientServi,
  LivrableServi,
  PhaseServie,
  PrixJehCorrigeable,
} from '../../corrections.ts';
import { pluriel } from '../../format.ts';
import type { EtatGeneration } from '../../hooks/useGeneration.ts';
import { useSaisieSignalee } from '../../hooks/useSaisies.ts';
import {
  EditeurCorrections,
  type CibleEditeur,
} from '../corrections/EditeurCorrections.tsx';
import { AnnonceCorrection } from './IncoherencesOuvertes.tsx';

interface ProprietesCorrection {
  phases: DemandePhases | null;
  livrables: DemandeLivrables | null;
  elementsClient: DemandeElementsClient | null;
  generation: EtatGeneration;
  nomsIntervenants: ReadonlyMap<string, string>;
  occupe: boolean;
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

  if (ouverte) {
    return (
      <EditeurCorrectionJson
        phases={phases?.phases ?? null}
        livrables={livrables?.livrables ?? null}
        elementsClient={elementsClient?.elements_client ?? null}
        optionsPhases={livrables?.phases ?? elementsClient?.phases ?? []}
        intervenants={intervenants}
        intervenantsOuverture={intervenantsOuverture}
        nomsIntervenants={nomsIntervenants}
        enregistrement={generation.actionEnCours === 'correction'}
        occupe={occupe}
        onFermer={() => {
          setOuverte(false);
        }}
        onCorriger={generation.corriger}
      />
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
      <AnnonceCorrection incoherences={generation.incoherencesCreees} />
    </Flex>
  );
}

interface ProprietesEditeurCorrectionJson {
  phases: readonly PhaseServie[] | null;
  livrables: readonly LivrableServi[] | null;
  elementsClient: readonly ElementClientServi[] | null;
  optionsPhases: readonly OptionPhase[];
  intervenants: readonly string[];
  /** Les intervenants servis à l'ouverture : ceux qu'une relecture ajoute sont signalés. */
  intervenantsOuverture: readonly string[];
  nomsIntervenants: ReadonlyMap<string, string>;
  enregistrement: boolean;
  occupe: boolean;
  onFermer: () => void;
  /** Enregistre ; vrai si la correction l'est — l'éditeur se referme alors. La synthèse n'y
   *  figure que si elle a été servie (`synthese`). */
  onCorriger: (corps: CorrectionsContenuEnvoyees) => Promise<boolean>;
  /** Ce que l'éditeur montre seul (le bouton d'une incohérence) ; absent : tout. */
  cible?: CibleEditeur | undefined;
  /** Numéros des phases que l'incohérence envoie reprendre, ouvertes « à corriger ». */
  phasesAReprendre?: readonly number[];
  /** Les phases s'ajoutent, se retirent et prennent leur prix (onglet Contenu, éditeur
   *  complet) ; sinon, elles se corrigent à leur place, sans prix. */
  phasesModulables?: boolean;
  prixJeh?: PrixJehCorrigeable | null;
  /** La synthèse corrigée avec les listes (onglet Contenu, éditeur complet). */
  synthese?: SyntheseCorrigee | null;
}

/**
 * L'éditeur ouvert d'une correction qui écrit le JSON d'étude (GEN-17) : celle de la fenêtre de
 * génération et celle de l'onglet Contenu. Un intervenant ajouté dans HubSpot depuis l'ouverture
 * — servi après le refus `correction_incoherente` — est signalé : sa part reste à saisir.
 */
export function EditeurCorrectionJson({
  intervenants,
  intervenantsOuverture,
  onFermer,
  onCorriger,
  ...editeur
}: ProprietesEditeurCorrectionJson) {
  const ajoutes = intervenants.filter(
    (contact) => !intervenantsOuverture.includes(contact),
  );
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
        {...editeur}
        intervenants={intervenants}
        repartitionStricte={false}
        avertissement="La correction est enregistrée sur l’étude."
        libelleEnregistrer="Enregistrer la correction"
        onAnnuler={onFermer}
        onEnregistrer={(corps) => {
          void onCorriger(corps).then((enregistree) => {
            if (enregistree) {
              onFermer();
            }
          });
        }}
      />
    </Flex>
  );
}
