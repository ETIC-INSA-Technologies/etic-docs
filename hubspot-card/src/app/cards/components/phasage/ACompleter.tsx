/**
 * « À compléter » (PHA-10) : ce que l'analyse n'a pas pu établir. Une ligne par manque, nommée par
 * son élément (« Phase 2 — nombre de JEH »), les bloquants d'abord ; les facultatifs, repliés en
 * une ligne. Chaque ligne ouvre l'éditeur de la fenêtre de génération **sur ce seul élément** :
 * jamais le formulaire entier. La synthèse, que la fenêtre ne porte pas, a le sien
 * (`CorrectionSynthese`).
 *
 * Le serveur classe les manques et dit quel élément chacun ouvre ; la carte ne fait que les
 * présenter. Une correction enregistrée renvoie l'analyse : le parent donne la version pour clé,
 * et l'éditeur se referme sur la liste recalculée.
 */

import { Accordion, Button, Flex, Text } from '@hubspot/ui-extensions';
import { useState } from 'react';

import type {
  CorrectionAnalyseEnvoyee,
  SyntheseCorrigee,
} from '../../api/client.ts';
import type { AnalysePhasage, ManquePhasage } from '../../api/types.ts';
import type {
  ElementClientServi,
  LivrableServi,
  PhaseServie,
} from '../../corrections.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';
import { useSaisieSignalee } from '../../hooks/useSaisies.ts';
import { phasesDuResultat } from '../../phasage.ts';
import { EditeurCorrections } from '../corrections/EditeurCorrections.tsx';
import { Section } from '../Section.tsx';
import { EditeurConventionCadre } from './CorrectionConventionCadre.tsx';
import { CorrectionSynthese } from './CorrectionSynthese.tsx';

/** « 3 facultatifs » : le libellé du repli, repris dans le compte. */
function libelleFacultatifs(nombre: number): string {
  return `${nombre} facultatif${nombre > 1 ? 's' : ''}`;
}

/** Le compte en une ligne : « 2 pour appliquer · 3 facultatifs ». */
function compterManques(bloquants: number, facultatifs: number): string {
  return [
    bloquants > 0 ? `${bloquants} pour appliquer` : null,
    facultatifs > 0 ? libelleFacultatifs(facultatifs) : null,
  ]
    .filter((morceau) => morceau)
    .join(' · ');
}

interface ElementsCorrigeables {
  phases: readonly PhaseServie[];
  livrables: readonly LivrableServi[];
  elementsClient: readonly ElementClientServi[];
  synthese: SyntheseCorrigee;
}

/** Ce que l'éditeur corrige : le résultat d'une analyse incomplète, l'aperçu d'une prête. */
function elementsDe(analyse: AnalysePhasage): ElementsCorrigeables | null {
  if (analyse.resultat !== null) {
    return {
      phases: phasesDuResultat(analyse.resultat, analyse.repartition),
      livrables: analyse.resultat.livrables,
      elementsClient: analyse.resultat.elements_client,
      synthese: analyse.resultat.synthese,
    };
  }
  if (analyse.apercu !== null) {
    return {
      phases: analyse.apercu.phases,
      livrables: analyse.apercu.livrables,
      elementsClient: analyse.apercu.elements_client,
      synthese: analyse.apercu.synthese,
    };
  }
  return null;
}

function LigneManque({
  manque,
  completable,
  occupe,
  onCompleter,
}: {
  manque: ManquePhasage;
  completable: boolean;
  occupe: boolean;
  onCompleter: () => void;
}) {
  return (
    <Flex
      direction="row"
      justify="between"
      align="center"
      gap="small"
      wrap="wrap"
    >
      <Flex direction="column" gap="flush">
        <Text format={{ fontWeight: 'demibold' }}>
          {manque.element_libelle}
        </Text>
        <Text variant="microcopy">{manque.raison}</Text>
      </Flex>
      {completable ? (
        <Button
          variant="secondary"
          size="sm"
          disabled={occupe}
          onClick={onCompleter}
        >
          Compléter
        </Button>
      ) : null}
    </Flex>
  );
}

