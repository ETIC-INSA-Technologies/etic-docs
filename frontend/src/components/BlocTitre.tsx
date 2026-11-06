import { useId, type ReactNode } from "react";
import { cn } from "@etic-insa/ui";

/**
 * Un bloc titré dans une carte ou un tiroir : une `section` nommée par son titre (`h3`), puis
 * son contenu. `aCote` : ce qui se lit sur la ligne du titre (un badge d'état). `className`
 * règle l'écart (`gap-2` par défaut) ou la largeur.
 */
export function BlocTitre({
  titre,
  aCote,
  className,
  children,
}: {
  titre: ReactNode;
  aCote?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  const entete = (
    <h3 id={id} className="text-sm font-medium">
      {titre}
    </h3>
  );
  return (
    <section aria-labelledby={id} className={cn("flex flex-col gap-2", className)}>
      {aCote ? (
        <div className="flex flex-wrap items-center gap-2">
          {entete}
          {aCote}
        </div>
      ) : (
        entete
      )}
      {children}
    </section>
  );
}
