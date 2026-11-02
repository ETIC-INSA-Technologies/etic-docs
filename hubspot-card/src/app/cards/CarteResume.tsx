/**
 * Carte de la barre latérale droite de la fiche Transaction : l'aperçu des documents de l'étude
 * (cahier §7.1, §15.31).
 *
 * Point d'entrée déclaré dans `etic-docs-card-hsmeta.json`. Une seule lecture, à l'ouverture
 * (`GET /carte/resume`, lue en base seule) ; aucune action ni incohérence, et du phasage le seul
 * lien de son PDF (§15.40) : tout se fait dans la carte d'étude de la colonne du milieu. Seul
 * « Réessayer », sur une erreur, relance la lecture (NFR-06).
 *
 * Ce dossier n'importe ni les fenêtres d'action, ni le phasage, ni la carte du milieu : la règle
 * `no-restricted-imports` d'`eslint.config.js` le garantit.
 */

import { hubspot } from '@hubspot/ui-extensions';

import { AiguillageCarte } from './components/AiguillageCarte.tsx';
import { EtatVide } from './components/EtatVide.tsx';
import type {
  EmplacementBarreLaterale,
  ProprietesExtension,
} from './extension.ts';
import { ApercuDocuments } from './resume/ApercuDocuments.tsx';
import { useResumeCarte } from './resume/useResumeCarte.ts';

hubspot.extend<EmplacementBarreLaterale>(({ context, actions }) => (
  <CarteResume context={context} actions={actions} />
));

/** Exportée pour les tests (`CarteResume.test.tsx`) ; HubSpot ne monte que `hubspot.extend`. */
export function CarteResume({
  context,
}: ProprietesExtension<EmplacementBarreLaterale>) {
  // `objectTypes` du fichier de configuration : la carte n'est montée que sur une transaction.
  const etat = useResumeCarte(String(context.crm.objectId));

  return (
    <AiguillageCarte
      etat={etat}
      sansEtude={
        <EtatVide
          image="deals"
          message="Aucune étude ETIC Docs n’est rattachée à cette transaction."
        />
      }
    >
      {(resume) => <ApercuDocuments resume={resume} />}
    </AiguillageCarte>
  );
}
