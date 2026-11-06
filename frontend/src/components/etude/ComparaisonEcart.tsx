import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@etic-insa/ui";
import type { LigneComparaison } from "../../types/api";

/**
 * Un écart tel qu'il se lit : ce qui se compare côte à côte (HubSpot à gauche), puis le
 * message — les constats sans contrepartie, et la conduite à tenir. Tout est rédigé par le
 * serveur (libellés, montants, dates) : rien n'est reformaté ici.
 */
export function ComparaisonEcart({
  comparaison,
  message,
  entetes = ["HubSpot", "ETIC Docs"],
}: {
  comparaison: readonly LigneComparaison[];
  message: string;
  /** Nom des deux côtés, HubSpot à gauche : un écart d'analyse oppose la transaction au
   *  phasage déposé. */
  entetes?: readonly [string, string];
}) {
  return (
    <div className="flex min-w-0 flex-col gap-3">
      {comparaison.length > 0 && (
        <Table className="w-auto">
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="h-8 pl-0">
                <span className="sr-only">Donnée</span>
              </TableHead>
              <TableHead className="h-8">{entetes[0]}</TableHead>
              <TableHead className="h-8">{entetes[1]}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {comparaison.map((ligne) => (
              <TableRow key={ligne.libelle} className="hover:bg-transparent">
                <TableHead scope="row" className="h-auto py-1 pl-0 font-medium">
                  {ligne.libelle}
                </TableHead>
                <TableCell className="py-1">{ligne.hubspot}</TableCell>
                <TableCell className="py-1">{ligne.etic_docs}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
      <p className="text-sm">{message}</p>
    </div>
  );
}
