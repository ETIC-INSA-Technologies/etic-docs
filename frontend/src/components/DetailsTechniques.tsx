import { Disclosure } from "@etic-insa/ui";
import type { ReactNode } from "react";

/**
 * Repli « Détails techniques » d'un tiroir (R11, R17) : ce qui ne sert qu'au dépannage, fermé
 * par défaut. Le chevron est aligné sur le bord du contenu, pas sur la marge du bouton.
 */
export function DetailsTechniques({ children }: { children: ReactNode }) {
  return (
    <Disclosure
      titre="Détails techniques"
      variante="discret"
      classNameDeclencheur="-ml-1.5 self-start"
    >
      {children}
    </Disclosure>
  );
}
