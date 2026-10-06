import { useId } from "react";
import type { RoleAvenants } from "../../lib/typesDocument";

const OPTIONS: { valeur: RoleAvenants; libelle: string; detail?: string }[] = [
  { valeur: "recoit", libelle: "Reçoit des avenants", detail: "D'autres types le complètent" },
  { valeur: "avenant", libelle: "Est un avenant", detail: "Il complète un document signé" },
  { valeur: "aucun", libelle: "Aucun" },
];

/** Place d'un type parmi les avenants : trois choix exclusifs, en cartes cliquables. */
export function ChoixRoleAvenants({
  valeur,
  onChanger,
}: {
  valeur: RoleAvenants;
  onChanger: (valeur: RoleAvenants) => void;
}) {
  const nom = useId();
  return (
    <fieldset>
      <legend className="mb-2 text-xs font-medium text-muted">Avenants</legend>
      <div className="grid gap-2 sm:grid-cols-3">
        {OPTIONS.map((option) => (
          <label
            key={option.valeur}
            className={`flex cursor-pointer gap-2 rounded-md border px-3 py-2 text-sm ${
              valeur === option.valeur
                ? "border-accent bg-accent/5"
                : "border-line hover:bg-canvas"
            }`}
          >
            <input
              type="radio"
              name={nom}
              className="mt-0.5"
              checked={valeur === option.valeur}
              onChange={() => onChanger(option.valeur)}
            />
            <span>
              <span className="block font-medium text-ink">{option.libelle}</span>
              {option.detail && (
                <span className="block text-xs text-muted">{option.detail}</span>
              )}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
