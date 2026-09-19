import { useEffect, useRef, useState } from "react";
import type { DragEvent } from "react";
import type { CoteDepot } from "../hooks/useColonnes";
import { IconePoignee } from "./Icones";

/** Moitié de la ligne survolée où se trouve le pointeur : le dépôt se fait de ce côté. */
function coteDe(evenement: DragEvent<HTMLElement>): CoteDepot {
  const cadre = evenement.currentTarget.getBoundingClientRect();
  return evenement.clientY < cadre.top + cadre.height / 2 ? "avant" : "apres";
}

/**
 * Menu « Colonnes » d'un tableau : cocher une ligne l'affiche ou la masque, glisser la
 * poignée la réordonne. Alimenté par `useColonnes`.
 *
 * Pendant le glisser, un trait d'insertion est dessiné sur le bord où la colonne va se
 * poser, plutôt qu'une surbrillance de toute la ligne survolée — qui laissait « au-dessus
 * ou en dessous ? » sans réponse.
 */
export function SelecteurColonnes({
  ordre,
  visibles,
  libelleDe,
  onBasculer,
  onReordonner,
}: {
  /** Clés des colonnes, dans leur ordre d'affichage courant. */
  ordre: string[];
  /** Sous-ensemble de `ordre` actuellement affiché. */
  visibles: string[];
  /** Libellé d'une clé ; une clé sans libellé est ignorée. */
  libelleDe: (cle: string) => string | undefined;
  onBasculer: (cle: string) => void;
  onReordonner: (source: string, cible: string, cote: CoteDepot) => void;
}) {
  const details = useRef<HTMLDetailsElement>(null);
  const [glissee, setGlissee] = useState<string | null>(null);
  const [survol, setSurvol] = useState<{ cle: string; cote: CoteDepot } | null>(null);

  // Un `<details>` natif ne se referme pas seul : un clic ailleurs sur la page le ferme,
  // comme n'importe quel menu déroulant.
  useEffect(() => {
    function fermerSiDehors(evenement: PointerEvent) {
      const element = details.current;
      if (element?.open && !element.contains(evenement.target as Node)) element.open = false;
    }
    document.addEventListener("pointerdown", fermerSiDehors);
    return () => document.removeEventListener("pointerdown", fermerSiDehors);
  }, []);

  /** Trait d'insertion à dessiner pour `cle`, ou `null`. Masqué quand le dépôt serait sans
   *  effet — les deux bords qui encadrent la ligne glissée la remettraient à sa place. */
  function traitSur(cle: string): CoteDepot | null {
    if (!glissee || !survol || survol.cle !== cle) return null;
    const depuis = ordre.indexOf(glissee);
    const vers = ordre.indexOf(cle);
    if (vers === depuis) return null;
    if (survol.cote === "avant" && vers === depuis + 1) return null;
    if (survol.cote === "apres" && vers === depuis - 1) return null;
    return survol.cote;
  }

  function finDeGlisser() {
    setGlissee(null);
    setSurvol(null);
  }

  return (
    <details ref={details} className="relative">
      <summary className="inline-flex h-9 cursor-pointer list-none items-center gap-2 rounded-md border border-line bg-surface px-3 text-sm font-medium text-ink select-none hover:bg-canvas [&::-webkit-details-marker]:hidden">
        Colonnes
        {visibles.length > 0 && <span className="text-muted">({visibles.length})</span>}
      </summary>
      <div className="absolute top-full right-0 z-20 mt-1.5 flex min-w-52 flex-col gap-0.5 rounded-md border border-line bg-surface p-2 shadow-lg">
        <p className="mb-1 px-2 text-xs text-muted">Cochez pour afficher, glissez pour réordonner.</p>
        {ordre.map((cle) => {
          const libelle = libelleDe(cle);
          if (!libelle) return null;
          const trait = traitSur(cle);
          const visible = visibles.includes(cle);
          return (
            <div
              key={cle}
              role="checkbox"
              aria-checked={visible}
              tabIndex={0}
              draggable
              onClick={() => onBasculer(cle)}
              onKeyDown={(evenement) => {
                if (evenement.key === " " || evenement.key === "Enter") {
                  evenement.preventDefault();
                  onBasculer(cle);
                }
              }}
              onDragStart={(evenement) => {
                setGlissee(cle);
                evenement.dataTransfer.effectAllowed = "move";
              }}
              onDragOver={(evenement) => {
                evenement.preventDefault();
                evenement.dataTransfer.dropEffect = "move";
                const cote = coteDe(evenement);
                // Le pointeur peut franchir le milieu sans quitter la ligne : on suit le côté
                // aussi, pas seulement la ligne survolée.
                if (survol?.cle !== cle || survol.cote !== cote) setSurvol({ cle, cote });
              }}
              onDrop={(evenement) => {
                evenement.preventDefault();
                if (glissee) onReordonner(glissee, cle, coteDe(evenement));
                finDeGlisser();
              }}
              onDragEnd={finDeGlisser}
              className={`relative flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1.5 text-sm whitespace-nowrap text-ink select-none hover:bg-canvas ${
                glissee === cle ? "opacity-50" : ""
              } ${
                trait === "avant"
                  ? "before:absolute before:top-[-2px] before:right-0 before:left-0 before:h-0.5 before:rounded-full before:bg-accent"
                  : ""
              } ${
                trait === "apres"
                  ? "after:absolute after:right-0 after:bottom-[-2px] after:left-0 after:h-0.5 after:rounded-full after:bg-accent"
                  : ""
              }`}
            >
              <IconePoignee className="shrink-0 cursor-grab text-muted" />
              {/* Case décorative : c'est toute la ligne qui bascule la colonne. */}
              <input
                type="checkbox"
                checked={visible}
                readOnly
                tabIndex={-1}
                aria-hidden="true"
                className="pointer-events-none"
              />
              {libelle}
            </div>
          );
        })}
      </div>
    </details>
  );
}
