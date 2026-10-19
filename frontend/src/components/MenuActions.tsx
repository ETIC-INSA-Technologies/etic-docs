import { useEffect, useId, useRef, useState } from "react";
import type { KeyboardEvent } from "react";
import { IconePoints } from "./Icones";

export interface ActionMenu {
  libelle: string;
  onChoisir: () => void;
  /** Action destructrice : écrite en rouge, et placée en dernier par l'appelant. */
  danger?: boolean;
  disabled?: boolean;
}

/**
 * Menu d'actions secondaires d'une ligne ou d'une page (motif ARIA « menu button ») : un seul
 * bouton « ⋯ » visible, les actions dans un menu qui s'ouvre au clic. Flèches haut/bas pour
 * passer d'une action à l'autre, Échap ou un clic ailleurs pour fermer, le focus revient au
 * bouton.
 *
 * Le clic sur le bouton et dans le menu ne se propage pas : posé dans une ligne cliquable, il
 * n'ouvre pas la ligne.
 */
export function MenuActions({
  actions,
  libelle,
}: {
  actions: ActionMenu[];
  /** Nom accessible du bouton, ex. « Actions sur le type CE ». */
  libelle: string;
}) {
  const [ouvert, setOuvert] = useState(false);
  const idMenu = useId();
  const racine = useRef<HTMLDivElement>(null);
  const bouton = useRef<HTMLButtonElement>(null);
  const elements = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (!ouvert) return;
    elements.current.find((element) => element && !element.disabled)?.focus();
    function dehors(evenement: MouseEvent) {
      if (!racine.current?.contains(evenement.target as Node)) setOuvert(false);
    }
    document.addEventListener("mousedown", dehors);
    return () => document.removeEventListener("mousedown", dehors);
  }, [ouvert]);

  function fermer() {
    setOuvert(false);
    bouton.current?.focus();
  }

  function clavier(evenement: KeyboardEvent<HTMLDivElement>) {
    if (evenement.key === "Escape") {
      evenement.preventDefault();
      evenement.stopPropagation();
      fermer();
      return;
    }
    if (evenement.key !== "ArrowDown" && evenement.key !== "ArrowUp") return;
    evenement.preventDefault();
    const actifs = elements.current.filter(
      (element): element is HTMLButtonElement => element !== null && !element.disabled,
    );
    const rang = actifs.indexOf(document.activeElement as HTMLButtonElement);
    const pas = evenement.key === "ArrowDown" ? 1 : -1;
    actifs[(rang + pas + actifs.length) % actifs.length]?.focus();
  }

  return (
    <div
      ref={racine}
      className="relative inline-block"
      onClick={(evenement) => evenement.stopPropagation()}
      onKeyDown={clavier}
    >
      <button
        ref={bouton}
        type="button"
        aria-label={libelle}
        aria-haspopup="menu"
        aria-expanded={ouvert}
        aria-controls={ouvert ? idMenu : undefined}
        onClick={() => setOuvert((actuel) => !actuel)}
        className="inline-flex h-8 min-w-8 items-center justify-center rounded-md border border-transparent px-1.5 text-muted transition hover:border-line hover:bg-surface hover:text-ink aria-expanded:border-line aria-expanded:bg-surface aria-expanded:text-ink"
      >
        <IconePoints />
      </button>
      {ouvert && (
        <div
          id={idMenu}
          role="menu"
          aria-label={libelle}
          className="absolute right-0 z-20 mt-1 min-w-44 rounded-md border border-line bg-surface py-1 shadow-lg"
        >
          {actions.map((action, rang) => (
            <button
              key={action.libelle}
              ref={(element) => {
                elements.current[rang] = element;
              }}
              type="button"
              role="menuitem"
              tabIndex={-1}
              disabled={action.disabled}
              onClick={() => {
                // Focus rendu au bouton avant l'action : une modale qu'elle ouvre le lui rendra.
                fermer();
                action.onChoisir();
              }}
              className={`block w-full px-3 py-1.5 text-left text-sm whitespace-nowrap hover:bg-canvas focus:bg-canvas focus:outline-none disabled:cursor-not-allowed disabled:opacity-50 ${
                action.danger ? "text-danger" : "text-ink"
              }`}
            >
              {action.libelle}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