interface ProprietesACompleter {
  analyse: AnalysePhasage;
  nomsIntervenants: ReadonlyMap<string, string>;
  /** Droit d'écriture et analyse ouverte : sans, les lignes se lisent sans bouton. */
  ecriture: boolean;
  actionEnCours: ActionPhasage | null;
  onCorriger: (corrections: CorrectionAnalyseEnvoyee) => void;
  /** L'analyse d'une CC : sa synthèse se corrige avec son type de client (§5.6). */
  conventionCadre: boolean;
}

export function ACompleter({
  analyse,
  nomsIntervenants,
  ecriture,
  actionEnCours,
  onCorriger,
  conventionCadre,
}: ProprietesACompleter) {
  const [choisi, setChoisi] = useState<ManquePhasage | null>(null);
  // Ouvert, l'éditeur retient « Appliquer » : la saisie serait perdue sans un mot.
  useSaisieSignalee('completion', choisi !== null);
  const manques = analyse.manques;
  if (manques.length === 0) {
    return null;
  }
  const bloquants = manques.filter((manque) => manque.bloquant);
  const facultatifs = manques.filter((manque) => !manque.bloquant);
  const elements = elementsDe(analyse);
  const occupe = actionEnCours !== null;

  const ligne = (manque: ManquePhasage) => (
    <LigneManque
      key={`${manque.champ}-${manque.cible.rang ?? 'liste'}`}
      manque={manque}
      completable={
        ecriture && elements !== null && manque.cible.type !== 'autre'
      }
      occupe={occupe}
      onCompleter={() => {
        setChoisi(manque);
      }}
    />
  );

  const cible = choisi?.cible;
  return (
    <Section
      titre="À compléter"
      description={compterManques(bloquants.length, facultatifs.length)}
    >
      {bloquants.map(ligne)}
      {facultatifs.length > 0 ? (
        <Accordion
          title={libelleFacultatifs(facultatifs.length)}
          size="extra-small"
        >
          <Flex direction="column" gap="small">
            {facultatifs.map(ligne)}
          </Flex>
        </Accordion>
      ) : null}
      {choisi && cible && cible.type !== 'autre' && elements ? (
        <Flex direction="column" gap="small">
          <Text format={{ fontWeight: 'demibold' }}>
            {choisi.element_libelle}
          </Text>
          {cible.type === 'synthese' && conventionCadre && analyse.apercu ? (
            // Une CC corrige sa synthèse avec ses objectifs et son type de client (§5.6).
            <EditeurConventionCadre
              apercu={analyse.apercu}
              actionEnCours={actionEnCours}
              onCorriger={onCorriger}
              onAnnuler={() => {
                setChoisi(null);
              }}
            />
          ) : cible.type === 'synthese' ? (
            <CorrectionSynthese
              synthese={elements.synthese}
              enregistrement={actionEnCours === 'correction'}
              occupe={occupe}
              onEnregistrer={(synthese) => {
                onCorriger({ synthese });
              }}
              onAnnuler={() => {
                setChoisi(null);
              }}
            />
          ) : (
            <EditeurCorrections
              phases={elements.phases}
              livrables={elements.livrables}
              elementsClient={elements.elementsClient}
              optionsPhases={[]}
              intervenants={analyse.repartition?.intervenants ?? []}
              nomsIntervenants={nomsIntervenants}
              repartitionStricte
              phasesModulables
              prixJeh={{
                defaut: analyse.prix_jeh_defaut?.prix_jeh ?? null,
                phases: analyse.prix_jeh_defaut?.phases ?? [],
              }}
              cible={{ type: cible.type, rang: cible.rang }}
              avertissement="Rien n’est appliqué à l’étude avant la confirmation."
              libelleEnregistrer="Enregistrer"
              enregistrement={actionEnCours === 'correction'}
              occupe={occupe}
              onEnregistrer={onCorriger}
              onAnnuler={() => {
                setChoisi(null);
              }}
            />
          )}
        </Flex>
      ) : null}
    </Section>
  );
}
