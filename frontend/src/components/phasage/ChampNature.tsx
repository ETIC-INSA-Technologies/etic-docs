import { NATURES_DEPOT } from "../../lib/phasage";
import type { NatureSource } from "../../types/api";
import { SelectField } from "@etic-insa/ui";

/**
 * Nature du fichier déposé : phasage technique, proposition commerciale, convention d'étude,
 * convention cadre ou bon de commande. Aucune n'est présélectionnée — `""` — : le dépôt ne part
 * pas tant qu'elle n'est pas choisie. `admises` : les seules proposées, celles que le serveur dit
 * admises par l'étude — à la page de dépôt, une nature refusée consommerait le lien.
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
  admises: readonly NatureSource[];
}) {
  const proposees = NATURES_DEPOT.filter((nature) => admises.includes(nature.valeur));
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
