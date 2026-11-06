/**
 * Liste des documents de l'aperçu de la barre latérale (§7.1) : une table étroite à deux colonnes.
 *
 * Chaque entrée affiche sa **désignation** servie (`RM2`, `CE AV1`…), qui ouvre le fichier sur le
 * Drive, le lien de son PDF s'il est exporté, le membre qui l'a ajouté quand son nom est connu, et
 * son **statut**. Les avenants (§15.14) s'affichent sous leur document d'origine (`avenants.ts`).
 *
 * **Aucune action** : l'aperçu ne tire pas la génération. Les cellules (statut, lien Drive, PDF)
 * sont celles des tableaux de la carte d'étude (`CellulesDocument.tsx`, `LienPdf.tsx`).
 */

import {
  Flex,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';
import type { IllustrationProps } from '@hubspot/ui-extensions';
import { useMemo } from 'react';

import type { DocumentResume } from '../api/types.ts';
import { ordonnerAvecAvenants, type LigneDocument } from '../avenants.ts';
import { LienDocument, StatutDocument } from './CellulesDocument.tsx';
import { EtatVide } from './EtatVide.tsx';
import { LienPdf } from './LienPdf.tsx';

/** Désignation et lien du PDF d'un document : la cellule principale de la liste. */
function IdentiteDocument({ ligne }: { ligne: LigneDocument }) {
  const { document } = ligne;
  const lien = (
    <LienDocument document={document} texte={document.designation} />
  );
  return (
    <Flex direction="column" gap="flush">
      {ligne.sousSonOrigine ? (
        <Flex direction="row" gap="extra-small" align="center">
          <Text>↳</Text>
          {lien}
        </Flex>
      ) : (
        lien
      )}
      <Flex direction="row" gap="small" align="center" wrap="wrap">
        <LienPdf document={document} />
      </Flex>
      {document.cree_par_nom ? (
        <Text variant="microcopy">{`Ajouté par ${document.cree_par_nom}`}</Text>
      ) : null}
    </Flex>
  );
}

interface ProprietesListeDocuments {
  documents: DocumentResume[];
  /** Message affiché quand la liste est vide — jamais d'écran vide (NFR-06). */
  messageVide: string;
  /** Illustration de l'état vide, prise dans le catalogue du SDK HubSpot. */
  imageVide: IllustrationProps['name'];
}

export function ListeDocuments({
  documents,
  messageVide,
  imageVide,
}: ProprietesListeDocuments) {
  const lignes = useMemo(() => ordonnerAvecAvenants(documents), [documents]);

  if (documents.length === 0) {
    return <EtatVide image={imageVide} message={messageVide} />;
  }

  return (
    <Table bordered={false} density="compact" flush>
      <TableHead>
        <TableRow>
          <TableHeader width="max">Document</TableHeader>
          <TableHeader width="min">Statut</TableHeader>
        </TableRow>
      </TableHead>
      <TableBody>
        {lignes.map((ligne) => (
          <TableRow key={ligne.document.id}>
            <TableCell width="max">
              <IdentiteDocument ligne={ligne} />
            </TableCell>
            <TableCell width="min">
              <StatutDocument document={ligne.document} />
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
