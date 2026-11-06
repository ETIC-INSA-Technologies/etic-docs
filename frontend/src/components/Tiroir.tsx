import { Sheet, SheetContent, cn } from "@etic-insa/ui";
import { useState, type ComponentProps, type ReactNode } from "react";
import { TiroirAbsent } from "./TiroirAbsent";

/** Largeurs au-delà du téléphone, où le tiroir prend tout l'écran. */
const LARGEURS = {
  md: "data-[side=right]:sm:max-w-md",
  lg: "data-[side=right]:sm:max-w-lg",
  xl: "data-[side=right]:sm:max-w-xl",
} as const;

/**
 * Tiroir de détail, à droite, le même partout : l'élément affiché (`children`, rendu avec
 * lui), ou, quand il manque, l'état de `TiroirAbsent` — `undefined` il se charge, `null` il est
 * introuvable. Fermé, il garde ce qu'il affichait le temps de son animation.
 *
 * Le contenu met son corps dans `CorpsTiroir`, qui défile sous l'en-tête et au-dessus du pied.
 */
export function Tiroir<T>({
  element,
  ouvert,
  onOuvertChange,
  largeur,
  absent,
  initialFocus,
  children,
}: {
  element: T | null | undefined;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  largeur: keyof typeof LARGEURS;
  /** Ce que dit le tiroir d'un élément introuvable (`TiroirAbsent`). */
  absent: { titre: string; message: string; description: string };
  initialFocus?: ComponentProps<typeof SheetContent>["initialFocus"];
  children: (element: T) => ReactNode;
}) {
  const [affiche, setAffiche] = useState(element);
  if (ouvert && element !== affiche) setAffiche(element);
  const montre = ouvert ? element : affiche;
  return (
    <Sheet open={ouvert} onOpenChange={onOuvertChange}>
      <SheetContent
        side="right"
        className={cn("data-[side=right]:w-full", LARGEURS[largeur])}
        initialFocus={initialFocus}
      >
        {montre === null || montre === undefined ? (
          <TiroirAbsent etat={montre === null ? null : undefined} {...absent} />
        ) : (
          children(montre)
        )}
      </SheetContent>
    </Sheet>
  );
}

/** Le corps d'un tiroir, entre son en-tête et son pied : il défile seul. */
export function CorpsTiroir({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div
      className={cn("flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto px-4 pb-6", className)}
    >
      {children}
    </div>
  );
}
