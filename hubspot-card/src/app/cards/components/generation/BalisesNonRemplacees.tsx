/**
 * Génération forcée (GEN-21) : les informations que le document n'a pas reçues, dont la balise est
 * restée telle quelle, et où les compléter — rendu avec le contexte que la génération renvoie.
 *
 * Comme pour les données manquantes de la fenêtre, rien n'est reformulé : le libellé et la phrase
 * d'action viennent du serveur. La balise est redite pour être retrouvée dans le document.
 */

import {
  Alert,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';

import type { DonneeManquante } from '../../api/types.ts';

export function BalisesNonRemplacees({
  donnees,
}: {
  donnees: DonneeManquante[];
}) {
  if (donnees.length === 0) {
    return null;
  }
  return (
    <Alert
      title="Document généré avec des informations non remplies"
      variant="warning"
    >
      <Table bordered={false} density="compact" flush>
        <TableHead>
          <TableRow>
            <TableHeader width="min">Donnée</TableHeader>
            <TableHeader width="min">Balise</TableHeader>
            <TableHeader width="max">Où la compléter</TableHeader>
          </TableRow>
        </TableHead>
        <TableBody>
          {donnees.map((donnee, rang) => (
            <TableRow key={`${rang}-${donnee.cle}`}>
              <TableCell width="min">
                <Text format={{ fontWeight: 'demibold' }}>
                  {donnee.libelle}
                </Text>
              </TableCell>
              <TableCell width="min">
                <Text>{`{{${donnee.cle}}}`}</Text>
              </TableCell>
              <TableCell width="max">
                <Text>{donnee.message}</Text>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Alert>
  );
}
