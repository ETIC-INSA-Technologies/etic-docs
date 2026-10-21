import type { TypeDocument } from "../../types/api";

/**
 * Cases à cocher de types, en deux colonnes alignées : le code dans une colonne de largeur
 * fixe, le libellé à côté. Les types archivés restent cochables (un lien peut les viser) mais
 * se lisent en retrait.
 */
export function GrilleTypes({
  legende,
  types,
  valeur,
  onChanger,
  vide,
  erreur,
}: {
  legende: string;
  types: readonly TypeDocument[];
  valeur: readonly number[];
  onChanger: (valeur: number[]) => void;
  /** Phrase affichée quand aucun type n'est proposable. */
  vide: string;
  erreur?: string | null;
}) {
  function basculer(id: number) {
    onChanger(valeur.includes(id) ? valeur.filter((autre) => autre !== id) : [...valeur, id]);
  }

  return (
    <fieldset>
      <legend className="mb-2 text-xs font-medium text-muted">{legende}</legend>
      {types.length === 0 ? (
        <p className="text-sm text-muted">{vide}</p>
      ) : (
        <div className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
          {types.map((type) => (
            <label
              key={type.id}
              className={`flex min-w-0 items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-canvas ${
                type.archive ? "text-muted" : "text-ink"
              }`}
            >
              <input
                type="checkbox"
                checked={valeur.includes(type.id)}
                onChange={() => basculer(type.id)}
              />
              <span className="w-12 shrink-0 font-mono text-xs font-medium">{type.code_affiche}</span>
              <span className="truncate">{type.libelle}</span>
            </label>
          ))}
        </div>
      )}
      {erreur && (
        <p role="alert" className="mt-2 text-xs text-danger">
          {erreur}
        </p>
      )}
    </fieldset>
  );
}
