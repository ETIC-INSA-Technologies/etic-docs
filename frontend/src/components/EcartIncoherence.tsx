import type { LigneComparaison } from "../types/api";

/**
 * Une incohérence telle qu'elle se lit : ce qui se compare côte à côte (HubSpot / ETIC Docs),
 * puis le message — les constats sans contrepartie, et la conduite à tenir. Tout est rédigé par
 * le serveur — libellés, montants, dates : rien n'est reformaté ici.
 */
export function EcartIncoherence({
  comparaison,
  message,
  entetes = ["HubSpot", "ETIC Docs"],
}: {
  comparaison: LigneComparaison[];
  message: string;
  /** Nom des deux côtés, HubSpot à gauche : un écart d'analyse oppose la transaction au phasage
   *  déposé. */
  entetes?: readonly [string, string];
}) {
  return (
    <div className="space-y-1">
      {comparaison.length > 0 && (
        <table className="text-sm">
          <thead>
            <tr className="text-xs text-muted">
              <th scope="col" className="pr-4 text-left font-normal">
                <span className="sr-only">Donnée</span>
              </th>
              <th scope="col" className="pr-4 text-left font-medium">
                {entetes[0]}
              </th>
              <th scope="col" className="text-left font-medium">
                {entetes[1]}
              </th>
            </tr>
          </thead>
          <tbody>
            {comparaison.map((ligne) => (
              <tr key={ligne.libelle} className="align-baseline">
                <th scope="row" className="pr-4 text-left font-medium text-ink">
                  {ligne.libelle}
                </th>
                <td className="pr-4 text-ink">{ligne.hubspot}</td>
                <td className="text-ink">{ligne.etic_docs}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="max-w-prose text-sm text-ink">{message}</p>
    </div>
  );
}
