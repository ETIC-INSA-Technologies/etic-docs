/**
 * Liste des documents référencés dans ETIC Docs, partagée par les sections
 * « Documents d'étude » (HUB-01) et « Gestion trésorerie » (HUB-02) : mêmes colonnes, mêmes
 * règles d'affichage, une seule implémentation à maintenir.
 *
 * Chaque entrée affiche son **type**, son **statut** et son **lien d'ouverture Drive**.
 * INT-04 : le fichier vit sur le Drive, la base ne stocke que la référence ; le lien est déduit
 * par le serveur de l'identifiant du fichier.
 *
 * Les avenants (§15.14) s'affichent sous leur document d'origine, avec leur rang (`avenants.ts`),
 * et un document signé qui peut en recevoir un porte l'action « + → Faire un avenant ».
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
import type { IllustrationProps } from '@hubspot/ui-extensions';
import { useMemo } from 'react';

import type { DocumentCarte } from '../api/types.ts';
import {
  codeAffiche,
  ordonnerAvecAvenants,
  type LigneDocument,
} from '../avenants.ts';
import { varianteStatut } from '../format.ts';
import { EtatVideSection } from './EtatVideSection.tsx';
import {
  ActionAvenant,
  type ContexteAvenant,
} from './generation/ActionAvenant.tsx';
import { ExportPdf } from './generation/ExportPdf.tsx';

interface ProprietesIdentiteDocument {
  ligne: LigneDocument;
  /** HUB-10 — export PDF ; omis quand l'utilisateur ne peut pas écrire. */
  onExporterPdf?: (documentId: number) => void;
  exportPdfEnCours?: number | null;
  /** « + → Faire un avenant » ; omis par une section qui n'en génère pas ou en lecture seule. */
  avenant?: ContexteAvenant;
}

/**
 * Nom, code et actions d'un document : la cellule de `ListeDocuments`, et la ligne d'un document
 * sous son intervenant (`SectionIntervenants`).
 */
export function IdentiteDocument({
  ligne,
  onExporterPdf,
  exportPdfEnCours,
  avenant,
}: ProprietesIdentiteDocument) {
  const { document } = ligne;
  const lien = (
    <Link href={{ url: document.lien_drive, external: true }}>
      {document.nom_fichier}
    </Link>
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
      <Text variant="microcopy">{codeAffiche(document)}</Text>
      <Flex direction="row" gap="small" align="center" wrap="wrap">
        {/* HUB-10 — le PDF vit à côté du document, pas dans une autre vue. */}
        <ExportPdf
          document={document}
          onExporter={onExporterPdf}
          exportEnCours={exportPdfEnCours}
        />
        {/* Monté seulement s'il propose quelque chose : chaque action porte son état de
            génération, inutile sur les lignes qui ne peuvent pas recevoir d'avenant. */}
        {avenant && document.types_avenant_possibles.length > 0 ? (
          <ActionAvenant document={document} contexte={avenant} />
        ) : null}
      </Flex>
    </Flex>
  );
}

interface ProprietesListeDocuments {
  documents: DocumentCarte[];
  /** Message affiché quand la liste est vide — jamais d'écran vide (NFR-06). */
  messageVide: string;
  /** Illustration de l'état vide, prise dans le catalogue du SDK HubSpot. Chaque section
   *  choisit la sienne pour que l'état vide évoque son contenu (contrats, factures…). */
  imageVide: IllustrationProps['name'];
  /**
   * HUB-10 — export PDF d'un document généré (GEN-05). Omis par une section qui n'a rien à
   * exporter (la trésorerie, dont les factures viennent de Pennylane) ou par un utilisateur qui ne
   * peut pas écrire : le lien d'un PDF déjà produit reste alors affiché, sans bouton.
   */
  onExporterPdf?: (documentId: number) => void;
  exportPdfEnCours?: number | null;
  /** « + → Faire un avenant » (§15.14) ; omis comme `onExporterPdf`. */
  avenant?: ContexteAvenant;
}

export function ListeDocuments({
  documents,
  messageVide,
  imageVide,
  onExporterPdf,
  exportPdfEnCours,
  avenant,
}: ProprietesListeDocuments) {
  const lignes = useMemo(() => ordonnerAvecAvenants(documents), [documents]);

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
        {lignes.map((ligne) => (
          <TableRow key={ligne.document.id}>
            <TableCell width="max">
              <IdentiteDocument
                ligne={ligne}
                onExporterPdf={onExporterPdf}
                exportPdfEnCours={exportPdfEnCours}
                avenant={avenant}
              />
            </TableCell>
            <TableCell width="min">
              <StatusTag variant={varianteStatut(ligne.document.statut)} hollow>
                {ligne.document.statut_libelle}
              </StatusTag>
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
