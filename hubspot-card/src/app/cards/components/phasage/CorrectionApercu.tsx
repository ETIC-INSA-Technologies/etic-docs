/**
 * PHA-06 corrigeable (GEN-17) : l'aperçu d'une analyse prête se corrige **avant** sa confirmation,
 * avec l'éditeur de la fenêtre de génération — phases (leur prix du JEH, vide pour le prix par
 * défaut, et la répartition de leurs JEH, qui
 * remplace ici l'ancien « Modifier la répartition des JEH »), livrables, éléments client. Ici, les
 * phases s'ajoutent et se retirent aussi (2026-10-27) : le phasage n'est pas encore appliqué.
 *
 * La correction porte sur le résultat de l'analyse, pas sur le JSON d'étude : l'analyse servie en
 * retour porte l'aperçu recalculé, et c'est lui que la confirmation applique. Une phase qui ne
 * tombe pas juste n'est pas envoyée ; une correction que la transaction contredit est refusée par
 * le serveur, dont le message s'affiche sous les actions de l'onglet — l'analyse reste prête.
 *
 * Le parent donne la version de l'analyse pour clé : une correction enregistrée referme l'éditeur
 * sur l'aperçu recalculé, un refus le laisse ouvert avec la saisie.
 */

import { Button, Flex } from '@hubspot/ui-extensions';
import { useState } from 'react';

import type { AnalysePhasage, ApercuPhasage } from '../../api/types.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';
import { useSaisieSignalee } from '../../hooks/useSaisies.ts';
import type { CorrectionsEnvoyees } from '../../api/client.ts';
import { EditeurCorrections } from '../corrections/EditeurCorrections.tsx';

interface ProprietesCorrectionApercu {
  analyse: AnalysePhasage;
  apercu: ApercuPhasage;
  nomsIntervenants: ReadonlyMap<string, string>;
  actionEnCours: ActionPhasage | null;
  onCorriger: (corrections: CorrectionsEnvoyees) => void;
}

export function CorrectionApercu({
  analyse,
  apercu,
  nomsIntervenants,
  actionEnCours,
  onCorriger,
}: ProprietesCorrectionApercu) {
  const [ouverte, setOuverte] = useState(false);
  // Ouverte, la correction retient « Appliquer » : la saisie serait perdue sans un mot.
  useSaisieSignalee('correction', ouverte);
  // Intervenants entre qui répartir les JEH : ceux de la répartition (PHA-05), servie à plusieurs
  // seulement — seul, l'intervenant reçoit du serveur tous les JEH, sans saisie.
  const intervenants = analyse.repartition?.intervenants ?? [];

  if (!ouverte) {
    // Dans une ligne : seul dans la colonne de l'onglet, le bouton en prendrait toute la largeur.
    return (
      <Flex direction="row">
        <Button
          variant="secondary"
          size="sm"
          disabled={actionEnCours !== null}
          onClick={() => {
            setOuverte(true);
          }}
        >
          Corriger les phases, les livrables et les éléments client
        </Button>
      </Flex>
    );
  }

  return (
    <EditeurCorrections
      phases={apercu.phases}
      livrables={apercu.livrables}
      elementsClient={apercu.elements_client}
      optionsPhases={[]}
      intervenants={intervenants}
      nomsIntervenants={nomsIntervenants}
      repartitionStricte
      phasesModulables
      // Le prix du JEH se corrige ici seulement (PHA-04) : vide, le prix par défaut.
      prixJeh={{
        defaut: analyse.prix_jeh_defaut?.prix_jeh ?? null,
        phases: analyse.prix_jeh_defaut?.phases ?? [],
      }}
      avertissement="Rien n’est écrit au JSON d’étude avant la confirmation."
      libelleEnregistrer="Corriger l’aperçu"
      enregistrement={actionEnCours === 'correction'}
      occupe={actionEnCours !== null}
      onEnregistrer={onCorriger}
      onAnnuler={() => {
        setOuverte(false);
      }}
    />
  );
}
