/**
 * Liste des documents référencés dans ETIC Docs, partagée par les sections
 * « Documents d'étude » (HUB-01) et « Gestion trésorerie » (HUB-02) : mêmes colonnes, mêmes
 * règles d'affichage, une seule implémentation à maintenir.
 *
 * Chaque entrée affiche son **type**, son **statut** et son **lien d'ouverture Drive**.
 * INT-04 : le fichier vit sur le Drive, la base ne stocke que la référence ; un document sans
 * lien s'affiche sans lien plutôt qu'avec un lien mort.
 */

import {
  EmptyState,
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
import { libelleDocument, libelleStatut, varianteStatut } from '../format.ts';

interface ProprietesListeDocuments {
  documents: DocumentCarte[];
  /** Message affiché quand la liste est vide — jamais d'écran vide (NFR-06). */
  messageVide: string;
  /** Illustration de l'état vide, prise dans le catalogue du SDK HubSpot. Chaque section
   *  choisit la sienne pour que l'état vide évoque son contenu (contrats, factures…). */
  imageVide: NonNullable<EmptyStateProps['imageName']>;
}

export function ListeDocuments({
  documents,
  messageVide,
  imageVide,
}: ProprietesListeDocuments) {
  if (documents.length === 0) {
    return (
      <EmptyState layout="vertical" imageName={imageVide} flush>
        <Text variant="microcopy">{messageVide}</Text>
      </EmptyState>
    );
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
        {documents.map((document) => {
          const libelle = libelleDocument(
            document.nom_fichier,
            document.type_code,
          );
          return (
            <TableRow key={String(document.id)}>
              <TableCell width="max">
                <Flex direction="column" gap="flush">
                  {document.lien_drive ? (
                    <Link href={{ url: document.lien_drive, external: true }}>
                      {libelle}
                    </Link>
                  ) : (
                    <Text>{libelle}</Text>
                  )}
                  <Text variant="microcopy">
                    {document.type_code ?? 'type inconnu'}
                    {document.lien_drive ? '' : ' — aucun lien Drive'}
                  </Text>
                </Flex>
              </TableCell>
              <TableCell width="min">
                <StatusTag variant={varianteStatut(document.statut)} hollow>
                  {libelleStatut(document.statut)}
                </StatusTag>
              </TableCell>
            </TableRow>
          );
        })}
      </TableBody>
    </Table>
  );
}
