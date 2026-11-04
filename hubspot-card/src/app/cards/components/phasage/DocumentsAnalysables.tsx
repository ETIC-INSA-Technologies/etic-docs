/**
 * Lancer l'analyse depuis un document de l'étude — PC, CE ou BC (PHA-08) : la liste que le serveur
 * sert, nature et nom, un bouton « Analyser » par ligne. Le document n'est ni modifié ni déplacé.
 *
 * Une étude n'a qu'une analyse ouverte à la fois : en lancer une autre abandonne la précédente,
 * ce que le serveur n'accepte qu'avec `reprise`. Un premier clic dit la conséquence, un second
 * l'accepte — comme « Reprendre de zéro ». Les refus (format, taille, document absent du Drive)
 * arrivent avec leur message, affiché par l'onglet sous ses actions.
 */

import { Flex, Tag, Text } from '@hubspot/ui-extensions';

import type {
  DocumentAnalysable,
  StatutDocument as StatutDocumentCode,
} from '../../api/types.ts';
import type { ActionPhasage } from '../../hooks/usePhasage.ts';
import { LienDocument, StatutDocument } from '../CellulesDocument.tsx';
import { Section } from '../Section.tsx';
import { BoutonReprise } from './BoutonReprise.tsx';

interface ProprietesDocumentsAnalysables {
  documents: readonly DocumentAnalysable[];
  /** Une analyse ouverte serait abandonnée : le lancement se confirme. */
  analyseOuverte: boolean;
  /** Document que l'analyse affichée a lu ; `null` : un fichier déposé, ou aucune analyse. */
  documentSource: number | null;
  actionEnCours: ActionPhasage | null;
  onAnalyser: (documentId: number, reprise: boolean) => void;
}

export function DocumentsAnalysables({
  documents,
  analyseOuverte,
  documentSource,
  actionEnCours,
  onAnalyser,
}: ProprietesDocumentsAnalysables) {
  if (documents.length === 0) {
    return null;
  }
  return (
    <Section titre="Analyser un document de l’étude">
      {documents.map((document) => (
        <Flex key={document.id} direction="column" gap="extra-small">
          <Flex
            direction="row"
            justify="between"
            align="center"
            gap="small"
            wrap="wrap"
          >
            <Flex direction="row" gap="extra-small" align="center" wrap="wrap">
              <Tag inline>{document.nature}</Tag>
              <LienDocument document={document} texte={document.nom_fichier} />
              <Text variant="microcopy">
                {[
                  document.nature_libelle,
                  document.id === documentSource ? 'source de l’analyse' : null,
                ]
                  .filter((morceau) => morceau)
                  .join(' · ')}
              </Text>
              <StatutDocument
                document={{
                  // Le serveur type le statut en chaîne ; ce sont les trois codes d'un document.
                  statut: document.statut as StatutDocumentCode,
                  statut_libelle: document.statut_libelle,
                }}
              />
            </Flex>
            <BoutonReprise
              actionEnCours={actionEnCours}
              action="document"
              libelle="Analyser"
              avertissement="L’analyse ouverte sera abandonnée : son résultat ne pourra plus être appliqué."
              libelleConfirmation="Confirmer et analyser"
              confirmer={analyseOuverte}
              refermerApres
              onReprendre={() => {
                onAnalyser(document.id, analyseOuverte);
              }}
            />
          </Flex>
        </Flex>
      ))}
    </Section>
  );
}
