import {
  Button,
  Popover,
  PopoverContent,
  PopoverTrigger,
  useIsMobile,
} from "@etic-insa/ui";
import { ListFilterIcon } from "lucide-react";
import type { ReactNode } from "react";

/**
 * Filtres au-delà des trois ou quatre visibles d'une barre d'outils (R18) : un bouton
 * « Filtres » qui dit combien sont posés, et les ouvre dans un popover. Sur téléphone, la barre
 * de la bibliothèque replie déjà tous ses filtres dans un popover : ils y sont rendus à plat,
 * plutôt qu'en popover dans le popover.
 */
export function FiltresReplies({ actifs, children }: { actifs: number; children: ReactNode }) {
  const mobile = useIsMobile();
  if (mobile) return children;
  return (
    <Popover>
      <PopoverTrigger render={<Button variant="outline" />}>
        <ListFilterIcon data-icon="inline-start" />
        {actifs > 0 ? `Filtres (${actifs})` : "Filtres"}
      </PopoverTrigger>
      <PopoverContent align="start" className="flex w-80 flex-col gap-4">
        {children}
      </PopoverContent>
    </Popover>
  );
}
