import { useEffect, useEffectEvent, useRef, type ReactNode } from "react";
import { Button } from "./Button";

interface ModalProps {
  titre: string;
  description?: string;
  onFermer: () => void;
  children?: ReactNode;
  actions?: ReactNode;
}

/**
 * Boîte de dialogue maison — pas de bibliothèque de composants (parti pris
 * repris d'ETIC Members). Ferme sur Échap et sur clic hors du panneau.
 *
 * Elle est ouverte tant qu'elle est montée : l'appelant écrit
 * `{ouvert && <MaModale key=… />}`, et chaque ouverture repart ainsi d'une saisie
 * et d'une mutation neuves, sans remise à zéro manuelle.
 */
export function Modal({ titre, description, onFermer, children, actions }: ModalProps) {
  const panneau = useRef<HTMLDivElement>(null);
  // `onFermer` est souvent une fonction fléchée neuve à chaque rendu : l'effet ne doit
  // pas s'en nourrir, sinon il se rejouerait à chaque frappe et reprendrait le focus au
  // champ en cours de saisie.
  const fermer = useEffectEvent(() => onFermer());

  useEffect(() => {
    function surTouche(evenement: KeyboardEvent) {
      if (evenement.key === "Escape") fermer();
    }
    document.addEventListener("keydown", surTouche);
    // Le fond ne doit pas défiler sous la boîte de dialogue.
    const debordementInitial = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panneau.current?.focus();
    return () => {
      document.removeEventListener("keydown", surTouche);
      document.body.style.overflow = debordementInitial;
    };
  }, []);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-ink/40 p-4"
      onMouseDown={(evenement) => {
        if (evenement.target === evenement.currentTarget) onFermer();
      }}
    >
      <div
        ref={panneau}
        role="dialog"
        aria-modal="true"
        aria-label={titre}
        tabIndex={-1}
        className="w-full max-w-xl rounded-lg border border-line bg-surface shadow-xl outline-none"
      >
        <header className="border-b border-line px-5 py-4">
          <h2 className="text-base font-semibold text-ink">{titre}</h2>
          {description && <p className="mt-1 text-sm text-muted">{description}</p>}
        </header>
        <div className="max-h-[60vh] overflow-y-auto px-5 py-4 text-sm text-ink">{children}</div>
        <footer className="flex justify-end gap-2 border-t border-line px-5 py-3">
          {actions ?? (
            <Button variante="secondaire" onClick={onFermer}>
              Fermer
            </Button>
          )}
        </footer>
      </div>
    </div>
  );
}
