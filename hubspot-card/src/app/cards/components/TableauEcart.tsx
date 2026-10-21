/**
 * Tableau d'écart entre ce que porte ETIC Docs et ce que porte HubSpot : une ligne par donnée
 * qui se compare, libellés et valeurs rédigés par le serveur (`LigneComparaison`).
 */

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  Text,
} from '@hubspot/ui-extensions';

interface LigneEcart {
  libelle: string;
  etic_docs: string;
  hubspot: string;
}

interface ProprietesTableauEcart {
  lignes: LigneEcart[];
  /** Colonne de la donnée comparée ; à omettre quand un titre la nomme déjà. */
  colonneDonnee?: boolean;
  /** En-têtes des deux colonnes de valeurs (ETIC Docs, HubSpot par défaut). */
  entetes?: [string, string];
}

export function TableauEcart({
  lignes,
  colonneDonnee = true,
  entetes = ['ETIC Docs', 'HubSpot'],
}: ProprietesTableauEcart) {
  if (lignes.length === 0) {
    return null;
  }
  return (
    <Table bordered={false} density="compact" flush>
      <TableHead>
        <TableRow>
          {colonneDonnee ? <TableHeader>Donnée</TableHeader> : null}
          <TableHeader>{entetes[0]}</TableHeader>
          <TableHeader>{entetes[1]}</TableHeader>
        </TableRow>
      </TableHead>
      <TableBody>
        {lignes.map((ligne) => (
          <TableRow key={ligne.libelle}>
            {colonneDonnee ? (
              <TableCell>
                <Text format={{ fontWeight: 'demibold' }}>{ligne.libelle}</Text>
              </TableCell>
            ) : null}
            <TableCell>{ligne.etic_docs}</TableCell>
            <TableCell>{ligne.hubspot}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}
