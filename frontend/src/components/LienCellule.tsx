import { ButtonLink } from "@etic-insa/ui";
import type { ReactNode } from "react";

/**
 * Lien d'une cellule de tableau autre que le titre de la ligne (R19) : la couleur du texte,
 * souligné au survol. Une colonne de liens orange se lirait avant le titre. Le titre de la
 * ligne, lui, reste un `DataTableCellLink` (R3).
 */
export function LienCellule({ href, children }: { href: string; children: ReactNode }) {
  return (
    <ButtonLink href={href} variant="link" size="inline" className="text-foreground">
      {children}
    </ButtonLink>
  );
}
