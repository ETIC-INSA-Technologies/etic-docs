import type { LigneComparaison } from "../types/api";

/**
 * Une incohérence telle qu'elle se lit : l'écart côte à côte (ETIC Docs / HubSpot), puis la
 * conduite à tenir en une phrase. Tout est rédigé par le serveur — libellés, montants, dates :
 * rien n'est reformaté ici.
 */
export function EcartIncoherence({
  comparaison,
  message,
}: {
  comparaison: LigneComparaison[];
  message: string;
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
                ETIC Docs
              </th>
              <th scope="col" className="text-left font-medium">
                HubSpot
              </th>
            </tr>
          </thead>
          <tbody>
            {comparaison.map((ligne) => (
              <tr key={ligne.libelle} className="align-baseline">
                <th scope="row" className="pr-4 text-left font-medium text-ink">
                  {ligne.libelle}
                </th>
                <td className="pr-4 text-ink">{ligne.etic_docs}</td>
                <td className="text-ink">{ligne.hubspot}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="text-xs text-muted">{message}</p>
    </div>
  );
}
