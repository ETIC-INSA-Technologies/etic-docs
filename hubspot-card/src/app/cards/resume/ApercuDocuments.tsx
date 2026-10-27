/**
 * Aperçu des documents de l'étude (§7.1) : numéro de l'étude, puis chaque document — code, nom
 * et lien Drive, statut, lien du PDF s'il existe —, plus récent d'abord, les avenants sous leur
 * origine (`ListeDocuments`). Aucune action : elles se font dans la carte d'étude.
 */

import { Flex, Text } from '@hubspot/ui-extensions';

import type { ResumeCarte } from '../api/types.ts';
import type { ContexteAvecEtude } from '../components/AiguillageCarte.tsx';
import { ListeDocuments } from '../components/ListeDocuments.tsx';

interface ProprietesApercuDocuments {
  resume: ContexteAvecEtude<ResumeCarte>;
}

export function ApercuDocuments({ resume }: ProprietesApercuDocuments) {
  return (
    <Flex direction="column" gap="small">
      <Text format={{ fontWeight: 'demibold' }}>
        {`Étude ${resume.etude.numero}`}
      </Text>
      <ListeDocuments
        documents={resume.documents}
        messageVide="Aucun document pour cette étude."
        imageVide="electronicSignature"
      />
    </Flex>
  );
}
