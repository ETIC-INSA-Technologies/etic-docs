import type { ReactNode } from "react";
import { Button } from "../Button";

/** La confirmation en deux temps d'un geste qui perd du travail : la question, puis
 *  « Oui, … » ou « Revenir », sur la ligne même du bouton qui l'a demandée. */
export function ConfirmationEnLigne({
  children,
  libelleConfirmer,
  occupe,
  onConfirmer,
  onRevenir,
}: {
  children: ReactNode;
  libelleConfirmer: string;
  occupe: boolean;
  onConfirmer: () => void;
  onRevenir: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <p className="max-w-prose text-sm text-ink">{children}</p>
      <Button taille="sm" variante="secondaire" occupe={occupe} onClick={onConfirmer}>
        {libelleConfirmer}
      </Button>
      <Button taille="sm" variante="discret" disabled={occupe} onClick={onRevenir}>
        Revenir
      </Button>
    </div>
  );
}
