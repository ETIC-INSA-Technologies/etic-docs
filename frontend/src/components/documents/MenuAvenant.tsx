import { useRef } from "react";
import { useFermetureDehors } from "../../hooks/useFermetureDehors";
import type { Document, TypeAvenant } from "../../types/api";

/**
 * « + » d'un document, puis « Faire un avenant à la convention d'étude », « Faire un bon de
 * commande rectificatif »… — une entrée par type d'avenant possible, nommée par son libellé.
 *
 * Les entrées sont `types_avenant_possibles`, calculé par le serveur (document signé, type
 * d'avenant lié, générable) : l'écran ne refait pas ce calcul. Liste vide : pas de menu.
 */
export function MenuAvenant({
  document,
  onFaireAvenant,
}: {
  document: Document;
  onFaireAvenant: (type: TypeAvenant) => void;
}) {
  const details = useRef<HTMLDetailsElement>(null);
  useFermetureDehors(details);
  const types = document.types_avenant_possibles ?? [];
  if (types.length === 0) return null;

  function choisir(type: TypeAvenant) {
    if (details.current) details.current.open = false;
    onFaireAvenant(type);
  }

  return (
    <details ref={details} className="relative">
      <summary
        aria-label={`Actions sur ${document.nom_fichier}`}
        title="Plus d'actions"
        className="inline-flex h-8 w-8 cursor-pointer list-none items-center justify-center rounded-md text-base font-medium text-ink select-none hover:bg-canvas [&::-webkit-details-marker]:hidden"
      >
        +
      </summary>
      <div className="absolute top-full right-0 z-20 mt-1 flex w-max max-w-72 min-w-44 flex-col rounded-md border border-line bg-surface p-1 shadow-lg">
        {types.map((type) => (
          <button
            key={type.id}
            type="button"
            className="rounded-sm px-3 py-1.5 text-left text-sm text-ink hover:bg-canvas"
            onClick={() => choisir(type)}
          >
            {/* Le libellé, pas « avenant » : un bon de commande rectificatif n'en est pas un. */}
            Faire un {type.libelle.toLocaleLowerCase("fr-FR")}
          </button>
        ))}
      </div>
    </details>
  );
}
