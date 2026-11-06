import type { Incoherence } from "../../types/api";
import { ComparaisonEcart } from "../etude/ComparaisonEcart";

/**
 * L'écart d'une incohérence, tel qu'il se montre partout (tiroir de la liste des incohérences,
 * bloc « À traiter » de la fiche) : la comparaison HubSpot / ETIC Docs et la consigne du
 * serveur, dans un cadre.
 */
export function EcartIncoherence({ incoherence }: { incoherence: Incoherence }) {
  return (
    <div className="rounded-lg border bg-card px-3 py-2">
      {/* Le tableau à la largeur de son contenu : étiré sur une carte de fiche, ses deux
          colonnes se perdraient de part et d'autre. */}
      <ComparaisonEcart comparaison={incoherence.comparaison} message={incoherence.message} />
    </div>
  );
}
