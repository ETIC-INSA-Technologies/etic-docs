/**
 * Liste des documents référencés dans ETIC Docs, partagée par les sections
 * « Documents d'étude » (HUB-01) et « Gestion trésorerie » (HUB-02) : mêmes colonnes, mêmes
 * règles d'affichage, une seule implémentation à maintenir.
 *
 * Chaque entrée affiche son **type**, son **statut** et son **lien d'ouverture Drive**.
 * INT-04 : le fichier vit sur le Drive, la base ne stocke que la référence ; le lien est déduit
 * par le serveur de l'identifiant du fichier.
 */

import {
  Flex,
  Link,
  StatusTag,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';
import type { EmptyStateProps } from '@hubspot/ui-extensions';

import type { DocumentCarte } from '../api/types.ts';
import { varianteStatut } from '../format.ts';
import { EtatVideSection } from './EtatVideSection.tsx';
import { ExportPdf } from './generation/ExportPdf.tsx';

interface ProprietesListeDocuments {
  documents: DocumentCarte[];
  /** Message affiché quand la liste est vide — jamais d'écran vide (NFR-06). */
  messageVide: string;
  /** Illustration de l'état vide, prise dans le catalogue du SDK HubSpot. Chaque section
   *  choisit la sienne pour que l'état vide évoque son contenu (contrats, factures…). */
  imageVide: NonNullable<EmptyStateProps['imageName']>;
  /**
   * HUB-10 — export PDF d'un document généré (GEN-05). Omis par une section qui n'a rien à
   * exporter (la trésorerie, dont les factures viennent de Pennylane) ou par un utilisateur qui ne
   * peut pas écrire : le lien d'un PDF déjà produit reste alors affiché, sans bouton.
   */
  onExporterPdf?: (documentId: number) => void;
  exportPdfEnCours?: number | null;
}

export function ListeDocuments({
  documents,
  messageVide,
  imageVide,
  onExporterPdf,
  exportPdfEnCours,
}: ProprietesListeDocuments) {
  if (documents.length === 0) {
    return <EtatVideSection image={imageVide} message={messageVide} />;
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
        {documents.map((document) => (
          <TableRow key={document.id}>
            <TableCell width="max">
              <Flex direction="column" gap="flush">
                <Link href={{ url: document.lien_drive, external: true }}>
                  {document.nom_fichier}
                </Link>
                <Text variant="microcopy">{document.type_code}</Text>
                {/* HUB-10 — le PDF vit à côté du document, pas dans une autre vue. */}
                <ExportPdf
                  document={document}
                  onExporter={onExporterPdf}
                  exportEnCours={exportPdfEnCours}
                />
              </Flex>
            </TableCell>
            <TableCell width="min">
              <StatusTag variant={varianteStatut(document.statut)} hollow>
                {document.statut_libelle}
              </StatusTag>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
