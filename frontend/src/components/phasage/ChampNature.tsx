import { NATURES_DEPOT } from "../../lib/phasage";
import type { NatureSource } from "../../types/api";
import { SelectField } from "@etic-insa/ui";

/**
 * Nature du fichier déposé : phasage technique, proposition commerciale, convention d'étude ou
 * bon de commande. Aucune n'est présélectionnée — `""` — : le dépôt ne part pas tant qu'elle
 * n'est pas choisie, et le serveur refuse celle que l'étude n'admet pas. `admises` : les seules
 * proposées, quand l'écran les connaît (la page de dépôt, où un refus consommerait le lien).
 */
export function ChampNature({
  valeur,
  onChange,
  desactive = false,
  admises,
}: {
  valeur: NatureSource | "";
  onChange: (nature: NatureSource | "") => void;
  desactive?: boolean;
  admises?: readonly NatureSource[];
}) {
  const proposees = admises
    ? NATURES_DEPOT.filter((nature) => admises.includes(nature.valeur))
    : NATURES_DEPOT;
  return (
    <SelectField
      libelle="Nature du document"
      className="max-w-sm"
      valeur={valeur || null}
      options={proposees}
      desactive={desactive}
      placeholder="Choisir…"
      onValeurChange={onChange}
    />
  );
}
