import { NATURES_DEPOT } from "../../lib/phasage";
import type { NatureSource } from "../../types/api";
import { Field, Select } from "../Field";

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
    <Field libelle="Nature du document">
      {(id) => (
        <Select
          id={id}
          value={valeur}
          disabled={desactive}
          onChange={(e) => onChange(e.target.value as NatureSource | "")}
        >
          <option value="">Choisir…</option>
          {proposees.map((nature) => (
            <option key={nature.valeur} value={nature.valeur}>
              {nature.libelle}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}
